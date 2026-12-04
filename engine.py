import base64
import concurrent.futures
import http.client
import json
import os
import queue
import re
import secrets
import select
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import psutil
import win32api
import win32con
import win32job
import win32security
import yaml

from storage import APP_NAMES, ASSETS, in_group, country_groups

HIDDEN = subprocess.CREATE_NO_WINDOW
CORE = ASSETS / "vendor/mihomo.exe"
FRESH = 120


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def portset(count):
    socks = []
    try:
        for _ in range(count):
            s = socket.socket()
            socks.append(s)
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in socks]
    finally:
        for s in socks:
            s.close()


def proc_sid(pid):
    h = win32api.OpenProcess(0x1000, False, pid)
    try:
        t = win32security.OpenProcessToken(h, win32con.TOKEN_QUERY)
        try:
            return win32security.ConvertSidToStringSid(
                win32security.GetTokenInformation(t, win32security.TokenUser)[0]
            )
        finally:
            t.Close()
    finally:
        h.Close()


USER_SID = proc_sid(os.getpid())


def own_peer(client_port, server_port):
    try:
        for c in psutil.net_connections("tcp4"):
            if (
                c.laddr.port == client_port
                and c.raddr
                and c.raddr.port == server_port
                and c.raddr.ip == "127.0.0.1"
                and c.pid
            ):
                return proc_sid(c.pid) == USER_SID
    except (OSError, psutil.Error, RuntimeError):
        pass
    return False


def pipe(a, b, valid):
    targets = {a: b, b: a}
    while targets and valid():
        ready, _, _ = select.select(list(targets), [], [], 1)
        for s in ready:
            data = s.recv(65536)
            if data:
                targets[s].sendall(data)
            else:
                targets[s].shutdown(socket.SHUT_WR)
                del targets[s]


class Bridge(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, port, engine, app):
        self.engine = engine
        self.app = app
        super().__init__(("127.0.0.1", port), BridgeRequest)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class BridgeRequest(socketserver.BaseRequestHandler):
    def handle(self):
        a = self.request
        try:
            if not own_peer(self.client_address[1], self.server.server_address[1]):
                return
            engine = self.server.engine
            app = self.server.app
            target = engine.target(app)
            if not target:
                a.sendall(
                    b"HTTP/1.1 503 Route unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                )
                return
            port, auth = target
            a.settimeout(10)
            buf = b""
            while b"\r\n\r\n" not in buf:
                data = a.recv(8192)
                if not data or len(buf) > 65536:
                    return
                buf += data
            head, body = buf.split(b"\r\n\r\n", 1)
            lines = [
                l
                for l in head.split(b"\r\n")
                if not l.lower().startswith(b"proxy-authorization:")
            ]
            lines.append(b"Proxy-Authorization: Basic " + auth)
            with socket.create_connection(("127.0.0.1", port), 3) as upstream:
                upstream.sendall(b"\r\n".join(lines) + b"\r\n\r\n" + body)
                a.settimeout(None)
                upstream.settimeout(None)
                engine.observed[app] = int(time.time())
                stamp = engine.route_stamp(app)
                if target == engine.target(app):
                    pipe(
                        a,
                        upstream,
                        lambda: (
                            stamp == engine.route_stamp(app)
                            and target == engine.target(app)
                        ),
                    )
        except (OSError, ValueError):
            pass


class Core:
    def __init__(self, nodes, dir):
        self.dir = Path(tempfile.mkdtemp(prefix="run-", dir=dir))
        self.secret = secrets.token_urlsafe(28)
        self.password = secrets.token_urlsafe(28)
        self.auth = base64.b64encode(("app:" + self.password).encode())
        channels = [*APP_NAMES, "legacy", "probe0", "probe1", "probe2"]
        ports = portset(len(channels) + 1)
        self.ctl = ports.pop()
        self.ports = dict(zip(channels, ports))
        self.pool = queue.Queue()
        for s in channels[-3:]:
            self.pool.put(s)
        self.process = None
        self.job = win32job.CreateJobObject(None, "AppRoute-" + secrets.token_hex(16))
        limits = win32job.QueryInformationJobObject(
            self.job, win32job.JobObjectExtendedLimitInformation
        )
        limits["BasicLimitInformation"]["LimitFlags"] |= (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        win32job.SetInformationJobObject(
            self.job, win32job.JobObjectExtendedLimitInformation, limits
        )
        names = ["n" + uid for uid in nodes]
        config = {
            "mode": "rule",
            "allow-lan": False,
            "bind-address": "127.0.0.1",
            "ipv6": True,
            "log-level": "silent",
            "external-controller": "127.0.0.1:" + str(self.ctl),
            "secret": self.secret,
            "profile": {"store-selected": False},
            "proxies": [{**n["config"], "name": "n" + uid} for uid, n in nodes.items()],
            "proxy-groups": [
                dict(name=s, type="select", proxies=["REJECT", *names])
                for s in channels
            ],
            "listeners": [
                dict(
                    name="in-" + s,
                    type="http",
                    listen="127.0.0.1",
                    port=self.ports[s],
                    proxy=s,
                    users=[dict(username="app", password=self.password)],
                )
                for s in channels
            ],
            "rules": ["MATCH,REJECT"],
        }
        try:
            f = self.dir / "runtime.yaml"
            f.write_text(
                yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            args = [str(CORE), "-d", str(self.dir), "-f", str(f)]
            r = subprocess.run(
                [*args, "-t"], capture_output=True, timeout=14, creationflags=HIDDEN
            )
            if r.returncode:
                raise ValueError("代理核心无法加载这些节点。请检查协议及插件设置。")
            self.process = subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=HIDDEN,
            )
            win32job.AssignProcessToJobObject(self.job, int(self.process._handle))
            for _ in range(60):
                if self.process.poll() is not None:
                    raise ValueError("核心启动失败，端口可能已被占用")
                try:
                    self.request("GET", "/version")
                    break
                except OSError:
                    time.sleep(0.06)
            else:
                raise ValueError("核心未就绪")
            f.unlink(missing_ok=True)
        except BaseException:
            self.close()
            raise

    def request(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.ctl, timeout=3)
        try:
            c.request(
                method,
                path,
                None if body is None else json.dumps(body),
                {
                    "Authorization": "Bearer " + self.secret,
                    "Content-Type": "application/json",
                },
            )
            r = c.getresponse()
            data = r.read()
            if r.status >= 300:
                raise OSError("核心拒绝切换节点")
            return data
        finally:
            c.close()

    def pick(self, app, uid):
        self.request("PUT", "/proxies/" + app, {"name": "n" + uid if uid else "REJECT"})

    def probe(self, uid):
        channel = self.pool.get()
        start = time.monotonic()
        try:
            self.pick(channel, uid)
            conn = http.client.HTTPSConnection(
                "127.0.0.1", self.ports[channel], timeout=9
            )
            try:
                conn.set_tunnel(
                    "www.cloudflare.com",
                    443,
                    headers={"Proxy-Authorization": "Basic " + self.auth.decode()},
                )
                conn.request(
                    "GET", "/cdn-cgi/trace", headers={"Host": "www.cloudflare.com"}
                )
                r = conn.getresponse()
                lines = r.read(16384).decode("ascii", "ignore").splitlines()
                country = next((l[4:] for l in lines if l.startswith("loc=")), "")
                if r.status != 200 or len(country) != 2 or not country.isalpha():
                    raise OSError("无法核实国家")
                return country.upper(), round(1000 * (time.monotonic() - start))
            finally:
                conn.close()
        except (OSError, http.client.HTTPException, ValueError):
            return "", 0
        finally:
            self.pool.put(channel)

    def google_region(self, uid):
        """Probe without an account. YouTube's anonymous client region is a hint
        about Google's view of this exit, not an account eligibility decision."""
        channel = self.pool.get()
        try:
            self.pick(channel, uid)
            for host, path in (
                ("www.googleapis.com", "/oauth2/v2/userinfo"),
                ("www.youtube.com", "/"),
            ):
                conn = http.client.HTTPSConnection(
                    "127.0.0.1", self.ports[channel], timeout=7
                )
                try:
                    conn.set_tunnel(
                        host,
                        443,
                        headers={"Proxy-Authorization": "Basic " + self.auth.decode()},
                    )
                    conn.request(
                        "GET",
                        path,
                        headers={
                            "Host": host,
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/145.0.0.0 Safari/537.36",
                        },
                    )
                    r = conn.getresponse()
                    if host == "www.googleapis.com":
                        if r.status != 401:
                            return ""
                    elif r.status == 200:
                        buf = b""
                        while len(buf) < 512 * 1024:
                            part = r.read(16384)
                            if not part:
                                break
                            buf += part
                            match = re.search(rb'"gl"\s*:\s*"([A-Z]{2})"', buf)
                            if match:
                                return match[1].decode("ascii")
                finally:
                    conn.close()
            return ""
        except (OSError, http.client.HTTPException, ValueError):
            return ""
        finally:
            self.pool.put(channel)

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.job.Close()
        shutil.rmtree(self.dir, ignore_errors=True)


class Engine:
    def __init__(self, store):
        self.store = store
        self.lock = threading.RLock()
        self.work = threading.RLock()
        self.core = None
        self.current = {}
        self.observed = {}
        self.bridges = {}
        self.verified = {}
        self.google = {}
        self.closed = False
        self.generation = 0
        self.stopping = threading.Event()
        store.dir.mkdir(parents=True, exist_ok=True)
        for app, opts in store.snapshot()["apps"].items():
            try:
                b = Bridge(opts["port"], self, app)
            except OSError:
                b = Bridge(0, self, app)
            self.bridges[app] = b

        def ports(db):
            for a, b in self.bridges.items():
                db["apps"][a]["port"] = b.server_address[1]

        store.edit(ports)
        if store.snapshot().get("legacy_port"):
            try:
                self.set_legacy(True)
            except OSError:
                store.edit(lambda d: d.update(legacy_port=False))

    def set_legacy(self, on):
        with self.work:
            if on and "legacy" not in self.bridges:
                self.bridges["legacy"] = Bridge(17890, self, "legacy")
            elif not on and "legacy" in self.bridges:
                bridge = self.bridges.pop("legacy")
                bridge.shutdown()
                bridge.server_close()
            self.invalidate()

    def route_stamp(self, app):
        with self.lock:
            return self.generation, self.current.get(app)

    def replace(self, data, edit=None):
        with self.work:
            new = Core(data["nodes"], self.store.dir)
            with self.lock:
                if edit is not None:
                    try:
                        self.store.edit(edit)
                    except BaseException:
                        new.close()
                        raise
                old = self.core
                self.core = new
                self.invalidate()
            if old:
                old.close()

    def invalidate(self):
        with self.lock:
            self.generation += 1
            self.current.clear()
            self.verified.clear()
            self.google.clear()

    def target(self, app):
        with self.lock:
            active = self.current.get(app)
            core = self.core
            if not active or not core or core.process.poll() is not None:
                return None
            if time.monotonic() - self.verified.get(active, 0) > FRESH:
                return None
            return core.ports[app], core.auth

    def refresh(self, all_nodes=False):
        with self.work:
            if self.closed:
                return
            db = self.store.snapshot()
            if not self.core or self.core.process.poll() is not None:
                self.replace(db)
            core = self.core
            nodes = db["nodes"]
            todo = set(nodes) if all_nodes else set()
            eligible = {}
            generation = self.generation
            options = dict(db["apps"])
            if "legacy" in self.bridges:
                options["legacy"] = {"enabled": True, "group": "", "pin": ""}
            for app, opts in options.items():
                g = db["groups"].get(opts["group"] or db["default"])
                ids = [
                    i
                    for i, n in nodes.items()
                    if g and in_group(n, i, g) and (not opts["pin"] or opts["pin"] == i)
                ]
                ids.sort(
                    key=lambda i: (
                        i != self.current.get(app),
                        nodes[i].get("country") != g.get("country"),
                        nodes[i].get("hint") != g.get("country"),
                        nodes[i].get("ms") or 999999,
                    )
                )
                eligible[app] = ids if db["started"] and opts["enabled"] else []
            results = {}

            def check(i):
                cancelled = self.stopping.is_set() or generation != self.generation
                country, ms = ("", 0) if cancelled else core.probe(i)
                return i, (country, ms, int(time.time()))

            def batch(ids):
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
                    for i, r in ex.map(check, ids):
                        results[i] = r

            def google_check(uid):
                cached = self.google.get(uid)
                if cached and cached[1] > time.monotonic():
                    return cached[0]
                region = core.google_region(uid)
                with self.lock:
                    if generation == self.generation:
                        self.google[uid] = (
                            region,
                            time.monotonic() + (300 if region else 30),
                        )
                return region

            for app, ids in eligible.items():
                group = db["groups"].get(options[app]["group"] or db["default"], {})
                want = group.get("country", "")
                chosen = None
                for start in range(0, len(ids), 3):
                    if self.stopping.is_set() or generation != self.generation:
                        return
                    chunk = ids[start : start + 3]
                    batch([i for i in chunk if i not in results])
                    candidates = [
                        i
                        for i in chunk
                        if results[i][0] and (not want or results[i][0] == want)
                    ]
                    if app in ("agy", "ide") or (
                        app == "web" and db.get("browser_routing")
                    ):
                        chosen = next(
                            (
                                i
                                for i in candidates
                                if (region := google_check(i))
                                and (not want or region == want)
                            ),
                            None,
                        )
                    else:
                        chosen = next(iter(candidates), None)
                    if chosen:
                        break
                with self.lock:
                    # An edit can disable a route while probes are outstanding.
                    now = self.store.snapshot()
                    if (
                        generation != self.generation
                        or not now["started"]
                        or now["apps"] != db["apps"]
                        or now["groups"] != db["groups"]
                        or now["default"] != db["default"]
                    ):
                        chosen = None
                    core.pick(app, chosen)
                    if chosen:
                        self.current[app] = chosen
                        self.verified[chosen] = time.monotonic()
                    else:
                        self.current.pop(app, None)
            if todo:
                batch(list(todo - results.keys()))
            if generation != self.generation or self.stopping.is_set():
                return
            if results:

                def save(current):
                    for uid, (country, ms, t) in results.items():
                        if uid in current["nodes"]:
                            current["nodes"][uid].update(
                                country=country, ms=ms, checked=t
                            )
                    country_groups(current, [r[0] for r in results.values()])

                self.store.edit(save)

    def close(self):
        self.stopping.set()
        with self.work:
            self.closed = True
            self.invalidate()
            if self.core:
                self.core.close()
                self.core = None
        for b in self.bridges.values():
            b.shutdown()
            b.server_close()

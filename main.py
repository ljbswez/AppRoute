import argparse
import contextlib
import hashlib
import hmac
import http.client
import json
import shutil
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil
import win32api
import win32event
from PIL import Image
import pystray

from app import App
from engine import USER_SID
from storage import ASSETS, DATA, Store
from version import VERSION
import windows


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, content, mime):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(content)

    def result(self, status, body):
        self.send(
            status,
            json.dumps(body, ensure_ascii=False).encode(),
            "application/json; charset=utf-8",
        )

    def allowed(self, protected):
        host = "127.0.0.1:" + str(self.server.server_port)
        origin = self.headers.get("Origin")
        if self.headers.get("Host") != host or (origin and origin != "http://" + host):
            self.result(403, {"error": "来源无效"})
            return False
        if protected and not hmac.compare_digest(
            self.headers.get("X-AppRoute", "").encode(), self.server.app.token.encode()
        ):
            self.result(403, {"error": "请从托盘重新打开面板"})
            return False
        return True

    def do_GET(self):
        if not self.allowed(self.path == "/api/state"):
            return
        if self.path == "/api/state":
            self.result(200, self.server.app.dashboard())
            return
        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/ui.js": ("ui.js", "application/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/app.ico": ("app.ico", "image/x-icon"),
        }
        if self.path not in assets:
            self.result(404, {})
            return
        name, mime = assets[self.path]
        self.send(200, (ASSETS / "assets" / name).read_bytes(), mime)

    def do_POST(self):
        if not self.allowed(True):
            return
        if self.path != "/api/command":
            self.result(404, {})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 16 * 1024 * 1024:
                self.result(413, {"error": "请求过大或为空"})
                return
            if self.headers.get_content_type() != "application/json":
                self.result(415, {"error": "请求格式无效"})
                return
            body = json.loads(self.rfile.read(length))
            answer = self.server.app.action(body)
        except Exception as exc:
            # Only display messages authored here. Parser, filesystem and HTTP errors can contain secrets.
            msg = str(exc)
            safe = (
                type(exc) is ValueError
                and msg
                and ("\u4e00" <= msg[0] <= "\u9fff" or msg[0].isdigit())
                and any("\u4e00" <= ch <= "\u9fff" for ch in msg)
                and "://" not in msg
                and "\\" not in msg
                and len(msg) < 140
            )
            self.result(
                400,
                {
                    "error": msg
                    if safe
                    else "操作失败，请检查来源、客户端位置或网络后重试"
                },
            )
            return
        self.result(200, answer)


class PanelServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def listen(app):
    port = 0
    try:
        old = json.loads((app.store.dir / "runtime.json").read_bytes()).get("ui")
        if type(old) is int and 1024 <= old <= 65535:
            port = old
    except (OSError, ValueError, AttributeError):
        pass
    try:
        server = PanelServer(("127.0.0.1", port), Panel)
    except OSError:
        server = PanelServer(("127.0.0.1", 0), Panel)
    server.app = app
    app.uiport = server.server_port
    app.publish()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def existing():
    try:
        runtime = json.loads((DATA / "runtime.json").read_bytes())
        if abs(psutil.Process(runtime["pid"]).create_time() - runtime["birth"]) < 1:
            return runtime
    except (OSError, ValueError, KeyError, psutil.Error):
        pass
    return None


def remote(r, body):
    c = http.client.HTTPConnection("127.0.0.1", r["ui"], timeout=8)
    try:
        c.request(
            "POST",
            "/api/command",
            json.dumps(body),
            {"Content-Type": "application/json", "X-AppRoute": r["token"]},
        )
        response = c.getresponse()
        result = json.loads(response.read())
        if response.status != 200:
            raise ValueError(result.get("error", "请求失败"))
    finally:
        c.close()


def open_panel(r):
    webbrowser.open("http://127.0.0.1:{ui}/#{token}".format(**r))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tray", action="store_true")
    parser.add_argument("--launch", choices=["ide", "web", "agy", "gemini"])
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--unregister", action="store_true")
    args = parser.parse_args()
    launch_request = {"op": "launch", "app": args.launch}
    if args.launch in ("gemini", "agy"):
        launch_request["directory"] = str(Path.cwd())
    if args.stop or args.unregister:
        r = existing()
        if r:
            remote(r, {"op": "exit"})
            with contextlib.suppress(psutil.NoSuchProcess):
                psutil.Process(r["pid"]).wait(90)
        if args.unregister:
            store = Store()
            if store.snapshot()["ide_shortcut"]:
                windows.edit_ide_shortcut(store, False)
            windows.remove_legacy_path()
            windows.native_host(False)
            windows.startup(False)

            def clear_integrations(d):
                d.update(
                    started=False,
                    autostart=False,
                    web_handoff=False,
                    browser_routing=False,
                    legacy_port=False,
                )
                for app in d["apps"].values():
                    app["enabled"] = False

            store.edit(clear_integrations)
        return
    data_key = hashlib.sha256(
        str(DATA.resolve()).casefold().encode("utf-8")
    ).hexdigest()[:20]
    mutex = win32event.CreateMutex(
        None, False, "Local\\AppRoute-" + USER_SID + "-" + data_key
    )
    if win32api.GetLastError() == 183:
        for _ in range(60):
            r = existing()
            if r:
                if args.launch:
                    remote(r, launch_request)
                elif not args.tray:
                    open_panel(r)
                return
            time.sleep(0.1)
        raise ValueError("后台正在启动，请稍后重试")
    windows.remove_legacy_path()
    store = Store()
    for p in store.dir.glob("run-*"):
        if p.is_dir() and not p.is_symlink() and not p.is_junction():
            shutil.rmtree(p, ignore_errors=True)
    app = App(store)
    server = listen(app)
    thread = threading.Thread(target=app.schedule, daemon=True)
    thread.start()
    def toggle_master():
        started = app.store.snapshot()["started"]
        app.action({"op": "master", "enabled": not started})

    icon = pystray.Icon(
        "AppRoute",
        Image.open(ASSETS / "assets/app.ico"),
        f"AppRoute {VERSION} · 应用代理",
        menu=pystray.Menu(
            pystray.MenuItem(
                "打开面板", lambda: open_panel(app.runtime()), default=True
            ),
            pystray.MenuItem(
                lambda _: "暂停全部代理"
                if app.store.snapshot()["started"]
                else "恢复全部代理",
                lambda: toggle_master(),
            ),
            pystray.MenuItem("重新检测节点", lambda: app.plan_refresh(True)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda: app.done.set()),
        ),
    )
    try:
        icon.run_detached()
        if args.launch:
            app.refresh()
            app.action(launch_request)
        elif not args.tray:
            open_panel(app.runtime())
        app.done.wait()
    finally:
        app.done.set()
        app.engine.stopping.set()
        server.shutdown()
        server.server_close()
        icon.stop()
        app.pool.shutdown(wait=True, cancel_futures=True)
        app.engine.close()
        mutex.Close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if "--stop" not in sys.argv and "--unregister" not in sys.argv:
            import ctypes

            detail = (
                str(exc)
                if type(exc) is ValueError
                else "无法启动，请检查本机权限、可用空间和安装目录。"
            )
            ctypes.windll.user32.MessageBoxW(None, detail, "AppRoute", 16)
        sys.exit(1)

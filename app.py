import concurrent.futures
import hashlib
import json
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path

import psutil
import yaml

from catalog import fetch, parse, read_file, safe_source_label
from engine import Engine
from storage import APP_NAMES, ASSETS, atomic, in_group, merge_source, prune_stale_refs
from version import REPO_URL, VERSION
import windows


class App:
    def __init__(self, store):
        self.store = store
        self.engine = Engine(store)
        self.serial = threading.RLock()
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.previews = {}
        self.logs = []
        self.sources_failed = {}
        self.token = secrets.token_urlsafe(32)
        self.uiport = 0
        self.done = threading.Event()
        self.lan = windows.lan_target()
        self.birth = psutil.Process().create_time()
        # Old releases allowed picking the GeminiAgyProxy shim as a custom client.
        legacy_bins = windows.legacy_proxy_dirs()
        stale = [
            a
            for a, opt in self.store.snapshot()["apps"].items()
            if opt["path"] and Path(opt["path"]).parent.resolve() in legacy_bins
        ]
        if stale:

            def clear_shims(data):
                for app in stale:
                    data["apps"][app]["path"] = ""

            self.store.edit(clear_shims)
        if windows.startup_enabled() != self.store.snapshot().get("autostart", False):
            actual_boot = windows.startup_enabled()
            self.store.edit(lambda d: d.update(autostart=actual_boot))
        self.paths = {}
        self.detect()

    def detect(self):
        d = self.store.snapshot()
        self.paths = {a: windows.command(a, o["path"]) for a, o in d["apps"].items()}
        self.agy_bypass = windows.unmanaged_agy(
            self.paths["agy"], d["apps"]["agy"]["port"]
        )
        self.lan = windows.lan_target()

    def log(self, message):
        self.logs = (
            [{"time": time.strftime("%H:%M:%S"), "message": message}] + self.logs
        )[:60]

    def runtime(self):
        d = self.store.snapshot()
        return dict(
            pid=os.getpid(),
            birth=self.birth,
            ui=self.uiport,
            token=self.token,
            lan=self.lan,
            handoff=d.get("browser_routing", False),
            apps={
                a: dict(
                    on=d["started"] and o["enabled"],
                    ready=bool(self.engine.target(a)),
                    port=o["port"],
                )
                for a, o in d["apps"].items()
            },
        )

    def publish(self):
        with self.engine.lock:
            atomic(self.store.dir / "runtime.json", json.dumps(self.runtime()).encode())

    def refresh(self, all_nodes=False):
        self.engine.refresh(all_nodes)
        self.publish()

    def plan_refresh(self, all_nodes=False):
        if self.done.is_set():
            return
        if self.pending and not self.pending.running() and not self.pending.done():
            self.pending.cancel()
        self.pending = self.pool.submit(self.refresh, all_nodes)

    def set_option(self, edit):
        with self.serial, self.engine.lock:
            self.engine.invalidate()
            self.store.edit(edit)
            self.publish()
        self.plan_refresh()

    def dashboard(self):
        d = self.store.snapshot()
        nodes = [
            {k: v for k, v in n.items() if k != "config"}
            | {"id": i, "protocol": n["config"]["type"]}
            for i, n in d["nodes"].items()
        ]
        apps = []
        for a, o in d["apps"].items():
            i = self.engine.current.get(a)
            n = d["nodes"].get(i, {})
            grp = d["groups"].get(o["group"] or d["default"], {})
            candidates = (
                sum(
                    1
                    for uid, node in d["nodes"].items()
                    if grp
                    and in_group(node, uid, grp)
                    and (not o["pin"] or o["pin"] == uid)
                )
                if grp
                else 0
            )
            apps.append(
                dict(
                    id=a,
                    name=APP_NAMES[a],
                    **o,
                    found=bool(self.paths[a]),
                    detectedPath=self.paths[a],
                    ready=bool(self.engine.target(a)),
                    node=n.get("name", ""),
                    nodeId=i or "",
                    country=n.get("country", ""),
                    ms=n.get("ms", 0),
                    groupName=grp.get("name", ""),
                    candidates=candidates,
                    googleRegion=self.engine.google.get(i, ("", 0))[0]
                    if a in ("agy", "ide", "web")
                    else "",
                    bypass=a == "agy"
                    and d["started"]
                    and o["enabled"]
                    and self.agy_bypass,
                    last=self.engine.observed.get(a, 0),
                )
            )
        recent_dirs = [
            p for p in d.get("recent_dirs", []) if isinstance(p, str) and Path(p).is_dir()
        ][:5]
        return dict(
            version=VERSION,
            repoUrl=REPO_URL,
            apps=apps,
            started=d["started"],
            defaultGroup=d["default"],
            groups=d["groups"],
            nodes=nodes,
            sources=[
                {
                    "id": k,
                    **{f: v.get(f) for f in ("name", "kind", "updated", "auto")},
                    "error": self.sources_failed.get(k, ""),
                }
                for k, v in d["sources"].items()
            ],
            lan=self.lan,
            checking=bool(self.pending and not self.pending.done()),
            autostart=d["autostart"],
            handoff=d.get("browser_routing", False),
            logs=self.logs,
            extension=str(ASSETS / "extension"),
            legacy=d.get("legacy_port", False),
            recentDirs=recent_dirs,
        )

    def import_preview(self, b):
        kind = b["kind"]
        origin = b.get("origin", "").strip()
        text = b.get("text", "")
        if kind == "url":
            text = fetch(origin)
        elif kind == "file":
            text = read_file(origin)
        elif kind == "legacy":
            origin = str(Path.home() / ".cc-switch/japan-proxy/config.yaml")
            text = read_file(origin)
        elif kind != "paste":
            raise ValueError("未知来源")
        result = parse(text, origin)
        consent = b.get("resolveTicket")
        if consent:
            old = self.previews.get(consent)
            if (
                not old
                or old[0]["refs"] != result["refs"]
                or old[1]["origin"] != origin
            ):
                raise ValueError("引用来源已变更，请重新预览")
            result = parse(text, origin, True)
        sid = b.get("sid") or secrets.token_hex(8)
        ticket = secrets.token_hex(16)
        alias = (
            b.get("name") or (safe_source_label(origin) if origin else "分享节点")
        )[:100]
        src = dict(
            name=alias,
            kind=kind,
            origin=origin,
            auto=kind == "url",
            refs=result["refs"],
            approved=result["refs"] if consent else [],
        )
        if kind == "legacy":
            config = yaml.safe_load(text)
            src["legacy_groups"] = {
                str(g["name"]): [str(x) for x in g.get("proxies", [])]
                for g in config.get("proxy-groups", [])
                if isinstance(g, dict) and "name" in g
            }
        self.previews = {
            k: v for k, v in self.previews.items() if time.monotonic() - v[-1] < 900
        }
        if len(self.previews) > 15:
            self.previews.pop(next(iter(self.previews)))
        self.previews[ticket] = (result, src, sid, time.monotonic())
        known = self.store.snapshot()["nodes"]
        return {
            "ticket": ticket,
            "refs": [safe_source_label(r) for r in result["refs"]],
            "resolved": bool(consent),
            "errors": result["errors"],
            "duplicates": result["duplicates"],
            "nodes": [
                dict(id=i, name=n["name"], protocol=n["type"], known=i in known)
                for i, n in result["nodes"].items()
            ],
        }

    def commit(self, ticket, ids):
        with self.serial:
            if ticket not in self.previews:
                raise ValueError("预览已过期，请重新导入")
            accepted = set(ids)
            result, src, sid, _ = self.previews[ticket]
            selected = {i: n for i, n in result["nodes"].items() if i in accepted}
            if not selected:
                raise ValueError("至少选择一个节点")
            if len(selected) != len(result["nodes"]):
                src["allow_ids"] = list(selected)

            def apply(d):
                merge_source(d, sid, src, selected)
                for name, names in src.get("legacy_groups", {}).items():
                    gid = (
                        "migration-"
                        + hashlib.sha256((sid + name).encode()).hexdigest()[:16]
                    )
                    d["groups"][gid] = {
                        "name": name,
                        "country": "JP" if name == "CCSWITCH-JAPAN" else "",
                        "members": [
                            i for i, n in selected.items() if n["name"] in names
                        ],
                    }

            proposed = self.store.snapshot()
            apply(proposed)
            self.engine.replace(proposed, apply)
            self.publish()
            self.previews.pop(ticket, None)
            self.log(f"已导入 {len(selected)} 个节点")
            self.plan_refresh()

    def update_source(self, sid):
        with self.serial:
            d = self.store.snapshot()
            src = d["sources"][sid]
            if src["kind"] == "paste":
                raise ValueError("粘贴来源不支持远程刷新")
            origin = src["origin"]
            raw = fetch(origin) if src["kind"] == "url" else read_file(origin)
            res = parse(raw, origin)
            if sorted(res["refs"]) != sorted(src.get("refs", src.get("approved", []))):
                raise ValueError("引用来源已变化，请重新预览后导入")
            if src.get("approved"):
                res = parse(raw, origin, True)
            selected = res["nodes"]
            if src.get("allow_ids"):
                selected = {k: v for k, v in selected.items() if k in src["allow_ids"]}
            if res["errors"]:
                raise ValueError("更新含无效节点，已保留旧版本")
            apply = lambda db: merge_source(db, sid, src, selected)
            apply(d)
            self.engine.replace(d, apply)
            self.publish()
            self.plan_refresh()
            self.sources_failed.pop(sid, None)
            self.log("节点来源已刷新")

    def schedule(self):
        last_net = None
        last_scan = 0
        attempts = {}
        last_detect = 0
        while not self.done.wait(2):
            try:
                if self.pending and self.pending.done():
                    if self.pending.exception():
                        self.log("检测未完成，请检查核心和配置后重试")
                    self.pending = None
                now = time.monotonic()
                net = tuple(
                    sorted(
                        (n, a.address)
                        for n, addrs in psutil.net_if_addrs().items()
                        for a in addrs
                        if a.family == 2
                    )
                )
                if net != last_net:
                    self.engine.invalidate()
                    self.publish()
                    last_scan = 0
                    last_net = net
                if now - last_detect > 30:
                    self.detect()
                    last_detect = now
                if not self.pending and now - last_scan > 45:
                    self.plan_refresh()
                    last_scan = now
                for sid, s in self.store.snapshot()["sources"].items():
                    if (
                        s.get("auto")
                        and time.time() - s["updated"] >= 86400
                        and now - attempts.get(sid, -99999) > 3600
                    ):
                        attempts[sid] = now
                        try:
                            self.update_source(sid)
                        except Exception:
                            self.sources_failed[sid] = "更新失败，已保留原版本"
            except Exception:
                self.log("后台检查暂不可用")

    def action(self, b):
        op = b["op"]
        a = b.get("app")
        db = self.store.snapshot()
        if op == "preview":
            return self.import_preview(b)
        if op == "commit":
            self.commit(b["ticket"], b["ids"])
        elif op in ("pickFile", "pickDirectory"):
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            try:
                if op == "pickDirectory":
                    recent = [
                        p
                        for p in db.get("recent_dirs", [])
                        if isinstance(p, str) and Path(p).is_dir()
                    ]
                    initial = recent[0] if recent else str(Path.home())
                    return {
                        "path": filedialog.askdirectory(
                            parent=root,
                            mustexist=True,
                            title="选择 CLI 工作目录",
                            initialdir=initial,
                        )
                    }
                return {
                    "path": filedialog.askopenfilename(
                        parent=root,
                        filetypes=[
                            ("配置或程序", "*.yaml *.yml *.exe *.cmd *.ps1"),
                            ("所有文件", "*.*"),
                        ],
                    )
                }
            finally:
                root.destroy()
        elif op == "clashFiles":
            base = (
                Path(os.environ["APPDATA"])
                / "io.github.clash-verge-rev.clash-verge-rev"
            )
            idx = yaml.safe_load(read_file(base / "profiles.yaml")) or {}
            result = []
            for i in idx.get("items", []):
                if i.get("type") not in ("remote", "local"):
                    continue
                p = (base / "profiles" / str(i.get("file", ""))).resolve()
                if p.parent == (base / "profiles").resolve() and p.is_file():
                    result.append({"name": i.get("name") or p.stem, "path": str(p)})
            return {"items": result}
        elif op == "enable":
            if a not in APP_NAMES:
                raise ValueError("未知应用")
            enabled = bool(b["enabled"])
            if a == "ide":
                windows.edit_ide_shortcut(self.store, enabled)

            def update(d):
                d["apps"][a]["enabled"] = enabled
                if enabled:
                    d["started"] = True

            self.set_option(update)
        elif op == "master":
            self.set_option(lambda d: d.update(started=bool(b["enabled"])))
        elif op == "legacyPort":
            try:
                self.engine.set_legacy(bool(b["enabled"]))
            except OSError:
                raise ValueError("17890 已被占用，请先在原工具中释放该端口")
            self.set_option(lambda d: d.update(legacy_port=bool(b["enabled"])))
        elif op == "route":
            gid = b.get("group", "")
            uid = b.get("pin", "")
            if (gid and gid not in db["groups"]) or (uid and uid not in db["nodes"]):
                raise ValueError("分组或节点不存在")
            if a == "default":
                if not gid:
                    raise ValueError("请选择默认组")
                self.set_option(lambda d: d.update(default=gid))
            else:
                self.set_option(lambda d: d["apps"][a].update(group=gid, pin=uid))
        elif op == "group":
            gid = b.get("id") or secrets.token_hex(8)
            g = b["group"]
            name = g["name"].strip()[:100]
            country = g.get("country", "").strip().upper()
            if not name or (
                country
                and (
                    len(country) != 2 or not country.isascii() or not country.isalpha()
                )
            ):
                raise ValueError("请填写组名和有效的两位国家代码")
            members = g.get("members")
            value = {k: str(g.get(k, "")) for k in ("source", "tag", "protocol")}
            value.update(
                name=name,
                country=country,
                members=None
                if members is None
                else list(dict.fromkeys(i for i in members if i in db["nodes"])),
                favorite=bool(g.get("favorite")),
            )
            self.set_option(lambda d: d["groups"].update({gid: value}))
        elif op == "deleteGroup":
            gid = b["id"]
            if gid == db["default"] or any(
                o["group"] == gid for o in db["apps"].values()
            ):
                raise ValueError("请先切换正在使用此组的应用或默认策略")
            self.set_option(lambda d: d["groups"].pop(gid))
        elif op == "mark":

            def mark(d):
                for uid in b["ids"]:
                    if uid not in d["nodes"]:
                        continue
                    if "favorite" in b:
                        d["nodes"][uid]["favourite"] = bool(b["favorite"])
                    if "tags" in b:
                        d["nodes"][uid]["tags"] = list(
                            dict.fromkeys(
                                t.strip()[:40] for t in b["tags"] if t.strip()
                            )
                        )

            self.set_option(mark)
        elif op == "deleteNodes":
            target_ids = set(b.get("ids") or [])
            if not target_ids:
                raise ValueError("请先选择要删除的节点")

            def remove_nodes(d):
                removed = 0
                for uid in list(target_ids):
                    if uid in d["nodes"]:
                        del d["nodes"][uid]
                        removed += 1
                if not removed:
                    raise ValueError("未找到可删除的节点")
                for src in d["sources"].values():
                    if "allow_ids" in src:
                        src["allow_ids"] = [
                            i for i in src["allow_ids"] if i not in target_ids
                        ]
                prune_stale_refs(d)

            with self.serial:
                proposed = self.store.snapshot()
                remove_nodes(proposed)
                self.engine.replace(proposed, remove_nodes)
                self.publish()
            self.log(f"已删除 {len(target_ids)} 个节点")
            self.plan_refresh()
        elif op == "probeNode":
            uid = b.get("id", "")
            result = self.engine.probe_node(uid)
            self.publish()
            return result
        elif op == "rotate":
            result = self.engine.rotate(a)
            self.publish()
            self.log(f"{APP_NAMES[a]} 已切换出口至 {result['name']}")
            return result
        elif op == "diagnose":
            result = self.engine.diagnose(a)
            self.publish()
            return result
        elif op == "redetect":
            self.detect()
            self.log("已重新扫描本机客户端")
        elif op == "clearLogs":
            self.logs = []
        elif op == "scan":
            self.plan_refresh(True)
        elif op == "refresh":
            self.update_source(b["id"])
        elif op == "autoSource":
            self.store.edit(
                lambda d: d["sources"][b["id"]].update(auto=bool(b["enabled"]))
            )
        elif op == "removeSource":
            sid = b["id"]

            def remove(d):
                del d["sources"][sid]
                for uid, n in list(d["nodes"].items()):
                    if sid in n["sources"]:
                        n["sources"].remove(sid)
                    if not n["sources"]:
                        del d["nodes"][uid]
                prune_stale_refs(d)

            with self.serial:
                proposed = self.store.snapshot()
                remove(proposed)
                self.engine.replace(proposed, remove)
                self.publish()
            self.plan_refresh()
        elif op == "launch":
            if db["apps"][a]["enabled"] and not db["started"]:
                raise ValueError("代理已暂停，请先恢复代理再从此入口打开")
            if db["started"] and db["apps"][a]["enabled"] and not self.engine.target(a):
                raise ValueError("还没有符合条件的可用出口")
            directory = b.get("directory")
            windows.launch(
                a, db, b.get("url", "https://gemini.google.com/app"), directory
            )
            if a in ("gemini", "agy") and directory:
                resolved = str(Path(directory).resolve())

                def remember_dir(d):
                    items = [
                        p
                        for p in d.get("recent_dirs", [])
                        if isinstance(p, str)
                        and p.casefold() != resolved.casefold()
                        and Path(p).is_dir()
                    ]
                    d["recent_dirs"] = [resolved, *items][:5]

                self.store.edit(remember_dir)
        elif op == "path":
            p = b.get("path", "")
            if p and not windows.command(a, p):
                raise ValueError("请选择对应客户端的可执行文件")
            self.store.edit(lambda d: d["apps"][a].update(path=p))
            self.detect()
        elif op == "handoff":
            if b["enabled"]:
                windows.native_host(True)
            self.set_option(
                lambda d: d.update(
                    browser_routing=bool(b["enabled"]), web_handoff=False
                )
            )
        elif op == "startup":
            windows.startup(bool(b["enabled"]))
            self.store.edit(lambda d: d.update(autostart=bool(b["enabled"])))
        elif op == "openExtensions":
            path = windows.command("web", db["apps"]["web"]["path"])
            if not path:
                raise ValueError("请先安装 Chrome 或 Edge 浏览器")
            ext_url = (
                "edge://extensions"
                if Path(path).name.lower() == "msedge.exe"
                else "chrome://extensions"
            )
            subprocess.Popen([path, ext_url])
            os.startfile(str(ASSETS / "extension"))
        elif op == "exit":
            self.done.set()
        else:
            raise ValueError("不支持的操作")
        return {"ok": True}

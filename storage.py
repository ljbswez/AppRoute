import copy
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import win32crypt

from catalog import guess_country

APP_NAMES = {
    "gemini": "Gemini CLI",
    "agy": "Antigravity CLI",
    "ide": "Antigravity IDE",
    "web": "Gemini 网页",
}
DATA = Path(
    os.environ.get("APPROUTE_DATA_DIR")
    or Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    / "AppRoute"
    / "Data"
)
ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
INSTALL = Path(sys.executable).parent if getattr(sys, "frozen", False) else ASSETS


def atomic(path, raw):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def initial():
    return dict(
        version=1,
        nodes={},
        sources={},
        groups={"default": {"name": "日本", "country": "JP", "members": None}},
        default="default",
        apps={
            a: {"enabled": False, "group": "", "pin": "", "port": 0, "path": ""}
            for a in APP_NAMES
        },
        started=False,
        autostart=False,
        web_handoff=False,
        ide_shortcut=None,
        links={},
        legacy_port=False,
        recent_dirs=[],
    )


class Store:
    def __init__(self, directory=DATA):
        self.dir = directory
        self.file = directory / "library.dpapi"
        self.lock = threading.RLock()
        if self.file.exists():
            raw = win32crypt.CryptUnprotectData(
                self.file.read_bytes(), None, None, None, 0
            )[1]
            self.data = json.loads(raw)
            if self.data.get("version") != 1:
                raise ValueError("版本不支持，请保留原数据库")
        else:
            self.data = initial()

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def edit(self, fn):
        with self.lock:
            updated = copy.deepcopy(self.data)
            result = fn(updated)
            raw = json.dumps(updated, ensure_ascii=False, allow_nan=False).encode()
            atomic(
                self.file,
                win32crypt.CryptProtectData(raw, "AppRoute", None, None, None, 0),
            )
            self.data = updated
            return result


def country_groups(db, countries):
    existing = {
        g.get("country")
        for g in db["groups"].values()
        if g.get("members") is None
        and not any(g.get(k) for k in ("source", "tag", "protocol", "favorite"))
    }
    for code in sorted(set(countries) - existing):
        if code and len(code) == 2 and code.isascii() and code.isalpha():
            db["groups"].setdefault(
                "country-" + code, dict(name=code, country=code, members=None)
            )


def prune_stale_refs(db):
    nodes = db["nodes"]
    sources = db["sources"]
    for opt in db["apps"].values():
        if opt.get("pin") and opt["pin"] not in nodes:
            opt["pin"] = ""
    for g in db["groups"].values():
        if g.get("members") is not None:
            g["members"] = [uid for uid in g["members"] if uid in nodes]
        if g.get("source") and g["source"] not in sources:
            g["source"] = ""


def merge_source(db, sid, source, selected, partial=False):
    if not selected:
        raise ValueError("未选中有效节点，原配置已保留")
    for uid, n in selected.items():
        record = db["nodes"].setdefault(
            uid,
            {
                "favourite": False,
                "tags": [],
                "sources": [],
                "country": "",
                "checked": 0,
                "ms": 0,
            },
        )
        record.update(config=n, name=n["name"], hint=guess_country(n["name"]))
        if sid not in record["sources"]:
            record["sources"].append(sid)
    if not partial:
        for uid, n in list(db["nodes"].items()):
            if sid in n["sources"] and uid not in selected:
                n["sources"].remove(sid)
                if not n["sources"]:
                    del db["nodes"][uid]
    db["sources"][sid] = {**source, "updated": int(time.time())}
    prune_stale_refs(db)
    country_groups(db, [n.get("hint", "") for n in db["nodes"].values()])


def in_group(n, uid, g):
    return (
        (g.get("members") is None or uid in g["members"])
        and (not g.get("favorite") or n.get("favourite"))
        and (not g.get("tag") or g["tag"] in n.get("tags", []))
        and (not g.get("source") or g["source"] in n["sources"])
        and (not g.get("protocol") or g["protocol"] == n["config"]["type"])
    )

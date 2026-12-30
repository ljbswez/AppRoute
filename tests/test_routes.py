import http.client
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import App
from catalog import guess_country, parse
from engine import own_peer
from main import listen
from storage import Store
from version import VERSION, check_sync, extract_changelog


class Routes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.app = App(self.store)
        self.server = listen(self.app)
        self.addCleanup(self.finish)

    def finish(self):
        self.app.done.set()
        self.app.engine.stopping.set()
        self.app.pool.shutdown(wait=True, cancel_futures=True)
        self.server.shutdown()
        self.server.server_close()
        self.app.engine.close()
        self.tmp.cleanup()

    def call(self, payload=None, token=None, origin=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-AppRoute"] = token
        if origin:
            headers["Origin"] = origin
        try:
            c.request(
                "POST" if payload else "GET",
                "/api/command" if payload else "/api/state",
                json.dumps(payload) if payload else None,
                headers,
            )
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def test_panel_and_dpapi(self):
        self.assertEqual(self.call()[0], 403)
        self.assertEqual(
            self.call(token=self.app.token, origin="https://example.org")[0], 403
        )
        self.assertEqual(len(self.call(token=self.app.token)[1]["apps"]), 4)
        status, p = self.call(
            {
                "op": "preview",
                "kind": "paste",
                "text": "http://qa:fixture-secret@127.0.0.1:1#Tokyo",
            },
            self.app.token,
        )
        self.assertEqual(status, 200)
        status, _ = self.call(
            {"op": "commit", "ticket": p["ticket"], "ids": [p["nodes"][0]["id"]]},
            self.app.token,
        )
        self.assertEqual(status, 200)
        self.assertNotIn(b"fixture-secret", self.store.file.read_bytes())
        self.assertNotIn("fixture-secret", json.dumps(self.app.dashboard()))
        self.assertEqual(len(Store(self.store.dir).snapshot()["nodes"]), 1)

    def test_groups_reconnect_and_core_auth(self):
        base = "http://127.0.0.1:"
        preview = self.app.import_preview(
            {
                "kind": "paste",
                "text": base
                + "1#Tokyo\n"
                + base
                + "2#Osaka\n"
                + base
                + "3#Tokyo-other",
            }
        )
        ids = [n["id"] for n in preview["nodes"]]
        self.app.commit(preview["ticket"], ids)
        self.app.pending.result(12)
        e = self.app.engine
        core = e.core
        c = http.client.HTTPConnection("127.0.0.1", core.ports["web"], timeout=3)
        c.request("CONNECT", "example.org:443")
        r = c.getresponse()
        self.assertEqual(r.status, 407)
        c.close()

        def configure(d):
            d["started"] = True
            d["groups"]["default"]["members"] = ids[:2]
            d["apps"]["web"]["enabled"] = True

        self.store.edit(configure)
        with patch.object(
            core, "probe", side_effect=lambda uid: ("JP" if uid == ids[1] else "US", 20)
        ):
            e.refresh()
        self.assertEqual(e.current["web"], ids[1])
        self.assertIsNone(e.target("ide"))
        self.store.edit(lambda d: d["apps"]["ide"].update(enabled=True))
        e.current["ide"] = ids[0]
        with (
            patch.object(core, "probe", return_value=("JP", 10)),
            patch.object(
                core,
                "google_region",
                side_effect=lambda uid: "JP" if uid == ids[1] else "US",
            ),
        ):
            e.refresh()
            self.assertEqual(e.current["ide"], ids[1])
            self.assertEqual(e.current["web"], ids[1])
        self.store.edit(lambda d: d["apps"]["ide"].update(enabled=False))
        with patch.object(
            core, "probe", side_effect=lambda uid: ("JP" if uid == ids[2] else "US", 20)
        ):
            e.refresh()
        self.assertIsNone(e.target("web"))
        # Verify the Windows socket-owner check and fail-closed public endpoint.
        port = self.store.snapshot()["apps"]["web"]["port"]
        with socket.create_connection(("127.0.0.1", port), 3) as s:
            self.assertTrue(own_peer(s.getsockname()[1], port))
            self.assertIn(b"503", s.recv(200))

    def test_provider_consent_and_identity(self):
        base = self.store.dir
        (base / "nodes.yaml").write_text(
            "proxies: [{name: Japan, type: http, server: localhost, port: 1}]"
        )
        spec = "proxy-providers: {source: {type: file, path: nodes.yaml}}"
        p = parse(spec, str(base / "config.yaml"))
        self.assertEqual(p["nodes"], {})
        q = parse(spec, str(base / "config.yaml"), True)
        new = parse("http://localhost:1#Osaka")
        self.assertEqual(list(q["nodes"]), list(new["nodes"]))
        with self.assertRaises(ValueError):
            parse(
                "proxy-providers: {x: {type: http, url: 'file:///test'}}",
                "https://example.org/list",
            )

    def test_refresh_reconciliation_and_rollback(self):
        source = self.store.dir / "subscription.yaml"
        source.write_text("http://127.0.0.1:1#Tokyo\nhttp://127.0.0.1:2#US")
        p = self.app.import_preview({"kind": "file", "origin": str(source)})
        ids = [n["id"] for n in p["nodes"]]
        self.app.commit(p["ticket"], ids)
        self.app.pending.result(15)
        sid = next(iter(self.store.snapshot()["sources"]))
        self.assertIn("country-US", self.store.snapshot()["groups"])
        self.store.edit(lambda d: d["nodes"][ids[0]].update(tags=["keep"]))
        source.write_text("http://127.0.0.1:1#Osaka")
        self.app.update_source(sid)
        self.app.pending.result(15)
        d = self.store.snapshot()
        self.assertEqual(list(d["nodes"]), ids[:1])
        self.assertEqual(d["nodes"][ids[0]]["tags"], ["keep"])
        previous = self.app.engine.core
        source.write_text("bad data")
        with self.assertRaises(ValueError):
            self.app.update_source(sid)
        self.assertIs(previous, self.app.engine.core)
        source.write_text("http://127.0.0.1:3#SG")
        with patch.object(self.store, "edit", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.app.update_source(sid)
        self.assertIs(previous, self.app.engine.core)
        self.assertEqual(d, self.store.snapshot())
        previous.process.kill()
        previous.process.wait(5)
        self.app.refresh()
        self.assertIsNot(previous, self.app.engine.core)

    def test_delete_nodes_cleans_stale_pins_and_group_members(self):
        preview = self.app.import_preview(
            {
                "kind": "paste",
                "text": "http://127.0.0.1:1#Tokyo\nhttp://127.0.0.1:2#Osaka",
            }
        )
        ids = [n["id"] for n in preview["nodes"]]
        self.app.commit(preview["ticket"], ids)
        self.app.pending.result(15)
        self.app.action(
            {
                "op": "group",
                "id": "manual-jp",
                "group": {"name": "手动日本", "country": "JP", "members": ids},
            }
        )
        self.app.action({"op": "route", "app": "web", "group": "manual-jp", "pin": ids[0]})
        self.app.action({"op": "deleteNodes", "ids": [ids[0]]})
        self.app.pending.result(15)
        snap = self.store.snapshot()
        self.assertNotIn(ids[0], snap["nodes"])
        self.assertIn(ids[1], snap["nodes"])
        self.assertEqual(snap["apps"]["web"]["pin"], "")
        self.assertEqual(snap["groups"]["manual-jp"]["members"], [ids[1]])
        # Stale IDs in batch mark must not raise KeyError.
        self.app.action({"op": "mark", "ids": [ids[0], ids[1]], "favorite": True})
        self.assertTrue(self.store.snapshot()["nodes"][ids[1]]["favourite"])

    def test_probe_rotate_and_diagnose(self):
        preview = self.app.import_preview(
            {
                "kind": "paste",
                "text": "http://127.0.0.1:1#Tokyo-A\nhttp://127.0.0.1:2#Tokyo-B",
            }
        )
        ids = [n["id"] for n in preview["nodes"]]
        self.app.commit(preview["ticket"], ids)
        self.app.pending.result(15)
        e = self.app.engine
        core = e.core
        with patch.object(core, "probe", return_value=("JP", 42)):
            probed = self.app.action({"op": "probeNode", "id": ids[0]})
        self.assertEqual(probed["country"], "JP")
        self.assertEqual(probed["ms"], 42)
        self.store.edit(
            lambda d: (
                d.update(started=True),
                d["apps"]["web"].update(enabled=True),
                d["apps"]["ide"].update(enabled=True),
            )
        )
        with (
            patch.object(core, "probe", return_value=("JP", 35)),
            patch.object(core, "google_region", return_value="JP"),
        ):
            e.refresh()
        first = e.current["web"]
        other = ids[1] if first == ids[0] else ids[0]
        with patch.object(core, "probe", return_value=("JP", 28)):
            rotated = self.app.action({"op": "rotate", "app": "web"})
        self.assertEqual(rotated["id"], other)
        self.assertEqual(e.current["web"], other)
        # Pinned app should refuse rotation with a clear message.
        self.store.edit(lambda d: d["apps"]["web"].update(pin=other))
        with self.assertRaises(ValueError):
            self.app.action({"op": "rotate", "app": "web"})
        with (
            patch.object(core, "probe", return_value=("JP", 31)),
            patch.object(core, "google_diagnose", return_value=(401, "JP")),
        ):
            diag = self.app.action({"op": "diagnose", "app": "ide"})
        self.assertTrue(diag["ok"])
        self.assertEqual(diag["googleUserinfoStatus"], 401)
        self.assertEqual(diag["googleRegion"], "JP")
        with (
            patch.object(core, "probe", return_value=("JP", 31)),
            patch.object(core, "google_diagnose", return_value=(403, "")),
        ):
            bad_diag = self.app.action({"op": "diagnose", "app": "ide"})
        self.assertFalse(bad_diag["ok"])
        self.assertEqual(bad_diag["googleUserinfoStatus"], 403)

    def test_version_recent_dirs_country_hints_and_error_surface(self):
        status, dash = self.call(token=self.app.token)
        self.assertEqual(status, 200)
        self.assertEqual(dash["version"], VERSION)
        self.assertEqual(dash["recentDirs"], [])
        project = Path(self.tmp.name) / "my-proj"
        project.mkdir()
        with patch("app.windows.launch") as mock_launch:
            self.app.action({"op": "launch", "app": "gemini", "directory": str(project)})
            mock_launch.assert_called_once()
        self.assertEqual(self.app.dashboard()["recentDirs"], [str(project.resolve())])
        # Verify numeric-leading authored ValueError (e.g. 17890 port conflict) is surfaced.
        with patch.object(self.app.engine, "set_legacy", side_effect=OSError("in use")):
            code, body = self.call(
                {"op": "legacyPort", "enabled": True}, self.app.token
            )
        self.assertEqual(code, 400)
        self.assertIn("17890", body["error"])
        # Verify extended country hints.
        self.assertEqual(guess_country("狮城高速节点"), "SG")
        self.assertEqual(guess_country("法兰克福 01"), "DE")
        self.assertEqual(guess_country("圣何塞原生"), "US")
        self.assertEqual(guess_country("首尔 BGP"), "KR")
        # Verify version sync and changelog extraction for automated releases.
        repo_root = Path(__file__).resolve().parents[1]
        self.assertEqual(check_sync(repo_root), VERSION)
        notes = extract_changelog(repo_root, VERSION)
        self.assertIn(f"AppRoute v{VERSION}", notes)
        self.assertIn(f"AppRoute-Setup-{VERSION}-x64.exe", notes)

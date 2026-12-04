"""Run the released exe and Chromium UI in disposable profiles (no provider credentials)."""

import argparse
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request
import psutil

from websockets.sync.client import connect


def wait(fn, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            value = fn()
            if value:
                return value
        except (FileNotFoundError, ConnectionError, OSError, ValueError):
            pass
        time.sleep(0.15)
    raise TimeoutError("condition did not become ready")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("setup", type=Path)
    args.add_argument("--upstream", type=int)
    opts = args.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        payload = root / "program"
        subprocess.run(
            [str(opts.setup.resolve()), "/silent", "/extract=" + str(payload)],
            check=True,
            timeout=45,
        )
        env = {**os.environ, "LOCALAPPDATA": str(root / "local")}
        proc = subprocess.Popen([str(payload / "AppRoute.exe"), "--tray"], env=env)
        chrome = None
        try:
            runtime = root / "local/AppRoute/Data/runtime.json"
            r = wait(lambda: json.loads(runtime.read_bytes()))
            base = "http://127.0.0.1:" + str(r["ui"])

            def api(body=None):
                c = http.client.HTTPConnection("127.0.0.1", r["ui"], timeout=30)
                try:
                    c.request(
                        "POST" if body else "GET",
                        "/api/command" if body else "/api/state",
                        json.dumps(body) if body else None,
                        {"X-AppRoute": r["token"], "Content-Type": "application/json"},
                    )
                    res = c.getresponse()
                    data = json.loads(res.read())
                    if res.status != 200:
                        raise RuntimeError(data.get("error", "command failed"))
                    return data
                finally:
                    c.close()

            assert len(api()["apps"]) == 4
            browser = next(
                Path(os.environ[v]) / "Google/Chrome/Application/chrome.exe"
                for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
                if (
                    Path(os.environ[v]) / "Google/Chrome/Application/chrome.exe"
                ).exists()
            )
            profile = root / "chrome"
            chrome = subprocess.Popen(
                [
                    str(browser),
                    "--headless=new",
                    "--no-first-run",
                    "--disable-gpu",
                    "--disable-background-networking",
                    "--disable-extensions",
                    "--host-resolver-rules=MAP gemini.google.com ~NOTFOUND",
                    "--user-data-dir=" + str(profile),
                    "--remote-debugging-port=0",
                    base + "/#" + r["token"],
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            cdp = wait(
                lambda: (profile / "DevToolsActivePort").read_text().splitlines()[0]
            )
            tabs = wait(
                lambda: json.loads(
                    urllib.request.urlopen(
                        "http://127.0.0.1:" + cdp + "/json/list"
                    ).read()
                )
            )
            with connect(
                next(t["webSocketDebuggerUrl"] for t in tabs if t["type"] == "page"),
                proxy=None,
            ) as ws:
                seq = 0

                def call(method, params):
                    nonlocal seq
                    seq += 1
                    ws.send(json.dumps(dict(id=seq, method=method, params=params)))
                    while True:
                        msg = json.loads(ws.recv(timeout=10))
                        if msg.get("id") == seq:
                            if "error" in msg:
                                raise RuntimeError(msg["error"])
                            return msg["result"]

                def js(s):
                    result = call(
                        "Runtime.evaluate", {"expression": s, "returnByValue": True}
                    )
                    if "exceptionDetails" in result:
                        raise RuntimeError("UI JavaScript failed")
                    return result["result"].get("value")

                wait(lambda: js("document.querySelectorAll('.card').length===4"))
                js(
                    "document.querySelector('[data-act=import]').click();document.querySelector('#kind').value='paste';document.querySelector('#kind').dispatchEvent(new Event('change'));"
                )
                js(
                    "document.querySelector('#raw').value='http://127.0.0.1:"
                    + str(opts.upstream or 1)
                    + "#Tokyo-QA';document.querySelector('#preview').click()"
                )
                wait(lambda: js("!!document.querySelector('#accept')"))
                js("document.querySelector('#accept').click()")
                wait(
                    lambda: js(
                        "document.querySelector('#table')?.innerText.includes('Tokyo-QA')"
                    )
                )
                js("document.querySelector('#prefs').click()")
                assert js("!!document.querySelector('#legacyPort')")
                js(
                    "document.querySelector('#dismiss').click();document.querySelector('[data-page=overview]').click()"
                )
                call(
                    "Emulation.setDeviceMetricsOverride",
                    dict(width=390, height=844, deviceScaleFactor=1, mobile=True),
                )
                assert js("document.documentElement.scrollWidth<=390")
                call(
                    "Emulation.setEmulatedMedia",
                    {"features": [{"name": "prefers-color-scheme", "value": "dark"}]},
                )
                assert js(
                    "getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()==='#101916'"
                )
                assert js("document.querySelectorAll('.card .appIcon').length===4")
                assert js(
                    "document.querySelector('#browserTab').target==='_blank' && document.querySelector('#browserTab').href==='https://gemini.google.com/app'"
                )
                panel_context = call("Target.getTargetInfo", {})["targetInfo"].get(
                    "browserContextId"
                )
                # Use a local destination after checking the production URL above;
                # the second tab should share the test profile's cookie jar.
                call(
                    "Runtime.evaluate",
                    {
                        "expression": "document.cookie='profilecheck=ok; SameSite=Lax';const link=document.querySelector('#browserTab');link.href='/style.css';link.click()",
                        "userGesture": True,
                    },
                )
                child = wait(
                    lambda: next(
                        (
                            t
                            for t in call("Target.getTargets", {})["targetInfos"]
                            if t["type"] == "page" and t["url"] == base + "/style.css"
                        ),
                        None,
                    )
                )
                assert child.get("browserContextId") == panel_context
                targets = json.loads(
                    urllib.request.urlopen(
                        "http://127.0.0.1:" + cdp + "/json/list"
                    ).read()
                )
                next_tab = next(t for t in targets if t["id"] == child["targetId"])
                with connect(next_tab["webSocketDebuggerUrl"], proxy=None) as check:
                    check.send(
                        json.dumps(
                            {
                                "id": 1,
                                "method": "Runtime.evaluate",
                                "params": {
                                    "expression": "document.cookie.includes('profilecheck=ok')",
                                    "returnByValue": True,
                                },
                            }
                        )
                    )
                    assert json.loads(check.recv(timeout=5))["result"]["result"][
                        "value"
                    ]
            print(
                "installer extraction, packaged service, import UI, mobile width and dark mode passed",
                flush=True,
            )
            project = root / "local tools [1] & project"
            project.mkdir()
            fixture = root / "gemini.cmd"
            fixture.write_bytes(
                b"@echo off\r\nwhoami.exe > identity.txt\r\ntype marker.txt > result.txt\r\n"
            )
            (project / "marker.txt").write_bytes(b"packaged local tool\r\n")
            api({"op": "path", "app": "gemini", "path": str(fixture)})
            api({"op": "launch", "app": "gemini", "directory": str(project)})
            shell = wait(
                lambda: next(
                    (
                        p
                        for p in psutil.Process(proc.pid).children()
                        if p.name().lower() == "powershell.exe"
                        and "-NoExit" in p.cmdline()
                    ),
                    None,
                )
            )
            try:
                wait(
                    lambda: (
                        (project / "result.txt").read_bytes()
                        == (project / "marker.txt").read_bytes()
                    )
                )
                assert (project / "identity.txt").stat().st_size and shell.is_running()
                print(
                    "packaged panel opened an interactive PowerShell, ran a native tool and retained the prompt"
                )
            finally:
                shell.terminate()
                shell.wait(10)
            if opts.upstream:
                api({"op": "enable", "app": "web", "enabled": True})

                def ready():
                    a = next(a for a in api()["apps"] if a["id"] == "web")
                    return a if a["ready"] else None

                a = wait(ready, 100)
                assert a["country"] == "JP"
                conn = http.client.HTTPSConnection("127.0.0.1", a["port"], timeout=20)
                try:
                    conn.set_tunnel("www.cloudflare.com", 443)
                    conn.request(
                        "GET", "/cdn-cgi/trace", headers={"Host": "www.cloudflare.com"}
                    )
                    response = conn.getresponse()
                    assert response.status == 200 and b"loc=JP" in response.read()
                finally:
                    conn.close()
                api({"op": "master", "enabled": False})
                with socket.create_connection(("127.0.0.1", a["port"]), 3) as s:
                    assert b"503" in s.recv(512)
                print(
                    "JP verified through the packaged app endpoint, pause returned 503",
                    flush=True,
                )
            api({"op": "exit"})
            assert proc.wait(25) == 0
            # Use disposable client records to exercise quoted arguments and proxy
            # environment propagation without logging into a provider or editing PATH.
            import sys, struct

            r["pid"] = os.getpid()
            r["birth"] = psutil.Process().create_time()
            r["apps"]["agy"].update(on=True, ready=True, port=23456)
            runtime.write_text(json.dumps(r))
            (runtime.parent / "clients.json").write_text(
                json.dumps({"agy": sys.executable})
            )
            exe = payload / "bin/agy.exe"
            expected = "directory with spaces"
            output = subprocess.check_output(
                [
                    str(exe),
                    "-c",
                    "import sys,os;print(os.environ['HTTPS_PROXY'],sys.argv[1])",
                    expected,
                ],
                env=env,
                timeout=10,
            )
            assert output.decode().strip() == "http://127.0.0.1:23456 " + expected
            r["apps"]["agy"]["ready"] = False
            runtime.write_text(json.dumps(r))
            refused = subprocess.run(
                [str(exe), "--version"], env=env, capture_output=True, timeout=10
            )
            assert refused.returncode != 0 and not refused.stdout
            msg = b'{"action":"status"}'
            out = subprocess.check_output(
                [str(payload / "bin/AppRouteBridge.exe")],
                env=env,
                input=struct.pack("<I", len(msg)) + msg,
                timeout=10,
            )
            assert json.loads(out[4:])["enabled"] is False
            print(
                "packaged CLI arguments, proxy environment, unavailable-route refusal and native host status passed"
            )
        finally:
            if chrome:
                chrome.terminate()
                chrome.wait(8)
            if proc.poll() is None:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()

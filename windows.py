import contextlib
import ctypes
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
import winreg
from pathlib import Path

import psutil
import pythoncom
import win32com.client
import win32api
import win32con
import win32profile
import win32security

from storage import ASSETS, DATA, INSTALL, atomic


def expand(text):
    return Path(os.path.expandvars(text))


def legacy_proxy_dirs():
    return {
        (INSTALL / "bin").resolve(),
        expand("%LOCALAPPDATA%/Programs/AppRoute/bin").resolve(),
        expand("%LOCALAPPDATA%/Programs/GeminiAgyProxy/bin").resolve(),
    }


def command(app, custom=""):
    aliases = {
        "agy": ["agy.exe", "agy.cmd"],
        "gemini": ["gemini.exe", "gemini.cmd", "gemini.ps1"],
        "ide": ["Antigravity.exe"],
        "web": ["chrome.exe", "msedge.exe"],
    }[app]
    proxy_bins = legacy_proxy_dirs()
    paths = [Path(custom)] if custom else []
    if not custom:
        for entry in os.get_exec_path():
            folder = expand(entry.strip('"'))
            if folder.is_absolute():
                paths.extend(folder / name for name in aliases)
        candidates = {
            "agy": ["%LOCALAPPDATA%/agy/bin/agy.exe"],
            "gemini": ["%APPDATA%/npm/gemini.cmd"],
            "ide": [
                "%LOCALAPPDATA%/Programs/antigravity/Antigravity.exe",
                "%ProgramFiles%/Antigravity/Antigravity.exe",
            ],
            "web": [
                "%ProgramFiles%/Google/Chrome/Application/chrome.exe",
                "%ProgramFiles(x86)%/Google/Chrome/Application/chrome.exe",
                "%LOCALAPPDATA%/Google/Chrome/Application/chrome.exe",
                "%ProgramFiles%/Microsoft/Edge/Application/msedge.exe",
                "%ProgramFiles(x86)%/Microsoft/Edge/Application/msedge.exe",
                "%LOCALAPPDATA%/Microsoft/Edge/Application/msedge.exe",
            ],
        }[app]
        paths.extend(map(expand, candidates))
        for exe_name in aliases:
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                key = (
                    r"Software\Microsoft\Windows\CurrentVersion\App Paths"
                    + "\\"
                    + exe_name
                )
                with contextlib.suppress(FileNotFoundError, PermissionError):
                    with winreg.OpenKey(hive, key) as entry:
                        value, _ = winreg.QueryValueEx(entry, "")
                        if isinstance(value, str):
                            paths.append(expand(value.strip('"')))
    for p in paths:
        if (
            p.is_absolute()
            and p.is_file()
            and p.name.lower() in [a.lower() for a in aliases]
            and p.parent.resolve() not in proxy_bins
            and p.resolve().parent not in proxy_bins
        ):
            return str(p.resolve())
    return ""


def unmanaged_agy(path, port):
    expected = f"http://127.0.0.1:{port}"
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            if (proc.info["name"] or "").lower() == "agy.exe" and os.path.normcase(
                proc.info["exe"] or ""
            ) == os.path.normcase(path or ""):
                env = {k.upper(): v for k, v in proc.environ().items()}
                if env.get("HTTPS_PROXY", "").rstrip("/") != expected:
                    return True
        except (psutil.Error, OSError):
            continue
    return False


def proxy_settings(port, extra=""):
    env = {}
    if port:
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "GRPC_PROXY"):
            env[k] = f"http://127.0.0.1:{port}"
        env["NODE_USE_ENV_PROXY"] = "1"
        bypass = list(filter(None, ["localhost,127.0.0.1,::1", extra]))
        env["NO_PROXY"] = ",".join(bypass)
        env["NO_GRPC_PROXY"] = env["NO_PROXY"]
    return env


def proxy_env(port, extra=""):
    return {**os.environ, **proxy_settings(port, extra)}


# The launch data travels in the process environment so a directory or executable
# name never becomes PowerShell source. The user's normal profile runs first.
CLI_COMMAND = """& {
    $launch = ConvertFrom-Json -InputObject $env:APPROUTE_CLI_LAUNCH
    Remove-Item -LiteralPath Env:APPROUTE_CLI_LAUNCH
    if ($launch.directory) { Set-Location -LiteralPath $launch.directory -ErrorAction Stop }
    $previous = @{}
    try {
        foreach ($item in $launch.proxy.PSObject.Properties) {
            $previous[$item.Name] = [Environment]::GetEnvironmentVariable($item.Name)
            [Environment]::SetEnvironmentVariable($item.Name, $item.Value)
        }
        & $launch.executable
    } finally {
        foreach ($key in $previous.Keys) {
            [Environment]::SetEnvironmentVariable($key, $previous[$key])
        }
    }
}"""


def find_powershell():
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    primary = Path(system_root) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if primary.is_file():
        return str(primary)
    for name in ("powershell.exe", "pwsh.exe"):
        found = shutil.which(name)
        if found:
            return found
    raise ValueError("未找到本机 PowerShell，请检查 Windows 系统组件")


def launch_cli(app, custom, port, directory=None):
    workdir = Path(directory) if directory else Path.home()
    if not workdir.is_absolute() or not workdir.is_dir():
        raise ValueError("请选择存在的本机工作目录")
    path = command(app, custom)
    if not path:
        raise ValueError("未检测到本机 CLI，请在设置中选择已有客户端")

    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY | win32con.TOKEN_DUPLICATE
    )
    try:
        env = win32profile.CreateEnvironmentBlock(token, False)
    finally:
        token.Close()
    env["APPROUTE_CLI_LAUNCH"] = json.dumps(
        {
            "executable": path,
            "directory": str(workdir) if directory else "",
            "proxy": proxy_settings(port, lan_target() if app == "gemini" else ""),
        }
    )
    shell_path = find_powershell()
    subprocess.Popen(
        [shell_path, "-NoLogo", "-NoExit", "-Command", CLI_COMMAND],
        cwd=workdir,
        env=env,
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )


def lan_target():
    import sqlite3
    import ipaddress

    db = Path.home() / ".cc-switch/cc-switch.db"
    if not db.is_file():
        return ""
    try:
        with contextlib.closing(
            sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.4)
        ) as c:
            r = c.execute(
                "select settings_config from providers where app_type='gemini' and is_current=1"
            ).fetchone()
        host = urllib.parse.urlsplit(
            json.loads(r[0]).get("env", {}).get("GOOGLE_GEMINI_BASE_URL", "")
        ).hostname
        return (
            host
            if host and (host == "localhost" or ipaddress.ip_address(host).is_private)
            else ""
        )
    except (sqlite3.Error, ValueError, TypeError, AttributeError, IndexError):
        return ""


def supported_web_url(value):
    u = urllib.parse.urlsplit(value)
    return u.scheme == "https" and u.netloc == "gemini.google.com"


def launch(app, db, web_url="https://gemini.google.com/app", directory=None):
    if app == "web":
        if not supported_web_url(web_url):
            raise ValueError("仅允许打开 Gemini 的 HTTPS 地址")
        if db.get("browser_routing") and db["started"] and db["apps"]["web"]["enabled"]:
            raise ValueError("请在面板中打开，以确认当前浏览器的代理状态")
        webbrowser.open_new_tab(web_url)
        return
    opt = db["apps"][app]
    route = db["started"] and opt["enabled"]
    port = opt["port"] if route else 0
    if app in ("gemini", "agy"):
        launch_cli(app, opt["path"], port, directory)
        return
    path = command(app, opt["path"])
    if not path:
        raise ValueError("找不到应用，请在设置中指定安装位置。")
    args = [path]
    env = proxy_env(port)
    if app == "ide" and port:
        for p in psutil.process_iter(["name", "exe"]):
            try:
                if p.info["exe"] and os.path.normcase(
                    p.info["exe"]
                ) == os.path.normcase(path):
                    args_running = p.cmdline()
                    if any(arg.startswith("--type=") for arg in args_running):
                        continue
                    if (
                        f"--proxy-server=http://127.0.0.1:{port}" in args_running
                        and p.environ().get("HTTPS_PROXY") == f"http://127.0.0.1:{port}"
                    ):
                        break
                    raise ValueError(
                        "请先完全退出 Antigravity IDE，再从原快捷方式或面板启动。"
                    )
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
        args += ["--disable-quic", f"--proxy-server=http://127.0.0.1:{port}"]
    subprocess.Popen(args, env=env, cwd=Path.home())


def entry_args(*args):
    return (
        [str(INSTALL / "AppRoute.exe")]
        if getattr(sys, "frozen", False)
        else [sys.executable, str(ASSETS / "main.py")]
    ) + list(args)


@contextlib.contextmanager
def shell():
    pythoncom.CoInitialize()
    try:
        yield win32com.client.Dispatch("WScript.Shell")
    finally:
        pythoncom.CoUninitialize()


def edit_ide_shortcut(store, enable):
    db = store.snapshot()
    with shell() as ws:
        desktop = Path(ws.SpecialFolders("Desktop"))
        if enable and db["ide_shortcut"]:
            return
        if enable:
            exe = command("ide", db["apps"]["ide"]["path"])
            if not exe:
                raise ValueError("未检测到 Antigravity IDE")
            match = None
            for p in desktop.glob("*.lnk"):
                l = ws.CreateShortcut(str(p))
                if (
                    os.path.normcase(l.TargetPath) == os.path.normcase(exe)
                    and not l.Arguments
                ):
                    match = (p, l)
                    break
            if match:
                p, l = match
                previous = l.TargetPath
            else:
                p = desktop / "Antigravity (AppRoute).lnk"
                if p.exists():
                    raise ValueError("快捷方式名称已被使用")
                l = ws.CreateShortcut(str(p))
                previous = None
            cmd = entry_args("--launch", "ide")
            args = subprocess.list2cmdline(cmd[1:])
            rec = {
                "path": str(p),
                "previous": previous,
                "target": cmd[0],
                "args": args,
                "icon": l.IconLocation,
            }
            store.edit(lambda d: d.update(ide_shortcut=rec))
            l.TargetPath = cmd[0]
            l.Arguments = args
            l.IconLocation = exe + ",0"
            l.Save()
        elif db["ide_shortcut"]:
            r = db["ide_shortcut"]
            p = Path(r["path"])
            if p.is_file():
                l = ws.CreateShortcut(str(p))
                if (
                    os.path.normcase(l.TargetPath) == os.path.normcase(r["target"])
                    and l.Arguments == r["args"]
                ):
                    if r["previous"] is None:
                        p.unlink()
                    else:
                        l.TargetPath = r["previous"]
                        l.Arguments = ""
                        l.IconLocation = r["icon"]
                        l.Save()
            store.edit(lambda d: d.update(ide_shortcut=None))


def startup_enabled():
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    expected = subprocess.list2cmdline(entry_args("--tray"))
    with contextlib.suppress(FileNotFoundError, PermissionError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            val, _ = winreg.QueryValueEx(k, "AppRoute")
            return os.path.normcase(val) == os.path.normcase(expected)
    return False


def startup(on):
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        if on:
            winreg.SetValueEx(
                k,
                "AppRoute",
                0,
                winreg.REG_SZ,
                subprocess.list2cmdline(entry_args("--tray")),
            )
        else:
            with contextlib.suppress(FileNotFoundError):
                existing, _ = winreg.QueryValueEx(k, "AppRoute")
                expected = subprocess.list2cmdline(entry_args("--tray"))
                if os.path.normcase(existing) == os.path.normcase(expected):
                    winreg.DeleteValue(k, "AppRoute")


def remove_legacy_path():
    # Migrate only the entry registered by this AppRoute installation.
    directory = INSTALL / "bin"
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        "Environment",
        0,
        winreg.KEY_READ | winreg.KEY_SET_VALUE,
    ) as k:
        try:
            owned, _ = winreg.QueryValueEx(k, "AppRouteOwnedPath")
        except FileNotFoundError:
            return
        if Path(owned) != directory:
            return
        try:
            old, typ = winreg.QueryValueEx(k, "Path")
        except FileNotFoundError:
            old, typ = "", winreg.REG_EXPAND_SZ
        value = ";".join(x for x in old.split(";") if expand(x.strip('"')) != directory)
        if value != old:
            winreg.SetValueEx(k, "Path", 0, typ, value)
        winreg.DeleteValue(k, "AppRouteOwnedPath")
    if value != old:
        ctypes.windll.user32.SendMessageTimeoutW(
            65535, 26, 0, "Environment", 2, 150, None
        )


def native_host(enable):
    keys = (
        r"Software\Google\Chrome\NativeMessagingHosts\local.approute.bridge",
        r"Software\Microsoft\Edge\NativeMessagingHosts\local.approute.bridge",
    )
    manifest = DATA / "native-host.json"
    if enable:
        ext = json.loads(
            (ASSETS / "extension/manifest.json").read_text(encoding="utf-8")
        )
        import base64, hashlib

        raw = hashlib.sha256(base64.b64decode(ext["key"])).hexdigest()[:32]
        eid = "".join(chr(97 + int(x, 16)) for x in raw)
        atomic(
            manifest,
            json.dumps(
                {
                    "name": "local.approute.bridge",
                    "description": "AppRoute Gemini handoff",
                    "path": str(INSTALL / "bin/AppRouteBridge.exe"),
                    "type": "stdio",
                    "allowed_origins": [f"chrome-extension://{eid}/"],
                }
            ).encode(),
        )
        for key in keys:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(manifest))
    else:
        for key in keys:
            with contextlib.suppress(FileNotFoundError):
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    owned = winreg.QueryValueEx(k, "")[0] == str(manifest)
                if owned:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        manifest.unlink(missing_ok=True)

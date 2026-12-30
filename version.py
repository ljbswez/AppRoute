"""Single source of truth for AppRoute version metadata and release helpers."""

import argparse
import json
import re
from pathlib import Path

VERSION = "1.2.0"
REPO_URL = "https://github.com/ljbswez/AppRoute"


def check_sync(root=None):
    """Verify every release-facing file matches VERSION."""
    base = Path(root) if root else Path(__file__).resolve().parent
    setup = (base / "Setup.cs").read_text(encoding="utf-8")
    if f'Version = "{VERSION}"' not in setup and f'Version="{VERSION}"' not in setup:
        raise ValueError(f"Setup.cs version does not match {VERSION}")
    manifest = json.loads(
        (base / "extension" / "manifest.json").read_text(encoding="utf-8")
    )
    if manifest.get("version") != VERSION:
        raise ValueError(
            f"extension/manifest.json version ({manifest.get('version')}) does not match {VERSION}"
        )
    pyproject = (base / "pyproject.toml").read_text(encoding="utf-8")
    if f'version = "{VERSION}"' not in pyproject:
        raise ValueError(f"pyproject.toml version does not match {VERSION}")
    app_manifest = (base / "assets" / "app.manifest").read_text(encoding="utf-8")
    if f'version="{VERSION}.0"' not in app_manifest:
        raise ValueError(f"assets/app.manifest version does not match {VERSION}.0")
    return VERSION


def extract_changelog(root=None, version=VERSION):
    """Extract the matching version section from CHANGELOG.md for GitHub Releases."""
    base = Path(root) if root else Path(__file__).resolve().parent
    changelog = base / "CHANGELOG.md"
    if not changelog.is_file():
        return f"## AppRoute v{version}\n\nWindows x64 安装包与 SHA-256 校验文件见下方附件。\n"
    text = changelog.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    body = match.group(1).strip() if match else ""
    if not body:
        body = f"Windows x64 安装包 (`AppRoute-Setup-{version}-x64.exe`) 与 `SHA256.txt` 见下方附件。"
    return (
        f"## AppRoute v{version}\n\n"
        f"{body}\n\n"
        f"### 下载与校验\n\n"
        f"下载下方 `AppRoute-Setup-{version}-x64.exe` 与 `SHA256.txt`，核对 SHA-256 后双击安装即可直接使用：\n\n"
        f"```powershell\n"
        f"Get-FileHash .\\AppRoute-Setup-{version}-x64.exe -Algorithm SHA256\n"
        f"```\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--print", dest="print_version", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--notes", type=Path)
    args = parser.parse_args()
    if args.check:
        check_sync()
    if args.notes:
        args.notes.write_text(extract_changelog(), encoding="utf-8")
    if args.print_version or (not args.check and not args.notes):
        print(VERSION)

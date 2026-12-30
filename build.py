"""Build the x64 per-user installer on Windows using the current interpreter."""

import hashlib
import importlib.metadata as metadata
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw
from build_core import build_core
from version import VERSION

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
OUT = ROOT / "release"
DIST = ROOT / "dist" / "AppRoute"
CSC = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"


def compile_cs(source, output, *args):
    subprocess.run(
        [
            str(CSC),
            "/nologo",
            "/optimize+",
            "/platform:x64",
            "/utf8output",
            "/codepage:65001",
            "/win32icon:assets/app.ico",
            "/out:" + str(output),
            *args,
            source,
        ],
        check=True,
    )


def build():
    OUT.mkdir(exist_ok=True)
    if not (ROOT / "vendor/mihomo.exe").is_file():
        build_core()
    icon = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((2, 2, 254, 254), radius=55, fill="#133d34")
    draw.line([(63, 185), (184, 64)], fill="#b6ecc7", width=19)
    draw.line([(98, 66), (184, 66), (184, 154)], fill="#b6ecc7", width=19)
    icon.save("assets/app.ico", sizes=[(x, x) for x in (16, 24, 32, 48, 64, 128, 256)])
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--windowed",
            "--onedir",
            "--noupx",
            "--name",
            "AppRoute",
            "--icon",
            "assets/app.ico",
            "--add-data",
            "assets;assets",
            "--add-data",
            "extension;extension",
            "--add-data",
            "vendor;vendor",
            "--hidden-import",
            "win32timezone",
            "--hidden-import",
            "pystray._win32",
            "--exclude-module",
            "numpy",
            "--exclude-module",
            "matplotlib",
            "--exclude-module",
            "IPython",
            "--exclude-module",
            "pytest",
            "--exclude-module",
            "PyQt5",
            "--exclude-module",
            "PyQt6",
            "--exclude-module",
            "PIL.ImageQt",
            "main.py",
        ],
        check=True,
    )
    bins = DIST / "bin"
    bins.mkdir(exist_ok=True)
    compile_cs(
        "Bridge.cs", bins / "AppRouteBridge.exe", "/reference:System.Web.Extensions.dll"
    )
    refs = [
        "/target:winexe",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.IO.Compression.dll",
        "/reference:Microsoft.CSharp.dll",
    ]
    compile_cs("Setup.cs", DIST / "Uninstall.exe", *refs)
    notices = DIST / "licenses"
    notices.mkdir(exist_ok=True)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python.txt")
    for project in (
        "pillow",
        "pystray",
        "pywin32",
        "psutil",
        "PyYAML",
        "pyinstaller",
        "six",
    ):
        package = metadata.distribution(project)
        for index, file in enumerate(package.files or []):
            if "license" in file.name.lower() or file.name.lower().startswith(
                "copying"
            ):
                src = package.locate_file(file)
                if src.is_file():
                    shutil.copyfile(
                        src, notices / (project + "-" + str(index) + "-" + file.name)
                    )
    for filename in ("README.md", "LICENSE", "THIRD_PARTY.md", "CHANGELOG.md"):
        if Path(filename).is_file():
            shutil.copyfile(filename, DIST / filename)
    setup_source = (ROOT / "Setup.cs").read_text(encoding="utf-8")
    if f'Version="{VERSION}"' not in setup_source:
        raise ValueError(f"Setup.cs version does not match version.py ({VERSION})")
    archive = ROOT / "build/payload.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as bundle:
        for file in sorted(DIST.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(DIST).as_posix())
    setup = OUT / f"AppRoute-Setup-{VERSION}-x64.exe"
    compile_cs("Setup.cs", setup, *refs, "/resource:" + str(archive) + ",payload")
    digest = hashlib.file_digest(setup.open("rb"), "sha256").hexdigest()
    (OUT / "SHA256.txt").write_text(digest + "  " + setup.name + "\n", encoding="ascii")
    print(setup, setup.stat().st_size, digest)


if __name__ == "__main__":
    build()

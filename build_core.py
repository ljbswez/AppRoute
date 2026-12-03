"""Build the packaged Windows proxy core from the pinned upstream source."""
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

VENDOR = Path(__file__).resolve().parent / "vendor"
TAG = "v1.19.29"
SOURCE_SHA256 = "1db1cd49c233b67701b596fbd8a963f418ebeca4cb497f38a0e7cd706ea4c630"


def build_core():
    source = VENDOR / f"mihomo-{TAG}-source.tar.gz"
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SOURCE_SHA256:
            raise ValueError("Mihomo source archive checksum mismatch")
    with tempfile.TemporaryDirectory(dir=VENDOR) as folder:
        root = Path(folder)
        with tarfile.open(source) as archive:
            archive.extractall(root, filter="data")
        result = root / "mihomo.exe"
        subprocess.run(
            ["go", "build", "-mod=readonly", "-trimpath", "-ldflags",
             f"-s -w -X github.com/metacubex/mihomo/constant.Version={TAG}",
             "-o", str(result), "."],
            cwd=root / f"mihomo-{TAG[1:]}",
            env={**os.environ, "GOOS": "windows", "GOARCH": "amd64", "GOAMD64": "v1",
                 "CGO_ENABLED": "0", "GOWORK": "off"},
            check=True,
        )
        os.replace(result, VENDOR / "mihomo.exe")


if __name__ == "__main__":
    build_core()

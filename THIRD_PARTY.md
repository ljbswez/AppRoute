# Third-party components

AppRoute's own source is licensed under GPL-3.0-only. The installer bundles the components listed below under their respective upstream licenses. Package notices are copied to the installed `licenses` directory. Python and Tcl/Tk also carry notices for components they incorporate.

| Component | Distribution and license information |
| --- | --- |
| [Mihomo v1.19.29](https://github.com/MetaCubeX/mihomo/tree/v1.19.29) | Standalone executable, GPL v3. The upstream license and unmodified source archive are included in `vendor/` in this repository and in `_internal/vendor/` in the installer. The archive contains the Go module manifest, checksums and upstream notices. |
| [CPython](https://github.com/python/cpython) | Python Software Foundation License and included component notices. |
| [Tcl/Tk](https://www.tcl-lang.org/software/tcltk/) | Tcl/Tk licenses, bundled for the native file picker. |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller) | GPL with a bootloader exception. |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU and bundled library notices. |
| [pystray](https://github.com/moses-palmer/pystray) | LGPL v3. |
| [pywin32](https://github.com/mhammond/pywin32) | Python Software Foundation and other licenses in the distribution. |
| [psutil](https://github.com/giampaolo/psutil) | BSD 3-Clause. |
| [PyYAML](https://github.com/yaml/pyyaml), [six](https://github.com/benjaminp/six) | MIT. |

The Chrome extension manifest contains a public key to keep its extension ID stable across installations. No signing key is required to load it unpacked.

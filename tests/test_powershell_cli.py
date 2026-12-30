from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import windows


class PowerShellCli(unittest.TestCase):
    def test_panel_launch_runs_tools_in_selected_project(self):
        for app in ("gemini", "agy"):
            with self.subTest(app=app), tempfile.TemporaryDirectory() as tmp:
                project = Path(tmp) / "work [1] & user's $project"
                project.mkdir()
                (project / "marker.txt").write_bytes(b"local tool result\r\n")
                fixture = Path(tmp) / (app + ".cmd")
                fixture.write_bytes(
                    b"@echo off\r\nwhoami.exe > identity.txt\r\ntype marker.txt > result.txt\r\n"
                    b">route.txt echo %HTTPS_PROXY%\r\n"
                )
                custom = str(fixture) if app == "gemini" else ""
                with (
                    patch("windows.os.get_exec_path", return_value=[tmp]),
                    patch("windows.subprocess.Popen") as start,
                ):
                    windows.launch_cli(app, custom, 23456, str(project))
                args = start.call_args.args[0]
                options = start.call_args.kwargs
                self.assertEqual(
                    options["creationflags"], subprocess.CREATE_NEW_CONSOLE
                )
                self.assertIn("-NoExit", args)
                self.assertNotIn("-NoProfile", args)
                shell_command = (
                    "$env:HTTPS_PROXY='http://profile.invalid:7890'; "
                    "function agy { throw 'profile shadow ran' }; "
                    + args[-1]
                    + "; [IO.File]::WriteAllText((Join-Path (Get-Location) 'restored.txt'),$env:HTTPS_PROXY)"
                )
                # Exit automatically and run hidden for unattended verification.
                subprocess.run(
                    [arg for arg in args[:-1] if arg != "-NoExit"] + [shell_command],
                    cwd=options["cwd"],
                    env=options["env"],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    capture_output=True,
                    check=True,
                    timeout=30,
                )
                self.assertEqual(
                    (project / "result.txt").read_bytes(),
                    (project / "marker.txt").read_bytes(),
                )
                self.assertTrue((project / "identity.txt").stat().st_size)
                self.assertEqual(
                    (project / "route.txt").read_text().strip(),
                    "http://127.0.0.1:23456",
                )
                self.assertEqual(
                    (project / "restored.txt").read_text(),
                    "http://profile.invalid:7890",
                )

    def test_scan_skips_proxy_launchers_and_reports_missing_clients(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrappers = [
                root / "Programs" / name / "bin"
                for name in ("AppRoute", "GeminiAgyProxy")
            ]
            installed = root / "real"
            for folder in [*wrappers, installed]:
                folder.mkdir(parents=True)
                (folder / "agy.exe").touch()
            with (
                patch.dict("os.environ", {"LOCALAPPDATA": tmp}),
                patch(
                    "windows.os.get_exec_path",
                    return_value=[str(p) for p in [*wrappers, installed]],
                ),
            ):
                self.assertEqual(windows.command("agy"), str(installed / "agy.exe"))
                for folder in wrappers:
                    self.assertEqual(
                        windows.command("agy", str(folder / "agy.exe")), ""
                    )
                (installed / "agy.exe").unlink()
                with (
                    self.assertRaises(ValueError),
                    patch("windows.subprocess.Popen") as start,
                ):
                    windows.launch_cli("agy", "", 0)
                start.assert_not_called()

    def test_invalid_project_is_rejected_before_launch(self):
        with self.assertRaises(ValueError), patch("windows.subprocess.Popen") as start:
            windows.launch_cli("agy", "", 0, "relative-folder")
        start.assert_not_called()

    def test_edge_and_powershell_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edge = root / "msedge.exe"
            edge.touch()
            with (
                patch("windows.os.get_exec_path", return_value=[str(root)]),
                patch.dict(
                    "os.environ",
                    {
                        "ProgramFiles": str(root / "none1"),
                        "ProgramFiles(x86)": str(root / "none2"),
                        "LOCALAPPDATA": str(root / "none3"),
                    },
                ),
                patch("windows.winreg.OpenKey", side_effect=FileNotFoundError),
            ):
                self.assertEqual(windows.command("web"), str(edge.resolve()))
            fake_pwsh = str(root / "pwsh.exe")
            with (
                patch.dict("os.environ", {"SystemRoot": str(root / "missing-win"), "WINDIR": str(root / "missing-win")}),
                patch("windows.shutil.which", side_effect=lambda name: fake_pwsh if name == "pwsh.exe" else None),
            ):
                self.assertEqual(windows.find_powershell(), fake_pwsh)

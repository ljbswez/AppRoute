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
                fixture = Path(tmp) / "gemini.cmd"
                fixture.write_bytes(
                    b"@echo off\r\nwhoami.exe > identity.txt\r\ntype marker.txt > result.txt\r\n"
                    b">route.txt echo %HTTPS_PROXY%\r\n"
                )
                # Gemini uses the explicit client path. agy resolves a profile-defined
                # command; both launch a native Windows tool and read a relative file.
                custom = str(fixture) if app == "gemini" else ""
                with patch("windows.subprocess.Popen") as start:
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
                    "function agy { & $env:APPROUTE_TEST_CLIENT }; "
                    + args[-1]
                    + "; [IO.File]::WriteAllText((Join-Path (Get-Location) 'restored.txt'),$env:HTTPS_PROXY)"
                )
                # Exit automatically and run hidden for unattended verification.
                subprocess.run(
                    [arg for arg in args[:-1] if arg != "-NoExit"] + [shell_command],
                    cwd=options["cwd"],
                    env={**options["env"], "APPROUTE_TEST_CLIENT": str(fixture)},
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

    def test_invalid_project_is_rejected_before_launch(self):
        with self.assertRaises(ValueError), patch("windows.subprocess.Popen") as start:
            windows.launch_cli("agy", "", 0, "relative-folder")
        start.assert_not_called()

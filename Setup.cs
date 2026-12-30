using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Principal;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

class Setup {
    const string Product = "AppRoute";
    const string Version = "1.2.0";
    const string Manifest = ".approute-files";
    const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\AppRoute";
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string RepoUrl = "https://github.com/ljbswez/AppRoute";

    static readonly string DefaultParent = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs");
    static readonly string DefaultTarget = Path.Combine(DefaultParent, Product);
    static readonly string StartMenuLink = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.Programs), Product + ".lnk");
    static readonly string DesktopLink = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), Product + ".lnk");

    static string Self {
        get { return Assembly.GetExecutingAssembly().Location; }
    }

    static bool Quiet;

    class InstallOptions {
        public string TargetDir;
        public bool StartMenuShortcut;
        public bool DesktopShortcut;
        public bool AutoStart;
        public bool LaunchAfter;
    }

    static void Note(string text) {
        if (!Quiet) {
            MessageBox.Show(text, Product, MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }

    static string Inside(string root, string name) {
        string full = Path.GetFullPath(Path.Combine(root, name));
        string prefix = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
            + Path.DirectorySeparatorChar;
        if (!full.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) || name.Contains(":")) {
            throw new IOException("安装清单路径无效");
        }
        return full;
    }

    static void Plain(string p) {
        if ((Directory.Exists(p) || File.Exists(p)) && (File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0) {
            throw new IOException("此安装位置含有文件系统链接，出于安全原因已中止安装");
        }
    }

    static string NormalizeInstallDir(string raw) {
        if (string.IsNullOrWhiteSpace(raw)) {
            throw new IOException("请输入有效的安装目录");
        }
        string cleaned = raw.Trim().Trim('"');
        if (!Path.IsPathRooted(cleaned)) {
            throw new IOException("安装目录必须是完整绝对路径（例如 D:\\Tools\\AppRoute）");
        }
        string full;
        try {
            full = Path.GetFullPath(cleaned);
        } catch (Exception) {
            throw new IOException("安装目录路径格式无效");
        }
        string trimmed = full.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
        string root = Path.GetPathRoot(full);
        string trimmedRoot = root != null ? root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) : "";
        if (string.IsNullOrEmpty(trimmed) || string.Equals(trimmed, trimmedRoot, StringComparison.OrdinalIgnoreCase)) {
            throw new IOException("不能直接安装到磁盘根目录，请选择子目录（例如 D:\\Tools\\AppRoute）");
        }
        return trimmed;
    }

    static void VerifyWritable(string targetDir) {
        string probe = targetDir;
        while (!string.IsNullOrEmpty(probe) && !Directory.Exists(probe)) {
            probe = Path.GetDirectoryName(probe);
        }
        if (string.IsNullOrEmpty(probe) || !Directory.Exists(probe)) {
            throw new IOException("所选驱动器不存在或不可访问：" + targetDir);
        }
        string testFile = Path.Combine(probe, ".approute-write-" + Guid.NewGuid().ToString("N"));
        try {
            using (var fs = new FileStream(testFile, FileMode.CreateNew, FileAccess.Write)) {
                fs.WriteByte(0);
            }
            File.Delete(testFile);
        } catch (UnauthorizedAccessException) {
            throw new IOException("目标目录需要管理员权限或不可写入，请选择当前用户可写目录（例如 D:\\Tools\\AppRoute）或以管理员身份运行。");
        } catch (IOException) {
            throw new IOException("无法写入目标目录，请检查磁盘权限或空间后重试。");
        }
    }

    static string ReadInstalledLocation() {
        using (var k = Registry.CurrentUser.OpenSubKey(Key, false)) {
            if (k != null) {
                var loc = k.GetValue("InstallLocation") as string;
                if (!string.IsNullOrWhiteSpace(loc)) {
                    try {
                        return NormalizeInstallDir(loc);
                    } catch (IOException) { }
                }
            }
        }
        if (File.Exists(Path.Combine(DefaultTarget, Manifest))) {
            return DefaultTarget;
        }
        return null;
    }

    static bool ReadBoolSetting(string valueName, bool fallback) {
        using (var k = Registry.CurrentUser.OpenSubKey(Key, false)) {
            if (k != null) {
                object raw = k.GetValue(valueName);
                if (raw is int) {
                    return ((int)raw) != 0;
                }
            }
        }
        return fallback;
    }

    static bool IsAutoStartConfigured(string installedDir) {
        using (var k = Registry.CurrentUser.OpenSubKey(RunKey, false)) {
            if (k == null) return false;
            var val = k.GetValue(Product) as string;
            if (string.IsNullOrWhiteSpace(val)) return false;
            if (!string.IsNullOrEmpty(installedDir)) {
                string expected = "\"" + Path.Combine(installedDir, Product + ".exe") + "\" --tray";
                return string.Equals(val.Trim(), expected, StringComparison.OrdinalIgnoreCase);
            }
            return val.IndexOf(Product + ".exe", StringComparison.OrdinalIgnoreCase) >= 0;
        }
    }

    static void ConfigureAutoStart(string targetDir, bool enable, string previousDir) {
        string expectedNew = "\"" + Path.Combine(targetDir, Product + ".exe") + "\" --tray";
        using (var k = Registry.CurrentUser.CreateSubKey(RunKey)) {
            if (enable) {
                k.SetValue(Product, expectedNew, RegistryValueKind.String);
            } else {
                var current = k.GetValue(Product) as string;
                if (!string.IsNullOrEmpty(current)) {
                    string expectedOld = string.IsNullOrEmpty(previousDir)
                        ? null
                        : "\"" + Path.Combine(previousDir, Product + ".exe") + "\" --tray";
                    if (string.Equals(current.Trim(), expectedNew, StringComparison.OrdinalIgnoreCase)
                        || (expectedOld != null && string.Equals(current.Trim(), expectedOld, StringComparison.OrdinalIgnoreCase))) {
                        k.DeleteValue(Product, false);
                    }
                }
            }
        }
    }

    static long Extract(string dest) {
        if (File.Exists(dest)) {
            throw new IOException("解包路径已存在同名文件");
        }
        if (Directory.Exists(dest) && Directory.EnumerateFileSystemEntries(dest).Any()) {
            throw new IOException("解包目录必须是不存在的目录或空目录");
        }
        Directory.CreateDirectory(dest);
        long totalBytes = 0;
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload")) {
            if (stream == null) {
                throw new IOException("安装包内缺少程序载荷，请重新下载完整安装包");
            }
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
                var files = new List<string>();
                foreach (var entry in zip.Entries) {
                    if (string.IsNullOrEmpty(entry.Name)) continue;
                    string path = Inside(dest, entry.FullName);
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using (var src = entry.Open())
                    using (var dst = new FileStream(path, FileMode.CreateNew)) {
                        src.CopyTo(dst);
                    }
                    totalBytes += entry.Length;
                    files.Add(entry.FullName);
                }
                File.WriteAllLines(Path.Combine(dest, Manifest), files);
            }
        }
        return totalBytes;
    }

    static void RemoveOwned(string root, bool deferLocked) {
        if (!Directory.Exists(root)) return;
        Plain(root);
        string marker = Path.Combine(root, Manifest);
        if (!File.Exists(marker)) {
            throw new IOException("目录中缺少安装清单");
        }
        var dirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var locked = new List<string>();
        foreach (string item in File.ReadAllLines(marker)) {
            if (string.IsNullOrWhiteSpace(item)) continue;
            string full = Inside(root, item);
            for (string p = Path.GetDirectoryName(full);
                 !string.IsNullOrEmpty(p) && !p.Equals(root, StringComparison.OrdinalIgnoreCase);
                 p = Path.GetDirectoryName(p)) {
                Plain(p);
                dirs.Add(p);
            }
            Plain(full);
            try {
                if (File.Exists(full)) File.Delete(full);
            } catch (UnauthorizedAccessException) {
                if (!deferLocked) throw;
                locked.Add(item);
            } catch (IOException err) {
                int code = err.HResult & 65535;
                if (!deferLocked || (code != 32 && code != 33)) throw;
                locked.Add(item);
            }
        }
        foreach (string dir in dirs.OrderByDescending(x => x.Length)) {
            if (Directory.Exists(dir) && !Directory.EnumerateFileSystemEntries(dir).Any()) {
                Directory.Delete(dir);
            }
        }
        if (locked.Count > 0) {
            File.WriteAllLines(marker, locked);
            return;
        }
        File.Delete(marker);
        if (!Directory.EnumerateFileSystemEntries(root).Any()) {
            Directory.Delete(root);
        }
    }

    static void CleanUpgradeBackups(string addedPath) {
        using (var k = Registry.CurrentUser.OpenSubKey(Key, true)) {
            if (k == null) return;
            var pending = new List<string>((string[])k.GetValue("PendingBackups", new string[0]));
            if (!string.IsNullOrEmpty(addedPath)) {
                pending.Add(addedPath);
            }
            var remaining = new List<string>();
            foreach (var entry in pending.Distinct(StringComparer.OrdinalIgnoreCase)) {
                string path;
                Guid guid;
                if (Guid.TryParseExact(entry, "N", out guid)) {
                    path = Inside(DefaultParent, "AppRoute-backup-" + guid.ToString("N"));
                } else if (Path.IsPathRooted(entry)) {
                    path = entry;
                } else {
                    continue;
                }
                string manifest = Path.Combine(path, Manifest);
                if (!File.Exists(manifest)) continue;
                try {
                    RemoveOwned(path, true);
                } catch (IOException) { }
                if (File.Exists(manifest)) {
                    remaining.Add(entry);
                }
            }
            if (remaining.Count > 0) {
                k.SetValue("PendingBackups", remaining.ToArray(), RegistryValueKind.MultiString);
            } else {
                k.DeleteValue("PendingBackups", false);
            }
        }
    }

    static void AppCommand(string installDir, string command) {
        string exe = Path.Combine(installDir, Product + ".exe");
        if (!File.Exists(exe)) return;
        var p = Process.Start(new ProcessStartInfo(exe, command) { UseShellExecute = false });
        using (p) {
            if (!p.WaitForExit(120000) || p.ExitCode != 0) {
                throw new IOException("请退出正在运行的 AppRoute 后重试");
            }
        }
    }

    static void ManageShortcut(string linkPath, string targetDir, bool create, string previousDir) {
        string exe = Path.Combine(targetDir, Product + ".exe");
        string prevExe = string.IsNullOrEmpty(previousDir) ? null : Path.Combine(previousDir, Product + ".exe");
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        if (File.Exists(linkPath)) {
            dynamic existing = shell.CreateShortcut(linkPath);
            string currentTarget = (string)existing.TargetPath;
            bool owned = string.Equals(currentTarget, exe, StringComparison.OrdinalIgnoreCase)
                || (prevExe != null && string.Equals(currentTarget, prevExe, StringComparison.OrdinalIgnoreCase))
                || string.Equals(currentTarget, Path.Combine(DefaultTarget, Product + ".exe"), StringComparison.OrdinalIgnoreCase);
            if (!owned) return;
            if (!create) {
                File.Delete(linkPath);
                return;
            }
        } else if (!create) {
            return;
        }
        dynamic link = shell.CreateShortcut(linkPath);
        link.TargetPath = exe;
        link.WorkingDirectory = targetDir;
        link.IconLocation = exe + ",0";
        link.Description = "AppRoute · Windows 应用代理";
        link.Save();
    }

    static void Install(InstallOptions opts, Action<string, int> report) {
        if (!Environment.Is64BitOperatingSystem) {
            throw new IOException("需要 64 位 Windows 操作系统（Windows 10/11 x64 或 ARM64）");
        }
        string targetDir = NormalizeInstallDir(opts.TargetDir);
        string parentDir = Path.GetDirectoryName(targetDir);
        if (string.IsNullOrEmpty(parentDir)) {
            throw new IOException("无效的安装目录");
        }
        report("正在检查安装目录与权限…", 10);
        VerifyWritable(targetDir);
        Directory.CreateDirectory(parentDir);
        Plain(parentDir);
        Plain(targetDir);

        string prevDir = ReadInstalledLocation();
        bool sameDirUpgrade = Directory.Exists(targetDir) && File.Exists(Path.Combine(targetDir, Manifest));
        bool emptyExistingDir = Directory.Exists(targetDir) && !Directory.EnumerateFileSystemEntries(targetDir).Any();
        if (Directory.Exists(targetDir) && !sameDirUpgrade && !emptyExistingDir) {
            throw new IOException("所选目录非空且不是现有的 AppRoute 安装目录，请选择空目录或在末尾加上 \\AppRoute。");
        }

        string stage = Path.Combine(parentDir, ".approute-stage-" + Guid.NewGuid().ToString("N"));
        string backup = Path.Combine(parentDir, ".approute-backup-" + Guid.NewGuid().ToString("N"));
        bool movedExistingToBackup = false;
        long totalBytes = 0;

        try {
            report("正在解压 AppRoute 程序与代理核心…", 35);
            totalBytes = Extract(stage);

            if (!string.IsNullOrEmpty(prevDir) && Directory.Exists(prevDir)) {
                report("正在安全停止旧版本 AppRoute…", 55);
                AppCommand(prevDir, "--stop");
            } else if (sameDirUpgrade) {
                report("正在安全停止当前目录的 AppRoute…", 55);
                AppCommand(targetDir, "--stop");
            }

            report("正在写入目标目录…", 72);
            if (sameDirUpgrade) {
                Directory.Move(targetDir, backup);
                movedExistingToBackup = true;
            } else if (emptyExistingDir) {
                Directory.Delete(targetDir);
            }

            try {
                Directory.Move(stage, targetDir);
                report("正在配置快捷方式与系统集成…", 88);
                ManageShortcut(StartMenuLink, targetDir, opts.StartMenuShortcut, prevDir);
                ManageShortcut(DesktopLink, targetDir, opts.DesktopShortcut, prevDir);
                ConfigureAutoStart(targetDir, opts.AutoStart, prevDir);

                using (var k = Registry.CurrentUser.CreateSubKey(Key)) {
                    k.SetValue("DisplayName", Product);
                    k.SetValue("DisplayVersion", Version);
                    k.SetValue("Publisher", "AppRoute Contributors");
                    k.SetValue("URLInfoAbout", RepoUrl);
                    k.SetValue("InstallLocation", targetDir);
                    k.SetValue("DisplayIcon", Path.Combine(targetDir, Product + ".exe"));
                    k.SetValue("UninstallString", "\"" + Path.Combine(targetDir, "Uninstall.exe") + "\" /uninstall");
                    k.SetValue("EstimatedSize", (int)Math.Max(1, totalBytes / 1024), RegistryValueKind.DWord);
                    k.SetValue("StartMenuShortcut", opts.StartMenuShortcut ? 1 : 0, RegistryValueKind.DWord);
                    k.SetValue("DesktopShortcut", opts.DesktopShortcut ? 1 : 0, RegistryValueKind.DWord);
                    k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                }
            } catch {
                if (File.Exists(Path.Combine(targetDir, Manifest))) {
                    try { RemoveOwned(targetDir, false); } catch { }
                }
                if (movedExistingToBackup && Directory.Exists(backup) && !Directory.Exists(targetDir)) {
                    Directory.Move(backup, targetDir);
                }
                throw;
            }

            report("正在清理旧版本临时备份…", 95);
            CleanUpgradeBackups(movedExistingToBackup ? backup : null);
            if (!string.IsNullOrEmpty(prevDir)
                && !string.Equals(prevDir, targetDir, StringComparison.OrdinalIgnoreCase)
                && File.Exists(Path.Combine(prevDir, Manifest))) {
                CleanUpgradeBackups(prevDir);
            }
            report("安装完成！", 100);
        } finally {
            if (Directory.Exists(stage)) {
                try { Directory.Delete(stage, true); } catch { }
            }
        }
    }

    static string ResolveUninstallTarget() {
        string selfDir = Path.GetDirectoryName(Self);
        if (!string.IsNullOrEmpty(selfDir) && File.Exists(Path.Combine(selfDir, Manifest))) {
            return selfDir;
        }
        string regDir = ReadInstalledLocation();
        if (!string.IsNullOrEmpty(regDir)) {
            return regDir;
        }
        return DefaultTarget;
    }

    static void Uninstall(string targetDir) {
        Plain(targetDir);
        if (!File.Exists(Path.Combine(targetDir, Manifest))) {
            throw new IOException("找不到此用户的 AppRoute 安装清单");
        }
        AppCommand(targetDir, "--unregister");
        ManageShortcut(StartMenuLink, targetDir, false, targetDir);
        ManageShortcut(DesktopLink, targetDir, false, targetDir);
        ConfigureAutoStart(targetDir, false, targetDir);
        RemoveOwned(targetDir, false);
        CleanUpgradeBackups(null);
        Registry.CurrentUser.DeleteSubKeyTree(Key, false);
    }

    static string FormatBytes(long bytes) {
        double gb = bytes / (1024.0 * 1024.0 * 1024.0);
        if (gb >= 1.0) return gb.ToString("0.0") + " GB";
        double mb = bytes / (1024.0 * 1024.0);
        return mb.ToString("0") + " MB";
    }

    class WizardForm : Form {
        readonly TextBox dirBox;
        readonly Label spaceLabel;
        readonly CheckBox startMenuBox;
        readonly CheckBox desktopBox;
        readonly CheckBox autoStartBox;
        readonly CheckBox launchBox;
        readonly ProgressBar progressBar;
        readonly Label statusLabel;
        readonly Button browseBtn;
        readonly Button resetBtn;
        readonly Button installBtn;
        readonly Button cancelBtn;
        readonly bool isUpgrade;
        bool running;
        public InstallOptions SelectedOptions;
        public bool Installed;

        public WizardForm(InstallOptions initial, bool upgrade) {
            isUpgrade = upgrade;
            Text = Product + " " + Version + (upgrade ? " 升级向导" : " 安装向导");
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = true;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Font;
            Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Regular);
            ClientSize = new Size(560, 446);
            BackColor = Color.FromArgb(245, 247, 246);
            ForeColor = Color.FromArgb(22, 44, 40);
            try {
                Icon = Icon.ExtractAssociatedIcon(Self);
            } catch { }

            var header = new Panel {
                Dock = DockStyle.Top,
                Height = 82,
                BackColor = Color.FromArgb(20, 45, 42),
                Padding = new Padding(22, 16, 22, 14)
            };
            var title = new Label {
                Text = Product + "  v" + Version,
                ForeColor = Color.FromArgb(236, 246, 240),
                Font = new Font("Microsoft YaHei UI", 15f, FontStyle.Bold),
                AutoSize = true,
                Location = new Point(22, 14)
            };
            var sub = new Label {
                Text = upgrade
                    ? "检测到已有安装，可保留个人节点库原地升级或自定义新目录"
                    : "适用于 Windows 10/11 (x64 / ARM64) · 内置独立运行环境，无需额外配置",
                ForeColor = Color.FromArgb(174, 212, 194),
                Font = new Font("Microsoft YaHei UI", 9f, FontStyle.Regular),
                AutoSize = true,
                Location = new Point(23, 47)
            };
            header.Controls.Add(title);
            header.Controls.Add(sub);
            Controls.Add(header);

            var dirLabel = new Label {
                Text = "安装位置（支持自定义目录或非系统盘）",
                Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Bold),
                AutoSize = true,
                Location = new Point(24, 102)
            };
            Controls.Add(dirLabel);

            dirBox = new TextBox {
                Text = initial.TargetDir,
                Location = new Point(24, 128),
                Size = new Size(364, 28)
            };
            dirBox.TextChanged += (s, e) => UpdateSpaceHint();
            Controls.Add(dirBox);

            browseBtn = new Button {
                Text = "浏览…",
                Location = new Point(396, 126),
                Size = new Size(68, 30),
                FlatStyle = FlatStyle.System
            };
            browseBtn.Click += OnBrowse;
            Controls.Add(browseBtn);

            resetBtn = new Button {
                Text = "默认",
                Location = new Point(470, 126),
                Size = new Size(66, 30),
                FlatStyle = FlatStyle.System
            };
            resetBtn.Click += (s, e) => { dirBox.Text = DefaultTarget; };
            Controls.Add(resetBtn);

            spaceLabel = new Label {
                AutoSize = true,
                ForeColor = Color.FromArgb(85, 105, 99),
                Font = new Font("Microsoft YaHei UI", 8.5f, FontStyle.Regular),
                Location = new Point(24, 162)
            };
            Controls.Add(spaceLabel);

            var optLabel = new Label {
                Text = "安装选项",
                Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Bold),
                AutoSize = true,
                Location = new Point(24, 196)
            };
            Controls.Add(optLabel);

            startMenuBox = new CheckBox {
                Text = "创建开始菜单快捷方式",
                Checked = initial.StartMenuShortcut,
                AutoSize = true,
                Location = new Point(26, 224)
            };
            desktopBox = new CheckBox {
                Text = "创建桌面快捷方式",
                Checked = initial.DesktopShortcut,
                AutoSize = true,
                Location = new Point(26, 252)
            };
            autoStartBox = new CheckBox {
                Text = "登录 Windows 后自动在托盘启动",
                Checked = initial.AutoStart,
                AutoSize = true,
                Location = new Point(26, 280)
            };
            launchBox = new CheckBox {
                Text = "安装完成后立即打开 AppRoute",
                Checked = initial.LaunchAfter,
                AutoSize = true,
                Location = new Point(26, 308)
            };
            Controls.Add(startMenuBox);
            Controls.Add(desktopBox);
            Controls.Add(autoStartBox);
            Controls.Add(launchBox);

            statusLabel = new Label {
                Text = "个人节点库保存在当前用户本地数据目录，卸载或变更安装目录均自动保留。",
                ForeColor = Color.FromArgb(85, 105, 99),
                Font = new Font("Microsoft YaHei UI", 8.5f, FontStyle.Regular),
                AutoSize = false,
                Size = new Size(512, 22),
                Location = new Point(24, 344)
            };
            Controls.Add(statusLabel);

            progressBar = new ProgressBar {
                Location = new Point(24, 368),
                Size = new Size(512, 14),
                Minimum = 0,
                Maximum = 100,
                Value = 0,
                Visible = false
            };
            Controls.Add(progressBar);

            cancelBtn = new Button {
                Text = "取消",
                Location = new Point(342, 396),
                Size = new Size(88, 32),
                FlatStyle = FlatStyle.System
            };
            cancelBtn.Click += (s, e) => { if (!running) Close(); };
            Controls.Add(cancelBtn);

            installBtn = new Button {
                Text = upgrade ? "开始升级" : "开始安装",
                Location = new Point(438, 396),
                Size = new Size(98, 32),
                BackColor = Color.FromArgb(8, 102, 83),
                ForeColor = Color.White,
                FlatStyle = FlatStyle.Flat
            };
            installBtn.FlatAppearance.BorderSize = 0;
            installBtn.Click += OnInstall;
            Controls.Add(installBtn);

            AcceptButton = installBtn;
            CancelButton = cancelBtn;
            FormClosing += (s, e) => {
                if (running) e.Cancel = true;
            };
            UpdateSpaceHint();
        }

        void UpdateSpaceHint() {
            try {
                string full = NormalizeInstallDir(dirBox.Text);
                string root = Path.GetPathRoot(full);
                var drive = new DriveInfo(root);
                if (drive.IsReady) {
                    spaceLabel.ForeColor = Color.FromArgb(85, 105, 99);
                    spaceLabel.Text = "目标磁盘可用空间：" + FormatBytes(drive.AvailableFreeSpace) + "  ·  预计占用约 115 MB";
                    return;
                }
            } catch (Exception) { }
            spaceLabel.ForeColor = Color.FromArgb(159, 45, 32);
            spaceLabel.Text = "请输入有效的本机绝对路径（例如 D:\\Tools\\AppRoute）";
        }

        void OnBrowse(object sender, EventArgs e) {
            using (var dlg = new FolderBrowserDialog()) {
                dlg.Description = "选择 AppRoute 安装文件夹";
                dlg.ShowNewFolderButton = true;
                try {
                    string current = dirBox.Text.Trim().Trim('"');
                    if (Directory.Exists(current)) {
                        dlg.SelectedPath = current;
                    } else {
                        string parent = Path.GetDirectoryName(current);
                        if (!string.IsNullOrEmpty(parent) && Directory.Exists(parent)) {
                            dlg.SelectedPath = parent;
                        }
                    }
                } catch { }
                if (dlg.ShowDialog(this) == DialogResult.OK && !string.IsNullOrWhiteSpace(dlg.SelectedPath)) {
                    string picked = dlg.SelectedPath.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                    string leaf = Path.GetFileName(picked);
                    bool alreadyNamed = string.Equals(leaf, Product, StringComparison.OrdinalIgnoreCase);
                    bool isAppRouteDir = File.Exists(Path.Combine(picked, Manifest));
                    bool isEmpty = Directory.Exists(picked) && !Directory.EnumerateFileSystemEntries(picked).Any();
                    dirBox.Text = (alreadyNamed || isAppRouteDir || isEmpty)
                        ? picked
                        : Path.Combine(picked, Product);
                }
            }
        }

        void SetInputsEnabled(bool enabled) {
            dirBox.Enabled = enabled;
            browseBtn.Enabled = enabled;
            resetBtn.Enabled = enabled;
            startMenuBox.Enabled = enabled;
            desktopBox.Enabled = enabled;
            autoStartBox.Enabled = enabled;
            launchBox.Enabled = enabled;
            installBtn.Enabled = enabled;
            cancelBtn.Enabled = enabled;
        }

        void OnInstall(object sender, EventArgs e) {
            if (running) return;
            string normalized;
            try {
                normalized = NormalizeInstallDir(dirBox.Text);
            } catch (IOException err) {
                MessageBox.Show(this, err.Message, Product, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            SelectedOptions = new InstallOptions {
                TargetDir = normalized,
                StartMenuShortcut = startMenuBox.Checked,
                DesktopShortcut = desktopBox.Checked,
                AutoStart = autoStartBox.Checked,
                LaunchAfter = launchBox.Checked
            };
            running = true;
            SetInputsEnabled(false);
            progressBar.Visible = true;
            progressBar.Value = 5;
            statusLabel.ForeColor = Color.FromArgb(8, 102, 83);
            statusLabel.Text = "正在准备安装…";

            var worker = new Thread(() => {
                try {
                    Install(SelectedOptions, (msg, pct) => {
                        if (!IsDisposed) {
                            BeginInvoke((Action)(() => {
                                statusLabel.Text = msg;
                                progressBar.Value = Math.Max(0, Math.Min(100, pct));
                            }));
                        }
                    });
                    if (!IsDisposed) {
                        BeginInvoke((Action)(() => {
                            running = false;
                            Installed = true;
                            DialogResult = DialogResult.OK;
                            Close();
                        }));
                    }
                } catch (Exception err) {
                    if (!IsDisposed) {
                        BeginInvoke((Action)(() => {
                            running = false;
                            progressBar.Visible = false;
                            SetInputsEnabled(true);
                            statusLabel.ForeColor = Color.FromArgb(159, 45, 32);
                            statusLabel.Text = err.Message;
                            MessageBox.Show(this, err.Message, Product, MessageBoxButtons.OK, MessageBoxIcon.Error);
                        }));
                    }
                }
            });
            worker.IsBackground = true;
            worker.Start();
        }
    }

    static string ArgValue(string[] args, params string[] prefixes) {
        foreach (var a in args) {
            foreach (var prefix in prefixes) {
                if (a.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) {
                    return a.Substring(prefix.Length).Trim().Trim('"');
                }
            }
        }
        return null;
    }

    static bool HasFlag(string[] args, string flag) {
        return args.Any(a => string.Equals(a, flag, StringComparison.OrdinalIgnoreCase));
    }

    [STAThread]
    static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Quiet = HasFlag(args, "/silent") || HasFlag(args, "/S");
        try {
            if (HasFlag(args, "/?") || HasFlag(args, "/help") || HasFlag(args, "--help")) {
                Note(
                    Product + " " + Version + " 安装程序命令行选项：\n\n"
                    + "  /dir=<目录> 或 /D=<目录>   指定自定义安装位置\n"
                    + "  /desktop / /nodesktop     是否创建桌面快捷方式\n"
                    + "  /nostartmenu              不创建开始菜单快捷方式\n"
                    + "  /autostart                登录 Windows 后自动在托盘启动\n"
                    + "  /nolaunch                 安装完成后不自动启动\n"
                    + "  /silent                   静默安装或卸载\n"
                    + "  /extract=<目录>            仅解包便携版到指定目录\n"
                    + "  /uninstall                卸载已安装的 AppRoute");
                return 0;
            }

            string extract = ArgValue(args, "/extract=");
            if (extract != null) {
                Extract(Path.GetFullPath(extract));
                return 0;
            }

            bool remove = HasFlag(args, "/uninstall");
            string uninstallTarget = remove ? ResolveUninstallTarget() : null;
            if (remove && string.Equals(Self, Path.Combine(uninstallTarget, "Uninstall.exe"), StringComparison.OrdinalIgnoreCase)) {
                if (!Quiet && MessageBox.Show(
                        "卸载 AppRoute 并还原应用入口？个人节点库将保留。\n\n安装目录：" + uninstallTarget,
                        Product, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) {
                    return 0;
                }
                string temp = Path.Combine(Path.GetTempPath(), "AppRoute-uninstall-" + Guid.NewGuid().ToString("N") + ".exe");
                File.Copy(Self, temp);
                string cmdArgs = "/uninstall /confirmed /parent=" + Process.GetCurrentProcess().Id
                    + " \"/target=" + uninstallTarget + "\""
                    + (Quiet ? " /silent" : "");
                Process.Start(new ProcessStartInfo(temp, cmdArgs) { UseShellExecute = false });
                return 0;
            }

            if (remove) {
                string passedTarget = ArgValue(args, "/target=");
                if (!string.IsNullOrEmpty(passedTarget)) {
                    uninstallTarget = passedTarget;
                }
                if (HasFlag(args, "/confirmed")) {
                    string parent = ArgValue(args, "/parent=");
                    if (!string.IsNullOrEmpty(parent)) {
                        try {
                            using (var p = Process.GetProcessById(int.Parse(parent))) {
                                p.WaitForExit(15000);
                            }
                        } catch (ArgumentException) { }
                    }
                } else if (!Quiet && MessageBox.Show(
                        "卸载 AppRoute 并保留个人节点库？\n\n安装目录：" + uninstallTarget,
                        Product, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) {
                    return 0;
                }
                using (var mutex = new Mutex(false, @"Local\AppRouteSetup-" + WindowsIdentity.GetCurrent().User.Value)) {
                    if (!mutex.WaitOne(0)) throw new IOException("已有安装或卸载任务正在运行");
                    try {
                        Uninstall(uninstallTarget);
                    } finally {
                        mutex.ReleaseMutex();
                    }
                }
                Note("已卸载 AppRoute。当前用户的个人节点库仍保留在本地应用数据目录。");
                return 0;
            }

            string existingDir = ReadInstalledLocation();
            bool isUpgrade = !string.IsNullOrEmpty(existingDir) && File.Exists(Path.Combine(existingDir, Manifest));
            string customDir = ArgValue(args, "/dir=", "/D=");
            var opts = new InstallOptions {
                TargetDir = !string.IsNullOrEmpty(customDir) ? customDir : (existingDir ?? DefaultTarget),
                StartMenuShortcut = !HasFlag(args, "/nostartmenu") && ReadBoolSetting("StartMenuShortcut", true),
                DesktopShortcut = HasFlag(args, "/desktop") || (!HasFlag(args, "/nodesktop") && ReadBoolSetting("DesktopShortcut", false)),
                AutoStart = HasFlag(args, "/autostart") || (!HasFlag(args, "/noautostart") && IsAutoStartConfigured(existingDir)),
                LaunchAfter = !HasFlag(args, "/nolaunch")
            };

            using (var mutex = new Mutex(false, @"Local\AppRouteSetup-" + WindowsIdentity.GetCurrent().User.Value)) {
                if (!mutex.WaitOne(0)) {
                    throw new IOException("已有安装或卸载任务正在运行");
                }
                try {
                    if (Quiet) {
                        Install(opts, (msg, pct) => { });
                    } else {
                        using (var wizard = new WizardForm(opts, isUpgrade)) {
                            if (wizard.ShowDialog() != DialogResult.OK || !wizard.Installed) {
                                return 0;
                            }
                            opts = wizard.SelectedOptions;
                        }
                    }
                } finally {
                    mutex.ReleaseMutex();
                }
            }

            if (opts.LaunchAfter && !Quiet) {
                Process.Start(new ProcessStartInfo(Path.Combine(opts.TargetDir, Product + ".exe")) {
                    WorkingDirectory = opts.TargetDir,
                    UseShellExecute = true
                });
            }
            return 0;
        } catch (Exception e) {
            if (!Quiet) {
                MessageBox.Show(e.Message, Product, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            return 1;
        }
    }
}

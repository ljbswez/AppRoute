using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

class Setup {
    const string Product="AppRoute", Version="1.0.0", Manifest=".approute-files";
    const string Key=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\AppRoute";
    static readonly string Parent=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs");
    static readonly string Target=Path.Combine(Parent,Product);
    static readonly string Link=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs),"AppRoute.lnk");
    static string Self {get{return Assembly.GetExecutingAssembly().Location;}}
    static bool Quiet;
    static void Note(string text){if(!Quiet)MessageBox.Show(text,Product,MessageBoxButtons.OK,MessageBoxIcon.Information);}
    static string Inside(string root,string name){
        string full=Path.GetFullPath(Path.Combine(root,name)),prefix=Path.GetFullPath(root)+Path.DirectorySeparatorChar;
        if(!full.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)||name.Contains(":"))throw new IOException("安装清单路径无效");
        return full;
    }
    static void Plain(string p){
        if((Directory.Exists(p)||File.Exists(p)) && (File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0)
            throw new IOException("此安装位置含有文件系统链接");
    }
    static void Extract(string dest){
        if(Directory.Exists(dest)||File.Exists(dest))throw new IOException("解包目录必须是新目录");
        Directory.CreateDirectory(dest);
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
        using(var zip=new ZipArchive(stream,ZipArchiveMode.Read)){
            var files=new System.Collections.Generic.List<string>();
            foreach(var entry in zip.Entries){
                string path=Inside(dest,entry.FullName);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                using(var src=entry.Open())using(var dst=new FileStream(path,FileMode.CreateNew))src.CopyTo(dst);
                files.Add(entry.FullName);
            }
            File.WriteAllLines(Path.Combine(dest,Manifest),files);
        }
    }
    static void RemoveOwned(string root){
        Plain(root);
        string marker=Path.Combine(root,Manifest);
        if(!File.Exists(marker))throw new IOException("目录中缺少安装清单");
        var dirs=new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(string item in File.ReadAllLines(marker)){
            string full=Inside(root,item);
            for(string p=Path.GetDirectoryName(full);!p.Equals(root,StringComparison.OrdinalIgnoreCase);p=Path.GetDirectoryName(p)){Plain(p);dirs.Add(p);}
            Plain(full);File.Delete(full);
        }
        foreach(string dir in dirs.OrderByDescending(x=>x.Length))
            if(Directory.Exists(dir)&&!Directory.EnumerateFileSystemEntries(dir).Any())Directory.Delete(dir);
        File.Delete(marker);
        if(!Directory.EnumerateFileSystemEntries(root).Any())Directory.Delete(root);
    }
    static void AppCommand(string command){
        var p=Process.Start(new ProcessStartInfo(Path.Combine(Target,"AppRoute.exe"),command){UseShellExecute=false});
        using(p){if(!p.WaitForExit(120000)||p.ExitCode!=0)throw new IOException("请退出 AppRoute 后重试");}
    }
    static void Shortcut(bool remove){
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(Link);
        string exe=Path.Combine(Target,"AppRoute.exe");
        if(File.Exists(Link)&&!String.Equals((string)link.TargetPath,exe,StringComparison.OrdinalIgnoreCase))return;
        if(remove){File.Delete(Link);return;}
        link.TargetPath=exe;link.WorkingDirectory=Target;link.IconLocation=exe+",0";link.Save();
    }
    static void Install(){
        if(!Environment.Is64BitOperatingSystem)throw new IOException("需要 Windows x64");
        Directory.CreateDirectory(Parent);Plain(Target);
        bool upgrade=Directory.Exists(Target);
        if(upgrade&&!File.Exists(Path.Combine(Target,Manifest)))throw new IOException("安装位置已被其他文件占用");
        string stage=Path.Combine(Parent,"AppRoute-stage-"+Guid.NewGuid().ToString("N"));
        string old=Path.Combine(Parent,"AppRoute-backup-"+Guid.NewGuid().ToString("N"));
        try{
            Extract(stage);
            if(upgrade){AppCommand("--stop");Directory.Move(Target,old);}
            try{
                Directory.Move(stage,Target);
                Shortcut(false);
                using(var k=Registry.CurrentUser.CreateSubKey(Key)){
                    k.SetValue("DisplayName",Product);k.SetValue("DisplayVersion",Version);k.SetValue("InstallLocation",Target);
                    k.SetValue("DisplayIcon",Path.Combine(Target,"AppRoute.exe"));
                    k.SetValue("UninstallString","\""+Path.Combine(Target,"Uninstall.exe")+"\" /uninstall");
                    k.SetValue("NoModify",1);k.SetValue("NoRepair",1);
                }
            }catch{
                if(File.Exists(Path.Combine(Target,Manifest)))RemoveOwned(Target);
                if(Directory.Exists(old)&&!Directory.Exists(Target))Directory.Move(old,Target);
                throw;
            }
            if(upgrade)RemoveOwned(old);
        }finally{if(Directory.Exists(stage))Directory.Delete(stage,true);}
    }
    static void Uninstall(){
        Plain(Target);
        if(!File.Exists(Path.Combine(Target,Manifest)))throw new IOException("找不到此用户的 AppRoute 安装清单");
        AppCommand("--unregister");
        Shortcut(true);
        RemoveOwned(Target);
        Registry.CurrentUser.DeleteSubKeyTree(Key,false);
    }
    [STAThread]static int Main(string[] args){
        Quiet=args.Contains("/silent");
        try{
            string extract=args.FirstOrDefault(x=>x.StartsWith("/extract=",StringComparison.OrdinalIgnoreCase));
            if(extract!=null){Extract(Path.GetFullPath(extract.Substring(9)));return 0;}
            bool remove=args.Contains("/uninstall");
            if(remove&&String.Equals(Self,Path.Combine(Target,"Uninstall.exe"),StringComparison.OrdinalIgnoreCase)){
                if(!Quiet&&MessageBox.Show("卸载 AppRoute 并还原应用入口？个人节点库将保留。",Product,MessageBoxButtons.OKCancel)!=DialogResult.OK)return 0;
                string temp=Path.Combine(Path.GetTempPath(),"AppRoute-uninstall-"+Guid.NewGuid().ToString("N")+".exe");
                File.Copy(Self,temp);
                Process.Start(new ProcessStartInfo(temp,"/uninstall /confirmed /parent="+Process.GetCurrentProcess().Id+(Quiet?" /silent":"")){UseShellExecute=false});
                return 0;
            }
            if(remove && args.Contains("/confirmed")){
                string parent=args.First(x=>x.StartsWith("/parent=")).Substring(8);
                try{using(var p=Process.GetProcessById(int.Parse(parent))){p.WaitForExit(15000);}}catch(ArgumentException){}
            }else if(!Quiet&&MessageBox.Show(remove?"卸载 AppRoute 并保留个人节点库？":"为当前 Windows 用户安装 AppRoute 1.0.0？\n\n"+Target,Product,MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return 0;
            using(var mutex=new Mutex(false,@"Local\AppRouteSetup-"+System.Security.Principal.WindowsIdentity.GetCurrent().User.Value)){
                if(!mutex.WaitOne(0))throw new IOException("已有安装或卸载任务正在运行");
                try{if(remove)Uninstall();else Install();}finally{mutex.ReleaseMutex();}
            }
            if(!remove&&!Quiet){Process.Start(Path.Combine(Target,"AppRoute.exe"));}
            else if(remove)Note("已卸载。当前用户的节点库保存在本地应用数据目录。");
            return 0;
        }catch(Exception e){if(!Quiet)MessageBox.Show(e.Message,Product,MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;}
    }
}

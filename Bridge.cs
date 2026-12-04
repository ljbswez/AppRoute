using System;
using System.IO;
using System.Text;
using System.Net;
using System.Diagnostics;
using System.Collections.Generic;
using System.Reflection;
using System.Threading;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

class Bridge {
    static readonly string data = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AppRoute","Data");
    static readonly JavaScriptSerializer json = new JavaScriptSerializer();
    static Dictionary<string,object> Read(string name) {
        try { using(var f=new FileStream(Path.Combine(data,name), FileMode.Open, FileAccess.Read, FileShare.ReadWrite|FileShare.Delete))
              using(var r=new StreamReader(f)) return json.Deserialize<Dictionary<string,object>>(r.ReadToEnd()); }
        catch(FileNotFoundException) { return new Dictionary<string,object>(); }
        catch(DirectoryNotFoundException) { return new Dictionary<string,object>(); }
    }
    static bool Live(Dictionary<string,object> r) {
        if(!r.ContainsKey("pid"))return false;
        try { using(var p=Process.GetProcessById(Convert.ToInt32(r["pid"]))) return !p.HasExited && Math.Abs((p.StartTime.ToUniversalTime()-new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalSeconds-Convert.ToDouble(r["birth"]))<2; }
        catch(ArgumentException){return false;}
    }
    static string Quote(string s) {
        var b=new StringBuilder("\""); int n=0;
        foreach(char c in s) {
            if(c=='\\'){n++;continue;}
            b.Append('\\',c=='"'?n*2+1:n); b.Append(c); n=0;
        }
        return b.Append('\\',n*2).Append('"').ToString();
    }
    static Dictionary<string,object> App(Dictionary<string,object> r,string key){
        return (Dictionary<string,object>)((Dictionary<string,object>)r["apps"])[key];
    }
    static int Cli(string name,string[] args) {
        var r=Read("runtime.json");
        var files=Read("clients.json");
        string path=files.ContainsKey(name)?Convert.ToString(files[name]):"";
        if(!File.Exists(path))throw new Exception("客户端路径已变更，请打开 AppRoute 重新检测。");
        var start=new ProcessStartInfo {UseShellExecute=false,FileName=path};
        var argv=new List<string>();
        if(path.EndsWith(".cmd",StringComparison.OrdinalIgnoreCase)) {
            string dir=Path.GetDirectoryName(path);
            string pkg=Path.Combine(dir,@"node_modules\@google\gemini-cli");
            var meta=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(pkg,"package.json")));
            var bins=meta["bin"] as Dictionary<string,object>;
            string bundle=Path.GetFullPath(Path.Combine(pkg,Convert.ToString(bins==null?meta["bin"]:bins["gemini"])));
            if(!bundle.StartsWith(pkg+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)||!File.Exists(bundle))throw new Exception("找不到此 npm 安装的 Gemini 入口，请检查客户端路径。");
            var node=Path.Combine(dir,"node.exe");start.FileName=File.Exists(node)?node:"node.exe";argv.Add(bundle);
        }
        if(!Live(r)&&r.ContainsKey("apps")&&(bool)App(r,name)["on"])throw new Exception("应用代理已开启，请先启动 AppRoute。");
        if(Live(r)) {
            var app=App(r,name);
            if((bool)app["on"]) {
                if(!(bool)app["ready"])throw new Exception("当前没有已验证的出口，请查看 AppRoute。");
                string proxy="http://127.0.0.1:"+app["port"];
                foreach(var k in new[]{"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","GRPC_PROXY"})start.EnvironmentVariables[k]=proxy;
                start.EnvironmentVariables["NODE_USE_ENV_PROXY"]="1";
                start.EnvironmentVariables["NO_PROXY"]=String.Join(",",new[]{"localhost,127.0.0.1,::1",name=="gemini"?Convert.ToString(r["lan"]):""});
                start.EnvironmentVariables["NO_GRPC_PROXY"]=start.EnvironmentVariables["NO_PROXY"];
            }
        }
        argv.AddRange(args);start.Arguments=String.Join(" ",argv.ConvertAll(Quote));
        Console.CancelKeyPress+=delegate(object sender,ConsoleCancelEventArgs e){e.Cancel=true;};
        using(var p=Process.Start(start)){p.WaitForExit();return p.ExitCode;}
    }
    static bool Exact(Stream s,byte[] b){
        int n=0;while(n<b.Length){int i=s.Read(b,n,b.Length-n);if(i<=0)return false;n+=i;}return true;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct UserProxy {public int autoDetect; public IntPtr pac,server,bypass;}
    [DllImport("winhttp.dll")] static extern bool WinHttpGetIEProxyConfigForCurrentUser(out UserProxy value);
    [DllImport("kernel32.dll")] static extern IntPtr GlobalFree(IntPtr pointer);
    static object BrowserBaseline(){
        UserProxy v;
        if(!WinHttpGetIEProxyConfigForCurrentUser(out v))return null;
        try{
            if(v.autoDetect!=0||v.pac!=IntPtr.Zero)return null;
            var server=Marshal.PtrToStringUni(v.server)??"";
            if(server.Length==0)return new {fallback="DIRECT",bypass=new string[0]};
            if(!Regex.IsMatch(server,@"^[a-zA-Z0-9.-]+:[0-9]{1,5}$"))return null;
            var patterns=(Marshal.PtrToStringUni(v.bypass)??"").Split(new[]{';'},StringSplitOptions.RemoveEmptyEntries);
            foreach(var pattern in patterns)
                if(pattern!="<local>"&&!Regex.IsMatch(pattern,@"^[a-zA-Z0-9.*?-]+$"))return null;
            return new {fallback="PROXY "+server,bypass=patterns};
        }finally{
            foreach(var ptr in new[]{v.pac,v.server,v.bypass})if(ptr!=IntPtr.Zero)GlobalFree(ptr);
        }
    }
    static void Native(){
        Stream input=Console.OpenStandardInput(),output=Console.OpenStandardOutput();byte[] header=new byte[4];
        while(Exact(input,header)){
            int len=BitConverter.ToInt32(header,0);if(len<=0||len>65536)return;
            byte[] raw=new byte[len];if(!Exact(input,raw))return;
            object reply;
            try {
                var req=json.Deserialize<Dictionary<string,object>>(Encoding.UTF8.GetString(raw));
                var r=Read("runtime.json");bool on=r.ContainsKey("apps")&&(bool)App(r,"web")["on"]&&(bool)r["handoff"];
                bool use=on&&Convert.ToString(req["action"])=="browserRoute";
                reply=new {enabled=use,ready=use&&Live(r)&&(bool)App(r,"web")["ready"],
                           port=use?Convert.ToInt32(App(r,"web")["port"]):0,baseline=use?BrowserBaseline():null};
            }catch{reply=new {enabled=true,ready=false,error=true};}
            byte[] result=Encoding.UTF8.GetBytes(json.Serialize(reply));header=BitConverter.GetBytes(result.Length);
            output.Write(header,0,4);output.Write(result,0,result.Length);output.Flush();
        }
    }
    static int Main(string[] args){
        try{
            string name=Path.GetFileNameWithoutExtension(Assembly.GetExecutingAssembly().Location).ToLowerInvariant();
            if(name=="approutebridge"){Native();return 0;}return Cli(name,args);
        }catch(Exception e){Console.Error.WriteLine(e.Message);return 1;}
    }
}

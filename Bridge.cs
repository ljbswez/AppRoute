using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

class Bridge {
    static readonly string data = !string.IsNullOrEmpty(Environment.GetEnvironmentVariable("APPROUTE_DATA_DIR"))
        ? Environment.GetEnvironmentVariable("APPROUTE_DATA_DIR")
        : Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AppRoute","Data");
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
    static Dictionary<string,object> App(Dictionary<string,object> r,string key){
        return (Dictionary<string,object>)((Dictionary<string,object>)r["apps"])[key];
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
            Native();return 0;
        }catch(Exception e){Console.Error.WriteLine(e.Message);return 1;}
    }
}

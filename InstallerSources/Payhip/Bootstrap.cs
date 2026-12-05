// First-party launcher. Downloads the pinned official Python bootstrap, then
// runs the readable preparation script. It never installs a system Python.
using System;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;
using System.Diagnostics;
using System.Text;
using System.Collections.Generic;
using System.Web.Script.Serialization;

class PortalAIPayhipBootstrap {
    const string PythonUrl="https://www.python.org/ftp/python/3.13.16/python-3.13.16-embed-amd64.zip";
    const string PythonSha="97dae5274cc54867065e8d5a3226e48c35017ed332a0fdb0e27d5b5821961297";
    const long PythonBytes=11439094;
    const string KitManifestSha="__KIT_MANIFEST_SHA__";
    const string Platform="__PLATFORM__";
    static string Hash(string path) { using(var f=File.OpenRead(path)) using(var h=SHA256.Create()) return BitConverter.ToString(h.ComputeHash(f)).Replace("-","").ToLowerInvariant(); }
    static string Quote(string s) {
        var b=new StringBuilder("\"");int slashes=0;
        foreach(char c in s) {
            if(c=='\\'){slashes++;continue;}
            b.Append('\\',c=='"'?slashes*2+1:slashes);b.Append(c);slashes=0;
        }
        b.Append('\\',slashes*2);b.Append('"');return b.ToString();
    }
    static void VerifyKit(string root,string kit) {
        var entries=new JavaScriptSerializer().Deserialize<List<Dictionary<string,object>>>(File.ReadAllText(kit));
        var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(var row in entries) {
            string relative=(string)row["path"];
            if(relative.Contains(":")||relative.Contains("\\")||relative.StartsWith("/")||relative.Contains("../")||!seen.Add(relative))throw new Exception("Unsafe kit inventory.");
            string path=Path.GetFullPath(Path.Combine(root,relative.Replace('/',Path.DirectorySeparatorChar)));
            if(!path.StartsWith(root,StringComparison.OrdinalIgnoreCase)||!File.Exists(path)||new FileInfo(path).Length!=Convert.ToInt64(row["bytes"])||Hash(path)!=(string)row["sha256"])throw new Exception("Installer kit file changed: "+relative);
        }
    }
    static void Download(string path) {
        ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
        string url=PythonUrl;
        for(int redirects=0;redirects<8;redirects++) {
            Uri uri=new Uri(url);
            if(uri.Scheme!="https"||uri.UserInfo.Length!=0)throw new Exception("Only HTTPS downloads are allowed.");
            var request=(HttpWebRequest)WebRequest.Create(uri); request.AllowAutoRedirect=false; request.Timeout=60000; request.ReadWriteTimeout=120000; request.UserAgent="PortalAI-PayHip-Setup";
            using(var response=(HttpWebResponse)request.GetResponse()) {
                int code=(int)response.StatusCode;
                if(code>=300&&code<400) {url=new Uri(uri,response.Headers["Location"]).AbsoluteUri;continue;}
                if(code!=200)throw new Exception("Python bootstrap download did not succeed.");
                long size=0;
                using(var source=response.GetResponseStream())using(var output=File.Create(path)) {
                    byte[] bytes=new byte[1024*1024];int read;
                    while((read=source.Read(bytes,0,bytes.Length))>0) {size+=read;if(size>PythonBytes)throw new Exception("Bootstrap exceeds its pinned size.");output.Write(bytes,0,read);}
                }
                if(size!=PythonBytes||Hash(path)!=PythonSha)throw new Exception("Python bootstrap checksum failed.");
                return;
            }
        }
        throw new Exception("Too many download redirects.");
    }
    static int Main(string[] args) {
        bool quiet=false;
        try {
            string root=AppDomain.CurrentDomain.BaseDirectory;
            string kit=Path.Combine(root,"KIT-SHA256.json");
            if(Hash(kit)!=KitManifestSha)throw new Exception("The installer kit inventory changed. Download a fresh copy.");
            VerifyKit(root,kit);
            Console.WriteLine("PortalAI Full | PayHip online setup");
            Console.WriteLine("Preparing the verified Full release. Existing installations remain untouched during preparation.");
            string cache=Path.Combine(root,"Downloads");Directory.CreateDirectory(cache);
            string archive=Path.Combine(cache,"python-3.13.16-embed-amd64.zip");
            if(!File.Exists(archive)||new FileInfo(archive).Length!=PythonBytes||Hash(archive)!=PythonSha) {
                Console.WriteLine("Downloading the official Python bootstrap (11 MB)...");
                string part=archive+".part";Download(part);
                if(File.Exists(archive))throw new Exception("Existing bootstrap failed verification; move it aside and retry.");
                File.Move(part,archive);
            }
            string runtime=Path.Combine(root,".bootstrap-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(runtime);
            using(var z=ZipFile.OpenRead(archive))foreach(var entry in z.Entries) {
                string destination=Path.GetFullPath(Path.Combine(runtime,entry.FullName));
                if(!destination.StartsWith(runtime+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))throw new Exception("Unsafe bootstrap member.");
                if(String.IsNullOrEmpty(entry.Name)){Directory.CreateDirectory(destination);continue;}
                Directory.CreateDirectory(Path.GetDirectoryName(destination));entry.ExtractToFile(destination,false);
            }
            string arguments="-I "+Quote(Path.Combine(root,"prepare.py"))+" --platform "+Platform;
            bool install=Platform!="all";
            for(int i=0;i<args.Length;i++) {
                if(args[i]=="--prepare-only") {install=false;quiet=true;}
                else if(args[i]=="--source-cache"&&i+1<args.Length) {arguments+=" --source-cache "+Quote(Path.GetFullPath(args[++i]));}
                else throw new Exception("Unknown launcher argument.");
            }
            if(install)arguments+=" --install";
            var start=new ProcessStartInfo(Path.Combine(runtime,"python.exe"),arguments);start.UseShellExecute=false;start.WorkingDirectory=root;
            int result;using(var process=Process.Start(start)){process.WaitForExit();result=process.ExitCode;}
            if(!quiet){Console.WriteLine("Press Enter to close.");Console.ReadLine();}
            return result;
        } catch(Exception error) {Console.Error.WriteLine("Setup stopped: "+error.Message);if(!quiet){Console.WriteLine("Press Enter to close.");Console.ReadLine();}return 1;}
    }
}

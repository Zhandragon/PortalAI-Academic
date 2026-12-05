using System;
using System.IO;
using System.Net;
using System.Security.Cryptography;
internal static class BootstrapRuntime {
    const string PythonUrl="https://www.python.org/ftp/python/3.13.16/python-3.13.16-embed-amd64.zip";
    const string PythonSha="97dae5274cc54867065e8d5a3226e48c35017ed332a0fdb0e27d5b5821961297";
    const long PythonBytes=11439094;
    static string Hash(string path) { using(var f=File.OpenRead(path)) using(var h=SHA256.Create()) return BitConverter.ToString(h.ComputeHash(f)).Replace("-", "").ToLowerInvariant(); }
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

    internal static Stream Open(string package) {
        string supplied=Environment.GetEnvironmentVariable("PORTALAI_BOOTSTRAP_ZIP");
        if(!String.IsNullOrEmpty(supplied)) {
            if(!File.Exists(supplied)||new FileInfo(supplied).Length!=PythonBytes||Hash(supplied)!=PythonSha)
                throw new IOException("The supplied Python bootstrap failed verification.");
            return File.OpenRead(supplied);
        }
        string cache=Path.Combine(package,"Downloads");Directory.CreateDirectory(cache);
        string archive=Path.Combine(cache,"python-3.13.16-embed-amd64.zip");
        if(File.Exists(archive)) {
            if(new FileInfo(archive).Length!=PythonBytes||Hash(archive)!=PythonSha)
                throw new IOException("The cached Python bootstrap failed verification; move it aside and retry.");
        } else {
            string part=archive+"."+Guid.NewGuid().ToString("N")+".part";
            Download(part);File.Move(part,archive);
        }
        return File.OpenRead(archive);
    }
}

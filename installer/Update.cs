using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

// This code runs in the EXISTING local installation. No arbitrary update URL,
// public key, target directory, script or executable can be passed on the CLI.
internal sealed partial class Setup {
    const string Repository="g1eba1terr-netizen/multitool-relay";
    const string UpdateAsset="MultiTool-Relay-Setup.exe";
    const int PackageLimit=128*1024*1024;
    static readonly string[] Modules={"worker.mjs","engine.mjs","legacy-engine.mjs","bridge.py",
                                      "widget.ps1","widget-icons.json","relay_sessions.py",
                                      "relay_harness_overview.py","relay_t3_native.py","relay_antigravity.py","relay_antigravity_activity.py","relay_codex.py","relay_antigravity_quota.py","relay_opencode_quota.py"};
    static readonly string[] Updatable={"widget.ps1","widget-icons.json","relay_sessions.py"};
    static readonly string[] Extras={"LICENSE","THIRD_PARTY_NOTICES.md","PYTHON-NOTICE.txt",
                                     "relay-windows-guide.html","payload-manifest.json"};
    static readonly UTF8Encoding Utf8Strict=new UTF8Encoding(false,true);
    const string Number=@"(0|[1-9][0-9]{0,4})";
    static readonly Regex TagPattern=new Regex(@"\Av"+Number+@"\."+Number+@"\."+Number+
                                                 @"(?:-beta\.([1-9][0-9]{0,4}))?\z");
    static Version ReleaseVersion(string tag){
        var m=TagPattern.Match(tag??"");
        if(!m.Success)return null;
        return new Version(int.Parse(m.Groups[1].Value),int.Parse(m.Groups[2].Value),int.Parse(m.Groups[3].Value),
                           m.Groups[4].Success?int.Parse(m.Groups[4].Value):100000);
    }
    static bool Later(string item,string current){
        var next=ReleaseVersion(item);var old=ReleaseVersion(current);
        // Stable installations never switch to a beta without a manual install.
        return next!=null && old!=null && next>old && (old.Revision!=100000 || next.Revision==100000);
    }
    static void Require(bool condition){if(!condition)throw new InvalidDataException("Invalid Relay update.");}
    static byte[] Bounded(Stream source,int limit,Stopwatch timer=null){
        using(var data=new MemoryStream()){
            var bytes=new byte[65536];int n;
            while((n=source.Read(bytes,0,bytes.Length))>0){
                Require(data.Length+n<=limit && (timer==null || timer.Elapsed.TotalSeconds<=100));
                data.Write(bytes,0,n);
            }
            return data.ToArray();
        }
    }
    static bool Cdn(Uri location){
        return location!=null && location.IsAbsoluteUri && location.Scheme==Uri.UriSchemeHttps &&
               location.Port==443 && location.UserInfo=="" && location.Fragment=="" &&
               (location.Host=="release-assets.githubusercontent.com" || location.Host=="objects.githubusercontent.com");
    }
    static byte[] Download(string url,int limit){
        var next=new Uri(url);var timer=Stopwatch.StartNew();
        for(int redirects=0;redirects<4;redirects++){
            var r=(HttpWebRequest)WebRequest.Create(next);
            r.AllowAutoRedirect=false;r.UseDefaultCredentials=false;r.Timeout=15000;r.ReadWriteTimeout=15000;
            r.UserAgent="MultiTool-Relay-Updater";r.Method="GET";
            using(var response=(HttpWebResponse)r.GetResponse()){
                int code=(int)response.StatusCode;
                if(code==301 || code==302 || code==303 || code==307 || code==308){
                    var target=new Uri(response.Headers["Location"],UriKind.Absolute);
                    Require(Cdn(target));next=target;continue;
                }
                Require(code==200 && response.ContentLength<=limit);
                using(var body=response.GetResponseStream())return Bounded(body,limit,timer);
            }
        }
        throw new InvalidDataException("Too many redirects.");
    }
    static string Newest(string current,bool checkOnly=false){
        var data=Download("https://api.github.com/repos/"+Repository+"/releases?per_page=20",2*1024*1024);
        var parser=new JavaScriptSerializer{RecursionLimit=16,MaxJsonLength=2*1024*1024};
        var releases=parser.Deserialize<Dictionary<string,object>[]>(Utf8Strict.GetString(data));
        Require(releases!=null && releases.Length<=20);
        string latest=current;bool seen=false;
        foreach(var entry in releases){
            object tag,draft,beta;
            if(entry==null || !entry.TryGetValue("tag_name",out tag) || !(tag is string) ||
               !entry.TryGetValue("draft",out draft) || !false.Equals(draft) ||
               !entry.TryGetValue("prerelease",out beta) || !(beta is bool))continue;
            var candidate=(string)tag;
            if((bool)beta!=candidate.Contains("-beta.") || ReleaseVersion(candidate)==null)continue;
            seen=true;
            if(Later(candidate,current) && ReleaseVersion(candidate)>ReleaseVersion(latest))latest=candidate;
        }
        // An empty, draft-only or malformed feed is not proof of being current.
        Require(!checkOnly || seen);
        return latest;
    }
    static string ReleaseUrl(string tag){
        Require(ReleaseVersion(tag)!=null);
        return "https://github.com/"+Repository+"/releases/download/"+tag+"/";
    }
    static string VerifiedManifest(string current,string tag,out int size){
        Require(Later(tag,current));
        string baseUrl=ReleaseUrl(tag);
        var manifest=Download(baseUrl+"relay-update.json",4096);
        var sig=Download(baseUrl+"relay-update.json.sig",384);
        var csp=new CspParameters(24){Flags=CspProviderFlags.CreateEphemeralKey};
        using(var rsa=new RSACryptoServiceProvider(3072,csp)){
            rsa.PersistKeyInCsp=false;
            rsa.FromXmlString(Utf8Strict.GetString(Resource("UpdatePublic.xml")));
            Require(rsa.PublicOnly && rsa.KeySize==3072 && sig.Length==384 &&
                    rsa.VerifyData(manifest,CryptoConfig.MapNameToOID("SHA256"),sig));
        }
        // The publisher emits exactly this one-line JSON + LF. Reject duplicate
        // keys, extra fields, alternate URLs and reinterpretations of signed data.
        var match=Regex.Match(Utf8Strict.GetString(manifest),
            @"\A\{""schema"":1,""product"":""multitool-relay"",""tag"":"""+Regex.Escape(tag)+
            @""",""asset"":""MultiTool-Relay-Setup\.exe"",""size"":([1-9][0-9]{0,8}),""sha256"":""([0-9a-f]{64})""\}\n\z");
        Require(match.Success);
        size=int.Parse(match.Groups[1].Value);
        Require(size<=PackageLimit);
        return match.Groups[2].Value;
    }
    static byte[] VerifiedInstaller(string current,string tag){
        // Always re-authenticate at apply time; never trust a notification's result.
        int size;string digest=VerifiedManifest(current,tag,out size);
        var binary=Download(ReleaseUrl(tag)+UpdateAsset,size);
        Require(binary.Length==size && Hash(binary)==digest);
        return binary;
    }
    static string TagOf(Assembly a){
        var attributes=CustomAttributeData.GetCustomAttributes(a);
        var name=attributes.Single(x=>x.Constructor.DeclaringType.FullName==typeof(AssemblyProductAttribute).FullName);
        Require((string)name.ConstructorArguments[0].Value=="MultiTool Relay");
        var info=attributes.Single(x=>x.Constructor.DeclaringType.FullName==typeof(AssemblyInformationalVersionAttribute).FullName);
        return "v"+(string)info.ConstructorArguments[0].Value;
    }
    static byte[] ResourceBytes(Assembly a,string name,int size){
        using(var stream=a.GetManifestResourceStream(name)){
            Require(stream!=null && stream.Length>0 && stream.Length<=size);
            return Bounded(stream,size);
        }
    }
    sealed class Bundle {
        public Dictionary<string,byte[]> Files=new Dictionary<string,byte[]>(StringComparer.Ordinal);
        public Dictionary<string,string> Hashes;
        public Bundle(Assembly assembly){
            var payload=ResourceBytes(assembly,"Payload.zip",PackageLimit);
            if(assembly==App)Require(Hash(payload)==BuildInfo.Digest);
            using(var zip=new ZipArchive(new MemoryStream(payload,false),ZipArchiveMode.Read)){
                Require(zip.Entries.Count<=4096);
                // Read only literal allowlisted members. No archive-supplied path
                // is ever used to write a file or evaluate Python / managed code.
                foreach(string filename in Modules.Concat(Extras)){
                    var item=zip.Entries.Single(x=>x.FullName==filename);
                    Require(item.Length>0 && item.Length<=8*1024*1024);
                    using(var stream=item.Open())Files.Add(filename,Bounded(stream,checked((int)item.Length)));
                }
            }
            Hashes=Json.Deserialize<Dictionary<string,string>>(Utf8Strict.GetString(Files["payload-manifest.json"]));
            foreach(string name in Files.Keys.Where(n=>n!="payload-manifest.json"))
                Require(Hashes[name.ToLowerInvariant()]==Hash(Files[name]));
        }
        public bool SameDependencies(Bundle other){
            // A changed runtime, ABI, migration script or module inventory needs
            // an interactive installer; an update cannot migrate profiles.
            // A plugin can be loaded by a client launched externally, even
            // after a power loss. Do not auto-replace any part of that chain.
            var assets=new HashSet<string>(Updatable.Concat(Extras).Select(n=>n.ToLowerInvariant()));
            return Hashes.Count==other.Hashes.Count && Hashes.All(pair=>other.Hashes.ContainsKey(pair.Key) &&
                   (assets.Contains(pair.Key) || other.Hashes[pair.Key]==pair.Value));
        }
    }
    static string PathFor(string name){
        Require(Modules.Contains(name) || Extras.Contains(name) || name==UpdateAsset || name=="rollback-local.json");
        return Path.Combine(Modules.Contains(name)||name=="rollback-local.json"?Root:Path.Combine(Root,"Setup"),name);
    }
    static bool Normal(string path){
        return (File.GetAttributes(path)&FileAttributes.ReparsePoint)==0;
    }
    static byte[] Data(string file,int limit=8*1024*1024){
        Require(Normal(file));
        using(var f=File.OpenRead(file)){
            Require(f.Length<=limit);return Bounded(f,limit);
        }
    }
    static Dictionary<string,object> Settings(string file){
        return Json.Deserialize<Dictionary<string,object>>(Utf8Strict.GetString(Data(Path.Combine(Root,file))).TrimStart('\ufeff'));
    }
    static bool UpdateEnabled(){
        var enabled=Path.Combine(Root,"enabled");
        return File.Exists(enabled) && Normal(enabled);
    }
    static bool OptedIn(){
        return UpdateEnabled() && File.Exists(Path.Combine(Root,"widget-prefs.json")) &&
               Flag(Settings("widget-prefs.json"),"autoUpdate");
    }
    static int BridgePort(){
        var runtime=Settings("runtime.json");object port;
        if(!runtime.TryGetValue("port",out port))return 37923;
        Require(port is int && (int)port>=1024 && (int)port<=65535);
        return (int)port;
    }
    static bool ClientsClosed(){
        foreach(string name in new[]{"MultiTool","T3 Code","T3 Code (Beta)","T3 Code (Alpha)","T3 Code (Nightly)",
                                     "OpenCode","OpenCode Desktop","opencode-cli","opencode2"}){
            var active=Process.GetProcessesByName(name);
            foreach(var p in active)p.Dispose();
            if(active.Length>0)return false;
        }
        return true;
    }
    static void SaveNew(string file,byte[] bytes){
        using(var stream=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            stream.Write(bytes,0,bytes.Length);stream.Flush(true);
        }
    }
    static string TransactionFolder(){return Path.Combine(Root,"Setup","AutoUpdate.pending");}
    static string[] ManagedNames(){return Updatable.Concat(Extras).Concat(new[]{"rollback-local.json",UpdateAsset}).ToArray();}
    static void CleanTransaction(){
        var folder=TransactionFolder();
        if(!Directory.Exists(folder))return;
        Require(Normal(folder));
        foreach(string name in ManagedNames())foreach(string suffix in new[]{".new",".old"}){
            string file=Path.Combine(folder,name+suffix);
            if(File.Exists(file)){Require(Normal(file));File.Delete(file);}
        }
        string marker=Path.Combine(folder,"intent.json");
        if(File.Exists(marker)){Require(Normal(marker));File.Delete(marker);}
        Directory.Delete(folder,false); // no recursive delete of unexpected contents
    }
    static void Recover(Bundle installed){
        // Setup.exe is the commit record, always replaced LAST. If still the old
        // version after a power loss, undo only the files this transaction changed.
        string dir=TransactionFolder();
        if(!Directory.Exists(dir))return;
        Require(Normal(dir));
        string marker=Path.Combine(dir,"intent.json");
        if(!File.Exists(marker)){
            Require(!Directory.EnumerateFiles(dir,"*.old").Any());
            CleanTransaction();return;
        }
        var plan=Json.Deserialize<Dictionary<string,string>>(Utf8Strict.GetString(Data(marker,65536)));
        string active=Hash(Data(Installed,PackageLimit));
        if(active==plan[UpdateAsset]){CleanTransaction();return;}
        Require(active==plan["before"]);
        foreach(var name in ManagedNames().Reverse()){
            if(name==UpdateAsset || !plan.ContainsKey(name))continue;
            string backup=Path.Combine(dir,name+".old"),dest=PathFor(name);
            if(!File.Exists(backup))continue;
            var old=Data(backup);
            string expected=name=="rollback-local.json"?plan["previousJournal"]:Hash(installed.Files[name]);
            Require(Hash(old)==expected && Hash(Data(dest))==plan[name]);
            File.Replace(backup,dest,null);
        }
        CleanTransaction();
    }
    static void DisplayVersion(string tag){
        // Nonessential cosmetic registration; never create or change other installations.
        try{
            using(var key=Registry.CurrentUser.OpenSubKey(UninstallKey,true)){
                if(key!=null && string.Equals((string)key.GetValue("InstallLocation"),Root,StringComparison.OrdinalIgnoreCase))
                    key.SetValue("DisplayVersion",tag.Substring(1));
            }
        }catch(UnauthorizedAccessException){}catch(System.Security.SecurityException){}catch(IOException){}
    }
    sealed class ClickEligibilityChanged : Exception {
        public readonly int Code;
        public ClickEligibilityChanged(int code){Code=code;}
    }
    static void CheckApplyEligibility(bool explicitClick,int port,bool checkPort){
        if(explicitClick){
            if(!UpdateEnabled())throw new ClickEligibilityChanged(2);
            if(checkPort && BridgePort()!=port)throw new ClickEligibilityChanged(3);
        }else Require(OptedIn() && (!checkPort || BridgePort()==port));
    }
    static void ApplyBundle(Bundle installed,Bundle next,byte[] installer,string version,int reservedPort,bool explicitClick){
        // Only immutable-identical bundles enter this transaction. Desktop,
        // harness and helper processes do not load these widget/guide files.
        // Running Relay work is still excluded by the caller's exclusive lease.
        Require(installed.SameDependencies(next));
        var staging=TransactionFolder();
        Require(!Directory.Exists(staging) && !File.Exists(staging));
        var replacements=new Dictionary<string,byte[]>();
        var plan=new Dictionary<string,string>();
        var rollback=new Dictionary<string,object>();
        foreach(var name in Updatable.Concat(Extras)){
            var previous=installed.Files[name];
            Require(Hash(Data(PathFor(name)))==Hash(previous)); // preserve local edits
            if(Hash(previous)==Hash(next.Files[name]))continue;
            replacements.Add(name,next.Files[name]);
            if(Updatable.Contains(name))
                rollback.Add(name,new {old=Convert.ToBase64String(previous),after=Hash(next.Files[name]),path=PathFor(name)});
        }
        if(rollback.Count>0){
            plan["previousJournal"]=Hash(Data(PathFor("rollback-local.json")));
            replacements.Add("rollback-local.json",Utf8Strict.GetBytes(Json.Serialize(rollback)+"\n"));
        }
        plan["before"]=Hash(Data(Installed,PackageLimit));
        replacements.Add(UpdateAsset,installer);
        Directory.CreateDirectory(staging);Require(Normal(staging));
        try{
            foreach(var pair in replacements){
                string tmp=Path.Combine(staging,pair.Key+".new");
                SaveNew(tmp,pair.Value);plan[pair.Key]=Hash(pair.Value);
                Require(Hash(Data(tmp,PackageLimit))==plan[pair.Key]);
                if(pair.Key==UpdateAsset)Require(FileVersionInfo.GetVersionInfo(tmp).ProductVersion==version.Substring(1));
            }
            SaveNew(Path.Combine(staging,"intent.json"),Utf8Strict.GetBytes(Json.Serialize(plan)));
            CheckApplyEligibility(explicitClick,reservedPort,true);
            foreach(var name in ManagedNames()){
                if(!replacements.ContainsKey(name))continue;
                var target=PathFor(name);
                string before=name==UpdateAsset?plan["before"]:name=="rollback-local.json"?
                    plan["previousJournal"]:Hash(installed.Files[name]);
                Require(Hash(Data(target,PackageLimit))==before);
                if(name==UpdateAsset)CheckApplyEligibility(explicitClick,reservedPort,explicitClick);
                File.Replace(Path.Combine(staging,name+".new"),target,Path.Combine(staging,name+".old"));
            }
        }catch{
            Recover(installed);throw;
        }
        // The old running EXE can remain locked until this process exits. The
        // committed intent is recognised and cleaned up on the next check.
        try{CleanTransaction();}catch(IOException){}catch(UnauthorizedAccessException){}
        DisplayVersion(version);
    }
    static bool InstalledUpdater(){
        return string.Equals(App.Location,Installed,StringComparison.OrdinalIgnoreCase) &&
               Normal(Root) && Normal(Path.GetDirectoryName(Installed)) && Normal(Installed);
    }
    static bool Unmodified(Bundle installed){
        return Modules.Concat(Extras).All(name=>File.Exists(PathFor(name)) &&
               Hash(Data(PathFor(name)))==Hash(installed.Files[name]));
    }
    // After the old (mapped) Setup exits, only clean a proven commit. This
    // separate verb neither looks for a release nor attempts an uncommitted
    // recovery and needs no stored preference or bridge traffic.
    static int FinishUpdate(){
        try{
            if(!InstalledUpdater() || !UpdateEnabled())return 5;
            bool mine;
            using(var gate=new Mutex(true,@"Local\MultiToolRelay.Setup",out mine)){
                if(!mine)return 3;
                if(!InstalledUpdater() || !UpdateEnabled() ||
                   FileVersionInfo.GetVersionInfo(Installed).ProductVersion!=TagOf(App).Substring(1))return 5;
                string dir=TransactionFolder(),marker=Path.Combine(dir,"intent.json");
                if(!Directory.Exists(dir))return File.Exists(dir)?1:0;
                Require(Normal(dir));
                if(!File.Exists(marker))return 3;
                string raw=Utf8Strict.GetString(Data(marker,65536));
                var plan=Json.Deserialize<Dictionary<string,string>>(raw);
                var allowed=new HashSet<string>(ManagedNames().Concat(new[]{"before","previousJournal"}),StringComparer.Ordinal);
                Require(plan!=null && plan.Count>=2 && plan.ContainsKey("before") && plan.ContainsKey(UpdateAsset) &&
                        plan.ContainsKey("previousJournal")==plan.ContainsKey("rollback-local.json") &&
                        plan.All(p=>allowed.Contains(p.Key) && p.Value!=null && Regex.IsMatch(p.Value,@"\A[0-9a-f]{64}\z")) &&
                        Json.Serialize(plan)==raw);
                if(Hash(Data(Installed,PackageLimit))!=plan[UpdateAsset])return 3;
                // Install bytes match the written commit record. Refuse unexpected,
                // edited or linked staging entries before deleting any of them.
                var backups=new HashSet<string>(ManagedNames().Where(n=>plan.ContainsKey(n)).Select(n=>n+".old"),
                                               StringComparer.Ordinal);
                foreach(string file in Directory.EnumerateFileSystemEntries(dir)){
                    string name=Path.GetFileName(file);
                    Require((name=="intent.json" || backups.Contains(name)) && File.Exists(file) && Normal(file));
                    if(name==UpdateAsset+".old")Require(Hash(Data(file,PackageLimit))==plan["before"]);
                    if(name=="rollback-local.json.old")Require(Hash(Data(file))==plan["previousJournal"]);
                }
                var installed=new Bundle(App);
                foreach(var name in ManagedNames().Where(n=>n!=UpdateAsset && plan.ContainsKey(n))){
                    Require(Hash(Data(PathFor(name)))==plan[name]);
                    if(name!="rollback-local.json")Require(Hash(installed.Files[name])==plan[name]);
                }
                CleanTransaction();
                return 0;
            }
        }catch(Exception){return 1;}
    }
    // Notification channel: never download the EXE, acquire a lease, write files
    // or start maintenance. "available" means a newer manifest was authenticated;
    // compatibility of the remote payload is known ONLY during --auto-update.
    // stdout: one bounded ASCII JSON line, or empty on error (exit 1).
    static int CheckUpdate(){
        try{
            Require(InstalledUpdater());
            string current=TagOf(App);Require(ReleaseVersion(current)!=null);
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            ServicePointManager.CheckCertificateRevocationList=true;
            string latest=Newest(current,true),applicability="current";
            int code=0;
            if(latest!=current){
                int size;VerifiedManifest(current,latest,out size);
                bool manual=!Unmodified(new Bundle(App));
                applicability=manual?"manual":"available";code=manual?5:6;
            }
            // Do not emit stale results if Setup changed during the network call.
            Require(InstalledUpdater() && FileVersionInfo.GetVersionInfo(Installed).ProductVersion==current.Substring(1));
            byte[] line=Utf8Strict.GetBytes(Json.Serialize(new {current,latest,applicability})+"\n");
            Require(line.Length<=256);
            using(var stdout=Console.OpenStandardOutput())stdout.Write(line,0,line.Length);
            return code;
        }catch(Exception){ return 1; }
    }
    // One-click fallback for an incompatible signed bundle. We hold a read lock
    // (no writes/deletes) through the child's lifetime and verify file identity
    // again through a delete handle. An unexpected replacement is never deleted.
    [StructLayout(LayoutKind.Sequential)]
    struct DownloadIdentity {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Written;
        public uint Volume, SizeHigh, SizeLow, Links, IdHigh, IdLow;
        public bool Same(DownloadIdentity other){
            return Volume==other.Volume && IdHigh==other.IdHigh && IdLow==other.IdLow &&
                   Created.dwHighDateTime==other.Created.dwHighDateTime && Created.dwLowDateTime==other.Created.dwLowDateTime;
        }
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern SafeFileHandle CreateFileW(string name,uint access,uint share,IntPtr security,
                                             uint creation,uint flags,IntPtr template);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool CreateDirectoryW(string name,IntPtr security);
    [DllImport("kernel32.dll",SetLastError=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool GetFileInformationByHandle(SafeFileHandle handle,out DownloadIdentity info);
    [DllImport("kernel32.dll",SetLastError=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool SetFileInformationByHandle(SafeFileHandle handle,int kind,ref byte remove,uint size);
    static SafeFileHandle OpenDownloadPath(string path,uint access,uint share,bool directory){
        // OPEN_EXISTING, OPEN_REPARSE_POINT, and BACKUP_SEMANTICS (directories).
        return CreateFileW(path,access,share,IntPtr.Zero,3,directory?0x02200000u:0x00200000u,IntPtr.Zero);
    }
    static DownloadIdentity DownloadInfo(SafeFileHandle handle,bool directory){
        Require(!handle.IsInvalid);
        DownloadIdentity result;
        Require(GetFileInformationByHandle(handle,out result));
        Require((result.Attributes&0x400)==0 && ((result.Attributes&0x10)!=0)==directory &&
                (directory || result.Links==1));
        return result;
    }
    static string StreamDigest(Stream stream){
        using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }
    static void CleanDownload(string file,DownloadIdentity? expected,long size,string digest){
        try{
            if(!expected.HasValue)return;
            using(var handle=OpenDownloadPath(file,0x80010000,0,false)){
                var found=DownloadInfo(handle,false);
                if(!found.Same(expected.Value))return;
                using(var stream=new FileStream(handle,FileAccess.Read)){
                    if(stream.Length!=size || StreamDigest(stream)!=digest)return;
                    byte remove=1;
                    SetFileInformationByHandle(handle,4,ref remove,1); // FileDispositionInfo
                }
            }
        }catch(IOException){}catch(UnauthorizedAccessException){}
    }
    static void CleanDownloadFolder(string dir,DownloadIdentity? expected){
        try{
            if(!expected.HasValue)return;
            using(var handle=OpenDownloadPath(dir,0x10000,0,true)){
                if(!DownloadInfo(handle,true).Same(expected.Value))return;
                byte remove=1;
                SetFileInformationByHandle(handle,4,ref remove,1); // empty directories only
            }
        }catch(IOException){}catch(UnauthorizedAccessException){}
    }
    static int OpenVerifiedWizard(byte[] bytes,string tag,string current,int port,ClientWindow consentOwner){
        bool mine;
        using(var single=new Mutex(true,@"Local\MultiToolRelay.ClickWizard",out mine)){
            if(!mine)return 3;
            string parent=Path.GetDirectoryName(Installed);
            string dir=Path.Combine(parent,"RelayUpdate-"+Guid.NewGuid().ToString("N"));
            string file=Path.Combine(dir,UpdateAsset);
            DownloadIdentity? dirId=null,fileId=null;
            string digest=Hash(bytes);
            try{
                // No reparse points, and deny renames of the installation
                // directories until the target has exited and cleanup is done.
                using(var rootPin=OpenDownloadPath(Root,0,3,true))
                using(var setupPin=OpenDownloadPath(parent,0,3,true)){
                    DownloadInfo(rootPin,true);DownloadInfo(setupPin,true);
                    Require(CreateDirectoryW(dir,IntPtr.Zero)); // CREATE_NEW semantics
                    try{
                        using(var dirPin=OpenDownloadPath(dir,0,3,true)){
                            dirId=DownloadInfo(dirPin,true);
                            try{
                                SaveNew(file,bytes);
                                using(var readOnly=OpenDownloadPath(file,0x80000000,1,false))
                                using(var stream=new FileStream(readOnly,FileAccess.Read)){
                                    var owned=DownloadInfo(readOnly,false);
                                    Require(stream.Length==bytes.Length && StreamDigest(stream)==digest);
                                    fileId=owned;
                                    Require(FileVersionInfo.GetVersionInfo(file).ProductVersion==tag.Substring(1));
                                    if(!InstalledUpdater() || FileVersionInfo.GetVersionInfo(Installed).ProductVersion!=current.Substring(1))return 5;
                                    if(!UpdateEnabled())return 2;
                                    if(Directory.Exists(TransactionFolder()) || BridgePort()!=port)return 3;
                                    if(consentOwner!=null){
                                        var proven=VerifiedIdleBridgeOwner(port);
                                        if(proven==null || !consentOwner.SameWindow(proven))return 3;
                                    }else using(var lease=new Socket(AddressFamily.InterNetwork,SocketType.Stream,ProtocolType.Tcp)){
                                        lease.ExclusiveAddressUse=true;
                                        try{lease.Bind(new IPEndPoint(IPAddress.Loopback,port));}catch(SocketException){return 3;}
                                        if(!ClientsClosed())return 3;
                                    }
                                    // The interactive Setup validates its own mutex and
                                    // runtime state again, and never changes settings
                                    // before the user explicitly approves in that UI.
                                    using(var child=Process.Start(new ProcessStartInfo(file,consentOwner==null?"":"--consent-update"){WorkingDirectory=dir,UseShellExecute=false})){
                                        Require(child!=null);
                                        try{
                                            byte[] line=Utf8Strict.GetBytes(Json.Serialize(new {handoff=tag})+"\n");
                                            using(var stdout=Console.OpenStandardOutput())stdout.Write(line,0,line.Length);
                                        }catch(IOException){}catch(UnauthorizedAccessException){}
                                        child.WaitForExit();
                                        return 7;
                                    }
                                }
                            }finally{CleanDownload(file,fileId,bytes.Length,digest);}
                        }
                    }finally{CleanDownloadFolder(dir,dirId);}
                }
            }catch(IOException){return 5;}catch(UnauthorizedAccessException){return 5;}
             catch(System.ComponentModel.Win32Exception){return 5;}
        }
    }
    // 0 current, 1 unavailable/untrusted, 2 disabled, 3 in use/recovery,
    // 4 updated, 5 use the normal installer, 7 verified installer was opened.
    // Explicit clicks authorize exactly one tag in memory, not a newer feed entry
    // and not a change to the stored automatic update preference.
    static int RunUpdate(string explicitTag=null,bool allowDialog=false){
        try{
            bool explicitClick=explicitTag!=null;
            if(!InstalledUpdater())return 5;
            if(!(explicitClick?UpdateEnabled():OptedIn()))return 2;
            string current=TagOf(App);Require(ReleaseVersion(current)!=null);
            if(explicitClick && !Later(explicitTag,current))return explicitTag==current?0:1;
            // No lock around network IO. A user starting work during download
            // always wins. Reread all mutable state after acquiring the lease.
            string candidate=null;
            byte[] binary=null;
            if(!Directory.Exists(TransactionFolder())){
                ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
                ServicePointManager.CheckCertificateRevocationList=true;
                candidate=explicitClick?explicitTag:Newest(current);
                if(candidate==current)return 0;
                binary=VerifiedInstaller(current,candidate);
            }
            bool mine;
            int port;
            ClientWindow consentOwner=null;
            using(var gate=new Mutex(true,@"Local\MultiToolRelay.Setup",out mine)){
                if(!mine)return 3;
                if(!(explicitClick?UpdateEnabled():OptedIn()))return 2;
                var installed=new Bundle(App);
                port=BridgePort();
                using(var lease=new Socket(AddressFamily.InterNetwork,SocketType.Stream,ProtocolType.Tcp)){
                    lease.ExclusiveAddressUse=true;
                    bool leased=false;
                    try{lease.Bind(new IPEndPoint(IPAddress.Loopback,port));leased=true;}
                    catch(SocketException){if(!explicitClick || !allowDialog || binary==null)return 3;}
                    // A stale updater that raced with a repair/update may not overwrite it.
                    if(!InstalledUpdater() || FileVersionInfo.GetVersionInfo(Installed).ProductVersion!=current.Substring(1))return 5;
                    if(Directory.Exists(TransactionFolder())){if(leased)Recover(installed);return 3;}
                    if(binary==null)return 3;
                    // Reflection only, and only after authenticating the complete byte array.
                    var metadata=Assembly.ReflectionOnlyLoad(binary);
                    Require(metadata.ReflectionOnly && TagOf(metadata)==candidate);
                    Require(Hash(ResourceBytes(metadata,"UpdatePublic.xml",4096))==Hash(Resource("UpdatePublic.xml")));
                    var next=new Bundle(metadata);
                    bool compatible=installed.SameDependencies(next) && Unmodified(installed);
                    if(compatible && leased){
                        ApplyBundle(installed,next,binary,candidate,port,explicitClick);
                        return 4;
                    }
                    if(!leased){
                        if(!compatible)return 3;
                        consentOwner=VerifiedIdleBridgeOwner(port);
                        if(consentOwner==null)return 3;
                    }else{
                        if(!explicitClick || !allowDialog)return 5;
                        // Different dependencies still require the ordinary wizard.
                        if(!ClientsClosed())return 3;
                    }
                }
            }
            // Only the explicit command reaches this branch. The verified standard
            // wizard uses the same Setup mutex/lease and requests its own install
            // consent. Release our locks before opening it; never automate its UI.
            return OpenVerifiedWizard(binary,candidate,current,port,consentOwner);
        }catch(ClickEligibilityChanged state){return state.Code;}
         catch(Exception){ return 1;}
    }
}

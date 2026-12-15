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
using System.Security.Principal;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;
using IOPath=System.IO.Path;
using Proc=System.Diagnostics.Process;
[assembly:AssemblyTitle("MultiTool Relay Setup")]
[assembly:AssemblyProduct("MultiTool Relay")]
[assembly:AssemblyDescription("Personal installation and maintenance for MultiTool Relay")]
[assembly:AssemblyVersion("1.0.0.0")]
[assembly:AssemblyFileVersion("0.1.0.17")]
[assembly:AssemblyInformationalVersion("0.1.0-beta.17")]

internal sealed partial class Setup {
    static readonly Assembly App=Assembly.GetExecutingAssembly();
    static readonly string Root=IOPath.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"MultiToolOpenCodeBridgeGlobal");
    static readonly string Installed=IOPath.Combine(Root,"Setup","MultiTool-Relay-Setup.exe");
    static readonly string Guide=IOPath.Combine(Root,"Setup","relay-windows-guide.html");
    static readonly string Menu=IOPath.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs),"MultiTool Relay");
    static readonly string Stage=IOPath.Combine(IOPath.GetTempPath(),"RelayWizard-"+Guid.NewGuid().ToString("N"));
    const string UninstallKey=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\MultiToolRelay";
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    Window w;
    bool working, busy, maint, done, repaired, canLaunch, notice, initialMaintenance, consentOnly;
    Dictionary<string,object> info=new Dictionary<string,object>();
    string target="";

    static string Quote(string path){return "\""+path+"\"";}
    static void Hidden(ProcessStartInfo i){
        i.CreateNoWindow=true;i.UseShellExecute=false;i.WindowStyle=ProcessWindowStyle.Hidden;
    }
    static byte[] Resource(string key){
        using(var s=App.GetManifestResourceStream(key))using(var m=new MemoryStream()){s.CopyTo(m);return m.ToArray();}
    }
    static string Hash(byte[] bytes){
        using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
    }
    static void Prepare(){
        byte[] bytes=Resource("Payload.zip");
        if(Hash(bytes)!=BuildInfo.Digest)throw new InvalidDataException("Не совпала контрольная сумма пакета.");
        Directory.CreateDirectory(Stage);
        using(var zip=new ZipArchive(new MemoryStream(bytes),ZipArchiveMode.Read))foreach(var e in zip.Entries){
            string path=IOPath.GetFullPath(IOPath.Combine(Stage,e.FullName));
            if(!path.StartsWith(Stage+IOPath.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)||e.FullName.Contains(":"))
                throw new InvalidDataException("Недопустимое имя в пакете.");
            Directory.CreateDirectory(IOPath.GetDirectoryName(path));
            e.ExtractToFile(path,false);
        }
    }
    static BitmapImage ImageData(byte[] data){
        var im=new BitmapImage();
        using(var m=new MemoryStream(data)){im.BeginInit();im.CacheOption=BitmapCacheOption.OnLoad;im.StreamSource=m;im.EndInit();}
        im.Freeze();return im;
    }
    static bool Flag(Dictionary<string,object> d,string name){object v;return d.TryGetValue(name,out v)&&v is bool&&(bool)v;}
    static Dictionary<string,object> Run(string command, Action<string> message){
        if(!new[]{"probe","selftest","install opencode","install both","install t3","rollback","disable","purge"}.Contains(command))
            throw new ArgumentException("Unknown setup request");
        var start=new ProcessStartInfo(IOPath.Combine(Stage,"python","python.exe"),
            "-I -B -u -X utf8 "+Quote(IOPath.Combine(Stage,"host.py"))+" "+command);
        Hidden(start);start.WorkingDirectory=Stage;
        start.RedirectStandardOutput=true;start.RedirectStandardError=true;
        start.StandardOutputEncoding=Encoding.UTF8;start.StandardErrorEncoding=Encoding.UTF8;
        Dictionary<string,object> last=null;
        using(var p=new Proc{StartInfo=start}){
            p.Start();
            var error=p.StandardError.ReadToEndAsync();
            string line;
            while((line=p.StandardOutput.ReadLine())!=null){
                if(line.StartsWith("RELAY:",StringComparison.Ordinal)){
                    last=Json.Deserialize<Dictionary<string,object>>(line.Substring(6));
                    message(":"+last["label"]);
                }else message(line);
            }
            p.WaitForExit();
            string details=error.GetAwaiter().GetResult().Trim();
            if(p.ExitCode!=0)throw new InvalidOperationException(details.Length>0?details:"Ошибка установщика. Код "+p.ExitCode);
            if(details.Length>0)message(details);
        }
        string expected=command=="probe"?"probe":command=="selftest"?"selftest":command.StartsWith("install ")?"verified":null;
        if(expected!=null&&(last==null||Convert.ToString(last["label"])!=expected))
            throw new InvalidOperationException("Нет подтверждения завершения.");
        if(command.StartsWith("install ")&&(last==null||Convert.ToString(last["target"])!=command.Substring(8)))
            throw new InvalidOperationException("Подтверждён неверный вариант установки.");
        return last;
    }
    static void WriteResult(string path,object data){
        using(var s=new FileStream(path,FileMode.CreateNew,FileAccess.Write))
        using(var t=new StreamWriter(s,new UTF8Encoding(false)))t.Write(Json.Serialize(data));
    }
    [STAThread]
    public static int Main(string[] args){
        if(args.Length==1 && args[0]=="--check-update")return CheckUpdate();
        if(args.Length==1 && args[0]=="--auto-update")return RunUpdate();
        if(args.Length==2 && args[0]=="--install-update")return RunUpdate(args[1]);
        if(args.Length==3 && args[0]=="--install-update" && args[2]=="--allow-dialog")return RunUpdate(args[1],true);
        if(args.Length==1 && args[0]=="--finish-update")return FinishUpdate();
        bool automation=args.Length==2 && (args[0]=="--probe"||args[0]=="--self-test"||args[0]=="--preview");
        try{
            if(!Environment.Is64BitOperatingSystem||Environment.OSVersion.Version.Major<10)
                throw new InvalidOperationException("Требуется Windows 10 или 11 x64.");
            bool consent=args.Length==1 && args[0]=="--consent-update";
            if(!automation && !consent && args.Length>0 && !(args.Length==1 && args[0]=="--maintenance"))
                throw new InvalidOperationException("Неизвестный параметр запуска.");
            if(consent && string.Equals(App.Location,Installed,StringComparison.OrdinalIgnoreCase))return 5;
            if(!automation && string.Equals(App.Location,Installed,StringComparison.OrdinalIgnoreCase)){
                // Run outside the managed folder so maintenance can remove it without unlocking or killing any process.
                var payload=File.ReadAllBytes(Installed);
                string path=IOPath.Combine(IOPath.GetTempPath(),"RelayMaintenance-"+Hash(payload)+".exe");
                if(!File.Exists(path))File.Copy(Installed,path,false);
                if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0||Hash(File.ReadAllBytes(path))!=Hash(payload))
                    throw new InvalidDataException("Проверка временной копии мастера не пройдена.");
                using(var maintenance=StartPrivateProcess(path,"--maintenance",IOPath.GetDirectoryName(path))){}
                return 0;
            }
            Prepare();
            if(automation){
                if(args[0]=="--preview"){
                    var win=new Setup();win.Init();win.ShowSelection(new Dictionary<string,object>{{"t3",true},{"desktop",true},{"multi",true},{"cli",true}});
                    win.Capture(args[1]);
                }else WriteResult(args[1],Run(args[0]=="--probe"?"probe":"selftest",delegate{}));
                return 0;
            }
            bool mine;
            using(var gate=new Mutex(true,@"Local\MultiToolRelay.Setup",out mine)){
                if(!mine){MessageBox.Show("Мастер уже открыт.","MultiTool Relay");return 2;}
                var app=new Application();
                var wizard=new Setup();wizard.Init();wizard.initialMaintenance=!consent && args.Length==1;
                wizard.consentOnly=consent;
                wizard.w.Loaded+=delegate{wizard.Detect();};
                return app.Run(wizard.w);
            }
        }catch(Exception e){
            if(automation){
                if(args[0]!="--preview"&&!File.Exists(args[1]))try{WriteResult(args[1],new{ok=false,error=e.Message});}catch{}
            }else MessageBox.Show(e.Message,"MultiTool Relay",MessageBoxButton.OK,MessageBoxImage.Error);
            return 1;
        }finally{
            try{if(Directory.Exists(Stage) && IOPath.GetDirectoryName(Stage).TrimEnd('\\').Equals(IOPath.GetTempPath().TrimEnd('\\'),StringComparison.OrdinalIgnoreCase)
                 && IOPath.GetFileName(Stage).StartsWith("RelayWizard-") && (File.GetAttributes(Stage)&FileAttributes.ReparsePoint)==0)
                    Directory.Delete(Stage,true);}catch{}
        }
    }
    T Get<T>(string name) where T:class{return (T)w.FindName(name);}
    Button B(string name){return Get<Button>(name);}
    TextBlock T(string name){return Get<TextBlock>(name);}
    CheckBox C(string name){return Get<CheckBox>(name);}
    void Visible(string name,bool yes){Get<FrameworkElement>(name).Visibility=yes?Visibility.Visible:Visibility.Collapsed;}
    void Init(){
        using(var m=new MemoryStream(Resource("Wizard.xaml")))w=(Window)XamlReader.Load(m);
        w.Icon=ImageData(Resource("RelayIcon.png"));
        w.MaxHeight=SystemParameters.WorkArea.Height;
        w.MaxWidth=SystemParameters.WorkArea.Width;
        Get<Image>("Hero").Source=ImageData(Resource("Hero.png"));
        var icons=Json.Deserialize<Dictionary<string,string>>(File.ReadAllText(IOPath.Combine(Stage,"widget-icons.json")));
        foreach(var item in new[]{"OCLogo:opencode","T3Logo:t3","MTLogo:multitool"}){
            var p=item.Split(':');Get<Image>(p[0]).Source=ImageData(Convert.FromBase64String(icons[p[1]]));
        }
        w.Closing+=delegate(object s,System.ComponentModel.CancelEventArgs e){if(working)e.Cancel=true;};
        C("OC").Click+=delegate{Refresh();};C("T3").Click+=delegate{Refresh();};
        B("Back").Click+=delegate{if(maint||done&&!canLaunch)Detect();else w.Close();};
        B("Tools").Click+=delegate{Maintenance();};
        B("Check").Click+=delegate{Detect();};
        B("Undo").Click+=delegate{Apply("rollback");};
        B("Disable").Click+=delegate{Apply("disable");};
        B("Erase").Click+=delegate{Apply("purge");};
        B("Next").Click+=delegate{
            if(working||busy)return;
            if(canLaunch){LaunchWidget();return;}
            if(done){w.Close();return;}
            if(maint)return;
            if(target!="")Apply("install "+target);
        };
    }
    void Capture(string path){
        FrameworkElement element=(FrameworkElement)w.Content;
        var size=new Size(732,615);
        element.Measure(size);element.Arrange(new Rect(size));element.UpdateLayout();
        var image=new RenderTargetBitmap((int)size.Width*2,(int)size.Height*2,192,192,PixelFormats.Pbgra32);
        image.Render(element);
        var encoder=new PngBitmapEncoder();encoder.Frames.Add(BitmapFrame.Create(image));
        using(var stream=new FileStream(path,FileMode.CreateNew))encoder.Save(stream);
    }
    void Page(string block){
        foreach(string id in new[]{"Selection","Maintenance","Process"})Visible(id,id==block);
        maint=block=="Maintenance";
        Visible("Tools",block=="Selection");Visible("Check",block=="Selection");Visible("Next",!maint);
        B("Back").Content=maint?"Назад":"Закрыть";B("Back").IsEnabled=!working;
    }
    async void Detect(){
        if(busy||working)return;
        busy=true;done=false;canLaunch=false;
        Page("Selection");
        B("Next").IsEnabled=B("Tools").IsEnabled=B("Check").IsEnabled=C("OC").IsEnabled=C("T3").IsEnabled=false;
        T("Heading").Text="Куда подключить модели?";T("Intro").Text="Проверяем установленные приложения…";
        try{
            var p=await Task.Run(()=>Run("probe",delegate{}));
            ShowSelection(p);
            if(initialMaintenance){initialMaintenance=false;if(Flag(info,"exists"))Maintenance();}
        }catch(Exception e){T("Intro").Text=e.Message;}
        finally{busy=false;B("Check").IsEnabled=!consentOnly;}
        if(consentOnly){
            object previous;
            var current=info.TryGetValue("target",out previous)?previous as string:null;
            if(current!=null && Flag(info,"installed"))Apply("install "+current);
            else w.Close(); // never guess or offer a profile migration in a click handoff
        }
    }
    void ShowSelection(Dictionary<string,object> d){
        info=d;
        repaired=Flag(d,"installed");
        T("Heading").Text="Куда подключить модели?";
        T("Intro").Text="Выберите одно приложение или оба сразу.";
        bool oc=Flag(d,"cli"),t3=Flag(d,"t3");
        object priorTarget;
        string previous=d.TryGetValue("target",out priorTarget)?priorTarget as string:null;
        previous=previous??(repaired?"unknown":"");
        if(previous=="both" && (!oc || !t3))previous="unknown";
        C("OC").IsEnabled=oc;C("OC").IsChecked=oc && (previous=="" || previous=="opencode" || previous=="both");
        C("T3").IsEnabled=t3;C("T3").IsChecked=t3 && (previous=="" || previous=="t3" || previous=="both");
        T("OCLabel").Text=oc?(Flag(d,"desktop")?"Установлен":"Найден CLI"):Flag(d,"desktop")?"Не найден CLI 2.x":"Не найден";
        T("T3Label").Text=t3?"Установлен":"Не найден";
        T("MTLabel").Text=Flag(d,"multi")?"MultiTool установлен":"MultiTool не найден";
        B("Tools").IsEnabled=Flag(d,"exists");
        B("Next").Content=repaired?"Обновить":"Установить";
        Refresh();
    }
    void Refresh(){
        bool oc=C("OC").IsChecked==true,t3=C("T3").IsChecked==true,multi=Flag(info,"multi");
        target=oc?(t3?"both":"opencode"):(t3?"t3":"");
        B("Next").IsEnabled=multi&&target!="";
        T("Hint").Text=!multi?"Установите MultiTool, затем нажмите «Проверить снова».":target==""?"Нужен OpenCode 2 или T3 Code. Установите приложение или выберите его выше.":"Для запросов оставьте MultiTool запущенным и войдите в аккаунт.";
        T("Info").Text=(target=="t3"&&!Flag(info,"cached")?"Без совместимого CLI мастер скачает проверенный OpenCode 2 для T3. ":"")+
            (repaired?"Ранее подключённые приложения останутся активными. ":"Только для вашего профиля Windows. ")+
            "Мастер предложит закрыть открытые приложения и сохранит копию настроек.";
    }
    void Maintenance(){
        if(working)return;
        Page("Maintenance");
        T("Heading").Text="Обслуживание";
        T("Intro").Text="Для восстановления файлов вернитесь назад и запустите установку повторно.";
        B("Undo").IsEnabled=Flag(info,"backup");B("Disable").IsEnabled=Flag(info,"installed");B("Erase").IsEnabled=Flag(info,"exists");
    }
    void Log(string message){
        var log=Get<TextBox>("Log");
        if(message.StartsWith(":")){
            var prog=Get<ProgressBar>("Progress");
            switch(message){
                case ":dependencies":prog.Value=12;message="Проверка совместимости программ";break;
                case ":runtime":prog.Value=31;message="Подготовка встроенной среды Python";break;
                case ":register":prog.Value=54;message="Подключение моделей к выбранным приложениям";break;
                case ":validate":prog.Value=77;message="Сверка конфигурации и файлов";break;
                case ":verified":prog.Value=90;message="Файлы проверены";break;
            }
        }
        log.AppendText(message+Environment.NewLine);log.ScrollToEnd();
    }
    // Interactive wizard only. Never send a close request to a CLI, invisible
    // helper, another session or a new process that happens to reuse a PID.
    static readonly string[] ClientNames={"T3 Code","T3 Code (Beta)","T3 Code (Alpha)","T3 Code (Nightly)",
        "OpenCode","OpenCode Desktop","opencode-cli","opencode2","MultiTool"};
    static readonly Dictionary<string,string> DesktopFolders=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase){
        {"MultiTool","MultiTool"},{"OpenCode","ai.opencode.desktop"},{"OpenCode Desktop","ai.opencode.desktop"},
        {"T3 Code","t3code"},{"T3 Code (Beta)","t3code"},{"T3 Code (Alpha)","t3code"},{"T3 Code (Nightly)","t3code"}};
    static readonly string[] DesktopBases={
        IOPath.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs"),
        Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
        Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86)};
    [DllImport("advapi32.dll",SetLastError=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool OpenProcessToken(IntPtr process,uint rights,out SafeAccessTokenHandle token);
    [DllImport("advapi32.dll",SetLastError=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool GetTokenInformation(SafeAccessTokenHandle token,int kind,out int value,int size,out int returned);
    static bool SameWindowsUser(Proc process){
        SafeAccessTokenHandle token;
        if(!OpenProcessToken(process.Handle,0x8,out token))return false; // TOKEN_QUERY
        using(token)
        using(var owner=new WindowsIdentity(token.DangerousGetHandle()))
        using(var user=WindowsIdentity.GetCurrent()){
            // Do not relaunch a normal app at the elevated wizard's privilege
            // (or the reverse); insist on corresponding admin-token state.
            int ownerElevated,userElevated,ignored;
            return owner.User!=null && owner.User.Equals(user.User) &&
                   GetTokenInformation(token,20,out ownerElevated,4,out ignored) &&
                   GetTokenInformation(user.AccessToken,20,out userElevated,4,out ignored) &&
                   ownerElevated==userElevated;
        }
    }
    static bool KnownDesktop(string name,string path){
        string folder;
        if(!DesktopFolders.TryGetValue(name,out folder)||!IOPath.IsPathRooted(path))return false;
        foreach(string location in DesktopBases){
            if(string.IsNullOrEmpty(location))continue;
            string dir=IOPath.Combine(location,folder),candidate=IOPath.Combine(dir,name+".exe");
            if(string.Equals(path,candidate,StringComparison.OrdinalIgnoreCase) &&
               Normal(location) && Normal(dir) && Normal(candidate))return true;
        }
        return false;
    }
    sealed class ClientWindow {
        public string Name,Executable;
        public int Id;
        public long Started;
        public IntPtr Handle;
        public bool SameWindow(ClientWindow c){
            return Handle!=IntPtr.Zero && Handle==c.Handle && Name==c.Name && Id==c.Id && Started==c.Started &&
                   string.Equals(Executable,c.Executable,StringComparison.OrdinalIgnoreCase);
        }
    }
    static ClientWindow WindowOf(Proc process,string name,int session){
        var item=new ClientWindow{Name=name,Id=process.Id};
        try{
            if(name=="opencode-cli" || name=="opencode2" || process.SessionId!=session ||
               !string.Equals(process.ProcessName,name,StringComparison.OrdinalIgnoreCase) ||
               process.MainWindowHandle==IntPtr.Zero)return item;
            var module=process.MainModule;
            string path=module.FileName,product=module.FileVersionInfo.ProductName;
            if(!KnownDesktop(name,path) || !SameWindowsUser(process))return item;
            if(!string.Equals(product,name,StringComparison.OrdinalIgnoreCase) &&
               !(name=="OpenCode Desktop" && product=="OpenCode") &&
               !(name.StartsWith("T3 Code (") && product=="T3 Code"))return item;
            item.Started=process.StartTime.ToUniversalTime().Ticks;
            item.Handle=process.MainWindowHandle;
            item.Executable=path;
        }catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
         catch(IOException){}catch(UnauthorizedAccessException){}catch(System.Security.SecurityException){}
        return item;
    }
    static ClientWindow[] RunningClients(){
        var result=new List<ClientWindow>();
        using(var self=Proc.GetCurrentProcess()){
            foreach(string name in ClientNames)
                foreach(var p in Proc.GetProcessesByName(name))
                    using(p)result.Add(WindowOf(p,name,self.SessionId));
        }
        return result.ToArray();
    }
    static int InstallerPort(){
        return File.Exists(IOPath.Combine(Root,"runtime.json"))?BridgePort():37923;
    }
    static Socket ReserveBridge(){
        var lease=new Socket(AddressFamily.InterNetwork,SocketType.Stream,ProtocolType.Tcp);
        try{
            lease.ExclusiveAddressUse=true;
            lease.Bind(new IPEndPoint(IPAddress.Loopback,InstallerPort()));
            return lease;
        }catch{lease.Dispose();throw;}
    }
    sealed class ActiveRequests : Exception {}
    static void CheckIdle(){
        // No bearer token, redirects, proxy or logs for the local queue probe.
        try{using(ReserveBridge())return;}catch(SocketException e){
            if(e.SocketErrorCode!=SocketError.AddressAlreadyInUse && e.SocketErrorCode!=SocketError.AccessDenied)throw;
        }
        RequireIdleQueue(InstallerPort(),false);
    }
    static void RequireIdleQueue(int port,bool strict){
        Require(UpdateEnabled() && File.Exists(IOPath.Combine(Root,"runtime.json")));
        var req=(HttpWebRequest)WebRequest.Create("http://127.0.0.1:"+port+"/status-data");
        req.Proxy=null;req.AllowAutoRedirect=false;req.UseDefaultCredentials=false;req.KeepAlive=false;
        req.Timeout=1500;req.ReadWriteTimeout=1500;
        using(var response=(HttpWebResponse)req.GetResponse())
        using(var stream=response.GetResponseStream()){
            Require(response.StatusCode==HttpStatusCode.OK && response.ContentLength>0 && response.ContentLength<=524288);
            var timer=Stopwatch.StartNew();
            byte[] bytes=new byte[(int)response.ContentLength];
            for(int offset=0;offset<bytes.Length;){
                int n=stream.Read(bytes,offset,bytes.Length-offset);
                Require(n>0 && timer.ElapsedMilliseconds<=2500);offset+=n;
            }
            var status=Json.Deserialize<Dictionary<string,object>>(Utf8Strict.GetString(bytes));
            var queue=(Dictionary<string,object>)status["queue"];
            Require(object.Equals(status["status"],"ok"));
            if(!object.Equals(queue["running"],0) || !object.Equals(queue["queued"],0) || status["active"]!=null)
                throw new ActiveRequests();
            if(strict){
                var jobs=status["active_jobs"] as System.Collections.IList;
                Require(jobs!=null && jobs.Count==0);
            }
        }
    }
    [DllImport("iphlpapi.dll")]
    static extern uint GetExtendedTcpTable(IntPtr table,ref int bytes,bool sorted,int addressFamily,int tableClass,uint reserved);
    [StructLayout(LayoutKind.Sequential)]
    struct ListenerProcessInfo {
        public IntPtr Exit, Environment, Affinity, Priority, Id, Parent;
    }
    [DllImport("ntdll.dll")]
    static extern int NtQueryInformationProcess(IntPtr process,int kind,out ListenerProcessInfo info,int size,out int written);
    static int RelayListenerPid(int port){
        int bytes=0;
        // AF_INET + TCP_TABLE_OWNER_PID_LISTENER. Exclude wildcard or ambiguous owners.
        if(GetExtendedTcpTable(IntPtr.Zero,ref bytes,false,2,3,0)!=122 || bytes<4 || bytes>4*1024*1024)return 0;
        var handle=Marshal.AllocHGlobal(bytes);
        try{
            if(GetExtendedTcpTable(handle,ref bytes,false,2,3,0)!=0)return 0;
            int count=Marshal.ReadInt32(handle),matched=0;
            if(count<0 || count>(bytes-4)/24)return 0;
            for(int i=0;i<count;i++){
                int row=4+i*24;
                int p=Marshal.ReadInt32(handle,row+8);
                if(((p&255)<<8 | (p>>8)&255)!=port)continue;
                if(matched!=0 || Marshal.ReadInt32(handle,row)!=2 ||
                   Marshal.ReadInt32(handle,row+4)!=0x0100007f)return 0;
                matched=Marshal.ReadInt32(handle,row+20);
            }
            return matched>0?matched:0;
        }finally{Marshal.FreeHGlobal(handle);}
    }
    static ClientWindow VerifiedIdleBridgeOwner(int port){
        try{
            if(!UpdateEnabled() || BridgePort()!=port)return null;
            int pid=RelayListenerPid(port);
            if(pid==0)return null;
            string tools=IOPath.Combine(Root,"tools"),pythonHome=IOPath.Combine(tools,"python-3.14.11-x64");
            string expected=IOPath.Combine(pythonHome,"python.exe");
            if(!Normal(Root) || !Normal(tools) || !Normal(pythonHome) || !Normal(expected))return null;
            object configured;
            if(!Settings("runtime.json").TryGetValue("python",out configured) ||
               !string.Equals(configured as string,expected,StringComparison.OrdinalIgnoreCase))return null;
            using(var child=Proc.GetProcessById(pid))
            using(var self=Proc.GetCurrentProcess()){
                if(child.SessionId!=self.SessionId || !SameWindowsUser(child) ||
                   !string.Equals(child.MainModule.FileName,expected,StringComparison.OrdinalIgnoreCase))return null;
                ListenerProcessInfo info;int written;
                if(NtQueryInformationProcess(child.Handle,0,out info,Marshal.SizeOf(typeof(ListenerProcessInfo)),out written)!=0 ||
                   info.Id.ToInt64()!=pid || info.Parent.ToInt64()<=0 || info.Parent.ToInt64()>int.MaxValue)return null;
                using(var parent=Proc.GetProcessById(info.Parent.ToInt32())){
                    var owner=WindowOf(parent,"MultiTool",self.SessionId);
                    if(owner.Handle==IntPtr.Zero || parent.StartTime>child.StartTime)return null;
                    // Only probe after authenticating the local process. No key,
                    // proxy, redirect or logs. A changed owner/queue fails closed.
                    RequireIdleQueue(port,true);
                    parent.Refresh();
                    if(child.HasExited || RelayListenerPid(port)!=pid || BridgePort()!=port ||
                       !owner.SameWindow(WindowOf(parent,"MultiTool",self.SessionId)))return null;
                    return owner;
                }
            }
        }catch(Exception){return null;}
    }
    sealed class RestartClient {
        public ClientWindow Window;
        public Proc Original;
        public DownloadIdentity Identity;
        public string Digest;
        public long Size;
    }
    static RestartClient RememberClient(ClientWindow window,Proc process){
        using(var file=OpenDownloadPath(window.Executable,0x80000000,1,false))
        using(var read=new FileStream(file,FileAccess.Read)){
            var meta=DownloadInfo(file,false);
            Require(read.Length>0 && read.Length<=512L*1024*1024);
            return new RestartClient{Window=window,Original=process,Identity=meta,Size=read.Length,Digest=StreamDigest(read)};
        }
    }
    static ClientWindow[] CloseApproved(ClientWindow[] approved,bool consent,int waitMs,List<RestartClient> restart){
        return CloseApprovedCore(approved,consent,waitMs,restart,delegate(ClientWindow unused){CheckIdle();},RunningClients);
    }
    static ClientWindow[] CloseApprovedCore(ClientWindow[] approved,bool consent,int waitMs,List<RestartClient> restart,
                                            Action<ClientWindow> checkIdle,Func<ClientWindow[]> remainingClients){
        if(!consent)return approved;
        using(var self=Proc.GetCurrentProcess()){
            foreach(var item in approved.Where(c=>c.Handle!=IntPtr.Zero)){
                checkIdle(item); // A request may have started while the prompt was open.
                Proc p=null;
                try{
                    p=Proc.GetProcessById(item.Id);
                    if(!item.SameWindow(WindowOf(p,item.Name,self.SessionId)))continue;
                    var candidate=RememberClient(item,p);
                    // Hashing may take a moment; recheck the same process and
                    // the Relay queue before the only allowed close operation.
                    checkIdle(item);
                    p.Refresh();
                    if(item.SameWindow(WindowOf(p,item.Name,self.SessionId)) && p.CloseMainWindow()){
                        restart.Add(candidate);p=null; // keep the live process handle for exit evidence
                    }
                }catch(ArgumentException){}catch(InvalidOperationException){}
                 catch(System.ComponentModel.Win32Exception){}catch(IOException){}catch(UnauthorizedAccessException){}
                finally{if(p!=null)p.Dispose();}
            }
        }
        var elapsed=Stopwatch.StartNew();
        for(;;){
            var remaining=remainingClients();
            if(remaining.Length==0 || elapsed.ElapsedMilliseconds>=waitMs)return remaining;
            Thread.Sleep(200);
        }
    }
    static bool IsAlreadyRunning(ClientWindow window,int session){
        var processes=Proc.GetProcessesByName(window.Name);
        try{
            foreach(var item in processes){
                try{
                    if(item.SessionId==session && SameWindowsUser(item) &&
                       string.Equals(item.MainModule.FileName,window.Executable,StringComparison.OrdinalIgnoreCase))return true;
                }catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){
                    return true; // unknown process of the same name: do not start a second copy
                }
            }
            return false;
        }finally{foreach(var item in processes)item.Dispose();}
    }
    static string RestoreClosedClients(List<RestartClient> restart){
        var failures=new List<string>();
        var started=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        using(var self=Proc.GetCurrentProcess()){
            foreach(var item in restart.OrderBy(r=>r.Window.Name=="MultiTool"?0:r.Window.Name.StartsWith("OpenCode")?1:2)){
                using(item.Original){
                    var window=item.Window;
                    try{
                        // Do not reopen an app that declined, is still leaving
                        // slowly, was restarted by the user, or changed on disk.
                        if(!item.Original.HasExited || started.Contains(window.Executable) ||
                           IsAlreadyRunning(window,self.SessionId))continue;
                        Require(KnownDesktop(window.Name,window.Executable));
                        using(var file=OpenDownloadPath(window.Executable,0x80000000,1,false))
                        using(var read=new FileStream(file,FileAccess.Read)){
                            Require(DownloadInfo(file,false).Same(item.Identity) && read.Length==item.Size &&
                                    StreamDigest(read)==item.Digest);
                            if(IsAlreadyRunning(window,self.SessionId))continue;
                            // Fixed absolute executable only. Never replay CLI
                            // arguments, workspaces, URIs or shell commands.
                            using(var process=StartPrivateProcess(window.Executable,"",IOPath.GetDirectoryName(window.Executable))){}
                            started.Add(window.Executable);
                        }
                    }catch(Exception){failures.Add(window.Name);}
                }
            }
        }
        restart.Clear();
        return failures.Count==0?"":"Не удалось безопасно открыть снова: "+string.Join(", ",failures.Distinct())+". Откройте вручную.";
    }
    Window CloseDialog(ClientWindow[] clients){return ClosePrompt(clients,false);}
    Window ClosePrompt(ClientWindow[] clients,bool updateOnly){
        var dialog=new Window{Title="MultiTool Relay",Width=480,SizeToContent=SizeToContent.Height,
            WindowStartupLocation=WindowStartupLocation.CenterOwner,ResizeMode=ResizeMode.NoResize,
            Background=w.Background,Foreground=w.Foreground,Icon=w.Icon,ShowInTaskbar=false,
            FontFamily=w.FontFamily,FontSize=14,UseLayoutRounding=true};
        if(w.IsVisible)dialog.Owner=w;
        dialog.Resources.MergedDictionaries.Add(w.Resources);
        var content=new StackPanel{Margin=new Thickness(24)};
        content.Children.Add(new TextBlock{Text="Закрыть приложения?",FontSize=22,FontWeight=FontWeights.SemiBold});
        foreach(var group in clients.GroupBy(c=>c.Name)){
            bool canRequest=group.Any(c=>c.Handle!=IntPtr.Zero);
            content.Children.Add(new TextBlock{Text=group.Key+(canRequest?"":"  ·  вручную, если останется в фоне"),
                Margin=new Thickness(0,10,0,0),FontWeight=FontWeights.SemiBold,
                Foreground=(Brush)w.FindResource(canRequest?"Accent":"Quiet")});
        }
        content.Children.Add(new TextBlock{Text="Сохраните работу и убедитесь, что в перечисленных приложениях нет активных задач. Мастер попросит окна закрыться и продолжит установку только после выхода из приложений. Принудительного завершения не будет. Закрытые мастером приложения будут открыты снова.",
            TextWrapping=TextWrapping.Wrap,Margin=new Thickness(0,16,0,20),Foreground=(Brush)w.FindResource("Quiet")});
        var actions=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right};
        var cancel=new Button{Content="Закрою сам",IsDefault=true,IsCancel=true,Margin=new Thickness(0,0,10,0)};
        var allow=new Button{Content="Закрыть и продолжить",Background=(Brush)w.FindResource("Accent"),Foreground=w.Background};
        if(updateOnly){
            cancel.Content="Отмена";
            allow.Content="Закрыть MultiTool и обновить";
            System.Windows.Automation.AutomationProperties.SetAutomationId(cancel,"relay-update-cancel-close");
            System.Windows.Automation.AutomationProperties.SetAutomationId(allow,"relay-update-allow-close");
        }
        cancel.Click+=delegate{dialog.DialogResult=false;};
        allow.Click+=delegate{dialog.DialogResult=true;};
        actions.Children.Add(cancel);actions.Children.Add(allow);content.Children.Add(actions);dialog.Content=content;
        return dialog;
    }
    async Task<bool> PrepareClients(bool install,List<RestartClient> restart){
        var list=await Task.Run(()=>RunningClients());
        if(list.Length==0)return true;
        if(install && list.Any(c=>c.Handle!=IntPtr.Zero)){
            await Task.Run(()=>CheckIdle());
            bool allowed=CloseDialog(list).ShowDialog()==true;
            if(allowed){
                T("Intro").Text="Ждём выхода из приложений. Если появится запрос на сохранение, ответьте в самом приложении.";
                list=await Task.Run(()=>CloseApproved(list,allowed,10000,restart));
                if(list.Length==0)return true;
            }
        }
        string names=string.Join(", ",list.Select(c=>c.Name).Distinct());
        T("Intro").Text="Закройте вручную: "+names+". Проверьте трей и терминал, затем повторите действие.";
        return false;
    }
    // Bootstrap for the ordinary downloaded Setup. Older installed updaters
    // can refuse on an idle desktop helper before even verifying suitability.
    // Main holds the standard Setup mutex; the same UI transaction keeps the
    // bridge lease and never calls the profile installer or shell registration.
    sealed class SignedWidgetPlan {
        public byte[] Incoming;
        public string CurrentHash,Tag;
        public Bundle Old,Next;
    }
    static int TrySignedWizardWidgetUpdate(string selected,string registered){
        SignedWidgetPlan plan;
        int check=PrepareSignedWidgetUpdate(selected,registered,out plan);
        return check==0?ApplySignedWidgetUpdate(plan):check;
    }
    static int PrepareSignedWidgetUpdate(string selected,string registered,out SignedWidgetPlan plan){
        plan=null;
        if(selected!=registered || !new[]{"opencode","t3","both"}.Contains(selected) ||
           !UpdateEnabled() || !File.Exists(Installed) ||
           string.Equals(App.Location,Installed,StringComparison.OrdinalIgnoreCase))return 5;
        try{
            Require(Normal(Root) && Normal(IOPath.GetDirectoryName(Installed)) && Normal(Installed));
            if(Directory.Exists(TransactionFolder()))return 3;
            byte[] oldBytes=Data(Installed,PackageLimit);
            var oldImage=Assembly.ReflectionOnlyLoad(oldBytes);
            string current=TagOf(oldImage),next=TagOf(App);
            if(!Later(next,current))return 5;
            byte[] pin=Resource("UpdatePublic.xml");
            Require(Hash(ResourceBytes(oldImage,"UpdatePublic.xml",4096))==Hash(pin));
            var oldBundle=new Bundle(oldImage);
            var newBundle=new Bundle(App);
            if(!oldBundle.SameDependencies(newBundle) || !Unmodified(oldBundle))return 5;
            byte[] incoming=Data(App.Location,PackageLimit);
            Require(FileVersionInfo.GetVersionInfo(App.Location).ProductVersion==next.Substring(1));
            // Do not infer authenticity from the self-reported product or UI.
            // Verify the exact local bytes against the pinned release signature.
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            ServicePointManager.CheckCertificateRevocationList=true;
            int size;
            string digest=VerifiedManifest(current,next,out size);
            Require(incoming.Length==size && Hash(incoming)==digest);
            plan=new SignedWidgetPlan{Incoming=incoming,CurrentHash=Hash(oldBytes),Tag=next,Old=oldBundle,Next=newBundle};
            return 0;
        }catch(WebException){return 5;} // offline downloads retain the original interactive installer
         catch(Exception){return 1;}
    }
    static int ApplySignedWidgetUpdate(SignedWidgetPlan plan){
        try{
            using(var lease=ReserveBridge()){
                int port=((IPEndPoint)lease.LocalEndPoint).Port;
                Require(Normal(Root) && Normal(IOPath.GetDirectoryName(Installed)) &&
                        Hash(Data(Installed,PackageLimit))==plan.CurrentHash);
                if(!UpdateEnabled())return 2;
                if(Directory.Exists(TransactionFolder()) || BridgePort()!=port)return 3;
                if(!Unmodified(plan.Old))return 5;
                ApplyBundle(plan.Old,plan.Next,plan.Incoming,plan.Tag,port,true);
                return 4;
            }
        }catch(SocketException){return 3;}
         catch(ClickEligibilityChanged state){return state.Code;}
         catch(Exception){return 1;}
    }
    async Task<int> PromptSignedWidgetUpdate(string selected,string registered,List<RestartClient> restart){
        var pending=await Task.Run(()=>{
            SignedWidgetPlan plan;
            int status=PrepareSignedWidgetUpdate(selected,registered,out plan);
            return Tuple.Create(status,plan);
        });
        if(pending.Item1!=0)return pending.Item1;
        int result=await Task.Run(()=>ApplySignedWidgetUpdate(pending.Item2));
        if(result!=3 || Directory.Exists(TransactionFolder()))return result;
        int port=BridgePort();
        var owner=await Task.Run(()=>VerifiedIdleBridgeOwner(port));
        if(owner==null)return 3;
        if(ClosePrompt(new[]{owner},true).ShowDialog()!=true)return 8;
        var remaining=await Task.Run(()=>CloseApprovedCore(new[]{owner},true,10000,restart,
            item=>{
                var proven=VerifiedIdleBridgeOwner(port);
                if(proven==null || !item.SameWindow(proven))throw new ActiveRequests();
            },
            ()=>RunningClients().Where(p=>p.Name=="MultiTool" && p.Id==owner.Id).ToArray()));
        if(remaining.Length!=0)return 3;
        return await Task.Run(()=>{
            // The verified GUI may exit a moment before its child releases the
            // socket. Never write until the exclusive bind itself succeeds.
            var timer=Stopwatch.StartNew();
            for(;;){
                int update=ApplySignedWidgetUpdate(pending.Item2);
                if(update!=3 || timer.ElapsedMilliseconds>=3000 || BridgePort()!=port ||
                   Directory.Exists(TransactionFolder()))return update;
                Thread.Sleep(150);
            }
        });
    }
    static bool RestartOpenWidget(){
        EventWaitHandle stop;
        Mutex instance;
        if(!EventWaitHandle.TryOpenExisting(@"Local\MultiToolRelayWidget.Stop",out stop))return false;
        using(stop){
            if(!Mutex.TryOpenExisting(@"Local\MultiToolRelayWidget",out instance))return false;
            using(instance){
                stop.Set();
                bool released=false;
                try{released=instance.WaitOne(6000);}
                catch(AbandonedMutexException){released=true;}
                if(!released)return false;
                instance.ReleaseMutex();
            }
        }
        using(var child=StartWidget()){
            if(child==null)return false;
            var timer=Stopwatch.StartNew();
            while(!child.HasExited && timer.ElapsedMilliseconds<10000){
                EventWaitHandle fresh;
                if(EventWaitHandle.TryOpenExisting(@"Local\MultiToolRelayWidget.Stop",out fresh))
                    using(fresh){if(!fresh.WaitOne(0))return true;}
                Thread.Sleep(100);
            }
        }
        return false;
    }
    sealed class WidgetUpdateBusy : IOException {}
    sealed class WidgetUpdateUnverified : IOException {
        public WidgetUpdateUnverified(string message):base(message){}
    }
    async void Apply(string action){
        if(working||busy)return;
        bool install=action.StartsWith("install ");
        string warning=action=="purge"?"Удалить файлы Relay, сохранённые настройки, локальную историю и резервную копию? Отменить это действие нельзя.":action=="rollback"?"Восстановить предыдущую конфигурацию Relay из резервной копии?":"Отключить Relay в OpenCode и T3 Code, сохранив его рабочие данные?";
        if(!install && MessageBox.Show(w,warning,"MultiTool Relay",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)!=MessageBoxResult.Yes)return;
        Socket lease=null;
        working=true;
        var content=(UIElement)w.Content;content.IsEnabled=false;
        bool quick=false,readyForFullInstall=false;
        var restart=new List<RestartClient>();
        try{
            if(install && Flag(info,"installed")){
                object value;info.TryGetValue("target",out value);
                string selected=action.Substring(8),registered=value as string;
                if(selected==registered){
                    int result=await PromptSignedWidgetUpdate(selected,registered,restart);
                    if(result==8){
                        content.IsEnabled=true;working=false;
                        if(consentOnly)w.Close();
                        return; // cancellation never closes a client or falls through
                    }
                    if(result==3)throw new WidgetUpdateBusy();
                    if(result!=4 && result!=5)
                        throw new WidgetUpdateUnverified("Не удалось проверить или применить подписанное обновление. Изменения не подтверждены.");
                    quick=result==4;
                }
            }
            if(consentOnly && !quick)throw new WidgetUpdateBusy();
            if(!quick && await PrepareClients(install,restart)){
                if(install){
                    // Hold the endpoint until configuration and registration finish.
                    lease=await Task.Run(()=>ReserveBridge());
                    readyForFullInstall=(await Task.Run(()=>RunningClients())).Length==0;
                    if(!readyForFullInstall)T("Intro").Text="Приложение снова запущено. Закройте его и повторите установку.";
                }else readyForFullInstall=true;
            }
        }catch(Exception ex){
            readyForFullInstall=false;
            T("Intro").Text=ex is WidgetUpdateUnverified?ex.Message:ex is WidgetUpdateBusy?
                "Порт Relay занят. Дождитесь окончания работы или закройте MultiTool и повторите.":ex is ActiveRequests?"В Relay есть активные запросы или очередь. Дождитесь завершения и повторите установку.":
                "Не удалось подтвердить простой Relay. Завершите задачи, закройте приложения и проверьте трей, затем повторите.";
        }finally{
            if(!readyForFullInstall && lease!=null)lease.Dispose();
        }
        if(!quick && !readyForFullInstall){
            if(restart.Count!=0){
                string warningRestore=await Task.Run(()=>RestoreClosedClients(restart));
                if(warningRestore!="")T("Intro").Text+=" "+warningRestore;
            }
            content.IsEnabled=true;working=false;
            if(consentOnly)w.Close();
            return;
        }
        content.IsEnabled=true;
        if(quick){
            working=true;done=true;canLaunch=true;notice=false;Page("Process");Visible("Next",false);
            Get<ProgressBar>("Progress").Value=100;
            Get<TextBox>("Log").Clear();
            T("Heading").Text="Compic обновлён";
            T("Intro").Text=restart.Count==0?"OpenCode, T3 и MultiTool не закрывались. Настройки приложений не изменились.":
                "OpenCode и T3 не закрывались. Настройки приложений не изменились.";
            if(restart.Count!=0){
                var warningRestore=await Task.Run(()=>RestoreClosedClients(restart));
                if(warningRestore!="")T("Intro").Text+=" "+warningRestore;
            }
            // An in-widget handoff is already being awaited by the old
            // widget, which restarts itself with its preserved view.
            if(consentOnly){working=false;w.Close();return;}
            bool restarted=false;
            try{restarted=await Task.Run(()=>RestartOpenWidget());}catch(Exception){}
            working=false;canLaunch=!restarted;
            B("Next").Content=restarted?"Готово":"Открыть виджет";
            B("Next").IsEnabled=true;Visible("Next",true);Visible("Back",false);
            return;
        }
        working=true;Page("Process");Visible("Next",false);
        T("Heading").Text=install?"Подключаем MultiTool Relay":"Применяем изменения";
        T("Intro").Text="Не закрывайте мастер до завершения проверки.";
        Get<TextBox>("Log").Clear();Get<ProgressBar>("Progress").Value=5;
        canLaunch=false;done=false;notice=false;
        bool updateInstalled=false;
        try{
            await Task.Run(()=>Run(action,line=>w.Dispatcher.BeginInvoke(new Action(()=>Log(line)))));
            if(install){
                try{
                    RegisterShell();
                    updateInstalled=FileVersionInfo.GetVersionInfo(Installed).ProductVersion==TagOf(App).Substring(1);
                }catch(Exception ex){notice=true;Log("Ярлыки или регистрация: "+ex.Message);}
            }else if(action=="purge")UnregisterShell();
            else {
                if(!File.Exists(IOPath.Combine(Root,"enabled")))CleanWidgetLink();
                else if(File.Exists(Installed)&&File.Exists(IOPath.Combine(Root,"widget.ps1"))){
                    Directory.CreateDirectory(Menu);Link("MultiTool Relay",PowerShell(),WidgetArgs());
                }
            }
            Get<ProgressBar>("Progress").Value=100;
            T("Heading").Text=install?(notice?"Подключено без части ярлыков":"MultiTool Relay установлен"):action=="purge"?"MultiTool Relay удалён":action=="rollback"?"Изменения отменены":"MultiTool Relay отключён";
            canLaunch=install&&File.Exists(IOPath.Combine(Root,"widget.ps1"));
            T("Intro").Text=install?"Откройте MultiTool, войдите в аккаунт и запустите выбранные приложения. Для работы моста не закрывайте MultiTool.":"При следующем запуске приложения загрузят обновлённые настройки.";
        }catch(Exception ex){T("Heading").Text="Действие не завершено";T("Intro").Text="Подробности ниже. Проверьте приложения и повторите попытку.";Log(ex.Message);}
        finally{if(lease!=null)lease.Dispose();}
        if(restart.Count!=0){
            string warningRestore=await Task.Run(()=>RestoreClosedClients(restart));
            if(warningRestore!="")T("Intro").Text+=" "+warningRestore;
        }
        if(updateInstalled){
            try{if(await Task.Run(()=>RestartOpenWidget()))canLaunch=false;}catch(Exception){}
        }
        done=true;working=false;
        B("Next").Content=canLaunch?"Открыть виджет":"Закрыть";B("Next").IsEnabled=true;Visible("Next",true);
        B("Back").Content=canLaunch?"Закрыть":"К настройке";B("Back").IsEnabled=true;
    }
    static string PowerShell(){return IOPath.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe");}
    static string WidgetArgs(){return "-NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File "+Quote(IOPath.Combine(Root,"widget.ps1"))+" -Root "+Quote(Root);}
    // Setup is also spawned with stdout/stderr redirected by the widget.
    // A restored GUI must never keep either of those pipes open. Supplying
    // STARTUPINFO with no standard handles and CreateProcessW inheritance=false
    // avoids relying on Process.Start's handle policy or on shell associations.
    [StructLayout(LayoutKind.Sequential)]
    struct PrivateStartup {
        public uint Size;
        public IntPtr Reserved,Desktop,Title;
        public uint X,Y,Width,Height,CharsX,CharsY,Fill,Flags;
        public ushort Show,ReservedSize;
        public IntPtr ReservedData,Input,Output,Error;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct PrivateProcessInfo {
        public IntPtr Process,Thread;
        public uint ProcessId,ThreadId;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true,ExactSpelling=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool CreateProcessW(string application,StringBuilder command,IntPtr processSecurity,IntPtr threadSecurity,
                                      [MarshalAs(UnmanagedType.Bool)] bool inheritHandles,uint creationFlags,IntPtr environment,
                                      string directory,ref PrivateStartup startup,out PrivateProcessInfo process);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern uint WaitForSingleObject(SafeWaitHandle handle,uint milliseconds);
    sealed class PrivateChild : IDisposable {
        readonly SafeWaitHandle handle;
        public PrivateChild(IntPtr process){handle=new SafeWaitHandle(process,true);}
        uint Wait(uint timeout){
            uint state=WaitForSingleObject(handle,timeout);
            if(state!=0 && state!=258)throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            return state;
        }
        public bool HasExited {get{return Wait(0)==0;}}
        public void WaitForExit(){Wait(uint.MaxValue);}
        public void Dispose(){handle.Dispose();}
    }
    static PrivateChild StartPrivateProcess(string executable,string arguments,string directory,bool hiddenConsole=false){
        // Callers supply their already verified absolute EXE; arguments are a
        // fixed verb or the installer's own immutable widget launch options.
        Require(IOPath.IsPathRooted(executable) && IOPath.IsPathRooted(directory));
        var command=new StringBuilder(Quote(executable));
        if(!String.IsNullOrEmpty(arguments))command.Append(' ').Append(arguments);
        var startup=new PrivateStartup{Size=(uint)Marshal.SizeOf(typeof(PrivateStartup))};
        PrivateProcessInfo child;
        if(!CreateProcessW(executable,command,IntPtr.Zero,IntPtr.Zero,false,hiddenConsole?0x08000000u:0,
                           IntPtr.Zero,directory,ref startup,out child))
            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        using(var thread=new SafeWaitHandle(child.Thread,true)){}
        return new PrivateChild(child.Process);
    }
    static PrivateChild StartWidget(){return StartPrivateProcess(PowerShell(),WidgetArgs(),Root,true);}
    void LaunchWidget(){
        try{
            using(var child=StartWidget()){}
            w.Close();
        }catch(Exception ex){MessageBox.Show(w,ex.Message,"MultiTool Relay");}
    }
    static void Link(string name,string path,string args){
        dynamic ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        string lnk=IOPath.Combine(Menu,name+".lnk");
        dynamic shortcut=ws.CreateShortcut(lnk);
        if(File.Exists(lnk) && !String.Equals((string)shortcut.TargetPath,path,StringComparison.OrdinalIgnoreCase))
            throw new IOException("Ярлык "+name+" уже указывает на другую программу.");
        shortcut.TargetPath=path;shortcut.Arguments=args;shortcut.WorkingDirectory=Root;
        shortcut.IconLocation=Installed+",0";shortcut.Description=name;shortcut.Save();
    }
    static void RegisterShell(){
        using(var existing=Registry.CurrentUser.OpenSubKey(UninstallKey)){
            if(existing!=null&&!String.Equals(existing.GetValue("InstallLocation") as string,Root,StringComparison.OrdinalIgnoreCase))
                throw new IOException("Запись установщика уже занята другой программой.");
        }
        Directory.CreateDirectory(IOPath.GetDirectoryName(Installed));
        if((File.GetAttributes(IOPath.GetDirectoryName(Installed))&FileAttributes.ReparsePoint)!=0)
            throw new IOException("Папка мастера не должна быть ссылкой.");
        string temp=Installed+"."+Guid.NewGuid().ToString("N")+".new";
        File.Copy(App.Location,temp,false);
        if(File.Exists(Installed))File.Replace(temp,Installed,null);else File.Move(temp,Installed);
        foreach(var name in new[]{"LICENSE","THIRD_PARTY_NOTICES.md","PYTHON-NOTICE.txt","payload-manifest.json","relay-windows-guide.html"}){
            string source=IOPath.Combine(Stage,name), dest=IOPath.Combine(IOPath.GetDirectoryName(Installed),name);
            if(!File.Exists(source)&&name=="relay-windows-guide.html")continue;
            if(File.Exists(dest)&&(File.GetAttributes(dest)&FileAttributes.ReparsePoint)!=0)
                throw new IOException("Недопустимая ссылка в папке мастера.");
            File.Copy(source,dest,true);
        }
        using(var k=Registry.CurrentUser.CreateSubKey(UninstallKey)){
            k.SetValue("DisplayName","MultiTool Relay");k.SetValue("DisplayVersion",((AssemblyInformationalVersionAttribute)Attribute.GetCustomAttribute(App,typeof(AssemblyInformationalVersionAttribute))).InformationalVersion);
            k.SetValue("DisplayIcon",Installed);k.SetValue("InstallLocation",Root);
            k.SetValue("UninstallString",Quote(Installed)+" --maintenance");
            k.SetValue("NoModify",1,RegistryValueKind.DWord);k.SetValue("NoRepair",1,RegistryValueKind.DWord);
        }
        Directory.CreateDirectory(Menu);
        Link("MultiTool Relay Setup",Installed,"--maintenance");
        if(File.Exists(Guide))Link("Руководство",Guide,"");
        Link("MultiTool Relay",PowerShell(),WidgetArgs());
    }
    static void CleanWidgetLink(){
        string file=IOPath.Combine(Menu,"MultiTool Relay.lnk");
        if(File.Exists(file)){
            dynamic ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic a=ws.CreateShortcut(file);
            if(String.Equals((string)a.TargetPath,PowerShell(),StringComparison.OrdinalIgnoreCase)&&((string)a.Arguments).Contains(IOPath.Combine(Root,"widget.ps1")))File.Delete(file);
        }
    }
    static void UnregisterShell(){
        CleanWidgetLink();
        var file=IOPath.Combine(Menu,"MultiTool Relay Setup.lnk");
        if(File.Exists(file)){
            dynamic ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic a=ws.CreateShortcut(file);
            if(String.Equals((string)a.TargetPath,Installed,StringComparison.OrdinalIgnoreCase))File.Delete(file);
        }
        var help=IOPath.Combine(Menu,"Руководство.lnk");
        if(File.Exists(help)){
            dynamic ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic a=ws.CreateShortcut(help);
            if(String.Equals((string)a.TargetPath,Guide,StringComparison.OrdinalIgnoreCase))File.Delete(help);
        }
        if(Directory.Exists(Menu)&&!Directory.EnumerateFileSystemEntries(Menu).Any())Directory.Delete(Menu);
        bool owned=false;
        using(var k=Registry.CurrentUser.OpenSubKey(UninstallKey))if(k!=null)owned=String.Equals(k.GetValue("InstallLocation") as string,Root,StringComparison.OrdinalIgnoreCase);
        if(owned)Registry.CurrentUser.DeleteSubKey(UninstallKey,false);
    }
}

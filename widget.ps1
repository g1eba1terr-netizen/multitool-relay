<#
The outline service glyphs are Tabler Icons v3.35.0: https://github.com/tabler/tabler-icons/tree/v3.35.0/icons/outline

MIT License

Copyright (c) 2020-2025 Paweł Kuna

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
#>

param(
  [switch]$Demo,
  [switch]$Expanded,
  [switch]$Settings,
  [switch]$Toast,
  [switch]$Stop,
  [ValidateSet('ru','en')][string]$Lang,
  [int]$Port = 37923,
  [string]$Root = $(Join-Path $env:LOCALAPPDATA 'MultiToolOpenCodeBridgeGlobal'),
  [string]$CapturePath,
  [switch]$StartInTray,
  [switch]$Harnesses,
  [switch]$HarnessQuotas,
  [switch]$HarnessLivePreview
)

$ErrorActionPreference = 'Stop'

if ($HarnessLivePreview -and (-not $Demo -or $Stop -or $StartInTray -or $CapturePath)) {
  throw "Live harness preview requires -Demo isolation, without -Stop, -StartInTray or -CapturePath."
}

if ($Stop) {
  if ($Demo -or $CapturePath) { throw "Only the installed widget can be stopped." }
  $signal = $null
  try { $signal = [System.Threading.EventWaitHandle]::OpenExisting('Local\MultiToolRelayWidget.Stop') }
  catch [System.Threading.WaitHandleCannotBeOpenedException] { exit 3 }
  try { [void]$signal.Set() } finally { $signal.Dispose() }
  exit 0
}

if ($PSVersionTable.PSEdition -eq 'Core' -or [System.Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
  $argsList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-STA', '-WindowStyle', 'Hidden', '-File', $PSCommandPath, '-Port', "$Port", '-Root', $Root)
  if ($Demo) { $argsList += '-Demo' }
  if ($StartInTray) { $argsList += '-StartInTray' }
  if ($Expanded) { $argsList += '-Expanded' }
  if ($Settings) { $argsList += '-Settings' }
  if ($Harnesses) { $argsList += '-Harnesses' }
  if ($HarnessLivePreview) { $argsList += '-HarnessLivePreview' }
  if ($HarnessQuotas) { $argsList += '-HarnessQuotas' }
  if ($Toast) { $argsList += '-Toast' }
  if ($Lang) { $argsList += @('-Lang', $Lang) }
  if ($CapturePath) { $argsList += @('-CapturePath', $CapturePath) }
  & powershell.exe @argsList
  exit $LASTEXITCODE
}

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml, System.Web.Extensions, System.Drawing, System.Windows.Forms

$csharp = @'
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Documents;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using Gdi = System.Drawing;
using Forms = System.Windows.Forms;

namespace MultiToolRelayWidget
{
    internal static class NativeMethods
    {
        public const int WM_HOTKEY = 0x0312;
        public const uint MOD_CONTROL = 0x0002;
        public const uint MOD_SHIFT = 0x0004;
        public const uint VK_M = 0x4D;

        [DllImport("user32.dll")]
        public static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);

        [DllImport("user32.dll")]
        public static extern bool UnregisterHotKey(IntPtr hWnd, int id);

    }

    internal sealed class StateButton : Button
    {
        internal int Role; // 1: selected section, 2: toggle, 3: exclusive choice.
        internal bool Active;
        protected override AutomationPeer OnCreateAutomationPeer(){return new StateButtonPeer(this);}
        internal void UpdateActive(bool value)
        {
            bool old=Active; Active=value;
            if(old==value)return;
            var peer=UIElementAutomationPeer.FromElement(this);
            if(peer==null)return;
            if(Role==1 || Role==3)peer.RaisePropertyChangedEvent(SelectionItemPatternIdentifiers.IsSelectedProperty,old,value);
            if(Role==2)peer.RaisePropertyChangedEvent(TogglePatternIdentifiers.ToggleStateProperty,
                old?ToggleState.On:ToggleState.Off,value?ToggleState.On:ToggleState.Off);
        }
    }
    internal sealed class StateButtonPeer : ButtonAutomationPeer, ISelectionItemProvider, IToggleProvider
    {
        private readonly StateButton button;
        internal StateButtonPeer(StateButton button):base(button){this.button=button;}
        public override object GetPattern(PatternInterface p)
        {
            if(p==PatternInterface.SelectionItem && (button.Role==1 || button.Role==3) ||
               p==PatternInterface.Toggle && button.Role==2)return this;
            return base.GetPattern(p);
        }
        protected override AutomationControlType GetAutomationControlTypeCore()
        {
            if(button.Role==3)return AutomationControlType.RadioButton;
            return button.Role==1?AutomationControlType.TabItem:AutomationControlType.Button;
        }
        public bool IsSelected {get{return button.Active;}}
        public IRawElementProviderSimple SelectionContainer {
            get{
                var parent=VisualTreeHelper.GetParent(button) as FrameworkElement;
                if(parent==null)return null;
                var peer=UIElementAutomationPeer.CreatePeerForElement(parent) ?? new FrameworkElementAutomationPeer(parent);
                return ProviderFromPeer(peer);
            }
        }
        public void AddToSelection(){Select();}
        public void RemoveFromSelection(){if(button.Active)throw new InvalidOperationException("Select another tab.");}
        public void Select(){if(!button.Active)((IInvokeProvider)this).Invoke();}
        public ToggleState ToggleState {get{return button.Active?ToggleState.On:ToggleState.Off;}}
        public void Toggle(){((IInvokeProvider)this).Invoke();}
    }

    public class WidgetApp
    {
        private readonly string _rootDir;
        private readonly int _port;
        private readonly bool _demoMode;
        private readonly bool _startExpanded;
        private readonly bool _startSettings;
        private readonly bool _showToastPreview;
        private readonly string _capturePath;
        private string _apiKey = "";

        private bool _isExpanded = false;
        private bool _isPinned = true;
        private bool _showSettings = false;
        private volatile bool _closing = false;
        private string _lang = "ru";
        private string _dock = "top-right"; // "top-right", "top", "right"
        private bool _notifyEnabled = true;
        private bool _hasCustomPos = false;
        private double _customX = 0;
        private double _customY = 0;


        private readonly JavaScriptSerializer _json = new JavaScriptSerializer();

        private Window _win;
        public WidgetApp(string rootDir, int port, bool demoMode, bool startExpanded, bool startSettings, bool showToastPreview, string langOverride, string capturePath)
        {
            _rootDir = rootDir;
            _port = port;
            _demoMode = demoMode;
            _startExpanded = startExpanded;
            _startSettings = startSettings;
            _showToastPreview = showToastPreview;
            _showSettings = startSettings;
            _capturePath = capturePath;
            _json.MaxJsonLength = 8 * 1024 * 1024;
            if (!_demoMode) LoadPrefs();
            if (!string.IsNullOrEmpty(langOverride)) _lang = langOverride;
        }

        private string T(string ru, string en) { return _lang == "en" ? en : ru; }

        private static SolidColorBrush BrushFromHex(string hex)
        {
            var c = (Color)ColorConverter.ConvertFromString(hex);
            var b = new SolidColorBrush(c);
            b.Freeze();
            return b;
        }

        private void LoadPrefs()
        {
            try
            {
                string pf = System.IO.Path.Combine(_rootDir, "widget-prefs.json");
                if (File.Exists(pf))
                {
                    var d = _json.DeserializeObject(File.ReadAllText(pf, Encoding.UTF8)) as Dictionary<string, object>;
                    if (d != null)
                    {
                        primaryQuota=GetStr(d,"quotaModel","")==Quota4?Quota4:Quota41;
                        if(d.ContainsKey("autoUpdate"))autoUpdate=true.Equals(d["autoUpdate"]);
                        if(d.ContainsKey("notifyUpdates"))notifyUpdates=true.Equals(d["notifyUpdates"]);
                        lastNotified=GetStr(d,"lastUpdateNotification","");
                        pendingInstalled=GetStr(d,"pendingUpdateNotice","");
                        if (d.ContainsKey("pin")) _isPinned = true.Equals(d["pin"]);
                        if(d.ContainsKey("animations") && d["animations"] is bool)motionPreference=(bool)d["animations"];
                        companion=!d.ContainsKey("companion") || true.Equals(d["companion"]);
                        var stamps=GetDict(d,"seen");
                        if(stamps!=null)foreach(var key in stamps.Keys)seen[key]=Stamp(stamps,key);
                        var baselines=GetDict(d,"result_baselines");
                        if(baselines!=null)foreach(var key in baselines.Keys)resultBaselines[key]=Stamp(baselines,key);
                        var muted=d.ContainsKey("hidden")?d["hidden"] as IList:null;
                        if(muted!=null)foreach(var key in muted)if(key is string)hidden.Add((string)key);
                        string l = GetStr(d, "lang", "");
                        if (l == "ru" || l == "en") _lang = l;
                        string dk = GetStr(d, "dock", "");
                        if (dk == "top" || dk == "top-right" || dk == "right") _dock = dk;
                        if (d.ContainsKey("notify") && d["notify"] is bool) _notifyEnabled = (bool)d["notify"];
                        if (d.ContainsKey("custom_pos") && d["custom_pos"] is bool) _hasCustomPos = (bool)d["custom_pos"];
                        if (!d.ContainsKey("pin")) _hasCustomPos=false; // The old layout saved the left edge.
                        if (d.ContainsKey("pos_x")) { try { _customX = Convert.ToDouble(d["pos_x"], CultureInfo.InvariantCulture); } catch { } }
                        if (d.ContainsKey("pos_y")) { try { _customY = Convert.ToDouble(d["pos_y"], CultureInfo.InvariantCulture); } catch { } }
                    }
                }
            }
            catch { }
        }

        private bool SavePrefs()
        {
            if (_demoMode || !string.IsNullOrEmpty(_capturePath)) return false;
            try
            {
                Directory.CreateDirectory(_rootDir);
                var d = new Dictionary<string, object>();
                d["quotaModel"]=primaryQuota;
                d["autoUpdate"]=autoUpdate;
                d["notifyUpdates"]=notifyUpdates;
                if(ReleaseVersion(lastNotified)!=null)d["lastUpdateNotification"]=lastNotified;
                if(ReleaseVersion(pendingInstalled)!=null)d["pendingUpdateNotice"]=pendingInstalled;
                d["pin"] = _isPinned;
                if(motionPreference.HasValue)d["animations"]=motionPreference.Value;
                d["companion"]=companion;
                d["seen"]=seen; d["hidden"]=new List<string>(hidden); d["result_baselines"]=resultBaselines;
                d["lang"] = _lang;
                d["dock"] = _dock;
                d["notify"] = _notifyEnabled;
                d["custom_pos"] = _hasCustomPos;
                d["pos_x"] = Math.Round(_customX, 1);
                d["pos_y"] = Math.Round(_customY, 1);
                string prefs=System.IO.Path.Combine(_rootDir,"widget-prefs.json");
                string temp=prefs+".relay-tmp";
                File.WriteAllText(temp,_json.Serialize(d),Encoding.UTF8);
                if(File.Exists(prefs))File.Replace(temp,prefs,null);else File.Move(temp,prefs);
                return true;
            }
            catch {return false;}
        }

        private void LoadApiKey()
        {
            try
            {
                string keyFile = System.IO.Path.Combine(_rootDir, "local.key");
                if (File.Exists(keyFile)) _apiKey = File.ReadAllText(keyFile, Encoding.UTF8).Trim();
            }
            catch { }
        }

        private static readonly Brush Ink = BrushFromHex("#F0F0F0"), Soft = BrushFromHex("#A3A5A9"),
            Lavender = BrushFromHex("#C6D4E4"), Mint = BrushFromHex("#8DD5B5"), Coral = BrushFromHex("#FF998F"),
            Surface = BrushFromHex("#121316"), Layer = BrushFromHex("#242628"), Clear = Brushes.Transparent;
        private Dictionary<string,object> snap;
        private System.Windows.Forms.NotifyIcon _trayIcon;
        private EventWaitHandle _stopSignal;
        private FrameBorder shell;
        private readonly Grid frameHost=new Grid();
        private StackPanel body;
        private TextBlock status, clock, model, metrics, extra, message, queueTitle;
        private Button stop, tabLive, tabHistory, tabQueue;
        private Button[] times;
        private StackPanel feed;
        private Button copy;
        private static readonly Brush StopSurface = BrushFromHex("#39262F");
        private Rectangle[] bars;
        private bool busy, loading = true, sending, desktop;
        private int tab, previousCount, elapsed;
        private bool hasSample;
        private string selected = "", armed = "", feedback = "";
        private DateTime expires;
        private readonly double[] samples = new double[48];
        private readonly Stopwatch watch = Stopwatch.StartNew();
        private long previousTime;
        private bool? motionPreference;
        private bool Motion {get{return motionPreference ?? (_demoMode || SystemParameters.ClientAreaAnimation);}}

        private TextBlock Label(string text, double size, Brush color, bool bold = false)
        {
            return new TextBlock { Text = text, FontSize = size, Foreground = color,
                FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
                VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis };
        }
        private StackPanel Stack(bool horizontal, params UIElement[] items)
        {
            var panel = new StackPanel { Orientation = horizontal ? Orientation.Horizontal : Orientation.Vertical };
            foreach (var item in items) panel.Children.Add(item);
            return panel;
        }
        private StackPanel ButtonGroup(params Button[] buttons)
        {
            var group=Stack(true);
            foreach(var b in buttons){
                b.Margin=new Thickness(0,0,6,0);
                group.Children.Add(b);
            }
            return group;
        }
        private DockPanel Line(FrameworkElement left, FrameworkElement right, double height)
        {
            var p = new DockPanel { Height = height };
            DockPanel.SetDock(right, Dock.Right);
            p.Children.Add(right); p.Children.Add(left);
            return p;
        }
        private Button ActionButton(string caption, Action action, Brush color, string tip = null, int role = 0)
        {
            Button b=role==0?new Button():(Button)new StateButton{Role=role};
            b.Content=caption;b.Background=Clear;b.Foreground=color;b.FontWeight=FontWeights.SemiBold;
            b.FontSize=12;b.Height=30;b.Padding=new Thickness(9,0,9,0);b.Cursor=Cursors.Hand;
            b.HorizontalContentAlignment=HorizontalAlignment.Center;b.VerticalAlignment=VerticalAlignment.Center;
            AutomationProperties.SetName(b,tip??caption);
            ToolTipService.SetIsEnabled(b,false);
            b.Template=buttonStyle ?? (buttonStyle=CreateButtonTemplate());
            b.Click += delegate { action(); };
            b.RenderTransformOrigin=new Point(.5,.5);
            b.PreviewMouseLeftButtonDown+=delegate {
                if(!Motion)return;
                var scale=new ScaleTransform();b.RenderTransform=scale;
                var press=new DoubleAnimation(.965,1,TimeSpan.FromMilliseconds(170)){
                    EasingFunction=new QuadraticEase{EasingMode=EasingMode.EaseOut}};
                scale.BeginAnimation(ScaleTransform.ScaleXProperty,press);
                scale.BeginAnimation(ScaleTransform.ScaleYProperty,press);
            };
            return b;
        }
        private ControlTemplate buttonStyle,rowStyle,cardStyle;
        private Button ListButton(string caption,Action action,Brush color,string tip=null)
        {
            var b=ActionButton(caption,action,color,tip);
            b.Template=rowStyle ?? (rowStyle=CreateButtonTemplate(8,false));
            return b;
        }
        private ControlTemplate CreateButtonTemplate(int radius=9,bool outline=true)
        {
            // Keep the selected/semantic background beneath the hover tint. The
            // reserved 1 DIP never moves content; list surfaces never draw a stroke.
            var face=new FrameworkElementFactory(typeof(Border),"buttonFace");
            face.SetValue(Border.CornerRadiusProperty,new CornerRadius(radius));
            face.SetValue(Border.BackgroundProperty,new TemplateBindingExtension(Control.BackgroundProperty));
            var frame = new FrameworkElementFactory(typeof(Border));
            frame.SetValue(Border.CornerRadiusProperty,new CornerRadius(radius));
            frame.SetValue(Border.PaddingProperty,new TemplateBindingExtension(Control.PaddingProperty));
            var host = new FrameworkElementFactory(typeof(ContentPresenter));
            host.SetValue(FrameworkElement.HorizontalAlignmentProperty,new TemplateBindingExtension(Control.HorizontalContentAlignmentProperty));
            host.SetValue(FrameworkElement.VerticalAlignmentProperty,VerticalAlignment.Center);
            frame.Name="frame"; frame.SetValue(Border.BorderThicknessProperty,new Thickness(1)); frame.AppendChild(host);
            face.AppendChild(frame);
            var template = new ControlTemplate(typeof(Button)) { VisualTree = face };
            var hover=new Trigger{Property=UIElement.IsMouseOverProperty,Value=true};
            hover.Setters.Add(new Setter(Border.BackgroundProperty,BrushFromHex(outline?"#15FFFFFF":"#0DFFFFFF"),"frame"));
            if(outline)hover.Setters.Add(new Setter(Border.BorderBrushProperty,BrushFromHex("#26FFFFFF"),"frame"));
            template.Triggers.Add(hover);
            // WPF's FocusVisualStyle already indicates keyboard navigation; a
            // separate IsKeyboardFocused trigger also lingered after mouse clicks.
            var disabled=new Trigger{Property=UIElement.IsEnabledProperty,Value=false};
            disabled.Setters.Add(new Setter(UIElement.OpacityProperty,.46));
            template.Triggers.Add(disabled);
            var down=new Trigger{Property=Button.IsPressedProperty,Value=true};
            down.Setters.Add(new Setter(UIElement.OpacityProperty,.67));
            template.Triggers.Add(down);
            return template;
        }
        private Button originButton, streamHome, latest, reasoning, answer, prompt, back;
        private DockPanel streamActions;
        private string activeOrigin="", requestedOrigin="";
        private Dictionary<string,object> originTarget;
        private bool checkingOrigin;
        private long originRetry;
        private Border streamLogo;
        private string streamBrand="";
        private TextBlock caption;
        private TextBox reader;
        private ScrollViewer list;
        private StackPanel modes;
        private DockPanel readerTop;
        private Dictionary<string,object> opened;
        private bool held;
        private string readKey="", lastText="", cachedRows="", liveKey="";
        private bool follow=true, writing, chooseAnswer=true;
        private int section=1;
        private List<Dictionary<string,object>> history=new List<Dictionary<string,object>>();
        private static readonly Brush Accent=BrushFromHex("#789CBF"), Paper=BrushFromHex("#0E0F10");

        // The same 20-unit line icons are used in the panel and the compact bar.
        private static readonly Brush Edge=BrushFromHex("#323439"), Quiet=BrushFromHex("#A2A4AA"),
            Sky=BrushFromHex("#94C5FF");
        private static readonly FontFamily Mono = new FontFamily("Cascadia Mono, Consolas");
        // Official Tabler Icons v3.35.0 outline; 24x24 viewBox, MIT licensed.
        // SVG paths are kept separate and unchanged (including relative commands).
        private static readonly Dictionary<string,Geometry[]> icons=new Dictionary<string,Geometry[]>{
            {"read",TablerPaths("M7 12l5 5l10 -10", "M2 12l5 5m5 -5l5 -5")}, // checks
            {"hide",TablerPaths("M10.585 10.587a2 2 0 0 0 2.829 2.828", "M16.681 16.673a8.717 8.717 0 0 1 -4.681 1.327c-3.6 0 -6.6 -2 -9 -6c1.272 -2.12 2.712 -3.678 4.32 -4.674m2.86 -1.146a9.055 9.055 0 0 1 1.82 -.18c3.6 0 6.6 2 9 6c-.666 1.11 -1.379 2.067 -2.138 2.87", "M3 3l18 18")}, // eye-off
            {"restore",TablerPaths("M9 14l-4 -4l4 -4", "M5 10h11a4 4 0 1 1 0 8h-1")}, // arrow-back-up
            {"search",TablerPaths("M10 10m-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0", "M21 21l-6 -6")}, // search
            {"inbox",TablerPaths("M4 4m0 2a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2z",
                "M4 13h3l3 3h4l3 -3h3")}, // inbox
            {"history",TablerPaths("M12 8l0 4l2 2","M3.05 11a9 9 0 1 1 .5 4m-.5 5v-5h5")}, // history
            {"gauge",TablerPaths("M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0","M11 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0",
                "M13.41 10.59l2.59 -2.59","M7 12a5 5 0 0 1 5 -5")}, // gauge
            {"options",TablerPaths("M14 6m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M4 6l8 0", "M16 6l4 0", "M8 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M4 12l2 0", "M10 12l10 0", "M17 18m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M4 18l11 0", "M19 18l1 0")}, // adjustments-horizontal
            {"close",TablerPaths("M18 6l-12 12", "M6 6l12 12")}, // x
            {"up",TablerPaths("M6 15l6 -6l6 6")}, // chevron-up
            {"down",TablerPaths("M6 9l6 6l6 -6")}, // chevron-down
            {"back",TablerPaths("M5 12l14 0", "M5 12l6 6", "M5 12l6 -6")}, // arrow-left
            {"home",TablerPaths("M5 12l-2 0l9 -9l9 9l-2 0", "M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-7", "M9 21v-6a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2v6")}, // home
            {"next",TablerPaths("M9 6l6 6l-6 6")}, // chevron-right
            {"jump",TablerPaths("M17 7l-10 10", "M8 7l9 0l0 9")}, // arrow-up-right
            {"copy",TablerPaths("M7 7m0 2.667a2.667 2.667 0 0 1 2.667 -2.667h8.666a2.667 2.667 0 0 1 2.667 2.667v8.666a2.667 2.667 0 0 1 -2.667 2.667h-8.666a2.667 2.667 0 0 1 -2.667 -2.667z", "M4.012 16.737a2.005 2.005 0 0 1 -1.012 -1.737v-10c0 -1.1 .9 -2 2 -2h10c.75 0 1.158 .385 1.5 1")}, // copy
            {"sync",TablerPaths("M20 11a8.1 8.1 0 0 0 -15.5 -2m-.5 -4v4h4", "M4 13a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4")}, // refresh
            {"ok",TablerPaths("M5 12l5 5l10 -10")}, // check
            {"attention",TablerPaths("M12 19v.01", "M12 15v-10")}, // exclamation-mark
            {"terminal",TablerPaths("M8 9l3 3l-3 3", "M13 15l3 0", "M3 4m0 2a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2z")}, // terminal-2
            {"info",TablerPaths("M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0", "M12 9h.01", "M11 12h1v4h1")}, // info-circle (Tabler v3.35.0)
            {"queue",TablerPaths("M13 5h8", "M13 9h5", "M13 15h8", "M13 19h5", "M3 4m0 1a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1z", "M3 14m0 1a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1z")}, // list-details (Tabler v3.35.0)
            {"stream",TablerPaths("M21 12h-2c-.894 0 -1.662 -.857 -1.761 -2c-.296 -3.45 -.749 -6 -2.749 -6s-2.5 3.582 -2.5 8s-.5 8 -2.5 8s-2.452 -2.547 -2.749 -6c-.1 -1.147 -.867 -2 -1.763 -2h-2")}, // wave-sine
        };
        private static Geometry[] TablerPaths(params string[] source)
        {
            var result=new Geometry[source.Length];
            for(int n=0;n<source.Length;n++){
                result[n]=Geometry.Parse(source[n]);
                result[n].Freeze();
            }
            return result;
        }
        private Canvas Glyph(string key,Brush color,double size=18)
        {
            var c=new Canvas{Width=size,Height=size,VerticalAlignment=VerticalAlignment.Center};
            foreach(var geometry in icons[key])
                c.Children.Add(new System.Windows.Shapes.Path{Data=geometry,Stroke=color,
                    StrokeThickness=2,StrokeStartLineCap=PenLineCap.Round,StrokeEndLineCap=PenLineCap.Round,
                    StrokeLineJoin=PenLineJoin.Round,RenderTransform=new ScaleTransform(size/24,size/24)});
            return c;
        }
        private Button Icon(string key,string hint,Action action)
        {
            var b=ActionButton("",action,Soft,hint);
            b.Content=Glyph(key,Soft); b.Width=31; b.Padding=new Thickness(0);
            return b;
        }
        private FrameworkElement Prefix(FrameworkElement icon,FrameworkElement content,double gap=8)
        {
            var d=new DockPanel{LastChildFill=true};
            icon.Margin=new Thickness(0,0,gap,0);
            DockPanel.SetDock(icon,Dock.Left); d.Children.Add(icon); d.Children.Add(content);
            return d;
        }
        private Border Rule()
        {
            return new Border{Height=1,Background=Edge,Margin=new Thickness(-14,0,-14,0)};
        }
        private Border Box(UIElement child,Brush bg,double radius,Thickness padding)
        {
            return new Border{Background=bg,CornerRadius=new CornerRadius(radius),Child=child,Padding=padding};
        }
        private TextBlock Paragraph(string text,double size,Brush color)
        {
            var t=Label(text,size,color); t.TextWrapping=TextWrapping.Wrap;t.LineHeight=Math.Ceiling(size*1.45);
            return t;
        }

        // Brand resources are packaged once; no requests for artwork at runtime.
        private readonly Dictionary<string,BitmapSource> logos=new Dictionary<string,BitmapSource>();
        private BitmapSource multiToolFooterMark;
        private static readonly Brush Black=BrushFromHex("#08090B"), Blue=BrushFromHex("#36C4FF"),
            Green=BrushFromHex("#35E39B"), Amber=BrushFromHex("#FFBD3E"), Rose=BrushFromHex("#FF8582"),
            Tile=BrushFromHex("#1D1E22"), Dim=BrushFromHex("#ADAFB7"), Violet=BrushFromHex("#C3A3FF");
        private void LoadLogos()
        {
            try {
                string file=System.IO.Path.Combine(System.IO.Path.GetDirectoryName(AdapterPath),"widget-icons.json");
                var map=_json.Deserialize<Dictionary<string,string>>(File.ReadAllText(file));
                foreach(var kv in map) {
                    using(var stream=new MemoryStream(Convert.FromBase64String(kv.Value))) {
                        var bitmap=new BitmapImage();bitmap.BeginInit();bitmap.CacheOption=BitmapCacheOption.OnLoad;
                        bitmap.StreamSource=stream;bitmap.EndInit();bitmap.Freeze();logos[kv.Key]=bitmap;
                        if(kv.Key=="multitool" && bitmap.PixelWidth==96 && bitmap.PixelHeight==96){
                            // Keep the original mark, but use a clean local plate instead of the clipped bitmap edges.
                            var mark=new CroppedBitmap(bitmap,new Int32Rect(7,29,78,38));
                            mark.Freeze();multiToolFooterMark=mark;
                        }
                    }
                }
            } catch { }
        }
        private FrameworkElement Logo(string raw,double size,bool plate=false)
        {
            var name=(raw??"").ToLowerInvariant();
            if(name.StartsWith("deepseek"))name="deepseek";
            if(name.StartsWith("gigachat"))name="gigachat";
            BitmapSource src;
            if(!logos.TryGetValue(name,out src))return Glyph("terminal",Dim,size);
            var img=new Image{Source=src,Width=size,Height=size,Stretch=Stretch.Uniform,
                SnapsToDevicePixels=true,VerticalAlignment=VerticalAlignment.Center};
            RenderOptions.SetBitmapScalingMode(img,BitmapScalingMode.HighQuality);
            System.Windows.Automation.AutomationProperties.SetName(img,name);
            if(!plate)return img;
            var bg=Box(img,Black,7,new Thickness(4));bg.VerticalAlignment=VerticalAlignment.Center;return bg;
        }
        private static DoubleAnimation Ease(double start,double end,int ms,int delay=0)
        {
            return new DoubleAnimation(start,end,TimeSpan.FromMilliseconds(ms)){
                BeginTime=TimeSpan.FromMilliseconds(delay),EasingFunction=new CubicEase{EasingMode=EasingMode.EaseOut}};
        }
        private void Enter(FrameworkElement target,int delay,double x,double y)
        {
            if(!Motion || !_win.IsVisible)return;
            var offset=new TranslateTransform(x,y);target.RenderTransform=offset;
            target.Opacity=0;
            target.BeginAnimation(UIElement.OpacityProperty,Ease(0,1,175,delay));
            offset.BeginAnimation(TranslateTransform.XProperty,Ease(x,0,250,delay));
            offset.BeginAnimation(TranslateTransform.YProperty,Ease(y,0,250,delay));
        }
        private const double ShellRadius=7;
        // Keep the HWND, layout and mascot at their final coordinates. Only the
        // painted frame and clip move; never scale the text or resize per tick.
        private sealed class FrameBorder : Border
        {
            internal static readonly DependencyProperty ProgressProperty=DependencyProperty.Register(
                "Progress",typeof(double),typeof(FrameBorder),new FrameworkPropertyMetadata(1.0,
                    FrameworkPropertyMetadataOptions.AffectsRender,
                    delegate(DependencyObject d,DependencyPropertyChangedEventArgs e){((FrameBorder)d).UpdateFrame();}));
            internal double Progress {get{return (double)GetValue(ProgressProperty);}}
            internal Rect Small;
            internal bool Bare;
            internal readonly List<UIElement> Fading=new List<UIElement>();
            private FrameworkElement openingAvatar;
            private Rect compactBounds,badgeBounds;
            private VisualBrush badgeStrip;
            // Keep only the compact source marks, not a screen grab or another mascot.
            internal void SaveBadges(StackPanel compact,Button avatar)
            {
                badgeStrip=null;
                var crop=Rect.Empty;
                foreach(FrameworkElement item in compact.Children)
                    if(item!=avatar)crop.Union(new Rect(item.TranslatePoint(new Point(),compact),item.RenderSize));
                if(crop.IsEmpty)return;
                badgeBounds=new Rect(compact.TranslatePoint(crop.TopLeft,this),crop.Size);
                badgeStrip=new VisualBrush(compact){AutoLayoutContent=false,ViewboxUnits=BrushMappingMode.Absolute,Viewbox=crop};
            }
            internal void PrimeOpening(FrameworkElement avatar,Rect bounds,bool bare)
            {
                openingAvatar=avatar;compactBounds=bounds;Bare=bare;
                SetValue(ProgressProperty,0.0);
                Clip=new RectangleGeometry(Rect.Empty,ShellRadius,ShellRadius);
                Child.Clip=new RectangleGeometry(Rect.Empty,ShellRadius-1,ShellRadius-1);
                foreach(var item in Fading){item.Opacity=0;item.IsHitTestVisible=false;}
            }
            // A page has a different natural height from its neighbour. Allocate the
            // larger rectangle only for the transition: grow the HWND once before
            // revealing, or shrink it once after revealing. Never resize per frame.
            private static readonly DependencyProperty PageProgressProperty=DependencyProperty.Register(
                "PageProgress",typeof(double),typeof(FrameBorder),new FrameworkPropertyMetadata(0.0,
                    FrameworkPropertyMetadataOptions.AffectsRender,
                    delegate(DependencyObject d,DependencyPropertyChangedEventArgs e){((FrameBorder)d).PaintPage();}));
            internal RectangleGeometry PageMask;
            internal double PageHeight {get{return PageMask==null?ActualHeight:PageMask.Rect.Height;}}
            private double pageFrom,pageTo;
            private Size pageSurface;
            private bool pageUp,pageStarted;
            internal void StartPage(double from,bool up)
            {
                EndPage();
                if(from<=0 || Clip!=null)return;
                pageFrom=pageTo=from;pageUp=up;pageStarted=false;
                pageSurface=RenderSize;
                PageMask=new RectangleGeometry(new Rect(0,up?pageSurface.Height-from:0,pageSurface.Width,from),ShellRadius,ShellRadius);
                Child.Clip=new RectangleGeometry(Rect.Empty,ShellRadius-1,ShellRadius-1);
                InvalidateMeasure();
            }
            internal void EndPage()
            {
                if(PageMask==null)return;
                PageMask=null;
                if(Child!=null)Child.Clip=null;
                BeginAnimation(PageProgressProperty,null);
                InvalidateMeasure();InvalidateVisual();
            }
            protected override Size MeasureOverride(Size available)
            {
                var size=base.MeasureOverride(available);
                if(PageMask!=null){
                    pageTo=Math.Min(MaxHeight,size.Height);
                    size.Height=Math.Max(pageFrom,pageTo);
                }
                return size;
            }
            private void PaintPage()
            {
                if(PageMask==null)return;
                double t=(double)GetValue(PageProgressProperty);
                // ActualHeight is still the preceding frame during ArrangeOverride.
                double h=Math.Min(pageSurface.Height,pageFrom+(pageTo-pageFrom)*t);
                var frame=new Rect(0,pageUp?pageSurface.Height-h:0,pageSurface.Width,h);
                PageMask.Rect=frame;
                var offset=VisualTreeHelper.GetOffset(Child);
                frame.Offset(-offset.X,-offset.Y);
                frame.Inflate(-1.5,-1.5);
                ((RectangleGeometry)Child.Clip).Rect=frame;
            }
            private void ArrangePage()
            {
                PaintPage();
                if(pageStarted)return;
                pageStarted=true;
                var token=PageMask;
                var anim=new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(180)){
                    EasingFunction=new QuadraticEase{EasingMode=EasingMode.EaseInOut}};
                anim.Completed+=delegate{if(token==PageMask)EndPage();};
                BeginAnimation(PageProgressProperty,anim);
            }
            protected override Size ArrangeOverride(Size finalSize)
            {
                var size=base.ArrangeOverride(finalSize);
                if(PageMask!=null){pageSurface=finalSize;ArrangePage();}
                // SizeToContent can present synchronously inside UpdateLayout. Arm
                // before the first resize and locate the mascot in that very pass.
                if(openingAvatar!=null){
                    var a=openingAvatar;
                    var center=a.TranslatePoint(new Point(a.ActualWidth/2,a.ActualHeight/2),this);
                    Small=compactBounds;
                    Small.Offset(center.X,center.Y);
                    UpdateFrame();
                }
                return size;
            }
            internal void ReleaseOpening(){openingAvatar=null;badgeStrip=null;}
            internal void UpdateFrame()
            {
                var mask=Clip as RectangleGeometry;
                if(mask==null)return;
                double t=Progress,u=1-t;
                var r=new Rect(Small.X*u,Small.Y*u,Small.Width*u+ActualWidth*t,Small.Height*u+ActualHeight*t);
                mask.Rect=r;
                // Inset the foreground so that scrolling content cannot paint over the stroke.
                var offset=VisualTreeHelper.GetOffset(Child);
                r.Offset(-offset.X,-offset.Y);r.Inflate(-1.5,-1.5);
                ((RectangleGeometry)Child.Clip).Rect=r;
                foreach(var item in Fading)item.Opacity=Math.Max(0,(t-.1)/.9);
            }
            protected override void OnRender(DrawingContext dc)
            {
                var mask=Clip as RectangleGeometry;
                if(mask==null)mask=PageMask;
                if(mask==null){base.OnRender(dc);return;}
                double stroke=BorderThickness.Left;
                var r=mask.Rect;r.Inflate(-stroke/2,-stroke/2);
                if(Bare)dc.PushOpacity(Math.Min(1,Progress*5));
                dc.DrawRoundedRectangle(Background,new Pen(BorderBrush,stroke),r,ShellRadius-stroke/2,ShellRadius-stroke/2);
                if(Bare)dc.Pop();
                if(badgeStrip!=null && Progress<.2){
                    var marks=badgeBounds;
                    marks.Offset(Small.X,Small.Y);
                    dc.PushOpacity(1-Progress*5);
                    dc.DrawRectangle(badgeStrip,null,marks);
                    dc.Pop();
                }
            }
        }
        private FrameworkElement Orbit(double size,Brush tint)
        {
            var view=new Grid{Width=size,Height=size,VerticalAlignment=VerticalAlignment.Center};
            view.Children.Add(new Ellipse{Stroke=tint,Opacity=.2,StrokeThickness=3});
            var arc=new Ellipse{Stroke=tint,StrokeThickness=3,StrokeDashArray=new DoubleCollection{size*.31,size*1.15},
                StrokeDashCap=PenLineCap.Round,RenderTransformOrigin=new Point(.5,.5)};
            view.Children.Add(arc);
            var turn=new RotateTransform(-80);arc.RenderTransform=turn;
            if(Motion)turn.BeginAnimation(RotateTransform.AngleProperty,new DoubleAnimation(-80,280,TimeSpan.FromMilliseconds(1450)){
                RepeatBehavior=RepeatBehavior.Forever});
            return view;
        }
        private FrameworkElement Seal(bool failed,Brush bg,Brush fg)
        {
            var grid=new Grid{Width=36,Height=36};
            grid.Children.Add(new Ellipse{Fill=bg});
            var mark=Glyph(failed?"close":"ok",fg,22);mark.HorizontalAlignment=HorizontalAlignment.Center;
            grid.Children.Add(mark);
            if(Motion && _win.IsVisible) {
                var path=(System.Windows.Shapes.Path)mark.Children[0];
                if(!failed) {
                    path.StrokeDashArray=new DoubleCollection{13,14};
                    path.BeginAnimation(System.Windows.Shapes.Shape.StrokeDashOffsetProperty,Ease(13,0,400,80));
                }
                var grow=new ScaleTransform();grid.RenderTransformOrigin=new Point(.5,.5);grid.RenderTransform=grow;
                var pop=new DoubleAnimation(.45,1,TimeSpan.FromMilliseconds(360)){EasingFunction=new BackEase{Amplitude=.5,EasingMode=EasingMode.EaseOut}};
                grow.BeginAnimation(ScaleTransform.ScaleXProperty,pop);grow.BeginAnimation(ScaleTransform.ScaleYProperty,pop);
            }
            return grid;
        }
        private FrameworkElement Beacon(bool enabled,bool attention,bool animate=true)
        {
            var view=new Canvas{Width=30,Height=30,VerticalAlignment=VerticalAlignment.Center};
            var graphite=BrushFromHex("#777F89");
            var hue=!enabled?BrushFromHex("#383C43"):attention?BrushFromHex("#FF850A"):BrushFromHex("#16D891");
            var stand=new Rectangle{Width=14,Height=3,RadiusX=1.5,RadiusY=1.5,Fill=enabled?Quiet:graphite};
            view.Children.Add(stand);Canvas.SetLeft(stand,8);Canvas.SetTop(stand,24);
            var face=new Canvas{Width=26,Height=20};
            var frame=new Rectangle{Width=26,Height=20,RadiusX=6,RadiusY=6,Fill=graphite};
            var glass=new Rectangle{Width=20,Height=14,RadiusX=4,RadiusY=4,Fill=Black};
            face.Children.Add(frame);face.Children.Add(glass);Canvas.SetLeft(glass,3);Canvas.SetTop(glass,3);
            var eyes=new Canvas{Width=13,Height=6,RenderTransformOrigin=new Point(.5,.5)};
            for(int n=0;n<2;n++){
                var eye=new Rectangle{Width=3,Height=6,RadiusX=1.5,RadiusY=1.5,Fill=hue};
                if(enabled)eye.Effect=new System.Windows.Media.Effects.DropShadowEffect {
                    Color=((SolidColorBrush)hue).Color,BlurRadius=4,ShadowDepth=0,Opacity=.64};
                eyes.Children.Add(eye);Canvas.SetLeft(eye,1+n*8);
            }
            face.Children.Add(eyes);Canvas.SetLeft(eyes,(face.Width-eyes.Width)/2);Canvas.SetTop(eyes,(face.Height-eyes.Height)/2);
            view.Children.Add(face);Canvas.SetTop(face,2);Canvas.SetLeft(face,2);
            if(enabled && animate && Motion) {
                var motion=new TransformGroup();
                var blink=new ScaleTransform();var gaze=new TranslateTransform();
                motion.Children.Add(blink);motion.Children.Add(gaze);eyes.RenderTransform=motion;
                view.Tag=gaze;
                var frames=new DoubleAnimationUsingKeyFrames{Duration=TimeSpan.FromSeconds(11.7),RepeatBehavior=RepeatBehavior.Forever};
                foreach(var p in new double[]{0,9.9,10.00,10.13,11.7})
                    frames.KeyFrames.Add(new LinearDoubleKeyFrame(p==10.00?.12:1,KeyTime.FromTimeSpan(TimeSpan.FromSeconds(p))));
                blink.BeginAnimation(ScaleTransform.ScaleYProperty,frames);
            }
            return view;
        }
        private static Vector GazeOffset(Vector delta)
        {
            var divisor=Math.Max(48,delta.Length);
            return new Vector(delta.X/divisor*2.35,delta.Y/divisor*1.65);
        }
        private readonly Random gazeRandom=new Random();
        private TranslateTransform lastGaze;
        private long glanceAt,glanceUntil;
        private System.Windows.Vector glanceOffset;
        private Vector EyeTarget(Vector cursor,long now)
        {
            if(glanceAt==0)glanceAt=now+gazeRandom.Next(15000,24001);
            if(now>=glanceAt) {
                glanceUntil=now+gazeRandom.Next(420,721);
                glanceAt=glanceUntil+gazeRandom.Next(15000,24001);
                glanceOffset=new Vector((gazeRandom.Next(2)==0?-1:1)*1.2,.20);
            }
            return now<glanceUntil?glanceOffset:GazeOffset(cursor);
        }
        // Only the compact avatar can use this clipped, non-interactive eye layer.
        // It never changes the shared mascot's measure/arrange size or body geometry.
        private enum EyeCue { None, Done, Ask }
        private sealed class CompactEyes : FrameworkElement
        {
            private static readonly Geometry screen=new RectangleGeometry(new Rect(3,3,20,14),4,4);
            private static readonly Geometry wink=Geometry.Parse("M6.7,10.6 Q9,8.0 11.3,10.6");
            private readonly Canvas ordinary;
            private readonly Shape originalRight;
            private readonly System.Windows.Media.Effects.Effect originalGlow;
            private double closedLeft,closedRight;
            private EyeCue cue;
            private double age,alpha;
            private Brush tint;
            public CompactEyes(Canvas eyes){
                ordinary=eyes;originalRight=(Shape)eyes.Children[1];
                originalGlow=originalRight.Effect==null?null:originalRight.Effect.CloneCurrentValue();
                Width=26;Height=20;IsHitTestVisible=false;Clip=screen;
            }
            private static double Smooth(double x){x=Math.Max(0,Math.Min(1,x));return x*x*(3-2*x);}
            public void SetFrame(EyeCue next,double elapsed,double left,double right,Brush hue){
                double duration=next==EyeCue.Done?1150:930;
                double strength=next==EyeCue.None?0:Smooth(elapsed/135)*Smooth((duration-elapsed)/180);
                double blend=Math.Max(Math.Max(left,right),strength);
                if(next==EyeCue.Ask)hue=originalRight.Fill;
                if(cue==next && Math.Abs(alpha-blend)<.003 && Math.Abs(closedLeft-left)<.003 &&
                   Math.Abs(closedRight-right)<.003 && (next==EyeCue.None || Math.Abs(age-elapsed)<1) && tint==hue)return;
                cue=next;age=elapsed;alpha=blend;closedLeft=left;closedRight=right;tint=hue;
                // A wink replaces only the original right eye. The left eye
                // remains the original rectangle, with its own glow and gaze.
                ordinary.Opacity=cue==EyeCue.Ask?1:1-alpha;
                originalRight.Opacity=cue==EyeCue.Ask?1-alpha:1;
                var glow=cue==EyeCue.Ask?originalGlow:null;
                if(Effect!=glow)Effect=glow;
                Opacity=alpha;InvalidateVisual();
            }
            public void ClearFrame(){ordinary.Opacity=1;originalRight.Opacity=1;Opacity=0;Effect=null;alpha=0;cue=EyeCue.None;}
            private static void Eye(DrawingContext dc,Brush hue,double x,double y,double closure){
                double height=6-4.7*closure,width=3+1.25*closure;
                dc.DrawRoundedRectangle(hue,null,new Rect(x-width/2,y-height/2,width,height),height/2,height/2);
            }
            private static Pen EyePen(Brush hue,double width){
                return new Pen(hue,width){StartLineCap=PenLineCap.Round,EndLineCap=PenLineCap.Round};
            }
            protected override void OnRender(DrawingContext dc){
                if(tint==null || alpha<=0)return;
                if(cue==EyeCue.Done){
                    double settle=Smooth(age/210);
                    dc.PushTransform(new TranslateTransform(0,-.55*settle));
                    var pen=EyePen(tint,1.5);
                    dc.DrawGeometry(null,pen,wink);
                    dc.PushTransform(new TranslateTransform(8,0));
                    dc.DrawGeometry(null,pen,wink);dc.Pop();dc.Pop();
                }else if(cue==EyeCue.Ask){
                    double squint=Smooth(age/195);
                    var lid=new StreamGeometry();
                    using(var shape=lid.Open()){
                        double end=17+1.38*squint;
                        shape.BeginFigure(new Point(end,8.5-.55*squint),false,false);
                        shape.LineTo(new Point(17-1.25*squint,10),true,true);
                        shape.LineTo(new Point(end,11.5+.55*squint),true,true);
                    }
                    dc.DrawGeometry(null,EyePen(tint,2.0),lid);
                }else{
                    Eye(dc,tint,9,10,closedLeft);Eye(dc,tint,17,10,closedRight);
                }
            }
        }
        private CompactEyes compactEyes;
        private Canvas compactEyeOwner;
        private int compactEyeSignal=-1;
        private long compactIdleSince=-1,compactEyeTick=-1,compactCueAt;
        private double compactLidLeft,compactLidRight;
        private EyeCue compactCue;
        private void ResetCompactEyeFrame()
        {
            if(compactEyes!=null)compactEyes.ClearFrame();
            compactIdleSince=compactEyeTick=-1;compactLidLeft=compactLidRight=0;compactCue=EyeCue.None;
        }
        private static EyeCue PickEyeCue(bool ask,bool done){return ask?EyeCue.Ask:done?EyeCue.Done:EyeCue.None;}
        private void ObserveCompactEyeCue(List<Dictionary<string,object>> next)
        {
            if(board==null || _isExpanded || !_win.IsVisible || !companion || !Motion)return;
            var before=new Dictionary<string,Dictionary<string,object>>(StringComparer.Ordinal);
            foreach(var row in GetList(board,"sessions"))before[Identity(row)]=row;
            bool ask=false,done=false,waiting=false;
            long now=NowMs;
            foreach(var item in next){
                string client=GetStr(item,"client",""),state=GetStr(item,"state","");
                if(Array.IndexOf(CompactClients,client)<0 || (state!="ask" && state!="done"))continue;
                var id=Identity(item);
                Dictionary<string,object> previous;
                before.TryGetValue(id,out previous);
                if(state=="ask"){
                    waiting=true;
                    if(GetStr(previous,"state","")!="ask")ask=true;
                }else if(!hidden.Contains(id) && Unread(item)){
                    long stamp=ResultStamp(item);
                    if(stamp>0 && now-stamp<=30000 && now-stamp>=-1000 &&
                       (GetStr(previous,"state","")!="done" || ResultStamp(previous)<stamp))done=true;
                }
            }
            var cue=PickEyeCue(ask,done && !waiting);
            long tick=watch.ElapsedMilliseconds;
            if(cue==EyeCue.None || (compactCue==cue && tick-compactCueAt<2000))return;
            compactCue=cue;compactCueAt=tick;
        }
        private void AnimateCompactEyes(Canvas view,bool hovered,long now)
        {
            if(_isExpanded || !Motion || !companion || compactEyeSignal<0 ||
               view==null || !(view.Tag is TranslateTransform)){
                ResetCompactEyeFrame();return;
            }
            double delta=compactEyeTick<0?33:Math.Max(0,Math.Min(100,now-compactEyeTick));
            compactEyeTick=now;
            if(compactIdleSince<0 || hovered || compactEyeSignal!=0)compactIdleSince=now;
            double desired=!hovered && compactEyeSignal==0 && now-compactIdleSince>=38000?1:0;
            compactLidLeft+=(desired-compactLidLeft)*(1-Math.Exp(-delta/(desired>0?155:50)));
            compactLidRight+=(desired-compactLidRight)*(1-Math.Exp(-delta/(desired>0?195:95)));
            double age=Math.Max(0,now-compactCueAt);
            if((compactCue==EyeCue.Done && (age>=1150 || compactEyeSignal==3)) ||
               (compactCue==EyeCue.Ask && (age>=930 || compactEyeSignal!=3)))compactCue=EyeCue.None;
            if(compactEyeOwner!=view || compactEyes==null){
                if(compactEyes!=null)compactEyes.ClearFrame();
                var face=(Canvas)view.Children[1];var original=(Canvas)face.Children[2];
                compactEyeOwner=view;compactEyes=new CompactEyes(original){Opacity=0};
                face.Children.Add(compactEyes);
            }
            var faceTint=compactCue==EyeCue.Done?Green:compactCue==EyeCue.Ask?Amber:Mint;
            compactEyes.SetFrame(compactCue,age,compactLidLeft,compactLidRight,faceTint);
        }
        private void FollowPointer()
        {
            var avatar=_isExpanded?headerAvatar:miniAvatar;
            if(avatar==null || !avatar.IsVisible || !_win.IsVisible){ResetCompactEyeFrame();return;}
            var view=avatar.Content as Canvas;
            if(!_isExpanded)AnimateCompactEyes(view,avatar.IsMouseOver,watch.ElapsedMilliseconds);
            var gaze=view==null?null:view.Tag as TranslateTransform;
            if(gaze==null || !view.IsLoaded || PresentationSource.FromVisual(view)==null)return;
            if(gaze!=lastGaze){lastGaze=gaze;glanceAt=glanceUntil=0;}
            var target=EyeTarget(CursorPixels()-view.PointToScreen(new Point(15,12)),watch.ElapsedMilliseconds);
            gaze.X+=(target.X-gaze.X)*.24;gaze.Y+=(target.Y-gaze.Y)*.24;
        }
        private void Glow(bool attention)
        {
            if(!attention) {shell.BorderBrush=Edge;return;}
            var border=new SolidColorBrush(Color.FromRgb(255,185,53));shell.BorderBrush=border;
            if(Motion)border.BeginAnimation(SolidColorBrush.ColorProperty,new ColorAnimation(
                Color.FromRgb(128,79,12),Color.FromRgb(255,191,56),TimeSpan.FromMilliseconds(920)){
                EasingFunction=new SineEase{EasingMode=EasingMode.EaseInOut},AutoReverse=true,RepeatBehavior=RepeatBehavior.Forever});
        }



        private bool searching, syncFailed, companion=true;
        private int page=1; // 0 history, 1 new and active, 2 hidden
        private double savedOffset;
        private string cardKey="",miniKey="";
        private readonly Dictionary<string,TextBlock> livePreviews=new Dictionary<string,TextBlock>();
        private readonly Dictionary<string,Grid> cachedTiles=new Dictionary<string,Grid>();
        private readonly Dictionary<string,string> tileVersions=new Dictionary<string,string>();
        private TextBlock sessionState, queueCount;
        private FrameworkElement queueBadge;
        private Button miniAvatar,headerAvatar;
        private bool openToRight, positionQueued;
        private Point? expandedAnchor;
        private string headerAvatarKey="";
        private Button allTab, newsTab, hiddenTab, clearButton, quotasTab;
        private int historyCount, newsCount;
        private bool homeQuota;
        private Dictionary<string,object> nativeBoard, nativeFocus;
        private StackPanel mini, meterLogo;
        private TextBox search,detail;
        private readonly Dictionary<string,long> seen=new Dictionary<string,long>();
        private readonly HashSet<string> hidden=new HashSet<string>();
        private readonly Dictionary<TextBlock,long> timers=new Dictionary<TextBlock,long>();
        private string Identity(Dictionary<string,object> s) {return GetStr(s,"client","")+"/"+GetStr(s,"id","");}
        private long Stamp(Dictionary<string,object> s,string key="updated")
        {
            long n;long.TryParse(GetStr(s,key,"0"),out n);return n;
        }
        private static long NowMs {get{return (long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalMilliseconds;}}
        private bool IsHome {get{return _isExpanded && !_showSettings && !streamView && focused==null && nativeFocus==null;}}
        private bool narrowDisplay, opensUp;
        private DockPanel headerRow, windowLayout;
        private ScrollViewer panelScroll;
        private const double PreferredWidth=404;
        private static bool OpensUp(Rect area,Point anchor) {return anchor.Y>area.Top+area.Height*.52;}
        private static double VerticalRoom(Rect safe,Point anchor,bool up)
        {
            double y=Math.Max(safe.Top,Math.Min(safe.Bottom,anchor.Y));
            return Math.Min(safe.Height,Math.Max(70,(up?y-safe.Top:safe.Bottom-y)+22));
        }
        private double Fit(double target,double reserve) {return Math.Max(84,Math.Min(target,_win.MaxHeight-reserve));}
        private string TitleOf(Dictionary<string,object> s)
        {
            string title=GetStr(s,"title","").Trim().Replace("\n"," ").Replace("\r"," ");
            if(title=="" && IsNativeRow(s)){
                string id=GetStr(s,"id","");
                return GetStr(s,"client","")+" · "+id.Substring(Math.Max(0,id.Length-6));
            }
            return title==""?T("Без названия","Untitled"):title;
        }
        private string Project(Dictionary<string,object> s)
        {
            var folder=Folder(GetStr(s,"path",""));
            return folder==""?GetStr(s,"client",""):folder;
        }
        private readonly Dictionary<string,long> resultBaselines=new Dictionary<string,long>(StringComparer.Ordinal);
        private string openingResultId="";
        private long openingResultStamp;
        private bool IsResult(Dictionary<string,object> item)
        {
            var state=GetStr(item,"state","");
            return state=="done" || state=="failed";
        }
        private long ResultStamp(Dictionary<string,object> item)
        {
            long end=Stamp(item,"ended");return end>0?end:Stamp(item);
        }
        private bool Unread(Dictionary<string,object> s)
        {
            var state=GetStr(s,"state","");
            if(state=="ask")return true;
            if(!IsResult(s))return false;
            long prior;seen.TryGetValue(Identity(s),out prior);
            long stamp=ResultStamp(s);
            return stamp>prior && Stamp(s,"viewed")<=stamp;
        }
        private void AcceptSnapshot(Dictionary<string,object> data)
        {
            bool changed=false;
            var projects=GetDict(data,"projects");
            var items=GetList(data,"sessions");
            foreach(var client in CompactClients) {
                if(!resultBaselines.ContainsKey(client) &&
                    ((projects!=null && projects.ContainsKey(client)) || items.Exists(i=>GetStr(i,"client","")==client))){
                    resultBaselines[client]=NowMs;
                    changed=true;
                }
            }
            foreach(var item in items) {
                string id=Identity(item),state=GetStr(item,"state","");
                if(state=="ask" && hidden.Remove(id))changed=true;
                if(!seen.ContainsKey(id)){
                    long baseline;
                    resultBaselines.TryGetValue(GetStr(item,"client",""),out baseline);
                    long stamp=ResultStamp(item);
                    // One baseline per app: don't flood the first run, but preserve results received while closed.
                    seen[id]=IsResult(item) && stamp<=baseline?stamp:0;
                    changed=true;
                }
            }
            ObserveCompactEyeCue(items);
            board=data;
            if(changed)SavePrefs();
        }
        private void ReadOne(Dictionary<string,object> item)
        {
            if(!IsResult(item))return;
            string id=Identity(item);
            long prior;seen.TryGetValue(id,out prior);
            seen[id]=Math.Max(prior,ResultStamp(item));
        }
        private bool AcknowledgeOpenedResult(Dictionary<string,object> displayed,Dictionary<string,object> payload)
        {
            if(!AtDetail || payload==null || payload.ContainsKey("error") || !payload.ContainsKey("messages") ||
                openingResultId=="" || !IsResult(displayed) || Identity(displayed)!=openingResultId ||
                Identity(focused)!=openingResultId || ResultStamp(displayed)!=openingResultStamp ||
                ResultStamp(focused)!=openingResultStamp)return false;
            if(GetStr(displayed,"state","")=="done"){
                var messages=GetList(payload,"messages");
                int latestUser=messages.FindLastIndex(x=>GetStr(x,"role","")=="user");
                if(messages.FindLastIndex(x=>GetStr(x,"role","")=="assistant" && GetStr(x,"text","").Trim()!="")<=latestUser)
                    return false;
            }
            ReadOne(displayed);
            openingResultId="";
            SavePrefs();
            return true;
        }
        private void Acknowledge()
        {
            if(!IsHome || page!=1 || filter.Trim()!="")return;
            foreach(var s in GetList(board,"sessions"))if(!hidden.Contains(Identity(s)))ReadOne(s);
            SavePrefs();DrawCards(true);
        }
        private void HideRow(Dictionary<string,object> item)
        {
            var id=Identity(item);
            if(hidden.Contains(id))hidden.Remove(id);else if(GetStr(item,"state","")!="ask")hidden.Add(id);
            SavePrefs();if(page==2 && hidden.Count==0)page=1; DrawCards(true);
        }
        private void Inspect(Dictionary<string,object> item)
        {
            focused=item;
            foreach(var current in GetList(board,"sessions"))if(Identity(item)==Identity(current)){focused=current;break;}
            openingResultId=IsResult(focused)?Identity(focused):"";
            openingResultStamp=IsResult(focused)?ResultStamp(focused):0;
            Build();
        }
        private void Home()
        {
            openingResultId=""; focused=null;streamView=_showSettings=false;feedback="";Build();
        }
        private void SearchMode()
        {
            if(!IsHome)return;
            // Opening a search is not a new window. Retain the header, viewport,
            // status and scroll template, and keep the editor at the pinned edge.
            DismissQuota();
            shell.StartPage(PageStart(),opensUp);
            searching=!searching;filter="";savedOffset=0;
            if(searching){
                searchRow=SearchRow();
                body.Children.Insert(opensUp?1:0,searchRow);
            } else {
                body.Children.Remove(searchRow);searchRow=null;search=null;
            }
            DrawCards(true);sessionScroll.ScrollToTop();
            if(search!=null)search.Focus();
        }
        private void GoBack()
        {
            if(armed!=""){armed=feedback="";Refresh();return;}
            if(homeQuota){CloseHomeQuotas();return;}
            if(nativeFocus!=null){nativeFocus=null;Build();return;}
            if(AtHarnesses){
                if(harnessQuotaView){harnessQuotaView=false;Build();return;}
                if(IsHarnessLivePreview){CloseWidget();return;}
                harnessView=false;_showSettings=harnessFromSettings;Build();return;
            }
            if(streamView && _showSettings){_showSettings=false;Build();return;}
            if(streamView && opened!=null){opened=null;Refresh();return;}
            if(_showSettings || focused!=null){Home();return;}
            if(streamView){
                if(journalFromSettings){journalFromSettings=false;streamView=false;_showSettings=true;Build();return;}
                ShowMainScreen();return;
            }
            if(sourceReturn && IsHome){ReturnToStream();return;}
            if(searching){SearchMode();return;}
            SetExpanded(false);
        }
        private void ShowMainScreen()
        {
            sourceReturn=false;opened=null;page=1;filter="";searching=false;savedOffset=0;
            homeQuota=false;nativeFocus=null;Home();
        }
        private void ReturnToStream()
        {
            sourceReturn=false;focused=null;streamView=true;_showSettings=false;searching=false;filter="";
            Build();
        }
        private Button TabButton(int index)
        {
            var b=ActionButton("",delegate{
                DismissQuota();
                savedOffset=0;
                if(homeQuota){page=index;CloseHomeQuotas();return;}
                if(page!=index){
                    shell.StartPage(PageStart(),opensUp);
                    page=index;DrawCards(true);
                }
                sessionScroll.ScrollToTop();
            },Soft,null,1);
            b.Padding=new Thickness(10,0,10,0);
            return b;
        }
        private void OpenHomeQuotas()
        {
            if(!IsHome || homeQuota)return;
            homeQuota=true;_showSettings=harnessView=harnessQuotaView=true;Build();
        }
        private void CloseHomeQuotas()
        {
            if(!homeQuota)return;
            homeQuota=_showSettings=harnessView=harnessQuotaView=false;Build();
        }
        private Grid SettingsHeader()
        {
            // A centered, non-interactive title and a separate destination button.
            // GoBack preserves the originating list, filter or journal.
            if(IsHarnessLivePreview && !AtHarnessQuotas){
                var exit=Icon("close",T("Закрыть","Close"),CloseWidget);
                exit.HorizontalAlignment=HorizontalAlignment.Left;
                var headingLive=new Grid();
                headingLive.Children.Add(Label(T("Харнессы  ·  Live","Harnesses  ·  Live"),15,Ink,true));
                ((FrameworkElement)headingLive.Children[0]).HorizontalAlignment=HorizontalAlignment.Center;
                headingLive.Children.Add(exit);
                return headingLive;
            }
            string to=AtHarnessQuotas?T("К харнессам","Harnesses"):
                AtHarnesses && harnessFromSettings?T("К настройкам","Settings"):
                streamView?T("К журналу","Relay log"):searching?T("К поиску","Search"):
                page==0?T("К истории","History"):page==2?T("К скрытым","Hidden"):T("На главную","Home");
            var button=ActionButton("",GoBack,Soft,T("Назад: ","Back to ")+to);
            button.Padding=new Thickness(4,0,7,0);
            button.HorizontalAlignment=HorizontalAlignment.Left;
            button.Content=narrowDisplay?(FrameworkElement)Glyph("back",Soft,17):
                Prefix(Glyph("back",Soft,17),Label(openToRight?T("Назад","Back"):to,13,Soft,true),6);
            AutomationProperties.SetAutomationId(button,"relay-settings-back");
            var title=Label(AtHarnessQuotas?T("Квоты","Quotas"):
                AtHarnesses?T("Харнессы","Harnesses"):T("Настройки","Settings"),15,Ink,true);
            title.IsHitTestVisible=false;title.TextAlignment=TextAlignment.Center;
            title.Margin=openToRight?new Thickness(0,0,44,0):new Thickness(38,0,0,0);
            AutomationProperties.SetAutomationId(title,"relay-settings-title");
            var heading=new Grid();
            heading.Children.Add(title);heading.Children.Add(button);
            return heading;
        }
        private void Header()
        {
            var controls=Stack(true);
            FrameworkElement heading;
            if(IsHome || homeQuota){
                allTab=TabButton(0);newsTab=TabButton(1);hiddenTab=TabButton(2);
                AutomationProperties.SetAutomationId(allTab,"relay-tab-history");
                AutomationProperties.SetAutomationId(newsTab,"relay-tab-new");
                quotasTab=ActionButton(T("Квоты","Quotas"),OpenHomeQuotas,homeQuota?Ink:Dim,T("Квоты","Quotas"),1);
                ((StateButton)quotasTab).UpdateActive(homeQuota);
                quotasTab.Background=homeQuota?BrushFromHex("#292A2F"):Clear;
                quotasTab.Padding=new Thickness(5,0,5,0);quotasTab.MinWidth=63;
                PaintQuotaTab();
                AutomationProperties.SetAutomationId(quotasTab,"relay-tab-quotas");
                clearButton=Icon("read",T("Отметить просмотренными","Mark all read"),Acknowledge);
                var tabs=ButtonGroup(newsTab,allTab,quotasTab,hiddenTab,clearButton);
                heading=sourceReturn && !homeQuota?Prefix(Icon("back",T("Назад к потоку Relay","Back to Relay stream"),ReturnToStream),tabs,2):(FrameworkElement)tabs;
                if(homeQuota){
                    SetTab(allTab,0,T("История","History"),historyCount);
                    SetTab(newsTab,1,T("Новые","New"),newsCount);
                    hiddenTab.Visibility=clearButton.Visibility=Visibility.Collapsed;
                } else {
                    controls.Children.Add(Icon("search",T("Поиск  Ctrl+F","Search  Ctrl+F"),SearchMode));
                    controls.Children.Add(SettingsButton());
                }
            } else if(nativeFocus!=null){
                var back=ActionButton("",GoBack,Soft,T("К истории","Back to history"));
                back.Content=Prefix(Glyph("back",Soft,17),Label(T("К списку","Back to list"),13,Ink,true),6);
                AutomationProperties.SetAutomationId(back,"relay-native-back");
                heading=back;
            } else if(_showSettings) {
                heading=SettingsHeader();
            } else if(streamView) {
                streamHome=Icon("home",T("На главный экран","Home screen"),ShowMainScreen);
                heading=Prefix(streamHome,Label(T("Журнал Relay","Relay log"),15,Ink,true),6);
                controls.Children.Add(SettingsButton());
            } else {
                string title=GetStr(focused,"client","");
                var titleText=Label(AtDetail?T("К сессиям","Sessions"):title,15,Ink,true);
                var previous=ActionButton("",GoBack,Ink,T("К сессиям","Sessions"));
                previous.Padding=new Thickness(4,0,8,0);
                previous.Content=Prefix(Glyph("back",Soft,17),titleText,8);
                AutomationProperties.SetAutomationId(previous,"relay-session-back");
                previous.HorizontalAlignment=HorizontalAlignment.Left;
                heading=previous;
                if(AtDetail && (GetStr(focused,"state","")!="ask" || GetDict(focused,"request")!=null)){
                    var launch=LinkButton(focused,Layer,Ink,true);
                    if(!openToRight)launch.Margin=new Thickness(0,0,8,0);
                    controls.Children.Add(launch);
                }
            }
            // The avatar is the pivot and remains fully visible in both directions.
            shell.Fading.Add(heading);shell.Fading.Add(panelScroll);
            foreach(UIElement button in controls.Children)shell.Fading.Add(button);
            headerAvatar=AvatarButton(true);
            if(openToRight)heading=Prefix(headerAvatar,heading,6);else controls.Children.Add(headerAvatar);
            headerRow=Line(heading,controls,45);
            DockPanel.SetDock(headerRow,opensUp?Dock.Bottom:Dock.Top);
            windowLayout.Children.Add(headerRow);
        }
        private Button LinkButton(Dictionary<string,object> item,Brush bg,Brush fg,bool withLogo=false)
        {
            var app=GetStr(item,"client","");
            var b=ActionButton("",delegate{JumpSession(item);},fg,T("Перейти в ","Switch to ")+app);
            var icon=withLogo?Logo(app,17):(FrameworkElement)Glyph("jump",fg,14);
            if(withLogo)AutomationProperties.SetAutomationId(b,"relay-session-open");
            b.Background=bg;b.Content=Prefix(icon,Label(T("В ","Go to ")+app,12,fg,true),withLogo?6:4);
            b.Height=27;return b;
        }
        private double PageStart()
        {
            return _isExpanded && windowLayout!=null && _win.IsVisible && Motion &&
                !moving && shell.Clip==null?shell.PageHeight:0;
        }
        private void Build(bool reveal=false)
        {
            CloseUpdateTip();updateDot=null;
            var previousHeight=PageStart();
            shell.EndPage();
            StopTransition();shell.Fading.Clear();
            generation++;if(armed!="")feedback="";
            if(!_showSettings)harnessView=false;
            if(!harnessView)harnessQuotaView=false;
            harnessHost=null;harnessData=null;harnessEvidence=null;harnessId=harnessKey=harnessReply=harnessRoute="";
            if(thoughtPopup!=null)thoughtPopup.IsOpen=false;
            thoughtPopup=null;thoughtInfo=null; relayFolds.Clear();
            relayAnchors.Clear(); answerHeaders.Clear(); chatOrigins.Clear(); transcriptHasReply=transcriptHasThoughts=false;
            armed="";held=false;bars=null;detail=null;search=null;searchRow=null;miniKey="";shell.Clip=null;timers.Clear();cachedTiles.Clear();tileVersions.Clear();livePreviews.Clear();
            var work=WorkArea();
            var available=PanelWorkArea(work);
            var anchor=EffectiveAnchor(work);
            openToRight=OpensToRight(available,anchor,PreferredWidth);
            opensUp=_isExpanded && OpensUp(available,anchor);
            narrowDisplay=available.Width<370;
            body=Stack(false);headerRow=null;panelScroll=null;windowLayout=null;
            if(_isExpanded) {
                windowLayout=new DockPanel{VerticalAlignment=opensUp?VerticalAlignment.Bottom:VerticalAlignment.Top};
                panelScroll=new ScrollViewer {Content=body, VerticalScrollBarVisibility=ScrollBarVisibility.Auto,
                    HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled, Focusable=false};
                panelScroll.Resources.Add(typeof(ScrollBar),ScrollStyle()); shell.Child=windowLayout;
            } else shell.Child=body;
            ApplyWindowBounds(WorkArea());
            HideModelQuotaHover();DismissQuota();
            if(!IsHome){cards=null;sessionScroll=null;meterLogo=null;queueBadge=null;queueCount=null;quotaBadge=null;quotaRows=null;quotaOptions=null;quotaHint=null;}
            if(_isExpanded){mini=null;miniAvatar=null;}
            headerAvatar=null;headerAvatarKey="";
            contextStrip=null;
            if(!AtDetail){chat=null;allowDecision=denyDecision=null;}
            // The avatar keeps the same pivot on all pages. Extra inset belongs to
            // the inner page, not to the movable edge of the window.
            shell.Padding=_isExpanded?new Thickness(11,1,11,opensUp?0:10):new Thickness(10,0,6,0);
            if(_isExpanded && !IsHome)panelScroll.Margin=_showSettings?
                new Thickness(3,opensUp?6:0,3,opensUp?8:4):new Thickness(3,1,3,0);
            shell.Width=Math.Min(_win.MaxWidth,_isExpanded?PreferredWidth:240);
            shell.CornerRadius=new CornerRadius(ShellRadius);
            shell.Background=IsHome || _showSettings || !_isExpanded?Black:Surface;Glow(false);
            if(!_isExpanded){archiveRows=null;archiveItems=null;archiveKey="";Compact();}
            else {
                Header();
                if(AtHarnesses) HarnessPanel();
                else if(_showSettings) SettingsPanel();
                else if(streamView)Dashboard();
                else if(nativeFocus!=null)NativeSessionPanel();
                else if(focused!=null)SessionDetail();
                else SessionPanel();
                windowLayout.Children.Add(panelScroll);
            }
            message=Label("",12,Mint,true);message.Height=21;
            if(_isExpanded)body.Children.Add(message);
            if(reveal)shell.PrimeOpening(headerAvatar,compactFrame,compactBadges==0);
            else if(previousHeight>0)shell.StartPage(previousHeight,opensUp);
            Refresh();
        }
        private void Compact()
        {
            mini=Stack(true);mini.Height=39;mini.Cursor=Cursors.Hand;
            body.Children.Add(mini);
        }
        private static readonly string[] CompactClients={"OpenCode","T3"};
        private Dictionary<string,int> ClientSignals(List<Dictionary<string,object>> sessions)
        {
            var signals=new Dictionary<string,int>();
            foreach(var item in sessions) {
                string client=GetStr(item,"client",""), state=GetStr(item,"state","");
                if(Array.IndexOf(CompactClients,client)<0 || (state!="ask" && hidden.Contains(Identity(item))))continue;
                int level=state=="ask"?3:state=="running"?2:Unread(item)?1:0;
                int pre;signals.TryGetValue(client,out pre);
                if(level>pre)signals[client]=level;
            }
            return signals;
        }
        private int AvatarSignal(Dictionary<string,int> signals,bool unavailable)
        {
            int high=0;foreach(int level in signals.Values)high=Math.Max(high,level);
            if(busy)high=Math.Max(high,2);
            return high==3 || high==1?high:unavailable?-1:high;
        }
        private Brush SignalColor(int value)
        {
            return value==3?Amber:value==2?Blue:value==1?Green:value<0?Coral:Soft;
        }
        private string SignalText(int value)
        {
            return value==3?T("Нужно решение","Needs input"):value==2?T("В работе","Working"):
                value==1?T("Есть непрочитанное","Unread activity"):value<0?T("Нет связи с MultiTool","MultiTool unavailable"):T("В ожидании","Idle");
        }
        // WPF's default ContextMenu draws a separate, light system image gutter.
        // Keep real MenuItems (keyboard, Escape, menu semantics); own only the paint.
        private ControlTemplate popupTemplate, popupItemTemplate;
        private ContextMenu RelayMenu()
        {
            if(popupTemplate==null){
                var border=new FrameworkElementFactory(typeof(Border),"RelayMenuSurface");
                border.SetValue(Border.BackgroundProperty,Tile);
                border.SetValue(Border.BorderBrushProperty,Edge);
                border.SetValue(Border.BorderThicknessProperty,new Thickness(1));
                border.SetValue(Border.CornerRadiusProperty,new CornerRadius(10));
                border.SetValue(Border.PaddingProperty,new Thickness(4));
                border.AppendChild(new FrameworkElementFactory(typeof(ItemsPresenter)));
                popupTemplate=new ControlTemplate(typeof(ContextMenu)){VisualTree=border};
            }
            return new ContextMenu{Template=popupTemplate,MinWidth=176,Background=Tile,Foreground=Ink,
                FontFamily=new FontFamily("Segoe UI"),FontSize=13,SnapsToDevicePixels=true,UseLayoutRounding=true,
                HasDropShadow=false};
        }
        private FrameworkElement MenuLabel(string icon,string caption)
        {
            return Prefix(Glyph(icon,Soft,16),Label(caption,13,Ink),9);
        }
        private MenuItem MenuCommand(string id,string icon,string caption,Action action)
        {
            if(popupItemTemplate==null){
                var border=new FrameworkElementFactory(typeof(Border),"RelayMenuItem");
                border.SetValue(Border.BackgroundProperty,Clear);
                border.SetValue(Border.CornerRadiusProperty,new CornerRadius(6));
                border.SetValue(Border.PaddingProperty,new Thickness(9,0,12,0));
                var content=new FrameworkElementFactory(typeof(ContentPresenter));
                content.SetValue(ContentPresenter.ContentSourceProperty,"Header");
                content.SetValue(FrameworkElement.VerticalAlignmentProperty,VerticalAlignment.Center);
                border.AppendChild(content);
                popupItemTemplate=new ControlTemplate(typeof(MenuItem)){VisualTree=border};
                var hot=new Trigger{Property=MenuItem.IsHighlightedProperty,Value=true};
                hot.Setters.Add(new Setter(Border.BackgroundProperty,Edge,"RelayMenuItem"));
                popupItemTemplate.Triggers.Add(hot);
            }
            var item=new MenuItem{Template=popupItemTemplate,Height=32,Cursor=Cursors.Hand,
                Header=MenuLabel(icon,caption)};
            AutomationProperties.SetAutomationId(item,id);
            AutomationProperties.SetName(item,caption);
            item.Click+=delegate{action();};
            return item;
        }
        private ContextMenu AvatarMenu(bool canHide)
        {
            var menu=RelayMenu();
            if(canHide)menu.Items.Add(MenuCommand("relay-hide-tray-menu","hide",
                T("Скрыть в трей","Hide in tray"),delegate{_win.Hide();}));
            menu.Items.Add(MenuCommand("relay-close-widget-menu","close",
                T("Закрыть виджет","Close widget"),CloseWidget));
            return menu;
        }
        private Button AvatarButton(bool expanded)
        {
            var button=ActionButton("",ToggleWidget,Soft);
            button.Tag=expanded?"avatar/collapse":"avatar/expand";
            button.Width=38;button.Height=37;button.Padding=new Thickness(0);
            button.FocusVisualStyle=null;
            button.Template=avatarTemplate??(avatarTemplate=CreateAvatarTemplate());
            System.Windows.Automation.AutomationProperties.SetAutomationId(button,expanded?"relay-collapse":"relay-expand");
            button.ContextMenu=AvatarMenu(!_demoMode && _trayIcon!=null);
            return button;
        }
        private ControlTemplate avatarTemplate;
        private ControlTemplate CreateAvatarTemplate()
        {
            var surface=new FrameworkElementFactory(typeof(Border));
            surface.Name="avatarSurface";surface.SetValue(Border.CornerRadiusProperty,new CornerRadius(10));
            surface.SetValue(Border.BackgroundProperty,Clear);
            var child=new FrameworkElementFactory(typeof(ContentPresenter));
            child.SetValue(FrameworkElement.HorizontalAlignmentProperty,HorizontalAlignment.Center);
            child.SetValue(FrameworkElement.VerticalAlignmentProperty,VerticalAlignment.Center);
            surface.AppendChild(child);
            var template=new ControlTemplate(typeof(Button)){VisualTree=surface};
            var hot=new Trigger{Property=UIElement.IsMouseOverProperty,Value=true};
            hot.Setters.Add(new Setter(Border.BackgroundProperty,BrushFromHex("#15FFFFFF"),"avatarSurface"));
            template.Triggers.Add(hot);
            var focus=new Trigger{Property=UIElement.IsKeyboardFocusedProperty,Value=true};
            focus.Setters.Add(new Setter(Border.BackgroundProperty,BrushFromHex("#27FFFFFF"),"avatarSurface"));
            template.Triggers.Add(focus);
            return template;
        }
        private FrameworkElement sharedAvatar;
        private Button avatarOwner;
        private string avatarLook="";
        private void PaintAvatar(Button button,int value,bool expanded)
        {
            if(expanded)ResetCompactEyeFrame();
            else compactEyeSignal=value;
            bool enabled=value>=0,attention=value==1 || value==3;
            var tint=!enabled?Dim:attention?Amber:Green;
            var title=(expanded?T("Свернуть · ","Collapse · "):T("Развернуть · ","Expand · "))+SignalText(value);
            AutomationProperties.SetHelpText(button,T("Потяни, чтобы передвинуть виджет","Drag to move the widget"));
            System.Windows.Automation.AutomationProperties.SetName(button,title);
            var look=companion+"|"+enabled+"|"+attention+"|"+Motion;
            if(avatarLook!=look || sharedAvatar==null){
                if(compactEyes!=null)compactEyes.ClearFrame();
                compactEyes=null;compactEyeOwner=null;
                avatarLook=look;
                sharedAvatar=companion?Beacon(enabled,attention):
                    (FrameworkElement)new Ellipse{Width=12,Height=12,Fill=tint};
            }
            if(avatarOwner!=button && avatarOwner!=null)avatarOwner.Content=null;
            avatarOwner=button;
            if(!ReferenceEquals(button.Content,sharedAvatar))button.Content=sharedAvatar;
        }
        private int transitionId,compactBadges=-1;
        private bool folding,finishAfterRelease,compactOnLeft;
        private Rect compactFrame;
        private void StopTransition()
        {
            ReleaseOpeningGuard();
            if(shell.Clip==null)return;
            transitionId++;folding=finishAfterRelease=false;
            shell.ReleaseOpening();
            shell.Clip=null;shell.Child.Clip=null;
            shell.BeginAnimation(FrameBorder.ProgressProperty,null);
            shell.ClearValue(FrameBorder.ProgressProperty);
            foreach(var item in shell.Fading){item.Opacity=1;item.IsHitTestVisible=true;}
            shell.InvalidateVisual();
        }
        private void FinishTransition()
        {
            if(folding && moving){finishAfterRelease=true;return;}
            bool collapse=folding;
            StopTransition();
            if(collapse)ShowCompact();
        }
        private void Transition(bool open)
        {
            if(shell.PageMask!=null){shell.EndPage();_win.UpdateLayout();}
            bool reversing=shell.Clip!=null;
            double start=reversing?shell.Progress:open?0:1;
            double end=open?1:0;
            int id=++transitionId;folding=!open;finishAfterRelease=false;
            if(!reversing){
                int badges=open?compactBadges:ClientSignals(GetList(board,"sessions")).Count;
                var center=AvatarOnFrame();
                // The active clients can change while expanded, or we can start expanded.
                var small=compactFrame;
                if(compactBadges!=badges || compactOnLeft!=openToRight){
                    double width=58+31*badges;
                    small=new Rect(openToRight?-30:28-width,-CompactAvatarTop,width,41);
                }
                small.Offset(center.X,center.Y);
                shell.Small=small;shell.Bare=badges==0;
                shell.Clip=new RectangleGeometry(small,ShellRadius,ShellRadius);
                shell.Child.Clip=new RectangleGeometry(small,ShellRadius-1,ShellRadius-1);
                foreach(var item in shell.Fading)item.IsHitTestVisible=false;
            }
            if(Math.Abs(end-start)<.001){FinishTransition();return;}
            // Reversals start exactly at the current frame, not at either endpoint.
            var duration=Math.Max(65,(open?235:185)*Math.Sqrt(Math.Abs(end-start)));
            var animation=new DoubleAnimation(start,end,TimeSpan.FromMilliseconds(duration)){
                EasingFunction=new QuadraticEase{EasingMode=EasingMode.EaseInOut}};
            animation.Completed+=delegate{if(id==transitionId && !_closing)FinishTransition();};
            shell.SetValue(FrameBorder.ProgressProperty,start);
            shell.BeginAnimation(FrameBorder.ProgressProperty,animation);
            shell.UpdateFrame();
        }
        private void ResetStreamView()
        {
            focused=null; streamView=true; searching=false; sourceReturn=false;
            page=1;filter="";savedOffset=0;
            opened=null;tab=0;section=1;chooseAnswer=follow=true;
            liveKey=readKey="";
        }
        private void ResetHomeView()
        {
            ResetStreamView();streamView=false;journalFromSettings=false;
            homeQuota=false;nativeFocus=null;
        }
        private void OpenRelayJournal(bool fromSettings)
        {
            ResetStreamView();journalFromSettings=fromSettings;_showSettings=false;Build();
        }
        private void OpenCompact()
        {
            if(!_demoMode)nextSync=0;
            SetExpanded(true);
        }
        private void CompactStatus(Dictionary<string,int> signals,int value)
        {
            var key=value+"|"+companion;
            foreach(var client in CompactClients){int level;if(signals.TryGetValue(client,out level))key+="|"+client+":"+level;}
            if(key!=miniKey){
                miniKey=key;mini.Children.Clear();
                shell.BorderBrush=signals.Count==0?Clear:Edge;
                shell.Background=signals.Count==0?Clear:Black;
                foreach(var client in CompactClients){
                    int level;if(!signals.TryGetValue(client,out level))continue;
                    var badge=new Grid {Width=29,Height=29,Margin=new Thickness(0,0,2,0),VerticalAlignment=VerticalAlignment.Center,
                        Tag="source/"+client};
                    System.Windows.Automation.AutomationProperties.SetName(badge,client+" · "+SignalText(level));
                    var image=Logo(client,22);image.HorizontalAlignment=HorizontalAlignment.Center;badge.Children.Add(image);
                    var mark=new Ellipse{Width=9,Height=9,Stroke=Black,StrokeThickness=1.4,Fill=SignalColor(level),
                        HorizontalAlignment=HorizontalAlignment.Right,VerticalAlignment=VerticalAlignment.Bottom,Margin=new Thickness(0,0,1,1)};
                    badge.Children.Add(mark);mini.Children.Add(badge);
                }
                miniAvatar=AvatarButton(false);PaintAvatar(miniAvatar,value,false);
                mini.Children.Insert(openToRight?0:mini.Children.Count,miniAvatar);
            }
            mini.Measure(new Size(double.PositiveInfinity,mini.Height));
            shell.Width=Math.Min(_win.MaxWidth,Math.Ceiling(mini.DesiredSize.Width)+20);
        }
        private const double SessionRail=8, SessionInset=4;
        private ControlTemplate sessionViewportTemplate;
        private ControlTemplate SessionViewportTemplate()
        {
            if(sessionViewportTemplate!=null)return sessionViewportTemplate;
            var layout=new FrameworkElementFactory(typeof(DockPanel));
            var scrollbar=new FrameworkElementFactory(typeof(ScrollBar),"PART_VerticalScrollBar");
            scrollbar.SetValue(DockPanel.DockProperty,Dock.Right);
            scrollbar.SetValue(FrameworkElement.WidthProperty,SessionRail);
            scrollbar.SetValue(FrameworkElement.MinWidthProperty,0.0);
            scrollbar.SetValue(FrameworkElement.MaxWidthProperty,SessionRail);
            scrollbar.SetValue(ScrollBar.OrientationProperty,Orientation.Vertical);
            scrollbar.SetValue(FrameworkElement.StyleProperty,ScrollStyle());
            scrollbar.SetValue(ScrollBar.MaximumProperty,new TemplateBindingExtension(ScrollViewer.ScrollableHeightProperty));
            scrollbar.SetValue(ScrollBar.ViewportSizeProperty,new TemplateBindingExtension(ScrollViewer.ViewportHeightProperty));
            scrollbar.SetValue(ScrollBar.ValueProperty,new TemplateBindingExtension(ScrollViewer.VerticalOffsetProperty));
            var view=new FrameworkElementFactory(typeof(ScrollContentPresenter),"PART_ScrollContentPresenter");
            view.SetValue(ContentPresenter.ContentProperty,new TemplateBindingExtension(ContentControl.ContentProperty));
            view.SetValue(ScrollContentPresenter.CanContentScrollProperty,false);
            view.SetValue(UIElement.ClipToBoundsProperty,true);
            // Frame the viewport, not the long inner stack: the outline and rounded
            // corners stay in place while the first and last rows scroll past them.
            var frame=new FrameworkElementFactory(typeof(Border),"SessionFrame");
            frame.AppendChild(view);layout.AppendChild(scrollbar);layout.AppendChild(frame);
            var template=new ControlTemplate(typeof(ScrollViewer)){VisualTree=layout};
            var history=new Trigger{Property=FrameworkElement.TagProperty,Value="archive"};
            history.Setters.Add(new Setter(FrameworkElement.MarginProperty,new Thickness(SessionInset,8,SessionInset,0),"SessionFrame"));
            history.Setters.Add(new Setter(Border.CornerRadiusProperty,new CornerRadius(12),"SessionFrame"));
            history.Setters.Add(new Setter(Border.BackgroundProperty,BrushFromHex("#141518"),"SessionFrame"));
            history.Setters.Add(new Setter(Border.BorderBrushProperty,BrushFromHex("#303237"),"SessionFrame"));
            history.Setters.Add(new Setter(Border.BorderThicknessProperty,new Thickness(1),"SessionFrame"));
            history.Setters.Add(new Setter(Border.PaddingProperty,new Thickness(3,7,5,7),"SessionFrame"));
            template.Triggers.Add(history);
            return sessionViewportTemplate=template;
        }
        private DockPanel searchRow;
        private DockPanel SearchRow()
        {
            search=Field(34);search.TextWrapping=TextWrapping.NoWrap;search.Text=filter;
            System.Windows.Automation.AutomationProperties.SetName(search,T("Поиск по задаче, проекту или модели","Search tasks, projects or models"));
            search.VerticalScrollBarVisibility=ScrollBarVisibility.Hidden;
            var hint=Label(T("Поиск по задаче, проекту или модели","Search tasks, projects or models"),13,Quiet);
            hint.Margin=new Thickness(9,0,0,0);hint.IsHitTestVisible=false;hint.Visibility=Visible(filter=="");
            var input=new Grid();input.Children.Add(search);input.Children.Add(hint);
            var field=search;
            field.TextChanged+=delegate{
                if(field!=search || !IsHome)return;
                shell.StartPage(PageStart(),opensUp);
                filter=field.Text;hint.Visibility=Visible(filter=="");
                savedOffset=0;DrawCards(true);sessionScroll.ScrollToTop();
            };
            search.KeyDown+=delegate(object sender,KeyEventArgs e){if(e.Key==Key.Enter && firstHit!=null){e.Handled=true;if(IsNativeRow(firstHit))OpenNativeSession(firstHit);else Inspect(firstHit);}};
            return Line(input,Icon("close",T("Закрыть поиск","Close search"),SearchMode),42);
        }
        private void SessionPanel()
        {
            searchRow=searching?SearchRow():null;
            if(searching && !opensUp)body.Children.Add(searchRow);
            cards=Stack(false);
            sessionScroll=new ScrollViewer{Content=cards,MaxHeight=Fit(449,172),VerticalScrollBarVisibility=ScrollBarVisibility.Visible,
                HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled,Margin=new Thickness(0,0,-SessionRail,7),
                Template=SessionViewportTemplate()};
            body.Children.Add(sessionScroll);
            if(searching && opensUp)body.Children.Add(searchRow);
            sessionState=Label("",12,Ink,true);
            meterLogo=Stack(true);
            quotaBadge=QuotaBadge();
            queueCount=Label("",12,Dim,true);queueCount.MinWidth=10;
            var queueIcon=Glyph("queue",Dim,16);
            queueTitle=Label(T("Очередь","Queue"),11,Dim);
            queueTitle.Margin=new Thickness(4,0,0,0);
            queueCount.Margin=new Thickness(4,0,0,0);
            queueTitle.Visibility=Visible(!narrowDisplay);
            queueBadge=Stack(true,queueIcon,queueTitle,queueCount);
            queueBadge.VerticalAlignment=VerticalAlignment.Center;
            queueBadge.Margin=new Thickness(0,0,9,0);
            var line=Line(Prefix(meterLogo,sessionState,8),Stack(true,queueBadge,quotaBadge),35);
            var foot=Box(line,BrushFromHex("#151619"),12,new Thickness(10,4,9,4));
            foot.Margin=new Thickness(SessionInset,0,SessionInset,0);body.Children.Add(foot);
            cardKey="";footKey="";DrawCards();
            var scroll=sessionScroll;scroll.ScrollToVerticalOffset(savedOffset);
            scroll.ScrollChanged+=delegate{
                if(scroll!=sessionScroll || !IsHome || !scroll.IsLoaded)return;
                savedOffset=scroll.VerticalOffset;
                if(archiveRows!=null && cards.IsAncestorOf(archiveRows)){
                    // Results can follow a title, approval or running session.
                    double top=archiveRows.TranslatePoint(new Point(),cards).Y;
                    PopulateArchive(Math.Max(0,savedOffset-top),scroll.ViewportHeight);
                }
            };
            if(watch.ElapsedMilliseconds>=nextSync)Sync();
        }
        private string footKey="";
        private Button quotaBadge;
        private Popup quotaPopup;
        private Canvas modelQuotaHover;
        private Border modelQuotaCard;
        private TextBlock modelQuotaValue;
        private Button modelHoverTarget;
        private DispatcherTimer modelHoverTimer;
        private void StartModelQuotaHover(Button target)
        {
            if(target!=quotaBadge || !IsHome || quotaPopup!=null)return;
            modelHoverTarget=target;
            if(modelHoverTimer==null){
                modelHoverTimer=new DispatcherTimer(DispatcherPriority.Background){Interval=TimeSpan.FromMilliseconds(265)};
                modelHoverTimer.Tick+=delegate{
                    modelHoverTimer.Stop();
                    if(modelHoverTarget!=null && modelHoverTarget.IsMouseOver)ShowModelQuotaHover();
                    else HideModelQuotaHover();
                };
            }
            modelHoverTimer.Start();
        }
        private void HideModelQuotaHover()
        {
            if(modelHoverTimer!=null)modelHoverTimer.Stop();
            modelHoverTarget=null;
            if(modelQuotaHover!=null)modelQuotaHover.Visibility=Visibility.Collapsed;
        }
        private void ShowModelQuotaHover()
        {
            if(_win==null || !_win.IsVisible || !IsHome || quotaBadge==null || modelHoverTarget!=quotaBadge ||
                quotaPopup!=null || moving || folding || shell.Clip!=null || !quotaBadge.IsArrangeValid)return;
            if(modelQuotaHover==null){
                modelQuotaValue=Label("",12,Ink,true);
                modelQuotaCard=Box(modelQuotaValue,BrushFromHex("#222329"),9,new Thickness(9,6,9,6));
                modelQuotaCard.BorderBrush=BrushFromHex("#373942");modelQuotaCard.BorderThickness=new Thickness(1);
                AutomationProperties.SetAutomationId(modelQuotaCard,"relay-model-quota-hover");
                modelQuotaHover=new Canvas{IsHitTestVisible=false,ClipToBounds=true};
                modelQuotaHover.Children.Add(modelQuotaCard);
                // Canvas never sizes the layered HWND or participates in shell transitions.
                Panel.SetZIndex(modelQuotaHover,50);frameHost.Children.Add(modelQuotaHover);
            }
            var frame=shell.TranslatePoint(new Point(),frameHost);
            var badge=quotaBadge.TranslatePoint(new Point(quotaBadge.ActualWidth,0),frameHost);
            modelQuotaValue.Text=QuotaModel(primaryQuota)+"  ·  "+
                MeasuredQuotaText(WindowQuota(windowQuotas,primaryQuota,NowMs),true);
            modelQuotaCard.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
            Canvas.SetLeft(modelQuotaCard,Math.Max(frame.X+5,badge.X-modelQuotaCard.DesiredSize.Width));
            Canvas.SetTop(modelQuotaCard,Math.Max(frame.Y+5,badge.Y-modelQuotaCard.DesiredSize.Height-5));
            modelQuotaHover.Visibility=Visibility.Visible;
        }

        private StackPanel quotaRows;
        private string quotaKey="";
        private Dictionary<string,object> windowQuotas;
        private bool quotaReading;
        private long nextQuotaRead;
        private const string Quota41="deepseek-v4.1-flash",Quota4="deepseek-v4-flash";
        private string primaryQuota=Quota41;
        private StateButton[] quotaOptions;
        private TextBlock quotaHint;
        private int quotaCursor=-1;
        private FrameworkElement MultiToolFooterLogo()
        {
            if(multiToolFooterMark==null)return Logo("multitool",25);
            var icon=new Image{Source=multiToolFooterMark,Width=21,Height=12,Stretch=Stretch.Uniform,
                HorizontalAlignment=HorizontalAlignment.Center,VerticalAlignment=VerticalAlignment.Center,SnapsToDevicePixels=true};
            RenderOptions.SetBitmapScalingMode(icon,BitmapScalingMode.HighQuality);
            var plate=Box(icon,Black,7,new Thickness(0));plate.Width=25;plate.Height=25;
            plate.VerticalAlignment=VerticalAlignment.Center;
            AutomationProperties.SetName(plate,"MultiTool");
            return plate;
        }
        private static double? QuotaValue(object raw)
        {
            // RangeValue is numeric; ValuePattern may use a localized decimal separator.
            if(raw==null)return null;
            string text=Convert.ToString(raw,CultureInfo.InvariantCulture);
            double value;
            return double.TryParse(text.Replace(',', '.'),NumberStyles.Float,CultureInfo.InvariantCulture,out value)
                && !Double.IsNaN(value) && !Double.IsInfinity(value) && value>=0 && value<=100?(double?)value:null;
        }
        private static double? Percent(Dictionary<string,object> row)
        {
            object raw;
            return row!=null && row.TryGetValue("remaining_pct",out raw)?QuotaValue(raw):null;
        }
        private static string QuotaLabel(string id){return id==Quota4?"V4":"V4.1";}
        private static string QuotaModel(string id){return "DeepSeek "+QuotaLabel(id)+" Flash";}
        private Brush QuotaColor(double? pct)
        {
            return !pct.HasValue?Dim:pct.Value<=10?Rose:pct.Value<=25?Amber:Mint;
        }
        private string QuotaText(double? pct)
        {
            return pct.HasValue?Math.Round(pct.Value,MidpointRounding.AwayFromZero).ToString(CultureInfo.InvariantCulture)+"%":"—";
        }
        private string MeasuredQuotaText(double? pct,bool words=false)
        {
            if(!pct.HasValue)return words?T("Нет данных","No data"):"—";
            return pct>0 && pct<1?"<1%":pct>99 && pct<100?">99%":QuotaText(pct);
        }
        private FrameworkElement BrandedQuotaRing(string id,double? pct)
        {
            var icon=new Grid{Width=26,Height=26,VerticalAlignment=VerticalAlignment.Center,IsHitTestVisible=false};
            var track=new Ellipse{Width=22,Height=22,Stroke=Dim,StrokeThickness=1.35,Opacity=.27};
            icon.Children.Add(track);
            if(pct.HasValue){
                var tint=QuotaColor(pct);
                if(pct==100 || pct==0){track.Stroke=tint;track.Opacity=pct==0?.60:1;}
                else{
                    const double r=11,center=13;
                    var angle=pct.Value*Math.PI*2/100;
                    var figure=new PathFigure{StartPoint=new Point(center,center-r),IsFilled=false};
                    figure.Segments.Add(new ArcSegment(new Point(center+r*Math.Sin(angle),center-r*Math.Cos(angle)),
                        new Size(r,r),0,pct>50,SweepDirection.Clockwise,true));
                    var geometry=new PathGeometry();geometry.Figures.Add(figure);geometry.Freeze();
                    icon.Children.Add(new System.Windows.Shapes.Path{Data=geometry,Stroke=tint,StrokeThickness=1.55,
                        StrokeStartLineCap=PenLineCap.Round,StrokeEndLineCap=PenLineCap.Round});
                }
            }
            var logo=Logo(id,14);logo.HorizontalAlignment=HorizontalAlignment.Center;
            icon.Children.Add(logo);
            AutomationProperties.SetItemStatus(icon,MeasuredQuotaText(pct,true));
            return icon;
        }
        private Dictionary<string,object> WindowQuotaSample(Dictionary<string,object> data,string id,long now)
        {
            var matches=GetList(data,"items").FindAll(x=>GetStr(x,"id","")==id);
            if(matches.Count!=1)return null;
            long at=Stamp(matches[0],"observed_ms");
            if(at<=0)at=Stamp(data,"observed_ms");
            if(at<=0 || at<now-4000 || at>now+1000)return null;
            var pct=Percent(matches[0]);
            return !pct.HasValue?null:new Dictionary<string,object>{{"id",id},{"remaining_pct",pct.Value},{"observed_ms",at}};
        }
        private double? WindowQuota(Dictionary<string,object> data,string id,long now)
        {
            return Percent(WindowQuotaSample(data,id,now));
        }
        private Dictionary<string,object> MergeWindowQuotas(Dictionary<string,object> previous,
            Dictionary<string,object> current,long now)
        {
            var valid=new List<Dictionary<string,object>>();
            foreach(var id in new[]{Quota41,Quota4}){
                var before=WindowQuotaSample(previous,id,now);
                var after=WindowQuotaSample(current,id,now);
                var sample=after!=null && Stamp(after,"observed_ms")>=Stamp(before,"observed_ms")?after:before;
                if(sample!=null)valid.Add(sample);
            }
            return valid.Count==0?null:new Dictionary<string,object>{{"items",valid.ToArray()}};
        }

        private FrameworkElement QuotaRing(double? pct,double size)
        {
            const double line=2;double r=size/2-2.5, center=size/2;
            var canvas=new Canvas{Width=size,Height=size,VerticalAlignment=VerticalAlignment.Center,IsHitTestVisible=false};
            var circle=new Ellipse{Width=2*r,Height=2*r,Stroke=Edge,StrokeThickness=line};
            Canvas.SetLeft(circle,center-r);Canvas.SetTop(circle,center-r);
            canvas.Children.Add(circle);
            if(!pct.HasValue || pct.Value<=0)return canvas;
            Brush tint=QuotaColor(pct);
            if(pct.Value>=100){circle.Stroke=tint;return canvas;}
            var path=new PathFigure{StartPoint=new Point(center,center-r)};
            double angle=pct.Value*Math.PI*2/100;
            path.Segments.Add(new ArcSegment(new Point(center+r*Math.Sin(angle),center-r*Math.Cos(angle)),
                new Size(r,r),0,pct.Value>50,SweepDirection.Clockwise,true));
            var data=new PathGeometry();data.Figures.Add(path);
            canvas.Children.Add(new System.Windows.Shapes.Path{Data=data,Stroke=tint,StrokeThickness=line,
                StrokeStartLineCap=PenLineCap.Round,StrokeEndLineCap=PenLineCap.Round});
            return canvas;
        }
        // Explicit details only. A capturing popup would close on mouse-down
        // over the anchor and immediately re-open on the button's mouse-up.
        private bool DismissQuota(DependencyObject except=null)
        {
            if(quotaPopup==null)return false;
            for(var p=except;p!=null;p=ParentOf(p))
                if(p==quotaPopup.PlacementTarget || p==quotaPopup.Child)return false;
            var popup=quotaPopup;quotaPopup=null;quotaCursor=-1;popup.IsOpen=false;
            return true;
        }
        private void ChooseQuota(string id)
        {
            DismissQuota();
            if(primaryQuota!=id){
                primaryQuota=id;
                SavePrefs();
            }
            DrawQuotas(snap);
        }
        private Button QuotaBadge()
        {
            var title=Label(T("Остаток лимита MultiTool","MultiTool quota remaining"),13,Ink,true);
            title.Margin=new Thickness(5,0,5,5);
            quotaRows=Stack(false,title);
            quotaRows.MinWidth=215;quotaRows.MaxWidth=245;
            quotaOptions=new StateButton[2];
            for(int i=0;i<quotaOptions.Length;i++){
                string id=i==0?Quota41:Quota4;
                var option=(StateButton)ActionButton("",delegate{ChooseQuota(id);},Ink,QuotaModel(id),3);
                // Keep focus on the anchor across the popup's non-activating HWND.
                // A mouse press must not fire LostKeyboardFocus before the click.
                option.Focusable=false;option.IsTabStop=false;
                option.Template=rowStyle??(rowStyle=CreateButtonTemplate(8,false));
                option.HorizontalContentAlignment=HorizontalAlignment.Stretch;
                option.Padding=new Thickness(6,0,6,0);option.Height=32;
                AutomationProperties.SetAutomationId(option,"relay-quota-"+id);
                AutomationProperties.SetHelpText(option,T("Показывать этот лимит на панели","Show this quota on the bar"));
                quotaOptions[i]=option;quotaRows.Children.Add(option);
            }
            quotaHint=Paragraph(T("Откройте «Лимиты и рефералка» в MultiTool, чтобы обновить значения.",
                "Open Limits in MultiTool to refresh the values."),12,Soft);
            quotaHint.Margin=new Thickness(5,5,5,0);quotaRows.Children.Add(quotaHint);
            var card=Box(quotaRows,Paper,12,new Thickness(7,8,7,7));
            card.BorderBrush=Edge;card.BorderThickness=new Thickness(1);
            card.SnapsToDevicePixels=true;card.UseLayoutRounding=true;
            var pop=new Popup{Child=card,Placement=PlacementMode.Top,VerticalOffset=-5,
                AllowsTransparency=true,StaysOpen=true,Focusable=false};
            var b=ActionButton("",delegate{
                HideModelQuotaHover();
                if(!DismissQuota()){DrawQuotas(snap);quotaPopup=pop;pop.IsOpen=true;}
            },Soft,T("Лимиты MultiTool","MultiTool limits"));
            pop.PlacementTarget=b;
            b.MinWidth=38;
            AutomationProperties.SetAutomationId(b,"relay-quota-model");
            b.MouseEnter+=delegate{StartModelQuotaHover(b);};
            b.MouseLeave+=delegate{HideModelQuotaHover();};
            b.Unloaded+=delegate{if(quotaBadge==b || modelHoverTarget==b)HideModelQuotaHover();};
            b.PreviewMouseDown+=delegate{HideModelQuotaHover();};
            b.LostKeyboardFocus+=delegate{if(quotaPopup==pop)DismissQuota();};
            b.PreviewKeyDown+=delegate(object sender,KeyEventArgs e){
                if(e.Key==Key.Down || e.Key==Key.Up){
                    HideModelQuotaHover();
                    int current=primaryQuota==Quota41?0:1;
                    quotaCursor=pop.IsOpen?1-(quotaCursor<0?current:quotaCursor):current;
                    DrawQuotas(snap);quotaPopup=pop;pop.IsOpen=true;e.Handled=true;
                } else if(pop.IsOpen && (e.Key==Key.Enter || e.Key==Key.Space)){
                    if(quotaCursor<0)DismissQuota();else ChooseQuota(quotaCursor==0?Quota41:Quota4);
                    e.Handled=true;
                }
            };
            b.Padding=new Thickness(5,0,4,0);
            AutomationProperties.SetHelpText(b,T("Выбрать лимит DeepSeek на панели: ↑/↓, Enter","Choose the DeepSeek quota on the bar: ↑/↓, Enter"));
            quotaKey="";
            return b;
        }
        private static string NativeQuotaId(string name)
        {
            switch((name??"").Trim().ToLowerInvariant()){
             case "deepseek flash 4.1":case "deepseek v4.1 flash":return Quota41;
             case "deepseek flash 4":case "deepseek v4 flash":return Quota4;
             default:return "";
            }
        }
        private static Dictionary<string,object> ReadWindowQuotas()
        {
            var rows=new List<Dictionary<string,object>>();
            // Use the Windows accessibility values of the app's visible quota dialog only.
            // No keys, chat content, network requests, or automatic interaction with the app.
            foreach(var process in Process.GetProcessesByName("MultiTool")){
                using(process){
                    try{
                        if(process.MainWindowHandle==IntPtr.Zero)continue;
                        var app=AutomationElement.FromHandle(process.MainWindowHandle);
                        if(app==null || app.Current.IsOffscreen)continue;
                        var scope=new OrCondition(
                            new PropertyCondition(AutomationElement.NameProperty,"Дневные лимиты"),
                            new PropertyCondition(AutomationElement.NameProperty,"Daily limits"));
                        var dialogs=app.FindAll(TreeScope.Descendants,new AndCondition(scope,
                            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Window)));
                        foreach(AutomationElement dialog in dialogs){
                            if(dialog.Current.IsOffscreen)continue;
                            var bars=dialog.FindAll(TreeScope.Descendants,
                                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.ProgressBar));
                            foreach(AutomationElement bar in bars){
                                if(bar.Current.IsOffscreen)continue;
                                var id=NativeQuotaId(bar.Current.Name);
                                if(id=="" || rows.Exists(x=>GetStr(x,"id","")==id))continue;
                                object raw;double pct;
                                if(bar.TryGetCurrentPattern(RangeValuePattern.Pattern,out raw)){
                                    var range=((RangeValuePattern)raw).Current;
                                    if(range.Maximum!=100 || range.Minimum!=0)continue;
                                    pct=range.Value;
                                } else if(bar.TryGetCurrentPattern(ValuePattern.Pattern,out raw)){
                                    var parsed=QuotaValue(((ValuePattern)raw).Current.Value);
                                    if(!parsed.HasValue)continue;
                                    pct=parsed.Value;
                                } else continue;
                                if(Double.IsNaN(pct) || Double.IsInfinity(pct) || pct<0 || pct>100)continue;
                                rows.Add(new Dictionary<string,object>{{"id",id},{"remaining_pct",pct}});
                            }
                        }
                    }catch(ElementNotAvailableException){}catch(InvalidOperationException){}catch(System.Runtime.InteropServices.COMException){}
                }
            }
            return rows.Count==0?null:new Dictionary<string,object>{{"observed_ms",NowMs},{"items",rows.ToArray()}};
        }
        private void ReadQuotasIfDue()
        {
            if(_demoMode || !_win.IsVisible || (!IsHome && !homeQuota) || quotaReading || watch.ElapsedMilliseconds<nextQuotaRead)return;
            quotaReading=true;
            ThreadPool.QueueUserWorkItem(delegate{
                Dictionary<string,object> data=null;
                try{data=ReadWindowQuotas();}catch{}
                if(_closing)return;
                _win.Dispatcher.BeginInvoke(new Action(delegate{
                    quotaReading=false;nextQuotaRead=watch.ElapsedMilliseconds+1000;
                    windowQuotas=MergeWindowQuotas(windowQuotas,data,NowMs);
                    if(IsHome && _win.IsVisible)DrawQuotas(snap);
                    else if(homeQuota && MultiToolQuotaKey()!=multiToolQuotaKey)DrawHarnessQuotas();
                }));
            });
        }
        private void DrawQuotas(Dictionary<string,object> snapshot)
        {
            if(quotaBadge==null || quotaRows==null)return;
            var now=NowMs;
            double? v41=WindowQuota(windowQuotas,Quota41,now),v4=WindowQuota(windowQuotas,Quota4,now);
            string key=primaryQuota+"|"+quotaCursor+"|"+v41+"|"+v4;
            if(quotaKey==key)return;
            quotaKey=key;
            double? pct=primaryQuota==Quota4?v4:v41;
            quotaBadge.Content=BrandedQuotaRing(primaryQuota,pct);
            AutomationProperties.SetName(quotaBadge,QuotaModel(primaryQuota)+" · "+MeasuredQuotaText(pct)+" · "+T("Лимиты MultiTool","MultiTool limits"));
            if(modelQuotaHover!=null && modelQuotaHover.Visibility==Visibility.Visible)ShowModelQuotaHover();
            // Refresh content in place: keep both hit targets stable during a
            // native polling tick between mouse-down and mouse-up.
            for(int i=0;i<quotaOptions.Length;i++){
                var option=quotaOptions[i];
                string id=i==0?Quota41:Quota4;
                double? value=i==0?v41:v4;
                bool active=id==primaryQuota;
                option.UpdateActive(active);
                option.Background=(quotaCursor<0?active:i==quotaCursor)?Layer:Clear;
                var tick=Glyph("ok",Mint,16);tick.Margin=new Thickness(7,0,0,0);tick.Visibility=Visible(active);
                var name=Stack(true,Label(QuotaLabel(id),13,active?Ink:Soft,active),tick);
                var percent=Label(MeasuredQuotaText(value),12,QuotaColor(value),true);
                percent.Margin=new Thickness(0,0,5,0);
                option.Content=Line(Prefix(Logo(id,16),name,7),Stack(true,percent,QuotaRing(value,17)),28);
                AutomationProperties.SetName(option,QuotaModel(id)+" · "+MeasuredQuotaText(value));
                AutomationProperties.SetItemStatus(option,active?T("На панели","On bar"):"");
            }
            quotaHint.Visibility=Visible(!v41.HasValue && !v4.HasValue);
        }
        private void Footer(string state,Brush tint,string name,string timer,int queued)
        {
            if(footKey!="multitool") {
                footKey="multitool";meterLogo.Children.Clear();meterLogo.Children.Add(MultiToolFooterLogo());
            }
            if(sessionState.Text!="MultiTool   ·   "+state || sessionState.Inlines.Count!=2 ||
                !Object.ReferenceEquals(sessionState.Inlines.LastInline.Foreground,tint)){
                sessionState.Inlines.Clear();
                sessionState.Inlines.Add(new Run("MultiTool"){Foreground=Brushes.White});
                sessionState.Inlines.Add(new Run("   ·   "+state){Foreground=tint});
            }
            // Keep the model and ring intact even with a long localized status.
            queueTitle.Visibility=Visible(!narrowDisplay && state.Length<=6);
            DrawQuotas(snap);ReadQuotasIfDue();
            bool unknown=connectionLost || snap==null;
            queueCount.Text=unknown?"—":queued.ToString(CultureInfo.InvariantCulture);
            queueCount.Foreground=!unknown && queued>0?Amber:Dim;
            string hint=unknown?T("Очередь недоступна","Queue unavailable"):T("В очереди: ","Queued: ")+queueCount.Text;
            AutomationProperties.SetHelpText(queueBadge,hint);
            AutomationProperties.SetName(queueCount,hint);
        }



        private readonly HashSet<string> previousRequests=new HashSet<string>();
        private Dictionary<string,object> firstHit;
        private string ModelName(Dictionary<string,object> item)
        {
            string variant=GetStr(item,"variant","");
            string title=ShortModel(GetStr(item,"model",""));
            return (title=="Model"?T("Модель не указана","Unknown model"):title)+(variant==""?"":" · "+variant);
        }
        private string Duration(long ms)
        {
            long sec=Math.Max(0,ms/1000);
            return sec>=3600?(sec/3600)+":"+(sec%3600/60).ToString("00")+":"+(sec%60).ToString("00"):
                (sec/60)+":"+(sec%60).ToString("00");
        }
        private void UpdateTimers()
        {
            foreach(var pair in timers)pair.Key.Text=Duration(NowMs-pair.Value);
        }
        private void SetTab(Button b,int index,string label,int count)
        {
            string key=label+" "+count+" "+page+" "+homeQuota;
            if(key.Equals(b.Tag))return;
            b.Tag=key;
            bool selected=!homeQuota && page==index;
            ((StateButton)b).UpdateActive(selected);
            b.Background=selected?BrushFromHex("#292A2F"):Clear;
            b.Foreground=selected?Ink:Dim;
            if(index==2)b.Content=Prefix(Glyph("hide",page==2?Ink:Dim,15),Label(count.ToString(),12,Dim,true),4);
            else {
                var mark=Glyph(index==1?"inbox":"history",b.Foreground,17);mark.IsHitTestVisible=false;
                b.Content=Prefix(mark,Label(count.ToString(CultureInfo.InvariantCulture),11,index==1 && count>0?Amber:b.Foreground,true),4);
                b.MinWidth=43;
            }
            b.Padding=new Thickness(5,0,5,0);
            System.Windows.Automation.AutomationProperties.SetName(b,label+" "+count);
        }
        private Button ControlOn(string symbol,string name,Brush tint,Action click)
        {
            var b=Icon(symbol,name,click);b.Content=Glyph(symbol,tint,16);b.Width=25;b.Height=24;return b;
        }
        private Grid Clickable(Dictionary<string,object> item,FrameworkElement content,Brush color,string label)
        {
            var button=ActionButton("",delegate{Inspect(item);},Ink,label+" "+TitleOf(item));
            button.Template=cardStyle ?? (cardStyle=CreateButtonTemplate(16,false));
            button.Height=double.NaN;button.Padding=new Thickness(0);button.Tag=Identity(item);
            button.VerticalAlignment=VerticalAlignment.Stretch;
            var card=Box(content,color,16,new Thickness(14,11,14,11));
            card.BorderThickness=new Thickness(1);card.BorderBrush=color==Tile?Edge:Clear;
            card.IsHitTestVisible=false;
            var g=new Grid{Cursor=Cursors.Hand};g.Children.Add(card);g.Children.Add(button);
            return g;
        }
        private void FloatAction(Grid g,Button b,int right,int top)
        {
            b.HorizontalAlignment=HorizontalAlignment.Right;b.VerticalAlignment=VerticalAlignment.Top;
            b.Margin=new Thickness(0,top,right,0);g.Children.Add(b);
        }
        private Grid ReviewCard(Dictionary<string,object> item)
        {
            string source=GetStr(item,"client",""),kind=GetStr(item,"kind","");
            bool question=kind=="question"||kind=="user-input";
            Brush bg=question?Violet:Amber;
            var req=GetDict(item,"request");
            var res=req!=null && req.ContainsKey("resources")?req["resources"] as IList:null;
            var label=Label(TitleOf(item),16,Black,true);
            var info=Label(Project(item)+"   /   "+ModelName(item),12,BrushFromHex("#30200F"),true);
            var cap=Box(Label(T("Нужен ответ","Needs input"),12,Black,true),BrushFromHex("#18000000"),14,new Thickness(10,4,10,4));
            cap.VerticalAlignment=VerticalAlignment.Center;cap.Margin=new Thickness(6,0,0,0);
            var head=Line(Prefix(Logo(source,24),Stack(false,label,info),9),cap,40);
            var panel=Stack(false,head);
            if(res!=null && res.Count>0) {
                var cmd=Label(Convert.ToString(res[0]).Replace("\r"," ").Replace("\n"," ")+(res.Count>1?"  +"+(res.Count-1):""),13,Ink);
                cmd.FontFamily=Mono;
                var strip=Box(Prefix(Glyph("terminal",bg,16),cmd,8),BrushFromHex("#251E14"),9,new Thickness(10,7,10,7));
                strip.Margin=new Thickness(0,8,0,6);panel.Children.Add(strip);
            } else {
                var hint=Label(ActionName(item)+"  ·  "+(req==null?T("Ответьте в ","Respond in ")+source:T("Откройте подробности","View details")),13,Black,true);
                hint.Height=41;panel.Children.Add(hint);
            }
            var bar=Line(Label("",12,Black),Label(Age(Stamp(item)),12,Black),31);
            panel.Children.Add(bar);
            var root=Clickable(item,panel,bg,ActionName(item));
            var inspect=Primary(T("Проверить","Review"),delegate{Inspect(item);});
            inspect.Content=Prefix(Glyph("next",Ink,14),Label(T("Проверить","Review"),12,Ink,true),5);
            inspect.Background=Black;inspect.Height=27;
            var link=LinkButton(item,BrushFromHex("#18000000"),Black);
            link.Margin=new Thickness(7,0,0,0);
            var buttons=Stack(true,inspect,link);
            if(req==null) {
                buttons.Children.Remove(inspect);link.Margin=new Thickness(0);
                link.Content=Prefix(Glyph("jump",Ink,14),Label(T("Открыть ","Go to ")+source,12,Ink,true),5);
                link.Background=Black;
            }
            buttons.HorizontalAlignment=HorizontalAlignment.Left;buttons.VerticalAlignment=VerticalAlignment.Bottom;
            buttons.Margin=new Thickness(14,0,0,14);root.Children.Add(buttons);
            return root;
        }
        private Grid TileFor(Dictionary<string,object> item,HashSet<string> used)
        {
            string id=Identity(item), state=GetStr(item,"state","");
            used.Add(id);
            string version=state+"|"+TitleOf(item)+"|"+Unread(item)+"|"+Project(item)+"|"+ModelName(item)+"|"+
                (state=="running"?Stamp(item,"started"):Stamp(item))+"|"+Age(Stamp(item))+"|"+GetStr(item,"files","");
            Grid tile;
            if(cachedTiles.TryGetValue(id,out tile) && tileVersions[id]==version) {
                var parent=tile.Parent as Panel;
                if(parent!=null)parent.Children.Remove(tile);
                var frame=tile.Parent as Border;
                if(frame!=null)frame.Child=null;
                return tile;
            }
            livePreviews.Remove(id);
            tileVersions[id]=version;
            tile=StatusCard(item);cachedTiles[id]=tile;
            return tile;
        }
        private string Preview(Dictionary<string,object> item)
        {
            string text=GetStr(item,"preview",""),state=GetStr(item,"state","");
            if(text=="")text=GetStr(item,"branch","");
            if(text!="")return text;
            return state=="running"?T("Обработка запроса…","Processing request…"):state=="failed"?
                T("Открыть подробности","View details"):T("Открыть результат","View result");
        }
        private Grid StatusCard(Dictionary<string,object> item)
        {
            string state=GetStr(item,"state",""),source=GetStr(item,"client",""),modelId=GetStr(item,"model","");
            bool run=state=="running",fail=state=="failed",highlight=Unread(item) && !run;
            Brush fg=highlight?Black:Ink, bg=highlight?(fail?Rose:Green):Tile;
            Brush muted=highlight?BrushFromHex("#13352E"):Dim, accent=highlight?Black:run?Blue:fail?Rose:Green;
            string label=run?T("В работе","Working"):fail?T("Ошибка","Failed"):T("Готово","Done");
            var projectLabel=Label(Project(item),12,muted,true);projectLabel.MaxWidth=130;
            projectLabel.Margin=new Thickness(3,0,24,0);
            var heading=Line(Prefix(Logo(source,20),Label(label,13,accent,true),7),projectLabel,24);
            FrameworkElement mark;
            TextBlock aux;
            if(run) {
                long start=Stamp(item,"started");
                var elapsedText=Label(start>0?Duration(NowMs-start):"•••",27,Ink,true);
                if(start>0)timers[elapsedText]=start;
                mark=Line(elapsedText,Orbit(33,Blue),48);
            } else {
                string detail=Age(Stamp(item));
                if(GetInt(item,"files",0)>0) {
                    detail=T("Файлов ","Files ")+GetInt(item,"files",0);
                    if(item.ContainsKey("additions") && item.ContainsKey("deletions"))
                        detail="+"+GetInt(item,"additions",0)+"   −"+GetInt(item,"deletions",0)+"     "+detail;
                } else if(Stamp(item,"started")>0 && Stamp(item,"ended")>Stamp(item,"started"))
                    detail=Duration(Stamp(item,"ended")-Stamp(item,"started"))+"   ·   "+detail;
                aux=Label(detail,12,muted,true);aux.TextAlignment=TextAlignment.Right;
                mark=Line(Prefix(Seal(fail,highlight?Black:accent,highlight?bg:Black),aux,8),Label("",11,muted),48);
            }
            var title=Label(TitleOf(item),15,fg,true);title.Height=24;
            var desc=Paragraph(Preview(item),13,run?Blue:highlight?Black:Dim);desc.Height=38;desc.LineHeight=18;
            livePreviews[Identity(item)]=desc;
            desc.VerticalAlignment=VerticalAlignment.Top;
            var modelLine=Prefix(Logo(modelId,15,true),Label(ModelName(item),12,muted,true),6);
            var detailLine=Line(modelLine,Label("",12,fg),27);detailLine.Margin=new Thickness(0,4,highlight?52:26,0);
            var root=Clickable(item,Stack(false,heading,mark,title,desc,detailLine),bg,label);
            var hide=ControlOn("hide",T("Скрыть сессию","Hide session"),muted,delegate{HideRow(item);});
            FloatAction(root,hide,6,11);
            var action=highlight?ControlOn("read",T("Отметить просмотренной","Mark read"),fg,delegate{ReadOne(item);SavePrefs();DrawCards(true);}):
                ControlOn("jump",T("Перейти в ","Jump to ")+source,muted,delegate{JumpSession(item);});
            FloatAction(root,action,9,152);
            if(highlight)FloatAction(root,ControlOn("jump",T("Открыть диалог","Open session"),fg,delegate{JumpSession(item);}),36,152);
            return root;
        }
        private Button SessionShortcut(Dictionary<string,object> item)
        {
            var button=ControlOn("jump",T("Открыть диалог в ","Open session in ")+GetStr(item,"client","")+" · "+TitleOf(item),
                Dim,delegate{JumpSession(item);});
            button.Tag="jump/"+Identity(item);
            return button;
        }
        private FrameworkElement ResultNotice(Dictionary<string,object> item)
        {
            string source=GetStr(item,"client","");
            bool failed=GetStr(item,"state","")=="failed";
            string state=failed?T("Ошибка","Failed"):T("Готово","Done");
            var green=BrushFromHex("#00D972");
            var background=failed?BrushFromHex("#321E25"):green;
            var primary=failed?Ink:BrushFromHex("#031B11");
            var secondary=failed?Soft:BrushFromHex("#104330");
            var indicator=failed?Rose:green;
            var disc=failed?BrushFromHex("#542A36"):BrushFromHex("#062B1B");

            var provider=Prefix(Logo(source,15),Label(state,12,failed?Rose:primary,true),6);
            var age=Label(Age(ResultStamp(item)),11,secondary,true);
            var top=Line(provider,age,22);

            int files=GetInt(item,"files",0), added=GetInt(item,"additions",0), removed=GetInt(item,"deletions",0);
            var numbers=Label(files>0?
                "+"+added+"  −"+removed+"  ·  "+files+T(" файл."," files"):"",11,secondary,true);
            var badge=Box(Glyph(failed?"attention":"ok",indicator,20),disc,19,new Thickness(8));
            badge.Width=36;badge.Height=36;badge.HorizontalAlignment=HorizontalAlignment.Left;
            var summary=Line(badge,numbers,43);

            var title=Label(TitleOf(item),14,primary,true);title.MinHeight=21;
            var intro=GetStr(item,"preview","").Trim();
            var bodyText=Stack(false,title);
            if(intro!=""){
                var preview=Paragraph(intro,12,secondary);
                preview.LineHeight=15;
                preview.MaxHeight=31;preview.ClipToBounds=true;
                preview.Margin=new Thickness(0,2,0,0);
                bodyText.Children.Add(preview);
            }
            var inspect=ListButton("",delegate{Inspect(item);},primary,state+" · "+TitleOf(item));
            inspect.FontSize=13;inspect.Height=Double.NaN;inspect.Padding=new Thickness(0,2,0,2);
            inspect.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            inspect.Content=bodyText;

            string project=Project(item),model=GetStr(item,"model","")==""?"":ModelName(item);
            var meta=Label(project+(model==""?"":" · "+model),11,secondary);
            AutomationProperties.SetHelpText(meta,meta.Text);
            var open=ControlOn("jump",T("Открыть в ","Open in ")+source,primary,delegate{JumpSession(item);});
            var mark=ActionButton("",delegate{ReadOne(item);SavePrefs();DrawCards(true);},primary,T("Отметить прочитанным","Mark as read"));
            mark.Content=Prefix(Glyph("ok",primary,13),Label(T("Прочитано","Mark read"),11,primary,true),4);
            mark.Tag="result-read/"+Identity(item);
            mark.Padding=new Thickness(5,0,4,0);mark.Height=25;
            var footer=Line(meta,Stack(true,open,mark),29);
            footer.Margin=new Thickness(0,5,0,0);

            var context=RelayMenu();
            context.Items.Add(MenuCommand("relay-hide-session-menu","hide",T("Скрыть сессию","Hide session"),delegate{HideRow(item);}));
            var layout=Stack(false,top,summary,inspect,footer);

            var panel=Box(layout,background,13,new Thickness(10,7,10,6));
            panel.ContextMenu=context;
            panel.Margin=new Thickness(1,6,1,0);
            panel.Tag=failed?"relay-result/failed":"relay-result/done";
            return panel;
        }
        private static bool IsNativeRow(Dictionary<string,object> item)
        {
            return item!=null && item.ContainsKey("native_observation");
        }
        private List<Dictionary<string,object>> UnifiedSessions()
        {
            var merged=new List<Dictionary<string,object>>(GetList(board,"sessions"));
            var identities=new HashSet<string>(merged.ConvertAll(x=>Identity(x)),StringComparer.Ordinal);
            foreach(var item in GetList(nativeBoard,"sessions")){
                if(!identities.Add(Identity(item)))continue; // Keep Relay transcript, controls and notification state.
                var native=new Dictionary<string,object>(item){{"native_observation",true}};
                merged.Add(native);
            }
            return merged;
        }
        private void OpenNativeSession(Dictionary<string,object> item)
        {
            if(!IsHome)return;
            nativeFocus=item;Build();
        }
        private void NativeSessionPanel()
        {
            var item=nativeFocus;
            string client=GetStr(item,"client",""), id=GetStr(item,"id","");
            var content=Stack(false,Prefix(Logo(client,20),Label(TitleOf(item),14,Ink,true),8),
                Label(HarnessState(GetStr(item,"state","")),12,Soft));
            string prov=GetStr(item,"provider",""), model=GetStr(item,"model","");
            if(prov!="")content.Children.Add(Label(HarnessProvider(prov),12,Dim));
            if(model!="")content.Children.Add(Label(ShortModel(model),12,Dim));
            body.Children.Add(SettingsCard(content,"relay-native-session"));
            if(client!="OpenCode" || !id.StartsWith("ses_",StringComparison.Ordinal))return;
            harnessId=id;
            harnessEvidence=Paragraph(T("Проверяю ответ…","Checking response…"),12,Mint);
            body.Children.Add(SettingsCard(harnessEvidence,"relay-native-response-evidence"));
            if(UseDemoFixtures){ShowEvidence(new Dictionary<string,object>{{"client","OpenCode"},{"id",id},{"last_response_provider","opencode"}});return;}
            int version=generation;
            Adapter(new Dictionary<string,object>{{"op","kompik_focus"},{"client",client},{"id",id}},delegate(Dictionary<string,object> data){
                if(generation==version && nativeFocus==item && _win.IsVisible && !_closing)ShowEvidence(data);
            });
        }
        private FrameworkElement NativeSessionRow(Dictionary<string,object> item)
        {
            string client=GetStr(item,"client",""), model=GetStr(item,"model",""), state=GetStr(item,"state","");
            var tint=state=="running"?Blue:state=="ask"?Amber:state=="failed"?Rose:Dim;
            var row=ListButton(TitleOf(item),delegate{OpenNativeSession(item);},Ink);
            row.Height=46;row.Padding=new Thickness(8,0,8,0);row.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            var title=Stack(false,Label(TitleOf(item),13,Ink,true),Label(model==""?Age(Stamp(item)):ShortModel(model)+"  ·  "+Age(Stamp(item)),12,Dim));
            row.Content=Line(Prefix(Logo(client,20),title,9),Label(HarnessState(state),12,tint),41);
            AutomationProperties.SetAutomationId(row,"relay-native-session-row");
            return row;
        }
        private FrameworkElement HistoryRow(Dictionary<string,object> item)
        {
            if(IsNativeRow(item))return NativeSessionRow(item);
            if(page==1 && IsResult(item) && Unread(item) && !hidden.Contains(Identity(item)))return ResultNotice(item);
            string source=GetStr(item,"client",""),state=GetStr(item,"state","");
            bool restore=hidden.Contains(Identity(item));
            var row=ListButton(TitleOf(item),delegate{Inspect(item);},Ink);
            row.Padding=new Thickness(8,0,6,0);row.Height=46;row.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            var title=Label(TitleOf(item),13,Ink,true);
            var secondary=Label(Project(item),12,Dim);
            var statusText=Label(state=="failed"?T("Ошибка","Failed"):Age(Stamp(item)),12,state=="failed"?Rose:Dim);
            statusText.Margin=new Thickness(8,0,0,0);
            row.Content=Line(Prefix(Logo(source,20),Stack(false,title,secondary),10),statusText,41);
            var toggle=ControlOn(restore?"restore":"hide",restore?T("Вернуть","Restore"):T("Скрыть","Hide"),Dim,delegate{HideRow(item);});
            if(state=="ask" && !restore)toggle.Visibility=Visibility.Collapsed;
            return Line(row,Stack(true,SessionShortcut(item),toggle),ArchiveRowHeight);
        }
        // The compact archive has fixed-height entries. Keep the scroll extent
        // exact but instantiate only the visible buttons, logos and text plus
        // a small overscan. No deferred work can outlive a tab switch.
        private const double ArchiveRowHeight=47;
        private StackPanel archiveRows;
        private List<Dictionary<string,object>> archiveItems;
        private string archiveKey="";
        private StackPanel Archive(List<Dictionary<string,object>> items)
        {
            // A different search phrase matching exactly the same rows need not
            // invalidate their visual tree. cardKey begins with the raw filter.
            var key=_lang+"|"+cardKey.Substring(filter.Length);
            if(archiveRows==null || archiveKey!=key) {
                archiveRows=Stack(false);archiveItems=items;archiveKey=key;
                foreach(var item in items)archiveRows.Children.Add(new Border{Height=ArchiveRowHeight});
            } else {
                var wrap=archiveRows.Parent as Border;
                if(wrap!=null)wrap.Child=null;
            }
            PopulateArchive(savedOffset,sessionScroll.MaxHeight);
            return archiveRows;
        }
        private void PopulateArchive(double offset,double viewport)
        {
            int first=Math.Max(0,(int)Math.Floor(offset/ArchiveRowHeight)-2);
            int end=Math.Min(archiveItems.Count,(int)Math.Ceiling((offset+viewport)/ArchiveRowHeight)+2);
            for(int i=first;i<end;i++){
                var slot=(Border)archiveRows.Children[i];
                if(slot.Child==null)slot.Child=HistoryRow(archiveItems[i]);
            }
        }
        private void AddRow(FrameworkElement content,bool animate)
        {
            var wrap=Box(content,Clear,0,new Thickness(0));wrap.Margin=new Thickness(0,0,0,8);
            cards.Children.Add(wrap);
            if(animate && cards.Children.Count<=5)Enter(wrap,18*(cards.Children.Count-1),0,0);
        }
        private bool homeBusy,homeOffline;
        private void DrawCards(bool force=false)
        {
            homeBusy=busy;homeOffline=connectionLost;
            var items=UnifiedSessions();
            var key=new StringBuilder(filter+"|"+page+":"+syncFailed+":"+(board==null)+":"+DateTime.Now.Minute+":"+busy+":"+connectionLost);
            var issues=board!=null && board.ContainsKey("issues")?board["issues"] as IList:null;
            var warnings=board!=null && board.ContainsKey("warnings")?board["warnings"] as IList:null;
            if(issues!=null)foreach(var x in issues)key.Append(x);
            if(warnings!=null)foreach(var x in warnings)key.Append(x);
            var asks=new List<Dictionary<string,object>>();
            var tiles=new List<Dictionary<string,object>>();
            var past=new List<Dictionary<string,object>>();
            int total=0,news=0,mutedCount=0,canRead=0;
            firstHit=null;
            foreach(var item in items) {
                bool native=IsNativeRow(item);
                bool muted=hidden.Contains(Identity(item)),unread=!native && Unread(item);
                string state=GetStr(item,"state","");
                bool active=state=="running" || state=="ask";
                bool inNews=active || unread;
                if(muted)mutedCount++;
                else {
                    if(!active)total++;
                    if(inNews)news++;
                    if(unread && state!="ask")canRead++;
                }
                bool searchAll=searching && filter.Trim()!="";
                if(page==2?!muted:muted || !searchAll && (page==1?!inNews:active))continue;
                if(filter=="@OpenCode" || filter=="@T3"){
                    if(filter!="@"+GetStr(item,"client",""))continue;
                } else if((TitleOf(item)+" "+GetStr(item,"path","")+" "+GetStr(item,"client","")+" "+GetStr(item,"model","")).IndexOf(filter.Trim(),StringComparison.OrdinalIgnoreCase)<0)continue;
                TextBlock desc;
                if(livePreviews.TryGetValue(Identity(item),out desc) && desc.Text!=Preview(item))desc.Text=Preview(item);
                key.Append(Identity(item)+(state=="running"?Stamp(item,"started"):Stamp(item))+state+unread+TitleOf(item)+
                    Project(item)+ModelName(item)+GetStr(item,"files","")+GetStr(GetDict(item,"request"),"id",""));
                // A finished notification may receive its preview or diff after the final timestamp.
                if(page==1 && unread && IsResult(item)){
                    var intro=GetStr(item,"preview","").Trim();
                    key.Append('|').Append(ResultStamp(item)).Append('|').Append(intro.Length).Append(':').Append(intro);
                    if(GetInt(item,"files",0)>0)key.Append('|').Append(GetInt(item,"additions",0)).Append('|').Append(GetInt(item,"deletions",0));
                }
                if(page==1 && !native && !muted && state=="ask")asks.Add(item);
                else if(page==1 && !native && !muted && state=="running")tiles.Add(item);
                else past.Add(item);
            }
            past.Sort(delegate(Dictionary<string,object> left,Dictionary<string,object> right){
                int byTime=Stamp(right).CompareTo(Stamp(left));
                return byTime==0?String.CompareOrdinal(Identity(left),Identity(right)):byTime;
            });
            // Enter follows the visual order, not the incoming order of the session snapshot.
            firstHit=asks.Count>0?asks[0]:tiles.Count>0?tiles[0]:past.Count>0?past[0]:null;
            historyCount=total;newsCount=news;
            SetTab(allTab,0,T("История","History"),total);SetTab(newsTab,1,T("Новые","New"),news);
            SetTab(hiddenTab,2,T("Скрытые","Hidden"),mutedCount);
            hiddenTab.Visibility=Visible(mutedCount>0 || page==2);
            clearButton.Visibility=Visible(canRead>0 && page==1 && filter.Trim()=="" && (!narrowDisplay || mutedCount==0));
            if(cardKey==key.ToString() && !force)return;
            sessionScroll.VerticalAlignment=firstHit==null?VerticalAlignment.Center:VerticalAlignment.Stretch;
            // History and Hidden share a fixed viewport border, not a scrolling card.
            bool framed=page==0 || page==2;
            sessionScroll.Tag=framed?"archive":null;
            cards.Margin=framed?new Thickness(0):new Thickness(SessionInset,2,SessionInset,2);
            bool first=cardKey=="";
            bool atTop=sessionScroll.VerticalOffset<2;
            var used=new HashSet<string>();
            cardKey=key.ToString();cards.Children.Clear();
            if(syncFailed || (issues!=null && issues.Count>0) || (warnings!=null && warnings.Count>0)) {
                string text=syncFailed?T("Не удалось обновить список","Update failed"):
                    issues!=null && issues.Count>0?T("Недоступно · ","Unavailable · ")+String.Join(", ",Array.ConvertAll((object[])board["issues"],x=>x.ToString())):
                    T("Часть статусов недоступна","Some statuses unavailable");
                cards.Children.Add(Line(Label(text,12,Amber),Icon("sync",T("Повторить","Retry"),Sync),32));
            }
            // Keep live notifications animated, never replay staggered fades on navigation.
            bool arrival=!force && !first && !searching && atTop;
            foreach(var item in asks)AddRow(ReviewCard(item),arrival && !previousRequests.Contains(Identity(item)));
            previousRequests.Clear();
            foreach(var item in asks)previousRequests.Add(Identity(item));
            foreach(var tile in tiles)AddRow(TileFor(tile,used),false);
            foreach(string id in new List<string>(cachedTiles.Keys))if(!used.Contains(id)){
                cachedTiles.Remove(id);tileVersions.Remove(id);livePreviews.Remove(id);
            }
            foreach(var clockText in new List<TextBlock>(timers.Keys))
                if(!cards.IsAncestorOf(clockText))timers.Remove(clockText);
            if(past.Count>0) {
                // Keep rich, variable-height "New" notices. Compact search and
                // hidden results can share the same viewport as the archive.
                bool archive=framed && !searching;
                bool virtualResults=!archive && past.Count>10 && (page==2 || searching &&
                    (page!=1 || !past.Exists(x=>IsResult(x) && Unread(x))));
                var older=archive?Archive(past):Stack(false);
                if(page==1 || searching){
                    var sectionTitle=Label(page==2?T("Скрытые сессии","Hidden sessions"):
                        searching?T("Результаты поиска","Search results"):T("Новые результаты","New results"),12,Dim,true);
                    sectionTitle.Margin=new Thickness(9,3,0,3);older.Children.Add(sectionTitle);
                }
                if(virtualResults)older.Children.Add(new Border{Child=Archive(past)});
                else if(!archive)foreach(var item in past)older.Children.Add(HistoryRow(item));
                if(page==1 && !searching)older.Margin=new Thickness(0,0,0,2);
                if(framed)cards.Children.Add(Box(older,Clear,0,new Thickness(0)));
                else AddRow(page==1 && !searching?(FrameworkElement)older:
                    Box(older,BrushFromHex("#141518"),13,new Thickness(4,6,6,6)),false);
            }
            if(firstHit==null){
                bool noData=board==null || syncFailed || issues!=null && issues.Count>0 || warnings!=null && warnings.Count>0;
                if(page==1 && filter.Trim()=="" && !noData && !busy && !connectionLost){
                    var emptyIcon=new Viewbox{Width=47,Height=47,Child=Beacon(false,false),Opacity=.56,
                        HorizontalAlignment=HorizontalAlignment.Center,Margin=new Thickness(0,0,0,9),IsHitTestVisible=false};
                    var quiet=Paragraph(T("Нет активных задач и новых уведомлений","No active tasks or new notifications"),13,Dim);quiet.FontWeight=FontWeights.SemiBold;
                    quiet.TextAlignment=TextAlignment.Center;quiet.HorizontalAlignment=HorizontalAlignment.Center;
                    var empty=Stack(false,emptyIcon,quiet);
                    empty.Tag="relay-empty-new";empty.Margin=new Thickness(12,14,12,15);
                    cards.Children.Add(empty);
                } else {
                    string label=noData?(board==null && !syncFailed?T("Подключаюсь…","Connecting…"):T("Не удалось проверить сессии","Could not verify sessions")):
                        filter.Trim()!=""?T("Совпадений нет","No matches"):page==1 && connectionLost?T("Нет связи с Relay","Relay is offline"):
                        page==1 && busy?T("Relay обрабатывает запрос без открытой сессии","Relay is processing a request without a listed session"):
                        T("Пока нет сессий","No sessions yet");
                    var center=Paragraph(label,14,Dim);
                    center.FontWeight=FontWeights.SemiBold;center.TextAlignment=TextAlignment.Center;center.HorizontalAlignment=HorizontalAlignment.Center;
                    center.Margin=framed?new Thickness(0,16,0,16):new Thickness(0,27,0,25);cards.Children.Add(center);
                }
            }
        }


        // Unpackaged widgets can read public release tags only. Only an installed
        // matching Setup can verify signed manifests or change the installation.
        private const string WidgetVersion="0.1.0-beta.16";
        private const string ReleasePage="https://github.com/g1eba1terr-netizen/multitool-relay/releases";
        private volatile bool autoUpdate;
        private bool notifyUpdates=true, supportsUpdates, checkingUpdate;
        private string installedTag="v"+WidgetVersion, availableTag="", lastNotified="", pendingInstalled="";
        private long nextUpdate, hideUpdateTip;
        private int updateResult=-1;
        private TextBlock updateStatus;
        private Button manualRelease, checkRelease;
        private Ellipse updateDot;
        private ToolTip updateTip;
        private Popup releaseNotice;
        private TextBlock releaseNoticeDetail;
        private Button noticeInstall,noticeManual,noticeLater,installRelease,cancelRelease;
        private string noticeTag="",authenticatedRelease="",acceptedRelease="",exactStatus="";
        private bool installingExact,wizardOpen;
        private long exactRetry;
        public bool StartInTray { get; set; }
        public string ResumeView { get; private set; }
        private static Version ReleaseVersion(string tag)
        {
            if(String.IsNullOrEmpty(tag) || tag.Length>32)return null;
            const string num=@"(0|[1-9][0-9]{0,4})";
            var m=System.Text.RegularExpressions.Regex.Match(tag,@"\Av"+num+@"\."+num+@"\."+num+@"(?:-beta\.([1-9][0-9]{0,4}))?\z");
            if(!m.Success)return null;
            return new Version(int.Parse(m.Groups[1].Value),int.Parse(m.Groups[2].Value),int.Parse(m.Groups[3].Value),
                m.Groups[4].Success?int.Parse(m.Groups[4].Value):100000);
        }
        private static bool LaterTag(string next,string current)
        {
            var a=ReleaseVersion(next);var b=ReleaseVersion(current);
            return a!=null && b!=null && a>b && (b.Revision!=100000 || a.Revision==100000);
        }
        private static bool CanUpdateVersion(Version fileVersion,string productVersion)
        {
            // beta.1–3 used 1.0.0.0 in both fields; beta.5 has no --check-update.
            string release=fileVersion.ToString(3);
            if(productVersion==release)return fileVersion>=new Version(0,1,0,0);
            return fileVersion>=new Version(0,1,0,6) && fileVersion.Revision>0 &&
                productVersion==release+"-beta."+fileVersion.Revision.ToString(CultureInfo.InvariantCulture);
        }
        private bool LiveUpdates {get{return !_demoMode && String.IsNullOrEmpty(_capturePath) && !_closing;}}
        private static bool PendingRepair(string setup)
        {
            if(setup==null)return false;
            return Directory.Exists(System.IO.Path.Combine(System.IO.Path.GetDirectoryName(setup),"AutoUpdate.pending"));
        }
        private string InstalledUpdater(out string tag)
        {
            tag="v"+WidgetVersion;
            if(!LiveUpdates)return null;
            try {
                var root=System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"MultiToolOpenCodeBridgeGlobal");
                if(!String.Equals(root,_rootDir.TrimEnd('\\'),StringComparison.OrdinalIgnoreCase) ||
                   !String.Equals(root,System.IO.Path.GetDirectoryName(AdapterPath),StringComparison.OrdinalIgnoreCase))return null;
                var setup=System.IO.Path.Combine(root,"Setup","MultiTool-Relay-Setup.exe");
                if(!File.Exists(setup))return null;
                foreach(var path in new[]{root,System.IO.Path.GetDirectoryName(setup),setup})
                    if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)return null;
                var meta=FileVersionInfo.GetVersionInfo(setup);
                var version=new Version(meta.FileMajorPart,meta.FileMinorPart,meta.FileBuildPart,meta.FilePrivatePart);
                if(meta.ProductName!="MultiTool Relay" || meta.FileDescription!="MultiTool Relay Setup" ||
                   ReleaseVersion("v"+meta.ProductVersion)==null)return null;
                tag="v"+meta.ProductVersion;
                // A torn beta.5 → beta.6 update may leave the old EXE beside a new script.
                // Permit only its own recovery path; never send --check-update to beta.5.
                if(version==new Version(0,1,0,5) && tag=="v0.1.0-beta.5" && PendingRepair(setup))return setup;
                return CanUpdateVersion(version,meta.ProductVersion)?setup:null;
            } catch {return null;}
        }
        private static string LatestPublicTag(string current)
        {
            ServicePointManager.SecurityProtocol|=SecurityProtocolType.Tls12;
            var r=(HttpWebRequest)WebRequest.Create("https://api.github.com/repos/g1eba1terr-netizen/multitool-relay/releases?per_page=20");
            r.UserAgent="MultiTool-Relay-Widget";r.Timeout=r.ReadWriteTimeout=12000;
            r.AllowAutoRedirect=false;r.UseDefaultCredentials=false;
            using(var response=(HttpWebResponse)r.GetResponse())
            using(var stream=response.GetResponseStream())
            using(var bytes=new MemoryStream()){
                const int limit=2097152;
                if(response.StatusCode!=HttpStatusCode.OK || response.ContentLength>limit)throw new InvalidDataException();
                var buffer=new byte[8192];int n;
                var timer=Stopwatch.StartNew();
                while((n=stream.Read(buffer,0,buffer.Length))>0){
                    if(bytes.Length+n>limit || timer.ElapsedMilliseconds>25000)throw new InvalidDataException();
                    bytes.Write(buffer,0,n);
                }
                return NewestPublicTag(current,Encoding.UTF8.GetString(bytes.ToArray()));
            }
        }
        private static string NewestPublicTag(string current,string json)
        {
            var parser=new JavaScriptSerializer{RecursionLimit=16,MaxJsonLength=2097152};
            var entries=parser.Deserialize<Dictionary<string,object>[]>(json);
            if(entries==null || entries.Length>20)throw new InvalidDataException();
            string latest=current;bool seen=false;
            foreach(var entry in entries){
                object tag,draft,beta;
                if(entry==null || !entry.TryGetValue("tag_name",out tag) || !(tag is string) ||
                    !entry.TryGetValue("draft",out draft) || !false.Equals(draft) ||
                    !entry.TryGetValue("prerelease",out beta) || !(beta is bool))continue;
                string candidate=(string)tag;
                if(ReleaseVersion(candidate)==null || (bool)beta!=candidate.Contains("-beta."))continue;
                seen=true;
                if(LaterTag(candidate,current) && ReleaseVersion(candidate)>ReleaseVersion(latest))latest=candidate;
            }
            if(!seen)throw new InvalidDataException();
            return latest;
        }
        private static string CheckReport(int code,string current,string json)
        {
            if((code!=0 && code!=5 && code!=6) || String.IsNullOrEmpty(json) || json.Length>256)throw new InvalidDataException();
            Dictionary<string,object> d;
            try {d=new JavaScriptSerializer{RecursionLimit=4,MaxJsonLength=256}.DeserializeObject(json) as Dictionary<string,object>;}
            catch(ArgumentException){throw new InvalidDataException();}
            catch(InvalidOperationException){throw new InvalidDataException();}
            object latest;
            if(d==null || d.Count!=3 || !d.ContainsKey("current") || !current.Equals(d["current"]) ||
                !d.ContainsKey("applicability") || !(code==0?"current":code==5?"manual":"available").Equals(d["applicability"]) ||
                !d.TryGetValue("latest",out latest) || !(latest is string) ||
                (code==0?!current.Equals(latest):!LaterTag((string)latest,current)))throw new InvalidDataException();
            return (string)latest;
        }
        private static int SetupCommand(string setup,bool check,out string output)
        {
            var start=new ProcessStartInfo(setup,check?"--check-update":"--auto-update"){
                WorkingDirectory=System.IO.Path.GetDirectoryName(setup),RedirectStandardOutput=check,
                UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden};
            using(var child=Process.Start(start)){
                output=check?child.StandardOutput.ReadToEnd():"";
                child.WaitForExit();
                return child.ExitCode;
            }
        }

        private bool ExactOffer(string tag)
        {
            return supportsUpdates && !checkingUpdate && !installingExact &&
                (acceptedRelease=="" || acceptedRelease==tag && exactRetry>0) &&
                authenticatedRelease==tag && availableTag==tag && LaterTag(tag,installedTag);
        }
        private static bool HandoffReport(string tag,string json)
        {
            if(ReleaseVersion(tag)==null || String.IsNullOrEmpty(json) || json.Length>256)return false;
            return System.Text.RegularExpressions.Regex.IsMatch(json,@"\A\s*\{\s*""handoff""\s*:\s*"""+
                System.Text.RegularExpressions.Regex.Escape(tag)+@"""\s*\}\s*\z");
        }
        private static int SetupInstall(string setup,string tag,bool allowDialog,Action handoff,out string output)
        {
            if(ReleaseVersion(tag)==null)throw new InvalidDataException();
            var start=new ProcessStartInfo(setup,"--install-update "+tag+(allowDialog?" --allow-dialog":"")){
                WorkingDirectory=System.IO.Path.GetDirectoryName(setup),RedirectStandardOutput=true,
                UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden};
            using(var child=Process.Start(start)){
                var bytes=new StringBuilder();
                var sync=new object();
                bool truncated=false,ended=false;
                int handoffSeen=0;
                child.OutputDataReceived+=delegate(object sender,DataReceivedEventArgs e){
                    bool report=false;
                    lock(sync){
                        if(e.Data==null){ended=true;Monitor.PulseAll(sync);return;}
                        if(truncated)return;
                        if(bytes.Length+e.Data.Length+1>256){truncated=true;return;}
                        if(bytes.Length==0 && HandoffReport(tag,e.Data)){
                            Volatile.Write(ref handoffSeen,1);report=true;
                        }
                        bytes.AppendLine(e.Data);
                    }
                    if(report)handoff();
                };
                child.BeginOutputReadLine();
                // WaitForExit() without a timeout also drains the asynchronous
                // output reader and can hang on a pipe inherited by another
                // process. Only wait on the native process and cap output drain.
                if(!child.WaitForExit(180000) &&
                   (Volatile.Read(ref handoffSeen)==0 || !child.WaitForExit(1800000))){
                    output="";return 1; // never kill a setup that may be committing
                }
                int code=child.ExitCode;
                lock(sync){
                    var drain=Stopwatch.StartNew();
                    while(!ended && drain.ElapsedMilliseconds<750)
                        Monitor.Wait(sync,Math.Max(1,750-(int)drain.ElapsedMilliseconds));
                    output=truncated || code==7 && Volatile.Read(ref handoffSeen)==0?"!":bytes.ToString().Trim();
                }
                try{child.CancelOutputRead();}catch(InvalidOperationException){}
                return code;
            }
        }
        private static void FinishInstalledRelease(string setup)
        {
            // The old Setup image must already have exited. This verb only
            // removes a verified, committed recovery record, never fetches a release.
            if(!PendingRepair(setup))return;
            try {
                for(int attempt=0;attempt<2;attempt++){
                    if(!PendingRepair(setup))return;
                    var start=new ProcessStartInfo(setup,"--finish-update"){
                        WorkingDirectory=System.IO.Path.GetDirectoryName(setup),UseShellExecute=false,CreateNoWindow=true};
                    using(var child=Process.Start(start)){
                        if(!child.WaitForExit(2500) || child.ExitCode!=3)return;
                    }
                    if(attempt==0)Thread.Sleep(200);
                }
            }catch {} // Cleanup does not change whether the release was installed.
        }
        private void RequestExactRelease(string tag)
        {
            if(!LiveUpdates || !ExactOffer(tag))return;
            acceptedRelease=tag;
            StartExactRelease(true);
        }
        private void StartExactRelease(bool allowDialog)
        {
            if(!LiveUpdates || checkingUpdate || installingExact || acceptedRelease!=authenticatedRelease ||
               acceptedRelease!=availableTag || !LaterTag(acceptedRelease,installedTag))return;
            string tag=acceptedRelease,current=installedTag;
            installingExact=true;wizardOpen=false;exactRetry=0;DrawUpdateStatus();
            ThreadPool.QueueUserWorkItem(delegate{
                int result=1;bool applied=false,handedOff=false;
                try {
                    string local,output="";
                    string setup=InstalledUpdater(out local);
                    if(setup!=null && LiveUpdates){
                        if(local==tag)result=0;
                        else if(local==current)result=SetupInstall(setup,tag,allowDialog,delegate{
                            UpdateOnUi(delegate{
                                if(installingExact && acceptedRelease==tag){wizardOpen=true;DrawUpdateStatus();}
                            });
                        },out output);
                        handedOff=result==7 && HandoffReport(tag,output);
                        if(result==7?!handedOff:output!="")result=1;
                        if(result==0 || result==4 || handedOff){
                            string after;
                            var installed=InstalledUpdater(out after);
                            applied=installed!=null && after==tag;
                            if(applied && result==4)FinishInstalledRelease(installed);
                        }
                        if((result==0 || result==4) && !applied)result=1;
                    }
                } catch { result=1;applied=false;handedOff=false; }
                UpdateOnUi(delegate{ExactReleaseFinished(tag,result,applied,handedOff);});
            });
        }
        private void UpdateOnUi(Action action)
        {
            if(_closing || _win.Dispatcher.HasShutdownStarted)return;
            try {_win.Dispatcher.BeginInvoke(DispatcherPriority.Background,action);}
            catch(InvalidOperationException){} // Dispatcher closed during handoff.
        }
        private void ExactReleaseFinished(string tag,int result,bool applied,bool handedOff)
        {
            if(!LiveUpdates || !installingExact || acceptedRelease!=tag)return;
            installingExact=false;wizardOpen=false;exactRetry=0;
            if(applied && (result==0 || result==4 || result==7 && handedOff)){
                acceptedRelease="";
                RestartAfterRelease(tag);
                return;
            }
            if(result==3 && authenticatedRelease==tag && availableTag==tag && LaterTag(tag,installedTag)){
                exactRetry=watch.ElapsedMilliseconds+5*60000L;
            }else{
                acceptedRelease="";authenticatedRelease="";updateResult=7;
                exactStatus=handedOff?T("Версия не установлена","Version not installed"):
                    T("Установка не подтверждена","Install unconfirmed");
                nextUpdate=watch.ElapsedMilliseconds+360*60000L;
            }
            DrawUpdateStatus();
        }
        private void LaterRelease(string tag)
        {
            if(tag!=availableTag || installingExact)return;
            if(acceptedRelease==tag){
                acceptedRelease="";exactRetry=0;
                nextUpdate=watch.ElapsedMilliseconds+360*60000L;
            }
            CloseReleaseNotice();DrawUpdateStatus();
        }
        private void RetryExactRelease()
        {
            if(exactRetry<=0 || watch.ElapsedMilliseconds<exactRetry)return;
            if(acceptedRelease!=availableTag || acceptedRelease!=authenticatedRelease ||
               !LaterTag(acceptedRelease,installedTag)){
                acceptedRelease="";exactRetry=0;DrawUpdateStatus();return;
            }
            StartExactRelease(false); // a deferred retry must not pop a surprise prompt
        }
        private void RestartAfterRelease(string latest)
        {
            if(_stopSignal!=null && _stopSignal.WaitOne(0)){CloseWidget();return;}
            // Confirmation comes from the installed Setup, not the release listing.
            if(notifyUpdates && LaterTag(latest,installedTag)){pendingInstalled=latest;SavePrefs();}
            ResumeView=!_win.IsVisible?"Tray":!_isExpanded?"Compact":_showSettings?"Settings":"Expanded";
            CloseWidget();
        }

        private void CheckUpdates(bool manual=false)
        {
            if(!LiveUpdates || checkingUpdate || installingExact || acceptedRelease!="")return;
            bool install=!manual && autoUpdate && supportsUpdates;
            if(!manual && ((!notifyUpdates && !install) || watch.ElapsedMilliseconds<nextUpdate))return;
            bool retry=install && updateResult==3 && LaterTag(availableTag,installedTag);
            string current=installedTag, previous=availableTag, verified=authenticatedRelease;
            checkingUpdate=true;exactStatus="";DrawUpdateStatus();
            ThreadPool.QueueUserWorkItem(delegate {
                int result=1;
                string latest="";
                bool signed=false;
                try {
                    string local;
                    string setup=InstalledUpdater(out local);
                    bool recover=install && setup!=null && local==current && PendingRepair(setup);
                    if(!recover && (!supportsUpdates || current!="v"+WidgetVersion)){
                        // Never pass an unverified tag to Setup, even if autoUpdate was once enabled.
                        latest=LatestPublicTag(current);
                        result=latest==current?0:7;
                    } else if(setup!=null && local==current && LiveUpdates){
                        string output;
                        if(recover || retry){latest=previous;result=6;signed=verified==previous;}
                        else {
                            result=SetupCommand(setup,true,out output);
                            latest=CheckReport(result,current,output);
                            signed=result==5 || result==6;
                        }
                        if(install && result==6 && autoUpdate && LiveUpdates){
                            result=SetupCommand(setup,false,out output);
                            if(result==4)InstalledUpdater(out latest);
                            else if(result==0)latest=current;
                            else if(recover && result==3 && current!="v"+WidgetVersion && !PendingRepair(setup)){
                                // Setup restored the old script. Restart just the widget.
                                latest=current;result=4;
                            } else if(result<0 || result>5)result=1;
                        }
                    }
                } catch {result=1;signed=false;}
                if(result==1 && LiveUpdates){
                    try {latest=LatestPublicTag(current);result=latest==current?0:7;}
                    catch {result=1;}
                }
                UpdateOnUi(delegate{UpdateFinished(result,latest,manual,signed);});
            });
        }
        private void UpdateFinished(int result,string latest,bool manual,bool signed)
        {
            checkingUpdate=false;
            if(!LiveUpdates)return;
            if(!manual)nextUpdate=watch.ElapsedMilliseconds+(result==3?5L:360L)*60000L;
            updateResult=result;
            if(result==4 && autoUpdate && supportsUpdates){RestartAfterRelease(latest);return;}
            if(result==0 || result==4)availableTag="";
            else if(LaterTag(latest,installedTag))availableTag=latest;
            authenticatedRelease=signed && (result==3 || result==5 || result==6) && LaterTag(latest,installedTag)?latest:"";
            if(noticeTag!="" && noticeTag!=availableTag)CloseReleaseNotice();
            DrawUpdateStatus();
            if(LaterTag(availableTag,installedTag) && result!=1)NotifyRelease(availableTag,false);
        }
        private void ToggleUpdates(bool install)
        {
            if(!LiveUpdates || (install && !supportsUpdates))return;
            if(install)autoUpdate=!autoUpdate;else notifyUpdates=!notifyUpdates;
            if(!SavePrefs()){
                if(install)autoUpdate=!autoUpdate;else notifyUpdates=!notifyUpdates;
                Notice(T("Не удалось сохранить настройки","Could not save settings"));Refresh();return;
            }
            if(!notifyUpdates)CloseUpdateTip();
            if(install && !autoUpdate && updateResult==3)updateResult=6;
            Build();
            if(install?autoUpdate:notifyUpdates){nextUpdate=0;CheckUpdates();}
        }
        private void CloseReleaseNotice()
        {
            if(releaseNotice!=null)releaseNotice.IsOpen=false;
            releaseNotice=null;noticeTag="";releaseNoticeDetail=null;
            noticeInstall=noticeManual=noticeLater=null;
        }
        private void CloseUpdateTip()
        {
            CloseReleaseNotice();
            if(updateTip!=null){updateTip.IsOpen=false;updateTip=null;}
        }
        private string ExactProgress()
        {
            return installingExact?(wizardOpen?T("Открыт мастер установки","Setup wizard opened"):
                T("Проверяем обновление…","Verifying update…")):
                acceptedRelease!=""?T("Ждём простоя. Повтор через 5 мин.","Waiting for idle. Retry in 5 min."):exactStatus;
        }
        private void DrawReleaseNotice()
        {
            if(releaseNotice==null)return;
            if(noticeTag!=availableTag){CloseReleaseNotice();return;}
            bool install=ExactOffer(noticeTag), inProgress=installingExact || acceptedRelease!="";
            noticeInstall.Visibility=Visible(install);
            string installLabel=acceptedRelease==noticeTag?T("Повторить сейчас","Retry now"):T("Установить","Install");
            noticeInstall.Content=installLabel;AutomationProperties.SetName(noticeInstall,installLabel);
            noticeManual.Visibility=Visible(!install && !inProgress);
            noticeLater.Visibility=Visible(!installingExact);
            string later=acceptedRelease!=""?T("Отменить","Cancel"):T("Позже","Later");
            noticeLater.Content=later;AutomationProperties.SetName(noticeLater,later);
            string progress=ExactProgress();
            releaseNoticeDetail.Text=progress!=""?progress:T("Доступна версия ","Version ")+noticeTag.Substring(1)+T(""," is available");
        }
        private bool ShowReleaseNotice(string tag)
        {
            var target=_isExpanded?headerAvatar:miniAvatar;
            if(target==null || !target.IsLoaded || moving || folding || shell.Clip!=null)return false;
            CloseUpdateTip();
            noticeTag=tag;
            var title=Label(T("Обновление Relay","Relay update"),13,Ink,true);
            releaseNoticeDetail=Paragraph("",12,Soft);
            releaseNoticeDetail.Margin=new Thickness(0,2,0,8);
            noticeInstall=ActionButton(T("Установить","Install"),delegate{RequestExactRelease(tag);},Black);
            noticeInstall.Background=Mint;
            noticeManual=ActionButton("GitHub ↗",delegate{OpenRelease(tag);},Sky);
            noticeManual.Background=Layer;
            noticeLater=ActionButton(T("Позже","Later"),delegate{LaterRelease(tag);},Soft);
            AutomationProperties.SetAutomationId(noticeInstall,"relay-update-install");
            AutomationProperties.SetAutomationId(noticeManual,"relay-update-link");
            AutomationProperties.SetAutomationId(noticeLater,"relay-update-later");
            AutomationProperties.SetHelpText(noticeInstall,T("Установить только версию ","Install this version only: ")+tag);
            var actions=ButtonGroup(noticeLater,noticeInstall,noticeManual);
            actions.HorizontalAlignment=HorizontalAlignment.Right;
            var content=Box(Stack(false,title,releaseNoticeDetail,actions),Paper,12,new Thickness(12,9,6,9));
            content.Width=242;content.BorderBrush=Edge;content.BorderThickness=new Thickness(1);
            AutomationProperties.SetAutomationId(content,"relay-update-notice");
            var area=WorkArea();
            var anchor=EffectiveAnchor(area);
            releaseNotice=new Popup{PlacementTarget=target,Placement=OpensUp(area,anchor)?PlacementMode.Top:PlacementMode.Bottom,
                VerticalOffset=OpensUp(area,anchor)?-6:6,
                StaysOpen=true,AllowsTransparency=true,PopupAnimation=PopupAnimation.None,Child=content};
            DrawReleaseNotice();
            releaseNotice.IsOpen=true;
            return true;
        }
        private void NotifyRelease(string tag,bool installed)
        {
            if(!LiveUpdates || !notifyUpdates || ReleaseVersion(tag)==null ||
                (!installed && (ReleaseVersion(lastNotified)!=null && ReleaseVersion(lastNotified)>=ReleaseVersion(tag))))return;
            string title=installed?T("Relay обновлён","Relay updated"):T("Обновление Relay","Relay update");
            string detail=(installed?T("Установлена версия ","Installed "):T("Доступна версия ","Available "))+tag.Substring(1);
            try {
                if(!_win.IsVisible){
                    if(_trayIcon==null || !_trayIcon.Visible)return;
                    _trayIcon.ShowBalloonTip(6500,title,detail,System.Windows.Forms.ToolTipIcon.Info);
                } else if(!installed) {
                    if(_showSettings || !ShowReleaseNotice(tag))return;
                } else {
                    CloseUpdateTip();
                    var content=Stack(false,Label(title,13,Mint,true),Label(detail,12,Ink));
                    updateTip=new ToolTip{PlacementTarget=_isExpanded?headerAvatar:miniAvatar,
                        Placement=opensUp?PlacementMode.Top:PlacementMode.Bottom,StaysOpen=true,
                        Background=Layer,Foreground=Ink,BorderBrush=Edge,Padding=new Thickness(12,9,12,9),
                        IsHitTestVisible=false,Content=content};
                    hideUpdateTip=watch.ElapsedMilliseconds+6500;
                    updateTip.IsOpen=true;
                }
                if(installed)pendingInstalled="";
                else lastNotified=tag;
                SavePrefs();
            } catch {CloseUpdateTip();}
        }
        private void StartUpdates()
        {
            if(!LiveUpdates)return;
            if(pendingInstalled==installedTag)NotifyRelease(installedTag,true);
            if(pendingInstalled!=""){pendingInstalled="";SavePrefs();}
            CheckUpdates();
        }
        private Button SettingsButton()
        {
            var button=Icon("options",T("Настройки","Settings"),delegate{_showSettings=true;Build();});
            var mark=(Canvas)button.Content;
            updateDot=new Ellipse{Width=8,Height=8,Fill=Mint,Stroke=Black,StrokeThickness=1.5,IsHitTestVisible=false,
                Visibility=Visible(notifyUpdates && LaterTag(availableTag,installedTag))};
            Canvas.SetLeft(updateDot,12);Canvas.SetTop(updateDot,-2);
            mark.Children.Add(updateDot);
            return button;
        }
        private void DrawUpdateStatus()
        {
            bool newer=LaterTag(availableTag,installedTag);
            if(updateDot!=null)updateDot.Visibility=Visible(notifyUpdates && newer);
            DrawReleaseNotice();
            if(!_showSettings || AtHarnesses || !_isExpanded || updateStatus==null)return;
            bool inProgress=installingExact || acceptedRelease!="";
            checkRelease.IsEnabled=LiveUpdates && !checkingUpdate && !inProgress;
            bool install=ExactOffer(availableTag);
            bool link=newer && !checkingUpdate && updateResult!=1 && !inProgress && !install;
            installRelease.Visibility=Visible(install);
            installRelease.IsEnabled=LiveUpdates && install;
            string installLabel=inProgress?T("Повторить сейчас","Retry now"):T("Установить","Install");
            installRelease.Content=installLabel;AutomationProperties.SetName(installRelease,installLabel);
            AutomationProperties.SetHelpText(installRelease,install?T("Установить только версию ","Install this version only: ")+availableTag:"");
            cancelRelease.Visibility=Visible(!installingExact && acceptedRelease!="");
            manualRelease.Visibility=Visible(link);updateStatus.Visibility=Visible(inProgress || !link && !install);
            manualRelease.Content=link?T("Открыть ","Get ")+availableTag.Substring(1)+" ↗":"";
            if(link)AutomationProperties.SetName(manualRelease,T("Открыть релиз на GitHub ","Open GitHub release ")+availableTag);
            updateStatus.Text=checkingUpdate?T("Проверяем…","Checking…"):
                updateResult==0?T("Установлена последняя версия","Up to date"):
                updateResult==1?T("Не удалось проверить","Could not check"):
                updateResult==3?T("Повтор через 5 мин","Retry in 5 min"):
                updateResult==4?T("Обновлено · перезапустите виджет","Updated · restart the widget"):
                !supportsUpdates?T("Автоустановка доступна через EXE","Auto-install requires Setup"):
                T("Проверка каждые 6 часов","Checks every 6 hours");
            string exact=ExactProgress();
            if(inProgress)updateStatus.Text=installingExact?(wizardOpen?T("Мастер открыт","Setup is open"):T("Проверяем…","Verifying…")):
                T("Ждём простоя","Waiting for idle");
            updateStatus.Foreground=updateResult==1?Amber:Dim;
            updateInfo.Text=install?availableTag.Substring(1):
                exactStatus!=""?exactStatus:checkingUpdate?T("Установлено","Installed"):
                updateResult==3 && autoUpdate?T("Ждём простоя","Waiting for idle"):
                updateResult==5 || updateResult==7?T("Нужен новый EXE","New EXE needed"):
                newer && updateResult!=1?T("Доступна версия","Update available"):
                T("Установлено","Installed");
            updateInfo.Visibility=Visible(link || install);
            var retryHint=updateResult==3?T("Relay повторит проверку через 5 минут. Активные задачи не прерываются.",
                "Relay will check again in 5 minutes. Active jobs are not interrupted."):exact;
            AutomationProperties.SetHelpText(updateInfo,retryHint);
            AutomationProperties.SetHelpText(updateStatus,retryHint);
            if(!link && !checkingUpdate && updateResult<0 && !notifyUpdates && !(autoUpdate && supportsUpdates))
                updateStatus.Text=T("Только ручная проверка","Manual checks only");
        }
        private TextBlock updateInfo;
        private void OpenRelease(string tag)
        {
            if(!LiveUpdates || tag!=availableTag || !LaterTag(tag,installedTag))return;
            try {using(Process.Start(new ProcessStartInfo(ReleasePage+"/tag/"+tag){UseShellExecute=true})){}}
            catch {JumpNotice("Не удалось открыть GitHub","Could not open GitHub");}
        }
        private DockPanel UpdateOption(bool install)
        {
            string caption=install?T("Автоустановка","Auto-install"):T("Уведомлять","Notify me");
            string help=install?(supportsUpdates?
                T("Обновляет приложение, виджет и руководство, когда мост свободен.\nДля ядра моста или зависимостей нужен новый EXE.",
                  "Updates the app, widget and guide when idle.\nBridge core or dependency changes require a new EXE."):
                T("Установите актуальный EXE для автоустановки.","Install the current EXE to enable auto-install.")):
                T("Раз в 6 часов проверять GitHub и один раз сообщать о каждой новой версии. Установка включается отдельно.",
                  "Check GitHub every 6 hours and notify once per new release. Auto-install is separate.");
            var toggle=Switch(install?autoUpdate && supportsUpdates:notifyUpdates,delegate{ToggleUpdates(install);},
                install?T("Автоустановка Relay","Relay auto-install"):T("Уведомлять об обновлениях","Notify about updates"));
            AutomationProperties.SetAutomationId(toggle,install?"relay-auto-update":"relay-update-notify");
            AutomationProperties.SetHelpText(toggle,help);
            toggle.IsEnabled=LiveUpdates && (!install || supportsUpdates);
            var row=Line(Label(caption,narrowDisplay?11.5:13,install && !supportsUpdates?Dim:Ink),toggle,32);
            row.Margin=narrowDisplay?new Thickness(0):install?new Thickness(9,0,0,0):new Thickness(0,0,9,0);
            AutomationProperties.SetHelpText(row,help);
            return row;
        }
        private Border UpdateSettings()
        {
            var heading=Label(T("Обновления","Updates"),13,Ink,true);
            var version=Label(installedTag.Substring(1),12,Dim);
            AutomationProperties.SetHelpText(version,installedTag=="v"+WidgetVersion?T("Установленная версия Relay","Installed Relay version"):
                "Setup: "+installedTag+"\n"+T("Виджет: ","Widget: ")+WidgetVersion);
            checkRelease=ActionButton(T("Проверить","Check"),delegate{CheckUpdates(true);},Mint);
            checkRelease.Background=Layer;checkRelease.Height=26;
            AutomationProperties.SetAutomationId(checkRelease,"relay-check-release");
            var title=Line(Prefix(heading,version,8),checkRelease,32);
            var options=new UniformGrid{Rows=1,Columns=2};
            options.Children.Add(UpdateOption(false));options.Children.Add(UpdateOption(true));
            updateInfo=Label("",12,Soft);updateStatus=Label("",12,Dim);
            manualRelease=ActionButton("",delegate{OpenRelease(availableTag);},Sky,T("Открыть релиз на GitHub","Open GitHub release"));
            manualRelease.Height=24;manualRelease.Padding=new Thickness(4,0,4,0);
            AutomationProperties.SetAutomationId(manualRelease,"relay-manual-release");
            installRelease=ActionButton(T("Установить","Install"),delegate{RequestExactRelease(availableTag);},Mint);
            installRelease.Height=24;
            AutomationProperties.SetAutomationId(installRelease,"relay-updates-install");
            cancelRelease=ActionButton(T("Отменить","Cancel"),delegate{LaterRelease(availableTag);},Soft);
            cancelRelease.Height=24;
            AutomationProperties.SetAutomationId(cancelRelease,"relay-updates-cancel");
            var details=Line(Stack(true,updateStatus,updateInfo),Stack(true,manualRelease,installRelease,cancelRelease),25);
            DrawUpdateStatus();
            return SettingsCard(Stack(false,title,details,options),"relay-settings-updates");
        }


        private TextBlock settingsHealth;
        private Border SettingsCard(UIElement child, string id)
        {
            var card=Box(child,BrushFromHex("#141518"),12,new Thickness(10,4,10,4));
            card.BorderBrush=BrushFromHex("#303237");card.BorderThickness=new Thickness(1);
            card.Margin=new Thickness(1,8,1,0);
            AutomationProperties.SetAutomationId(card,id);
            return card;
        }
        private DockPanel SettingsRow(string caption,FrameworkElement control)
        {
            return Line(Label(caption,13,Ink),control,32);
        }
        private Border SettingsChoices(UniformGrid grid)
        {
            var rail=Box(grid,Paper,9,new Thickness(2));
            rail.VerticalAlignment=VerticalAlignment.Center;
            return rail;
        }
        private Button SettingsChoice(string label,bool active,Action action)
        {
            var b=(StateButton)ActionButton(label,action,active?Ink:Dim,null,1);
            b.UpdateActive(active);
            b.Height=26;b.Padding=new Thickness(4,0,4,0);
            b.Background=active?Layer:Clear;
            return b;
        }
        private Button SettingsCommand(string id,string icon,string title,string hint,Action action,bool key=true)
        {
            var b=ListButton(title,action,Ink);
            b.Height=32;b.HorizontalContentAlignment=HorizontalAlignment.Stretch;b.Padding=new Thickness(1,0,3,0);
            var text=Label(hint,key?11:12,Dim);
            FrameworkElement extra=key && hint!=""?(FrameworkElement)Box(text,Layer,6,new Thickness(7,2,7,2)):text;
            if(hint=="")extra.Visibility=Visibility.Collapsed;
            extra.VerticalAlignment=VerticalAlignment.Center;
            b.Content=Line(Prefix(Glyph(icon,Dim,16),Label(title,13,Ink,true),8),extra,28);
            AutomationProperties.SetAutomationId(b,id);
            AutomationProperties.SetHelpText(b,hint);
            return b;
        }
        private void SettingsPanel()
        {
            var panel=Stack(false);
            panel.Children.Add(SettingsRow(T("Поверх других окон","Always on top"),
                Switch(_isPinned,TogglePin,T("Поверх других окон","Always on top"))));
            panel.Children.Add(SettingsRow(T("Уведомлять о задачах дольше 20 с","Notify for requests over 20s"),
                Switch(_notifyEnabled,delegate{_notifyEnabled=!_notifyEnabled;SavePrefs();Build();},T("Уведомления о длинных задачах","Long request notifications"))));
            panel.Children.Add(SettingsRow(T("Анимации виджета","Widget animations"),
                Switch(Motion,delegate{motionPreference=!Motion;SavePrefs();Build();},T("Анимации виджета","Widget animations"))));
            panel.Children.Add(SettingsRow(T("Персонаж на панели","Show companion"),
                Switch(companion,delegate{companion=!companion;SavePrefs();Build();},T("Персонаж на панели","Show companion"))));
            var languages=new UniformGrid{Rows=1,Columns=2,Width=narrowDisplay?100:146};
            foreach(string value in new string[]{"ru","en"}) {
                string lang=value;
                var button=SettingsChoice(narrowDisplay?lang.ToUpperInvariant():lang=="ru"?"Русский":"English",lang==_lang,delegate{
                    if(_lang==lang)return;
                    _lang=lang;SavePrefs();
                    if(_trayIcon!=null){DisposeTray();SetupTray();UpdateTrayVisibility();}Build();
                });
                AutomationProperties.SetAutomationId(button,"relay-language-"+lang);
                languages.Children.Add(button);
            }
            panel.Children.Add(SettingsRow(T("Язык интерфейса","Language"),SettingsChoices(languages)));
            var dock=new UniformGrid{Rows=1,Columns=3,Width=narrowDisplay?171:202};
            foreach(string value in new string[]{"top","top-right","right"}) {
                string pos=value;
                var b=SettingsChoice(pos=="top"?T("Сверху","Top"):pos=="right"?T("Справа","Right"):T("В углу","Corner"),!_hasCustomPos && pos==_dock,delegate{
                    if(!_hasCustomPos && pos==_dock)return;
                    _dock=pos;_hasCustomPos=false;expandedAnchor=null;SavePrefs();Build();});
                dock.Children.Add(b);
            }
            panel.Children.Add(SettingsRow(T("Положение","Position"),SettingsChoices(dock)));
            body.Children.Add(SettingsCard(panel,"relay-settings-panel"));
            body.Children.Add(UpdateSettings());

            var bridge=Stack(false);
            settingsHealth=Label("",12,Soft,true);
            bridge.Children.Add(Line(Label(T(narrowDisplay?"Тайм-аут":"Тайм-аут без активности","Idle timeout"),13,Ink),settingsHealth,34));
            times=new Button[4];int k=0;
            var opts=new UniformGrid{Rows=1,Columns=4};
            foreach(int n in new int[]{60,180,300,600}) {
                int sec=n;var b=SettingsChoice(n/60+T(" мин"," min"),false,delegate{Post("/config","idle_timeout",sec);});
                times[k++]=b;opts.Children.Add(b);
            }
            var rail=SettingsChoices(opts);rail.Margin=new Thickness(0,0,0,5);bridge.Children.Add(rail);
            body.Children.Add(SettingsCard(bridge,"relay-settings-bridge"));

            var actions=Stack(false);
            actions.Children.Add(SettingsCommand("relay-journal","stream",T("Журнал Relay","Relay log"),"Ctrl + L",delegate{OpenRelayJournal(true);}));
            actions.Children.Add(SettingsCommand("relay-hide-tray","hide",T("Скрыть в трей","Hide in tray"),"Ctrl + Shift + M",delegate{_win.Hide();}));
            // Exit closes only the widget. It never cancels running bridge requests.
            actions.Children.Add(SettingsCommand("relay-close-widget","close",T("Закрыть виджет","Close widget"),
                narrowDisplay?T("Мост останется","Relay stays on"):T("Мост продолжит работать","Relay stays running"),CloseWidget,false));
            body.Children.Add(SettingsCard(actions,"relay-settings-actions"));
        }

        // This inspector is not a second Relay board. No paths, messages, launches,
        // read receipts or permission payloads flow into or out of these rows.
        public bool StartHarnesses, StartHarnessQuotas, IsHarnessLivePreview;
        private bool UseDemoFixtures {get{return _demoMode && !IsHarnessLivePreview;}}
        private bool harnessView, harnessFromSettings, overviewPending, focusPending;
        private long nextOverview;
        private int harnessLimit;
        private string harnessKey="", harnessId="", harnessReply="", harnessRoute="";
        private StackPanel harnessHost;
        private Dictionary<string,object> harnessData;
        private TextBlock harnessEvidence;
        private bool AtHarnesses {get{return _isExpanded && _showSettings && harnessView;}}
        private void OpenHarnesses()
        {
            if(AtHarnesses || (!IsHome && !_showSettings))return;
            harnessFromSettings=_showSettings;
            _showSettings=harnessView=true;
            Build();
        }
        private bool quotaCapabilityChecked,quotaCapabilityPending;
        private long nextQuotaCapability;
        private readonly HashSet<string> missingQuotaClis=new HashSet<string>(StringComparer.Ordinal);
        private readonly HashSet<string> presentQuotaClis=new HashSet<string>(StringComparer.Ordinal);
        private readonly HashSet<string> cliHintApps=new HashSet<string>(StringComparer.Ordinal);
        private void AcceptQuotaCapabilities(Dictionary<string,object> result)
        {
            // Unknown does not establish absence. For a new unreadable result,
            // restore a neutral icon instead of reusing an old installation offer.
            missingQuotaClis.Clear();presentQuotaClis.Clear();cliHintApps.Clear();
            var rows=GetList(result,"capabilities");
            foreach(var client in HeaderQuotaClients){
                var matches=rows.FindAll(row=>GetStr(row,"client","")==client);
                if(matches.Count!=1)continue;
                string cli=GetStr(matches[0],"cli","");
                if(cli=="present")presentQuotaClis.Add(client);
                if(cli!="missing")continue;
                object desktop;
                missingQuotaClis.Add(client);headerQuotas.Remove(client);
                if(matches[0].TryGetValue("desktop",out desktop) && true.Equals(desktop))cliHintApps.Add(client);
            }
        }
        private void PollQuotaCapabilities()
        {
            // One metadata-only probe on the visible Home screen. A visible
            // quota page can recheck later (e.g. after the user installs a CLI).
            // No provider process is launched by this adapter operation.
            if(UseDemoFixtures || !_win.IsVisible || _closing || folding || !(IsHome || AtHarnessQuotas) ||
                IsHome && quotaCapabilityChecked || quotaCapabilityPending || harnessQuotaPending ||
                watch.ElapsedMilliseconds<nextQuotaCapability)return;
            quotaCapabilityPending=true;quotaCapabilityChecked=true;
            Adapter(new Dictionary<string,object>{{"op","harness_quota_capabilities"}},delegate(Dictionary<string,object> result){
                quotaCapabilityPending=false;nextQuotaCapability=watch.ElapsedMilliseconds+60000;
                AcceptQuotaCapabilities(result);
                if(!_win.IsVisible || _closing || folding)return;
                if(AtHarnessQuotas){DrawHarnessQuotas();PollHarnessQuotas();}
                else if(IsHome)PaintQuotaTab();
            });
        }
        private Border QuotaCliHint(string client)
        {
            if(!cliHintApps.Contains(client))return null;
            var title=Prefix(Logo(client,16),Label(client+" · "+T("Квоты через CLI","Quotas via CLI"),12,Soft),7);
            var guide=ActionButton(T("Инструкция ↗","Guide ↗"),delegate{OpenQuotaCliGuide(client);},Sky,
                client+" · "+T("Официальная инструкция по CLI","Official CLI guide"));
            guide.Height=25;
            AutomationProperties.SetAutomationId(guide,"relay-quota-cli-guide-"+client.ToLowerInvariant());
            AutomationProperties.SetHelpText(guide,T("Установка CLI не обязательна. Откроется справка производителя.",
                "The CLI is optional. Opens the provider's official guide."));
            return SettingsCard(Line(title,guide,31),"relay-quota-cli-hint-"+client.ToLowerInvariant());
        }
        private void OpenQuotaCliGuide(string client)
        {
            if(_demoMode || !_win.IsVisible || !AtHarnessQuotas || !cliHintApps.Contains(client))return;
            string page=client=="Codex"?"https://developers.openai.com/codex/cli/":
                client=="Antigravity"?"https://antigravity.google/docs/cli/getting-started?app=antigravity":"";
            if(page=="")return;
            try{using(Process.Start(new ProcessStartInfo(page){UseShellExecute=true})){}}
            catch {Notice(T("Не удалось открыть инструкцию","Could not open the guide"));Refresh();}
        }

        private bool harnessQuotaView, harnessQuotaPending, harnessQuotaDirty;
        private long nextHarnessQuota, firstQuotaReset;
        private Dictionary<string,object> harnessQuotaData;
        private bool AtHarnessQuotas {get{return AtHarnesses && harnessQuotaView;}}
        private void OpenHarnessQuotas()
        {
            if(!AtHarnesses || harnessQuotaView)return;
            harnessQuotaView=true;Build();
        }
        private Button HarnessQuotaButton()
        {
            var title=T("Квоты харнессов","Harness quotas");
            var b=ListButton(title,OpenHarnessQuotas,Ink);
            b.Height=36;b.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            b.Padding=new Thickness(3,0,3,0);
            var marks=Stack(true);
            if(!narrowDisplay)foreach(string client in new[]{"Codex","Antigravity","OpenCode","T3"}){
                var mark=Logo(client,17);mark.Margin=new Thickness(0,0,9,0);
                marks.Children.Add(mark);
            }
            marks.Children.Add(Glyph("next",Dim,15));
            b.Content=Line(Label(title,13,Ink,true),marks,30);
            AutomationProperties.SetAutomationId(b,"relay-harnesses-quotas");
            return b;
        }
        private void HarnessPanel()
        {
            harnessHost=Stack(false);
            AutomationProperties.SetAutomationId(harnessHost,"relay-harnesses-panel");
            if(UseDemoFixtures){
                var demo=Label(T("Демо  ·  Пример данных","Demo  ·  Sample data"),12,Amber,true);
                demo.Margin=new Thickness(3,4,0,0);body.Children.Add(demo);
            }
            if(!harnessQuotaView)
                body.Children.Add(SettingsCard(HarnessQuotaButton(),"relay-harnesses-quotas-link"));
            body.Children.Add(harnessHost);
            if(harnessQuotaView){HarnessQuotaPanel();return;}
            harnessLimit=20;nextOverview=0;
            if(!UseDemoFixtures) {
                harnessHost.Children.Add(SettingsCard(Label(T("Читаю сеансы…","Reading sessions…"),13,Dim),"relay-harnesses-loading"));
                PollHarnesses();return;
            }
            harnessData=_json.DeserializeObject(@"{
                ""sessions"":[
                  {""client"":""Codex"",""id"":""019acdef-1111-7000-8000-300001abcdef"",""state"":""running""},
                  {""client"":""OpenCode"",""id"":""ses_demo3b10a7"",""provider"":""opencode"",""model"":""deepseek-v4.1-flash"",""state"":""running""},
                  {""client"":""T3"",""id"":""demo671c21"",""provider"":""codex"",""model"":""gpt-5"",""state"":""running""},
                  {""client"":""Antigravity"",""id"":""demo7a3b8c"",""provider"":"""",""model"":"""",""state"":""idle""},
                  {""client"":""T3"",""id"":""demo782fa4"",""provider"":""multitool-opencode"",""model"":""deepseek-v4-flash"",""state"":""done""}],
                ""apps"":[{""client"":""Antigravity"",""kind"":""app"",""installed"":true,""running"":true}],
                ""issues"":[],""warnings"":[]}") as Dictionary<string,object>;
            int i=0;
            foreach(var row in GetList(harnessData,"sessions"))row["updated"]=NowMs-120000*i++;
            DrawHarnesses();
        }
        private void PollHarnesses()
        {
            if(AtHarnessQuotas){PollQuotaCapabilities();PollHarnessQuotas();return;}
            // One request in flight, only while on screen. Do not let a late
            // adapter response replace a newer page, or keep stale jobs "running".
            if(UseDemoFixtures || (!AtHarnesses && !IsHome) || !_win.IsVisible || _closing || folding ||
                overviewPending || watch.ElapsedMilliseconds<nextOverview)return;
            overviewPending=true;
            int version=generation;
            Adapter(new Dictionary<string,object>{{"op","harness_overview"}},delegate(Dictionary<string,object> result){
                overviewPending=false;
                if(_closing)return;
                nativeBoard=result!=null && result.ContainsKey("sessions") && result["sessions"] is IList?result:null;
                nextOverview=watch.ElapsedMilliseconds+(nativeBoard==null?12000:6000);
                if(!_win.IsVisible || folding)return;
                if(IsHome)DrawCards();
                else if(AtHarnesses && !AtHarnessQuotas && generation==version){
                    harnessData=nativeBoard;DrawHarnesses();
                }
            });
        }
        private void HarnessQuotaPanel()
        {
            AutomationProperties.SetAutomationId(harnessHost,"relay-harness-quotas-panel");
            if(UseDemoFixtures){
                harnessQuotaData=_json.DeserializeObject(@"{
                    ""providers"":[
                      {""client"":""Codex"",""status"":""available"",""windows"":[
                        {""remaining"":68,""minutes"":300},{""remaining"":23,""minutes"":10080}]},
                      {""client"":""Antigravity"",""status"":""available"",""windows"":[
                        {""label"":""Gemini"",""remaining"":84,""minutes"":300},
                        {""label"":""Claude/GPT"",""remaining"":0,""minutes"":300}]},
                      {""client"":""OpenCode"",""status"":""unsupported""},
                      {""client"":""T3"",""status"":""unsupported""}]}") as Dictionary<string,object>;
                foreach(var provider in GetList(harnessQuotaData,"providers"))
                    foreach(var window in GetList(provider,"windows"))
                        window["resets"]=NowMs/1000+(GetInt(window,"minutes",0)==300?7200:259200);
                AcceptHeaderQuotas(harnessQuotaData,NowMs);
                DrawHarnessQuotas();return;
            }
            PollQuotaCapabilities();
            if(!harnessQuotaPending && watch.ElapsedMilliseconds<nextHarnessQuota)DrawHarnessQuotas();
            else {
                harnessHost.Children.Add(SettingsCard(Label(T("Читаю квоты…","Reading quotas…"),13,Dim),"relay-harness-quota-loading"));
                PollHarnessQuotas();
            }
        }
        private void PollHarnessQuotas()
        {
            if(UseDemoFixtures || !AtHarnessQuotas || !_win.IsVisible || _closing || folding)return;
            if(harnessQuotaDirty || (firstQuotaReset>0 && NowMs/1000>=firstQuotaReset))DrawHarnessQuotas();
            // Navigation, visibility changes and repeated ticks share one in-flight
            // request and a one-minute, in-memory cooldown, including failed reads.
            if(quotaCapabilityPending || harnessQuotaPending || watch.ElapsedMilliseconds<nextHarnessQuota)return;
            harnessQuotaPending=true;nextHarnessQuota=watch.ElapsedMilliseconds+60000;
            Adapter(new Dictionary<string,object>{{"op","harness_quotas"}},delegate(Dictionary<string,object> result){
                harnessQuotaPending=false;
                harnessQuotaData=result;harnessQuotaDirty=true;
                AcceptHeaderQuotas(result,NowMs);
                if(!_win.IsVisible || _closing || folding)return;
                if(AtHarnessQuotas)DrawHarnessQuotas();
                else if(IsHome)PaintQuotaTab();
            });
        }
        private string QuotaPeriod(int minutes)
        {
            if(minutes<=0)return "";
            if(minutes%1440==0)return (minutes/1440)+T(" дн.","d");
            if(minutes%60==0)return (minutes/60)+T(" ч","h");
            return minutes+T(" мин"," min");
        }
        private FrameworkElement HarnessQuotaWindow(Dictionary<string,object> row,bool restricted)
        {
            object raw;
            var remaining=row.TryGetValue("remaining",out raw)?QuotaValue(raw):null;
            if(!remaining.HasValue)return null;
            string label=GetStr(row,"label",""), period=QuotaPeriod(GetInt(row,"minutes",0));
            if(period!="")label+=(label==""?"":"  ·  ")+period;
            if(label=="")label=T("Лимит","Limit");
            long reset;
            var info=Stack(false,Label(label,13,Soft,true));
            if(Int64.TryParse(GetStr(row,"resets",""),out reset) && reset>0 && reset<=253402300799L){
                if(reset<=NowMs/1000)return null;
                if(firstQuotaReset==0 || reset<firstQuotaReset)firstQuotaReset=reset;
                var time=new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc).AddSeconds(reset).ToLocalTime();
                string pattern=time.Date==DateTime.Today?"HH:mm":T("dd.MM  HH:mm","MMM d  HH:mm");
                info.Children.Add(Label(T("Сброс: ","Resets: ")+time.ToString(pattern,CultureInfo.InvariantCulture),11,Dim));
            }
            info.VerticalAlignment=VerticalAlignment.Center;
            string value=remaining>0 && remaining<1?"<1%":remaining>99 && remaining<100?">99%":QuotaText(remaining);
            var meter=Stack(true,Label(value,13,restricted?Dim:QuotaColor(remaining),true));
            meter.Margin=new Thickness(8,0,0,0);
            if(!restricted){
                var ring=QuotaRing(remaining,20);ring.Margin=new Thickness(5,0,0,0);meter.Children.Add(ring);
            }
            var line=Line(info,meter,info.Children.Count>1?40:29);
            line.Margin=new Thickness(27,0,0,3);
            return line;
        }
        private Border HarnessQuotaCard(string client,Dictionary<string,object> provider)
        {
            string status=GetStr(provider,"status","unavailable");
            bool restricted=status=="restricted";
            var rows=Stack(false);
            if(restricted || status=="available")
                foreach(var record in GetList(provider,"windows")){
                    var line=HarnessQuotaWindow(record,restricted);
                    if(line!=null)rows.Children.Add(line);
                }
            if(rows.Children.Count==0)return null;
            string caption=restricted?T("Доступ ограничен","Access restricted"):"";
            string source=client=="OpenCode" && (status=="available" || restricted)?" Go":
                (client=="Codex" || client=="Antigravity") && status!="not_configured"?" CLI":"";
            var name=Prefix(Logo(client,19),Label(client+source,13,Ink,true));
            var head=Line(name,Label(caption==""?T("Остаток","Remaining"):narrowDisplay?"":caption,12,restricted?Amber:Dim,restricted),34);
            if(narrowDisplay && caption!=""){
                var notice=Paragraph(caption,12,restricted?Amber:Dim);
                notice.Margin=new Thickness(27,-2,0,6);rows.Children.Insert(0,notice);
            }
            return SettingsCard(Stack(false,head,rows),"relay-harness-quota-"+client.ToLowerInvariant());
        }
        private string multiToolQuotaKey="";
        private Dictionary<string,object> MultiToolQuotaProvider()
        {
            var projected=new List<Dictionary<string,object>>();
            var now=NowMs;
            foreach(var id in new[]{Quota41,Quota4}){
                var value=WindowQuota(windowQuotas,id,now);
                if(value.HasValue)projected.Add(new Dictionary<string,object>{{"label",QuotaLabel(id)},{"remaining",value.Value}});
            }
            return new Dictionary<string,object>{{"status","available"},{"windows",projected.ToArray()}};
        }
        private string MultiToolQuotaKey(){return _json.Serialize(MultiToolQuotaProvider());}
        private sealed class HeaderQuota
        {
            public double Percent;
            public long Observed,Reset;
        }
        private static readonly string[] HeaderQuotaClients={"Codex","Antigravity"};
        private readonly Dictionary<string,HeaderQuota> headerQuotas=new Dictionary<string,HeaderQuota>(StringComparer.Ordinal);
        private void AcceptHeaderQuotas(Dictionary<string,object> response,long now)
        {
            // This is fed by the explicit quota page only. No app-server or CLI
            // invocation is allowed from painting or hovering the Home header.
            var providers=GetList(response,"providers");
            foreach(string client in HeaderQuotaClients){
                var candidates=providers.FindAll(p=>GetStr(p,"client","")==client);
                if(candidates.Count==0)continue;
                if(candidates.Count!=1){headerQuotas.Remove(client);continue;}
                var provider=candidates[0];string status=GetStr(provider,"status","");
                if(status=="unavailable")continue; // The unrelated provider may still be current.
                headerQuotas.Remove(client); // Explicit loss of access is not a transient read error.
                if(status!="available")continue;
                var windows=GetList(provider,"windows").FindAll(w=>MeasuredCount(w,"minutes",1)==300 &&
                    (client!="Antigravity" || GetStr(w,"label","")=="Gemini"));
                if(windows.Count!=1)continue;
                var row=windows[0];object raw;
                if(!row.TryGetValue("remaining",out raw) || !(raw is int || raw is long || raw is double || raw is decimal))continue;
                var pct=QuotaValue(raw);
                long reset=Stamp(row,"resets");
                if(!pct.HasValue || reset<0 || reset>253402300799 || reset>0 && reset<=now/1000)continue;
                // A real measured window after discovery is newer evidence than "missing".
                missingQuotaClis.Remove(client);cliHintApps.Remove(client);presentQuotaClis.Add(client);
                headerQuotas[client]=new HeaderQuota{Percent=pct.Value,Observed=now,Reset=reset};
            }
        }
        private double? HeaderQuotaPercent(string client,long now)
        {
            HeaderQuota value;
            if(!headerQuotas.TryGetValue(client,out value))return null;
            if(now<value.Observed || now-value.Observed>120000 ||
                value.Reset>0 && now/1000>=value.Reset)return null;
            return value.Percent;
        }
        private void PaintQuotaTab()
        {
            if(quotasTab==null)return;
            var now=NowMs;
            var codex=HeaderQuotaPercent("Codex",now);var gemini=HeaderQuotaPercent("Antigravity",now);
            bool showCodex=!missingQuotaClis.Contains("Codex"),showGemini=!missingQuotaClis.Contains("Antigravity");
            var key=showCodex+"|"+codex+"|"+showGemini+"|"+gemini;
            if(key.Equals(quotasTab.Tag))return;
            quotasTab.Tag=key;
            string name=T("Квоты","Quotas");
            var marks=Stack(true);
            if(showCodex){
                marks.Children.Add(BrandedQuotaRing("Codex",codex));
                name+=" · Codex · "+QuotaPeriod(300)+": "+MeasuredQuotaText(codex,true);
            }
            if(showGemini){
                var mark=BrandedQuotaRing("Antigravity",gemini);
                if(showCodex)mark.Margin=new Thickness(3,0,0,0);
                marks.Children.Add(mark);
                name+=" · Antigravity Gemini · "+QuotaPeriod(300)+": "+MeasuredQuotaText(gemini,true);
            }
            if(!showCodex && !showGemini){
                var mark=Glyph("gauge",homeQuota?Ink:Dim,18);
                mark.IsHitTestVisible=false;marks.Children.Add(mark);
            }
            quotasTab.Content=marks;
            AutomationProperties.SetName(quotasTab,name);
            AutomationProperties.SetHelpText(quotasTab,T("Откройте «Квоты», чтобы загрузить значения.","Open Quotas to load the values."));
        }

        private void DrawHarnessQuotas()
        {
            if(homeQuota)PaintQuotaTab();
            if(harnessHost==null)return;
            firstQuotaReset=0;harnessQuotaDirty=false;
            harnessHost.Children.Clear();
            var providers=GetList(harnessQuotaData,"providers");
            if(homeQuota){
                multiToolQuotaKey=MultiToolQuotaKey();
                var multi=HarnessQuotaCard("MultiTool",MultiToolQuotaProvider());
                if(multi!=null)harnessHost.Children.Add(multi);
            }
            if(providers.Count==0 && cliHintApps.Count==0 && presentQuotaClis.Count==0){
                harnessHost.Children.Add(SettingsCard(Paragraph(harnessQuotaPending || quotaCapabilityPending?
                    T("Читаю квоты…","Reading quotas…"):T("Не удалось получить квоты. Повторю через минуту.",
                    "Quotas unavailable. Retrying in a minute."),13,Dim),"relay-harness-quota-error"));
                return;
            }
            foreach(string client in new[]{"Codex","Antigravity","OpenCode","T3"}){
                var provider=providers.Find(p=>GetStr(p,"client","")==client);
                var card=missingQuotaClis.Contains(client)?null:HarnessQuotaCard(client,provider);
                if(card!=null)harnessHost.Children.Add(card);
                else if(presentQuotaClis.Contains(client)){
                    var owner=Prefix(Logo(client,16),Label(client,12,Soft),7);
                    var label=harnessQuotaPending || quotaCapabilityPending || watch.ElapsedMilliseconds>=nextHarnessQuota?
                        T("Загрузка…","Loading…"):T("Квота недоступна","Quota unavailable");
                    harnessHost.Children.Add(SettingsCard(Line(owner,Label(label,12,Dim),31),
                        "relay-quota-cli-unavailable-"+client.ToLowerInvariant()));
                }
            }
            foreach(var client in HeaderQuotaClients){
                var hint=QuotaCliHint(client);
                if(hint!=null)harnessHost.Children.Add(hint);
            }
            if(harnessHost.Children.Count==0)
                harnessHost.Children.Add(SettingsCard(Paragraph(T("Нет доступных квот. Обновлю через минуту.",
                    "No available quotas. Retrying in a minute."),13,Dim),"relay-harness-quota-empty"));
        }
        private string HarnessProvider(string value)
        {
            switch(value){
                case "multitool-local":case "multitool-opencode":return "MultiTool Relay";
                case "opencode":return "OpenCode";
                case "codex":return "Codex";
                case "":return T("Не указан","Not specified");
                default:return value;
            }
        }
        private string HarnessState(string value)
        {
            switch(value){
                case "ask":return T("Ждёт ответа","Needs input");
                case "running":return T("В работе","Running");
                case "failed":return T("Ошибка","Failed");
                case "done":return T("Готово","Done");
                case "interrupted":return T("Прервано","Interrupted");
                case "idle":return T("В ожидании","Idle");
                default:return T("Нет данных","Unknown");
            }
        }
        private void ShowEvidence(Dictionary<string,object> result)
        {
            if(harnessEvidence==null)return;
            if(GetStr(result,"client","")!="OpenCode" || GetStr(result,"id","")!=harnessId){
                harnessEvidence.Text=harnessReply=T("Ответы недоступны","Responses unavailable");return;
            }
            var who=GetStr(result,"last_response_provider","");
            if(who==""){
                harnessEvidence.Text=harnessReply=T("Провайдер ответа не подтверждён","Response provider unconfirmed");return;
            }
            var was=GetStr(result,"previous_response_provider","");
            string modelId=GetStr(result,"last_response_model","");
            string route=was==""?HarnessProvider(who):HarnessProvider(was)+" → "+HarnessProvider(who);
            harnessEvidence.Text=harnessReply=T("Последний ответ: ","Last response: ")+route+
                (modelId==""?"":"\n"+ShortModel(modelId));
        }
        private void ReadEvidence()
        {
            // Only an explicit OpenCode disclosure reads response attribution.
            // The provider selected in a session is NOT evidence of a handoff.
            if(harnessEvidence==null || harnessId=="" || focusPending)return;
            if(UseDemoFixtures){
                ShowEvidence(new Dictionary<string,object>{{"client","OpenCode"},{"id",harnessId},
                    {"previous_response_provider","multitool-local"},{"last_response_provider","opencode"},
                    {"last_response_model","deepseek-v4.1-flash"}});
                return;
            }
            int version=generation;
            string sid=harnessId, route=harnessRoute;
            focusPending=true;
            Adapter(new Dictionary<string,object>{{"op","kompik_focus"},{"client","OpenCode"},{"id",sid}},
                delegate(Dictionary<string,object> result){
                    focusPending=false;
                    if(!AtHarnesses || !_win.IsVisible || _closing || folding || harnessEvidence==null)return;
                    if(generation==version && sid==harnessId && route==harnessRoute)ShowEvidence(result);
                    else ReadEvidence();
                });
        }
        private FrameworkElement HarnessRow(Dictionary<string,object> item)
        {
            var client=GetStr(item,"client","");
            var id=GetStr(item,"id","");
            var provider=GetStr(item,"provider","");
            var modelId=GetStr(item,"model","");
            var state=GetStr(item,"state","");
            var color=state=="running"?Blue:state=="ask"?Amber:state=="done"?Green:state=="failed"?Rose:Dim;
            bool canInspect=client=="OpenCode" && id.StartsWith("ses_",StringComparison.Ordinal);
            bool expanded=canInspect && harnessId==id;
            var label=client+"   ·   "+id.Substring(Math.Max(0,id.Length-6));
            var detail=provider==""?"":HarnessProvider(provider);
            if(modelId!="")detail+=(detail==""?"":"  ·  ")+ShortModel(modelId);
            if(detail=="")detail=client=="Codex"?T("Локальный сеанс","Local session"):
                T("Модель не указана","Model not reported");
            var stateText=Label(HarnessState(state),12,color,true);
            var age=Label(Age(Stamp(item)),11,Dim);
            stateText.TextAlignment=age.TextAlignment=TextAlignment.Right;
            var end=Stack(false,stateText,age);end.VerticalAlignment=VerticalAlignment.Center;
            end.Margin=new Thickness(8,0,0,0);
            var text=Stack(false,Label(label,13,Ink,true),Label(detail,12,Soft));
            text.VerticalAlignment=VerticalAlignment.Center;
            var line=Line(Prefix(Logo(client,20),text,9),end,45);
            AutomationProperties.SetName(line,label+" · "+detail+" · "+stateText.Text);
            if(!canInspect){line.Margin=new Thickness(4,0,4,0);return line;}
            var row=ListButton("",delegate{
                harnessReply="";harnessId=harnessId==id?"":id;DrawHarnesses();
            },Ink,label+" · "+detail+" · "+stateText.Text+" · "+
                (expanded?T("Свернуть","Collapse"):T("Провайдер последнего ответа","Last response provider")));
            row.Padding=new Thickness(3,0,3,0);row.Height=47;
            row.HorizontalContentAlignment=HorizontalAlignment.Stretch;
            var caret=Glyph(expanded?"up":"down",Dim,15);caret.Margin=new Thickness(5,0,0,0);
            row.Content=Line(line,caret,45);
            AutomationProperties.SetAutomationId(row,"relay-harnesses-focus-"+id);
            if(!expanded)return row;
            harnessEvidence=Paragraph(harnessReply!=""?harnessReply:T("Проверяю ответ…","Checking response…"),12,Mint);
            AutomationProperties.SetAutomationId(harnessEvidence,"relay-harnesses-evidence");
            var evidence=Box(harnessEvidence,Layer,8,new Thickness(10,6,10,6));
            evidence.Margin=new Thickness(3,0,3,6);
            return Stack(false,row,evidence);
        }
        private void DrawHarnesses()
        {
            var rows=GetList(harnessData,"sessions");
            rows.RemoveAll(row=>hidden.Contains(Identity(row)));
            int count=rows.Count;
            if(rows.Count>harnessLimit)rows.RemoveRange(harnessLimit,rows.Count-harnessLimit);
            // A new answer can arrive in the same session, even with the same model.
            // Discard both cached and in-flight evidence for the previous snapshot.
            var selectedRow=rows.Find(row=>GetStr(row,"client","")=="OpenCode" && GetStr(row,"id","")==harnessId);
            if(selectedRow==null)harnessId="";
            var route=selectedRow==null?"":_json.Serialize(selectedRow);
            if(route!=harnessRoute){harnessRoute=route;harnessReply="";}
            var apps=GetList(harnessData,"apps");
            var issues=harnessData!=null && harnessData.ContainsKey("issues")?harnessData["issues"] as IList:null;
            var warnings=harnessData!=null && harnessData.ContainsKey("warnings")?harnessData["warnings"] as IList:null;
            var ages=rows.ConvertAll(row=>Age(Stamp(row)));
            string key=_json.Serialize(new object[]{harnessData==null,apps,rows,count,issues,warnings,harnessId,ages});
            if(harnessKey==key){
                // The last callback may have been discarded while hidden in the tray.
                if(harnessReply=="")ReadEvidence();
                return;
            }
            harnessKey=key;harnessEvidence=null;
            harnessHost.Children.Clear();
            foreach(var app in apps) {
                if(GetStr(app,"client","")!="Antigravity" || GetStr(app,"kind","")!="app")continue;
                object running;
                string state=app.TryGetValue("running",out running) && running is bool?
                    ((bool)running?T("Открыто","Open"):T("Закрыто","Closed")):T("Нет данных","Unknown");
                var status=Line(Prefix(Logo("Antigravity",19),Label("Antigravity",13,Ink,true)),Label(state,12,Soft,true),32);
                var caption=Label(T("Приложение","Application"),12,Dim);
                caption.Margin=new Thickness(27,-3,0,6);
                harnessHost.Children.Add(SettingsCard(Stack(false,status,caption),"relay-harnesses-app"));
            }
            var list=Stack(false);
            list.Children.Add(Line(Label(T("Сеансы","Sessions")+(harnessData==null?"":"  ·  "+count),13,Ink,true),
                Label(T("Только просмотр","Read only"),12,Dim),31));
            var unavailable=new List<string>();
            if(issues!=null)foreach(object issue in issues)if(issue is string)unavailable.Add((string)issue);
            if(harnessData==null || unavailable.Count>0 || (warnings!=null && warnings.Count>0)){
                string reason=harnessData==null?T("Не удалось загрузить сеансы. Повторю автоматически.","Could not load sessions. Retrying automatically."):
                    unavailable.Count>0?T("Нет связи: ","Unavailable: ")+String.Join(", ",unavailable):
                    T("Часть данных недоступна","Some data is unavailable");
                list.Children.Add(Paragraph(reason,12,Amber));
            }
            if(harnessData!=null && count==0)list.Children.Add(Label(T("Нет видимых сеансов","No visible sessions"),13,Dim));
            foreach(var item in rows)list.Children.Add(HarnessRow(item));
            if(count>rows.Count)list.Children.Add(ListButton(T("Показать ещё","Show more"),delegate{harnessLimit+=20;DrawHarnesses();},Mint));
            harnessHost.Children.Add(SettingsCard(list,"relay-harnesses-sessions"));
            if(harnessReply=="")ReadEvidence();
        }

        private Button Switch(bool on,Action click,string name)
        {
            var b=(StateButton)ActionButton("",click,Ink,name,2); b.UpdateActive(on);
            b.Padding=new Thickness(0);b.Width=43;
            var thumb=new Ellipse{Width=14,Height=14,Fill=on?Paper:Ink,HorizontalAlignment=on?HorizontalAlignment.Right:HorizontalAlignment.Left};
            var track=Box(thumb,on?Mint:Edge,11,new Thickness(3));track.Width=35;
            b.Content=track;return b;
        }

        [DllImport("user32.dll")] private static extern bool DestroyIcon(IntPtr icon);
        private static Gdi.Bitmap TrayBitmap(FrameworkElement visual,int width,int height,double scale)
        {
            var size=new Size(width/scale,height/scale);
            visual.Measure(size);visual.Arrange(new Rect(size));visual.UpdateLayout();
            var bitmap=new RenderTargetBitmap(width,height,96*scale,96*scale,PixelFormats.Pbgra32);
            bitmap.Render(visual);
            var image=new Gdi.Bitmap(width,height,Gdi.Imaging.PixelFormat.Format32bppPArgb);
            var data=image.LockBits(new Gdi.Rectangle(0,0,width,height),Gdi.Imaging.ImageLockMode.WriteOnly,image.PixelFormat);
            try {bitmap.CopyPixels(Int32Rect.Empty,data.Scan0,data.Stride*height,data.Stride);}
            finally {image.UnlockBits(data);}
            return image;
        }
        private Gdi.Icon TrayMark()
        {
            // Rasterize the same green mascot with centered eyes and no WPF clock.
            using(var img=TrayBitmap(Beacon(true,false,false),60,60,2)){
                var h=img.GetHicon();
                try {using(var temp=Gdi.Icon.FromHandle(h))return (Gdi.Icon)temp.Clone();}
                finally {DestroyIcon(h);}
            }
        }
        private StackPanel Graph(int count,double height)
        {
            var chart=Stack(true); chart.Height=height;
            bars=new Rectangle[count];
            for(int i=0;i<count;i++) {
                var bar=new Rectangle {Width=3,Height=3,RadiusX=1.5,RadiusY=1.5,Margin=new Thickness(1,0,1,0),
                    VerticalAlignment=VerticalAlignment.Center,Fill=i<count*2/3?Lavender:Mint,Opacity=.52+.48*i/count};
                chart.Children.Add(bar); bars[i]=bar;
            }
            return chart;
        }
        private void PaintRate(double height)
        {
            double peak=1;
            foreach(double sample in samples) peak=Math.Max(peak,sample);
            for(int i=0;i<bars.Length;i++) {
                double h=3+height*samples[samples.Length-bars.Length+i]/peak;
                if (Math.Abs(bars[i].Height-h)<.1) continue;
                if (Motion && _win.IsVisible && busy)
                    bars[i].BeginAnimation(FrameworkElement.HeightProperty,new DoubleAnimation(h,TimeSpan.FromMilliseconds(240)){
                        EasingFunction=new QuadraticEase{EasingMode=EasingMode.EaseOut}});
                else { bars[i].BeginAnimation(FrameworkElement.HeightProperty,null); bars[i].Height=h; }
            }
        }

        // Session operations use a local child process. There is no new network listener.
        public string AdapterPath;
        private Dictionary<string,object> board, focused;
        private bool syncing, acting, streamView, sourceReturn, connectionLost, journalFromSettings;
        private int generation, mutation;
        private string filter="";
        private StackPanel cards;
        private ScrollViewer sessionScroll;
        private long nextSync;
        private void Adapter(Dictionary<string,object> input, Action<Dictionary<string,object>> callback)
        {
            if(_demoMode){
                if(!IsHarnessLivePreview)return;
                string op=GetStr(input,"op","");
                if(op=="harness_quota_capabilities"){if(!IsHome && !AtHarnessQuotas)return;}
                else if(!AtHarnesses || (op!="harness_overview" && op!="harness_quotas" && op!="kompik_focus"))return;
            }
            ThreadPool.QueueUserWorkItem(delegate {
                var json=new JavaScriptSerializer {MaxJsonLength=16777216};
                Dictionary<string,object> result=null;
                try {
                    var runtime=json.DeserializeObject(File.ReadAllText(System.IO.Path.Combine(_rootDir,"runtime.json"))) as Dictionary<string,object>;
                    var psi=new ProcessStartInfo(GetStr(runtime,"python","python.exe"),"-I -B \""+AdapterPath+"\""){
                        CreateNoWindow=true,UseShellExecute=false,RedirectStandardInput=true,RedirectStandardOutput=true,
                        RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,WorkingDirectory=_rootDir};
                    using(var p=Process.Start(psi)) {
                        var output=p.StandardOutput.ReadToEndAsync();
                        p.BeginErrorReadLine();
                        byte[] raw=Encoding.UTF8.GetBytes(json.Serialize(input));
                        p.StandardInput.BaseStream.Write(raw,0,raw.Length); p.StandardInput.Close();
                        if(!p.WaitForExit(45000)) {p.Kill();throw new TimeoutException();}
                        result=json.DeserializeObject(output.Result) as Dictionary<string,object>;
                    }
                } catch { }
                if(!_closing) _win.Dispatcher.BeginInvoke(new Action(delegate{callback(result);}));
            });
        }
        private void Sync()
        {
            if(syncing || _demoMode || acting) return;
            syncing=true;
            int version=mutation;
            Adapter(new Dictionary<string,object>{{"op","list"}},delegate(Dictionary<string,object> result) {
                syncing=false;
                if(version!=mutation){nextSync=0;return;}
                bool active=busy || GetList(result,"sessions").Exists(x=>GetStr(x,"state","")=="running");
                nextSync=watch.ElapsedMilliseconds+(active?3000:desktop?6000:12000);
                syncFailed=result==null || !result.ContainsKey("sessions");
                if(!syncFailed)AcceptSnapshot(result);
                if(!syncFailed && GetList(board,"sessions").Exists(x=>GetStr(x,"state","")=="ask"))
                    nextSync=watch.ElapsedMilliseconds+4000;
                if(IsHome)DrawCards();
                if(AtDetail && !syncFailed && !acting) {
                    bool found=false;
                    foreach(var candidate in GetList(board,"sessions")) {
                        if(GetStr(candidate,"id","")!=GetStr(focused,"id","") ||
                            GetStr(candidate,"client","")!=GetStr(focused,"client",""))continue;
                        found=true;
                        string old=GetStr(focused,"state",""), state=GetStr(candidate,"state","");
                        // Never replace the displayed approval underneath a pointer.
                        if(old=="ask") {
                            if(state!="ask" || GetStr(GetDict(candidate,"request"),"id","")!=GetStr(GetDict(focused,"request"),"id","")) {
                                SetDecisionState(false);
                                Notice(T("Запрос изменился. Вернитесь к списку.","Request changed. Return to sessions."));
                            }
                        } else if(state=="ask") {focused=candidate; Build();}
                        else {
                            bool changed=GetStr(focused,"updated","")!=GetStr(candidate,"updated","") ||
                                IsResult(candidate) && (old!=state || ResultStamp(focused)!=ResultStamp(candidate) ||
                                    GetStr(focused,"preview","")!=GetStr(candidate,"preview",""));
                            if(changed || old=="running" || state=="running") {
                                if(GetStr(focused,"path","")==GetStr(candidate,"path","") && GetStr(focused,"model","")==GetStr(candidate,"model","")) {
                                    focused=candidate;ReadMessages();
                                } else Notice(T("Проект или модель изменились. Откройте диалог заново.","Project or model changed. Reopen this chat."));
                            }
                        }
                        break;
                    }
                    if(!found && GetDict(focused,"request")!=null) {
                        SetDecisionState(false);
                        Notice(T("Запрос недоступен. Вернитесь к списку.","Request unavailable. Return to sessions."));
                    }
                }
                Refresh();
            });
        }

        private Button Primary(string text,Action act)
        {
            var b=ActionButton(text,act,Paper);
            b.Background=Ink; b.FontSize=13; return b;
        }
        private TextBox Field(double height)
        {
            return new TextBox{Background=Paper,Foreground=Ink,CaretBrush=Ink,FontSize=14,BorderThickness=new Thickness(0),
                SelectionBrush=Accent,Padding=new Thickness(8,6,6,4),Height=height,TextWrapping=TextWrapping.Wrap,
                VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};
        }

        private string Age(long stamp)
        {
            if(stamp<=0 || stamp>253402300799000)return "";
            var date=new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc).AddMilliseconds(stamp).ToLocalTime();
            int minutes=(int)(DateTime.Now-date).TotalMinutes;
            if(minutes<1)return T("сейчас","now");
            if(minutes<60)return minutes+T(" мин","m");
            if(minutes<1440)return minutes/60+T(" ч","h");
            return date.ToString("dd MMM",CultureInfo.GetCultureInfo(_lang=="ru"?"ru-RU":"en-US"));
        }
        private string ActionName(Dictionary<string,object> item)
        {
            string k=GetStr(item,"kind","");
            switch(k) {
                case "bash":case "shell":case "command":return T("Команда","Command");
                case "file-change":case "edit":return T("Правка","Edit");
                case "question":case "user-input":return T("Вопрос","Question");
                default:return String.IsNullOrEmpty(k)?T("Запрос","Request"):k;
            }
        }
        private string Folder(string path)
        {
            string normalized=path.TrimEnd('\\','/');
            return normalized.Substring(1+Math.Max(normalized.LastIndexOf('\\'),normalized.LastIndexOf('/')));
        }


        // Latest measured context window, not usage billed for a response.
        // This panel is read-only; missing numbers never become 0 or a guessed %.
        private const double ContextExtra=37; // 46 DIP row less 9 DIP of path padding.
        private sealed class ContextStrip
        {
            public string Key;
            public TextBlock Amount,Percent;
            public Border Track,Fill;
        }
        private ContextStrip contextStrip;
        private FrameworkElement ChatContext(Dictionary<string,object> session)
        {
            var row=contextStrip=new ContextStrip{Key=Identity(session)};
            row.Amount=Label(T("Загрузка…","Loading…"),12,Soft);
            row.Percent=Label("",12,Mint,true);
            row.Percent.Margin=new Thickness(8,0,0,0);
            row.Fill=new Border{CornerRadius=new CornerRadius(2),Background=Mint};
            row.Track=Box(row.Fill,Edge,2,new Thickness(0));
            row.Track.Height=4;row.Track.VerticalAlignment=VerticalAlignment.Center;
            row.Track.Visibility=Visibility.Hidden;
            var top=Prefix(Label(T("Контекст","Context"),12,Ink,true),Line(row.Track,row.Percent,18),9);
            var values=Stack(false,top,row.Amount);
            values.Margin=new Thickness(2,0,2,0);
            var line=new Grid{Height=46,IsHitTestVisible=false};
            values.VerticalAlignment=VerticalAlignment.Center;
            line.Children.Add(values);
            AutomationProperties.SetAutomationId(line,"relay-chat-context");
            AutomationProperties.SetAutomationId(row.Amount,"relay-context-amount");
            AutomationProperties.SetAutomationId(row.Percent,"relay-context-percent");
            return line;
        }
        private static int? MeasuredCount(Dictionary<string,object> data,string key,int min)
        {
            object n;
            if(data==null || !data.TryGetValue(key,out n) || !(n is int || n is long))return null;
            long value=Convert.ToInt64(n);
            return value>=min && value<=Int32.MaxValue?(int?)value:null;
        }
        private void UpdateChatContext(Dictionary<string,object> session,Dictionary<string,object> result)
        {
            var row=contextStrip;
            if(!AtDetail || row==null || row.Key!=Identity(session) || row.Key!=Identity(focused) ||
                Stamp(session)!=Stamp(focused) || GetStr(session,"model","")!=GetStr(focused,"model","") ||
                GetStr(session,"path","")!=GetStr(focused,"path",""))return;
            var data=result==null || result.ContainsKey("error")?null:GetDict(result,"context");
            string client=GetStr(session,"client","");
            string source=client=="OpenCode"?"OpenCode":client=="T3"?"T3/OpenCode":null;
            if(source==null || GetStr(data,"source","")!=source)data=null;
            int? used=MeasuredCount(data,"used",0),limit=MeasuredCount(data,"limit",1);
            bool measured=used.HasValue && limit.HasValue;
            string units=T(" ток."," tokens");
            row.Amount.Text=measured?TokenCount(used.Value)+" / "+TokenCount(limit.Value)+units:
                used.HasValue?T("Занято: ","Used: ")+TokenCount(used.Value)+units:
                limit.HasValue?T("Лимит: ","Limit: ")+TokenCount(limit.Value)+units:T("Нет данных","Unavailable");
            AutomationProperties.SetHelpText(row.Amount,T("Контекст последнего замера: ","Last measured context: ")+row.Amount.Text);
            row.Track.Visibility=measured?Visibility.Visible:Visibility.Hidden;
            row.Percent.Text="";
            if(measured){
                double pct=100.0*used.Value/limit.Value;
                row.Percent.Text=pct>0 && pct<1?"<1%":pct>99 && pct<100?">99%":
                    pct>100 && pct<101?">100%":QuotaText(pct);
                row.Fill.Background=row.Percent.Foreground=pct>=90?Rose:pct>=75?Amber:Mint;
                row.Fill.RenderTransform=new ScaleTransform(Math.Min(1,pct/100),1);
            }
        }

        private RichTextBox chat;
        private string rendered="";
        private int readingGeneration=-1,deferredReadGeneration=-1;
        private bool AtDetail {get{return _isExpanded && !_showSettings && !streamView && focused!=null;}}
        private void SessionDetail()
        {
            allowDecision=denyDecision=null;
            var s=focused;
            string source=GetStr(s,"client",""),state=GetStr(s,"state","");
            var req=GetDict(s,"request");
            var title=Paragraph(TitleOf(s),18,Ink);title.FontWeight=FontWeights.SemiBold;title.MaxHeight=54;
            title.Margin=new Thickness(2,8,2,3);body.Children.Add(title);
            var path=Paragraph(GetStr(s,"path",""),12,Soft);
            path.MaxHeight=54;path.Margin=new Thickness(2,0,2,11);body.Children.Add(path);
            if(state=="ask") {
                body.Children.Add(Rule());
                body.Children.Add(Line(Prefix(Glyph("terminal",Amber,17),Label(ActionName(s),14,Amber,true),6),
                    Prefix(Logo(GetStr(s,"model",""),17),Label(ModelName(s),12,Soft),6),42));
                if(req==null) {
                    var msg=Paragraph(T("Откройте "+source+", чтобы проверить действие и дать ответ.",
                        "Open "+source+" to review and answer this request."),14,Ink);
                    msg.Margin=new Thickness(0,6,0,18); body.Children.Add(msg);
                    var openLabel=T("Открыть ","Go to ")+source+"  ↗";
                    var openApp=Primary(openLabel,delegate{JumpSession(s);});
                    openApp.Content=Prefix(Logo(source,17),Label(openLabel,13,Paper,true),6);
                    AutomationProperties.SetAutomationId(openApp,"relay-session-open");body.Children.Add(openApp);
                    return;
                }
                var content=new StringBuilder();
                var resources=req.ContainsKey("resources")?req["resources"] as IList:null;
                if(resources!=null)foreach(var resource in resources)content.AppendLine(Convert.ToString(resource));
                var hint=GetStr(req,"message","");
                if(hint!="")content.AppendLine().AppendLine(hint);
                var metadata=GetDict(req,"metadata");
                if(metadata!=null)foreach(var field in metadata){
                    string value=field.Value as string ?? new JavaScriptSerializer().Serialize(field.Value);
                    if(value!=null && value.Trim()!=content.ToString().Trim()) content.AppendLine().AppendLine(
                        field.Key=="newStr"?T("Новое содержимое","New content"):
                        field.Key=="oldStr"?T("Было","Before"):field.Key=="diffStr"?T("Изменения","Changes"):field.Key).AppendLine(value);
                }
                detail=Field(double.NaN);detail.IsReadOnly=true;
                System.Windows.Automation.AutomationProperties.SetName(detail,T("Детали запроса","Request details"));
                detail.Resources.Add(typeof(ScrollBar),ScrollStyle()); TextBlock.SetLineHeight(detail,21);
                detail.MinHeight=56;detail.MaxHeight=Fit(246,336);
                detail.FontFamily=Mono;detail.Background=Clear;detail.Text=content.ToString().TrimEnd();
                detail.Padding=new Thickness(10,10,10,12);
                body.Children.Add(Box(detail,Paper,9,new Thickness(4)));
                var reject=denyDecision=ActionButton(T("Отклонить","Reject"),delegate{Decide("reject");},Coral);
                reject.Background=Layer;reject.Width=130;reject.Height=35;
                var allow=allowDecision=Primary(T("Разрешить один раз","Allow once"),delegate{Decide("once");});
                allow.Background=Amber; allow.Height=35;allow.Width=205;
                allow.IsEnabled=resources!=null && resources.Count>0 && !acting;
                reject.IsEnabled=!acting;
                allow.Margin=new Thickness(9,0,0,0);
                var choices=Line(Label("",12,Soft),Stack(true,reject,allow),61);
                // Preserve the full-size row; share the actual viewport on narrow displays,
                // including any space the outer scrollbar needs.
                choices.SizeChanged+=delegate{
                    double span=Math.Max(0,Math.Min(335,choices.ActualWidth-allow.Margin.Left));
                    if(span<335)span=Math.Max(0,span-1); // Reserve a device pixel for layout rounding.
                    reject.Width=Math.Floor(span*130/335);
                    allow.Width=span-reject.Width;
                };
                body.Children.Add(choices);
                return;
            }
            // Keep one fixed slot above the transcript. Metadata updates never
            // rebuild the page, change scroll offsets or move the avatar.
            path.Margin=new Thickness(2,0,2,2);
            body.Children.Add(ChatContext(s));
            chat=new RichTextBox{Height=Fit(560,135+ContextExtra),Background=Clear,BorderThickness=new Thickness(0),
                SelectionBrush=Accent,Foreground=Ink,IsReadOnly=true,IsDocumentEnabled=true,IsUndoEnabled=false,FontSize=15,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};
            System.Windows.Automation.AutomationProperties.SetName(chat,T("Диалог сессии","Session conversation"));
            var view=chat;
            Action sizeChat=delegate{
                if(view!=chat)return;
                double reserve=Math.Max(135,86+title.ActualHeight+path.ActualHeight)+ContextExtra+(state=="failed"?24:0);
                var height=Fit(560,reserve);
                if(Math.Abs(view.Height-height)>.5)view.Height=height;
            };
            title.SizeChanged+=delegate{sizeChat();};
            path.SizeChanged+=delegate{sizeChat();};
            view.Loaded+=delegate{sizeChat();};
            view.SelectionChanged+=delegate{ResumeMessages(view);};
            chat.Document.PagePadding=new Thickness(4,7,8,3);
            chat.Resources.Add(typeof(ScrollBar),ScrollStyle());
            body.Children.Add(Rule());
            if(state=="failed"){
                var failed=Label(T("Сессия завершилась ошибкой. Подробности в "+source+".",
                    "The session failed. See "+source+" for details."),12,Rose);
                failed.Margin=new Thickness(2,5,2,4);
                body.Children.Add(failed);
            }
            body.Children.Add(chat);
            rendered="";
            chat.Document.Blocks.Clear();
            chat.Document.Blocks.Add(new Paragraph(new Run(T("Загрузка диалога…","Loading messages…"))){Foreground=Dim});
            ReadMessages();
        }
        private Button thoughtInfo;
        private Popup thoughtPopup;
        private sealed class AnswerHeader
        {
            public string Question,Answer;
            public Block QuestionTail;
            public Expander NativeReasoning;
            public bool Latest;
            public FrameworkElement Icon;
            public DockPanel Model;
            public TextBlock Name,Stats,Branch;
            public string ModelId;
            public Dictionary<string,object> NativeUsage;
        }
        private readonly List<AnswerHeader> answerHeaders=new List<AnswerHeader>();
        private Block ChatModelHeader(Dictionary<string,object> session,string question,Block tail,string answer,bool latest,
            Dictionary<string,object> nativeUsage)
        {
            var h=new AnswerHeader{Question=question,QuestionTail=tail,Answer=NormalizeRelayPrompt(answer),Latest=latest,
                ModelId="",NativeUsage=nativeUsage};
            h.Name=Label("",12,Soft,true);h.Name.TextTrimming=TextTrimming.CharacterEllipsis;
            h.Model=new DockPanel{Height=22};
            h.Model.Children.Add(h.Name);
            h.Stats=Label("",11,Dim);
            h.Stats.Margin=new Thickness(6,0,2,0);
            h.Stats.Visibility=Visibility.Collapsed;
            var line=new WrapPanel{Orientation=Orientation.Horizontal};
            line.Children.Add(h.Model);line.Children.Add(h.Stats);
            h.Branch=Label(latest?GetStr(session,"branch",""):"",12,Dim);
            h.Branch.MaxWidth=narrowDisplay?72:110;
            if(latest)thoughtInfo=ThoughtInfoButton();
            var actions=latest?Stack(true,h.Branch,thoughtInfo):Stack(true);
            answerHeaders.Add(h);
            SetAnswerHeader(h,null);
            return new BlockUIContainer(Line(line,actions,Double.NaN)){
                Margin=new Thickness(0,8,0,2)};
        }
        private void SetAnswerHeader(AnswerHeader h,Dictionary<string,object> entry)
        {
            var model=entry??(h.Latest?focused:null);
            var id=GetStr(model,"model","");
            string title=model==null?T("Ответ","Reply"):ModelName(model);
            if(h.Name.Text!=title)h.Name.Text=title;
            if(h.ModelId!=id){
                if(h.Icon!=null)h.Model.Children.Remove(h.Icon);
                h.Icon=id==""?null:Logo(id,18);
                if(h.Icon!=null){
                    h.Icon.Margin=new Thickness(0,0,6,0);
                    DockPanel.SetDock(h.Icon,Dock.Left);
                    h.Model.Children.Insert(0,h.Icon);
                }
                h.ModelId=id;
            }
            var duration=MeasuredCount(entry,"duration_sec",0)??-1;
            // Trust this response's native measurement, or the existing exact
            // Relay match if the source did not report one. Never add them.
            var usage=h.NativeUsage??ResponseUsage(entry);
            var total=MeasuredCount(usage,"total_tokens",1)??0;
            var input=MeasuredCount(usage,"prompt_tokens",0)??-1;
            var output=MeasuredCount(usage,"completion_tokens",0)??-1;
            string spent=duration<0?"":duration==0?T("<1 с","<1 s"):duration<60?duration+T(" с"," s"):
                (duration/60)+T(" мин "," min ")+(duration%60)+T(" с"," s");
            string tokens=total>0?TokenCount(total)+T(" ток."," tokens"):"";
            string stats=spent!="" && tokens!=""?spent+" · "+tokens:spent+tokens;
            if(h.Stats.Text!=(stats==""?"":"· "+stats))h.Stats.Text=stats==""?"":"· "+stats;
            h.Stats.Visibility=Visible(stats!="");
            h.Branch.Visibility=Visible(stats=="" && h.Branch.Text!="");
            AutomationProperties.SetHelpText(h.Stats,stats==""?"":(spent==""?"":T("Время выполнения: ","Execution time: ")+spent)+
                (tokens==""?"":(spent==""?"":"\n")+T("Токенов всего: ","Total tokens: ")+TokenCount(total)+
                 (input>=0 && output>=0?"\n"+T("Вход: ","Input: ")+TokenCount(input)+"  ·  "+T("Выход: ","Output: ")+TokenCount(output):"")));
        }
        private static Dictionary<string,object> ResponseUsage(Dictionary<string,object> response)
        {
            var usage=GetDict(response,"usage");
            int? total=MeasuredCount(usage,"total_tokens",1),
                input=MeasuredCount(usage,"prompt_tokens",0),output=MeasuredCount(usage,"completion_tokens",0);
            return total.HasValue && input.HasValue && output.HasValue &&
                (long)input.Value+output.Value==total.Value?usage:null;
        }
        private string TokenCount(int value)
        {
            return value.ToString("N0",System.Globalization.CultureInfo.GetCultureInfo(T("ru-RU","en-US")));
        }
        private void UpdateAnswerHeaders(Dictionary<AnswerHeader,Dictionary<string,object>> paired)
        {
            foreach(var h in answerHeaders){
                Dictionary<string,object> found=null;
                paired.TryGetValue(h,out found);
                SetAnswerHeader(h,found);
                // Hide only an exact, already displayed copy on a uniquely paired, completed turn.
                // Keep both when pairing is ambiguous, content differs, or the user opened the original.
                if(h.NativeReasoning!=null){
                    RelayFold mirror;
                    bool duplicate=found!=null && !h.NativeReasoning.IsExpanded &&
                        relayFolds.TryGetValue(RelayStepKey(found),out mirror) && !mirror.Live &&
                        mirror.Prompt.Visibility==Visibility.Collapsed && chat.Document.Blocks.Contains(mirror.Block) &&
                        NormalizeRelayPrompt(mirror.Text.Text)==((TextBlock)h.NativeReasoning.Content).Text;
                    h.NativeReasoning.Visibility=Visible(!duplicate);
                }
            }
        }
        private Button ThoughtInfoButton()
        {
            string name=T("Где рассуждения?","Where is the thinking?");
            var b=ActionButton("",delegate{if(thoughtPopup!=null)thoughtPopup.IsOpen=!thoughtPopup.IsOpen;},Dim,name);
            b.Width=29;b.Height=29;b.Padding=new Thickness(0);b.Visibility=Visibility.Collapsed;
            b.Margin=new Thickness(8,0,0,0);
            b.Content=Glyph("info",Dim,18);
            var note=new TextBlock {Text=T("Для этого чата пока нет связанных рассуждений Relay. Запросы без привязки можно посмотреть в журнале Relay в настройках.",
                    "No Relay reasoning is linked to this chat yet. Unlinked requests are available in the Relay log in Settings."),
                TextWrapping=TextWrapping.Wrap,MaxWidth=240,FontSize=13,Foreground=Ink};
            thoughtPopup=new Popup {PlacementTarget=b,Placement=PlacementMode.Top,VerticalOffset=-5,
                StaysOpen=false,AllowsTransparency=true,Child=new Border{Background=Layer,BorderBrush=Edge,
                    BorderThickness=new Thickness(1),CornerRadius=new CornerRadius(7),Padding=new Thickness(10,8,10,8),Child=note}};
            return b;
        }
        private BlockUIContainer ChatReasoning(string summary,AnswerHeader owner)
        {
            var item=new Expander {IsExpanded=false,Header=T("Рассуждения","Reasoning"), Foreground=Soft, FontSize=12, Margin=new Thickness(0,0,0,5)};
            item.Content=new TextBlock {Text=summary,TextWrapping=TextWrapping.Wrap,Foreground=Dim,
                Margin=new Thickness(17,4,6,4),FontSize=13};
            if(owner!=null)owner.NativeReasoning=item;
            return new BlockUIContainer(item){Margin=new Thickness(0)};
        }
        // Coalesce polls while a transcript is selected or a previous read is still in flight.
        // Use the latest session after release, never an old callback or a different conversation.
        private void ResumeMessages(RichTextBox view)
        {
            if(view!=chat || !AtDetail || deferredReadGeneration!=generation || !view.Selection.IsEmpty || readingGeneration==generation)return;
            _win.Dispatcher.BeginInvoke(new Action(delegate{
                if(view==chat && AtDetail && deferredReadGeneration==generation && view.Selection.IsEmpty && readingGeneration!=generation)
                    ReadMessages();
            }));
        }
        private void ReadMessages()
        {
            int token=generation;
            if(readingGeneration==token || !chat.Selection.IsEmpty){deferredReadGeneration=token;return;}
            readingGeneration=token;deferredReadGeneration=-1;
            var s=focused;
            Action<Dictionary<string,object>> done=delegate(Dictionary<string,object> result){
                if(token!=generation || !AtDetail || chat==null)return;
                readingGeneration=-1;
                UpdateChatContext(s,result);
                if(result!=null && result.ContainsKey("relay_origins")){
                    chatOrigins.Clear();
                    var ids=result["relay_origins"] as IList;
                    if(ids!=null)foreach(var id in ids)if(id is string)chatOrigins.Add((string)id);
                }
                UpdateRelayThoughts();
                if(!chat.Selection.IsEmpty){deferredReadGeneration=token;return;}
                ResumeMessages(chat);
                var msgs=GetList(result,"messages");
                var key=new JavaScriptSerializer{MaxJsonLength=16777216}.Serialize(msgs);
                if(rendered==key){if(AcknowledgeOpenedResult(s,result))Refresh();return;}
                if(result==null || result.ContainsKey("error")) {
                    Notice(T("Не удалось обновить диалог","Could not update conversation"));Refresh();
                    if(rendered!="")return;
                }
                double offset=chat.VerticalOffset;
                bool end=rendered=="" || offset+chat.ViewportHeight>=chat.ExtentHeight-6;
                rendered=key;
                RenderTurns(s,msgs);
                chat.UpdateLayout();
                if(end)chat.ScrollToEnd();else chat.ScrollToVerticalOffset(offset);
                if(AcknowledgeOpenedResult(s,result))Refresh();
            };
            if(_demoMode) {
                if(GetStr(s,"id","")!="demo1") {
                    var reply=GetStr(s,"preview","");
                    done(new Dictionary<string,object>{{"messages",new object[]{
                        new Dictionary<string,object>{{"role","user"},{"text",TitleOf(s)}},
                        new Dictionary<string,object>{{"role","assistant"},{"reasoning",GetStr(s,"id","")=="demo2"?T("Проверяю структуру ответа.","Checking the response structure."):""},{"text",reply==""?T("Задача выполнена.","Task completed."):reply}}
                    }}});
                    return;
                }
                done(_json.DeserializeObject(@"{""messages"":[{""role"":""user"",""text"":""Сгладь движение камеры при рывке героя.""},{""role"":""assistant"",""text"":""Добавил плавное ускорение. Камера теперь замедляется у границы уровня и не теряет героя при резкой смене направления.\n\nПроверяю, как это выглядит при 30 и 60 кадрах в секунду.""}]}") as Dictionary<string,object>);
            } else Adapter(new Dictionary<string,object>{{"op","read"},{"client",s["client"]},{"id",s["id"]},{"relay",true}},done);
        }
        private void RenderTurns(Dictionary<string,object> s,List<Dictionary<string,object>> msgs)
        {
            if(thoughtPopup!=null)thoughtPopup.IsOpen=false;
            thoughtPopup=null;thoughtInfo=null;
            relayAnchors.Clear();answerHeaders.Clear();
            chat.Document.Blocks.Clear();
            if(msgs.Count==0)chat.Document.Blocks.Add(new Paragraph(new Run(T("Нет доступных сообщений","No messages available"))){Foreground=Soft});
            bool hasAssistant=false,hasReasoning=false;
            string question="";Block questionTail=null;
            int lastReply=msgs.FindLastIndex(x=>GetStr(x,"role","")=="assistant");
            for(int i=0;i<msgs.Count;i++){
                var msg=msgs[i];
                var role=GetStr(msg,"role","");
                bool user=role=="user";
                string text=GetStr(msg,"text","").Trim();
                if(user){
                    chat.Document.Blocks.Add(new Paragraph(new Run(T("Вы","You"))){
                        FontSize=12,FontWeight=FontWeights.SemiBold,Foreground=Sky,
                        TextAlignment=TextAlignment.Right,Margin=new Thickness(0,10,0,6)});
                }else if(role=="assistant"){
                    // Retain chunk/reasoning folding where there is no telemetry.
                    // A measured message is its own answer: never attach its
                    // tokens to another text packet or roll two usages together.
                    var parts=new List<string>();var notes=new List<string>();
                    var nativeUsage=ResponseUsage(msg);
                    while(true){
                        string piece=GetStr(msgs[i],"text","").Trim();
                        string note=NormalizeRelayPrompt(GetStr(msgs[i],"reasoning",""));
                        if(piece!="")parts.Add(piece);
                        if(note!="" && !notes.Contains(note))notes.Add(note);
                        if(i+1>=msgs.Count || GetStr(msgs[i+1],"role","")!="assistant")break;
                        var following=msgs[i+1];
                        var followingUsage=ResponseUsage(following);
                        if(followingUsage!=null && (nativeUsage!=null || parts.Count>0) ||
                           nativeUsage!=null && GetStr(following,"text","").Trim()!="")break;
                        if(followingUsage!=null)nativeUsage=followingUsage;
                        i++;
                    }
                    hasAssistant=true;text=String.Join("\n\n",parts);
                    var heading=ChatModelHeader(s,question,questionTail,text,i==lastReply,nativeUsage);
                    if(notes.Count>0){
                        hasReasoning=true;
                        chat.Document.Blocks.Add(ChatReasoning(String.Join("\n\n",notes),answerHeaders[answerHeaders.Count-1]));
                    }
                    chat.Document.Blocks.Add(heading);
                }else continue;
                bool code=false;
                foreach(var part in text.Split(new string[]{"\u0060\u0060\u0060"},StringSplitOptions.None)) {
                    if(part.Trim()!="")chat.Document.Blocks.Add(new Paragraph(new Run(part.Trim('\n','\r'))){
                        FontFamily=code?Mono:_win.FontFamily,FontSize=code?13:15,LineHeight=code?19:22,
                        Background=code?Paper:user?Layer:Clear,Padding=new Thickness(code||user?10:0),
                        Margin=new Thickness(user?42:0,0,0,8)});
                    code=!code;
                }
                if(user){
                    question=NormalizeRelayPrompt(GetStr(msg,"text",""));
                    questionTail=chat.Document.Blocks.LastBlock;
                    if(question!="")relayAnchors[question]=relayAnchors.ContainsKey(question)?null:questionTail;
                }
            }
            transcriptHasReply=hasAssistant;transcriptHasThoughts=hasReasoning;
            UpdateRelayThoughts();
        }
        private sealed class RelayFold
        {
            public BlockUIContainer Block;
            public Expander Toggle;
            public TextBlock Caption,Clock;
            public long LiveSince;
            public long LastSample;
            public TextBlock Prompt;
            public TextBox Text;
            public bool Live;
        }
        private readonly Dictionary<string,RelayFold> relayFolds=new Dictionary<string,RelayFold>(StringComparer.Ordinal);
        private readonly Dictionary<string,Block> relayAnchors=new Dictionary<string,Block>(StringComparer.Ordinal);
        private readonly HashSet<string> chatOrigins=new HashSet<string>(StringComparer.Ordinal);
        private bool transcriptHasReply,transcriptHasThoughts;
        private static string NormalizeRelayPrompt(string text)
        {
            return (text??"").Replace("\r\n","\n").Replace("\r","\n").Trim();
        }
        private ControlTemplate foldStyle;
        private ControlTemplate FoldTemplate()
        {
            var column=new FrameworkElementFactory(typeof(StackPanel));
            var toggle=new FrameworkElementFactory(typeof(ToggleButton),"HeaderSite");
            toggle.SetValue(Control.BackgroundProperty,Clear);
            toggle.SetValue(Control.HorizontalContentAlignmentProperty,HorizontalAlignment.Stretch);
            toggle.SetValue(Control.PaddingProperty,new Thickness(5,0,6,0));
            toggle.SetValue(FrameworkElement.HeightProperty,27.0);
            var surface=new FrameworkElementFactory(typeof(Border),"foldSurface");
            surface.SetValue(Border.CornerRadiusProperty,new CornerRadius(5));
            surface.SetValue(Border.PaddingProperty,new TemplateBindingExtension(Control.PaddingProperty));
            surface.SetValue(Border.BackgroundProperty,new TemplateBindingExtension(Control.BackgroundProperty));
            var header=new FrameworkElementFactory(typeof(ContentPresenter));
            header.SetValue(FrameworkElement.VerticalAlignmentProperty,VerticalAlignment.Center);
            surface.AppendChild(header);
            var button=new ControlTemplate(typeof(ToggleButton)){VisualTree=surface};
            var hover=new Trigger{Property=UIElement.IsMouseOverProperty,Value=true};
            hover.Setters.Add(new Setter(Border.BackgroundProperty,BrushFromHex("#10FFFFFF"),"foldSurface"));
            button.Triggers.Add(hover);
            var focus=new Trigger{Property=UIElement.IsKeyboardFocusedProperty,Value=true};
            focus.Setters.Add(new Setter(Border.BackgroundProperty,BrushFromHex("#22FFFFFF"),"foldSurface"));
            button.Triggers.Add(focus);
            toggle.SetValue(Control.TemplateProperty,button);
            toggle.SetValue(ContentControl.ContentProperty,new TemplateBindingExtension(HeaderedContentControl.HeaderProperty));
            toggle.SetBinding(ToggleButton.IsCheckedProperty,new System.Windows.Data.Binding("IsExpanded"){
                RelativeSource=new System.Windows.Data.RelativeSource(System.Windows.Data.RelativeSourceMode.TemplatedParent),
                Mode=System.Windows.Data.BindingMode.TwoWay});
            column.AppendChild(toggle);
            var content=new FrameworkElementFactory(typeof(ContentPresenter),"FoldContent");
            content.SetValue(ContentPresenter.ContentSourceProperty,"Content");
            column.AppendChild(content);
            var template=new ControlTemplate(typeof(Expander)){VisualTree=column};
            var collapsed=new Trigger{Property=Expander.IsExpandedProperty,Value=false};
            collapsed.Setters.Add(new Setter(UIElement.VisibilityProperty,Visibility.Collapsed,"FoldContent"));
            template.Triggers.Add(collapsed);
            return template;
        }
        private RelayFold MakeRelayFold(bool live)
        {
            var fold=new RelayFold{Live=live};
            fold.Text=new TextBox{IsReadOnly=true,IsUndoEnabled=false,TextWrapping=TextWrapping.Wrap,
                AcceptsReturn=true,BorderThickness=new Thickness(0),Background=Clear,Foreground=Ink,
                FontSize=14,Padding=new Thickness(0,3,5,4),MinHeight=30,
                VerticalScrollBarVisibility=ScrollBarVisibility.Disabled,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};
            // Embedded reasoning expands into the transcript; the wheel only scrolls the chat.
            fold.Text.PreviewMouseWheel+=delegate(object sender,MouseWheelEventArgs e){
                if(chat==null)return;
                chat.ScrollToVerticalOffset(Math.Max(0,chat.VerticalOffset-e.Delta/120.0*58));
                e.Handled=true;
            };
            AutomationProperties.SetName(fold.Text,T("Рассуждения модели","Model reasoning"));
            fold.Prompt=Paragraph("",12,Soft);
            fold.Prompt.Margin=new Thickness(0,5,3,7);
            var arrow=Glyph("next",Dim,13);
            arrow.RenderTransformOrigin=new Point(.5,.5);
            arrow.RenderTransform=new RotateTransform(live?90:0);
            fold.Caption=Label("",12,Soft,true);
            fold.Clock=Label("",11,Sky,true);
            AutomationProperties.SetHelpText(fold.Clock,T("Время выполнения запроса в MultiTool; без ожидания в очереди",
                "Time executing in MultiTool, excluding the queue"));
            fold.Clock.Visibility=Visibility.Collapsed;
            fold.Toggle=new Expander{IsExpanded=live,Foreground=Soft,FontSize=12,
                Template=foldStyle??(foldStyle=FoldTemplate()),
                Header=Line(Prefix(arrow,fold.Caption,5),fold.Clock,22),
                Content=Box(Stack(false,fold.Prompt,fold.Text),Paper,7,new Thickness(10,4,8,5))};
            fold.Toggle.Expanded+=delegate{arrow.RenderTransform=new RotateTransform(90);};
            fold.Toggle.Collapsed+=delegate{arrow.RenderTransform=new RotateTransform(0);};
            fold.Block=new BlockUIContainer(fold.Toggle){Margin=new Thickness(0,1,0,5)};
            return fold;
        }
        private void UpdateReasoningClocks()
        {
            long now=NowMs;
            foreach(var fold in relayFolds.Values){
                bool show=fold.Live && !connectionLost && fold.LiveSince>0;
                fold.Clock.Visibility=Visible(show);
                if(!show)continue;
                string elapsed=Duration(Math.Min(now,fold.LastSample+2000)-fold.LiveSince);
                if(fold.Clock.Text!=elapsed)fold.Clock.Text=elapsed;
                AutomationProperties.SetName(fold.Clock,T("Выполняется ","Running for ")+elapsed);
            }
        }
        private bool OwnsRelayRecord(Dictionary<string,object> item)
        {
            var source=GetStr(item,"origin_harness","");var origin=GetStr(item,"origin_session","");
            return (source=="OpenCode" || source=="T3") && source==GetStr(focused,"client","")
                && origin!="" && chatOrigins.Contains(origin);
        }
        private string RelayStepKey(Dictionary<string,object> item)
        {
            var id=GetStr(item,"job_id","");
            return id!=""?id:GetStr(item,"id","");
        }
        private static string FullRelayAnswer(Dictionary<string,object> entry)
        {
            if(GetStr(entry,"kind","")!="answer" || GetStr(entry,"phase","")=="running")return "";
            var raw=GetStr(entry,"output_full","");
            // At the 8192-character journal boundary a middle section may be replaced by an ellipsis.
            return raw.Length<8192?NormalizeRelayPrompt(raw):"";
        }
        private void UpdateRelayThoughts()
        {
            if(chat==null || !AtDetail)return;
            var entries=new List<Dictionary<string,object>>();
            var positions=new Dictionary<string,int>(StringComparer.Ordinal);
            var anchors=new Dictionary<string,Block>(StringComparer.Ordinal);
            var paired=new Dictionary<AnswerHeader,Dictionary<string,object>>();
            // Ownership always comes from the adapter, never from text. Inside that
            // chat, a complete answer may identify a turn if the harness decorated
            // the prompt. It must be unique on both sides and agree with known IDs.
            var byOutput=new Dictionary<string,AnswerHeader>(StringComparer.Ordinal);
            foreach(var h in answerHeaders){
                if(h.Answer!="" && h.Answer.Length<8192)
                    byOutput[h.Answer]=byOutput.ContainsKey(h.Answer)?null:h;
            }
            var outputs=new HashSet<string>(StringComparer.Ordinal);
            var repeated=new HashSet<string>(StringComparer.Ordinal);
            foreach(var record in history){
                if(!OwnsRelayRecord(record))continue;
                string answerText=FullRelayAnswer(record);
                if(answerText!="" && !outputs.Add(answerText))repeated.Add(answerText);
            }
            Action<Dictionary<string,object>> include=delegate(Dictionary<string,object> e) {
                if(!OwnsRelayRecord(e))return;
                string raw=GetStr(e,"prompt_full",""), request=NormalizeRelayPrompt(raw);
                Block anchor=null;
                bool known=raw.Length<4096 && request!="" && relayAnchors.TryGetValue(request,out anchor);
                var output=FullRelayAnswer(e);
                AnswerHeader exact;
                if(output!="" && byOutput.TryGetValue(output,out exact) && exact!=null){
                    if(known && !ReferenceEquals(anchor,exact.QuestionTail) && request!=exact.Question)return;
                    if(anchor==null && !repeated.Contains(output) && exact.Question!="")anchor=exact.QuestionTail;
                }
                if(anchor!=null && output!=""){
                    // One question may have multiple measured assistant replies.
                    // Use the one matching full answer; never share stats by prompt.
                    var matches=answerHeaders.FindAll(h=>ReferenceEquals(h.QuestionTail,anchor) && h.Answer==output);
                    if(matches.Count==1){
                        var answer=matches[0];paired[answer]=paired.ContainsKey(answer)?null:e;
                    }
                }
                // Unresolved completed records are still in the Relay log, not
                // appended to a different answer. Only live work gets a separate tail.
                if(anchor==null && GetStr(e,"phase","")!="running")return;
                string id=RelayStepKey(e);
                if(id=="" || String.IsNullOrWhiteSpace(GetStr(e,"reasoning","")))return;
                anchors[id]=anchor;
                int position;
                if(positions.TryGetValue(id,out position))entries[position]=e;
                else {positions[id]=entries.Count;entries.Add(e);}
            };
            foreach(var e in history)include(e);
            foreach(var e in GetList(snap,"active_jobs"))
                if(GetStr(e,"phase","")=="running")include(e);
            bool has=entries.Count>0;
            if(thoughtInfo!=null)thoughtInfo.Visibility=Visible(transcriptHasReply && !transcriptHasThoughts && !has);
            if((has || transcriptHasThoughts) && thoughtPopup!=null)thoughtPopup.IsOpen=false;
            var blocks=chat.Document.Blocks;
            foreach(var id in new List<string>(relayFolds.Keys)){
                if(positions.ContainsKey(id))continue;
                var dead=relayFolds[id].Block;
                if(blocks.Contains(dead))blocks.Remove(dead);
                relayFolds.Remove(id);
            }
            var tails=new Dictionary<Block,Block>();
            // Preserve the user's position unless they are following the live end.
            bool atEnd=chat.VerticalOffset+chat.ViewportHeight>=chat.ExtentHeight-6;
            bool appendedLive=false;
            Block lastUnmatched=null;
            foreach(var e in entries){
                string id=RelayStepKey(e);
                bool live=GetStr(e,"phase","")=="running";
                RelayFold fold;
                if(!relayFolds.TryGetValue(id,out fold))relayFolds[id]=fold=MakeRelayFold(live);
                if(fold.Live!=live){fold.Live=live;fold.Toggle.IsExpanded=live;if(!live)fold.LiveSince=0;}
                int elapsed=GetInt(e,"elapsed_sec",-1);
                if(live && !connectionLost && elapsed>=0){
                    fold.LastSample=NowMs;
                    long candidate=fold.LastSample-(long)elapsed*1000;
                    if(fold.LiveSince==0 || candidate<fold.LiveSince)fold.LiveSince=candidate;
                }
                string label=T("Рассуждения","Reasoning");
                if(live)label+=connectionLost?T(" · нет связи"," · offline"):T(" · сейчас"," · live");
                string request=NormalizeRelayPrompt(GetStr(e,"prompt_full",""));
                Block anchor=anchors[id],after=null;
                bool match=anchor!=null;
                if(!match)label+=T(" · без привязки"," · unlinked");
                if(fold.Caption.Text!=label)fold.Caption.Text=label;
                AutomationProperties.SetName(fold.Toggle,label);
                fold.Prompt.Visibility=Visible(!match && request!="");
                string preview=!match && request!=""?T("Запрос Relay","Relay request")+"\n"+
                    (request.Length<=600?request:request.Substring(0,600)+"…"):"";
                if(fold.Prompt.Text!=preview)fold.Prompt.Text=preview;
                string value=GetStr(e,"reasoning","");
                if(fold.Text.Text!=value && fold.Text.SelectionLength==0){
                    // Setting the full text doesn't move focus or the editing caret into an inner scroll area.
                    fold.Text.Text=value;
                    appendedLive|=live && fold.Toggle.IsExpanded;
                }
                bool attached=blocks.Contains(fold.Block);
                if(match){
                    if(!tails.TryGetValue(anchor,out after))after=anchor;
                    if(!attached || !ReferenceEquals(after.NextBlock,fold.Block)){
                        if(attached)blocks.Remove(fold.Block);
                        blocks.InsertAfter(after,fold.Block);
                        appendedLive|=live;
                    }
                    tails[anchor]=fold.Block;
                }else{
                    bool inPlace=attached && (lastUnmatched!=null?ReferenceEquals(lastUnmatched.NextBlock,fold.Block):
                        !relayAnchors.ContainsValue(fold.Block.PreviousBlock) &&
                        !HasTranscriptAfter(fold.Block));
                    if(!inPlace){
                        if(attached)blocks.Remove(fold.Block);
                        if(lastUnmatched!=null)blocks.InsertAfter(lastUnmatched,fold.Block);
                        else blocks.Add(fold.Block);
                        appendedLive|=live;
                    }
                    lastUnmatched=fold.Block;
                }
            }
            UpdateAnswerHeaders(paired);
            UpdateReasoningClocks();
            if(appendedLive && atEnd && chat.Selection.IsEmpty){chat.UpdateLayout();chat.ScrollToEnd();}
        }
        private bool HasTranscriptAfter(Block block)
        {
            for(var next=block.NextBlock;next!=null;next=next.NextBlock){
                bool relay=false;
                foreach(var fold in relayFolds.Values)if(ReferenceEquals(fold.Block,next)){relay=true;break;}
                if(!relay)return true;
            }
            return false;
        }
        private Button allowDecision,denyDecision;
        private void SetDecisionState(bool ready)
        {
            if(!AtDetail || GetDict(focused,"request")==null || allowDecision==null)return;
            var request=GetDict(focused,"request");
            var resources=request.ContainsKey("resources")?request["resources"] as IList:null;
            allowDecision.IsEnabled=ready && resources!=null && resources.Count>0;
            denyDecision.IsEnabled=ready;
        }
        private void Decide(string decision)
        {
            if(!AtDetail || GetDict(focused,"request")==null || allowDecision==null ||
               !(decision=="once"?allowDecision:denyDecision).IsEnabled)return;
            Submit(new Dictionary<string,object>{{"op","decide"},{"client",focused["client"]},{"id",focused["id"]},
                {"request",focused["request"]},{"decision",decision}});
        }
        private void Submit(Dictionary<string,object> action)
        {
            if(acting)return;
            if(_demoMode){Notice(T("Демо · действия отключены","Demo · actions disabled"));Refresh();return;}
            int token=generation;
            acting=true;SetDecisionState(false);mutation++;Refresh();
            Adapter(action,delegate(Dictionary<string,object> result){
                acting=false;nextSync=0;
                bool ok=result!=null && result.ContainsKey("done") && true.Equals(result["done"]);
                if(token==generation) {
                    if(ok) {
                        // Remove just the resolved request until the next authoritative list arrives.
                        var requests=GetList(board,"sessions");
                        requests.RemoveAll(x=>Identity(x)==Identity(focused));
                        board["sessions"]=requests.ToArray();Home();
                    } else if(GetStr(result,"error","")!="stale")SetDecisionState(true);
                }
                Notice(ok?T("Решение передано","Decision sent"):T("Проверьте запрос в "+action["client"],"Check request in "+action["client"]));
                Refresh();
            });
        }
        private Style scrollbarStyle;
        private Style ScrollStyle() {
            if(scrollbarStyle!=null)return scrollbarStyle;
            return scrollbarStyle=(Style)System.Windows.Markup.XamlReader.Parse(@"
                <Style xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' TargetType='ScrollBar'>
                  <Setter Property='Width' Value='9'/>
                  <Setter Property='Template'>
                    <Setter.Value>
                      <ControlTemplate TargetType='ScrollBar'>
                        <Track Name='PART_Track' IsDirectionReversed='True' Orientation='Vertical'>
                          <Track.DecreaseRepeatButton><RepeatButton Opacity='0' Command='ScrollBar.PageUpCommand'/></Track.DecreaseRepeatButton>
                          <Track.Thumb>
                            <Thumb>
                              <Thumb.Template>
                                <ControlTemplate TargetType='Thumb'>
                                  <Border Background='#777A81' CornerRadius='2' Width='3' Margin='0,3'/>
                                </ControlTemplate>
                              </Thumb.Template>
                            </Thumb>
                          </Track.Thumb>
                          <Track.IncreaseRepeatButton><RepeatButton Opacity='0' Command='ScrollBar.PageDownCommand'/></Track.IncreaseRepeatButton>
                        </Track>
                      </ControlTemplate>
                    </Setter.Value>
                  </Setter>
                </Style>");
        }
        private void Dashboard()
        {
            status=Label("",12,Mint,true);clock=Label("",15,Ink,true);clock.FontFamily=Mono;
            model=Label("",15,Ink,true); metrics=Label("",12,Soft); extra=Label("",12,Soft);
            var chart=Graph(9,24);
            streamLogo=new Border();streamBrand="";
            var summaryLine=Line(Prefix(streamLogo,model,10),Stack(true,chart,clock),30);
            chart.Margin=new Thickness(0,0,12,0);
            chart.Visibility=Visible(!narrowDisplay);
            var counts=narrowDisplay?null:Stack(true,metrics,extra);extra.Margin=new Thickness(10,0,0,0);
            var card=narrowDisplay?Stack(false,summaryLine,status,metrics):Stack(false,summaryLine,Line(status,counts,21));
            card.Margin=new Thickness(3,8,3,11);
            body.Children.Add(card);
            tabLive=Tab(T("Сейчас","Live"),0); tabHistory=Tab(T("История","History"),1); tabQueue=Tab(T("Очередь","Queue"),2);
            copy=Icon("copy",T("Копировать раздел","Copy section"),CopyOutput);
            body.Children.Add(Line(ButtonGroup(tabLive,tabHistory,tabQueue),copy,32));
            reader=new TextBox { IsReadOnly=true, IsUndoEnabled=false, AcceptsReturn=true, TextWrapping=TextWrapping.Wrap,
                VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled,
                BorderThickness=new Thickness(0),Background=Paper, Foreground=Ink,FontSize=15,SelectionBrush=Accent,
                Padding=new Thickness(8,6,12,9), FontFamily=new FontFamily("Segoe UI") };
            AutomationProperties.SetName(reader,T("Текст потока Relay","Relay stream text"));
            TextBlock.SetLineHeight(reader,22);
            reader.AddHandler(ScrollViewer.ScrollChangedEvent,new ScrollChangedEventHandler(delegate(object sender,ScrollChangedEventArgs e) {
                if (writing || e.VerticalChange==0 || e.ExtentHeightChange!=0 || e.ViewportHeightChange!=0) return;
                follow=e.VerticalOffset+e.ViewportHeight>=e.ExtentHeight-3;
                UpdateLatest();
            }));
            reader.PreviewMouseWheel+=delegate(object sender,MouseWheelEventArgs e) {
                if (e.Delta>0 && reader.ExtentHeight>reader.ViewportHeight) {follow=false; UpdateLatest();}
            };
            feed=Stack(false);
            list=new ScrollViewer{Content=feed,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};
            var center=new Grid();
            // Use the same narrow, draggable scrollbar in the transcript and step list.
            var style=ScrollStyle();
            center.Resources.Add(typeof(ScrollBar),style); center.Children.Add(list); center.Children.Add(reader);
            caption=Label("",12,Soft,true);
            back=Icon("back",T("К списку","Back to list"),delegate { opened=null; cachedRows=""; Refresh(); });
            prompt=Section(T("Запрос","Prompt"),0);
            reasoning=Section(T("Рассуждения","Reasoning"),1);
            answer=Section(T("Ответ","Output"),2);
            latest=ActionButton(T("Вниз ↓","Latest ↓"),delegate {
                if(held) { held=false; chooseAnswer=true; readKey=""; } follow=true; reader.Select(0,0); Refresh(); reader.ScrollToEnd();
            },Mint);
            modes=ButtonGroup(back,prompt,reasoning,answer);
            var top=readerTop=narrowDisplay?new DockPanel():Line(modes,latest,32);
            if(narrowDisplay){DockPanel.SetDock(latest,Dock.Bottom); top.Children.Add(latest); top.Children.Add(modes);}
            var box=new DockPanel();
            DockPanel.SetDock(top,Dock.Top); box.Children.Add(top);
            DockPanel.SetDock(caption,Dock.Top); caption.Height=27; caption.Margin=new Thickness(5,0,0,0); box.Children.Add(caption);
            box.Children.Add(center);
            double available=Fit(329,248);
            body.Children.Add(new Border{Child=box,Height=available,Background=Paper,CornerRadius=new CornerRadius(7),
                Padding=new Thickness(9,7,7,7),Margin=new Thickness(0,8,0,9)});
            originButton=ActionButton("",delegate {
                if(originTarget!=null && requestedOrigin==activeOrigin)JumpSession(originTarget);
            },Ink);
            stop=ActionButton("",Cancel,Coral);
            streamActions=Line(originButton,stop,32);
            originButton.HorizontalAlignment=HorizontalAlignment.Left;
            body.Children.Add(streamActions);
            readKey=cachedRows="";
        }
        private Button Tab(string caption,int index)
        {
            return ActionButton(caption,delegate {
                if(tab==index && opened==null)return;
                tab=index; opened=null; held=false; readKey=cachedRows=""; chooseAnswer=follow=true; Refresh();
            },Soft,caption,1);
        }
        private Button Section(string title,int index)
        {
            var b=ActionButton(title,delegate {
                section=index; chooseAnswer=false; follow=true; readKey=""; Refresh();
            },Soft,title,1);
            b.Padding=new Thickness(7,0,7,0); return b;
        }
        private void UpdateLatest()
        {
            latest.Visibility=(!follow || held)?Visibility.Visible:Visibility.Collapsed;
        }
        private static Visibility Visible(bool on) { return on?Visibility.Visible:Visibility.Collapsed; }
        private string Kind(Dictionary<string,object> h)
        {
            var k=GetStr(h,"kind","");
            return k=="tool"?T("Инструмент","Tool"):k=="error"?T("Ошибка","Error"):T("Ответ","Answer");
        }
        private string Output(Dictionary<string,object> h)
        {
            string text=GetStr(h,"output_full","");
            if(text=="") text=GetStr(h,"snippet","");
            return text!=""?text:GetStr(h,"detail","");
        }
        private void Rows(List<Dictionary<string,object>> jobs)
        {
            var items=new List<Dictionary<string,object>>();
            if(tab==1) { items.AddRange(history); items.Reverse(); }
            else foreach(var j in jobs) if(GetStr(j,"phase","")=="queued") items.Add(j);
            var key=new StringBuilder(tab.ToString());
            foreach(var h in items) key.Append("|"+GetStr(h,"id",GetStr(h,"ts",""))+GetStr(h,"detail",""));
            if(cachedRows==key.ToString()) return;
            cachedRows=key.ToString(); feed.Children.Clear();
            if(items.Count==0) feed.Children.Add(Label(tab==1?T("Здесь появятся завершённые шаги.","Completed steps will appear here."):T("Очередь пуста","Queue is empty"),14,Soft));
            foreach(var h in items) {
                var item=h;
                string heading=tab==1?GetStr(h,"ts","")+"   "+Kind(h):T("В очереди","Queued");
                string thoughtTag=GetStr(h,"reasoning","")!=""?T(" · Рассуждения"," · Reasoning"):"";
                var left=Label(heading+thoughtTag,12,GetStr(h,"kind","")=="error"?Coral:Mint,true);
                left.Margin=new Thickness(0,0,8,0);
                var right=Prefix(Logo(GetStr(h,"model",""),16),Label(ShortModel(GetStr(h,"model","")),12,Soft),6);
                string summary=GetStr(h,"title","");
                if (summary=="" || tab==1 && GetStr(h,"kind","")=="tool") summary=GetStr(h,"detail",Output(h)).Replace(GetStr(h,"model","")+": ","");
                var title=Label(summary.Replace("\n"," ").Replace("\r"," "),14,Ink);
                var row=ListButton(heading,delegate {
                    opened=item; section=tab==2?0:GetStr(item,"reasoning","")!=""?1:2;
                    chooseAnswer=false; readKey=""; Refresh();
                },Ink,heading+thoughtTag+" · "+summary+" · "+ShortModel(GetStr(h,"model","")));
                row.Height=61; row.HorizontalContentAlignment=HorizontalAlignment.Stretch;
                row.Content=Stack(false,Line(left,right,22),title);
                row.Background=Surface; row.Margin=new Thickness(0,0,4,5);
                feed.Children.Add(row);
            }
        }
        private void RenderFeed(List<Dictionary<string,object>> jobs)
        {
            bool showList=tab!=0 && opened==null;
            reader.Visibility=Visible(!showList); list.Visibility=Visible(showList);
            modes.Visibility=Visible(!showList); back.Visibility=Visible(opened!=null);
            caption.Visibility=Visibility.Collapsed; copy.Visibility=Visibility.Collapsed;
            latest.Visibility=Visibility.Collapsed;
            readerTop.Visibility=Visible(!showList);
            if(showList) {UpdateStreamSource(null);Rows(jobs); return;}
            var entry=opened;
            if(tab==0 && !busy && history.Count>0) entry=history[history.Count-1];
            var live=GetDict(snap,"live");
            var source=entry;
            if(source==null && busy)source=jobs.Find(j=>GetStr(j,"id","")==selected);
            UpdateStreamSource(source);
            string key=entry==null?"live:"+selected:"step:"+GetStr(entry,"id",GetStr(entry,"ts",""));
            // Preserve the viewport as an active step settles into history.
            if(tab==0 && entry!=null && GetStr(entry,"job_id","")!="" &&
                liveKey=="live:"+GetStr(entry,"job_id","") && follow && reader.SelectionLength==0) {
                readKey=key+"|"+section;
            }
            if(tab==0 && liveKey!=key && (!follow || reader.SelectionLength>0) && readKey!="" && !held)
                held=true;
            bool newStep=liveKey!=key;
            liveKey=key;
            if(tab==0 && held) {
                modes.Visibility=Visibility.Collapsed; caption.Text=T("Чтение приостановлено","Reading paused");
                caption.Visibility=Visibility.Visible; copy.Visibility=Visibility.Visible; UpdateLatest(); return;
            }
            if(tab==0 && newStep && !readKey.StartsWith(key+"|")) chooseAnswer=true;
            string idea=GetStr(entry??live,"reasoning","");
            string result=entry==null?GetStr(live,"text",""):Output(entry);
            string query=entry==null?GetStr(GetDict(snap,"active"),"title",""):GetStr(entry,"prompt_full","");
            if(entry==null) foreach(var job in jobs) if(GetStr(job,"id","")==selected) query=GetStr(job,"prompt_full",query);
            if(query=="") query=GetStr(entry,"title","");
            bool empty=entry==null && !busy;
            if(empty) {
                query=idea="";
                result=loading?T("Подключаюсь…","Connecting…"):(connectionLost || snap==null)?
                    T("Проверьте, запущен ли MultiTool Desktop. Relay подключится автоматически.","Check that MultiTool Desktop is running. Relay will reconnect automatically."):
                    T("Отправьте запрос через Relay. Здесь появятся ответ и рассуждения, если модель их передаст.","Send a request through Relay. The response and any reasoning the model provides will appear here.");
            }
            prompt.Visibility=Visible(query!="" && !empty); reasoning.Visibility=Visible(idea!="");
            answer.Visibility=Visible(!empty && (result!="" || idea=="") && tab!=2);
            answer.Content=entry!=null && tab==1?Kind(entry):T("Ответ","Output");
            if(chooseAnswer && (follow && reader.SelectionLength==0 || !readKey.StartsWith(key+"|"))) section=idea!=""?1:2;
            if(section==0 && query=="" || section==1 && idea=="" || section==2 && result=="" && idea!="") section=idea!=""?1:2;
            int i=0;
            foreach(var b in new Button[]{prompt,reasoning,answer}) {
                ((StateButton)b).UpdateActive(i==section);
                b.Foreground=i==section?Mint:Soft; b.Background=i++==section?Layer:Clear;
            }
            string value=section==0?query:section==1?idea:result;
            copy.Visibility=Visible(value!="" && !empty);
            if(value=="") value=T("Ожидаю начало ответа…","Waiting for the first words…");
            reader.FontFamily=entry!=null && section==2 && GetStr(entry,"kind","")=="tool"?Mono:_win.FontFamily;
            if(empty || entry!=null) {
                caption.Visibility=Visibility.Visible;
                caption.Text=empty?T("Начало работы","Getting started"):
                    (tab==0?T("Последняя запись · ","Last entry · "):"")+GetStr(entry,"ts","")+"   "+ShortModel(GetStr(entry,"model",""))+"   ·   "+(tab==2?T("В очереди","Queued"):Kind(entry));
            }
            modes.Visibility=Visible(!empty); readerTop.Visibility=Visible(!empty);
            string next=key+"|"+section;
            bool changed=next!=readKey;
            if(changed || lastText!=value) {
                bool bottom=changed?busy && tab==0 && follow:follow && reader.SelectionLength==0;
                if(changed) { follow=true; reader.Select(0,0); }
                double offset=reader.VerticalOffset;
                int start=reader.SelectionStart, length=reader.SelectionLength;
                writing=true;
                if(!changed && value.StartsWith(lastText,StringComparison.Ordinal)) reader.AppendText(value.Substring(lastText.Length));
                else reader.Text=value;
                if(!changed && length>0) reader.Select(Math.Min(start,value.Length),Math.Min(length,Math.Max(0,value.Length-start)));
                if(bottom) reader.ScrollToEnd(); else reader.ScrollToVerticalOffset(changed?0:offset);
                writing=false;
                readKey=next; lastText=value;
            }
            if(!empty && (held || reader.ExtentHeight>reader.ViewportHeight+2)) UpdateLatest();
        }

        private void TogglePin()
        {
            _win.Topmost=_isPinned=!_isPinned; SavePrefs(); Build();
        }
        private void Receive(Dictionary<string,object> data)
        {
            loading=false;
            connectionLost=data==null;
            if(connectionLost){armed=feedback="";Refresh();return;}
            snap=data;
            history=GetList(data,"history");
            var active=GetDict(data,"active");
            string priorId=selected;
            string id="";
            foreach(var j in GetList(data,"active_jobs"))
                if (GetStr(j,"phase","")=="running") { id=GetStr(j,"id",""); break; }
            if (id!=selected && armed!="") feedback="";
            if (busy && data!=null && active==null && elapsed>=20 && _notifyEnabled && !_isExpanded)
                Notice(T("Запрос завершён  ·  ","Request ended  ·  ")+FormatTimer(elapsed));
            busy=active!=null;
            elapsed=GetInt(active,"elapsed_sec",0);
            long now=watch.ElapsedMilliseconds;
            int count=GetInt(active,"chars",0);
            if (id!=selected || !busy || count<previousCount) {
                armed=""; selected=id; Array.Clear(samples,0,samples.Length);
            } else if (now>previousTime) {
                Array.Copy(samples,1,samples,0,samples.Length-1);
                samples[samples.Length-1]=(count-previousCount)*1000.0/(now-previousTime);
            }
            hasSample=busy && previousTime!=0 && id!="" && id==priorId;
            previousTime=now; previousCount=count;
            Refresh();
        }
        private void Refresh()
        {
            var active=GetDict(snap,"active");
            var config=GetDict(snap,"config");
            var jobs=GetList(snap,"active_jobs");
            int queued=GetInt(GetDict(snap,"queue"),"queued",0);
            int idle=GetInt(active,"idle_sec",0);
            bool offline=connectionLost || snap==null;
            bool stalled=busy && idle>=15;
            bool retry=GetStr(active,"stage","")=="retrying_tool_format";
            string state=loading?T("Подключение…","Connecting…"):offline?T("Нет связи","Offline"):
                stalled?T("Пауза ","Quiet for ")+idle+T(" с","s"):retry?T("Повтор","Retrying"):
                busy?T("Генерация","Generating"):queued>0?T("В очереди","Queued"):
                !desktop?T("Нет MultiTool","Desktop offline"):GetDict(snap,"worker")==null?T("Нет данных Worker","Worker unknown"):T("Готов","Ready");
            var tint=loading?Soft:offline || stalled || (!desktop && !busy)?Coral:retry?Lavender:Mint;
            string name=ShortModel(GetStr(active,"model",""));
            string variant=GetStr(active,"variant","");
            string timer=busy?FormatTimer(elapsed):"";
            if (DateTime.UtcNow>=expires) { armed=""; feedback=""; }
            if(_win.IsVisible && watch.ElapsedMilliseconds>=nextSync && !_showSettings)Sync();
            message.Text=acting?T("Отправляю…","Sending…"):feedback;
            message.Visibility=message.Text!=""?Visibility.Visible:streamView?Visibility.Hidden:Visibility.Collapsed;
            string speed=(hasSample || _demoMode?Math.Round(samples[47]).ToString():"—")+T(" зн./с"," char/s");
            var compactSignals=ClientSignals(GetList(board,"sessions"));
            int avatarSignal=AvatarSignal(compactSignals,offline || !desktop || loading);
            if(headerAvatar!=null && headerAvatarKey!=avatarSignal+"|"+companion) {
                headerAvatarKey=avatarSignal+"|"+companion;
                PaintAvatar(headerAvatar,avatarSignal,true);
            }
            if (!_isExpanded) {
                CompactStatus(compactSignals,avatarSignal);
            } else if (AtHarnesses) {
                PollHarnesses();
            } else if (_showSettings) {
                int timeout=GetInt(config,"idle_timeout",0);
                settingsHealth.Text="Relay  ·  "+(offline?T("Нет связи","Offline"):T("Подключён","Online"));
                settingsHealth.Foreground=offline?Coral:Mint;
                var diagnostics="Relay  "+(offline?"—":"OK")+"    /    Desktop  "+(desktop?"OK":"—")+"    /    Worker  "+GetStr(GetDict(snap,"worker"),"stage","—")
                    +"\n127.0.0.1:"+_port+"    ·    "+T("Тайм-аут ","Timeout ")+(timeout==0?"—":timeout+T(" с","s"));
                AutomationProperties.SetHelpText(settingsHealth,diagnostics);
                int i=0;
                foreach(int seconds in new int[]{60,180,300,600}) {
                    var b=(StateButton)times[i++]; b.UpdateActive(timeout==seconds); b.Background=timeout==seconds?Layer:Clear;
                    b.Foreground=timeout==seconds?Mint:Soft; b.IsEnabled=!offline && config!=null && !sending;
                }
            } else if(IsHome || AtDetail) {
                if(IsHome){
                    if(homeBusy!=busy || homeOffline!=connectionLost)DrawCards();
                    Footer(state,tint,name,timer,queued);UpdateTimers();
                }
                else if(AtDetail)UpdateRelayThoughts();
            } else if(streamView) {
                var stats=GetDict(snap,"stats");
                if(!offline && busy && !stalled && !retry && GetStr(GetDict(snap,"live"),"text","")=="" && GetStr(GetDict(snap,"live"),"reasoning","")!="") state=T("Размышляет","Thinking");
                status.Text="●   "+state; status.Foreground=tint; clock.Text=timer;
                model.Text=busy?name+(variant==""?"":"  ·  "+variant):loading?"MultiTool Relay":offline?T("Ожидание Relay","Waiting for Relay"):
                    queued>0?T("Ожидание запуска","Waiting to start"):desktop?T("Жду запрос","Waiting for a request"):T("Запустите MultiTool","Start MultiTool");
                string brand=busy?name:"multitool";
                if(streamBrand!=brand){streamBrand=brand;streamLogo.Child=Logo(brand,22);}
                PaintRate(18);
                metrics.Text=offline && busy?T("Показаны последние полученные данные","Showing last received data"):busy?FormatSpacedInt(previousCount)+T(" зн.   ·   "," chars   ·   ")+speed:
                    offline?"127.0.0.1:"+_port:T("За сессию  ·  ","Session  ·  ")+FormatCompactNum(GetInt(stats,"total_tokens",0))+T(" токенов"," tokens");
                extra.Text=busy?T("Шаг ","Step ")+GetInt(active,"step",0):offline?T("Автоповтор","Auto-retry"):T("Ответов  ","Replies  ")+GetInt(stats,"completed",0);
                tabQueue.Content=T("Очередь","Queue")+"  "+queued;
                tabQueue.Visibility=Visible(queued>0 || tab==2);
                int n=0;
                foreach(var b in new Button[]{tabLive,tabHistory,tabQueue}) {
                    ((StateButton)b).UpdateActive(n==tab);
                    b.Background=n==tab?Layer:Clear; b.Foreground=n++==tab?Lavender:Soft;
                }
                RenderFeed(jobs);
                if(!LiveStopContext && armed!=""){armed=feedback="";message.Text="";}
                stop.Visibility=Visible(LiveStopContext);
                stop.Content=armed!=""?T("Да, остановить","Confirm stop"):T("■  Стоп","■  Stop");
                stop.Background=armed!=""?Coral:StopSurface; stop.Foreground=armed!=""?Surface:Coral;
                System.Windows.Automation.AutomationProperties.SetName(stop,armed!=""?T("Да, остановить","Confirm stop"):T("Стоп","Stop"));
                stop.IsEnabled=LiveStopContext && !offline && !sending && selected.Length==12;
                streamActions.Visibility=Visible(LiveStopContext || originButton.Visibility==Visibility.Visible);
            }
            PositionWindow();
        }
        private void Notice(string note)
        {
            feedback=note; expires=DateTime.UtcNow.AddSeconds(4);
        }
        private void CopyOutput()
        {
            string output=reader.SelectionLength>0?reader.SelectedText:reader.Text;
            if (output=="") Notice(T("Нет текста ответа","No output available"));
            else try { Clipboard.SetText(output); Notice(T("Скопировано","Copied")); }
            catch { Notice(T("Буфер обмена занят","Clipboard busy")); }
            Refresh();
        }
        // History, the queue and a held reader never own the current live request.
        private bool LiveStopContext {get{return _isExpanded && streamView && !_showSettings &&
            tab==0 && opened==null && !held && busy;}}
        private void Cancel()
        {
            if (connectionLost || !LiveStopContext || selected.Length!=12 || sending) return;
            if (armed!=selected || DateTime.UtcNow>=expires) {
                armed=selected; Notice(T("Остановить текущий запрос?","Stop this request?")); Refresh(); return;
            }
            armed=""; feedback="";
            Post("/cancel","id",selected);
        }
        private void Post(string path,string field,object value)
        {
            if (_demoMode) {
                if (field=="id") { snap["active"]=null; snap["active_jobs"]=null; snap["live"]=null; }
                else GetDict(snap,"config")[field]=value;
                Receive(snap); return;
            }
            sending=true; Refresh();
            ThreadPool.QueueUserWorkItem(delegate {
                bool ok=false;
                try {
                    var json=new JavaScriptSerializer();
                    var d=json.DeserializeObject(HttpCall("POST",path,json.Serialize(new Dictionary<string,object>{{field,value}}),2500)) as Dictionary<string,object>;
                    ok=GetInt(d,field=="id"?"cancelled":field,0)==(field=="id"?1:(int)value);
                } catch { }
                _win.Dispatcher.BeginInvoke(new Action(delegate {
                    sending=false;
                    Notice(ok?(field=="id"?T("Запрос остановлен","Request stopped"):T("Тайм-аут сохранён","Timeout saved")):T("Команда не выполнена","Command failed"));
                    Refresh();
                }));
            });
        }

        private void Poll()
        {
            var thread=new Thread(delegate() {
                int cycle=0; bool up=false;
                while (!_closing) {
                    if (cycle++%5==0) up=IsProcessRunning("MultiTool");
                    Dictionary<string,object> data=null;
                    try { data=_json.DeserializeObject(HttpCall("GET","/monitor-data",null,2000)) as Dictionary<string,object>; }
                    catch { LoadApiKey(); }
                    bool found=up;
                    _win.Dispatcher.BeginInvoke(new Action(delegate { desktop=found; Receive(data); }));
                    Thread.Sleep(GetDict(data,"active")==null?1500:500);
                }
            });
            thread.IsBackground=true; thread.Start();
        }
        private bool moving, dragChanged, startedOnAvatar;
        private Point dragStart;
        private double dragLeft,dragTop;
        private static Matrix ToDevice(Window window)
        {
            var source=PresentationSource.FromVisual(window);
            return source!=null && source.CompositionTarget!=null?source.CompositionTarget.TransformToDevice:Matrix.Identity;
        }
        private Rect WorkArea()
        {
            var primary=SystemParameters.WorkArea;
            if(!_hasCustomPos || _win==null || double.IsNaN(_customX) || double.IsNaN(_customY) ||
                double.IsInfinity(_customX) || double.IsInfinity(_customY))return primary;
            var matrix=ToDevice(_win);
            var point=matrix.Transform(new Point(_customX-10,_customY+10));
            var screen=System.Windows.Forms.Screen.FromPoint(new System.Drawing.Point((int)point.X,(int)point.Y)).WorkingArea;
            matrix.Invert();
            return new Rect(matrix.Transform(new Point(screen.Left,screen.Top)),
                            matrix.Transform(new Point(screen.Right,screen.Bottom)));
        }
        private void ApplyWindowBounds(Rect area)
        {
            var safe=PanelWorkArea(area);
            _win.MaxWidth=Math.Max(1,safe.Width);
            _win.MaxHeight=_isExpanded?VerticalRoom(safe,EffectiveAnchor(area),opensUp):Math.Max(1,safe.Height);
            if(shell!=null){
                shell.MaxHeight=_win.MaxHeight;
                // The transparent, click-through area reserves space once per
                // expansion, so WPF never moves a layered bitmap between pages.
                frameHost.Height=_isExpanded && Motion?_win.MaxHeight:Double.NaN;
                shell.VerticalAlignment=opensUp?VerticalAlignment.Bottom:VerticalAlignment.Top;
            }
        }
        private static Point PlaceWindow(Rect area,Size windowSize,double right,double top)
        {
            if(double.IsNaN(right)||double.IsInfinity(right))right=area.Right-18;
            if(double.IsNaN(top)||double.IsInfinity(top))top=area.Top+16;
            return new Point(Math.Max(area.Left,Math.Min(area.Right-windowSize.Width,right-windowSize.Width)),
                             Math.Max(area.Top,Math.Min(area.Bottom-windowSize.Height,top)));
        }
        // Keep the compact anchor compatible with positions saved by older builds.
        private const double CompactAvatarRight=26, CompactAvatarTop=20.5;
        private Point AvatarLocal()
        {
            var avatar=_isExpanded?headerAvatar:miniAvatar;
            if(avatar!=null && avatar.IsArrangeValid && avatar.ActualWidth>0 && shell.IsAncestorOf(avatar))
                return avatar.TranslatePoint(new Point(avatar.ActualWidth/2,avatar.ActualHeight/2),_win);
            return new Point(Math.Max(0,_win.ActualWidth-CompactAvatarRight),CompactAvatarTop);
        }
        private Point AvatarOnFrame(){return _win.TranslatePoint(AvatarLocal(),shell);}
        private static Point PlaceAvatar(Rect area,Size windowSize,Point local,Point anchor)
        {
            return PlaceWindow(area,windowSize,anchor.X-local.X+windowSize.Width,anchor.Y-local.Y);
        }
        private static Rect PanelWorkArea(Rect area)
        {
            var x=Math.Min(8,Math.Max(0,(area.Width-1)/2));
            var y=Math.Min(6,Math.Max(0,(area.Height-1)/2));
            return new Rect(area.Left+x,area.Top+y,Math.Max(1,area.Width-2*x),Math.Max(1,area.Height-2*y));
        }
        private static bool OpensToRight(Rect area,Point anchor,double preferredWidth)
        {
            double roomLeft=anchor.X-area.Left,roomRight=area.Right-anchor.X;
            return roomLeft<Math.Min(preferredWidth,area.Width)-32 && roomRight>roomLeft;
        }
        private Point DesiredAnchor(Rect work)
        {
            double right=_hasCustomPos?_customX:_dock=="top"?work.Left+work.Width/2+CompactAvatarRight:work.Right-18;
            double top=_hasCustomPos?_customY:_dock=="right"?work.Top+(work.Height-40)/2:work.Top+16;
            if(double.IsNaN(right)||double.IsInfinity(right))right=work.Right-18;
            if(double.IsNaN(top)||double.IsInfinity(top))top=work.Top+16;
            return new Point(right-CompactAvatarRight,top+CompactAvatarTop);
        }
        private Point EffectiveAnchor(Rect work)
        {
            return _isExpanded && expandedAnchor.HasValue?expandedAnchor.Value:DesiredAnchor(work);
        }
        private Point? CaptureCompactAnchor()
        {
            if(_isExpanded || !_win.IsVisible || miniAvatar==null)return null;
            _win.UpdateLayout();
            return AvatarLocal()+new Vector(_win.Left,_win.Top);
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct WindowPosition
        {
            public IntPtr hwnd, insertAfter;
            public int x, y, width, height;
            public uint flags;
        }
        [DllImport("gdi32.dll")] private static extern IntPtr CreateRectRgn(int x,int y,int right,int bottom);
        [DllImport("gdi32.dll")] private static extern bool DeleteObject(IntPtr obj);
        [DllImport("user32.dll")] private static extern int SetWindowRgn(IntPtr hwnd,IntPtr region,bool redraw);
        private DispatcherTimer guardTimer;
        private IntPtr guardedWindow;
        private void ReleaseOpeningGuard()
        {
            if(guardedWindow==IntPtr.Zero)return;
            guardTimer.Stop();
            var handle=guardedWindow;guardedWindow=IntPtr.Zero;
            if(!_closing)SetWindowRgn(handle,IntPtr.Zero,true);
        }
        // A layered HWND can retain its previous compact surface at the new origin
        // for one compositor frame, even with NOCOPYBITS. Exclude that corner until
        // WPF has presented the anchored frame. Leave room for half of the reveal.
        private void GuardOpeningSurface(IntPtr hwnd,WindowPosition p,Matrix scale)
        {
            if(guardedWindow!=IntPtr.Zero || !_isExpanded || folding || shell.Clip==null || shell.Progress!=0)return;
            var start=shell.Clip.Bounds;
            if(start.IsEmpty)return;
            var origin=shell.TranslatePoint(new Point(),_win);
            start.Offset(origin.X,origin.Y);
            int x=Math.Max(0,(int)(start.Left*scale.M11/2)),y=Math.Max(0,(int)(start.Top*scale.M22/2));
            if(x<start.Width*scale.M11 && y<start.Height*scale.M22)return;
            var region=CreateRectRgn(x,y,p.width,p.height);
            if(region==IntPtr.Zero)return;
            // Windows owns the region only after a successful call.
            if(SetWindowRgn(hwnd,region,false)==0){DeleteObject(region);return;}
            guardedWindow=hwnd;
            if(guardTimer==null){
                guardTimer=new DispatcherTimer(DispatcherPriority.Render){Interval=TimeSpan.FromMilliseconds(50)};
                guardTimer.Tick+=delegate{ReleaseOpeningGuard();};
            }
            guardTimer.Start();
        }
        // WPF SizeToContent normally grows the HWND at its OLD top-left before
        // SizeChanged runs. Pin the already arranged avatar in that same resize.
        private IntPtr AnchorResize(IntPtr hwnd,int msg,IntPtr wParam,IntPtr lParam,ref bool handled)
        {
            const int WM_WINDOWPOSCHANGING=0x0046;
            const uint SWP_NOSIZE=1, SWP_NOMOVE=2, SWP_NOCOPYBITS=0x0100;
            if(msg!=WM_WINDOWPOSCHANGING || moving || _closing || !_win.IsVisible)return IntPtr.Zero;
            var p=(WindowPosition)Marshal.PtrToStructure(lParam,typeof(WindowPosition));
            if((p.flags & (SWP_NOSIZE|SWP_NOMOVE))!=SWP_NOMOVE || p.width<=0 || p.height<=0)return IntPtr.Zero;
            var avatar=_isExpanded?headerAvatar:miniAvatar;
            if(avatar==null || !avatar.IsArrangeValid || !shell.IsAncestorOf(avatar))return IntPtr.Zero;
            var scale=ToDevice(_win);
            var work=WorkArea();
            var size=new Size(p.width/scale.M11,p.height/scale.M22);
            var position=scale.Transform(PlaceAvatar(PanelWorkArea(work),size,AvatarLocal(),EffectiveAnchor(work)));
            p.x=(int)Math.Round(position.X);p.y=(int)Math.Round(position.Y);
            p.flags&=~SWP_NOMOVE;
            // Do not carry a copy of the old top-left corner into the new HWND area.
            p.flags|=SWP_NOCOPYBITS;
            GuardOpeningSurface(hwnd,p,scale);
            Marshal.StructureToPtr(p,lParam,false);
            return IntPtr.Zero; // Windows and WPF must still process the new bounds.
        }
        private void QueuePositionCheck()
        {
            if(positionQueued || moving || _closing || !_win.IsVisible)return;
            positionQueued=true;
            _win.Dispatcher.BeginInvoke(DispatcherPriority.Render,new Action(delegate{
                positionQueued=false;
                PositionWindow();
            }));
        }
        private void PositionWindow()
        {
            if(moving || !_win.IsVisible)return;
            var work=WorkArea();
            if(!_isExpanded && miniAvatar!=null){
                bool left=OpensToRight(PanelWorkArea(work),DesiredAnchor(work),PreferredWidth);
                if(openToRight!=left){
                    // Keep source badges on the side into which the frame grows.
                    openToRight=left;
                    mini.Children.Remove(miniAvatar);
                    mini.Children.Insert(left?0:mini.Children.Count,miniAvatar);
                }
            }
            ApplyWindowBounds(work);
            _win.UpdateLayout();
            var position=PlaceAvatar(PanelWorkArea(work),new Size(_win.ActualWidth,_win.ActualHeight),
                                     AvatarLocal(),EffectiveAnchor(work));
            _win.Left=position.X;_win.Top=position.Y;
        }
        private void RememberAvatarPosition()
        {
            var local=AvatarLocal();
            _customX=_win.Left+local.X+CompactAvatarRight;
            _customY=_win.Top+local.Y-CompactAvatarTop;
        }
        private static Point CursorPixels()
        {
            var p=System.Windows.Forms.Cursor.Position;
            return new Point(p.X,p.Y);
        }
        private bool MoveWithPointer(Point pointer)
        {
            var inverse=ToDevice(_win);inverse.Invert();
            var delta=inverse.Transform(pointer-dragStart);
            if(!dragChanged && delta.Length<5)return false;
            if(!dragChanged && folding)Transition(true);
            dragChanged=true;
            _win.Left=dragLeft+delta.X;
            _win.Top=dragTop+delta.Y;
            return true;
        }
        private void EndPointerMove(bool click)
        {
            if(!moving)return;
            moving=false;
            bool toggle=click && startedOnAvatar && !dragChanged;
            startedOnAvatar=false;
            if(_win.IsMouseCaptured)_win.ReleaseMouseCapture();
            if(dragChanged) {
                var previous=WorkArea();
                expandedAnchor=null;
                RememberAvatarPosition();
                _hasCustomPos=true;
                var current=WorkArea();
                if(_isExpanded && (Math.Abs(current.Width-previous.Width)>1 || Math.Abs(current.Height-previous.Height)>1 ||
                   openToRight!=OpensToRight(PanelWorkArea(current),DesiredAnchor(current),PreferredWidth) ||
                   opensUp!=OpensUp(PanelWorkArea(current),DesiredAnchor(current))))
                    Build();
                PositionWindow();
                RememberAvatarPosition();
                SavePrefs();
            } else if(toggle) ToggleWidget();
            else if(finishAfterRelease)FinishTransition();
        }
        private void ToggleWidget()
        {
            if(IsHarnessLivePreview){if(AtHarnessQuotas)GoBack();else OpenHarnessQuotas();return;}
            if(_isExpanded && !folding)SetExpanded(false);
            else OpenCompact();
        }
        private static DependencyObject ParentOf(DependencyObject obj)
        {
            var content=obj as FrameworkContentElement;
            if(content!=null)return content.Parent;
            return obj is Visual || obj is System.Windows.Media.Media3D.Visual3D?VisualTreeHelper.GetParent(obj):null;
        }
        // 2: avatar (click or drag), 1: empty grip area (drag only), 0: another control/content.
        private int GestureTarget(DependencyObject source,double y)
        {
            for(var current=source;current!=null;current=ParentOf(current)){
                if(current==miniAvatar || current==headerAvatar)return 2;
                if(current is ButtonBase || current is TextBoxBase || current is ScrollBar || current is Thumb)return 0;
                if(current==headerRow)return 1;
                if(current==shell)break;
            }
            return !_isExpanded || (!opensUp && y<=44)?1:0;
        }
        private void ShowCompact()
        {
            _isExpanded=false;_showSettings=false;homeQuota=false;nativeFocus=null;expandedAnchor=null;
            Build();
        }
        private void SetExpanded(bool expand)
        {
            bool animate=Motion && _win.IsVisible;
            if(!expand){
                DismissQuota();
                if(!animate || !_isExpanded)ShowCompact();
                else if(!folding)Transition(false);
                return;
            }
            if(_isExpanded){
                if(folding && animate)Transition(true);
                else if(!animate)StopTransition();
                return;
            }
            expandedAnchor=CaptureCompactAnchor();
            if(expandedAnchor.HasValue){
                var origin=shell.TranslatePoint(new Point(),_win);
                var local=AvatarLocal();
                compactFrame=new Rect(origin.X-local.X,origin.Y-local.Y,shell.ActualWidth,shell.ActualHeight);
                compactBadges=mini.Children.Count-1;compactOnLeft=openToRight;
                if(animate)shell.SaveBadges(mini,miniAvatar);
            }
            _isExpanded=true;
            if(!_showSettings)ResetHomeView();
            bool reveal=animate && expandedAnchor.HasValue;
            Build(reveal);
            if(reveal)Transition(true);
        }
        private void CloseWidget() { _win.Close(); }
        public void Run()
        {
            if(IsHarnessLivePreview && (!_demoMode || !StartHarnesses))throw new InvalidOperationException("Invalid live preview.");
            if (!_demoMode) LoadApiKey();
            var app=new Application { ShutdownMode=ShutdownMode.OnMainWindowClose };
            shell=new FrameBorder { Background=Surface,BorderBrush=BrushFromHex("#38393B"), BorderThickness=new Thickness(1) };
            frameHost.Children.Add(shell);
            _win=new Window { Title="MultiTool Relay", Background=Clear, AllowsTransparency=true, WindowStyle=WindowStyle.None,
                ResizeMode=ResizeMode.NoResize, SizeToContent=SizeToContent.WidthAndHeight, ShowInTaskbar=false,
                ShowActivated=false, Topmost=_isPinned, FontFamily=new FontFamily("Segoe UI"), Content=frameHost, UseLayoutRounding=true };
            bool capture=!String.IsNullOrEmpty(_capturePath);
            LoadLogos();
            var tick=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(500)};
            tick.Tick+=delegate{
                if(_stopSignal!=null && _stopSignal.WaitOne(0)){CloseWidget();return;}
                if(updateTip!=null && (moving || !_win.IsVisible || watch.ElapsedMilliseconds>=hideUpdateTip))CloseUpdateTip();
                if(releaseNotice!=null && (moving || !_win.IsVisible))CloseReleaseNotice();
                RetryExactRelease();CheckUpdates();
                if(releaseNotice==null && updateTip==null && !checkingUpdate && !installingExact &&
                   LaterTag(availableTag,installedTag) && updateResult!=1)NotifyRelease(availableTag,false);
                if(!_win.IsVisible)return;
                if(AtHarnesses || IsHome)PollHarnesses();
                if(IsHome)UpdateTimers();else if(AtDetail)UpdateReasoningClocks();
            };tick.Start();
            var quotaClock=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(1250)};
            quotaClock.Tick+=delegate {
                if(!_win.IsVisible){HideModelQuotaHover();return;}
                if(IsHome)PollQuotaCapabilities();
                if(IsHome || homeQuota){ReadQuotasIfDue();PaintQuotaTab();if(IsHome)DrawQuotas(snap);}
            };
            quotaClock.Start();
            _win.Closed+=delegate{quotaClock.Stop();HideModelQuotaHover();};
            var look=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(33)};
            look.Tick+=delegate{FollowPointer();};look.Start();
            _win.Closed+=delegate{look.Stop();};
            if (!capture && !_demoMode) {
                var installedSetup=InstalledUpdater(out installedTag);
                supportsUpdates=installedSetup!=null && (installedTag=="v"+WidgetVersion || PendingRepair(installedSetup));
                _stopSignal=new EventWaitHandle(false,EventResetMode.ManualReset,@"Local\MultiToolRelayWidget.Stop");
                SetupTray();
                _win.IsVisibleChanged+=delegate{UpdateTrayVisibility();};
            }
            _win.SourceInitialized+=delegate {
                var hwnd=new WindowInteropHelper(_win).Handle;
                HwndSource.FromHwnd(hwnd).AddHook(AnchorResize);
                if (capture || _demoMode) return;
                if (NativeMethods.RegisterHotKey(hwnd,1,NativeMethods.MOD_CONTROL | NativeMethods.MOD_SHIFT,NativeMethods.VK_M)) {
                    HwndSource.FromHwnd(hwnd).AddHook(WndProc);
                    _win.Closing+=delegate { NativeMethods.UnregisterHotKey(hwnd,1); };
                } else Notice(T("Ctrl+Shift+M уже занято","Ctrl+Shift+M is unavailable"));
            };
            _win.Deactivated+=delegate{DismissQuota();};
            _win.IsVisibleChanged+=delegate{if(!_win.IsVisible){HideModelQuotaHover();DismissQuota();}};
            _win.PreviewMouseDown+=delegate(object sender,MouseButtonEventArgs e){
                DismissQuota(e.ChangedButton==MouseButton.Left?e.OriginalSource as DependencyObject:null);
            };
            _win.PreviewMouseWheel+=delegate{DismissQuota();};
            _win.Closing+=delegate{ReleaseOpeningGuard();_closing=true;DismissQuota();CloseUpdateTip();};
            _win.Closed+=delegate {
                tick.Stop();
                DisposeTray();
                if(_stopSignal!=null){_stopSignal.Dispose();_stopSignal=null;}
            };
            TextOptions.SetTextFormattingMode(_win,TextFormattingMode.Display);
            _win.PreviewKeyDown+=delegate(object sender,KeyEventArgs e) {
                if(e.Key==Key.Escape) {
                    if(!DismissQuota())GoBack();e.Handled=true;
                } else if(Keyboard.Modifiers==ModifierKeys.Control) {
                    if(IsHarnessLivePreview){
                        if(e.Key==Key.H)ToggleWidget();
                        e.Handled=true;return;
                    }
                    if(e.Key==Key.F || e.Key==Key.K) {
                        if(searching && search!=null){search.Focus();search.SelectAll();}else SearchMode();
                        e.Handled=true;
                    }
                    else if(e.Key==Key.H && _isExpanded && (IsHome || _showSettings)) {
                        if(homeQuota){page=0;CloseHomeQuotas();}
                        else {homeQuota=false;page=0;Home();}
                        e.Handled=true;
                    }
                    else if(e.Key==Key.L && _isExpanded && _showSettings) {
                        OpenRelayJournal(true);e.Handled=true;
                    }
                    else if(e.Key==Key.L && _isExpanded && focused==null && !_showSettings) {
                        if(streamView)ShowMainScreen();else OpenRelayJournal(false);e.Handled=true;
                    }
                }
            };
            _win.PreviewMouseLeftButtonDown+=delegate(object sender,MouseButtonEventArgs e) {
                int target=GestureTarget(e.OriginalSource as DependencyObject,e.GetPosition(shell).Y);
                if(target==0 || moving)return;
                dragStart=CursorPixels();dragLeft=_win.Left;dragTop=_win.Top;
                dragChanged=false;startedOnAvatar=target==2;
                moving=_win.CaptureMouse();
                if(moving)e.Handled=true;
                else startedOnAvatar=false;
            };
            _win.PreviewMouseMove+=delegate(object sender,MouseEventArgs e) {
                if(!moving)return;
                if(e.LeftButton!=MouseButtonState.Pressed){EndPointerMove(false);return;}
                if(MoveWithPointer(CursorPixels()))e.Handled=true;
            };
            _win.PreviewMouseLeftButtonUp+=delegate(object sender,MouseButtonEventArgs e) {
                if(!moving)return;
                MoveWithPointer(CursorPixels());EndPointerMove(true);e.Handled=true;
            };
            _win.LostMouseCapture+=delegate { EndPointerMove(false); };
            if(UseDemoFixtures) {
                board=_json.DeserializeObject(@"{
                    ""sessions"":[
                    {""client"":""OpenCode"",""path"":""C:\\Projects\\storefront"",""title"":""Проверить корзину перед релизом"",""state"":""ask"",""kind"":""bash"",""model"":""deepseek-v4.1-flash"",""request"":{""id"":""test"",""action"":""bash"",""resources"":[""npm test -- cart/checkout.test.ts""],""message"":""Запустить тесты оформления заказа после правок в расчёте скидок.""}},
                    {""client"":""T3"",""path"":""C:\\Projects\\studio"",""title"":""Сгладить движение камеры"",""preview"":""Проверяю плавность движения при 30 и 60 кадрах в секунду."",""state"":""running"",""model"":""deepseek-v4.1-flash"",""variant"":""high""},
                    {""client"":""T3"",""path"":""C:\\Projects\\storefront"",""title"":""Фильтры каталога"",""preview"":""Фильтры сохраняются в адресной строке. Все 14 тестов прошли."",""state"":""done"",""files"":3,""additions"":84,""deletions"":12,""model"":""gigachat-4-moa""},
                    {""client"":""OpenCode"",""path"":""C:\\Projects\\studio"",""title"":""Добавить тесты для экспорта"",""state"":""idle"",""model"":""deepseek-v4-flash""},
                    {""client"":""T3"",""path"":""C:\\Projects\\storefront"",""title"":""Обновить поиск по каталогу"",""state"":""idle"",""model"":""gigachat-4""}],
                    ""issues"":[]}") as Dictionary<string,object>;
            }
            if(UseDemoFixtures){
                int counter=0;
                foreach(var item in GetList(board,"sessions")) {
                    item["id"]="demo"+counter;
                    item["updated"]=(long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalMilliseconds-60000*(counter*counter+1);
                    if(counter==1)item["started"]=NowMs-326000;
                    counter++;
                }
            }
            if(StartHarnesses){_showSettings=harnessView=true;harnessQuotaView=StartHarnessQuotas;homeQuota=StartHarnessQuotas && !IsHarnessLivePreview;}
            SetExpanded(_startExpanded || _startSettings || StartHarnesses);
            if (UseDemoFixtures) {
                desktop=true;
                Receive(BuildDemoSnapshot());
                for(int i=0;i<samples.Length;i++) samples[i]=Math.Round(12+Math.Abs(Math.Cos(i*.21)*Math.Sin(i*.85))*80);
                if (_showToastPreview) Notice(T("Запрос завершён  ·  0:42","Request ended  ·  0:42"));
                Refresh();
            } else if(!_demoMode)Poll();
            _win.SizeChanged+=delegate{QueuePositionCheck();};
            if(!capture && !_demoMode && StartInTray){
                new WindowInteropHelper(_win).EnsureHandle();
                UpdateTrayVisibility();StartUpdates();
                app.Run();return;
            }
            _win.Show(); PositionWindow();QueuePositionCheck();
            StartUpdates();
            if (capture) {
                var timer=new DispatcherTimer { Interval=TimeSpan.FromMilliseconds(_demoMode?450:2400) };
                timer.Tick+=delegate { timer.Stop(); CaptureWindowPng(_capturePath); CloseWidget(); };
                timer.Start();
            }
            app.Run(_win);
        }
        private IntPtr WndProc(IntPtr hwnd,int msg,IntPtr wParam,IntPtr lParam,ref bool handled)
        {
            if(msg==NativeMethods.WM_HOTKEY && wParam.ToInt32()==1) {
                bool expand=!_win.IsVisible || !_isExpanded || folding;
                _win.Show(); SetExpanded(expand); if(expand) _win.Activate(); handled=true;
            }
            return IntPtr.Zero;
        }

        private void UpdateTrayVisibility()
        {
            if(_trayIcon==null)return;
            bool show=!_win.IsVisible && !_closing;
            if(_trayIcon.Visible!=show)_trayIcon.Visible=show;
            if(!show && _trayIcon.ContextMenuStrip!=null && _trayIcon.ContextMenuStrip.Visible)_trayIcon.ContextMenuStrip.Close();
        }
        private void DisposeTray()
        {
            var old=_trayIcon;
            _trayIcon=null;
            if(old==null)return;
            var menu=old.ContextMenuStrip;
            var mark=old.Icon;
            old.Visible=false;
            old.Dispose();
            if(menu!=null)menu.Dispose();
            if(mark!=null)mark.Dispose();
        }
        // Keep NotifyIcon's native menu owner while the WPF window is hidden:
        // Windows handles focus, taskbar placement, arrow keys, Escape and dismissal.
        // Only the paint is ours, using exactly the same labels and icons as RelayMenu.
        private sealed class TrayRenderer : Forms.ToolStripRenderer
        {
            internal readonly double Scale;
            internal TrayRenderer(double scale){Scale=scale;}
            internal int Px(int dip){return (int)Math.Round(dip*Scale);}
            internal static Gdi.Color ColorOf(Brush b)
            {
                var c=((SolidColorBrush)b).Color;
                return Gdi.Color.FromArgb(c.R,c.G,c.B);
            }
            internal Gdi.Drawing2D.GraphicsPath Rounded(Gdi.Size size,int radius,int inset=0)
            {
                var path=new Gdi.Drawing2D.GraphicsPath();
                int d=Px(radius*2),right=size.Width-inset-d,bottom=size.Height-inset-d;
                path.AddArc(inset,inset,d,d,180,90);
                path.AddArc(right,inset,d,d,270,90);
                path.AddArc(right,bottom,d,d,0,90);
                path.AddArc(inset,bottom,d,d,90,90);
                path.CloseFigure();
                return path;
            }
            protected override void OnRenderToolStripBackground(Forms.ToolStripRenderEventArgs e)
            {
                using(var fill=new Gdi.SolidBrush(ColorOf(Tile)))e.Graphics.FillRectangle(fill,e.ToolStrip.ClientRectangle);
            }
            protected override void OnRenderToolStripBorder(Forms.ToolStripRenderEventArgs e)
            {
                e.Graphics.SmoothingMode=Gdi.Drawing2D.SmoothingMode.AntiAlias;
                using(var path=Rounded(e.ToolStrip.ClientSize,10,1))
                using(var pen=new Gdi.Pen(ColorOf(Edge),(float)Scale))e.Graphics.DrawPath(pen,path);
            }
            protected override void OnRenderMenuItemBackground(Forms.ToolStripItemRenderEventArgs e)
            {
                if(!e.Item.Selected && !e.Item.Pressed)return;
                e.Graphics.SmoothingMode=Gdi.Drawing2D.SmoothingMode.AntiAlias;
                using(var path=Rounded(e.Item.Size,6))
                using(var fill=new Gdi.SolidBrush(ColorOf(Edge)))e.Graphics.FillPath(fill,path);
            }
            protected override void OnRenderItemText(Forms.ToolStripItemTextRenderEventArgs e)
            {
                e.Graphics.DrawImageUnscaled((Gdi.Bitmap)e.Item.Tag,Px(9),0);
            }
        }
        private void TrayCommand(Forms.ContextMenuStrip menu,string icon,string label,Action action)
        {
            var theme=(TrayRenderer)menu.Renderer;
            // ContextMenuStrip rewrites Padding during layout. Use item margins
            // instead, so the native selection has identical insets on all sides.
            int inset=theme.Px(5),top=menu.Items.Count==0?Math.Max(0,inset-menu.DisplayRectangle.Top):0;
            var item=new Forms.ToolStripMenuItem(label){
                AccessibleName=label,AutoSize=false,ShowShortcutKeys=false,AutoToolTip=false,
                DisplayStyle=Forms.ToolStripItemDisplayStyle.Text,Margin=new Forms.Padding(inset,top,0,0),
                Size=new Gdi.Size(menu.ClientSize.Width-2*inset,theme.Px(32))};
            var header=MenuLabel(icon,label);
            TextOptions.SetTextFormattingMode(header,TextFormattingMode.Display);
            var art=TrayBitmap(header,item.Width-theme.Px(18),item.Height,theme.Scale);
            item.Tag=art;item.Disposed+=delegate{art.Dispose();};
            item.Click+=delegate{action();};
            menu.Items.Add(item);
        }
        private Forms.ContextMenuStrip TrayMenu(double scale=0)
        {
            var menu=new Forms.ContextMenuStrip{
                ShowImageMargin=false,ShowCheckMargin=false,ShowItemToolTips=false,DropShadowEnabled=false,
                AutoClose=true,AutoSize=false,CanOverflow=false,LayoutStyle=Forms.ToolStripLayoutStyle.VerticalStackWithOverflow,
                BackColor=TrayRenderer.ColorOf(Tile),ForeColor=TrayRenderer.ColorOf(Ink)};
            if(scale<=0)using(var g=menu.CreateGraphics())scale=g.DpiX/96.0;
            var theme=new TrayRenderer(scale);
            menu.Renderer=theme;
            menu.Size=new Gdi.Size(theme.Px(184),2*(theme.Px(32)+theme.Px(5)));
            TrayCommand(menu,"home",T("Развернуть виджет","Expand widget"),delegate{_win.Show();SetExpanded(true);_win.Activate();});
            TrayCommand(menu,"close",T("Закрыть виджет","Close widget"),CloseWidget);
            using(var shape=theme.Rounded(menu.ClientSize,10))menu.Region=new Gdi.Region(shape);
            return menu;
        }
        private void SetupTray()
        {
            if(_trayIcon!=null)return;
            _trayIcon=new Forms.NotifyIcon{Text="MultiTool Relay",Icon=TrayMark(),Visible=false,ContextMenuStrip=TrayMenu()};
            _trayIcon.BalloonTipClicked+=delegate{
                if(_closing)return;
                harnessView=false;_showSettings=true;
                if(!_win.IsVisible)_win.Show();
                if(_isExpanded)Build();else SetExpanded(true);
                _win.Activate();
            };

            _trayIcon.MouseClick += delegate(object s, System.Windows.Forms.MouseEventArgs e)
            {
                if (e.Button == System.Windows.Forms.MouseButtons.Left)
                {
                    if (!_win.IsVisible) { _win.Show(); SetExpanded(true); }
                    else ToggleWidget();
                    PositionWindow();
                }
            };
        }

        private string HttpCall(string method, string path, string jsonBody, int timeoutMs)
        {
            var req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + _port + path);
            req.Method = method;
            req.Proxy = null;
            req.AllowAutoRedirect = false;
            req.Timeout = timeoutMs;
            req.ReadWriteTimeout = timeoutMs;
            if (!string.IsNullOrEmpty(_apiKey)) req.Headers["Authorization"] = "Bearer " + _apiKey;
            if (jsonBody != null)
            {
                req.ContentType = "application/json";
                byte[] bytes = Encoding.UTF8.GetBytes(jsonBody);
                req.ContentLength = bytes.Length;
                using (var st = req.GetRequestStream()) st.Write(bytes, 0, bytes.Length);
            }
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
            {
                return sr.ReadToEnd();
            }
        }

        private void UpdateStreamSource(Dictionary<string,object> record)
        {
            string sid=GetStr(record,"origin_session","");
            string hint=GetStr(record,"origin_harness","");
            string origin=sid==""?"":hint+"|"+sid;
            activeOrigin=origin;
            originButton.Visibility=Visibility.Collapsed;
            if(origin==""){return;}
            if(origin!=requestedOrigin){
                requestedOrigin=origin;
                originTarget=null;originRetry=0;
            }
            if(originTarget!=null){
                string client=GetStr(originTarget,"client","");
                if(client!="OpenCode" && client!="T3")return;
                string label=T("Открыть в ","Open in ")+client;
                if(AutomationProperties.GetName(originButton)!=label){
                    originButton.Content=Prefix(Logo(client,16),Label(label,12,Ink,true),6);
                    AutomationProperties.SetHelpText(originButton,T("Открыть исходную сессию","Open the original session"));
                    AutomationProperties.SetName(originButton,label);
                }
                originButton.Visibility=Visibility.Visible;
                return;
            }
            if(_demoMode || connectionLost || checkingOrigin || watch.ElapsedMilliseconds<originRetry)return;
            checkingOrigin=true;
            Adapter(new Dictionary<string,object>{{"op","source_target"},{"id",sid},{"harness",hint}},delegate(Dictionary<string,object> data){
                checkingOrigin=false;
                if(_closing)return;
                if(requestedOrigin==origin){
                    originTarget=GetDict(data,"target");
                    originRetry=watch.ElapsedMilliseconds+10000;
                }
                Refresh();
            });
        }
        private static string OpenCodeLink(string id)
        {
            if(!System.Text.RegularExpressions.Regex.IsMatch(id,@"\Ases[A-Za-z0-9._-]{1,253}\z") || id.Contains(".."))
                throw new InvalidDataException();
            return "opencode://session/"+id;
        }
        private bool jumpPending;
        private static string T3Link(string id,string environment)
        {
            if(!System.Text.RegularExpressions.Regex.IsMatch(id,@"\A[A-Za-z0-9_][A-Za-z0-9_:-]{0,149}\z"))
                throw new InvalidDataException();
            return "t3code://threads/"+Guid.ParseExact(environment,"D").ToString()+"/"+Uri.EscapeDataString(id);
        }
        private static bool T3ProtocolAvailable()
        {
            using(var key=Microsoft.Win32.Registry.ClassesRoot.OpenSubKey("t3code"))
                return key!=null && key.GetValue("URL Protocol")!=null;
        }
        private void JumpNotice(string ru,string en)
        {
            Notice(T(ru,en)); Refresh();
        }
        private void OpenSessionLink(string link)
        {
            try {
                using(Process.Start(new ProcessStartInfo(link){UseShellExecute=true})){}
                SetExpanded(false);
            } catch {
                JumpNotice("Не удалось открыть ссылку на сессию","Could not open session link");
            }
        }
        private void JumpSession(Dictionary<string,object> item)
        {
            if(_demoMode){JumpNotice("Демо · переход отключён","Demo · switch disabled");return;}
            if(jumpPending)return;
            string id=GetStr(item,"id","");
            string client=GetStr(item,"client","");
            try {
                if(client=="OpenCode"){OpenSessionLink(OpenCodeLink(id));return;}
                if(client!="T3")throw new InvalidDataException();
                if(!T3ProtocolAvailable()){
                    JumpNotice("Переход в T3 недоступен: Windows не видит приложение","T3 link is unavailable: Windows cannot find the app");
                    return;
                }
                jumpPending=true;
                Adapter(new Dictionary<string,object>{{"op","t3_target"},{"client","T3"},{"id",id}},delegate(Dictionary<string,object> result){
                    jumpPending=false;
                    if(_closing)return;
                    if(result!=null && GetStr(result,"error","")=="missing_session"){
                        nextSync=0;
                        JumpNotice("Диалог больше не в списке T3. Список обновляется.","This session is no longer listed in T3. Refreshing sessions.");
                        return;
                    }
                    string env=result==null?"":GetStr(result,"environment","");
                    if(env==""){
                        JumpNotice("Не удалось проверить диалог в T3","Could not verify the T3 session");
                        return;
                    }
                    try { OpenSessionLink(T3Link(id,env)); }
                    catch { JumpNotice("Не удалось открыть ссылку на сессию","Could not open session link"); }
                });
            } catch {
                jumpPending=false;
                JumpNotice("Не удалось открыть ссылку на сессию","Could not open session link");
            }
        }
        private void CaptureWindowPng(string path)
        {
            try
            {
                _win.UpdateLayout();
                var rtb = new RenderTargetBitmap((int)Math.Ceiling(shell.ActualWidth), (int)Math.Ceiling(shell.ActualHeight), 96, 96, PixelFormats.Pbgra32);
                // Exclude the transparent input-through margin, including in demo captures.
                var drawn=new DrawingVisual();
                var area=new Rect(shell.RenderSize);
                var bounds=new Rect(shell.TranslatePoint(new Point(),_win),shell.RenderSize);
                var image=new VisualBrush(_win){AutoLayoutContent=false,ViewboxUnits=BrushMappingMode.Absolute,Viewbox=bounds};
                using(var context=drawn.RenderOpen())context.DrawRectangle(image,null,area);
                rtb.Render(drawn);
                var enc = new PngBitmapEncoder();
                enc.Frames.Add(BitmapFrame.Create(rtb));
                using (var fs = File.Create(path)) enc.Save(fs);
            }
            catch { throw; }
        }

        private static bool IsProcessRunning(string name)
        {
            try { var all=Process.GetProcessesByName(name); foreach(var p in all)p.Dispose();return all.Length>0; } catch { return false; }
        }

        private static string ShortModel(string model)
        {
            if (string.IsNullOrEmpty(model)) return "Model";
            if (model == "deepseek-v4.1-flash") return "DeepSeek V4.1 Flash";
            if (model == "deepseek-v4-flash") return "DeepSeek V4 Flash";
            if (model == "gigachat-4-moa") return "GigaChat 4 MoA";
            if (model == "gigachat-4") return "GigaChat 4";
            return model;
        }

        private static string FormatTimer(int sec)
        {
            if (sec < 0) sec = 0;
            int m = sec / 60, s = sec % 60;
            return m + ":" + (s < 10 ? "0" + s : s.ToString());
        }

        private static string FormatSpacedInt(int n)
        {
            return n.ToString("N0", CultureInfo.GetCultureInfo("ru-RU")).Replace('\u00A0', ' ');
        }

        private static string FormatCompactNum(int n)
        {
            if (n >= 1000000) return (n / 1000000.0).ToString("0.0", CultureInfo.InvariantCulture) + "M";
            if (n >= 1000) return (n / 1000.0).ToString("0.0", CultureInfo.InvariantCulture) + "k";
            return n.ToString();
        }

        private static Dictionary<string, object> GetDict(Dictionary<string, object> d, string key)
        {
            if (d == null || !d.ContainsKey(key)) return null;
            return d[key] as Dictionary<string, object>;
        }

        private static List<Dictionary<string, object>> GetList(Dictionary<string, object> d, string key)
        {
            var outList = new List<Dictionary<string, object>>();
            if (d == null || !d.ContainsKey(key)) return outList;
            var raw = d[key] as IList;
            if (raw == null) return outList;
            foreach (var item in raw)
            {
                var dict = item as Dictionary<string, object>;
                if (dict != null) outList.Add(dict);
            }
            return outList;
        }

        private static string GetStr(Dictionary<string, object> d, string key, string fallback)
        {
            if (d == null || !d.ContainsKey(key) || d[key] == null) return fallback;
            return d[key].ToString();
        }

        private static int GetInt(Dictionary<string, object> d, string key, int fallback)
        {
            if (d == null || !d.ContainsKey(key) || d[key] == null) return fallback;
            try { return Convert.ToInt32(d[key]); } catch { return fallback; }
        }

        private Dictionary<string, object> BuildDemoSnapshot()
        {
            var raw = @"{
              ""status"": ""ok"",
              ""models"": [""deepseek-v4.1-flash"", ""deepseek-v4-flash"", ""gigachat-4"", ""gigachat-4-moa""],
              ""worker"": { ""stage"": ""generating"" },
              ""queue"": { ""queued"": 0, ""running"": 1, ""capacity"": 4 },
              ""stats"": { ""completed"": 3, ""tools"": 2, ""errors"": 1, ""total_tokens"": 14820 },
              ""config"": { ""idle_timeout"": 300, ""request_deadline"": 3600, ""max_queue_wait"": 300, ""enabled"": true },
              ""active_jobs"": [{""id"":""a01234567890"", ""phase"":""running""}],
              ""active"": {
                ""title"": ""Как сделать движение камеры плавным?"", ""model"": ""deepseek-v4.1-flash"", ""variant"": ""high"", ""stage"": ""generating"",
                ""step"": 3, ""elapsed_sec"": 42, ""idle_sec"": 1, ""input_chars"": 48380, ""chars"": 3420
              },
              ""live"": {
                ""reasoning"": ""Checking middleware in src/auth.ts…"",
                ""text"": ""Камера теперь следует за персонажем с небольшим запаздыванием. В начале движения она мягко разгоняется, а при остановке плавно догоняет героя.\n\nЧто изменилось\n\n• Скорость зависит от времени между кадрами.\n• На границе уровня камера останавливается.\n• При рывке персонаж остаётся в кадре.""
              },
              ""history"": [
                { ""ts"": ""21:48:10"", ""kind"": ""error"", ""model"": ""deepseek-v4.1-flash"", ""detail"": ""deepseek-v4.1-flash: 422 retry schema"", ""duration_sec"": 18, ""snippet"": ""Guided retry recovered JSON schema"" },
                { ""ts"": ""21:49:02"", ""kind"": ""answer"", ""model"": ""deepseek-v4.1-flash"", ""detail"": ""deepseek-v4.1-flash: test_cases"", ""duration_sec"": 12, ""snippet"": ""Added unit tests for refresh hook"" },
                { ""ts"": ""21:50:15"", ""kind"": ""tool"", ""model"": ""deepseek-v4.1-flash"", ""detail"": ""deepseek-v4.1-flash: edit src/camera.ts"", ""duration_sec"": 6, ""prompt_full"": ""Сделай плавное движение камеры."", ""reasoning"": ""Проверяю границы кадра."", ""output_full"": ""Изменён файл src/camera.ts\n\nКамера плавно перемещается за персонажем и не выходит за границы уровня."" }
              ]
            }";
            return _json.DeserializeObject(raw) as Dictionary<string, object>;
        }
    }
}
'@

Add-Type -TypeDefinition $csharp -ReferencedAssemblies @(
  'PresentationFramework',
  'PresentationCore',
  'WindowsBase',
  'System.Xaml',
  'UIAutomationProvider',
  'UIAutomationClient',
  'UIAutomationTypes',
  'System.Web.Extensions',
  'System.Drawing',
  'System.Windows.Forms'
)

$mutex = $null
if (-not $Demo -and -not $CapturePath) {
  $createdNew = $false
  $mutex = New-Object System.Threading.Mutex($true, 'Local\MultiToolRelayWidget', [ref]$createdNew)
  if (-not $createdNew) { exit 0 }
}

try {
  $widget = New-Object MultiToolRelayWidget.WidgetApp($Root, $Port, $Demo.IsPresent, $Expanded.IsPresent, $Settings.IsPresent, $Toast.IsPresent, $Lang, $CapturePath)
  $widget.AdapterPath = Join-Path $PSScriptRoot 'relay_sessions.py'
  $widget.StartInTray = $StartInTray.IsPresent
  $widget.IsHarnessLivePreview = $HarnessLivePreview.IsPresent
  $widget.StartHarnesses = $Harnesses.IsPresent -or $HarnessQuotas.IsPresent -or $HarnessLivePreview.IsPresent
  $widget.StartHarnessQuotas = $HarnessQuotas.IsPresent
  $widget.Run()
} finally {
  if ($mutex) {
    try { $mutex.ReleaseMutex() } catch {}
    $mutex.Dispose()
  }
}

# The old process has disposed its tray icon, hotkey, stop event and singleton.
# Only the successful local Setup path above can request a new widget.
if ($widget.ResumeView -and -not $Demo -and -not $CapturePath) {
  $view = switch ($widget.ResumeView) {
    'Settings' { '-Settings' }
    'Expanded' { '-Expanded' }
    'Tray' { '-StartInTray' }
    default { '' }
  }
  $launch = '-NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Root "{1}" -Port {2} {3}' -f $PSCommandPath,$PSScriptRoot,$Port,$view
  Start-Process -WindowStyle Hidden -FilePath (Join-Path $PSHOME 'powershell.exe') -WorkingDirectory $PSScriptRoot -ArgumentList $launch
}

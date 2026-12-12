# Render the shipping art from one 30-unit companion. Windows PowerShell 5.1, no external tools.
#   powershell -NoProfile -STA -File .\assets\render-brand.ps1
param([string]$OutDir = $PSScriptRoot)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName WindowsBase,PresentationCore,PresentationFramework
$logos = Get-Content -LiteralPath (Join-Path (Split-Path $PSScriptRoot -Parent) 'widget-icons.json') -Raw | ConvertFrom-Json
$null = [IO.Directory]::CreateDirectory($OutDir)
Add-Type -ReferencedAssemblies 'WindowsBase','PresentationCore','PresentationFramework','System.Xaml' -TypeDefinition @'
using System;
using System.IO;
using System.Globalization;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

public static class RelayArt {
    // Matches Beacon(true,false) in widget.ps1: face, glass, two eyes and separate foot.
    const string Black="#08090B", Frame="#777F89", Foot="#A2A4AA", Eyes="#16D891", Mint="#8DD5B5";
    static SolidColorBrush Ink(string hex) {
        return new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));
    }
    static void Box(DrawingContext d,string color,double x,double y,double w,double h,double r) {
        d.DrawRoundedRectangle(Ink(color),null,new Rect(x,y,w,h),r,r);
    }
    static void Companion(DrawingContext d,double x,double y,double scale) {
        d.PushTransform(new MatrixTransform(scale,0,0,scale,x-15*scale,y-14.5*scale));
        Box(d,Foot,8,24,14,3,1.5);
        Box(d,Frame,2,2,26,20,6);
        Box(d,Black,5,5,20,14,4);
        var halo=new RadialGradientBrush(Ink("#7216D891").Color,Ink("#0016D891").Color);
        for(int n=0;n<2;n++){
            double cx=11+n*8;
            d.DrawEllipse(halo,null,new Point(cx,12),3.8,5.4);
            Box(d,Eyes,cx-1.5,9,3,6,1.5);
        }
        d.Pop();
    }
    // Hint small Explorer frames separately: eye stems, rim and foot on full pixels.
    static void Icon(DrawingContext d,int size) {
        if(size>48){ Companion(d,size/2.0,size/2.0,size/30.0);return; }
        double s=size/30.0,pad=Math.Round(2*s),rim=Math.Round(3*s);
        double w=size-2*pad,h=Math.Round(20*s),foot=Math.Round(7*s);
        double eye=Math.Round(3*s),eyeH=Math.Round(6*s);
        double top=Math.Floor((size-h-Math.Round(2*s)-rim)/2);
        double left=Math.Round(9.5*s);
        Box(d,Frame,pad,top,w,h,6*s);
        Box(d,Black,pad+rim,top+rim,w-2*rim,h-2*rim,4*s);
        Box(d,Foot,size/2.0-foot,top+h+Math.Round(2*s),foot*2,rim,rim/2.0);
        foreach(double at in new[]{left,size-left-eye})
            Box(d,Eyes,at,top+Math.Round((h-eyeH)/2),eye,eyeH,eye/2);
    }
    static BitmapSource Draw(int width,int height,Action<DrawingContext> paint) {
        var visual=new DrawingVisual();
        using(var d=visual.RenderOpen())paint(d);
        var bmp=new RenderTargetBitmap(width,height,96,96,PixelFormats.Pbgra32);
        bmp.Render(visual);
        bmp.Freeze();return bmp;
    }
    static byte[] Encode(BitmapSource bmp,bool jpeg=false) {
        BitmapEncoder encoder=jpeg?(BitmapEncoder)new JpegBitmapEncoder{QualityLevel=97}:new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bmp));
        using(var ms=new MemoryStream()){encoder.Save(ms);return ms.ToArray();}
    }
    static void Icons(string dir) {
        int[] sizes={16,20,24,32,40,48,64,96,128,256};
        byte[][] frames=new byte[sizes.Length][];
        for(int i=0;i<sizes.Length;i++){
            int px=sizes[i];
            frames[i]=Encode(Draw(px,px,d=>Icon(d,px)));
        }
        File.WriteAllBytes(Path.Combine(dir,"relay-logo.png"),frames[frames.Length-1]);
        using(var wr=new BinaryWriter(File.Create(Path.Combine(dir,"relay-setup.ico")))){
            wr.Write((ushort)0);wr.Write((ushort)1);wr.Write((ushort)sizes.Length);
            int pos=6+sizes.Length*16;
            for(int i=0;i<sizes.Length;i++){
                // ICO uses 0 for 256px. Individual PNG payloads preserve alpha.
                wr.Write((byte)sizes[i]);wr.Write((byte)sizes[i]);wr.Write((ushort)0);
                wr.Write((ushort)1);wr.Write((ushort)32);
                wr.Write(frames[i].Length);wr.Write(pos);pos+=frames[i].Length;
            }
            foreach(var data in frames)wr.Write(data);
        }
    }
    static FormattedText Text(string s,double size,string color) {
        var font=new Typeface(new FontFamily("Segoe UI"),FontStyles.Normal,FontWeights.SemiBold,FontStretches.Normal);
        return new FormattedText(s,CultureInfo.InvariantCulture,FlowDirection.LeftToRight,font,size,Ink(color),1.0);
    }
    static void App(DrawingContext d,string name,string data,double x,double y) {
        using(var stream=new MemoryStream(Convert.FromBase64String(data))) {
            var icon=BitmapFrame.Create(stream,BitmapCreateOptions.None,BitmapCacheOption.OnLoad);
            d.DrawImage(icon,new Rect(x,y+1,62,62));
        }
        d.DrawText(Text(name,46,"#C5C8CF"),new Point(x+81,y-1));
    }
    static void Wire(DrawingContext d,string path,Brush line) {
        var pen=new Pen(line,4){StartLineCap=PenLineCap.Round,EndLineCap=PenLineCap.Round};
        d.DrawGeometry(null,pen,Geometry.Parse(path));
    }
    // Only the GitHub cover includes type. Setup and the guide use live text.
    static void Banner(DrawingContext d,bool cover,string oc,string t3) {
        int w=cover?2160:2172,h=cover?960:724;
        Box(d,Black,0,0,w,h,0);
        d.PushTransform(new TranslateTransform(0,h/2.0));
        var dot=Ink("#242A2C");
        for(int col=0;col<36;col++){
            double x=1068+col*36;
            d.PushOpacity(Math.Min(1,col/10.0));
            for(int row=-13;row<=13;row++)
                d.DrawEllipse(dot,null,new Point(x,36*row),2.3,2.3);
            d.Pop();
        }
        var route=Ink("#354A44");
        var lead=new LinearGradientBrush(Ink("#00354A44").Color,route.Color,0);
        Wire(d,"M 1190,0 H 1440",lead);
        Wire(d,"M 1800,0 H 1860 C 1940,0 1900,-108 1980,-108 H 2176",route);
        Wire(d,"M 1800,0 H 1860 C 1940,0 1900,108 1980,108 H 2176",route);
        Wire(d,"M 1260,0 H 1296",Ink(Eyes));
        Wire(d,"M 1992,-108 H 2028",Ink(Mint));
        Wire(d,"M 2076,108 H 2092",Ink(Eyes));
        Companion(d,1620,0,16);
        if(cover){
            // Keep the lockup inside both a central 2:1 crop and the short 3:1 web strip.
            var name=Text("MultiTool",136,"#F7F8FA");
            d.DrawText(name,new Point(209,-154));
            d.DrawText(Text("Relay",136,Mint),new Point(244+name.Width,-154));
            App(d,"OpenCode",oc,221,65);
            Box(d,"#34363A",568,74,2,46,0);
            App(d,"T3 Code",t3,620,65);
        }
        d.Pop();
    }
    public static void Render(string dir,string oc,string t3) {
        Icons(dir);
        File.WriteAllBytes(Path.Combine(dir,"relay-windows-hero.png"),Encode(Draw(2172,724,d=>Banner(d,false,oc,t3))));
        File.WriteAllBytes(Path.Combine(dir,"cover.jpg"),Encode(Draw(2160,960,d=>Banner(d,true,oc,t3)),true));
    }
}
'@
[RelayArt]::Render($OutDir,$logos.opencode,$logos.t3)

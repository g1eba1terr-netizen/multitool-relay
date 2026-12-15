"""Offline Windows regression test. Instrument a temporary copy of the demo only."""
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

# Exercise the real WPF dispatcher, layout, button handlers and scroll events.
# No desktop screenshots, personal sessions, HTTP requests or model calls.
PROBE = r"""
                int stage=0, waits=0;
                double height=0,offset=0;
                EventHandler sampleFrames=null;
                var widths=new List<double>();
                Point pivot=new Point();
                double drift=0;
                bool reversed=false,dragged=false;
                bool bottomTabs=false,reversedTabs=false;
                double idleHeight=0,historyHeight=0;
                var pageFrames=new List<double>();
                Action<bool> startTabs=null;
                Action<double> verifyMask=null;
                ScrollViewer searchViewport=null;
                double editorPin=0,fromHeight=0;
                StackPanel searchArchive=null;
                HwndSourceHook onNavigationSize=null;
                int navigationResizes=0;
                Action<Button> click=delegate(Button b){b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));};
                Func<DependencyObject,string,FrameworkElement> widgetPart=delegate(DependencyObject parent,string id){
                    var pending=new Queue<DependencyObject>();
                    pending.Enqueue(parent);
                    while(pending.Count!=0){
                        var v=pending.Dequeue();
                        var action=v as FrameworkElement;
                        if(action!=null && AutomationProperties.GetAutomationId(action)==id)return action;
                        foreach(object child in LogicalTreeHelper.GetChildren(v))
                            if(child is DependencyObject)pending.Enqueue((DependencyObject)child);
                    }
                    return null;
                };
                Func<string,Button> settingAction=delegate(string id){return widgetPart(body,id) as Button;};
                Func<string,Button> settingsBack=delegate(string destination){
                    var previous=widgetPart(headerRow,"relay-settings-back") as Button;
                    var title=widgetPart(headerRow,"relay-settings-title") as TextBlock;
                    if(previous==null || title==null || title.Text!=T("Настройки","Settings") || title.IsHitTestVisible ||
                       previous.IsAncestorOf(title) || !AutomationProperties.GetName(previous).Contains(destination))
                        throw new Exception("settings heading and back destination must be separate: "+destination);
                    _win.UpdateLayout();
                    double center=title.TranslatePoint(new Point(title.ActualWidth/2,0),shell).X;
                    double right=previous.TranslatePoint(new Point(previous.ActualWidth,0),shell).X;
                    if(center-title.DesiredSize.Width/2<right || Math.Abs(center-shell.ActualWidth/2)>2)
                        throw new Exception("settings title crowded or off center: "+destination);
                    return previous;
                };
                // Exercise the real templates on detached buttons. Mirror the read-only
                // hover condition onto a writable bool, without sending pointer events.
                Action<ControlTemplate,bool,bool> hoverProbe=delegate(ControlTemplate template,bool outline,bool avatar){
                    int count=0;
                    foreach(Trigger condition in template.Triggers){
                        if(!avatar && condition.Property==UIElement.IsKeyboardFocusedProperty)
                            throw new Exception("mouse click would leave a focus outline");
                        if(condition.Property==UIElement.IsMouseOverProperty){
                            condition.Property=UIElement.AllowDropProperty;count++;
                        }
                    }
                    var demoButton=new Button{Template=template,Background=Layer,Width=144,Height=32};
                    Action arrange=delegate{
                        demoButton.Measure(new Size(144,32));demoButton.Arrange(new Rect(0,0,144,32));demoButton.UpdateLayout();
                    };
                    arrange();
                    var frame=(Border)template.FindName(avatar?"avatarSurface":"frame",demoButton);
                    var baseFace=avatar?null:(Border)template.FindName("buttonFace",demoButton);
                    var origin=frame.RenderSize;var resting=frame.Background;
                    if(count!=1 || frame.BorderBrush!=null)throw new Exception("unexpected permanent outline");
                    demoButton.AllowDrop=true;arrange();
                    var tint=frame.Background as SolidColorBrush;
                    var stroke=frame.BorderBrush as SolidColorBrush;
                    if(frame.RenderSize!=origin || tint==null || tint.Color.A!=(outline || avatar?21:13) ||
                       (outline?(stroke==null || stroke.Color.A!=38 || frame.BorderThickness.Top!=1 ||
                         frame.CornerRadius.TopLeft<8 || frame.CornerRadius.TopLeft>10):stroke!=null) ||
                       (!avatar && baseFace.Background!=Layer))
                        throw new Exception("hover changed bounds, selection or surface; button="+outline+", avatar="+avatar);
                    demoButton.AllowDrop=false;arrange();
                    if(frame.Background!=resting || frame.BorderBrush!=null || frame.RenderSize!=origin)
                        throw new Exception("hover failed to clear");
                };
                Action<StackPanel> checkArchiveChrome=delegate(StackPanel archive){
                    var line=(DockPanel)((Border)archive.Children[0]).Child;
                    var shortcuts=(StackPanel)line.Children[0];
                    var entry=(Button)line.Children[1];
                    if(entry.Template!=rowStyle || entry.FocusVisualStyle==null ||
                       ((Button)shortcuts.Children[0]).Template!=buttonStyle || ((Button)shortcuts.Children[1]).Template!=buttonStyle)
                        throw new Exception("history row and action icons must have distinct hover styles");
                };
                Action<Button> noHover=delegate(Button b){
                    if(b.ToolTip!=null || ToolTipService.GetIsEnabled(b) || String.IsNullOrEmpty(AutomationProperties.GetName(b)))
                        throw new Exception("unexpected hover tooltip or missing accessible label");
                };
                Action<UIElement> previewDown=delegate(UIElement target){
                    target.RaiseEvent(new MouseButtonEventArgs(Mouse.PrimaryDevice,Environment.TickCount,MouseButton.Left){
                        RoutedEvent=Mouse.PreviewMouseDownEvent});
                };
                Action<string> sessionBrand=delegate(string client){
                    _win.UpdateLayout();
                    var returnButton=(Button)widgetPart(headerRow,"relay-session-back");
                    var enterApp=(Button)widgetPart(headerRow,"relay-session-open");
                    if(!openToRight){
                        double gap=headerAvatar.TranslatePoint(new Point(),headerRow).X-
                            enterApp.TranslatePoint(new Point(enterApp.ActualWidth,0),headerRow).X;
                        if(Math.Abs(gap-8)>.85)throw new Exception("mascot gap: "+client+" "+gap);
                    }
                    var go=(DockPanel)enterApp.Content;var leave=(DockPanel)returnButton.Content;
                    var image=go.Children[0] as Image;
                    var backText=leave.Children[1] as TextBlock;
                    if(image==null || image.Source!=logos[client.ToLowerInvariant()] || image.ActualWidth<16 ||
                       backText==null || backText.Text!=T("К сессиям","Sessions") || leave.Children.Count!=2 ||
                       !(leave.Children[0] is Canvas) || !((TextBlock)go.Children[1]).Text.EndsWith(client) ||
                       !AutomationProperties.GetName(enterApp).EndsWith(client))
                        throw new Exception("source logo not on the app action: "+client);
                };
                timer.Interval=TimeSpan.FromMilliseconds(350);
                timer.Tick+=delegate {
                    try {
                        var items=GetList(board,"sessions");
                        var live=GetDict(snap,"live");
                        switch(++stage) {
                            case 1:
                                if(!_demoMode || !IsHome || page!=1)throw new Exception("opening must land on session home");
                                var initialQuotaTab=(StackPanel)quotasTab.Content;
                                if(initialQuotaTab.Children.Count!=2 ||
                                   ((Image)((Grid)initialQuotaTab.Children[0]).Children[1]).Source!=logos["codex"] ||
                                   ((Image)((Grid)initialQuotaTab.Children[1]).Children[1]).Source!=logos["antigravity"] ||
                                   AutomationProperties.GetName(quotasTab).Contains("0%") || harnessQuotaPending ||
                                   !AutomationProperties.GetHelpText(quotasTab).Contains(T("Квоты","Quotas")))
                                    throw new Exception("unknown provider quota needs genuine marks and a loading hint");
                                foreach(var pair in new[]{Tuple.Create(newsTab,"inbox"),Tuple.Create(allTab,"history")}){
                                    var mark=(Canvas)((DockPanel)pair.Item1.Content).Children[0];
                                    if(((System.Windows.Shapes.Path)mark.Children[0]).Data!=icons[pair.Item2][0] ||
                                        pair.Item1.MinWidth!=43)throw new Exception("icon navigation lost its native hit target");
                                }
                                var sampleClock=NowMs;
                                Func<string,string,object[],Dictionary<string,object>> providerQuota=delegate(string source,string state,object[] rows){
                                    return new Dictionary<string,object>{{"client",source},{"status",state},{"windows",rows}};
                                };
                                Func<string,object,double,long,Dictionary<string,object>> quotaWindow=delegate(string label,object period,double amount,long reset){
                                    return new Dictionary<string,object>{{"label",label},{"minutes",period},{"remaining",amount},{"resets",reset}};
                                };
                                var codexEmpty=quotaWindow("",300,0,sampleClock/1000+100);
                                var gg=quotaWindow("Gemini",300,84,sampleClock/1000+200);
                                var unrelated=quotaWindow("Claude/GPT",300,8,sampleClock/1000+300);
                                var off=new object[0];
                                Action<Dictionary<string,object>[]> accept=delegate(Dictionary<string,object>[] providers){
                                    AcceptHeaderQuotas(new Dictionary<string,object>{{"providers",providers}},sampleClock);
                                };
                                var oldQuotaControl=quotasTab;
                                accept(new[]{providerQuota("Codex","available",new[]{codexEmpty,quotaWindow("",10080,99,sampleClock/1000+300)}),
                                    providerQuota("Antigravity","available",new[]{gg,unrelated})});
                                PaintQuotaTab();
                                var headerRing=(Grid)((StackPanel)quotasTab.Content).Children[0];
                                if(oldQuotaControl!=quotasTab || ((Ellipse)headerRing.Children[0]).Stroke!=Rose ||
                                   HeaderQuotaPercent("Codex",sampleClock)!=0 ||
                                   HeaderQuotaPercent("Antigravity",sampleClock)!=84 || harnessQuotaPending)
                                    throw new Exception("zero, 5h Gemini, or clean polling contract lost");
                                accept(new[]{providerQuota("Codex","unavailable",off),providerQuota("Antigravity","restricted",new[]{gg})});
                                if(HeaderQuotaPercent("Codex",sampleClock)!=0 || HeaderQuotaPercent("Antigravity",sampleClock).HasValue ||
                                   HeaderQuotaPercent("Codex",sampleClock+100000).HasValue)
                                    throw new Exception("provider failure, revoked quota or reset crossed cache boundary");
                                accept(new[]{providerQuota("Antigravity","available",new[]{unrelated})});
                                if(HeaderQuotaPercent("Antigravity",sampleClock).HasValue)
                                    throw new Exception("5h Gemini substituted another model");
                                accept(new[]{providerQuota("Codex","available",new[]{codexEmpty,codexEmpty}),
                                    providerQuota("Antigravity","available",new[]{quotaWindow("Gemini","300",98,0)})});
                                if(HeaderQuotaPercent("Codex",sampleClock).HasValue || HeaderQuotaPercent("Antigravity",sampleClock).HasValue)
                                    throw new Exception("ambiguous/damaged metering did not become unknown");
                                accept(new[]{providerQuota("Antigravity","available",new[]{quotaWindow("Gemini",300,2,0)})});
                                if(HeaderQuotaPercent("Antigravity",sampleClock+120001).HasValue)
                                    throw new Exception("quota without a reset did not expire");
                                headerQuotas.Clear();PaintQuotaTab();
                                Action<string,string,object,object> observeCapability=delegate(string codexCli,string agyCli,object codexApp,object agyApp){
                                    AcceptQuotaCapabilities(new Dictionary<string,object>{{"capabilities",new object[]{
                                        new Dictionary<string,object>{{"client","Codex"},{"cli",codexCli},{"desktop",codexApp}},
                                        new Dictionary<string,object>{{"client","Antigravity"},{"cli",agyCli},{"desktop",agyApp}}
                                    }}});
                                    PaintQuotaTab();
                                };
                                var sameQuotaButton=quotasTab;
                                observeCapability("present","missing",true,true);
                                var oneBrand=(StackPanel)quotasTab.Content;
                                if(quotasTab!=sameQuotaButton || oneBrand.Children.Count!=1 ||
                                   ((Image)((Grid)oneBrand.Children[0]).Children[1]).Source!=logos["codex"] ||
                                   QuotaCliHint("Codex")!=null || QuotaCliHint("Antigravity")==null ||
                                   widgetPart(QuotaCliHint("Antigravity"),"relay-quota-cli-guide-antigravity")==null)
                                    throw new Exception("CLI present / absent did not affect the exact provider and optional hint");
                                observeCapability("missing","missing",false,null);
                                var genericQuota=(StackPanel)quotasTab.Content;
                                if(quotasTab!=sameQuotaButton || quotasTab.MinWidth!=63 || genericQuota.Children.Count!=1 ||
                                   !(genericQuota.Children[0] is Canvas) || QuotaCliHint("Antigravity")!=null || QuotaCliHint("Codex")!=null ||
                                   AutomationProperties.GetName(quotasTab)!=T("Квоты","Quotas"))
                                    throw new Exception("both missing must leave one generic navigation target, with no absent-desktop offers");
                                observeCapability("missing","present","true",true);
                                if(QuotaCliHint("Codex")!=null || QuotaCliHint("Antigravity")!=null)
                                    throw new Exception("non-Boolean Desktop result or present CLI caused an install offer");
                                observeCapability("missing","unknown",true,null);
                                if(QuotaCliHint("Codex")==null || QuotaCliHint("Antigravity")!=null)
                                    throw new Exception("verified Desktop without CLI lost its optional guide");
                                AcceptQuotaCapabilities(null);PaintQuotaTab();
                                if(((StackPanel)quotasTab.Content).Children.Count!=2 || QuotaCliHint("Codex")!=null ||
                                    QuotaCliHint("Antigravity")!=null)
                                    throw new Exception("unknown capability became absence or reused a stale installation hint");
                                hoverProbe(CreateButtonTemplate(),true,false);
                                hoverProbe(CreateButtonTemplate(8,false),false,false);
                                hoverProbe(CreateButtonTemplate(16,false),false,false);
                                hoverProbe(CreateAvatarTemplate(),false,true);
                                if(headerAvatar.Template!=avatarTemplate || newsTab.Template!=buttonStyle ||
                                   quotaBadge.Template!=buttonStyle || newsTab.FocusVisualStyle==null)
                                    throw new Exception("avatar or button hover/focus style changed");
                                noHover(headerAvatar);noHover(newsTab);noHover(allTab);
                                if(String.IsNullOrEmpty(AutomationProperties.GetHelpText(headerAvatar)))
                                    throw new Exception("mascot drag help missing");
                                var fixture=GetList(board,"sessions")[0];
                                nativeBoard=new Dictionary<string,object>{{"sessions",new object[]{
                                    new Dictionary<string,object>(fixture),
                                    new Dictionary<string,object>{{"client","Codex"},{"id","native-test"},{"state","done"},{"updated",NowMs}},
                                    new Dictionary<string,object>{{"client","Antigravity"},{"id","native-live"},{"state","running"},{"updated",NowMs}}
                                }}};
                                if(UnifiedSessions().FindAll(v=>Identity(v)==Identity(fixture)).Count!=1 ||
                                    IsNativeRow(UnifiedSessions().Find(v=>Identity(v)==Identity(fixture))))
                                    throw new Exception("native list replaced or duplicated Relay record");
                                click(allTab);
                                if(page!=0 || !archiveItems.Exists(v=>GetStr(v,"id","")=="native-test") ||
                                    archiveItems.Exists(v=>GetStr(v,"id","")=="native-live"))
                                    throw new Exception("unified history omitted Codex or included active session");
                                OpenNativeSession(archiveItems.Find(v=>GetStr(v,"id","")=="native-test"));
                                if(widgetPart(body,"relay-native-session")==null || AtDetail)
                                    throw new Exception("native detail lost read-only isolation");
                                GoBack();click(newsTab);
                                if(firstHit==null)throw new Exception("native active session missing");
                                click(quotasTab);
                                if(!AtHarnessQuotas || !homeQuota || harnessQuotaPending || nextHarnessQuota!=0)
                                    throw new Exception("quota navigation or demo isolation failed");
                                foreach(string appName in new[]{"codex","antigravity","opencode","t3"}){
                                    var logoTest=Logo(appName,17) as Image;
                                    if(logoTest==null || logoTest.Source!=logos[appName] ||
                                        (widgetPart(body,"relay-harness-quota-"+appName)!=null)!=
                                            (appName=="codex" || appName=="antigravity"))
                                        throw new Exception("missing quota brand: "+appName);
                                }
                                var goProvider=new Dictionary<string,object>{{"status","available"},
                                    {"windows",new object[]{new Dictionary<string,object>{{"remaining",48}}}}};
                                if(HarnessQuotaCard("OpenCode",goProvider)==null || HarnessQuotaCard("T3",null)!=null)
                                    throw new Exception("quota visibility is not driven by actual data");
                                var windowTest=new Dictionary<string,object>();
                                if(HarnessQuotaWindow(windowTest,false)!=null)throw new Exception("missing quota became 0%");
                                windowTest["remaining"]=0;
                                if(HarnessQuotaWindow(windowTest,false)==null)throw new Exception("exhausted quota missing");
                                windowTest["resets"]=NowMs/1000-1;
                                if(HarnessQuotaWindow(windowTest,false)!=null)throw new Exception("expired quota still shown");
                                click(allTab);
                                if(!IsHome || AtHarnessQuotas || page!=0)throw new Exception("quota tab lost history");
                                click(newsTab);nativeBoard=null;DrawCards(true);
                                if(!IsHome || quotaBadge==null || page!=1)throw new Exception("quota back lost Relay");
                                OpenRelayJournal(false);
                                if(!streamView || section!=1 || !reader.Text.Contains("src/auth.ts"))
                                    throw new Exception("opening must show Relay reasoning first");
                                _win.UpdateLayout();
                                Action<Button,Button> equalGap=delegate(Button a,Button b){
                                    var start=b.TranslatePoint(new Point(0,0),_win).X;
                                    var end=a.TranslatePoint(new Point(a.ActualWidth,0),_win).X;
                                    if(Math.Abs(start-end-6)>.85 || Math.Abs(a.ActualHeight-b.ActualHeight)>.85)
                                        throw new Exception("button spacing or height mismatch "+(start-end));
                                };
                                equalGap(tabLive,tabHistory);equalGap(prompt,reasoning);equalGap(reasoning,answer);
                                if(tabHistory.ToolTip!=null || answer.ToolTip!=null)
                                    throw new Exception("duplicate tab tooltip");
                                if(originButton.Visibility!=Visibility.Collapsed)throw new Exception("unknown source displayed");
                                var chosenSource=new Dictionary<string,object>{{"origin_session","ses_a"},{"origin_harness","T3"}};
                                UpdateStreamSource(chosenSource);
                                originTarget=new Dictionary<string,object>{{"client","T3"},{"id","mcp:qa"}};
                                UpdateStreamSource(chosenSource);
                                if(originButton.Visibility!=Visibility.Visible || !AutomationProperties.GetName(originButton).EndsWith("T3"))
                                    throw new Exception("confirmed T3 origin not displayed");
                                UpdateStreamSource(new Dictionary<string,object>{{"origin_session","ses_b"},{"origin_harness","OpenCode"}});
                                if(originButton.Visibility!=Visibility.Collapsed)throw new Exception("stale client button remained after switching job");
                                Home();
                                if(page!=1 || !cachedTiles.ContainsKey(Identity(items[1])) || cachedTiles.ContainsKey(Identity(items[2])))
                                    throw new Exception("New must show running tiles, but a finished result must be compact");
                                var limits=new Dictionary<string,object>{{"observed_ms",NowMs},{"items",new object[]{
                                    new Dictionary<string,object>{{"id","deepseek-v4.1-flash"},{"remaining_pct",76}},
                                    new Dictionary<string,object>{{"id","deepseek-v4-flash"},{"remaining_pct",100}},
                                    new Dictionary<string,object>{{"id","gigachat-4-moa"},{"remaining_pct",0}}}}};
                                windowQuotas=limits; DrawQuotas(null);
                                if(primaryQuota!=Quota41 || !AutomationProperties.GetName(quotaBadge).Contains("76%") ||
                                   quotaOptions.Length!=2 || quotaHint.Visibility!=Visibility.Collapsed)
                                    throw new Exception("quota ring or detail rows");
                                _win.UpdateLayout();
                                var quotaLine=quotaBadge.Content as Grid;
                                var whale=quotaLine==null?null:quotaLine.Children[quotaLine.Children.Count-1] as Image;
                                if(whale==null || whale.Source!=logos["deepseek"] || whale.ActualWidth<13 ||
                                   whale.ActualHeight<13 || quotaLine.Children.Count!=3 || quotaBadge.ActualWidth<38 ||
                                   quotaLine.IsHitTestVisible || quotaLine.Children[0] is TextBlock ||
                                   quotaLine.Children[1] is TextBlock || quotaLine.Children[2] is TextBlock)
                                    throw new Exception("main quota needs icon and ring, without permanent values");
                                noHover(quotaBadge);
                                if(quotaPopup!=null || String.IsNullOrEmpty(AutomationProperties.GetHelpText(quotaBadge)))
                                    throw new Exception("quota appeared without a click or lost help");
                                var selectedSize=shell.RenderSize;
                                if(modelQuotaHover!=null && modelQuotaHover.IsVisible)
                                    throw new Exception("model details visible without hover");
                                quotaBadge.RaiseEvent(new MouseEventArgs(Mouse.PrimaryDevice,Environment.TickCount){RoutedEvent=UIElement.MouseEnterEvent});
                                if(modelHoverTimer==null || !modelHoverTimer.IsEnabled)
                                    throw new Exception("hover did not arm the short dwell");
                                ShowModelQuotaHover();_win.UpdateLayout();
                                if(modelQuotaHover==null || !modelQuotaHover.IsVisible || modelQuotaHover.IsHitTestVisible ||
                                   modelQuotaValue.Text!=QuotaModel(Quota41)+"  ·  76%" || shell.RenderSize!=selectedSize)
                                    throw new Exception("model hover shows wrong data, steals clicks, or changed geometry");
                                quotaBadge.RaiseEvent(new MouseEventArgs(Mouse.PrimaryDevice,Environment.TickCount){RoutedEvent=UIElement.MouseLeaveEvent});
                                if(modelQuotaHover.IsVisible || modelHoverTimer.IsEnabled)
                                    throw new Exception("hover lingered after pointer left");
                                var s0=NowMs;
                                var partial=new Dictionary<string,object>{{"observed_ms",s0+5},{"items",new object[]{
                                    new Dictionary<string,object>{{"id",Quota41},{"remaining_pct",0}}
                                }}};
                                limits["observed_ms"]=s0;
                                var cached=MergeWindowQuotas(limits,partial,s0+5);
                                cached=MergeWindowQuotas(cached,null,s0+5);
                                if(WindowQuota(cached,Quota41,s0+5)!=0 || WindowQuota(cached,Quota4,s0+5)!=100 ||
                                   WindowQuota(cached,Quota4,s0+4001).HasValue || !WindowQuota(cached,Quota41,s0+4001).HasValue)
                                    throw new Exception("MultiTool samples changed freshness/model on partial read");
                                var beforeQuota=shell.RenderSize;
                                click(quotaBadge);_win.UpdateLayout();
                                var popup=quotaPopup;
                                var popupCard=popup==null?null:popup.Child as Border;
                                if(popupCard==null || !popup.IsOpen || !popup.AllowsTransparency || popup.PlacementTarget!=quotaBadge ||
                                   popupCard.Child!=quotaRows || popupCard.CornerRadius!=new CornerRadius(12) ||
                                   popupCard.BorderThickness.Top!=1 || popupCard.BorderBrush!=Edge || shell.RenderSize!=beforeQuota)
                                    throw new Exception("clicked quota lost its rounded frame or resized the widget");
                                previewDown(whale);
                                if(!popup.IsOpen)throw new Exception("quota closes too early on repeat click");
                                click(quotaBadge);
                                if(popup.IsOpen || quotaPopup!=null)throw new Exception("repeat click did not toggle the popup off");
                                click(quotaBadge);previewDown(newsTab);
                                if(popup.IsOpen || quotaPopup!=null)throw new Exception("outside click did not dismiss quota");
                                click(quotaBadge);
                                var escape=new KeyEventArgs(Keyboard.PrimaryDevice,PresentationSource.FromVisual(_win),Environment.TickCount,Key.Escape){
                                    RoutedEvent=Keyboard.PreviewKeyDownEvent};
                                quotaBadge.RaiseEvent(escape);
                                if(!escape.Handled || popup.IsOpen || quotaPopup!=null || !IsHome || page!=1)
                                    throw new Exception("Escape should only close the quota");
                                // Hit-test the real popup without desktop input. A refresh
                                // between mouse-down and click must not detach the button.
                                click(quotaBadge);popupCard.UpdateLayout();
                                var v4Button=quotaOptions[1];
                                noHover(v4Button);
                                var rowHit=v4Button.InputHitTest(new Point(10,10)) as UIElement;
                                if(rowHit==null || v4Button.Focusable || v4Button.IsTabStop ||
                                   !v4Button.IsHitTestVisible || !v4Button.IsEnabled || v4Button.Template!=rowStyle)
                                    throw new Exception("quota option cannot be clicked without losing focus");
                                previewDown(rowHit);
                                if(!popup.IsOpen || DismissQuota(rowHit))throw new Exception("quota mouse-down dismissed the popup");
                                var meter4=GetList(limits,"items")[1];
                                meter4["remaining_pct"]=99;limits["observed_ms"]=NowMs;DrawQuotas(null);
                                if(!popup.IsOpen || v4Button!=quotaOptions[1])throw new Exception("quota refresh replaced pressed button");
                                click(v4Button);_win.UpdateLayout();
                                Action<string,string> pinnedQuota=delegate(string modelId,string expected){
                                    var display=(Grid)quotaBadge.Content;
                                    var label=AutomationProperties.GetName(quotaBadge);
                                    if(primaryQuota!=modelId ||
                                       label!=QuotaModel(modelId)+" · "+expected+" · "+T("Лимиты MultiTool","MultiTool limits") ||
                                       ((Image)display.Children[display.Children.Count-1]).Source!=logos["deepseek"] ||
                                       shell.RenderSize!=beforeQuota)
                                        throw new Exception("wrong model, stale percentage or changed widget geometry: "+label);
                                    for(int k=0;k<2;k++){
                                        var choice=quotaOptions[k];
                                        bool chosen=modelId==(k==0?Quota41:Quota4);
                                        var peer=UIElementAutomationPeer.CreatePeerForElement(choice);
                                        var selectedItem=peer.GetPattern(PatternInterface.SelectionItem) as ISelectionItemProvider;
                                        if(peer.GetAutomationControlType()!=AutomationControlType.RadioButton ||
                                           selectedItem==null || selectedItem.IsSelected!=chosen || choice.Active!=chosen ||
                                           chosen!=(choice.Background==Layer) ||
                                           chosen!=(!String.IsNullOrEmpty(AutomationProperties.GetItemStatus(choice))))
                                            throw new Exception("missing selected quota state");
                                    }
                                };
                                if(popup.IsOpen || quotaPopup!=null)throw new Exception("click did not close the quota menu");
                                pinnedQuota(Quota4,"99%");
                                meter4["remaining_pct"]=50;limits["observed_ms"]=NowMs;DrawQuotas(null);
                                pinnedQuota(Quota4,"50%");
                                var pinnedRing=(Grid)quotaBadge.Content;
                                var pinnedArc=(ArcSegment)((PathGeometry)((System.Windows.Shapes.Path)pinnedRing.Children[1]).Data).Figures[0].Segments[0];
                                if(pinnedArc.IsLargeArc || Math.Abs(pinnedArc.Point.Y-24)>.01)
                                    throw new Exception("quota ring still tracks the wrong model");
                                meter4.Remove("remaining_pct");DrawQuotas(null);pinnedQuota(Quota4,"—");
                                meter4["remaining_pct"]=100;DrawQuotas(null);pinnedQuota(Quota4,"100%");
                                if(((Ellipse)((Grid)quotaBadge.Content).Children[0]).Stroke!=Mint)
                                    throw new Exception("full quota is not rendered on pinned model");
                                Action<Key> quotaKeyEvent=delegate(Key key){
                                    var evt=new KeyEventArgs(Keyboard.PrimaryDevice,PresentationSource.FromVisual(_win),Environment.TickCount,key){
                                        RoutedEvent=Keyboard.PreviewKeyDownEvent};
                                    quotaBadge.RaiseEvent(evt);
                                    if(!evt.Handled)throw new Exception("unhandled quota navigation: "+key);
                                };
                                click(quotaBadge);quotaKeyEvent(Key.Up);
                                if(!popup.IsOpen || quotaCursor!=0 || primaryQuota!=Quota4)throw new Exception("arrow changed quota before confirmation");
                                quotaKeyEvent(Key.Escape);click(quotaBadge);pinnedQuota(Quota4,"100%");
                                quotaKeyEvent(Key.Down);quotaKeyEvent(Key.Enter);pinnedQuota(Quota41,"76%");
                                if(popup.IsOpen)throw new Exception("keyboard choice left quota open");
                                // Real preferences in the per-language temp folder only. Do
                                // not call Run: no tray, polling, updater or desktop hooks.
                                var tempPrefs=System.IO.Path.Combine(_rootDir,"test-quota-"+_lang);
                                Func<WidgetApp> prefsInstance=delegate{
                                    return new WidgetApp(tempPrefs,0,false,false,false,false,_lang,null);
                                };
                                var firstPrefs=prefsInstance();
                                firstPrefs.notifyUpdates=false;
                                firstPrefs.quotaBadge=firstPrefs.QuotaBadge();
                                firstPrefs.DrawQuotas(null);
                                click(firstPrefs.quotaOptions[1]);
                                var nextPrefs=prefsInstance();
                                if(nextPrefs.primaryQuota!=Quota4 || nextPrefs.notifyUpdates)
                                    throw new Exception("pinned quota lost on restart or other preferences reset");
                                nextPrefs.ChooseQuota(Quota41);
                                if(prefsInstance().primaryQuota!=Quota41)throw new Exception("failed to change saved model");
                                File.WriteAllText(System.IO.Path.Combine(tempPrefs,"widget-prefs.json"),"{\"quotaModel\":\"gigachat-4\"}");
                                if(prefsInstance().primaryQuota!=Quota41)throw new Exception("invalid quota model accepted");
                                click(quotaBadge);click(newsTab);
                                if(popup.IsOpen || quotaPopup!=null)throw new Exception("tab navigation left a quota popup");
                                limits["observed_ms"]=NowMs;
                                Footer(T("Генерация","Generating"),Mint,"","",2);
                                _win.UpdateLayout();
                                if(queueTitle.Visibility!=Visibility.Collapsed || queueCount.ActualWidth<5 ||
                                   queueCount.TranslatePoint(new Point(),queueBadge).X-((StackPanel)queueBadge).Children[0].TranslatePoint(new Point(16,0),queueBadge).X<3)
                                    throw new Exception("queue text clips active status or touches its glyph");
                                if(NativeQuotaId("GigaChat 4 MoA")!="")throw new Exception("unsupported quota model");
                                quotaRows.Measure(new Size(quotaRows.MinWidth,Double.PositiveInfinity));
                                quotaRows.Arrange(new Rect(quotaRows.DesiredSize));
                                for(int rowIndex=1;rowIndex<=2;rowIndex++){
                                    var option=(StateButton)quotaRows.Children[rowIndex];
                                    var quotaRow=(DockPanel)option.Content;
                                    var quotaModel=(DockPanel)quotaRow.Children[1];
                                    var mark=quotaModel.Children[0] as Image;
                                    var nameGroup=(StackPanel)quotaModel.Children[1];
                                    var caption=(TextBlock)nameGroup.Children[0];
                                    if((nameGroup.Children[1].Visibility==Visibility.Visible)!=(rowIndex==1) ||
                                       !AutomationProperties.GetName(option).StartsWith(rowIndex==1?"DeepSeek V4.1 Flash":"DeepSeek V4 Flash"))
                                        throw new Exception("missing selected check or full accessible model name");
                                    if(mark==null || mark.Source!=logos["deepseek"] || mark.ActualWidth<15 || mark.ActualHeight<15)
                                        throw new Exception("missing or clipped DeepSeek quota icon");
                                    if(caption.Text!=(rowIndex==1?"V4.1":"V4") ||
                                       caption.TranslatePoint(new Point(caption.ActualWidth,0),quotaRow).X >
                                       quotaRow.Children[0].TranslatePoint(new Point(0,0),quotaRow).X-4)
                                        throw new Exception("incorrect quota label, order or spacing");
                                }
                                var meters=GetList(limits,"items");
                                var oldQuotaCulture=Thread.CurrentThread.CurrentCulture;
                                try {
                                    foreach(var culture in new[]{"ru-RU","en-US"}){
                                        Thread.CurrentThread.CurrentCulture=CultureInfo.GetCultureInfo(culture);
                                        foreach(object amount in new object[]{72.38,72.38m,"72.38","72,38"}){
                                            meters[0]["remaining_pct"]=amount;limits["observed_ms"]=NowMs;DrawQuotas(null);
                                            var pct=Percent(meters[0]);
                                            if(!pct.HasValue || Math.Abs(pct.Value-72.38)>.000001 ||
                                               !AutomationProperties.GetName(quotaBadge).Contains("72%"))
                                                throw new Exception("fractional quota failed: "+culture+" / "+amount);
                                        }
                                        foreach(object invalid in new object[]{null,""," ",true,"23%","2,3.4","1,2,3","-1","100.01",Double.NaN,Double.NegativeInfinity,Double.PositiveInfinity}){
                                            meters[0]["remaining_pct"]=invalid;
                                            if(Percent(meters[0]).HasValue)throw new Exception("invalid quota accepted: "+culture+" / "+invalid);
                                        }
                                        if(Percent(null).HasValue || Percent(new Dictionary<string,object>()).HasValue)
                                            throw new Exception("missing quota became zero");
                                        foreach(var edge in new[]{0,100}){
                                            meters[0]["remaining_pct"]=(double)edge;limits["observed_ms"]=NowMs;DrawQuotas(null);
                                            if(Percent(meters[0])!=edge || !AutomationProperties.GetName(quotaBadge).Contains(" "+edge+"%"))
                                                throw new Exception("valid quota edge rejected: "+edge);
                                        }
                                    }
                                } finally {Thread.CurrentThread.CurrentCulture=oldQuotaCulture;}
                                meters[0]["remaining_pct"]=73;limits["observed_ms"]=NowMs;DrawQuotas(null);
                                if(!AutomationProperties.GetName(quotaBadge).Contains("73%") || quotaOptions.Length!=2 || quotaHint.Visibility!=Visibility.Collapsed)
                                    throw new Exception("live quota did not update or a timestamp row is visible");
                                limits["observed_ms"]=NowMs-5000;DrawQuotas(null);
                                if(AutomationProperties.GetName(quotaBadge).Contains("73%") || quotaOptions.Length!=2 || quotaHint.Visibility!=Visibility.Visible)
                                    throw new Exception("old quota shown as live");
                                windowQuotas=null;DrawQuotas(null);
                                click(quotaBadge);click(quotaOptions[1]);pinnedQuota(Quota4,"—");
                                click(quotaBadge);click(quotaOptions[0]);pinnedQuota(Quota41,"—");
                                Footer("Ready",Mint,"","",2);
                                if(((Run)sessionState.Inlines.FirstInline).Text!="MultiTool" ||
                                   !Object.ReferenceEquals(sessionState.Inlines.FirstInline.Foreground,Brushes.White) ||
                                   !Object.ReferenceEquals(sessionState.Inlines.LastInline.Foreground,Mint))
                                    throw new Exception("brand and status colors must be independent");
                                var emptyRing=(Canvas)QuotaRing(0,23);var halfRing=(Canvas)QuotaRing(50,23);var fullRing=(Canvas)QuotaRing(100,23);
                                var half=((PathGeometry)((System.Windows.Shapes.Path)halfRing.Children[1]).Data).Figures[0];
                                var arc=(ArcSegment)half.Segments[0];
                                if(emptyRing.Children.Count!=1 || fullRing.Children.Count!=1 || arc.IsLargeArc ||
                                   Math.Abs(arc.Point.X-11.5)>.001 || Math.Abs(arc.Point.Y-20.5)>.001 ||
                                   !Object.ReferenceEquals(((Ellipse)fullRing.Children[0]).Stroke,Mint))
                                    throw new Exception("quota ring is not proportional");
                                if(queueCount.Text!="2" || !AutomationProperties.GetName(queueCount).EndsWith("2") || queueBadge.ToolTip!=null ||
                                   AutomationProperties.GetHelpText(queueBadge)!=AutomationProperties.GetName(queueCount))
                                    throw new Exception("queue count missing");
                                Receive(null);
                                if(queueCount.Text!="—")throw new Exception("offline queue incorrectly shown as zero");
                                Receive(BuildDemoSnapshot());
                                if(queueCount.Text!="0")throw new Exception("empty queue count");
                                if(!IsHome || items.Count<3 || cards.Children.Count<2)
                                    throw new Exception("demo list: "+_demoMode+" "+IsHome+" "+items.Count+" "+(cards==null?-1:cards.Children.Count));
                                foreach(var brand in new string[]{"T3","OpenCode","MultiTool","deepseek-v4.1-flash","gigachat-4-moa"})
                                    if(!(Logo(brand,20) is Image)) throw new Exception("missing logo "+brand);
                                if(!Unread(items[0]) || Unread(items[1]) || !Unread(items[2]))
                                    throw new Exception("pending, running and newly finished states");
                                foreach(string sid in new[]{"ses_123","ses_456","ses_789"}){
                                    if(OpenCodeLink(sid)!="opencode://session/"+sid)throw new Exception("wrong session");
                                }
                                foreach(string bad in new[]{"","other","ses_../id","ses_a?prompt=x","ses_a#b","ses_a%2F"}){
                                    try{OpenCodeLink(bad);throw new Exception("invalid session accepted");}catch(InvalidDataException){}
                                }
                                const string testEnv="0a839f0f-5da1-4ac5-946e-62139abe8919";
                                if(T3Link("mcp:test",testEnv)!="t3code://threads/"+testEnv+"/mcp%3Atest")
                                    throw new Exception("wrong T3 session");
                                try{T3Link("mcp:../test",testEnv);throw new Exception("invalid T3 session accepted");}catch(InvalidDataException){}
                                try{T3Link("mcp:test","invalid");throw new Exception("invalid T3 environment accepted");}catch(FormatException){}
                                // Exercise the production compact eye renderer on the same fixed Beacon tree.
                                var eyeDemo=(Canvas)Beacon(true,false);
                                var eyeFace=(Canvas)eyeDemo.Children[1];
                                var eyeDefault=(Canvas)eyeFace.Children[2];
                                var originalLeft=eyeDefault.Children[0];
                                var originalRight=(System.Windows.Shapes.Shape)eyeDefault.Children[1];
                                var originalLeftEffect=originalLeft.Effect;
                                var eyeFrame=eyeFace.Children[0];
                                var eyeGlass=eyeFace.Children[1];
                                bool wasExpanded=_isExpanded;_isExpanded=false;
                                int previousSignal=compactEyeSignal;compactEyeSignal=0;
                                ResetCompactEyeFrame();
                                AnimateCompactEyes(eyeDemo,false,100);
                                if(compactEyes==null || compactEyes.IsHitTestVisible || compactEyes.Clip.Bounds!=new Rect(3,3,20,14) ||
                                   eyeFrame!=eyeFace.Children[0] || eyeGlass!=eyeFace.Children[1] || eyeDemo.Width!=30 || eyeDemo.Height!=30)
                                    throw new Exception("eyes are not clipped to the original compact screen");
                                for(long e=38100;e<39200;e+=33)AnimateCompactEyes(eyeDemo,false,e);
                                if(compactLidLeft<.9 || compactLidRight<.9 || eyeDefault.Opacity>.1)
                                    throw new Exception("idle mascot didn't close both eyes");
                                AnimateCompactEyes(eyeDemo,true,39200);
                                if(compactLidLeft>=compactLidRight || compactLidLeft>=.95)
                                    throw new Exception("hover did not wake one eye first");
                                var beforeEyes=board;
                                var pendingEye=new Dictionary<string,object>{{"id","eye-qa"},{"client","T3"},{"state","running"}};
                                var nextEyes=new List<Dictionary<string,object>>{pendingEye};
                                board=new Dictionary<string,object>{{"sessions",nextEyes.ToArray()}};
                                var doneEye=new Dictionary<string,object>{{"id","eye-qa"},{"client","T3"},{"state","done"},{"ended",NowMs}};
                                ObserveCompactEyeCue(new List<Dictionary<string,object>>{doneEye});
                                if(compactCue!=EyeCue.Done)throw new Exception("a new successful result didn't animate the eyes");
                                AnimateCompactEyes(eyeDemo,false,compactCueAt+320);
                                if(compactEyes.Opacity<.9)throw new Exception("smiling eyes didn't render on the compact screen");
                                var cueThen=compactCueAt;
                                board=new Dictionary<string,object>{{"sessions",new[]{doneEye}}};
                                ObserveCompactEyeCue(new List<Dictionary<string,object>>{doneEye});
                                if(compactCueAt!=cueThen)throw new Exception("the same result replayed");
                                var askEye=new Dictionary<string,object>{{"id","eye-qa"},{"client","T3"},{"state","ask"}};
                                ObserveCompactEyeCue(new List<Dictionary<string,object>>{askEye});
                                compactEyeSignal=3;AnimateCompactEyes(eyeDemo,false,compactCueAt+310);
                                if(compactCue!=EyeCue.Ask || compactEyes.Opacity<.9 || eyeDefault.Opacity!=1 ||
                                   eyeDefault.Children[0]!=originalLeft || originalLeft.Effect!=originalLeftEffect ||
                                   originalLeft.Opacity!=1 || originalRight.Opacity>.1 ||
                                   !(compactEyes.Effect is System.Windows.Media.Effects.DropShadowEffect) ||
                                   ((System.Windows.Media.Effects.DropShadowEffect)compactEyes.Effect).Color!=
                                   ((System.Windows.Media.Effects.DropShadowEffect)originalRight.Effect).Color)
                                   throw new Exception("waiting changed the original left eye or didn't animate the right");

                                _isExpanded=true;ResetCompactEyeFrame();
                                if(eyeDefault.Opacity!=1 || originalRight.Opacity!=1 || compactEyes.Opacity!=0 || compactCue!=EyeCue.None)
                                    throw new Exception("reaction would leak into the expanded avatar");
                                board=beforeEyes;compactEyeSignal=previousSignal;_isExpanded=wasExpanded;
                                if((Beacon(false,false) as Canvas).Tag!=null ||
                                   (Motion && !((Beacon(true,false) as Canvas).Tag is TranslateTransform)))
                                    throw new Exception("only enabled eyes may track");
                                bool originalBusy=busy;busy=true;
                                if(AvatarSignal(new Dictionary<string,int>(),false)!=2)
                                    throw new Exception("active relay was labelled idle");
                                busy=false;
                                if(AvatarSignal(new Dictionary<string,int>(),false)!=0 ||
                                   AvatarSignal(new Dictionary<string,int>(),true)!=-1 ||
                                   AvatarSignal(new Dictionary<string,int>{{"T3",2}},false)!=2 ||
                                   AvatarSignal(new Dictionary<string,int>{{"T3",3}},false)!=3)
                                    throw new Exception("avatar state");
                                busy=originalBusy;
                                var gaze=GazeOffset(new Vector(400,-220));
                                if(gaze.X<=0 || gaze.Y>=0 || gaze.Length>2.36)
                                    throw new Exception("gaze direction or bounds");
                                glanceAt=500;glanceUntil=0;
                                var side=EyeTarget(new Vector(0,500),500);
                                if(side.X==0 || glanceUntil<=500 || glanceAt-glanceUntil<15000 ||
                                   EyeTarget(new Vector(0,500),600)!=side ||
                                   EyeTarget(new Vector(0,500),glanceUntil).Y<1.6)
                                    throw new Exception("brief gaze rest");
                                var id=Identity(items[1]);
                                var run=cachedTiles[id];
                                if(((Button)run.Children[1]).Template!=cardStyle || ((Button)run.Children[2]).Template!=buttonStyle)
                                    throw new Exception("live card and action share a hover outline");
                                _win.UpdateLayout();
                                var viewport=sessionScroll.Template.FindName("PART_ScrollContentPresenter",sessionScroll) as ScrollContentPresenter;
                                if(viewport==null)throw new Exception("missing card viewport");
                                var cardBounds=run.TransformToAncestor(viewport).TransformBounds(new Rect(0,0,run.ActualWidth,run.ActualHeight));
                                var firstCardRow=(FrameworkElement)cards.Children[0];
                                var rowBounds=firstCardRow.TransformToAncestor(shell).TransformBounds(new Rect(0,0,firstCardRow.ActualWidth,firstCardRow.ActualHeight));
                                var footer=(FrameworkElement)body.Children[body.Children.Count-2];
                                var footBounds=footer.TransformToAncestor(shell).TransformBounds(new Rect(0,0,footer.ActualWidth,footer.ActualHeight));
                                if(Math.Abs(rowBounds.Left-(shell.ActualWidth-rowBounds.Right))>1 ||
                                   Math.Abs(rowBounds.Left-footBounds.Left)>1 || Math.Abs(rowBounds.Right-footBounds.Right)>1)
                                    throw new Exception("asymmetric gutters or footer misaligned: "+rowBounds+" vs "+footBounds);
                                var bar=sessionScroll.Template.FindName("PART_VerticalScrollBar",sessionScroll) as ScrollBar;
                                if(bar==null || bar.ActualWidth>10)throw new Exception("session scrollbar rail width");

                                if(cardBounds.Left<2 || !run.RenderTransform.Value.IsIdentity)
                                    throw new Exception("card has no inset or scales outside its row: "+cardBounds.Left);

                                items[1]["preview"]="new output";
                                DrawCards();
                                if(cachedTiles[id]!=run || livePreviews[id].Text!="new output" || timers.Count!=1)
                                    throw new Exception("live preview restarted tile");
                                DrawCards(true);
                                if(cachedTiles[id]!=run || timers.Count!=1)throw new Exception("tile moved or timer lost");
                                SetExpanded(false);
                                if(!_isExpanded || !folding || shell.Clip==null)
                                    throw new Exception("collapse must shrink the visible frame before resizing the HWND");
                                break;
                            case 2:
                                if(_isExpanded && ++waits<10){stage--;return;}
                                if(_isExpanded || miniAvatar==null || miniAvatar.Tag.ToString()!="avatar/expand" || mini.Children.Count!=3)
                                    throw new Exception("compact review target");
                                noHover(miniAvatar);
                                if(String.IsNullOrEmpty(AutomationProperties.GetHelpText(miniAvatar)))
                                    throw new Exception("compact mascot lost drag help");
                                // The following input/layout checks intentionally run synchronously.
                                motionPreference=false;Build();
                                items[1]["state"]="idle";ReadOne(items[2]);Refresh();
                                if(mini.Children.Count!=2 || ((Grid)mini.Children[0]).Tag.ToString()!="source/OpenCode")
                                    throw new Exception("only source requesting attention must be shown");
                                if(GestureTarget(miniAvatar,10)!=2 || GestureTarget(shell,10)!=1)
                                    throw new Exception("compact gesture routing");
                                var a0=PlaceWindow(new Rect(0,0,800,600),new Size(60,40),80,550);
                                var a1=PlaceWindow(new Rect(0,0,800,600),new Size(450,500),80,550);
                                var a2=PlaceWindow(new Rect(0,0,800,600),new Size(60,40),80,550);
                                if(a0!=a2 || a0!=new Point(20,550) || a1!=new Point(0,100))
                                    throw new Exception("opening must not overwrite compact anchor");
                                moving=true;startedOnAvatar=false;dragChanged=false;EndPointerMove(true);
                                if(_isExpanded)throw new Exception("empty grip click expanded");
                                moving=true;startedOnAvatar=true;dragChanged=true;EndPointerMove(true);
                                if(_isExpanded)throw new Exception("drag on avatar expanded");
                                var screen=WorkArea();
                                _hasCustomPos=true;_customX=screen.Right-28;_customY=screen.Top+35;PositionWindow();
                                var p0=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                var figure=miniAvatar.Content;
                                moving=true;startedOnAvatar=true;dragChanged=false;EndPointerMove(true);
                                var p1=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                if((p1-p0).Length>1.1 || !ReferenceEquals(figure,headerAvatar.Content))
                                    throw new Exception("avatar moved or blink animation restarted during expansion: "+p0+" -> "+p1);
                                SetExpanded(false);
                                var p2=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                if((p2-p0).Length>1.1 || !ReferenceEquals(figure,miniAvatar.Content))
                                    throw new Exception("avatar moved or animation restarted during collapse");
                                var safe=PanelWorkArea(screen);
                                _customX=screen.Left+67;_customY=screen.Top+32;PositionWindow();
                                var compactLeft=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                OpenCompact();
                                var expandedLeft=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                if(!openToRight || headerAvatar.ActualWidth<20 ||
                                   _win.Left<safe.Left-.75 || _win.Left+_win.ActualWidth>safe.Right+.75 ||
                                   _win.Top<safe.Top-.75 || _win.Top+_win.ActualHeight>safe.Bottom+.75 ||
                                   (expandedLeft-compactLeft).Length>1.1)
                                    throw new Exception("left-edge panel fit or anchor: "+compactLeft+" -> "+expandedLeft);
                                items[1]["state"]="running";
                                if(!_isExpanded || shell.Clip!=null || GestureTarget(headerAvatar,10)!=2 ||
                                   GestureTarget(new Button(),10)!=0 || GestureTarget(shell,100)!=0)
                                    throw new Exception("expanded gesture routing");
                                if(!IsHome)throw new Exception("compact did not open home");
                                SetExpanded(false);
                                // Check the actual HWND at resize time, not just the final WPF layout:
                                // a resize at the old top followed by a snap upwards used to pass.
                                var sourceHwnd=HwndSource.FromHwnd(new WindowInteropHelper(_win).Handle);
                                var resizeFrames=new List<Point>();
                                HwndSourceHook recordResize=delegate(IntPtr hwnd,int msg,IntPtr wp,IntPtr lp,ref bool handled){
                                    if(msg==0x0047){ // WM_WINDOWPOSCHANGED
                                        var pos=(WindowPosition)Marshal.PtrToStructure(lp,typeof(WindowPosition));
                                        if((pos.flags&1)==0){
                                            var transform=ToDevice(_win);transform.Invert();
                                            resizeFrames.Add(transform.Transform(new Point(pos.x,pos.y)));
                                        }
                                    }
                                    return IntPtr.Zero;
                                };
                                foreach(double edgeX in new[]{screen.Right-28,screen.Left+67}){
                                    _customX=edgeX;_customY=screen.Bottom-55;PositionWindow();
                                    var bottomAnchor=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                    sourceHwnd.AddHook(recordResize);
                                    try {
                                        foreach(bool openingAtBottom in new[]{true,false}){
                                            resizeFrames.Clear();
                                            if(openingAtBottom)OpenCompact();else SetExpanded(false);
                                            _win.UpdateLayout();
                                            var finalOrigin=new Point(_win.Left,_win.Top);
                                            var center=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                            if(opensUp!=openingAtBottom || (center-bottomAnchor).Length>2.5 || resizeFrames.Count==0)
                                                throw new Exception("bottom resize missing or avatar moved: "+bottomAnchor+" -> "+center);
                                            foreach(var origin in resizeFrames)
                                                if((origin-finalOrigin).Length>1.5)
                                                    throw new Exception("intermediate HWND jump: "+origin+" -> "+finalOrigin);
                                        }
                                    } finally {sourceHwnd.RemoveHook(recordResize);}
                                }
                                _customX=screen.Right-28;_customY=screen.Top+32;PositionWindow();OpenCompact();
                                Home();Inspect(items[0]);sessionBrand("OpenCode");
                                if(!AtDetail || focused!=items[0] || detail==null || String.IsNullOrEmpty(AutomationProperties.GetName(detail)) || !detail.IsReadOnly || detail.Text=="")
                                    throw new Exception("permission preview");
                                Decide("once");
                                Decide("reject");
                                if(acting || mutation!=0 || !AtDetail)throw new Exception("demo submitted decision");
                                break;
                            case 3:
                                if(shell.Clip!=null && ++waits<15){stage--;return;}
                                if(shell.Clip!=null)throw new Exception("reveal did not finish");
                                Home();Inspect(items[2]);sessionBrand("T3");
                                if(String.IsNullOrEmpty(AutomationProperties.GetName(chat)) || !chat.IsReadOnly || chat.Document.Blocks.Count<2 || Unread(items[2]))
                                    throw new Exception("read-only transcript and mark read");
                                // An opening can acknowledge exactly the displayed result, never a newer one.
                                var openA=items[2];
                                var st=ResultStamp(openA);
                                seen[Identity(openA)]=0;
                                openingResultId=Identity(openA);openingResultStamp=st;
                                if(AcknowledgeOpenedResult(openA,null) ||
                                   AcknowledgeOpenedResult(openA,new Dictionary<string,object>{{"error","offline"}}) ||
                                   AcknowledgeOpenedResult(openA,new Dictionary<string,object>{{"messages",new object[]{
                                    new Dictionary<string,object>{{"role","assistant"},{"text","Previous answer"}},
                                    new Dictionary<string,object>{{"role","user"},{"text","Last question"}}}}}) || !Unread(openA))
                                    throw new Exception("not loaded, incomplete or stale transcript lost its notification");
                                var loaded=new Dictionary<string,object>{{"messages",new object[]{
                                    new Dictionary<string,object>{{"role","user"},{"text","Last question"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"text","Final answer"}}}}};
                                focused=new Dictionary<string,object>(openA);focused["ended"]=st+1000;
                                if(AcknowledgeOpenedResult(openA,loaded))throw new Exception("old transcript acknowledged a newer result");
                                focused=openA;
                                if(!AcknowledgeOpenedResult(openA,loaded) || Unread(openA))throw new Exception("loaded result did not acknowledge");
                                openA["ended"]=st;
                                openA["updated"]=st+6000;
                                if(Unread(openA))throw new Exception("rename on a completed run sent a second result");
                                openA.Remove("ended");openA["updated"]=st;
                                var nativeBlock=answerHeaders[0].QuestionTail.NextBlock as BlockUIContainer;
                                var nativeFold=nativeBlock==null?null:nativeBlock.Child as Expander;
                                if(nativeFold==null || nativeFold.IsExpanded || !(nativeFold.Content is TextBlock) ||
                                   ((TextBlock)nativeFold.Content).Text!=T("Проверяю структуру ответа.","Checking the response structure."))
                                    throw new Exception("collapsed native reasoning is not between question and reply");
                                if(thoughtInfo.Visibility!=Visibility.Collapsed)throw new Exception("unneeded thinking hint");
                                var isolated=BuildDemoSnapshot();
                                var fixturePrompt=TitleOf(items[2]);
                                var running=new Dictionary<string,object>{{"id","live_relay_1"},{"origin_session","ses_exact"},{"origin_harness","T3"},{"phase","running"},{"elapsed_sec",65},{"reasoning","Mind A"},{"prompt_full",fixturePrompt}};
                                var other=new Dictionary<string,object>{{"id","live_relay_2"},{"origin_session","ses_other"},{"origin_harness","T3"},{"phase","running"},{"reasoning","Never show this in chat A"}};
                                var wrongHost=new Dictionary<string,object>{{"id","live_relay_3"},{"origin_session","ses_exact"},{"origin_harness","OpenCode"},{"phase","running"},{"reasoning","Wrong host"}};
                                isolated["active_jobs"]=new object[]{other,running,wrongHost};
                                chatOrigins.Add("ses_exact");Receive(isolated);
                                var first=relayFolds["live_relay_1"];
                                if(relayFolds.Count!=1 || !first.Toggle.IsExpanded || first.Text.Text!="Mind A")
                                    throw new Exception("exact chat did not receive its live reasoning");
                                if(first.Clock.Text!="1:05" || first.Clock.Visibility!=Visibility.Visible)
                                    throw new Exception("clock must show true running time inside the live fold");
                                if(first.Text.VerticalScrollBarVisibility!=ScrollBarVisibility.Disabled ||
                                   !Double.IsPositiveInfinity(first.Text.MaxHeight))
                                    throw new Exception("reasoning should expand into the single scrolling chat");
                                first.LastSample=NowMs;first.LiveSince=NowMs-67000;UpdateReasoningClocks();
                                if(first.Clock.Text!="1:07")throw new Exception("live clock did not tick");
                                if(chat.Height!=Fit(560,Math.Max(135,86+
                                   ((TextBlock)body.Children[0]).ActualHeight+((TextBlock)body.Children[1]).ActualHeight)) && chat.Height<Fit(363,245))
                                    throw new Exception("chat viewport shrank");
                                var userTail=relayAnchors[NormalizeRelayPrompt(fixturePrompt)];
                                if(userTail.NextBlock!=first.Block || !(first.Block.NextBlock is BlockUIContainer) || first.Prompt.Visibility!=Visibility.Collapsed)
                                    throw new Exception("Relay reasoning must be between matched request and reply without repeating it");
                                running["prompt_full"]="A different question not yet in the transcript";Receive(isolated);
                                if(chat.Document.Blocks.LastBlock!=first.Block || first.Prompt.Visibility!=Visibility.Visible ||
                                   !first.Caption.Text.Contains(T("без привязки","unlinked")) ||
                                   !first.Prompt.Text.Contains("A different question"))throw new Exception("unmatched request was attached to a wrong turn");
                                running["prompt_full"]=fixturePrompt;Receive(isolated);
                                running["reasoning"]="Mind A update";Receive(isolated);
                                if(first.Text.Text!="Mind A update")throw new Exception("reasoning did not stream in place");
                                Receive(null);
                                if(first.Text.Text!="Mind A update" || !connectionLost)throw new Exception("live chat lost its reasoning on disconnect");

                                // Second turn in the same chat: archived A, streaming B, unrelated job filtered out.
                                var secondPrompt=new Paragraph(new Run("Question B"));
                                var secondReply=new Paragraph(new Run("Answer B"));
                                chat.Document.Blocks.Add(secondPrompt);chat.Document.Blocks.Add(secondReply);
                                relayAnchors["Question B"]=secondPrompt;
                                var runningB=new Dictionary<string,object>{{"id","live_relay_B"},{"origin_session","ses_exact"},{"origin_harness","T3"},{"phase","running"},{"reasoning","Mind B live"},{"prompt_full","Question B"}};
                                isolated["active_jobs"]=new object[]{other,runningB};
                                var savedA=new Dictionary<string,object>{{"id","history_1"},{"job_id","live_relay_1"},{"origin_session","ses_exact"},{"origin_harness","T3"},{"reasoning","Mind A saved"},{"reasoning_span_ms",3700},{"prompt_full",fixturePrompt},{"kind","answer"},{"model","deepseek-v4.1-flash"},{"variant","high"},{"duration_sec",14},{"usage",new Dictionary<string,object>{{"total_tokens",12154},{"prompt_tokens",12000},{"completion_tokens",154}}},{"output_full",answerHeaders[0].Answer}};
                                isolated["history"]=new object[]{savedA};
                                Receive(isolated);
                                var second=relayFolds["live_relay_B"];
                                if(answerHeaders[0].Stats.Text!="· "+T("14 с","14 s")+" · "+TokenCount(12154)+T(" ток."," tokens") ||
                                   answerHeaders[0].Stats.Visibility!=Visibility.Visible || first.Caption.Text!=T("Рассуждения","Reasoning"))
                                    throw new Exception("answer metrics not shown exactly once or reasoning time duplicated");
                                if(relayFolds.Count!=2 || first.Toggle.IsExpanded || first.Clock.Visibility!=Visibility.Collapsed || !second.Toggle.IsExpanded ||
                                    first.Text.Text!="Mind A saved" || second.Text.Text!="Mind B live" ||
                                    userTail.NextBlock!=first.Block || secondPrompt.NextBlock!=second.Block || second.Block.NextBlock!=secondReply)
                                    throw new Exception("two distinct turns did not independently place and fold their reasoning");
                                var native=answerHeaders[0].NativeReasoning;
                                if(native==null || native.Visibility!=Visibility.Visible)throw new Exception("distinct native details disappeared");
                                savedA["reasoning"]=((TextBlock)native.Content).Text;Receive(isolated);
                                if(native.Visibility!=Visibility.Collapsed || first.Text.Text!=(string)savedA["reasoning"] ||
                                   !chat.Document.Blocks.Contains(first.Block) || first.Toggle.IsExpanded)
                                    throw new Exception("identical completed details duplicated, disappeared or expanded");
                                savedA["output_full"]="Another reply";Receive(isolated);
                                if(native.Visibility!=Visibility.Visible)throw new Exception("different answer lost native details");
                                savedA["output_full"]=answerHeaders[0].Answer;native.IsExpanded=true;Receive(isolated);
                                if(native.Visibility!=Visibility.Visible || !native.IsExpanded)throw new Exception("open native details were disturbed");
                                native.IsExpanded=false;isolated["history"]=new object[]{savedA,new Dictionary<string,object>(savedA)};Receive(isolated);
                                if(native.Visibility!=Visibility.Visible)throw new Exception("ambiguous turn lost native details");
                                isolated["history"]=new object[]{savedA};savedA["reasoning"]="Mind A saved";Receive(isolated);
                                if(native.Visibility!=Visibility.Visible)throw new Exception("distinct details not restored");
                                var expand=UIElementAutomationPeer.CreatePeerForElement(first.Toggle).GetPattern(PatternInterface.ExpandCollapse) as IExpandCollapseProvider;
                                if(expand==null)throw new Exception("missing accessible expansion");
                                expand.Expand();
                                var savedB=new Dictionary<string,object>(runningB);savedB["id"]="history_B";savedB["job_id"]="live_relay_B";
                                savedB.Remove("phase");savedB["reasoning"]="Mind B saved";
                                isolated["active_jobs"]=new object[]{other};
                                isolated["history"]=new object[]{savedA,savedB};
                                Receive(isolated);Receive(isolated);
                                if(!first.Toggle.IsExpanded || second.Toggle.IsExpanded || second.Text.Text!="Mind B saved")
                                    throw new Exception("refresh changed manual expansion or did not fold completed reasoning");
                                expand.Collapse();
                                if(first.Toggle.IsExpanded)throw new Exception("manual collapse failed");
                                relayAnchors["Question B"]=null;Receive(isolated);
                                if(chat.Document.Blocks.LastBlock!=secondReply || chat.Document.Blocks.Contains(second.Block) ||
                                   relayFolds.ContainsKey("live_relay_B"))
                                    throw new Exception("ambiguous completed prompt must stay in the log");
                                isolated["history"]=new object[]{savedA,new Dictionary<string,object>(savedA),savedB};
                                Receive(isolated);
                                if(answerHeaders[0].Stats.Visibility!=Visibility.Collapsed)
                                    throw new Exception("ambiguous telemetry must not be attributed");
                                // Real turn renderer, synthetic messages only: late native summaries belong
                                // above their own answers, even across multiple chunks and another user.
                                var packets=new List<Dictionary<string,object>>{
                                    new Dictionary<string,object>{{"role","user"},{"text","Question Alpha"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"text","Part A"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"text","Part B"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"reasoning","Late summary"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"reasoning","Late summary"}},
                                    new Dictionary<string,object>{{"role","user"},{"text","Question Beta"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"text","Answer Beta"}},
                                    new Dictionary<string,object>{{"role","assistant"},{"reasoning","Beta note"}}};
                                isolated["active_jobs"]=new object[0];isolated["history"]=new object[0];Receive(isolated);
                                RenderTurns(openA,packets);
                                var alpha=answerHeaders[0];var beta=answerHeaders[1];
                                if(answerHeaders.Count!=2 || alpha.Answer!="Part A\n\nPart B" || beta.Answer!="Answer Beta" ||
                                   ((TextBlock)alpha.NativeReasoning.Content).Text!="Late summary" ||
                                   ((TextBlock)beta.NativeReasoning.Content).Text!="Beta note" ||
                                   ((BlockUIContainer)alpha.QuestionTail.NextBlock).Child!=alpha.NativeReasoning ||
                                   ((BlockUIContainer)beta.QuestionTail.NextBlock).Child!=beta.NativeReasoning ||
                                   beta.QuestionTail.NextBlock.NextBlock.NextBlock!=chat.Document.Blocks.LastBlock ||
                                   alpha.NativeReasoning.IsExpanded || beta.NativeReasoning.IsExpanded)
                                    throw new Exception("late native reasoning crossed questions or followed the reply");
                                var wrappedRecord=new Dictionary<string,object>(savedA);
                                wrappedRecord["prompt_full"]="[additional harness context]\nQuestion Beta";
                                wrappedRecord["output_full"]="Answer Beta";wrappedRecord["reasoning"]="Beta note";
                                var otherSession=new Dictionary<string,object>(wrappedRecord);otherSession["origin_session"]="ses_other";
                                var foreignClient=new Dictionary<string,object>(wrappedRecord);foreignClient["origin_harness"]="OpenCode";
                                isolated["history"]=new object[]{wrappedRecord,otherSession,foreignClient};Receive(isolated);
                                var recovered=relayFolds["live_relay_1"];
                                if(relayFolds.Count!=1 || recovered.Toggle.IsExpanded || beta.QuestionTail.NextBlock!=recovered.Block ||
                                   recovered.Prompt.Visibility!=Visibility.Collapsed || beta.NativeReasoning.Visibility!=Visibility.Collapsed ||
                                   beta.Stats.Visibility!=Visibility.Visible || alpha.Stats.Visibility!=Visibility.Collapsed ||
                                   !(chat.Document.Blocks.LastBlock is Paragraph))
                                    throw new Exception("unique final output did not recover a decorated prompt safely");
                                Action noLink=delegate{
                                    Receive(isolated);
                                    if(relayFolds.Count!=0 || !(chat.Document.Blocks.LastBlock is Paragraph) ||
                                       beta.NativeReasoning.Visibility!=Visibility.Visible || beta.Stats.Visibility!=Visibility.Collapsed)
                                        throw new Exception("unverified or ambiguous answer leaked into the conversation");
                                };
                                isolated["history"]=new object[]{foreignClient,otherSession};noLink();
                                isolated["history"]=new object[]{wrappedRecord,new Dictionary<string,object>(wrappedRecord)};noLink();
                                isolated["history"]=new object[]{wrappedRecord};
                                wrappedRecord["prompt_full"]="Question Alpha";noLink();
                                wrappedRecord["prompt_full"]="[context]";wrappedRecord["output_full"]="Answer";noLink();
                                wrappedRecord["output_full"]="Answer Beta";wrappedRecord["kind"]="tool";noLink();
                                wrappedRecord["kind"]="answer";
                                packets.Add(new Dictionary<string,object>{{"role","user"},{"text","Question Gamma"}});
                                packets.Add(new Dictionary<string,object>{{"role","assistant"},{"text","Answer Beta"}});
                                RenderTurns(openA,packets);
                                if(relayFolds.Count!=0 || answerHeaders.Count!=3)
                                    throw new Exception("identical native answers guessed a turn");
                                packets[8]["text"]="Question Beta";packets[9]["text"]="Distinct reply";
                                RenderTurns(openA,packets);
                                if(relayFolds.Count!=1 || answerHeaders[1].QuestionTail.NextBlock!=relayFolds["live_relay_1"].Block)
                                    throw new Exception("unique reply failed to disambiguate a repeated question");
                                packets[6]["text"]=wrappedRecord["output_full"]=new string('a',8192);
                                RenderTurns(openA,packets);
                                if(relayFolds.Count!=0)throw new Exception("journal clipping boundary matched as a complete answer");
                                Receive(BuildDemoSnapshot());
                                Inspect(items[3]);
                                if(relayFolds.Count!=0)throw new Exception("reasoning leaked across conversations");
                                if(thoughtInfo.Visibility!=Visibility.Visible || thoughtPopup.IsOpen)
                                    throw new Exception("thinking note leaked into chat");
                                int modelHeaders=0;
                                bool insideReply=false;
                                foreach(var entry in chat.Document.Blocks){
                                    var heading=entry as BlockUIContainer;
                                    if(heading==null)continue;
                                    modelHeaders++;
                                    var wrapped=heading.Child as DockPanel;
                                    if(wrapped!=null && wrapped.Children[0] is StackPanel &&
                                       ((StackPanel)wrapped.Children[0]).Children.Contains(thoughtInfo))insideReply=true;
                                }
                                if(modelHeaders!=1 || !insideReply)throw new Exception("model and info duplicated or outside reply");
                                var infoGlyph=thoughtInfo.Content as Canvas;
                                if(thoughtInfo.ToolTip!=null || infoGlyph==null || infoGlyph.Children.Count!=3 ||
                                   ((System.Windows.Shapes.Path)infoGlyph.Children[0]).Data!=icons["info"][0] ||
                                   String.IsNullOrEmpty(AutomationProperties.GetName(thoughtInfo)))
                                    throw new Exception("thinking hint has duplicate tooltip or non-Tabler icon");
                                click(thoughtInfo);
                                if(!thoughtPopup.IsOpen)throw new Exception("thinking info does not open");
                                click(thoughtInfo);
                                if(thoughtPopup.IsOpen)throw new Exception("thinking info does not close");
                                var realArea=WorkArea();
                                ApplyWindowBounds(new Rect(0,0,400,300));_win.UpdateLayout();
                                if(_win.ActualWidth>392.5 || _win.ActualHeight>292.5 || !(shell.Child is DockPanel))
                                    throw new Exception("window does not fit small work area");
                                ApplyWindowBounds(realArea);PositionWindow();
                                dragLeft=_win.Left;dragTop=_win.Top;dragStart=new Point(0,0);dragChanged=false;
                                if(MoveWithPointer(new Point(1,1)) || !MoveWithPointer(new Point(16,8)) ||
                                   _win.Left==dragLeft || _win.Top==dragTop)throw new Exception("real window did not move");
                                PositionWindow();
                                Home();
                                seen.Clear();resultBaselines.Clear();AcceptSnapshot(board);
                                if(Unread(items[2]))throw new Exception("imported history flagged new");
                                var seenBefore=new Dictionary<string,object>(items[2]);seenBefore["id"]="old-result";
                                seenBefore["ended"]=resultBaselines["T3"]-1000;
                                var missed=new Dictionary<string,object>(seenBefore);missed["id"]="new-while-closed";
                                missed["ended"]=resultBaselines["T3"]+1000;
                                var failure=new Dictionary<string,object>(missed);failure["id"]="failure";failure["state"]="failed";
                                AcceptSnapshot(new Dictionary<string,object>{{"sessions",new object[]{seenBefore,missed,failure}}});
                                if(Unread(seenBefore) || !Unread(missed) || !Unread(failure))
                                    throw new Exception("persisted baseline must retain unseen completions after restart");
                                missed["viewed"]=ResultStamp(missed)-1;
                                if(!Unread(missed))throw new Exception("host view before completion must not clear");
                                missed["viewed"]=ResultStamp(missed)+1;
                                if(Unread(missed))throw new Exception("confirmed host view after completion not recognized");
                                missed.Remove("viewed");
                                var readyCard=(Border)ResultNotice(missed);
                                var failedCard=(Border)ResultNotice(failure);
                                if((string)readyCard.Tag!="relay-result/done" || (string)failedCard.Tag!="relay-result/failed" ||
                                   ((SolidColorBrush)readyCard.Background).Color==((SolidColorBrush)failedCard.Background).Color)
                                    throw new Exception("result states have indistinguishable visuals");
                                var deck=(StackPanel)readyCard.Child;
                                var foot=(DockPanel)deck.Children[deck.Children.Count-1];
                                var actions=(StackPanel)foot.Children[0];
                                var markRead=(Button)actions.Children[1];
                                if(((SolidColorBrush)readyCard.Background).Color!=Color.FromRgb(0,217,114) ||
                                   markRead.Tag.ToString().IndexOf("result-read/",StringComparison.Ordinal)!=0 ||
                                   AutomationProperties.GetName(markRead)!=T("Отметить прочитанным","Mark as read"))
                                   throw new Exception("Crew result contrast or read action changed");
                                click(markRead);
                                if(Unread(missed)||!Unread(failure))throw new Exception("mark one cleared the wrong result or did not clear");
                                AcceptSnapshot(new Dictionary<string,object>{{"sessions",items.ToArray()}});
                                DrawCards(true);
                                items[2]["updated"]=Stamp(items[2])+1000;
                                AcceptSnapshot(board);DrawCards();
                                if(!Unread(items[2]))throw new Exception("new completion not detected");
                                var beforePreview=GetStr(items[2],"preview","");
                                var beforeStamp=ResultStamp(items[2]);
                                var originalDeck=cards.Children[cards.Children.Count-1];
                                items[2]["preview"]="Late final preview";DrawCards();
                                var lateDeck=(Border)cards.Children[cards.Children.Count-1];
                                var resultRows=(StackPanel)lateDeck.Child;
                                bool updatedPreview=false;
                                foreach(var resultRow in resultRows.Children){
                                    var notice=resultRow as Border;
                                    if(notice==null || (string)notice.Tag!="relay-result/done")continue;
                                    var inspectNotice=(Button)((StackPanel)notice.Child).Children[2];
                                    if(inspectNotice.Template!=rowStyle)throw new Exception("preview gained a hover outline");
                                    var noticeText=(StackPanel)inspectNotice.Content;
                                    if(noticeText.Children.Count>1 && ((TextBlock)noticeText.Children[1]).Text=="Late final preview")updatedPreview=true;
                                }
                                if(!updatedPreview || originalDeck==lateDeck || !Unread(items[2]) || beforeStamp!=ResultStamp(items[2]))
                                    throw new Exception("same-timestamp preview was lost or marked read");
                                DrawCards();
                                if(cards.Children[cards.Children.Count-1]!=lateDeck)throw new Exception("identical preview rebuilt notification");
                                items[2]["preview"]=beforePreview;DrawCards();
                                HideRow(items[0]);HideRow(items[2]);
                                if(hidden.Count!=1 || hiddenTab.Visibility!=Visibility.Visible)
                                    throw new Exception("hide session or pending approval");
                                click(hiddenTab);
                                if(page!=2 || firstHit!=items[2])throw new Exception("hidden sessions");
                                HideRow(items[2]);
                                if(page!=1 || hidden.Count!=0)throw new Exception("restore session");
                                click(newsTab);SearchMode();search.Text="no_such_project";
                                if(String.IsNullOrEmpty(AutomationProperties.GetName(search)) || clearButton.Visibility!=Visibility.Collapsed)
                                    throw new Exception("search inaccessible or bulk mark visible in filtered view");
                                click(clearButton);
                                if(!Unread(items[2]))throw new Exception("filter silently marked a nonmatching session read");
                                SearchMode();click(clearButton);
                                if(Unread(items[2]) || !Unread(items[0]) || firstHit!=items[0])
                                    throw new Exception("mark all must preserve requests");
                                click(allTab);
                                HideRow(items[1]);items[1]["state"]="ask";
                                AcceptSnapshot(board);DrawCards();
                                if(hidden.Count!=0)throw new Exception("approval on a hidden session");
                                SetExpanded(false);OpenCompact();
                                if(!IsHome)throw new Exception("multiple client requests diverted from home");
                                items[0]["state"]="idle";items[1]["state"]="running";
                                SetExpanded(false);OpenCompact();
                                if(!IsHome)throw new Exception("known client diverted from home");
                                items[3]["state"]="running";
                                SetExpanded(false);
                                if(mini.Children.Count!=3 || ((Grid)mini.Children[0]).Tag.ToString()!="source/OpenCode" ||
                                   ((Grid)mini.Children[1]).Tag.ToString()!="source/T3")
                                    throw new Exception("both active clients must appear side by side");
                                click(miniAvatar);if(!IsHome)throw new Exception("parallel sessions diverted from home");
                                items[1]["state"]=items[3]["state"]="idle";
                                foreach(var row in items)ReadOne(row);
                                SetExpanded(false);
                                if(mini.Children.Count!=1 || !Object.ReferenceEquals(shell.BorderBrush,Clear) || shell.CornerRadius.TopLeft!=ShellRadius)throw new Exception("idle should show avatar without extra outline");
                                click(miniAvatar);
                                if(!IsHome || page!=1)throw new Exception("unknown job must still open New home");
                                DrawCards(true);_win.UpdateLayout();
                                if(busy && (cards.Children.Count!=1 || Object.Equals((cards.Children[0] as FrameworkElement).Tag,"relay-empty-new")))
                                    throw new Exception("claimed idle during unmatched Relay request");
                                var settled=BuildDemoSnapshot();settled["active"]=null;settled["active_jobs"]=new object[]{};
                                Receive(settled);DrawCards(true);_win.UpdateLayout();
                                if(firstHit!=null || cachedTiles.Count!=0 || cards.Children.Count!=1 ||
                                   !Object.Equals((cards.Children[0] as FrameworkElement).Tag,"relay-empty-new") ||
                                   sessionScroll.ActualHeight>160 || _win.ActualHeight>235)
                                    throw new Exception("quiet view inflated or contains stale sessions");
                                var idleAvatar=(Canvas)((Viewbox)((StackPanel)cards.Children[0]).Children[0]).Child;
                                var face=(Canvas)idleAvatar.Children[1];
                                var eyes=(Canvas)face.Children[2];
                                var leftEye=(System.Windows.Shapes.Rectangle)eyes.Children[0];
                                var rightEye=(System.Windows.Shapes.Rectangle)eyes.Children[1];
                                double centerX=Canvas.GetLeft(eyes)+(Canvas.GetLeft(leftEye)+Canvas.GetLeft(rightEye)+rightEye.Width)/2;
                                double centerY=Canvas.GetTop(eyes)+leftEye.Height/2;
                                if(idleAvatar.Tag!=null || eyes.Children.Count!=2 || leftEye.Height<=leftEye.Width ||
                                   Math.Abs(centerX-face.Width/2)>.01 || Math.Abs(centerY-face.Height/2)>.01)
                                    throw new Exception("idle eyes must be open, stationary and centered on both axes");
                                click(allTab);_win.UpdateLayout();
                                if(page!=0 || cachedTiles.Count!=0 || firstHit==null || cards.Children.Count!=1)
                                    throw new Exception("history did not show compact entries");
                                // Views retain their natural heights; navigation keeps the screen pivot.
                                var navWidth=_win.ActualWidth;
                                var navPivot=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                Action stablePage=delegate{
                                    _win.UpdateLayout();
                                    var tabScreenAvatar=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                    if(Math.Abs(_win.ActualWidth-navWidth)>1 ||
                                       (tabScreenAvatar-navPivot).Length>1.5 || shell.Clip!=null || panelScroll.Opacity<1)
                                        throw new Exception("navigation shifted the mascot or flashed the frame");
                                };
                                click(newsTab);stablePage();
                                var originalBoard=board;
                                var bulk=new List<Dictionary<string,object>>();
                                for(int q=0;q<59;q++)bulk.Add(new Dictionary<string,object>{
                                    {"id","archive-"+q},{"title","Archive "+q},{"client","T3"},{"state","idle"},{"updated",NowMs-q*1000}});
                                board=new Dictionary<string,object>{{"sessions",bulk}};
                                motionPreference=true;
                                click(allTab);stablePage();
                                var initialArchive=archiveRows;checkArchiveChrome(initialArchive);
                                var framedHistory=sessionScroll.Template.FindName("SessionFrame",sessionScroll) as Border;
                                if(framedHistory==null || framedHistory.BorderBrush==null ||
                                   framedHistory.BorderThickness.Top<=0 ||
                                   framedHistory.CornerRadius.TopLeft<=0 || framedHistory.ActualHeight<=0)
                                    throw new Exception("history top stroke missing or invisible");
                                var frameOrigin=framedHistory.TranslatePoint(new Point(),shell);

                                if(initialArchive.Children.Count!=59 || ((Border)initialArchive.Children[0]).Child==null ||
                                   ((Border)initialArchive.Children[58]).Child!=null || cards.Children[0].Opacity!=1 ||
                                   sessionScroll.ScrollableHeight<1000)
                                    throw new Exception("archive mounted offscreen buttons, faded, or lost full extent");
                                sessionScroll.ScrollToEnd();stablePage();
                                if((framedHistory.TranslatePoint(new Point(),shell)-frameOrigin).Length>1)
                                    throw new Exception("history frame moved with the list");

                                if(((Border)initialArchive.Children[58]).Child==null)
                                    throw new Exception("scrolling to the end left blank history slots");
                                click(newsTab);stablePage();click(allTab);stablePage();
                                if(archiveRows!=initialArchive || sessionScroll.VerticalOffset>1)
                                    throw new Exception("unchanged History rebuilt or failed to scroll up");
                                bulk[0]["title"]="Edited";DrawCards();stablePage();
                                if(archiveRows==initialArchive)throw new Exception("archive cache swallowed changed title");
                                board=originalBoard;motionPreference=false;
                                click(newsTab);stablePage();
                                _showSettings=true;Build();stablePage();
                                click(settingsBack(T("На главную","Home")));stablePage();
                                if(!IsHome || page!=1)throw new Exception("settings return to main");
                                _showSettings=true;Build();stablePage();
                                for(int g=0;g<4;g++){
                                    var group=body.Children[g] as Border;
                                    if(group==null || group.BorderThickness.Top!=1 || group.CornerRadius.TopLeft!=12 ||
                                       group.ActualWidth<300 || group.Margin.Top!=8)
                                        throw new Exception("settings groups must match archive frame and spacing");
                                }
                                var actionsA=settingAction("relay-journal");var actionsB=settingAction("relay-hide-tray");
                                var actionsC=settingAction("relay-close-widget");
                                if(actionsA==null || actionsB==null || actionsC==null ||
                                   Math.Abs(actionsA.ActualWidth-actionsB.ActualWidth)>1 ||
                                   Math.Abs(actionsC.ActualWidth-actionsB.ActualWidth)>1 ||
                                   Math.Abs(actionsA.ActualHeight-actionsC.ActualHeight)>1)
                                    throw new Exception("settings actions must share one row grid");
                                string demoVersion;
                                if(supportsUpdates || autoUpdate || !notifyUpdates || InstalledUpdater(out demoVersion)!=null ||
                                   settingAction("relay-auto-update").IsEnabled || settingAction("relay-update-notify").IsEnabled ||
                                   settingAction("relay-check-release").IsEnabled)
                                    throw new Exception("demo must disable update actions and keep safe defaults");
                                if(CanUpdateVersion(new Version(1,0,0,0),"1.0.0.0") ||
                                   CanUpdateVersion(new Version(0,1,0,4),"0.1.0-beta.4") ||
                                   CanUpdateVersion(new Version(0,1,0,5),"0.1.0-beta.5") ||
                                   CanUpdateVersion(new Version(0,1,0,6),"0.1.0-beta.4") ||
                                   !CanUpdateVersion(new Version(0,1,0,6),"0.1.0-beta.6") ||
                                   !CanUpdateVersion(new Version(0,1,0,0),"0.1.0"))
                                    throw new Exception("check-only gate accepted an old Setup or rejected a supported one");
                                string report="{\"current\":\"v0.1.0-beta.6\",\"latest\":\"v0.1.0-beta.10\",\"applicability\":\"available\"}";
                                if(CheckReport(6,"v0.1.0-beta.6",report)!="v0.1.0-beta.10" ||
                                   LaterTag("v0.1.1-beta.1","v0.1.0") || LaterTag("v1.0.0/invalid","v0.0.1") ||
                                   !LaterTag("v0.1.0","v0.1.0-beta.10"))throw new Exception("version or release-channel ordering");
                                foreach(string invalid in new[]{report.Replace("beta.10","beta.5"),report.Replace("available","current"),report.Replace("beta.6","beta.1"),"not JSON",
                                                          report.Replace("\"latest\"","\"unknown\""),report.Replace("\"v0.1.0-beta.10\"","true")}){
                                    bool failed=false;
                                    try{CheckReport(6,"v0.1.0-beta.6",invalid);}catch(InvalidDataException){failed=true;}
                                    if(!failed)throw new Exception("malformed update report accepted");
                                }
                                var releaseFeed="[{\"tag_name\":\"v0.1.0-beta.10\",\"draft\":false,\"prerelease\":true},"+
                                    "{\"tag_name\":\"v1.0.0\",\"draft\":true,\"prerelease\":false},"+
                                    "{\"tag_name\":\"v0.1.1\",\"draft\":false,\"prerelease\":true}]";
                                if(NewestPublicTag("v0.1.0-beta.9",releaseFeed)!="v0.1.0-beta.10")
                                    throw new Exception("public-only release list trusted a draft or invalid prerelease");
                                supportsUpdates=true;autoUpdate=true;updateResult=5;availableTag="v0.1.0-beta.71";Build();stablePage();
                                var updater=settingAction("relay-auto-update");
                                if(updater==null || !((StateButton)updater).Active || !manualRelease.IsVisible ||
                                   manualRelease.ActualWidth<70 || updateStatus.IsVisible || String.IsNullOrEmpty(AutomationProperties.GetHelpText(updater)))
                                    throw new Exception("manual EXE link missing or switch is not accessible");
                                CheckUpdates();CheckUpdates(true);NotifyRelease(availableTag,false);
                                if(checkingUpdate || ResumeView!=null || updateTip!=null || lastNotified!="")
                                    throw new Exception("simulated switch launched Setup in capture mode");
                                updateResult=3;DrawUpdateStatus();stablePage();
                                noHover(checkRelease);noHover(manualRelease);noHover(updater);noHover(settingAction("relay-journal"));
                                if(settingsHealth.ToolTip!=null || !AutomationProperties.GetHelpText(settingsHealth).Contains("Worker"))
                                    throw new Exception("settings diagnostics lost");
                                if(!manualRelease.IsVisible || !updateInfo.IsVisible || updateInfo.ToolTip!=null ||
                                   !AutomationProperties.GetHelpText(updateInfo).Contains("5"))
                                    throw new Exception("busy status or retry hint missing");
                                var nominalSettingsHeight=shell.ActualHeight;
                                foreach(int state in new int[]{0,1,5,6,7}){
                                    updateResult=state;availableTag=state>=5?"v0.1.0-beta.71":"";
                                    DrawUpdateStatus();stablePage();
                                    if(manualRelease.IsVisible!=(state>=5) || Math.Abs(shell.ActualHeight-nominalSettingsHeight)>1)
                                        throw new Exception("status switch resized settings or hid manual release");
                                }
                                testWorkArea=new Rect(0,0,344,490);Build();_win.UpdateLayout();
                                var pinnedY=headerRow.TranslatePoint(new Point(),shell).Y;
                                settingsBack(T("На главную","Home"));
                                if(panelScroll.ScrollableWidth>1 || panelScroll.ScrollableHeight<20 || shell.ActualWidth>329)
                                    throw new Exception("small desktop did not constrain update settings");
                                panelScroll.ScrollToBottom();_win.UpdateLayout();
                                foreach(string cmd in new[]{"relay-journal","relay-hide-tray","relay-close-widget"}){
                                    var command=settingAction(cmd);
                                    double y=command.TranslatePoint(new Point(),panelScroll).Y;
                                    if(y< -1 || y+command.ActualHeight>panelScroll.ActualHeight+1 ||
                                       Math.Abs(headerRow.TranslatePoint(new Point(),shell).Y-pinnedY)>1)
                                        throw new Exception("action clipped or header moved while scrolling "+cmd);
                                }
                                testWorkArea=null;
                                supportsUpdates=false;autoUpdate=false;updateResult=-1;availableTag="";Build();stablePage();
                                string nativeLang=_lang;
                                click(settingAction(nativeLang=="ru"?"relay-language-en":"relay-language-ru"));stablePage();
                                if(_lang==nativeLang)throw new Exception("switch language did not change settings");
                                click(settingAction("relay-language-"+nativeLang));stablePage();
                                if(_lang!=nativeLang)throw new Exception("switch language did not restore settings");
                                click(settingAction("relay-journal"));stablePage();
                                if(!streamView || !reader.IsReadOnly || !journalFromSettings)throw new Exception("fallback journal inaccessible");
                                GoBack();
                                if(!_showSettings || streamView)throw new Exception("journal did not return to settings");
                                OpenRelayJournal(false);_showSettings=true;Build();stablePage();
                                click(settingsBack(T("К журналу","Relay log")));stablePage();
                                if(!streamView || _showSettings)throw new Exception("settings return to journal");
                                Receive(BuildDemoSnapshot());
                                items[1]["state"]="running";
                                break;
                            case 4:
                                height=_win.ActualHeight;
                                var text=new StringBuilder();
                                for(int i=0;i<100;i++)text.Append("Line "+i+" of test output\n");
                                live["text"]=text.ToString();Refresh();
                                if(section!=1 || !reader.Text.Contains("src/auth.ts"))throw new Exception("answer replaced reasoning");
                                click(answer);
                                if(section!=2 || !reader.Text.Contains("Line 0"))throw new Exception("answer unavailable");
                                break;
                            case 5:
                                if(reader.VerticalOffset<1000)throw new Exception("follow");
                                reader.ScrollToVerticalOffset(210);
                                break;
                            case 6:
                                offset=reader.VerticalOffset;
                                if(follow || offset>250)throw new Exception("still following");
                                reader.Select(182,5);
                                live["text"]+="next chunk\n";Refresh();
                                break;
                            case 7:
                                if(Math.Abs(reader.VerticalOffset-offset)>2 || reader.SelectionLength!=5 ||
                                    height!=_win.ActualHeight)throw new Exception("reader jumped");
                                click(latest);
                                if(!follow || reader.SelectionLength!=0)throw new Exception("resume following");
                                click(stop);
                                if(armed=="" || !stop.IsEnabled)throw new Exception("live stop is not confirmable");
                                click(tabQueue);
                                if(stop.Visibility!=Visibility.Collapsed || stop.IsEnabled || armed!="")
                                    throw new Exception("queue inherited live stop");
                                Cancel();
                                if(!busy || armed!="")throw new Exception("queue accepted live cancel");
                                click(tabLive);click(stop);click(tabHistory);
                                if(((Button)feed.Children[0]).Template!=rowStyle || tabHistory.Template!=buttonStyle)
                                    throw new Exception("relay journal row outline");
                                click((Button)feed.Children[0]);
                                if(stop.Visibility!=Visibility.Collapsed || stop.IsEnabled || armed!="")
                                    throw new Exception("archive inherited live stop");
                                Cancel();
                                if(!busy || armed!="")throw new Exception("archive accepted live cancel");
                                if(section!=1 || reader.Text!=GetStr(opened,"reasoning","") || reader.Text=="")throw new Exception("saved reasoning not shown first");
                                click(answer);
                                if(section!=2 || !reader.Text.Contains("camera.ts"))throw new Exception("saved answer unavailable");
                                click(reasoning);
                                GoBack();
                                if(opened!=null || !streamView)throw new Exception("return to history");
                                Home();Build();
                                if(shell.Width>404 || headerRow.Children.Count!=2)throw new Exception("compact single-column home");
                                SearchMode();search.Text="no_such_project";
                                if(firstHit!=null || cards.Children.Count>2)throw new Exception("filter");
                                search.Text=TitleOf(items[1]);
                                if(firstHit!=items[1])throw new Exception("find session");
                                var beforeOrder=board;
                                var recent=new Dictionary<string,object>(items[2]);
                                var earlier=new Dictionary<string,object>(items[3]);
                                recent["state"]=earlier["state"]="idle";
                                recent["title"]=earlier["title"]="ordered sessions";
                                recent["updated"]=Stamp(earlier)+60000;
                                page=0;board=new Dictionary<string,object>{{"sessions",new[]{earlier,recent}}};
                                search.Text="ordered sessions";DrawCards(true);
                                if(firstHit!=recent)throw new Exception("Enter did not target first visible search result");
                                board=beforeOrder;page=1;
                                SearchMode();streamView=true;Build();
                                if(originButton.Visibility!=Visibility.Collapsed)throw new Exception("unattributed job advertised a client");
                                click(streamHome);
                                if(!IsHome || page!=1 || filter!="")throw new Exception("explicit home action failed");
                                SetupTray();
                                var tray=_trayIcon;
                                if(tray==null || tray.Visible)throw new Exception("visible widget should not register a tray icon");
                                if(Beacon(true,false,false).Tag!=null)throw new Exception("tray mascot still runs a gaze/animation clock");
                                using(var trayBitmap=tray.Icon.ToBitmap()){
                                    foreach(int eyeX in new[]{11,19}){
                                        var trayEye=trayBitmap.GetPixel(trayBitmap.Width*eyeX/30,trayBitmap.Height*12/30);
                                        if(trayEye.A<200 || trayEye.G<150 || trayEye.G<=trayEye.B || trayEye.R>80)
                                            throw new Exception("expected green eyes in tray: "+eyeX+" "+trayEye);
                                    }
                                    if(trayBitmap.GetPixel(0,0).A!=0 || trayBitmap.GetPixel(trayBitmap.Width/2,trayBitmap.Height*12/30).G>80 ||
                                       trayBitmap.GetPixel(trayBitmap.Width/2,trayBitmap.Height*25/30).A<200)
                                        throw new Exception("tray needs a transparent background, dark screen and monitor stand");
                                }
                                SetupTray();
                                if(!ReferenceEquals(tray,_trayIcon))throw new Exception("tray setup registered a second icon");
                                // Paint only the control's own surface into memory. No shell
                                // input, native context-menu activation or display capture.
                                if(tray.Text!="MultiTool Relay" || tray.ContextMenuStrip.Items.Count!=2 ||
                                   !(tray.ContextMenuStrip.Renderer is TrayRenderer))
                                    throw new Exception("tray hint or native menu drift");
                                foreach(double ratio in new[]{1.0,1.5}){
                                    using(var trayMenu=TrayMenu(ratio)){
                                        trayMenu.PerformLayout();
                                        var theme=(TrayRenderer)trayMenu.Renderer;
                                        int inset=theme.Px(5),rowHeight=theme.Px(32);
                                        if(trayMenu.ShowImageMargin || trayMenu.ShowCheckMargin || trayMenu.ShowItemToolTips ||
                                           !trayMenu.AutoClose || trayMenu.Region.IsVisible(0,0) ||
                                           !trayMenu.Region.IsVisible(inset+2,inset+2) || trayMenu.Items.Count!=2)
                                            throw new Exception("tray menu has a gutter, square corners or cannot dismiss");
                                        for(int at=0;at<2;at++){
                                            var command=(Forms.ToolStripMenuItem)trayMenu.Items[at];
                                            string commandText=at==0?T("Развернуть виджет","Expand widget"):T("Закрыть виджет","Close widget");
                                            if(command.Text!=commandText || command.AccessibleName!=commandText ||
                                               command.ShowShortcutKeys || command.AutoToolTip || command.IsOnOverflow ||
                                               command.Bounds!=new Gdi.Rectangle(inset,inset+at*rowHeight,trayMenu.Width-inset*2,rowHeight) ||
                                               trayMenu.Height!=2*(rowHeight+inset))
                                                throw new Exception("tray label, keyboard hints or item bounds: "+command.Text+" "+command.Bounds);
                                            command.Select();
                                            using(var painted=new Gdi.Bitmap(trayMenu.Width,trayMenu.Height)){
                                                trayMenu.DrawToBitmap(painted,trayMenu.ClientRectangle);
                                                int center=command.Bounds.Top+rowHeight/2,iconInk=0,labelInk=0;
                                                for(int px=0;px<painted.Width;px++){
                                                    for(int py=0;py<painted.Height;py++){
                                                        var rgb=painted.GetPixel(px,py);
                                                        if(rgb.B-rgb.R>35)throw new Exception("native blue focus leaked into tray");
                                                        if(rgb.R<100 || py<command.Bounds.Top || py>=command.Bounds.Bottom)continue;
                                                        if(px<inset+theme.Px(8) || px>=painted.Width-inset-theme.Px(8))
                                                            throw new Exception("menu gutter or clipped label");
                                                        if(px<inset+theme.Px(30))iconInk++;else labelInk++;
                                                    }
                                                }
                                                if(iconInk<8 || labelInk<70 || !command.Selected ||
                                                   painted.GetPixel(inset+2,center).ToArgb()!=TrayRenderer.ColorOf(Edge).ToArgb() ||
                                                   painted.GetPixel(inset+2,trayMenu.Height-center).ToArgb()!=TrayRenderer.ColorOf(Tile).ToArgb())
                                                    throw new Exception("tray glyph, label or selection at "+ratio+": "+iconInk+" / "+labelInk);
                                            }
                                        }
                                    }
                                }
                                var realMenu=AvatarMenu(true);
                                realMenu.PlacementTarget=headerAvatar;realMenu.Placement=PlacementMode.Top;
                                realMenu.Opacity=0;realMenu.IsOpen=true;realMenu.ApplyTemplate();realMenu.UpdateLayout();
                                var surface=realMenu.Template.FindName("RelayMenuSurface",realMenu) as Border;
                                var hideItem=realMenu.Items[0] as MenuItem;
                                if(surface==null || surface.ActualWidth<175 || surface.ActualHeight<72 || surface.Background!=Tile ||
                                   surface.Padding.Left!=4 || realMenu.Items.Count!=2 || hideItem==null ||
                                   AutomationProperties.GetAutomationId(hideItem)!="relay-hide-tray-menu" ||
                                   hideItem.Template.FindName("RelayMenuItem",hideItem)==null ||
                                   AvatarButton(true).ContextMenu.Template!=AvatarButton(false).ContextMenu.Template)
                                    throw new Exception("right-click menu has a native gutter or clipped action");
                                realMenu.IsOpen=false;
                                hideItem.RaiseEvent(new RoutedEventArgs(MenuItem.ClickEvent));UpdateTrayVisibility();
                                if(_win.IsVisible || !tray.Visible)throw new Exception("hidden widget could not be restored from tray");
                                Notice("Ctrl+Shift+M");
                                if(tray.Text!="MultiTool Relay")throw new Exception("notice overwrote the tray name");
                                tray.ContextMenuStrip.Items[0].PerformClick();UpdateTrayVisibility();
                                if(!_win.IsVisible || !_isExpanded || tray.Visible)
                                    throw new Exception("restore from tray failed or left a second icon");
                                var hiddenOwner=new WidgetApp(_rootDir,0,true,false,false,false,_lang,null);
                                hiddenOwner._win=new Window{ShowActivated=false,ShowInTaskbar=false};
                                bool trayExit=false;
                                hiddenOwner._win.Closed+=delegate{trayExit=true;};
                                using(var exitMenu=hiddenOwner.TrayMenu(1))exitMenu.Items[1].PerformClick();
                                if(!trayExit)throw new Exception("tray exit failed for hidden window");
                                var avatarMenu=AvatarButton(false).ContextMenu;
                                bool compactExit=false;
                                if(avatarMenu!=null)foreach(var x in avatarMenu.Items){
                                    var menuItem=x as MenuItem;
                                    if(menuItem!=null && AutomationProperties.GetAutomationId(menuItem)=="relay-close-widget-menu")
                                        compactExit=true;
                                }
                                if(!compactExit)throw new Exception("compact widget has no accessible close action");
                                _showSettings=true;Build();
                                var settingsExit=settingAction("relay-close-widget");
                                if(settingsExit==null || !settingsExit.IsEnabled)
                                    throw new Exception("settings has no enabled close action");
                                _showSettings=false;
                                DisposeTray();DisposeTray();
                                if(_trayIcon!=null)throw new Exception("tray icon not cleared on shutdown");
                                ReturnToStream();
                                var current=BuildDemoSnapshot();
                                Receive(current);click(tabLive);click(answer);
                                var original=reader.Text;
                                var selecting=UIElementAutomationPeer.CreatePeerForElement(answer).GetPattern(PatternInterface.SelectionItem) as ISelectionItemProvider;
                                if(selecting==null || !selecting.IsSelected)throw new Exception("answer selection not exposed");
                                Receive(null);
                                if(!connectionLost || reader.Text!=original || section!=2 || stop.IsEnabled)
                                    throw new Exception("disconnect changed job/section or left stop enabled");
                                Receive(current);
                                if(connectionLost || reader.Text!=original || section!=2 || !stop.IsEnabled)
                                    throw new Exception("reconnect changed job/section");
                                motionPreference=false;SetExpanded(false);
                                if(_isExpanded || shell.Clip!=null)throw new Exception("motion disabled");
                                SetExpanded(true);
                                if(!_isExpanded || shell.Clip!=null)throw new Exception("opening ignored disabled motion");
                                ShowMainScreen();Inspect(items[2]);
                                var prior=(Paragraph)chat.Document.Blocks.LastBlock;
                                chat.Selection.Select(prior.ContentStart,prior.ContentEnd);
                                var selection=chat.Selection.Text;
                                items[2]["preview"]="Intermediate version";ReadMessages();
                                items[2]["preview"]="Final selected version";ReadMessages();
                                if(selection=="" || chat.Selection.Text!=selection || chat.Document.Blocks.LastBlock!=prior)
                                    throw new Exception("chat refresh broke active selection");
                                chat.Selection.Select(prior.ContentStart,prior.ContentStart);
                                break;
                            case 8:
                                var finalText=new TextRange(chat.Document.ContentStart,chat.Document.ContentEnd).Text;
                                if(!finalText.Contains("Final selected version") || finalText.Contains("Intermediate version"))
                                    throw new Exception("last answer missing after release");
                                var last=(Paragraph)chat.Document.Blocks.LastBlock;
                                chat.Selection.Select(last.ContentStart,last.ContentEnd);
                                items[2]["preview"]="Must not leak";ReadMessages();
                                chat.Selection.Select(last.ContentStart,last.ContentStart);
                                Inspect(items[3]);
                                break;
                            case 9:
                                if(focused!=items[3] || new TextRange(chat.Document.ContentStart,chat.Document.ContentEnd).Text.Contains("Must not leak"))
                                    throw new Exception("deferred refresh leaked into another session");
                                items[0]["state"]="ask";_hasCustomPos=true;_customX=300;_customY=18;expandedAnchor=null;
                                testWorkArea=new Rect(0,0,344,490);
                                Inspect(items[0]);
                                break;
                            case 10:
                            case 11:
                                _win.UpdateLayout();
                                var denyAt=denyDecision.TranslatePoint(new Point(),body);
                                var allowAt=allowDecision.TranslatePoint(new Point(),body);
                                if(denyAt.X< -1 || allowAt.X+allowDecision.ActualWidth>body.ActualWidth+1 ||
                                   Math.Abs(allowAt.X-denyAt.X-denyDecision.ActualWidth-9)>1 ||
                                   denyDecision.Cursor!=Cursors.Hand || allowDecision.Cursor!=Cursors.Hand ||
                                   panelScroll.ScrollableWidth>1 || panelScroll.ScrollableHeight>1)
                                    throw new Exception("approval actions clipped, scrolled, or lost spacing or pointer");
                                foreach(var action in new Button[]{denyDecision,allowDecision}){
                                    var caption=new TextBlock{Text=action.Content.ToString(),FontFamily=action.FontFamily,
                                        FontWeight=action.FontWeight,FontSize=action.FontSize};
                                    caption.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
                                    if(caption.DesiredSize.Width+action.Padding.Left+action.Padding.Right+2>action.ActualWidth+1)
                                        throw new Exception("clipped approval caption");
                                }
                                if(stage==10){
                                    if(Math.Abs(shell.ActualWidth-328)>1)throw new Exception("narrow fixture not applied");
                                    sessionBrand("OpenCode");
                                    testWorkArea=new Rect(0,0,1100,720);_customX=1060;expandedAnchor=null;Inspect(items[0]);
                                    break;
                                }
                                if(Math.Abs(shell.ActualWidth-404)>1 || Math.Abs(denyDecision.ActualWidth-130)>1 ||
                                   Math.Abs(allowDecision.ActualWidth-205)>1)
                                    throw new Exception("standard approval dimensions changed");
                                testWorkArea=null;
                                var bounds=WorkArea();
                                _customX=bounds.Right-35;_customY=bounds.Bottom-62;
                                SetExpanded(false);motionPreference=true;Build();
                                pivot=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                var tiny=shell.RenderSize;
                                // Observe real WPF render frames, including an interrupted close.
                                sampleFrames=delegate{
                                    var mask=shell.Clip as RectangleGeometry;
                                    if(mask==null || shell.Progress<=0 || shell.Progress>=1)return;
                                    widths.Add(mask.Rect.Width);
                                    var pin=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                    drift=Math.Max(drift,(pin-pivot).Length);
                                    if(stage==13 && folding && !reversed){
                                        reversed=true;
                                        ToggleWidget();
                                    } else if(stage==14 && folding && !dragged){
                                        dragged=true;
                                        dragLeft=_win.Left;dragTop=_win.Top;dragStart=new Point();dragChanged=false;
                                        startedOnAvatar=moving=true;
                                        MoveWithPointer(new Point(-20,-10));EndPointerMove(true);
                                    }
                                };
                                CompositionTarget.Rendering+=sampleFrames;
                                // SizeToContent can paint inside Build(). Checking the mask
                                // only after the click misses a one-frame full-window flash.
                                bool firstResizeSeen=false,maskedAtResize=false;
                                var frameSource=HwndSource.FromHwnd(new WindowInteropHelper(_win).Handle);
                                HwndSourceHook watchOpen=delegate(IntPtr handle,int messageId,IntPtr w,IntPtr data,ref bool consumed){
                                    if(messageId!=0x0047 || firstResizeSeen)return IntPtr.Zero;
                                    var boundsChange=(WindowPosition)Marshal.PtrToStructure(data,typeof(WindowPosition));
                                    if((boundsChange.flags&1)!=0)return IntPtr.Zero;
                                    firstResizeSeen=true;
                                    var initial=shell.Clip as RectangleGeometry;
                                    maskedAtResize=guardedWindow==handle && initial!=null && initial.Rect.Size==tiny && initial.Rect.Contains(AvatarOnFrame()) &&
                                        shell.Progress==0 && panelScroll.Opacity==0;
                                    return IntPtr.Zero;
                                };
                                frameSource.AddHook(watchOpen);
                                try {waits=0;click(miniAvatar);} finally {frameSource.RemoveHook(watchOpen);}
                                if(!firstResizeSeen || !maskedAtResize)
                                    throw new Exception("first native resize exposed unmasked expanded content");
                                var firstFrame=shell.Clip as RectangleGeometry;
                                if(!opensUp || firstFrame==null || firstFrame.Rect.Size!=tiny || panelScroll.Opacity>.01)
                                    throw new Exception("reveal must start at the compact frame");
                                break;
                            case 12:
                            case 13:
                            case 14:
                            case 15:
                                if(shell.Clip!=null && ++waits<12){stage--;return;}
                                if(shell.Clip!=null || guardedWindow!=IntPtr.Zero || widths.Count==0 || folding || stage<=13 && drift>1.5)
                                    throw new Exception("missing transition, stuck clip, or moving avatar: "+widths.Count+" / "+drift);
                                if(stage==12 || stage==13){
                                    for(int j=1;j<widths.Count;j++)
                                        if(stage==12?widths[j]<widths[j-1]:widths[j]>widths[j-1])
                                            throw new Exception("frame changed direction unexpectedly");
                                }
                                widths.Clear();waits=0;
                                if(stage==12){click(headerAvatar);break;}
                                if(stage==13){
                                    if(_isExpanded || miniAvatar==null)throw new Exception("compact state not restored");
                                    SetExpanded(true);StopTransition();click(headerAvatar);break;
                                }
                                if(!_isExpanded || shell.Child.Clip!=null || panelScroll.Opacity!=1 || !panelScroll.IsHitTestVisible)
                                    throw new Exception("interruption left content hidden");
                                if(stage==14){
                                    if(!reversed)throw new Exception("rapid reversal was not exercised");
                                    click(headerAvatar);break;
                                }
                                CompositionTarget.Rendering-=sampleFrames;
                                if(!dragged || moving)throw new Exception("dragging interrupted the widget");
                                // Real render frames, two vertical directions and an interrupted reversal.
                                // Idle must return to the exact native measured height, not a fixed tall viewport.
                                var archiveSet=new List<Dictionary<string,object>>();
                                for(int n=0;n<59;n++)archiveSet.Add(new Dictionary<string,object>{
                                    {"id","page-"+n},{"title","Task "+n},{"client","T3"},{"state","idle"},{"updated",NowMs-n*1000}});
                                board=new Dictionary<string,object>{{"sessions",archiveSet}};
                                motionPreference=false;SetExpanded(false);
                                var resting=BuildDemoSnapshot();resting["active"]=null;resting["active_jobs"]=new object[]{};
                                Receive(resting);feedback="";
                                verifyMask=delegate(double initial){
                                    _win.UpdateLayout();
                                    if(shell.PageMask==null || Math.Abs(shell.PageHeight-initial)>1 ||
                                       !shell.PageMask.Rect.Contains(AvatarOnFrame()) ||
                                       Math.Abs(bottomTabs?shell.PageMask.Rect.Bottom-shell.ActualHeight:shell.PageMask.Rect.Top)>1)
                                        throw new Exception("page reveal exposed its destination before the first frame");
                                };
                                startTabs=delegate(bool atBottom){
                                    bottomTabs=atBottom;
                                    motionPreference=false;SetExpanded(false);
                                    var monitor=WorkArea();
                                    _customX=monitor.Right-35;_customY=atBottom?monitor.Bottom-62:monitor.Top+32;
                                    PositionWindow();OpenCompact();_win.UpdateLayout();
                                    idleHeight=shell.ActualHeight;
                                    pivot=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                    click(allTab);_win.UpdateLayout();
                                    historyHeight=shell.ActualHeight;
                                    if(opensUp!=atBottom || historyHeight<idleHeight+20 || shell.PageMask!=null)
                                        throw new Exception("wrong direction, fixed height or disabled-motion leak");
                                    var historyBorder=(Border)sessionScroll.Template.FindName("SessionFrame",sessionScroll);
                                    var before=historyBorder.TranslatePoint(new Point(),shell);
                                    foreach(var candidate in archiveSet)hidden.Add(Identity(candidate));
                                    DrawCards(true);click(hiddenTab);_win.UpdateLayout();
                                    checkArchiveChrome(archiveRows);
                                    var hiddenBorder=(Border)sessionScroll.Template.FindName("SessionFrame",sessionScroll);
                                    if(hiddenBorder.BorderThickness.Top!=1 || hiddenBorder.BorderBrush==null ||
                                       hiddenBorder.Margin.Top!=8 || hiddenBorder.Padding.Top!=7 || hiddenBorder.Padding.Bottom!=7 ||
                                       Math.Abs(shell.ActualHeight-historyHeight)>1 || (hiddenBorder.TranslatePoint(new Point(),shell)-before).Length>1 ||
                                       archiveRows.Children.Count!=59 || !cards.IsAncestorOf(archiveRows))
                                        throw new Exception("hidden tab lost its history viewport or padding");
                                    sessionScroll.ScrollToEnd();_win.UpdateLayout();
                                    if(((Border)archiveRows.Children[58]).Child==null || (hiddenBorder.TranslatePoint(new Point(),shell)-before).Length>1)
                                        throw new Exception("hidden sessions shifted the frame or left blank slots");
                                    hidden.Clear();click(allTab);_win.UpdateLayout();
                                    _showSettings=true;Build();_win.UpdateLayout();
                                    var cardTop=((Border)body.Children[0]).TranslatePoint(new Point(),shell).Y;
                                    var lastAction=(Border)body.Children[3];
                                    var cardEnd=lastAction.TranslatePoint(new Point(0,lastAction.ActualHeight),shell).Y;
                                    var headerTop=headerRow.TranslatePoint(new Point(),shell).Y;
                                    if(panelScroll.ScrollableHeight<1 && (atBottom?(cardTop<14 || headerTop-cardEnd<6)
                                        :(cardTop-headerTop-headerRow.ActualHeight<6 || shell.ActualHeight-cardEnd<13)))
                                        throw new Exception("settings cards flush against outer frame or pinned header");
                                    click(settingsBack(T("К истории","History")));_win.UpdateLayout();
                                    click(newsTab);_win.UpdateLayout();
                                    if(shell.PageMask!=null || Math.Abs(shell.ActualHeight-idleHeight)>1)
                                        throw new Exception("disabled-motion idle height changed");
                                    motionPreference=true;drift=0;reversedTabs=false;pageFrames.Clear();
                                    click(allTab);verifyMask(idleHeight);
                                };
                                sampleFrames=delegate{
                                    if(shell.PageMask==null || stage<15 || stage>17)return;
                                    var centerNow=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                    drift=Math.Max(drift,(centerNow-pivot).Length);
                                    var h=shell.PageHeight;
                                    if(h<=idleHeight+1 || h>=historyHeight-1)return;
                                    pageFrames.Add(h);
                                    if(stage==17 && !reversedTabs && h>idleHeight+5){
                                        reversedTabs=true;
                                        click(newsTab);_win.UpdateLayout();
                                        if(Math.Abs(shell.PageHeight-h)>1)drift=100;
                                    }
                                };
                                CompositionTarget.Rendering+=sampleFrames;
                                startTabs(false);
                                break;
                            case 16:
                            case 17:
                            case 18:
                                if(shell.PageMask!=null && ++waits<12){stage--;return;}
                                _win.UpdateLayout();
                                var finishedAt=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                if(shell.PageMask!=null || shell.Child.Clip!=null || pageFrames.Count==0 ||
                                   drift>1.5 || (finishedAt-pivot).Length>1.5 ||
                                   Math.Abs(shell.ActualHeight-(stage==16?historyHeight:idleHeight))>1)
                                    throw new Exception("tab geometry, frames, pivot or end height: "+pageFrames.Count+" / "+drift+" / "+shell.ActualHeight);
                                for(int n=1;n<pageFrames.Count;n++){
                                    if(stage==16 && pageFrames[n]<pageFrames[n-1] || stage==17 && pageFrames[n]>pageFrames[n-1])
                                        throw new Exception("page bounced mid-transition");
                                }
                                pageFrames.Clear();waits=0;
                                if(stage==16){click(newsTab);verifyMask(historyHeight);break;}
                                if(stage==17){click(allTab);verifyMask(idleHeight);break;}
                                if(!reversedTabs || page!=1)throw new Exception("interrupted tab switch did not return home");
                                if(!bottomTabs){stage=15;startTabs(true);break;}
                                CompositionTarget.Rendering-=sampleFrames;
                                // A long history first exercised from the bottom edge. Search
                                // must not rebuild the viewport, animate a whole new popup,
                                // move the editor while typing or eagerly mount every row.
                                motionPreference=false;click(allTab);_win.UpdateLayout();
                                searchViewport=sessionScroll;searchArchive=archiveRows;
                                motionPreference=true;PositionWindow();
                                // A stale layered bitmap can be presented at the new HWND
                                // origin even with a perfectly smooth managed animation.
                                onNavigationSize=delegate(IntPtr h,int m,IntPtr w,IntPtr l,ref bool handled){
                                    if(m==0x0047){
                                        var eventBounds=(WindowPosition)Marshal.PtrToStructure(l,typeof(WindowPosition));
                                        if((eventBounds.flags&1)==0)navigationResizes++;
                                    }
                                    return IntPtr.Zero;
                                };
                                HwndSource.FromHwnd(new WindowInteropHelper(_win).Handle).AddHook(onNavigationSize);
                                sampleFrames=delegate{
                                    if(shell.PageMask==null)return;
                                    // During WM_WINDOWPOSCHANGED, Window.Top/Left still
                                    // expose the old origin. Use real screen coordinates.
                                    var inverse=ToDevice(_win);inverse.Invert();
                                    var currentPin=inverse.Transform(headerAvatar.PointToScreen(new Point(
                                        headerAvatar.ActualWidth/2,headerAvatar.ActualHeight/2)));
                                    drift=Math.Max(drift,(currentPin-pivot).Length);
                                    if(search!=null && editorPin>0){
                                        var y=inverse.Transform(search.PointToScreen(new Point())).Y;
                                        drift=Math.Max(drift,Math.Abs(y-editorPin));
                                    }
                                    pageFrames.Add(shell.PageHeight);
                                };
                                CompositionTarget.Rendering+=sampleFrames;
                                fromHeight=shell.PageHeight;SearchMode();verifyMask(fromHeight);
                                break;
                            case 19: case 20: case 21: case 22: case 23: case 24:
                                if(shell.PageMask!=null && ++waits<12){stage--;return;}
                                _win.UpdateLayout();
                                double targetHeight=shell.ActualHeight;
                                bool movedSmoothly=false;
                                double previousSample=fromHeight;
                                foreach(double value in pageFrames){
                                    if(targetHeight>fromHeight?value<previousSample-1:value>previousSample+1)
                                        throw new Exception("navigation bounced in stage "+stage);
                                    if(value>Math.Min(fromHeight,targetHeight)+1 && value<Math.Max(fromHeight,targetHeight)-1)
                                        movedSmoothly=true;
                                    previousSample=value;
                                }
                                if(shell.PageMask!=null || shell.Child.Clip!=null || drift>1.5 ||
                                   Math.Abs(targetHeight-fromHeight)>4 && !movedSmoothly)
                                    throw new Exception("search/settings jumped: "+stage+" frames="+pageFrames.Count+" drift="+drift);
                                if(stage<=22 && sessionScroll!=searchViewport)
                                    throw new Exception("search replaced the session viewport");
                                if((stage==19 || stage==21) && (archiveRows!=searchArchive ||
                                    !cards.IsAncestorOf(archiveRows) || ((Border)archiveRows.Children[58]).Child!=null))
                                    throw new Exception("search mounted an offscreen row or lost the original archive");
                                pageFrames.Clear();waits=0;fromHeight=targetHeight;
                                if(stage==19){
                                    editorPin=search.TranslatePoint(new Point(),_win).Y+_win.Top;
                                    search.Text="Task 58";verifyMask(fromHeight);break;
                                }
                                if(stage==20){
                                    if(firstHit==null || TitleOf(firstHit)!="Task 58")throw new Exception("narrowed search result lost");
                                    search.Clear();verifyMask(fromHeight);break;
                                }
                                if(stage==21){editorPin=0;GoBack();verifyMask(fromHeight);break;}
                                if(stage==22){_showSettings=true;Build();verifyMask(fromHeight);break;}
                                if(stage==23){click(settingsBack(T("К истории","History")));verifyMask(fromHeight);break;}
                                HwndSource.FromHwnd(new WindowInteropHelper(_win).Handle).RemoveHook(onNavigationSize);
                                if(navigationResizes!=0)throw new Exception("layered HWND resized while navigating: "+navigationResizes);
                                if(!IsHome || page!=0 || searching || Math.Abs(targetHeight-historyHeight)>1)
                                    throw new Exception("back from settings did not restore history");
                                CompositionTarget.Rendering-=sampleFrames;
                                timer.Stop();
                                var exitInvoked=false;
                                _win.Closed+=delegate { exitInvoked=true; };
                                _showSettings=true;Build();
                                var closingAction=settingAction("relay-close-widget");
                                if(closingAction==null)throw new Exception("settings close action missing");
                                if(_lang=="ru")click(closingAction);
                                else ((MenuItem)AvatarButton(true).ContextMenu.Items[0]).RaiseEvent(new RoutedEventArgs(MenuItem.ClickEvent));
                                if(!exitInvoked)throw new Exception("close action did not close the widget");
                                File.WriteAllText(_capturePath,"PASS");
                                break;
                        }
                    } catch(Exception ex) {
                        timer.Stop();File.WriteAllText(_capturePath,stage+" "+ex.ToString());CloseWidget();
                    }
                };
"""


READ_ONLY_UPDATE_PROBE = r"""
                timer.Tick+=delegate{
                    timer.Stop();
                    try {
                        var items=GetList(board,"sessions");
                        Action<Button> click=delegate(Button b){b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));};
                Func<DependencyObject,string,FrameworkElement> widgetPart=delegate(DependencyObject parent,string id){
                    var pending=new Queue<DependencyObject>();
                    pending.Enqueue(parent);
                    while(pending.Count!=0){
                        var v=pending.Dequeue();
                        var action=v as FrameworkElement;
                        if(action!=null && AutomationProperties.GetAutomationId(action)==id)return action;
                        foreach(object child in LogicalTreeHelper.GetChildren(v))
                            if(child is DependencyObject)pending.Enqueue((DependencyObject)child);
                    }
                    return null;
                };
                        _hasCustomPos=true;_customX=300;_customY=18;expandedAnchor=null;
                        testWorkArea=new Rect(0,0,344,490);
                        motionPreference=false;Build();_win.UpdateLayout();
                                // Use only selected-chat metadata from the read response.
                                {
                                    var target=new Dictionary<string,object>(items[3]);
                                    target["id"]="ses_context_test";target["state"]="done";target["updated"]=NowMs;
                                    var openContext=new Dictionary<string,object>{{"source","OpenCode"},{"used",6425},{"limit",128000}};
                                    var firstUsage=new Dictionary<string,object>{{"prompt_tokens",110},{"completion_tokens",13},{"total_tokens",123}};
                                    var secondUsage=new Dictionary<string,object>{{"prompt_tokens",218},{"completion_tokens",3},{"total_tokens",221}};
                                    var responsePackets=new List<Dictionary<string,object>>{
                                        new Dictionary<string,object>{{"role","user"},{"text","Question"},{"usage",firstUsage}},
                                        new Dictionary<string,object>{{"role","assistant"},{"text","Unmeasured chunk"}},
                                        new Dictionary<string,object>{{"role","assistant"},{"text","First exact"},{"usage",firstUsage}},
                                        new Dictionary<string,object>{{"role","assistant"},{"text","Second exact"},{"usage",secondUsage}},
                                        new Dictionary<string,object>{{"role","assistant"},{"reasoning","Late note"}},
                                        new Dictionary<string,object>{{"role","user"},{"text","Another question"}},
                                        new Dictionary<string,object>{{"role","assistant"},{"text","No counts"}}};
                                    testRead=new Dictionary<string,object>{{"messages",responsePackets},{"context",openContext}};
                                    Inspect(target);
                                    var strip=contextStrip;
                                    var metricPanel=widgetPart(body,"relay-chat-context");
                                    if(strip==null || strip.Percent.Text!="5%" || strip.Track.Visibility!=Visibility.Visible ||
                                        !strip.Amount.Text.Contains(TokenCount(6425)+" / "+TokenCount(128000)) ||
                                        metricPanel==null || metricPanel.IsHitTestVisible)
                                        throw new Exception("missing passive OpenCode context");
                                    if(answerHeaders.Count!=4 || answerHeaders[0].Stats.Visibility!=Visibility.Collapsed ||
                                        answerHeaders[1].Stats.Text!="· "+TokenCount(123)+T(" ток."," tokens") ||
                                        answerHeaders[2].Stats.Text!="· "+TokenCount(221)+T(" ток."," tokens") ||
                                        answerHeaders[2].NativeReasoning==null || answerHeaders[2].NativeReasoning.IsExpanded ||
                                        answerHeaders[3].Stats.Visibility!=Visibility.Collapsed ||
                                        AutomationProperties.GetHelpText(answerHeaders[1].Stats).Contains(TokenCount(6425)))
                                        throw new Exception("per-response totals are missing, combined or synthesized");
                                    var usageSnapshot=BuildDemoSnapshot();
                                    usageSnapshot["active_jobs"]=new object[0];
                                    usageSnapshot["history"]=new[]{new Dictionary<string,object>{{"id","stats-provenance"},
                                        {"origin_session",GetStr(target,"id","")},{"origin_harness","OpenCode"},{"kind","answer"},
                                        {"duration_sec",42},{"prompt_full","Question"},{"output_full","Second exact"},
                                        {"usage",new Dictionary<string,object>{{"prompt_tokens",900},{"completion_tokens",10},{"total_tokens",910}}}}};
                                    chatOrigins.Add(GetStr(target,"id",""));Receive(usageSnapshot);
                                    if(answerHeaders[0].Stats.Visibility!=Visibility.Collapsed ||
                                        answerHeaders[1].Stats.Text!="· "+TokenCount(123)+T(" ток."," tokens") ||
                                        answerHeaders[2].Stats.Text!="· "+T("42 с","42 s")+" · "+TokenCount(221)+T(" ток."," tokens"))
                                        throw new Exception("Relay fallback leaked across answers or double counted native usage");
                                    Action measureContext=delegate{
                                        _win.UpdateLayout();
                                        foreach(var value in new TextBlock[]{contextStrip.Amount,contextStrip.Percent}){
                                            if(value.Text=="")continue;
                                            Point pt=value.TranslatePoint(new Point(),body);
                                            if(pt.X< -1 || pt.X+value.ActualWidth>body.ActualWidth+1 ||
                                               value.ActualWidth<=0 || value.ActualHeight<=0)throw new Exception("context clipped");
                                            var sample=new TextBlock{Text=value.Text,FontFamily=value.FontFamily,
                                                FontWeight=value.FontWeight,FontSize=value.FontSize};
                                            sample.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
                                            if(sample.DesiredSize.Width>value.ActualWidth+1)
                                                throw new Exception("context text clipped: "+sample.Text+" at "+value.ActualWidth);
                                        }
                                        if(panelScroll.ScrollableWidth>1 || panelScroll.ScrollableHeight>1)
                                            throw new Exception("extra transcript scrollbar for context");
                                    };
                                    measureContext();
                                    double chatTop=chat.TranslatePoint(new Point(),body).Y;
                                    var latestBlock=chat.Document.Blocks.LastBlock;
                                    foreach(object badLimit in new object[]{null,false,0,-1,"128000",1.5,2147483648L}){
                                        openContext["limit"]=badLimit;ReadMessages();
                                        if(strip.Percent.Text!="" || strip.Track.Visibility==Visibility.Visible ||
                                            !strip.Amount.Text.Contains(TokenCount(6425)))
                                            throw new Exception("made up limit or lost valid used count");
                                    }
                                    openContext["limit"]=128000;openContext["used"]=null;ReadMessages();
                                    if(strip.Percent.Text!="" || !strip.Amount.Text.Contains(TokenCount(128000)) ||
                                        !strip.Amount.Text.StartsWith(T("Лимит:", "Limit:")))
                                        throw new Exception("missing usage must not become zero");
                                    foreach(var count in new[]{0,1,127999,128001,160000}){
                                        openContext["used"]=count;ReadMessages();
                                        string expectedPct=count==0?"0%":count==1?"<1%":count==127999?">99%":count==128001?">100%":"125%";
                                        if(strip.Percent.Text!=expectedPct || strip.Track.Visibility!=Visibility.Visible)
                                            throw new Exception("invalid truthful percentage "+count);
                                    }
                                    if(chat.Document.Blocks.LastBlock!=latestBlock || Math.Abs(chatTop-chat.TranslatePoint(new Point(),body).Y)>.5 ||
                                        answerHeaders[2].Stats.Text!=("· "+T("42 с","42 s")+" · "+TokenCount(221)+T(" ток."," tokens")))
                                        throw new Exception("context-only refresh rebuilt, moved or rewrote transcript");
                                    UpdateChatContext(items[2],testRead);
                                    var staleTarget=new Dictionary<string,object>(target);
                                    staleTarget["updated"]=Stamp(target)-1;
                                    UpdateChatContext(staleTarget,testRead);
                                    if(strip.Percent.Text!="125%")throw new Exception("stale or different chat changed the context");
                                    testRead["error"]="unavailable";ReadMessages();testRead.Remove("error");
                                    if(strip.Percent.Text!="" || strip.Amount.Text!=T("Нет данных","Unavailable"))
                                        throw new Exception("read failure leaked an old measurement");
                                    testRead["context"]=new Dictionary<string,object>{{"source","T3/OpenCode"},{"used",13547},{"limit",128000}};
                                    Inspect(items[2]);measureContext();
                                    if(contextStrip.Percent.Text!="11%" || !contextStrip.Amount.Text.Contains(TokenCount(13547)))
                                        throw new Exception("T3 exact context missing");
                                    testRead["context"]=openContext;ReadMessages();
                                    if(contextStrip.Percent.Text!="" || contextStrip.Amount.Text!=T("Нет данных","Unavailable"))
                                        throw new Exception("used a foreign harness's meter");
                                    foreach(object bogus in new object[]{false,1.25,"123",-1,124}){
                                        var badUsage=new Dictionary<string,object>(firstUsage);badUsage["total_tokens"]=bogus;
                                        if(ResponseUsage(new Dictionary<string,object>{{"usage",badUsage}})!=null)
                                            throw new Exception("fabricated per-response measurement");
                                    }
                                    testRead=null;Receive(BuildDemoSnapshot());
                                }
                                // Exercise the real notice, Settings and state transitions,
                                // replacing only process launch/restart in the isolated copy.
                                Home();_win.UpdateLayout();
                                testUpdates=true;supportsUpdates=true;autoUpdate=false;updateResult=-1;availableTag="";
                                lastNotified="";authenticatedRelease="";
                                var requestsMade=new List<string>();var dialogs=new List<bool>();string restartedTag="";
                                testLaunchExact=delegate(string tag,bool dialog){requestsMade.Add(tag);dialogs.Add(dialog);};
                                testRestartRelease=delegate(string tag){restartedTag=tag;};
                                const string offer1="v0.1.0-beta.71",offer2="v0.1.0-beta.72",offer3="v0.1.0-beta.73";
                                motionPreference=false;Build();_win.UpdateLayout();
                                _win.Dispatcher.Invoke(DispatcherPriority.Loaded,new Action(delegate{}));
                                UpdateFinished(6,offer1,true,true);
                                if(releaseNotice==null || !releaseNotice.IsOpen ||
                                   widgetPart(releaseNotice.Child,"relay-update-install")!=noticeInstall ||
                                   widgetPart(releaseNotice.Child,"relay-update-later")!=noticeLater ||
                                   noticeInstall.Visibility!=Visibility.Visible ||
                                   !AutomationProperties.GetHelpText(noticeInstall).EndsWith(offer1))
                                    throw new Exception("signed release didn't expose exact Install / Later: "+(releaseNotice!=null)+
                                        " / "+ExactOffer(offer1)+" / loaded "+(headerAvatar!=null && headerAvatar.IsLoaded)+
                                        " / state "+_win.IsVisible+" : "+moving+" : "+folding+" : "+(shell.Clip!=null));
                                var staleClick=noticeInstall;
                                click(noticeLater);RetryExactRelease();
                                if(acceptedRelease!="" || exactRetry!=0 || requestsMade.Count!=0 || releaseNotice!=null ||
                                   !notifyUpdates || autoUpdate)
                                    throw new Exception("Later wrote an update or changed the auto option");
                                UpdateFinished(6,offer2,true,true);click(staleClick);
                                if(requestsMade.Count!=0 || ExactOffer(offer1) || releaseNotice==null)
                                    throw new Exception("stale notice installed another version");
                                click(noticeInstall);click(noticeInstall);
                                if(!installingExact || acceptedRelease!=offer2 || requestsMade.Count!=1 || requestsMade[0]!=offer2 ||
                                   restartedTag!="" || noticeLater.Visibility!=Visibility.Collapsed)
                                    throw new Exception("confirmed exact request was not dispatched once: installing "+installingExact+
                                        ", accepted="+acceptedRelease+", auth="+authenticatedRelease+", target="+noticeTag+
                                        ", called "+requestsMade.Count+", later "+noticeLater.Visibility+" resumed "+restartedTag);
                                ExactReleaseFinished(offer2,3,false,false);
                                if(installingExact || acceptedRelease!=offer2 || exactRetry<=watch.ElapsedMilliseconds ||
                                   releaseNotice==null || noticeLater.Visibility!=Visibility.Visible || !ExactOffer(offer2) ||
                                   noticeInstall.Visibility!=Visibility.Visible || !dialogs[0])
                                    throw new Exception("busy case did not expose cancellable waiting and a fresh retry button");
                                exactRetry=1;RetryExactRelease();
                                if(requestsMade.Count!=2 || requestsMade[1]!=offer2 || dialogs[1] || restartedTag!="")
                                    throw new Exception("busy retry did not use the consented version");
                                ExactReleaseFinished(offer2,3,false,false);click(noticeLater);RetryExactRelease();
                                if(acceptedRelease!="" || exactRetry!=0 || requestsMade.Count!=2)
                                    throw new Exception("cancel did not revoke pending consent");
                                UpdateFinished(7,offer3,true,false);
                                if(releaseNotice==null || noticeInstall.Visibility!=Visibility.Collapsed ||
                                   noticeManual.Visibility!=Visibility.Visible || ExactOffer(offer3))
                                    throw new Exception("public tag was treated as a signed manifest");
                                RequestExactRelease(offer3);
                                if(requestsMade.Count!=2)throw new Exception("unverified release dispatched");
                                CloseReleaseNotice();
                                _showSettings=true;Build();_win.UpdateLayout();
                                if(!manualRelease.IsVisible || installRelease.IsVisible)
                                    throw new Exception("Settings omitted manual fallback for unverified release");
                                UpdateFinished(5,offer3,true,true);click(installRelease);
                                if(requestsMade.Count!=3 || requestsMade[2]!=offer3 || restartedTag!="" ||
                                   !HandoffReport(offer3,"{\"handoff\":\""+offer3+"\"}") ||
                                   HandoffReport(offer3,"{\"handoff\":\""+offer2+"\"}") ||
                                   HandoffReport(offer3,"{\"handoff\":\""+offer3+"\",\"installed\":true}") ||
                                   HandoffReport(offer3,"{\"handoff\":\""+offer2+"\",\"handoff\":\""+offer3+"\"}") ||
                                   HandoffReport(offer3,"not JSON"))
                                    throw new Exception("signed wizard dispatch or exact receipt validation failed");
                                ExactReleaseFinished(offer3,7,false,true);
                                if(acceptedRelease!="" || restartedTag!="" || exactRetry!=0 || !manualRelease.IsVisible)
                                    throw new Exception("wizard launch was claimed as installed");
                                UpdateFinished(6,offer3,true,true);click(installRelease);
                                ExactReleaseFinished(offer3,4,false,false);
                                if(restartedTag!="" || acceptedRelease!="" || exactRetry!=0)
                                    throw new Exception("unverified success was claimed as installed");
                                UpdateFinished(6,offer3,true,true);click(installRelease);
                                ExactReleaseFinished(offer3,4,true,false);
                                if(restartedTag!=offer3 || requestsMade.Count!=5 || acceptedRelease!="")
                                    throw new Exception("verified exact install didn't trigger safe reload");
                                CloseReleaseNotice();supportsUpdates=false;checkingUpdate=false;testUpdates=false;
                                updateResult=-1;availableTag=lastNotified=authenticatedRelease=exactStatus="";
                                testLaunchExact=null;testRestartRelease=null;DrawUpdateStatus();
                        File.WriteAllText(_capturePath,"PASS");
                    }catch(Exception ex){File.WriteAllText(_capturePath,ex.ToString());}
                    finally{CloseWidget();}
                };
"""


def run():
    root = Path(__file__).parent
    source = (root / "widget.ps1").read_text(encoding="utf-8-sig")
    assert all(token not in source for token in ('{"op","launch"}', "void Composer(", "void StartNew(", 'Icon("layout"', "One or two columns"))
    # Only explicit release alerts may instantiate ToolTip, never attach one to a control.
    assert not re.search(r"\bToolTip\s*=|ToolTipService\.SetToolTip\(", source)
    assert source.count("new ToolTip{") == 1 and "updateTip=new ToolTip{" in source
    assert "NativeMethods.RegisterHotKey(hwnd,1,NativeMethods.MOD_CONTROL | NativeMethods.MOD_SHIFT,NativeMethods.VK_M)" in source
    assert 'T("Скрыть в трей","Hide in tray"),"Ctrl + Shift + M"' in source
    # PerformClick on the isolated tray should restore only its test window,
    # never foreground it over the user's active application.
    source = source.replace("_win.Activate();", "_win.InvalidateVisual();")
    # Simulated work areas affect the temporary demo only, never the desktop settings.
    source = source.replace("private Rect WorkArea()", "private Rect? testWorkArea; private Rect WorkArea()")
    source = source.replace("var primary=SystemParameters.WorkArea;",
                            "if(testWorkArea.HasValue)return testWorkArea.Value;var primary=SystemParameters.WorkArea;")
    assert all(mark not in source for mark in ('{"op","compact"}', "compact_revision", "can_compact", "/compact",
                                                "CompactChat(", "relay-context-compact", "compactReceipts"))
    main_source = source
    source = source.replace("private ContextStrip contextStrip;", """
        private Dictionary<string,object> testRead;
        private ContextStrip contextStrip;""")
    source = source.replace("                UpdateChatContext(s,result);", """
                if(testRead!=null)result=testRead;
                UpdateChatContext(s,result);""")
    # Route the explicit dispatch/reload to the local probe. Legacy background
    # auto-update and check traffic stay disabled; no actual install process.
    source = source.replace("private long exactRetry;", """
        private bool testUpdates;
        private Action<string,bool> testLaunchExact;
        private Action<string> testRestartRelease;
        private long exactRetry;""")
    source = source.replace("get{return !_demoMode && String.IsNullOrEmpty(_capturePath) && !_closing;}",
                            "get{return testUpdates || (!_demoMode && String.IsNullOrEmpty(_capturePath) && !_closing);}")
    source = source.replace('if(!LiveUpdates || checkingUpdate || installingExact || acceptedRelease!="")return;',
                            'if(testUpdates || !LiveUpdates || checkingUpdate || installingExact || acceptedRelease!="")return;')
    source = source.replace("installingExact=true;wizardOpen=false;exactRetry=0;DrawUpdateStatus();",
                            "installingExact=true;wizardOpen=false;exactRetry=0;DrawUpdateStatus();\n"
                            "            if(testUpdates){testLaunchExact(tag,allowDialog);return;}")
    source = source.replace("private void RestartAfterRelease(string latest)\n        {",
                            "private void RestartAfterRelease(string latest)\n        {\n"
                            "            if(testUpdates){testRestartRelease(latest);return;}")
    with tempfile.TemporaryDirectory() as folder:
        shutil.copyfile(root / "widget-icons.json", Path(folder, "widget-icons.json"))
        for name, baseline, probe in (("layout", main_source, PROBE),
                                      ("read-update", source, READ_ONLY_UPDATE_PROBE)):
            start = baseline.index("timer.Tick+=delegate { timer.Stop(); CaptureWindowPng")
            end = baseline.index("timer.Start();", start)
            script = Path(folder, name + "-probe.ps1")
            script.write_text(baseline[:start] + probe + baseline[end:], encoding="utf-8-sig")
            for lang in ("ru", "en"):
                result = Path(folder, name + "-" + lang + ".txt")
                completed = subprocess.run([
                    "powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass",
                    "-File", str(script), "-Demo", "-Expanded", "-Lang", lang,
                    "-Root", folder, "-CapturePath", str(result)
                ], capture_output=True, timeout=50, creationflags=subprocess.CREATE_NO_WINDOW)
                assert completed.returncode == 0, (completed.stderr or completed.stdout).decode("cp866", errors="replace")
                assert result.is_file(), "No UI test result"
                status = result.read_text(encoding="utf-8-sig")
                assert status == "PASS", f"{name} {lang}: {status}"
                assert not Path(folder, "widget-prefs.json").exists(), "Demo changed preferences"
                print("PASS", lang, name)



if __name__ == "__main__":
    if os.name == "nt":
        run()
    else:
        print("SKIP WPF test requires Windows")

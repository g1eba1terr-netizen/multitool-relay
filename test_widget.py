"""Offline Windows regression test. Instrument a temporary copy of the demo only."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

# Exercise the real WPF dispatcher, layout, button handlers and scroll events.
# No desktop screenshots, personal sessions, HTTP requests or model calls.
PROBE = r"""
                int stage=0, waits=0;
                double height=0,offset=0;
                Action<Button> click=delegate(Button b){b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));};
                timer.Interval=TimeSpan.FromMilliseconds(350);
                timer.Tick+=delegate {
                    try {
                        var items=GetList(board,"sessions");
                        var live=GetDict(snap,"live");
                        switch(++stage) {
                            case 1:
                                if(!_demoMode || !IsHome || page!=1)throw new Exception("opening must land on session home");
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
                                if(!AutomationProperties.GetName(quotaBadge).Contains("76%") || quotaRows.Children.Count!=3)
                                    throw new Exception("quota ring or detail rows");
                                if(NativeQuotaId("GigaChat 4 MoA")!="" ||
                                   !(quotaRows.Children[1] is DockPanel) ||
                                   !(((DockPanel)quotaRows.Children[1]).Children[1] is TextBlock) || ((TextBlock)((DockPanel)quotaRows.Children[1]).Children[1]).Text!="DeepSeek V4.1 Flash")
                                    throw new Exception("unsupported model or incorrect order");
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
                                if(!AutomationProperties.GetName(quotaBadge).Contains("73%") || quotaRows.Children.Count!=3)
                                    throw new Exception("live quota did not update or a timestamp row is visible");
                                limits["observed_ms"]=NowMs-5000;DrawQuotas(null);
                                if(AutomationProperties.GetName(quotaBadge).Contains("73%") || quotaRows.Children.Count!=2)
                                    throw new Exception("old quota shown as live");
                                windowQuotas=null;DrawQuotas(null);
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
                                if(queueCount.Text!="2" || !AutomationProperties.GetName(queueCount).EndsWith("2") || queueBadge.ToolTip==null)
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
                                if(_isExpanded || shell.Clip!=null)throw new Exception("collapse should be immediate");
                                break;
                            case 2:
                                if(_isExpanded && ++waits<10){stage--;return;}
                                if(_isExpanded || miniAvatar==null || miniAvatar.Tag.ToString()!="avatar/expand" || mini.Children.Count!=3)
                                    throw new Exception("compact review target");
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
                                _customY=screen.Bottom-55;PositionWindow();
                                var bottomAnchor=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                OpenCompact();_win.UpdateLayout();
                                var bottomExpanded=AvatarLocal()+new Vector(_win.Left,_win.Top);
                                if(!opensUp || (bottomExpanded-bottomAnchor).Length>2.5)
                                    throw new Exception("bottom edge moved avatar: "+bottomAnchor+" -> "+bottomExpanded);
                                SetExpanded(false);_customY=screen.Top+32;PositionWindow();OpenCompact();
                                Home();Inspect(items[0]);
                                if(!AtDetail || focused!=items[0] || detail==null || String.IsNullOrEmpty(AutomationProperties.GetName(detail)) || !detail.IsReadOnly || detail.Text=="")
                                    throw new Exception("permission preview");
                                Decide("once");
                                Decide("reject");
                                if(acting || mutation!=0 || !AtDetail)throw new Exception("demo submitted decision");
                                break;
                            case 3:
                                if(shell.Clip!=null && ++waits<15){stage--;return;}
                                if(shell.Clip!=null)throw new Exception("reveal did not finish");
                                Home();Inspect(items[2]);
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
                                bool hasThinking=false;
                                foreach(var block in chat.Document.Blocks){
                                    var paragraph=block as Paragraph;
                                    if(paragraph==null)continue;
                                    foreach(var inline in paragraph.Inlines){
                                        var container=inline as InlineUIContainer;
                                        var fold=container==null?null:container.Child as Expander;
                                        if(fold!=null && fold.Content is TextBlock && ((TextBlock)fold.Content).Text==
                                           T("Проверяю структуру ответа.","Checking the response structure."))hasThinking=true;
                                    }
                                }
                                if(!hasThinking)throw new Exception("thinking is missing from chat");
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
                                if(chat.Document.Blocks.LastBlock!=second.Block || second.Prompt.Visibility!=Visibility.Visible)
                                    throw new Exception("ambiguous duplicate prompt must not attach to an arbitrary turn");
                                isolated["history"]=new object[]{savedA,new Dictionary<string,object>(savedA),savedB};
                                Receive(isolated);
                                if(answerHeaders[0].Stats.Visibility!=Visibility.Collapsed)
                                    throw new Exception("ambiguous telemetry must not be attributed");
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
                                   sessionScroll.ActualHeight>160)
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
                                click(newsTab);
                                _showSettings=true;Build();OpenRelayJournal(true);
                                if(!streamView || !reader.IsReadOnly || !journalFromSettings)throw new Exception("fallback journal inaccessible");
                                GoBack();
                                if(!_showSettings || streamView)throw new Exception("journal did not return to settings");
                                OpenRelayJournal(false);Receive(BuildDemoSnapshot());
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
                                click(tabLive);click(stop);click(tabHistory);click((Button)feed.Children[0]);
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
                                SetupTray();
                                if(!ReferenceEquals(tray,_trayIcon))throw new Exception("tray setup registered a second icon");
                                _win.Hide();UpdateTrayVisibility();
                                if(!tray.Visible)throw new Exception("hidden widget could not be restored from tray");
                                _win.Show();UpdateTrayVisibility();
                                if(tray.Visible)throw new Exception("showing widget left a tray icon");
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
                                SetExpanded(true);ShowMainScreen();Inspect(items[2]);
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
                                testWorkArea=new Rect(0,0,344,490);Inspect(items[0]);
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
                                    testWorkArea=new Rect(0,0,1100,720);_customX=1060;expandedAnchor=null;Inspect(items[0]);
                                    break;
                                }
                                if(Math.Abs(shell.ActualWidth-404)>1 || Math.Abs(denyDecision.ActualWidth-130)>1 ||
                                   Math.Abs(allowDecision.ActualWidth-205)>1)
                                    throw new Exception("standard approval dimensions changed");
                                timer.Stop();File.WriteAllText(_capturePath,"PASS");CloseWidget();
                                break;
                        }
                    } catch(Exception ex) {
                        timer.Stop();File.WriteAllText(_capturePath,stage+" "+ex.ToString());CloseWidget();
                    }
                };
"""


def run():
    root = Path(__file__).parent
    source = (root / "widget.ps1").read_text(encoding="utf-8-sig")
    assert all(token not in source for token in ('{"op","launch"}', "void Composer(", "void StartNew(", 'Icon("layout"', "One or two columns"))
    # Simulated work areas affect the temporary demo only, never the desktop settings.
    source = source.replace("private Rect WorkArea()", "private Rect? testWorkArea; private Rect WorkArea()")
    source = source.replace("var primary=SystemParameters.WorkArea;",
                            "if(testWorkArea.HasValue)return testWorkArea.Value;var primary=SystemParameters.WorkArea;")
    start = source.index("timer.Tick+=delegate { timer.Stop(); CaptureWindowPng")
    end = source.index("timer.Start();", start)
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder, "ui-probe.ps1")
        script.write_text(source[:start] + PROBE + source[end:], encoding="utf-8-sig")
        shutil.copyfile(root / "widget-icons.json", Path(folder, "widget-icons.json"))
        for lang in ("ru", "en"):
            result = Path(folder, lang + ".txt")
            subprocess.run([
                "powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass",
                "-File", str(script), "-Demo", "-Expanded", "-Lang", lang,
                "-Root", folder, "-CapturePath", str(result)
            ], check=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
            assert result.is_file(), "No UI test result"
            status = result.read_text(encoding="utf-8-sig")
            assert status == "PASS", status
            assert not Path(folder, "widget-prefs.json").exists(), "Demo changed preferences"
            print("PASS", lang, "WPF icons, transitions, decisions, filters, sessions, reader and history")


if __name__ == "__main__":
    if os.name == "nt":
        run()
    else:
        print("SKIP WPF test requires Windows")

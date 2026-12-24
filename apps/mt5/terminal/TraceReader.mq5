#property service
#property version "23.20"
#property description "TRACE | Demo & Real monitor | XAUUSD on Exness Demo USD | read-only"
#include "TraceCommon.mqh"

input string InpSymbol="XAUUSD";
int rsi=INVALID_HANDLE,ema=INVALID_HANDLE,atr=INVALID_HANDLE;
string who="",asset="";
long last_tick=0,pending_page=0,last_request=0;
datetime last_minute=0,history_from=0;

void ReleaseHandles()
{
   if(rsi!=INVALID_HANDLE) IndicatorRelease(rsi);
   if(ema!=INVALID_HANDLE) IndicatorRelease(ema);
   if(atr!=INVALID_HANDLE) IndicatorRelease(atr);
   rsi=ema=atr=INVALID_HANDLE;
   last_tick=0; pending_page=0; last_request=0; last_minute=0; history_from=0; who=""; asset="";
}
bool SameSource()
{
   return TerminalInfoInteger(TERMINAL_CONNECTED) && DemoAccount() && who!="" && Fingerprint()==who;
}

void Status(string status)
{
   int f=BeginFrame("status");
   if(f==INVALID_HANDLE) return;
   if(status=="ready"){
      if(!SameSource()){ FileClose(f); return; }
      FileWrite(f,"status",TRACE_VERSION,(long)TimeGMT(),status,who);
   } else if(status=="monitor" || status=="symbol" || status=="indicators" || status=="quote"){
      // No market data or order channel for logins outside the Demo feed.
      string id=Fingerprint(),server=AccountInfoString(ACCOUNT_SERVER),currency=AccountInfoString(ACCOUNT_CURRENCY);
      long mode=AccountInfoInteger(ACCOUNT_TRADE_MODE);
      int positions=PositionsTotal(),orders=OrdersTotal();
      if(!TerminalInfoInteger(TERMINAL_CONNECTED) || id=="" || AccountInfoInteger(ACCOUNT_LOGIN)<=0 ||
         (mode!=ACCOUNT_TRADE_MODE_REAL && mode!=ACCOUNT_TRADE_MODE_DEMO) ||
         id!=Fingerprint() || mode!=AccountInfoInteger(ACCOUNT_TRADE_MODE) ||
         server!=AccountInfoString(ACCOUNT_SERVER) || currency!=AccountInfoString(ACCOUNT_CURRENCY))
         FileWrite(f,"status",TRACE_VERSION,(long)TimeGMT(),"identity");
      else
         FileWrite(f,"status",TRACE_VERSION,(long)TimeGMT(),status,
                   mode==ACCOUNT_TRADE_MODE_REAL ? "real":"demo",id,server,currency,positions,orders);
   } else FileWrite(f,"status",TRACE_VERSION,(long)TimeGMT(),status);
   CommitFrame(f,"status",0);
}

bool Connect()
{
   if(!TerminalInfoInteger(TERMINAL_CONNECTED)) { Status("offline"); return false; }
   if(!DemoAccount()){ Status("monitor"); return false; }
   if(!SameSource()){
      ReleaseHandles();
      who=Fingerprint();
      if(who==""){ Status("identity"); return false; }
      asset=InpSymbol;
      if(!IsTraceGold(asset) || !SymbolInfoInteger(asset,SYMBOL_SELECT)){
         asset="";
         for(int i=0;i<SymbolsTotal(true);i++){
            string s=SymbolName(i,true);
            if(!IsTraceGold(s)) continue;
            if(asset!=""){ asset=""; break; }
            asset=s;
         }
      }
      if(asset==""){ Status("symbol"); ReleaseHandles(); return false; }
      rsi=iRSI(asset,PERIOD_M1,14,PRICE_CLOSE);
      ema=iMA(asset,PERIOD_M1,20,0,MODE_EMA,PRICE_CLOSE);
      atr=iATR(asset,PERIOD_M1,14);
      if(rsi==INVALID_HANDLE || ema==INVALID_HANDLE || atr==INVALID_HANDLE){
         Status("indicators"); ReleaseHandles(); return false;
      }
   }
   return SameSource();
}

bool Snapshot(MqlTick &tick)
{
   if(!SymbolInfoTick(asset,tick) || tick.bid<=0 || tick.ask<tick.bid){ Status("quote"); return false; }
   int f=BeginFrame("account");
   if(f==INVALID_HANDLE) return false;
   FileWrite(f,"account",TRACE_VERSION,(long)TimeGMT(),(long)TimeTradeServer(),who,
     AccountInfoString(ACCOUNT_SERVER),"demo","USD",asset,Mode(),
     Num(AccountInfoDouble(ACCOUNT_BALANCE),2),Num(AccountInfoDouble(ACCOUNT_EQUITY),2),
     Num(AccountInfoDouble(ACCOUNT_MARGIN_FREE),2),tick.time_msc,Num(tick.bid),Num(tick.ask),
     Num(SymbolInfoDouble(asset,SYMBOL_POINT)),Num(SymbolInfoDouble(asset,SYMBOL_TRADE_TICK_SIZE)),
     Num(SymbolInfoDouble(asset,SYMBOL_TRADE_TICK_VALUE_LOSS)),Num(SymbolInfoDouble(asset,SYMBOL_TRADE_CONTRACT_SIZE)),
     Num(SymbolInfoDouble(asset,SYMBOL_VOLUME_MIN)),Num(SymbolInfoDouble(asset,SYMBOL_VOLUME_STEP)),
     Num(SymbolInfoDouble(asset,SYMBOL_VOLUME_MAX)),SymbolInfoInteger(asset,SYMBOL_TRADE_STOPS_LEVEL),
     SymbolInfoInteger(asset,SYMBOL_TRADE_FREEZE_LEVEL),SymbolInfoInteger(asset,SYMBOL_TRADE_MODE),
     SymbolInfoInteger(asset,SYMBOL_SWAP_MODE),Num(SymbolInfoDouble(asset,SYMBOL_SWAP_LONG)),
     Num(SymbolInfoDouble(asset,SYMBOL_SWAP_SHORT)),AccountInfoInteger(ACCOUNT_LEVERAGE),
     AccountInfoInteger(ACCOUNT_TRADE_ALLOWED),TerminalInfoInteger(TERMINAL_TRADE_ALLOWED),
     AccountInfoInteger(ACCOUNT_TRADE_EXPERT),SymbolInfoInteger(asset,SYMBOL_ORDER_MODE),
     (long)TimeCurrent(),(long)TerminalInfoInteger(TERMINAL_BUILD));
   int n=0,positions=PositionsTotal(),orders=OrdersTotal();
   for(int i=0;i<positions;i++){
      ulong t=PositionGetTicket(i);
      if(t==0) { FileClose(f); return false; }
      FileWrite(f,"position",t,PositionGetInteger(POSITION_IDENTIFIER),
        PositionGetInteger(POSITION_MAGIC)==TRACE_MAGIC ? 1:0,PositionGetString(POSITION_SYMBOL)==asset ? 1:0,
        PositionGetInteger(POSITION_TYPE),Num(PositionGetDouble(POSITION_VOLUME)),
        Num(PositionGetDouble(POSITION_PRICE_OPEN)),Num(PositionGetDouble(POSITION_SL)),
        Num(PositionGetDouble(POSITION_TP)),Num(PositionGetDouble(POSITION_PROFIT),2),
        Num(PositionGetDouble(POSITION_SWAP),2),PositionGetInteger(POSITION_TIME_MSC));
      n++;
   }
   for(int i=0;i<orders;i++){
      ulong t=OrderGetTicket(i);
      if(t==0){ FileClose(f); return false; }
      FileWrite(f,"order",t,OrderGetInteger(ORDER_MAGIC)==TRACE_MAGIC ? 1:0,
        OrderGetString(ORDER_SYMBOL)==asset ? 1:0,OrderGetInteger(ORDER_TYPE),
        Num(OrderGetDouble(ORDER_VOLUME_CURRENT)),OrderGetInteger(ORDER_TIME_SETUP_MSC));
      n++;
   }
   if(positions!=PositionsTotal() || orders!=OrdersTotal() || !SameSource()){ FileClose(f); return false; }
   if(!CommitFrame(f,"account",n)) return false;
   Status("ready");
   return true;
}

long Committed(const string kind)
{
   string path=TRACE_DIR+kind+".ack";
   if(!FileIsExist(path)) return 0;
   int f=FileOpen(path,FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ,0,CP_UTF8);
   if(f==INVALID_HANDLE) return 0;
   string row=FileSize(f)<=160?FileReadString(f):"";
   FileClose(f);
   string fields[];
   if(StringSplit(row,'\t',fields)!=4 || fields[0]!=TRACE_VERSION ||
      fields[1]!=who || fields[2]!=asset) return 0;
   return StringToInteger(fields[3]);
}

bool Bars(int start,int count,string name)
{
   MqlRates m[];
   double rs[],em[],at[];
   datetime ref=iTime(asset,PERIOD_M1,0);
   int n=CopyRates(asset,PERIOD_M1,start,count,m);
   if(ref==0 || n<=0 || m[n-1].time>=ref) return false;
   if(CopyBuffer(rsi,0,start,n,rs)!=n || CopyBuffer(ema,0,start,n,em)!=n ||
      CopyBuffer(atr,0,start,n,at)!=n || ref!=iTime(asset,PERIOD_M1,0)) return false;
   int f=BeginFrame(name);
   if(f==INVALID_HANDLE) return false;
   FileWrite(f,"bars",TRACE_VERSION,who,asset,"M1",(long)ref,(long)TimeGMT());
   int written=0; long oldest=0;
   for(int i=0;i<n;i++){
      if(IsStopped()) {FileClose(f);return false;}
      if(rs[i]==EMPTY_VALUE || em[i]==EMPTY_VALUE || at[i]==EMPTY_VALUE || at[i]<=0) continue;
      if(FileWrite(f,(long)m[i].time,Num(m[i].open),Num(m[i].high),Num(m[i].low),Num(m[i].close),
        m[i].tick_volume,m[i].spread,Num(rs[i]),Num(em[i]),Num(at[i]))==0){ FileClose(f);return false; }
      if(!written) oldest=(long)m[i].time;
      written++;
   }
   if(!SameSource() || written==0){FileClose(f);return false;}
   if(!CommitFrame(f,name,written)) return false;
   if(name=="history") pending_page=oldest;
   else if(history_from==0) history_from=(datetime)oldest;
   return true;
}

bool TickPacket(const string name,ulong first,ulong last)
{
   MqlTick ticks[];
   int n=CopyTicksRange(asset,ticks,COPY_TICKS_ALL,first,last);
   if(n<1 || n>(name=="ticks" ? 200000:25000) || !SameSource()) return false;
   int f=BeginFrame(name);
   if(f==INVALID_HANDLE) return false;
   FileWrite(f,"ticks",TRACE_VERSION,who,asset,"recorded",first,last);
   long prev=-1; int k=0;
   for(int i=0;i<n;i++){
      if(IsStopped()){FileClose(f);return false;}
      if(ticks[i].time_msc!=prev) { prev=ticks[i].time_msc; k=0; }
      if(FileWrite(f,prev,k++,Num(ticks[i].bid),Num(ticks[i].ask),ticks[i].flags)==0){FileClose(f);return false;}
   }
   if(!SameSource()){FileClose(f);return false;}
   if(!CommitFrame(f,name,n)) return false;
   if(name=="ticks") last_tick=ticks[n-1].time_msc;
   return true;
}

void Ticks(MqlTick &current)
{
   if(current.time_msc<=last_tick) return;
   // Keep the current packet until the receiver has committed it. On a warm restart
   // use a two-second overlap so an entire equal-millisecond group is available.
   long ack=Committed("ticks");
   if(last_tick>0 && ack<last_tick) return;
   if(ack>current.time_msc || ack<1) ack=0;
   ulong first=(ulong)MathMax(1,ack==0 ? current.time_msc-900000 : ack-2000);
   if(current.time_msc-(long)first>3600000) first=(ulong)(current.time_msc-900000);
   TickPacket("ticks",first,(ulong)current.time_msc);
}

// Optional short historical batches are requested only while flat in read-only mode.
// No account update, live tick acknowledgement or order depends on this file.
void PastTicks()
{
   if(PositionsTotal() || OrdersTotal() || !SameSource() || last_minute==0) return;
   string path=TRACE_DIR+"past.run";
   if(!FileIsExist(path)) return;
   int f=FileOpen(path,FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ,0,CP_UTF8);
   if(f==INVALID_HANDLE) return;
   string row=FileSize(f)<=160?FileReadString(f):"";
   FileClose(f);
   string parts[];
   if(StringSplit(row,'\t',parts)!=6 || parts[0]!=TRACE_VERSION || parts[1]!=who || parts[2]!=asset) return;
   long stamp=StringToInteger(parts[3]),from=StringToInteger(parts[4]),to=StringToInteger(parts[5]);
   if(stamp<=last_request || MathAbs((long)TimeGMT()-stamp)>5 || from<=0 || from%60000!=0 ||
      to<=from || to>=(long)last_minute*1000 || to-from>=900000 || to%60000!=59999) return;
   last_request=stamp;
   TickPacket("past",(ulong)from,(ulong)to);
}

// A pre-existing Demo may have completed round trips. Report only aggregated
// same-symbol costs. No names, login numbers, old trade IDs or unrelated activity.
bool FeeSample()
{
   long end=(long)TimeTradeServer();
   if(!SameSource() || end<=0 || !HistorySelect((datetime)(end-86400*90),(datetime)end)) return false;
   ulong ids[];
   double opens[],closes[],fee[];
   int n=0,all=HistoryDealsTotal();
   if(all>50000) return false;
   bool unknown=false;
   for(int i=0;i<all;i++){
      if(IsStopped()) return false;
      ulong deal=HistoryDealGetTicket(i);
      if(!deal) return false;
      long type=HistoryDealGetInteger(deal,DEAL_TYPE);
      if(type==DEAL_TYPE_COMMISSION || type==DEAL_TYPE_COMMISSION_DAILY ||
         type==DEAL_TYPE_COMMISSION_MONTHLY){ unknown=true; continue; }
      if((type!=DEAL_TYPE_BUY && type!=DEAL_TYPE_SELL) || HistoryDealGetString(deal,DEAL_SYMBOL)!=asset) continue;
      ulong pid=(ulong)HistoryDealGetInteger(deal,DEAL_POSITION_ID);
      if(!pid) continue;
      int k=n-1;
      while(k>=0 && ids[k]!=pid) k--;
      if(k<0){
         if(n>=5000) return false;
         k=n++;
         if(ArrayResize(ids,n,128)<n || ArrayResize(opens,n,128)<n ||
            ArrayResize(closes,n,128)<n || ArrayResize(fee,n,128)<n) return false;
         ids[k]=pid; opens[k]=closes[k]=fee[k]=0;
      }
      long entry=HistoryDealGetInteger(deal,DEAL_ENTRY);
      double vol=HistoryDealGetDouble(deal,DEAL_VOLUME);
      if(entry==DEAL_ENTRY_IN) opens[k]+=vol;
      else if(entry==DEAL_ENTRY_OUT || entry==DEAL_ENTRY_OUT_BY) closes[k]+=vol;
      else { unknown=true;continue; }
      fee[k]+=MathAbs(HistoryDealGetDouble(deal,DEAL_COMMISSION))+MathAbs(HistoryDealGetDouble(deal,DEAL_FEE));
   }
   int count=0; double lots=0,worst=0;
   for(int i=0;i<n;i++){
      if(opens[i]<=0 || MathAbs(opens[i]-closes[i])>1e-7) continue;
      count++; lots+=opens[i]; worst=MathMax(worst,fee[i]/opens[i]);
   }
   if(!SameSource()) return false;
   int f=BeginFrame("fees");
   if(f==INVALID_HANDLE) return false;
   FileWrite(f,"fees",TRACE_VERSION,who,asset,(long)TimeGMT(),end,count,Num(lots),Num(worst),(int)unknown);
   return CommitFrame(f,"fees",0);
}

bool Requested()
{
   int f=FileOpen(TRACE_DIR+"reader.run",FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ);
   if(f==INVALID_HANDLE) return false;
   long t=StringToInteger(FileReadString(f));
   FileClose(f);
   return MathAbs((long)TimeGMT()-t)<=20;
}

void OnStart()
{
   int lock=FileOpen(TRACE_DIR+"reader.lock",FILE_WRITE|FILE_BIN);
   if(lock==INVALID_HANDLE) return;
   Status("standby");
   bool active=false;
   long next_page=0,next_fees=0; string fee_owner="";
   while(!IsStopped()){
      if(!Requested()){
         if(active){ ReleaseHandles(); active=false; Status("standby"); }
         Sleep(1000); continue;
      }
      active=true;
      if(!Connect()){ ReleaseHandles(); Sleep(2000); continue; }
      MqlTick tick;
      if(Snapshot(tick)){
         datetime t=iTime(asset,PERIOD_M1,0);
         int capacity=(int)TerminalInfoInteger(TERMINAL_MAXBARS)-1;
         if(t>0 && t!=last_minute && capacity>0){
            // A long pause can exceed the rolling refresh. Rebuild from the newest page.
            bool reset=last_minute==0 || t-last_minute>120*60 || t<last_minute;
            if(reset) { history_from=0; pending_page=0; }
            if(Bars(1,(int)MathMin(capacity,reset ? 4096:120),"bars")) last_minute=t;
         }
         Ticks(tick);
         if(fee_owner!=who || next_fees<=(long)TimeGMT()){
            bool valid=FeeSample();
            fee_owner=who;
            next_fees=(long)TimeGMT()+(valid?300:30);
         }
         if(last_minute>0 && next_page<=(long)TimeGMT()){
            if(pending_page>0 && Committed("history")==pending_page){
               history_from=(datetime)pending_page; pending_page=0;
            }
            // CopyRates may return only a prefix during initial synchronisation.
            // Anchor on a time already written, not a page number that moves every minute.
            int available=(int)MathMin(capacity,Bars(asset,PERIOD_M1)-1);
            int anchor=history_from>0 ? iBarShift(asset,PERIOD_M1,history_from,true) : -1;
            if(pending_page==0 && anchor>0 && anchor<available)
               Bars(anchor+1,(int)MathMin(4096,available-anchor),"history");
            next_page=(long)TimeGMT()+6;
         }
         PastTicks();
      }
      Sleep(750);
   }
   ReleaseHandles(); Status("stopped"); FileClose(lock);
}

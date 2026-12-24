#property strict
#property version "23.21"
#property description "TRACE | Demo only | inert until explicit account, protection and risk approval"
#include "TraceCommon.mqh"
#include "TraceGate.mqh"

// No file, model, startup, account switch or OnInit can turn this input on.
input bool InpEnableDemo=false;
int singleton=INVALID_HANDLE;
string owner="",asset="",session="-",lockReason="ok",decision="-",result="-",strategy="-",proof="-";
string lastStop="-",stateHash="",priorSession="-";
bool drawdown=false,liquidate=false,dayLock=false,historyOK=false,unverified=false;
bool diskOK=true,disconnected=false,paused=true,forceHistory=true,cashChanged=false,foreign=false;
bool closeInFlight=false,exposed=false,reportedReady=false;
double base=0,peak=0,dayBase=0,perCap=0,totalCap=0,dailyCap=0,slip=0,cost=0;
long continuousSince=0,sessionStart=0,dayKey=0,created=0,boot=0,lastObserved=0,lastDeal=0,lastHistory=0,lastSnapshot=0,beat=0;
ulong entryOrder=0,positionID=0,exitOrder=0,remainingOrder=0;
ulong lastPublish=0,lastMonitor=0;
double expectedVolume=0,exitVolume=0,learningLot=0;
long lastManage=0;
bool adjusting=false;
double targetSL=0,protectedSL=0,targetTP=0;
long holdSeconds=480;
long reconnectedAt=0;

bool ValidFrame(long m){ return m==1 || m==5 || m==15 || m==30 || m==60; }
int bySide=0;
long retcode=0;
MqlTick quote;

bool Bound()
{
   return singleton!=INVALID_HANDLE && DemoAccount() && Fingerprint()==owner &&
          _Symbol==asset && IsTraceGold(asset) && !MQLInfoInteger(MQL_TESTER);
}
bool ReadyToSend()
{
   return InpEnableDemo && Bound() && session!="-" && TerminalInfoInteger(TERMINAL_CONNECTED) &&
          MQLInfoInteger(MQL_TRADE_ALLOWED) && TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) &&
          AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) && AccountInfoInteger(ACCOUNT_TRADE_EXPERT);
}
bool HexText(string s,int n)
{
   if(StringLen(s)!=n) return false;
   for(int i=0;i<n;i++){
      ushort c=StringGetCharacter(s,i);
      if((c<'0'||c>'9') && (c<'a'||c>'f')) return false;
   }
   return true;
}
string Checksum(string s)
{
   uchar data[],key[],hash[];
   StringToCharArray(s,data,0,WHOLE_ARRAY,CP_UTF8);
   if(CryptEncode(CRYPT_HASH_SHA256,data,key,hash)!=32) return "-";
   string out="";
   for(int i=0;i<32;i++) out+=StringFormat("%02x",hash[i]);
   return out;
}

bool Line(string name,string &fields[],int expected)
{
   string path=TRACE_DIR+name;
   if(!FileIsExist(path)) return false;
   int f=FileOpen(path,FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ,0,CP_UTF8);
   if(f==INVALID_HANDLE) return false;
   bool ok=FileSize(f)>0 && FileSize(f)<=4096;
   string s=ok ? FileReadString(f) : "";
   ok=ok && FileIsEnding(f);
   FileClose(f);
   return ok && StringSplit(s,'\t',fields)==expected && fields[0]==TRACE_VERSION &&
          fields[1]==owner && fields[2]==asset;
}

string StateFile(){ return "guard-"+owner+"-"+asset+".state"; }

string Pack()
{
   return TRACE_VERSION+"\t"+owner+"\t"+asset+"\t"+session+"\t"+(string)sessionStart+"\t"+
     Num(base)+"\t"+Num(peak)+"\t"+Num(dayBase)+"\t"+(string)dayKey+"\t"+
     Num(perCap)+"\t"+Num(totalCap)+"\t"+Num(dailyCap)+"\t"+Num(slip)+"\t"+Num(cost)+"\t"+proof+"\t"+
     lockReason+"\t"+(string)(int)drawdown+"\t"+(string)(int)liquidate+"\t"+(string)(int)dayLock+"\t"+
     (string)(int)unverified+"\t"+decision+"\t"+(string)created+"\t"+result+"\t"+(string)entryOrder+"\t"+
     (string)positionID+"\t"+(string)exitOrder+"\t"+(string)(int)closeInFlight+"\t"+(string)(int)exposed+"\t"+
     (string)lastObserved+"\t"+lastStop+"\t"+Num(expectedVolume)+"\t"+(string)bySide+"\t"+strategy+"\t"+
     (string)(int)cashChanged+"\t"+(string)remainingOrder+"\t"+Num(exitVolume)+"\t"+(string)retcode+"\t"+
     (string)lastManage+"\t"+(string)(int)adjusting+"\t"+Num(targetSL)+"\t"+Num(protectedSL)+"\t"+Num(targetTP)+"\t"+(string)holdSeconds+"\t"+Num(learningLot);
}

// Verify both the current journal and the original pre-floor format before migration.
int StateFields(string &fields[])
{
   int last=44;
   if(!Line(StateFile(),fields,45)){
      last=43;
      if(!Line(StateFile(),fields,44)){
         last=41;
         if(!Line(StateFile(),fields,42)){
            if(!Line(StateFile(),fields,41)) return -1;
            last=40;
         }
      }
   }
   if(!HexText(fields[last],64)) return -1;
   string saved=fields[0];
   for(int i=1;i<last;i++) saved+="\t"+fields[i];
   return Checksum(saved)==fields[last]?last:-1;
}

bool DurableState(const string expected)
{
   string fields[];
   int last=StateFields(fields);
   return last>=0 && fields[last]==expected;
}

bool Persist()
{
   if(!diskOK || session=="-") return false;
   string line=Pack(),hash=Checksum(line);
   // Never overwrite missing, stale or damaged lock evidence with the in-memory copy.
   if(stateHash!="" && !DurableState(stateHash)){
      diskOK=false; lockReason="storage"; paused=true; return false;
   }
   if(hash==stateHash && hash!="-") return true;
   string path=TRACE_DIR+StateFile(),partial=path+".part";
   int f=FileOpen(partial,FILE_WRITE|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   bool ok=f!=INVALID_HANDLE && hash!="-";
   if(f!=INVALID_HANDLE){
      string data=line+"\t"+hash+"\r\n";
      ok=ok && FileWriteString(f,data)==StringLen(data);
      FileFlush(f); FileClose(f);
   }
   if(ok) ok=FileMove(partial,0,path,FILE_REWRITE);
   if(ok) ok=DurableState(hash);
   if(!ok){ diskOK=false; lockReason="storage"; paused=true; return false; }
   stateHash=hash;
   return true;
}

bool Restore()
{
   if(!FileIsExist(TRACE_DIR+StateFile())) return true;
   string r[];
   int last=StateFields(r);
   if(last<0 || !HexText(r[3],32)) return false;
   session=r[3]; sessionStart=StringToInteger(r[4]); base=StringToDouble(r[5]); peak=StringToDouble(r[6]);
   dayBase=StringToDouble(r[7]); dayKey=StringToInteger(r[8]); perCap=StringToDouble(r[9]);
   totalCap=StringToDouble(r[10]); dailyCap=StringToDouble(r[11]); slip=StringToDouble(r[12]);
   cost=StringToDouble(r[13]); proof=r[14]; lockReason=r[15]; drawdown=r[16]=="1";
   liquidate=r[17]=="1"; dayLock=r[18]=="1"; unverified=r[19]=="1"; decision=r[20];
   created=StringToInteger(r[21]); result=r[22]; entryOrder=(ulong)StringToInteger(r[23]);
   positionID=(ulong)StringToInteger(r[24]); exitOrder=(ulong)StringToInteger(r[25]);
   closeInFlight=r[26]=="1"; exposed=r[27]=="1"; lastObserved=StringToInteger(r[28]); lastStop=r[29];
   expectedVolume=StringToDouble(r[30]); bySide=(int)StringToInteger(r[31]); strategy=r[32];
   cashChanged=r[33]=="1"; remainingOrder=(ulong)StringToInteger(r[34]); exitVolume=StringToDouble(r[35]);
   retcode=StringToInteger(r[36]);
   lastManage=StringToInteger(r[37]); adjusting=r[38]=="1"; targetSL=StringToDouble(r[39]);
   if(!TraceValidCaps(perCap,totalCap,dailyCap,base) || peak<base || dayBase<=0 || slip<=0 || cost<0 ||
      !HexText(proof,64)) return false;
   protectedSL=last>=41?StringToDouble(r[40]):0;
   targetTP=last>=43?StringToDouble(r[41]):0;
   holdSeconds=last>=43?StringToInteger(r[42]):480;
   learningLot=last==44?StringToDouble(r[43]):0;
   if(!MathIsValidNumber(learningLot) || learningLot<0) return false;
   if(!MathIsValidNumber(targetTP) || targetTP<0 || holdSeconds%480!=0 || !ValidFrame(holdSeconds/480)) return false;
   if(!MathIsValidNumber(protectedSL) || protectedSL<0) return false;
   if(lockReason=="sl") liquidate=true;
   stateHash=r[last];
   disconnected=true;
   return true;
}

void Block(string why)
{
   paused=true;
   if(why=="drawdown"){ drawdown=true; liquidate=true; }
   // A missing or weaker stop on a verified AI position remains a close obligation.
   if(why=="emergency" || why=="sl") liquidate=true;
   if(why=="cash") cashChanged=true;
   if(lockReason=="ok" || lockReason=="gap" || why=="drawdown" || why=="storage" ||
      (why=="emergency" && !drawdown)) lockReason=why;
}

// Only separate tickets where the broker keeps positions independent.
bool SplitBook()
{
   return AccountInfoInteger(ACCOUNT_MARGIN_MODE)==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING &&
          AccountInfoString(ACCOUNT_SERVER)=="Exness-MT5Trial14" && asset=="XAUUSD";
}

bool OtherPosition()
{
   ulong id=(ulong)PositionGetInteger(POSITION_IDENTIFIER);
   return SplitBook() && id>0 && id!=positionID && PositionGetInteger(POSITION_MAGIC)!=TRACE_MAGIC;
}

bool OtherOrder(ulong ticket)
{
   return SplitBook() && ticket!=entryOrder && ticket!=exitOrder && ticket!=remainingOrder &&
          OrderGetInteger(ORDER_MAGIC)!=TRACE_MAGIC &&
          (!positionID || (ulong)OrderGetInteger(ORDER_POSITION_ID)!=positionID);
}

bool ManualReason(long why)
{
   return why==DEAL_REASON_CLIENT || why==DEAL_REASON_MOBILE || why==DEAL_REASON_WEB;
}

bool ProtectiveOrder()
{
   long why=OrderGetInteger(ORDER_REASON);
   if(!positionID || (ulong)OrderGetInteger(ORDER_POSITION_ID)!=positionID ||
      OrderGetString(ORDER_SYMBOL)!=asset) return false;
   if(why==ORDER_REASON_SL || why==ORDER_REASON_TP || why==ORDER_REASON_SO) return true;
   // A transient manual close still counts as exposure until it disappears.
   return SplitBook() && OrderGetInteger(ORDER_MAGIC)==0 &&
          (why==ORDER_REASON_CLIENT || why==ORDER_REASON_MOBILE || why==ORDER_REASON_WEB) &&
          OrderGetInteger(ORDER_TYPE)==(bySide==1?ORDER_TYPE_SELL:ORDER_TYPE_BUY);
}

// A protective order is still in flight. Count it until the broker removes it.
bool BookIs(int expected)
{
   int np=PositionsTotal(),no=OrdersTotal(),count=0;
   if(!SplitBook()) return np==expected && no==0;
   for(int i=0;i<np;i++){
      if(!PositionGetTicket(i)) return false;
      if(!OtherPosition()) count++;
   }
   for(int i=0;i<no;i++){
      ulong id=OrderGetTicket(i);
      if(!id || !OtherOrder(id)) return false;
   }
   return count==expected && np==PositionsTotal() && no==OrdersTotal();
}

bool Arm()
{
   string v[];
   if(!InpEnableDemo || !Bound() || !diskOK || !historyOK || unverified || closeInFlight ||
      !BookIs(0) || !TerminalInfoInteger(TERMINAL_CONNECTED) ||
      !Line("permit.tsv",v,14) || v[3]==session || v[12]!=session) return false;
   bool learning=(v[13]=="learn");
   double minimum=SymbolInfoDouble(asset,SYMBOL_VOLUME_MIN);
   if(learning && (session!="-" || AccountInfoString(ACCOUNT_SERVER)!="Exness-MT5Trial14" ||
      asset!="XAUUSD" || !MathIsValidNumber(minimum) || minimum<=0)) return false;
   long born=StringToInteger(v[4]);
   double capital=StringToDouble(v[5]),one=StringToDouble(v[6]),all=StringToDouble(v[7]),day=StringToDouble(v[8]);
   double drift=StringToDouble(v[9]),fee=StringToDouble(v[10]);
   if(!HexText(v[3],32) || !HexText(v[11],64) || born<boot || born>(long)TimeGMT()+1 ||
      (long)TimeGMT()-born>45 || !TraceValidCaps(one,all,day,capital) || !MathIsValidNumber(drift) ||
      !MathIsValidNumber(fee) || drift<=0 || fee<0 ||
      MathAbs(AccountInfoDouble(ACCOUNT_EQUITY)-capital)>=0.005 ||
      (session=="-" ? (!learning && v[13]!="first") : v[13]!="reopen")) return false;
   learningLot=learning ? minimum : 0;
   priorSession=session; session=v[3]; sessionStart=(long)TimeTradeServer();
   base=peak=dayBase=capital; dayKey=sessionStart/86400;
   perCap=one; totalCap=all; dailyCap=day; slip=drift; cost=fee; proof=v[11];
   paused=true; drawdown=liquidate=dayLock=cashChanged=exposed=false;
   unverified=closeInFlight=disconnected=false;
   created=0; entryOrder=positionID=exitOrder=remainingOrder=0; decision=result=strategy=lastStop="-";
   lastManage=0; targetSL=0; protectedSL=0; targetTP=0; holdSeconds=480; adjusting=false;
   retcode=0; lockReason="ok"; continuousSince=lastObserved=(long)TimeGMT(); forceHistory=true;
   return Persist();
}

bool FillMode(MqlTradeRequest &req)
{
   long mode=SymbolInfoInteger(asset,SYMBOL_FILLING_MODE);
   if((mode & SYMBOL_FILLING_FOK)!=0) req.type_filling=ORDER_FILLING_FOK;
   else if((mode & SYMBOL_FILLING_IOC)!=0) req.type_filling=ORDER_FILLING_IOC;
   else return false; // Never leave an unfilled opening remainder on the server.
   return true;
}

bool IsRejected(uint r)
{
   return r==TRADE_RETCODE_REJECT || r==TRADE_RETCODE_INVALID || r==TRADE_RETCODE_INVALID_PRICE ||
          r==TRADE_RETCODE_INVALID_VOLUME || r==TRADE_RETCODE_INVALID_STOPS || r==TRADE_RETCODE_MARKET_CLOSED ||
          r==TRADE_RETCODE_NO_MONEY || r==TRADE_RETCODE_TRADE_DISABLED || r==TRADE_RETCODE_INVALID_FILL ||
          r==TRADE_RETCODE_PRICE_CHANGED || r==TRADE_RETCODE_REQUOTE || r==TRADE_RETCODE_CLIENT_DISABLES_AT ||
          r==TRADE_RETCODE_SERVER_DISABLES_AT;
}

bool HistoryFinal(ulong number)
{
   if(number==0) return false;
   long state=-1;
   if(!HistoryOrderGetInteger(number,ORDER_STATE,state)) return false;
   return state==ORDER_STATE_FILLED || state==ORDER_STATE_CANCELED ||
          state==ORDER_STATE_REJECTED || state==ORDER_STATE_EXPIRED;
}

bool HistoryVolume(ulong number,double observed)
{
   double initial=0,pending=0;
   if(number==0 || !HistoryOrderGetDouble(number,ORDER_VOLUME_INITIAL,initial) ||
      !HistoryOrderGetDouble(number,ORDER_VOLUME_CURRENT,pending) ||
      initial<=0 || pending<0 || pending>initial || observed<=0) return false;
   return MathAbs(initial-pending-observed)<1e-7;
}

bool ResidualMatches(double exited)
{
   // The position list can still show the pre-fill size after history has changed.
   double remaining=0;
   for(int i=0;i<PositionsTotal();i++){
      if(PositionGetTicket(i)==0) return false;
      if((ulong)PositionGetInteger(POSITION_IDENTIFIER)==positionID){
         if(PositionGetInteger(POSITION_MAGIC)!=TRACE_MAGIC || PositionGetString(POSITION_SYMBOL)!=asset) return false;
         remaining+=PositionGetDouble(POSITION_VOLUME);
      }
   }
   return MathAbs(exitVolume-exited-remaining)<1e-7;
}

// Broker exits can omit the opening magic. A past position needs a matching
// opening fill in this session before its exit can enter the TRACE ledger.
bool TraceOpening(ulong pos,int total)
{
   for(int j=total-1;j>=0;j--){
      ulong id=HistoryDealGetTicket(j);
      if(id && (ulong)HistoryDealGetInteger(id,DEAL_POSITION_ID)==pos &&
         HistoryDealGetInteger(id,DEAL_ENTRY)==DEAL_ENTRY_IN &&
         HistoryDealGetInteger(id,DEAL_MAGIC)==TRACE_MAGIC &&
         HistoryDealGetInteger(id,DEAL_TIME_MSC)/1000>=sessionStart &&
         HistoryDealGetString(id,DEAL_SYMBOL)==asset) return true;
   }
   return false;
}

bool Reconcile()
{
   if(!Bound() || !TerminalInfoInteger(TERMINAL_CONNECTED)) return false;
   long t=(long)TimeTradeServer();
   if(t<=0) return false;
   datetime from=(datetime)(session=="-" ? t-86400*30 : MathMax(0,sessionStart-1));
   if(!HistorySelect(from,(datetime)(t+60))) return false;
   int total=HistoryDealsTotal();
   if(total>40000) return false;
   bool writeNow=forceHistory || lastSnapshot==0 || (long)TimeGMT()-lastSnapshot>=30;
   int file=writeNow ? BeginFrame("deals") : INVALID_HANDLE;
   int n=0;
   if(writeNow && file==INVALID_HANDLE){ Block("storage"); return false; }
   if(writeNow) FileWrite(file,"deals",TRACE_VERSION,owner,asset,session,t,(long)from);
   bool fillFound=false,seenExit=false;
   double opened=0,exited=0;
   lastDeal=0;
   double sampleCost=0,lotCount=0;
   int sampleCount=0;
   ulong previousDeal=0;
   for(int i=0;i<total;i++){
      ulong deal=HistoryDealGetTicket(i);
      if(!deal){ if(writeNow) FileClose(file); return false; }
      if(deal==previousDeal) continue;
      previousDeal=deal;
      long when=HistoryDealGetInteger(deal,DEAL_TIME_MSC);
      if(session!="-" && when/1000<sessionStart) continue;
      long type=HistoryDealGetInteger(deal,DEAL_TYPE);
      if(type!=DEAL_TYPE_BUY && type!=DEAL_TYPE_SELL){
         if(session!="-" && type!=DEAL_TYPE_COMMISSION && type!=DEAL_TYPE_COMMISSION_DAILY &&
            type!=DEAL_TYPE_COMMISSION_MONTHLY) Block("cash");
         continue;
      }
      ulong ord=(ulong)HistoryDealGetInteger(deal,DEAL_ORDER);
      ulong pos=(ulong)HistoryDealGetInteger(deal,DEAL_POSITION_ID);
      long entry=HistoryDealGetInteger(deal,DEAL_ENTRY);
      string note=HistoryDealGetString(deal,DEAL_COMMENT);
      ENUM_DEAL_REASON reason=(ENUM_DEAL_REASON)HistoryDealGetInteger(deal,DEAL_REASON);
      bool mine=HistoryDealGetInteger(deal,DEAL_MAGIC)==TRACE_MAGIC;
      bool serverExit=entry==DEAL_ENTRY_OUT && pos>0 &&
                     (reason==DEAL_REASON_SL || reason==DEAL_REASON_TP || reason==DEAL_REASON_SO);
      // Keep exits in every session snapshot, including after the next entry.
      // Never infer ownership from symbol, comment or an empty account.
      bool manualExit=session!="-" && SplitBook() && entry==DEAL_ENTRY_OUT && pos>0 && ord>0 &&
                      ManualReason(reason) && HistoryDealGetInteger(deal,DEAL_MAGIC)==0 &&
                      TraceOpening(pos,total);
      if(session!="-" && SplitBook() && !mine && !manualExit && pos>0 && pos!=positionID &&
         (!ord || (ord!=entryOrder && ord!=exitOrder && ord!=remainingOrder)) &&
         !(serverExit && TraceOpening(pos,total))) continue;
      lastDeal=(long)MathMax(lastDeal,when);
      if(HistoryDealGetString(deal,DEAL_SYMBOL)!=asset){ if(session!="-") Block("foreign"); continue; }
      double vol=HistoryDealGetDouble(deal,DEAL_VOLUME);
      double fees=HistoryDealGetDouble(deal,DEAL_COMMISSION)+HistoryDealGetDouble(deal,DEAL_FEE);
      if(vol>0){ lotCount+=vol; sampleCost=MathMax(sampleCost,MathAbs(fees)/vol); sampleCount++; }
      if(session=="-") continue; // Before approval only publish aggregate fee evidence, never legacy deals.
      // A server-side protective exit may not repeat the original magic. Correlate it
      // only by immutable position ID in the ledger. It grants no control over any position.
      if(!mine && !serverExit && !manualExit){
         // Never touch a manually changed/netted position.
         if(pos==positionID && pos!=0 && entry!=DEAL_ENTRY_OUT) positionID=0;
         Block("foreign"); continue;
      }
      if(entry==DEAL_ENTRY_IN && decision!="-" &&
         ((entryOrder>0 && ord==entryOrder) || (entryOrder==0 && note=="T"+decision))){
         entryOrder=ord; positionID=pos; fillFound=true; opened+=vol;
      }
      if(entry==DEAL_ENTRY_OUT && exitOrder>0 && ord==exitOrder && pos==positionID){
         seenExit=true; exited+=vol;
      }
      if(writeNow){
         FileWrite(file,"deal",deal,ord,pos,when,entry,type,Num(vol),Num(HistoryDealGetDouble(deal,DEAL_PRICE)),
           Num(HistoryDealGetDouble(deal,DEAL_PROFIT)),Num(HistoryDealGetDouble(deal,DEAL_COMMISSION)),
           Num(HistoryDealGetDouble(deal,DEAL_FEE)),Num(HistoryDealGetDouble(deal,DEAL_SWAP)),
           (long)reason,EnumToString(reason),!manualExit && StringLen(note)==21 && StringSubstr(note,0,1)=="T" &&
            HexText(StringSubstr(note,1),20) ? StringSubstr(note,1) : "-");
         n++;
      }
   }
   if(writeNow){
      FileWrite(file,"cost",Num(2*sampleCost),sampleCount,Num(lotCount));
      if(!Bound() || !CommitFrame(file,"deals",n+1)) return false;
      lastSnapshot=(long)TimeGMT();
   }
   if(unverified && entryOrder>0 && HistoryFinal(entryOrder) && !OrderSelect(entryOrder)){
      if(fillFound && opened>0 && opened<=expectedVolume+1e-7 && HistoryVolume(entryOrder,opened)){
         unverified=false;
         result=opened<expectedVolume-1e-7?"partial_final":"filled";
      }else if(!fillFound && HistoryOrderGetInteger(entryOrder,ORDER_STATE)!=ORDER_STATE_FILLED){
         unverified=false; result="rejected";
      }
   }
   if(closeInFlight && exitOrder>0 && HistoryFinal(exitOrder) && !OrderSelect(exitOrder) &&
      seenExit && HistoryVolume(exitOrder,exited) && ResidualMatches(exited)){
      closeInFlight=false; exitOrder=0;
   }
   lastHistory=(long)TimeGMT(); forceHistory=false;
   return true;
}

bool Owned()
{
   return positionID>0 && (ulong)PositionGetInteger(POSITION_IDENTIFIER)==positionID &&
     PositionGetInteger(POSITION_MAGIC)==TRACE_MAGIC && PositionGetString(POSITION_SYMBOL)==asset &&
     PositionGetDouble(POSITION_VOLUME)<=expectedVolume+1e-7 &&
     PositionGetInteger(POSITION_TYPE)==(bySide==1?POSITION_TYPE_BUY:POSITION_TYPE_SELL);
}

bool PendingKnown(ulong ticket)
{
   if(!OrderSelect(ticket) || OrderGetInteger(ORDER_MAGIC)!=TRACE_MAGIC || OrderGetString(ORDER_SYMBOL)!=asset) return false;
   long type=OrderGetInteger(ORDER_TYPE);
   if(type<ORDER_TYPE_BUY_LIMIT || type>ORDER_TYPE_SELL_STOP_LIMIT) return false;
   return ticket==entryOrder || (decision!="-" && OrderGetString(ORDER_COMMENT)=="T"+decision);
}

void CancelRemaining(ulong ticket)
{
   if(!ReadyToSend() || !PendingKnown(ticket) || remainingOrder!=0) return;
   MqlTradeRequest req={}; MqlTradeResult answer={};
   req.action=TRADE_ACTION_REMOVE; req.order=ticket; req.symbol=asset; req.magic=TRACE_MAGIC;
   remainingOrder=ticket;
   if(!Persist() || !ReadyToSend() || !PendingKnown(ticket)) return;
   bool sent=OrderSend(req,answer);
   retcode=answer.retcode;
   if(!sent || IsRejected(answer.retcode)) Block("ambiguous");
   forceHistory=true;
   Persist();
}

void CloseOwned(ulong ticket)
{
   if(!ReadyToSend() || closeInFlight || !PositionSelectByTicket(ticket) || !Owned()) return;
   MqlTick tick;
   if(!SymbolInfoTick(asset,tick)) return;
   MqlTradeRequest req={}; MqlTradeResult answer={};
   req.action=TRADE_ACTION_DEAL; req.symbol=asset; req.position=ticket; req.magic=TRACE_MAGIC;
   req.type=PositionGetInteger(POSITION_TYPE)==POSITION_TYPE_BUY ? ORDER_TYPE_SELL:ORDER_TYPE_BUY;
   req.price=req.type==ORDER_TYPE_SELL?tick.bid:tick.ask;
   req.volume=PositionGetDouble(POSITION_VOLUME);
   req.deviation=(ulong)MathMax(1,MathCeil(slip/_Point));
   req.comment="X"+decision;
   if(!FillMode(req) || req.volume<=0){ Block("ambiguous"); return; }
   closeInFlight=true; exitOrder=0; exitVolume=req.volume;
   bool recorded=Persist();
   // Disk failure forbids opening. An in-memory liquidation may still reduce verified exposure.
   if(!recorded && (!diskOK && !liquidate && lockReason!="storage")) return;
   if(!ReadyToSend() || !PositionSelectByTicket(ticket) || !Owned() ||
      MathAbs(PositionGetDouble(POSITION_VOLUME)-req.volume)>1e-8){
      // No call was made. Do not pretend that an unknown close is already in flight.
      closeInFlight=false; exitVolume=0; forceHistory=true;
      Block("ambiguous"); Persist(); return;
   }
   bool sent=OrderSend(req,answer);
   retcode=answer.retcode; exitOrder=answer.order; forceHistory=true;
   if(!sent || IsRejected(answer.retcode)) Block("ambiguous");
   Persist();
}

bool ReadRun(string &selected)
{
   string r[];
   if(!Line("run.tsv",r,8) || session=="-" || session!=r[3]) return false;
   long stamp=StringToInteger(r[4]);
   if(stamp<boot || stamp>(long)TimeGMT()+1 || (long)TimeGMT()-stamp>3) return false;
   beat=stamp;
   selected=r[6];
   return r[5]=="run" && HexText(selected,20) && StringToInteger(r[7])>0;
}

void StopRequests()
{
   string s[];
   if(session=="-" || !Line("halt.tsv",s,10) || s[3]!=session || !HexText(s[6],32) || lastStop==s[6]) return;
   if(s[5]=="emergency"){
      Block("emergency");
   }else{
      long stamp=StringToInteger(s[4]);
      if(s[5]!="close" || stamp>(long)TimeGMT()+1 || (long)TimeGMT()-stamp>8 || !BookIs(1) ||
         !PositionSelectByTicket((ulong)StringToInteger(s[7])) || !Owned() ||
         (ulong)StringToInteger(s[8])!=positionID || MathAbs(PositionGetDouble(POSITION_VOLUME)-StringToDouble(s[9]))>1e-8)
         return;
      liquidate=true;
   }
   lastStop=s[6]; paused=true; Persist();
}

// Reconcile an explicit release for this exact stop. No new permit or order.
// Keep lastStop so the durable halt file cannot replay after a restart.
bool ReleaseStop()
{
   if(lockReason!="emergency" || !paused || !liquidate || !ReadyToSend() ||
      !diskOK || disconnected || !historyOK || forceHistory || !HexText(lastStop,32) ||
      learningLot<=0 || learningLot!=SymbolInfoDouble(asset,SYMBOL_VOLUME_MIN) ||
      AccountInfoString(ACCOUNT_SERVER)!="Exness-MT5Trial14" || asset!="XAUUSD" ||
      drawdown || dayLock || cashChanged || exposed || foreign || unverified || adjusting ||
      remainingOrder || closeInFlight || PositionsTotal()!=0 || OrdersTotal()!=0) return false;
   string v[];
   string s[];
   string r[];
   long utc=(long)TimeGMT();
   if(!Line("release.tsv",v,9) || v[3]!=session || v[4]!=proof || v[5]!=lastStop ||
      StringToInteger(v[6])!=boot || v[8]!="resume-learning" ||
      !Line("halt.tsv",s,10) || s[3]!=session || s[5]!="emergency" || s[6]!=lastStop ||
      !Line("run.tsv",r,8) || r[3]!=session || r[5]!="pause") return false;
   long stamp=StringToInteger(v[7]), heartbeat=StringToInteger(r[4]);
   if(stamp<boot || stamp>utc+1 || utc-stamp>5 || heartbeat<boot ||
      heartbeat>utc+1 || utc-heartbeat>3 || heartbeat<stamp-1 ||
      lastDeal/1000>=StringToInteger(s[4])+((long)TimeTradeServer()-utc)) return false;
   lockReason="ok"; liquidate=false;
   if(!Persist()){ Block("storage"); diskOK=false; return false; }
   return true;
}

// Accept only a fresh reconciliation of this closed position. The Mac keeps its
// own lock until it sees our persisted acknowledgement and another Reader sample.
bool ReleaseGap()
{
   bool protection=lockReason=="foreign";
   if((protection ? (!SplitBook() || liquidate) : lockReason!="gap") || !paused || !ReadyToSend() || !diskOK || disconnected ||
      !historyOK || forceHistory || drawdown || dayLock || cashChanged || exposed ||
      foreign || unverified || adjusting || remainingOrder || closeInFlight || exitOrder ||
      PositionsTotal()!=0 || OrdersTotal()!=0 || learningLot<=0 || result!="filled" ||
      !positionID || !entryOrder || !HexText(decision,20) || lastDeal<=0 ||
      AccountInfoString(ACCOUNT_SERVER)!="Exness-MT5Trial14" || asset!="XAUUSD") return false;
   string v[];
   string r[];
   long utc=(long)TimeGMT();
   bool manualClose=protection && Line("manual.tsv",v,14) && v[3]==session &&
                    v[4]==proof && v[5]==decision && v[13]=="settled-manual";
   if((!manualClose && !Line(protection?"protect.tsv":"gap.tsv",v,14)) || v[3]!=session || v[4]!=proof || v[5]!=decision ||
      (ulong)StringToInteger(v[6])!=positionID || StringToInteger(v[7])!=boot ||
      StringToInteger(v[8])!=continuousSince || StringToInteger(v[9])!=lastDeal ||
      StringToInteger(v[12])!=dayKey || v[13]!=(manualClose?"settled-manual":(protection?"settled-protection":"settled-gap")) ||
      !Line("run.tsv",r,8) || r[3]!=session || r[5]!="pause") return false;
   long stamp=StringToInteger(v[10]), heartbeat=StringToInteger(r[4]);
   double high=StringToDouble(v[11]);
   if(stamp<=continuousSince || stamp<boot || stamp>utc+1 || utc-stamp>4 ||
      heartbeat<boot || heartbeat>utc+1 || utc-heartbeat>3 || heartbeat<stamp-1 ||
      !MathIsValidNumber(high) || high<peak || TraceAtDrawdown(high,AccountInfoDouble(ACCOUNT_EQUITY))) return false;
   // Re-read history after the request. No release on newly arrived deals.
   long finalDeal=lastDeal;
   forceHistory=true;
   historyOK=Reconcile();
   if(!historyOK || lastDeal!=finalDeal || lockReason!=(protection?"foreign":"gap") || foreign || cashChanged ||
      drawdown || dayLock || !diskOK || !ReadyToSend() || (long)TimeTradeServer()/86400!=dayKey ||
      PositionsTotal()!=0 || OrdersTotal()!=0 || (long)TimeGMT()-stamp>4) return false;
   double opened=0,closed=0;
   for(int i=HistoryDealsTotal()-1;i>=0;i--){
      ulong ticket=HistoryDealGetTicket(i);
      if(!ticket) return false;
      if((ulong)HistoryDealGetInteger(ticket,DEAL_POSITION_ID)!=positionID) continue;
      long entry=HistoryDealGetInteger(ticket,DEAL_ENTRY);
      if(protection){
         long why=HistoryDealGetInteger(ticket,DEAL_REASON);
         if(manualClose && (HistoryDealGetInteger(ticket,DEAL_TYPE)==
             (bySide==1?DEAL_TYPE_BUY:DEAL_TYPE_SELL))!=(entry==DEAL_ENTRY_IN)) return false;
         if(HistoryDealGetString(ticket,DEAL_SYMBOL)!=asset ||
            (entry==DEAL_ENTRY_IN && (opened>0 || HistoryDealGetInteger(ticket,DEAL_MAGIC)!=TRACE_MAGIC)) ||
            (entry==DEAL_ENTRY_OUT && (closed>0 ||
             (manualClose ? (!ManualReason(why) || HistoryDealGetInteger(ticket,DEAL_MAGIC)!=0) :
                            (why!=DEAL_REASON_SL && why!=DEAL_REASON_TP))))) return false;
      }
      if(entry==DEAL_ENTRY_IN && (ulong)HistoryDealGetInteger(ticket,DEAL_ORDER)==entryOrder)
         opened+=HistoryDealGetDouble(ticket,DEAL_VOLUME);
      else if(entry==DEAL_ENTRY_OUT && HistoryDealGetInteger(ticket,DEAL_TIME_MSC)==finalDeal)
         closed+=HistoryDealGetDouble(ticket,DEAL_VOLUME);
      else return false;
   }
   if(opened<=0 || MathAbs(opened-closed)>1e-8 || MathAbs(opened-expectedVolume)>1e-8) return false;
   peak=high;
   lockReason="ok"; liquidate=false;
   if(!Persist()){ Block("storage"); diskOK=false; return false; }
   return true;
}

void Monitor()
{
   if(session=="-" || !Bound()) return;
   long utc=(long)TimeGMT();
   int np=PositionsTotal(),no=OrdersTotal();
   bool risk=!BookIs(0) || unverified || closeInFlight;
   if(utc-lastObserved>6 || utc<lastObserved-1) disconnected=true;
   if(disconnected){
      continuousSince=utc;
      reconnectedAt=utc;
      if(!historyOK){ paused=true; }
      else{
         long lastUtc=lastDeal/1000-((long)TimeTradeServer()-utc);
         if(risk || exposed || (lastDeal>0 && lastUtc>=lastObserved)) Block("gap");
         disconnected=false;
      }
   }
   if(!cashChanged){
      double eq=AccountInfoDouble(ACCOUNT_EQUITY);
      peak=MathMax(peak,eq);
      if(TraceAtDrawdown(peak,eq)) Block("drawdown");
      long day=(long)TimeTradeServer()/86400;
      if(day>dayKey && historyOK){
         if(risk && disconnected) Block("gap");
         dayKey=day; dayBase=eq; dayLock=false;
      }
      if(day!=dayKey || dayBase-eq>=dailyCap-0.000001) dayLock=true;
   }
   if(utc-lastObserved>=3 && !disconnected) lastObserved=utc;
   exposed=risk; foreign=false;
   if(remainingOrder && !OrderSelect(remainingOrder) && historyOK && HistoryFinal(remainingOrder)) remainingOrder=0;
   for(int i=no-1;i>=0;i--){
      ulong id=OrderGetTicket(i);
      if(!id){ paused=true; forceHistory=true; historyOK=false; continue; }
      if(OtherOrder(id) || ProtectiveOrder()) continue;
      // PendingKnown selects by ticket again. Preserve the original snapshot
      // even if the broker removes the order during this pass.
      bool known=(id==entryOrder || id==exitOrder) && OrderGetInteger(ORDER_MAGIC)==TRACE_MAGIC &&
                 OrderGetString(ORDER_SYMBOL)==asset;
      if(PendingKnown(id)){ CancelRemaining(id); continue; }
      if(!known){ foreign=true; Block("foreign"); }
   }
   for(int i=np-1;i>=0;i--){
      ulong ticket=PositionGetTicket(i);
      if(ticket==0){ paused=true; forceHistory=true; historyOK=false; continue; }
      if(OtherPosition()) continue;
      if(!Owned()){
         // A new fill can precede the deal notification. Retry ownership after a history read.
         forceHistory=true;
         if(!unverified){ foreign=true; Block("foreign"); }
         paused=true; continue;
      }
      double currentSL=PositionGetDouble(POSITION_SL);
      double currentTP=PositionGetDouble(POSITION_TP);
      bool sl=MathIsValidNumber(currentTP) && currentTP>0 &&
              MathIsValidNumber(currentSL) && currentSL>0 &&
              (protectedSL==0 || bySide*(currentSL-protectedSL)>=-_Point*0.01);
      if(!sl) Block("sl");
      else if(protectedSL==0 || (currentSL-protectedSL)*bySide>0) protectedSL=currentSL;
      if(adjusting){
         if(sl && (currentSL-targetSL)*bySide>=-_Point*0.01 &&
            (targetTP==0 || MathAbs(currentTP-targetTP)<_Point*0.01)) adjusting=false;
         else if(utc-lastManage>3) Block("ambiguous");
      }
      if(created>0 && utc-created>=holdSeconds) liquidate=true;
      if(TraceMustClose(true,sl,liquidate,closeInFlight)) CloseOwned(ticket);
   }
   if(!risk && historyOK) adjusting=false;
   if(!risk && lockReason=="ok") liquidate=false;
   Persist();
}

#include "TraceManage.mqh"

bool SafeOpen(const bool prepared=false)
{
   return ReadyToSend() && !disconnected && historyOK && !foreign && diskOK && lockReason=="ok" &&
          !drawdown && !dayLock && !liquidate && !cashChanged && unverified==prepared && !closeInFlight &&
          remainingOrder==0 && BookIs(0) &&
          SymbolInfoInteger(asset,SYMBOL_TRADE_MODE)==SYMBOL_TRADE_MODE_FULL &&
          (SymbolInfoInteger(asset,SYMBOL_ORDER_MODE)&SYMBOL_ORDER_MARKET)!=0 &&
          (SymbolInfoInteger(asset,SYMBOL_ORDER_MODE)&SYMBOL_ORDER_SL)!=0 &&
          (SymbolInfoInteger(asset,SYMBOL_ORDER_MODE)&SYMBOL_ORDER_TP)!=0;
}

bool SessionOpen()
{
   datetime t=TimeTradeServer();
   MqlDateTime d;
   if(!TimeToStruct(t,d)) return false;
   long seconds=(long)t%86400;
   datetime from,to;
   for(uint i=0;i<20;i++){
      if(!SymbolInfoSessionTrade(asset,(ENUM_DAY_OF_WEEK)d.day_of_week,i,from,to)) break;
      long a=(long)from,b=(long)to;
      // Never intentionally hold through a scheduled close. Close requests do not use this opening gate.
      if((long)t/86400!=dayKey || seconds+holdSeconds+3>=86400) return false;
      if(b>a && seconds>=a && seconds+holdSeconds+3<b) return true;
      if(b<=a && (seconds>=a || seconds+holdSeconds+3<b)) return true;
   }
   return false;
}

// Diagnostics are associated with one decision and never grant authority.
string rejection="-";
double checkedPrice=0;
long checkElapsed=-1,sendElapsed=-1;
ulong checkStart=0;
void RejectOpening(string reason)
{
   rejection=reason;
   unverified=false; result="rejected";
   Persist();
}

string FinalGate(string selected,long deadline)
{
   string running;
   if(!SessionOpen()) return "hours";
   if(!ReadRun(running) || running!=selected) return "run";
   if((long)TimeGMT()>=deadline) return "expired";
   return "-";
}

void CheckSignal()
{
   string r[],chosen;
   paused=!ReadRun(chosen) || !diskOK || lockReason!="ok" || dayLock;
   bool adaptive=Line("intent.tsv",r,21);
   bool sized=adaptive || Line("intent.tsv",r,18);
   bool timed=sized || Line("intent.tsv",r,15);
   if((!timed && !Line("intent.tsv",r,13)) || r[3]!=session || !HexText(r[7],20) || r[7]==decision) return;
   long ts=StringToInteger(r[4]),until=StringToInteger(r[5]);
   // A pre-send failure can leave an intent in the mailbox after its deadline. Only retire
   // one newer than the durable high-water mark and never reinterpret a prepared request.
   if(until<=(long)TimeGMT() && until>ts && until-ts<=3 && ts>created && HexText(r[6],20) &&
      diskOK && !disconnected && historyOK && !unverified && !closeInFlight && !remainingOrder &&
      BookIs(0)){
      checkElapsed=-1; sendElapsed=-1;
      decision=r[7]; created=ts; strategy=r[6]; entryOrder=positionID=0;
      result="rejected"; retcode=0; rejection="expired"; checkedPrice=0; Persist(); return;
   }
   // The old heartbeat and a still-valid request can survive a sub-second outage.
   // Expire that request normally above. Never execute it on the new feed.
   if(ts<=reconnectedAt || beat<=reconnectedAt) return;
   if(paused || !SafeOpen() || r[6]!=chosen || !TraceIsFresh((long)TimeGMT(),ts,until,created,boot)) return;
   long minutes=timed?StringToInteger(r[13]):1;
   double rr=timed?StringToDouble(r[14]):0;
   if(!ValidFrame(minutes) || !MathIsValidNumber(rr) || rr<0 || rr>20) return;
   holdSeconds=minutes*480;
   int side=(int)StringToInteger(r[8]);
   double vol=StringToDouble(r[9]),px=StringToDouble(r[10]),sl=StringToDouble(r[11]),tp=StringToDouble(r[12]);
   checkElapsed=-1; sendElapsed=-1;
   decision=r[7]; created=ts; strategy=chosen;
   entryOrder=positionID=0; expectedVolume=vol; bySide=side; result="rejected"; retcode=0;
   long serverAtCreation=ts+(long)TimeTradeServer()-(long)TimeGMT();
   rejection="-"; checkedPrice=0;
   if(!Persist()){ rejection="storage"; return; }
   if(serverAtCreation/86400!=dayKey){ RejectOpening("day"); return; }
   if(!SessionOpen()){ RejectOpening("hours"); return; }
   double worse=slip,better=slip,spread=0;
   if(adaptive){
      worse=StringToDouble(r[18]); better=StringToDouble(r[19]); spread=StringToDouble(r[20]);
      if(!MathIsValidNumber(worse) || !MathIsValidNumber(better) || !MathIsValidNumber(spread) ||
         worse<0 || worse>slip+1e-8 || better<worse || spread<0 ||
         Num(worse)!=r[18] || Num(better)!=r[19] || Num(spread)!=r[20]){
         RejectOpening("scope"); return;
      }
   }
   // One extra preflight for a moving quote. No path back here after OrderSend.
   for(int attempt=0;attempt<2;attempt++){
   if(!SymbolInfoTick(asset,quote)){ RejectOpening("quote"); return; }
   checkedPrice=side==1?quote.ask:quote.bid;
   if(MathAbs((long)TimeTradeServer()-quote.time)>4){ RejectOpening("stale"); return; }
   if(!TraceLots(vol,SymbolInfoDouble(asset,SYMBOL_VOLUME_MIN),SymbolInfoDouble(asset,SYMBOL_VOLUME_MAX),
                      SymbolInfoDouble(asset,SYMBOL_VOLUME_STEP))){ RejectOpening("lots"); return; }
   double allowance=0;
   if(sized){
      if(learningLot<=0 || r[15]!="learn-size-v1" || r[16]!=proof || !HexText(proof,64)){ RejectOpening("scope"); return; }
      allowance=StringToDouble(r[17]);
      if(!MathIsValidNumber(allowance) || allowance<=0 || Num(allowance)!=r[17] ||
         allowance>(AccountInfoDouble(ACCOUNT_EQUITY)-0.70*peak)/30.0+1e-7){ RejectOpening("budget"); return; }
   }
   if(learningLot>0 && ((!sized && vol!=learningLot) || learningLot!=SymbolInfoDouble(asset,SYMBOL_VOLUME_MIN) ||
      asset!="XAUUSD" || AccountInfoString(ACCOUNT_SERVER)!="Exness-MT5Trial14")){ RejectOpening("account"); return; }
   double stop=MathMax(SymbolInfoInteger(asset,SYMBOL_TRADE_STOPS_LEVEL),SymbolInfoInteger(asset,SYMBOL_TRADE_FREEZE_LEVEL))*_Point;
   if(!TraceGeometry(side,quote.bid,quote.ask,sl,tp,SymbolInfoDouble(asset,SYMBOL_TRADE_TICK_SIZE),stop)){ RejectOpening("geometry"); return; }
   MqlTradeRequest req={}; MqlTradeCheckResult check={}; MqlTradeResult answer={};
   req.action=TRADE_ACTION_DEAL; req.type=side==1 ? ORDER_TYPE_BUY:ORDER_TYPE_SELL;
   req.volume=vol; req.symbol=asset; req.magic=TRACE_MAGIC;
   req.price=side==1 ? quote.ask:quote.bid;
   req.sl=NormalizeDouble(sl,_Digits); req.tp=NormalizeDouble(tp,_Digits); req.comment="T"+decision;
   req.deviation=(ulong)MathFloor(slip/_Point);
   if((req.tp-req.price)*side<=0 || (req.price-req.sl)*side<=0 ||
      (rr>0 && (req.tp-req.price)*side+1e-8<rr*(req.price-req.sl)*side)){ RejectOpening("rr"); return; }
   if(!FillMode(req)){ RejectOpening("fill"); return; }
   if(!MathIsValidNumber(px) || px<=0){ RejectOpening("price"); return; }
   double change=side*(req.price-px);
   if(adaptive){
      if(quote.ask-quote.bid>spread+1e-8){ RejectOpening("spread"); return; }
      double opposite=change+spread-(quote.ask-quote.bid);
      if(change>worse+1e-8 || opposite>worse+1e-8 || change < -better-1e-8 ||
         -change>MathMax(slip,MathMin(MathAbs(px-sl),MathAbs(tp-px))/4)+1e-8){
         RejectOpening("drift"); return;
      }
   }else if(MathAbs(change)>slip){ RejectOpening("drift"); return; }
   double loss=0,margin=0;
   if(!OrderCalcProfit(req.type,asset,vol,req.price,req.sl-side*slip,loss)){ RejectOpening("profit"); return; }
   if(!OrderCalcMargin(req.type,asset,vol,req.price,margin)){ RejectOpening("margin_calc"); return; }
   if(margin>AccountInfoDouble(ACCOUNT_MARGIN_FREE)){ RejectOpening("margin"); return; }
   if(loss>=0 || !TraceWithinRisk(-loss+vol*cost,0,perCap,totalCap,dailyCap,dayBase,AccountInfoDouble(ACCOUNT_EQUITY),peak)){ RejectOpening("risk"); return; }
   if(sized){
      double adverse=0;
      if(!OrderCalcProfit(req.type,asset,vol,req.price+side*slip,req.sl-side*slip,adverse) ||
         !MathIsValidNumber(adverse) || adverse>=0){ RejectOpening("stress_calc"); return; }
      if(-adverse+vol*cost>allowance+1e-7){ RejectOpening("adverse"); return; }
   }
   if(!OrderCheck(req,check)){ retcode=check.retcode; RejectOpening("check"); return; }
   if(check.margin_free<=0){ retcode=check.retcode; RejectOpening("check_margin"); return; }
   StopRequests();
   if(!SafeOpen(attempt>0)){ RejectOpening("unsafe"); return; }
   string issue=FinalGate(strategy,until);
   if(issue!="-"){ RejectOpening(issue); return; }
   // Retain the least protective SL we accepted even if the terminal restarts before the fill.
   protectedSL=req.sl; adjusting=false; targetSL=0; targetTP=0;
   unverified=true; result="prepared";
   if(!Persist()) return;
   // Last-moment recheck after durable preparation. A restart never replays prepared requests.
   StopRequests();
   MqlTick fresh;
   if(!SafeOpen(true)){ RejectOpening("unsafe"); return; }
   issue=FinalGate(strategy,until);
   if(issue!="-"){ RejectOpening(issue); return; }
   if(!BookIs(0)){ RejectOpening("unsafe"); return; }
   if(!SymbolInfoTick(asset,fresh)){ RejectOpening("quote"); return; }
   if(fresh.bid!=quote.bid || fresh.ask!=quote.ask){
      checkedPrice=side==1?fresh.ask:fresh.bid;
      if(adaptive && attempt==0) continue;
      RejectOpening("changed"); return;
   }
   ulong sending=GetTickCount64();
   checkElapsed=(long)(sending-checkStart);
   bool ok=OrderSend(req,answer);
   sendElapsed=(long)(GetTickCount64()-sending);
   entryOrder=answer.order; retcode=answer.retcode; result="unknown";
   if(IsRejected(answer.retcode)){ unverified=false; result="rejected"; rejection="broker"; }
   else if(ok && answer.retcode==TRADE_RETCODE_DONE_PARTIAL) result="partial";
   else if(ok && (answer.retcode==TRADE_RETCODE_PLACED || answer.retcode==TRADE_RETCODE_DONE)) result="accepted";
   forceHistory=true; Persist();
   historyOK=Reconcile(); Monitor();
   return;
   }
}

void OpenSignal()
{
   string prior=decision;
   checkStart=GetTickCount64();
   CheckSignal();
   if(prior!=decision && checkElapsed<0) checkElapsed=(long)(GetTickCount64()-checkStart);
}

void Publish()
{
   if(!Bound()) return;
   int f=BeginFrame("guard");
   if(f==INVALID_HANDLE){ Block("storage"); diskOK=false; return; }
   bool active=InpEnableDemo && MQLInfoInteger(MQL_TRADE_ALLOWED) &&
        TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) &&
        AccountInfoInteger(ACCOUNT_TRADE_EXPERT);
   reportedReady=diskOK && !disconnected && TerminalInfoInteger(TERMINAL_CONNECTED);
   bool flat=BookIs(0) && !unverified && !closeInFlight && !remainingOrder;
   long lastUtc=lastDeal>0 ? lastDeal/1000-((long)TimeTradeServer()-(long)TimeGMT()):0;
   string lock=lockReason!="ok"?lockReason:(dayLock?"day":"ok");
   FileWrite(f,"guard",TRACE_VERSION,(long)TimeGMT(),owner,asset,session,(int)active,(int)historyOK,(int)flat,
       lock,Num(peak),Num(dayBase),decision,result,entryOrder,positionID,(int)reportedReady,(int)paused,
       (int)foreign,(int)cashChanged,lastUtc,(int)closeInFlight,lastStop,retcode,boot,(int)unverified,
       (int)liquidate,beat,(int)drawdown,proof,continuousSince,dayKey,(learningLot>0?"learn-size-v1":"brackets-v3"),
       "23.21",result=="rejected"?rejection:"-",Num(checkedPrice),
       TerminalInfoInteger(TERMINAL_PING_LAST),checkElapsed,sendElapsed);
   int n=0;
   for(int i=0;i<PositionsTotal();i++){
      if(PositionGetTicket(i)>0 && Owned()){ FileWrite(f,"owned",positionID); n++; }
   }
   for(int i=0;i<OrdersTotal();i++){
      ulong ticket=OrderGetTicket(i);
      if(ticket && PendingKnown(ticket)){ FileWrite(f,"ownedorder",ticket); n++; }
   }
   if(!CommitFrame(f,"guard",n)){ Block("storage"); diskOK=false; }
}

int OnInit()
{
   if(MQLInfoInteger(MQL_TESTER) || !DemoAccount() || !IsTraceGold(_Symbol)) return INIT_FAILED;
   singleton=FileOpen(TRACE_DIR+"one-writer.lock",FILE_WRITE|FILE_BIN);
   if(singleton==INVALID_HANDLE) return INIT_FAILED;
   owner=Fingerprint(); asset=_Symbol; boot=(long)TimeGMT();
   if(!HexText(owner,32)) return INIT_FAILED;
   if(!Restore()){ diskOK=false; session="-"; Block("storage"); }
   if(!EventSetMillisecondTimer(50)) return INIT_FAILED;
   return INIT_SUCCEEDED;
}

void OnTick()
{
   if(!Bound() || session=="-" || !TerminalInfoInteger(TERMINAL_CONNECTED)) return;
   if(forceHistory || disconnected) historyOK=Reconcile();
   Monitor();
   // Price only. This can never refresh account, history or approval.
   if(paused || !SafeOpen() || MathAbs((long)TimeGMT()-beat)>3) return;
   MqlTick latest;
   if(!SymbolInfoTick(asset,latest)) return;
   int f=BeginFrame("entry_quote");
   if(f==INVALID_HANDLE) return;
   if(FileWrite(f,"entry_quote",TRACE_VERSION,owner,asset,session,boot,(long)TimeGMT(),
                latest.time_msc,Num(latest.bid),Num(latest.ask))==0){ FileClose(f); return; }
   CommitFrame(f,"entry_quote",0);
}

void OnTimer()
{
   if(!Bound()) return;
   long t=(long)TimeGMT();
   ulong ms=GetTickCount64();
   // New sized requests get a full safety cycle sooner. Keep regular checks at 200 ms.
   if(ms>lastMonitor && ms-lastMonitor<200 && TerminalInfoInteger(TERMINAL_CONNECTED) && !disconnected){
      string incoming[];
      if(paused || (!Line("intent.tsv",incoming,21) && !Line("intent.tsv",incoming,18)) || incoming[3]!=session || incoming[7]==decision) return;
   }
   if(!TerminalInfoInteger(TERMINAL_CONNECTED)){
      disconnected=true; paused=true; historyOK=false; forceHistory=true;
      if(session!="-") Persist();
   }else{
      if(lastMonitor>0 && ms-lastMonitor>6000){ disconnected=true; forceHistory=true; }
      lastMonitor=ms;
      if(forceHistory || t-lastHistory>=3) historyOK=Reconcile();
      // Monitor handles active sessions only. A pre-approval network gap or
      // an input change can leave disconnected set without a session to reconcile.
      // Clear only the transport flag after fresh history, never a safety lock.
      if(session=="-" && disconnected && historyOK && diskOK && lockReason=="ok" &&
         !unverified && !closeInFlight && !remainingOrder && BookIs(0) &&
         TerminalInfoInteger(TERMINAL_CONNECTED)){
         disconnected=false; paused=true;
      }
      if(InpEnableDemo && diskOK && !disconnected && Arm()) historyOK=Reconcile();
      StopRequests();
      Monitor();
      if(session!="-" && !ReleaseStop() && !ReleaseGap()){ ManagePosition(); OpenSignal(); }
   }
   if(ms-lastPublish>=400){ Publish(); lastPublish=ms; }
}

void OnTradeTransaction(const MqlTradeTransaction &tx,const MqlTradeRequest &request,const MqlTradeResult &answer)
{
   forceHistory=true;
   if(tx.type==TRADE_TRANSACTION_DEAL_ADD && Bound() && session!="-"){
      historyOK=Reconcile();
      Monitor();
   }
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   if(singleton!=INVALID_HANDLE){
      paused=true; disconnected=true; historyOK=false;
      if(session!="-") Persist();
      Publish();
      FileClose(singleton); singleton=INVALID_HANDLE;
   }
}

// Optional position reduction for the single, already approved decision.
// A TP change requires a tighter SL. Extension also requires a profit-side stop.
void ManagePosition()
{
   if(!ReadyToSend() || !historyOK || !diskOK || closeInFlight || unverified || liquidate ||
      positionID==0 || PositionsTotal()!=1 || OrdersTotal()!=0 || foreign || decision=="-") return;
   string r[];
   bool joint=Line("manage.tsv",r,16);
   if((!joint && !Line("manage.tsv",r,15)) || r[3]!=session || r[6]!=decision || r[7]!=strategy) return;
   long stamp=StringToInteger(r[4]),expiry=StringToInteger(r[5]);
   if(!TraceIsFresh((long)TimeGMT(),stamp,expiry,lastManage,boot)) return;
   ulong ticket=(ulong)StringToInteger(r[9]);
   if(!ticket || positionID!=(ulong)StringToInteger(r[8]) || !PositionSelectByTicket(ticket) || !Owned()) return;
   double v=StringToDouble(r[10]),before=StringToDouble(r[12]),target=StringToDouble(r[13]),tp=StringToDouble(r[14]);
   if(!MathIsValidNumber(v) || !MathIsValidNumber(before) || !MathIsValidNumber(tp) ||
       MathAbs(PositionGetDouble(POSITION_VOLUME)-v)>1e-8 ||
       MathAbs(PositionGetDouble(POSITION_SL)-before)>1e-8 ||
       MathAbs(PositionGetDouble(POSITION_TP)-tp)>1e-8 || before<=0 || tp<=0) return;
   if(r[11]=="reduce"){
      lastManage=stamp;
      liquidate=true;
      if(Persist()) CloseOwned(ticket);
      return;
   }
   if(r[11]!="tighten" || lockReason!="ok" || adjusting || (target-before)*bySide<=0) return;
   double take=joint?StringToDouble(r[15]):tp;
   double entry=PositionGetDouble(POSITION_PRICE_OPEN);
   if(!MathIsValidNumber(target) || !MathIsValidNumber(take) || !MathIsValidNumber(entry) ||
      entry<=0 || take<=0 || (joint && ((take-entry)*bySide<=0 ||
      ((take-tp)*bySide>0 && (target-entry)*bySide<=0)))) return;
   MqlTick market;
   if(!SymbolInfoTick(asset,market) || MathAbs((long)TimeTradeServer()-market.time)>4) return;
   double stop=MathMax(SymbolInfoInteger(asset,SYMBOL_TRADE_STOPS_LEVEL),SymbolInfoInteger(asset,SYMBOL_TRADE_FREEZE_LEVEL))*_Point;
   if(!TraceGeometry(bySide,market.bid,market.ask,target,take,SymbolInfoDouble(asset,SYMBOL_TRADE_TICK_SIZE),stop)) return;
   MqlTradeRequest req={}; MqlTradeResult answer={}; MqlTradeCheckResult check={};
   req.action=TRADE_ACTION_SLTP; req.symbol=asset; req.position=ticket; req.magic=TRACE_MAGIC;
   req.sl=NormalizeDouble(target,_Digits); req.tp=NormalizeDouble(take,_Digits);
   if(!OrderCheck(req,check)) return;
   adjusting=true; targetSL=req.sl; targetTP=req.tp; lastManage=stamp;
   if(!Persist() || !ReadyToSend() || (long)TimeGMT()>=expiry || !PositionSelectByTicket(ticket) ||
      !Owned() || MathAbs(PositionGetDouble(POSITION_SL)-before)>1e-8 ||
      MathAbs(PositionGetDouble(POSITION_VOLUME)-v)>1e-8 || MathAbs(PositionGetDouble(POSITION_TP)-tp)>1e-8) return;
   bool sent=OrderSend(req,answer);
   retcode=answer.retcode;
   if(!sent || IsRejected(answer.retcode)) Block("ambiguous");
   forceHistory=true;
   Monitor();
}

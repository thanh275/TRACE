#property service
#property version "21.10"
#property description "TRACE | USD economic calendar for Exness Demo | read-only"
#include "TraceCommon.mqh"

// Separate service so that a calendar timeout cannot stall quotes or protection.
string CleanCell(string value)
{
   StringReplace(value,"\t"," ");
   StringReplace(value,"\n"," ");
   StringReplace(value,"\r"," ");
   return StringSubstr(value,0,160);
}

string ValueField(long value)
{
   if(value==LONG_MIN) return "-";
   return (string)value;
}

// This file reports transport health only. It can never replace a calendar frame.
void CalendarState(string who,string state,int error=0,int count=0)
{
   if(StringLen(who)!=32) return;
   int f=BeginFrame("calendar_state");
   if(f==INVALID_HANDLE) return;
   if(FileWrite(f,"calendar_state",TRACE_VERSION,who,(long)TimeGMT(),state,error,count)==0){
      FileClose(f); return;
   }
   CommitFrame(f,"calendar_state",0);
}

bool ExportUSD(const string name,string who,long stamp,long offset,long first,long until,bool &split)
{
   bool past=(name=="calendar_past");
   string prefix=past?"past_":"";
   CalendarState(who,prefix+"reading");
   int f=BeginFrame(name);
   if(f==INVALID_HANDLE){ CalendarState(who,prefix+"write",GetLastError()); return false; }
   if(FileWrite(f,name,TRACE_VERSION,who,stamp,offset,first,until,"USD")==0){
      int io=GetLastError(); FileClose(f); CalendarState(who,prefix+"write",io); return false;
   }
   // After a timeout, retry the SAME window in daily pieces. Never publish an incomplete page.
   long step=split ? 86400 : (until-first);
   int written=0;
   for(long begin=first;begin<until;begin+=step){
      if(IsStopped() || !DemoAccount() || Fingerprint()!=who || !TerminalInfoInteger(TERMINAL_CONNECTED)){
         FileClose(f); return false;
      }
      long finish=begin+step;
      if(finish>until) finish=until;
      MqlCalendarValue records[];
      ResetLastError();
      int n=CalendarValueHistory(records,(datetime)begin,(datetime)finish,NULL,"USD");
      int err=GetLastError();
      if(n<0 || n+written>4000 || err!=0){
         if(err==5401 || err==5400) split=true;
         FileClose(f);
         CalendarState(who,prefix+"query",err,written);
         return false;
      }
      for(int i=0;i<n;i++){
         if(IsStopped()){ FileClose(f); return false; }
         if(records[i].time<begin || records[i].time>=finish) continue;
         MqlCalendarEvent e;
         ResetLastError();
         if(!CalendarEventById(records[i].event_id,e)){
            int lookup=GetLastError(); FileClose(f);
            CalendarState(who,prefix+"event",lookup,written); return false;
         }
         if(FileWrite(f,records[i].id,e.id,(long)records[i].time,(long)records[i].period,
             records[i].revision,(int)e.importance,(int)(e.time_mode==CALENDAR_TIMEMODE_DATETIME),
             CleanCell(e.event_code),CleanCell(e.name),ValueField(records[i].actual_value),
             ValueField(records[i].forecast_value),ValueField(records[i].prev_value),
             ValueField(records[i].revised_prev_value),(int)e.unit,(int)e.multiplier)==0){
            int io=GetLastError(); FileClose(f); CalendarState(who,prefix+"write",io,written); return false;
         }
         written++;
      }
      if(MathAbs((long)TimeGMT()-stamp)>60){
         FileClose(f); CalendarState(who,prefix+"late",0,written); split=true; return false;
      }
   }
   if(!DemoAccount() || !TerminalInfoInteger(TERMINAL_CONNECTED) || Fingerprint()!=who || IsStopped()){
      FileClose(f); return false;
   }
   if(!CommitFrame(f,name,written)){
      CalendarState(who,prefix+"write",GetLastError(),written); return false;
   }
   if(!past && written==0){
      CalendarState(who,"empty"); return false;
   }
   CalendarState(who,prefix+"ready",0,written);
   return true;
}

void OnStart()
{
   int lock=FileOpen(TRACE_DIR+"calendar.lock",FILE_WRITE|FILE_BIN);
   if(lock==INVALID_HANDLE) return;
   long last=0,next=0,notice=0;
   bool split=false,past_split=false;
   while(!IsStopped()){
      Sleep(1000);
      if(IsStopped()) break;
      if(!DemoAccount() || !TerminalInfoInteger(TERMINAL_CONNECTED)) continue;
      long stamp=(long)TimeGMT();
      if(stamp<next) continue;
      string path=TRACE_DIR+"calendar.run";
      string who=Fingerprint();
      if(StringLen(who)!=32) continue;
      if(!FileIsExist(path)){
         if(stamp>=notice){ CalendarState(who,"idle"); notice=stamp+15; }
         continue;
      }
      int f=FileOpen(path,FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ,0,CP_UTF8);
      if(f==INVALID_HANDLE){
         int io=GetLastError();
         if(stamp>=notice){ CalendarState(who,"request",io); notice=stamp+15; }
         continue;
      }
      string row=FileSize(f)<180?FileReadString(f):"";
      FileClose(f);
      string parts[];
      if(StringSplit(row,'\t',parts)!=4 || parts[0]!=TRACE_VERSION || parts[1]!=who){
         if(stamp>=notice){ CalendarState(who,"identity"); notice=stamp+15; }
         continue;
      }
      long request=StringToInteger(parts[2]),end=StringToInteger(parts[3]);
      if(MathAbs(request-stamp)>12){
         if(stamp>=notice){ CalendarState(who,"idle"); notice=stamp+15; }
         continue;
      }
      if(request<=last) continue;
      long server=(long)TimeTradeServer();
      long offset=(long)MathRound((double)(server-stamp)/60)*60;
      if(MathAbs(offset)>14*3600 || MathAbs(server-stamp-offset)>5){
         if(stamp>=notice){ CalendarState(who,"clock"); notice=stamp+15; }
         continue;
      }
      last=request;
      next=stamp+15;
      if(!ExportUSD("calendar",who,stamp,offset,stamp+offset-86400,stamp+offset+7*86400,split)) continue;
      if(end>0 && end%86400==0 && end<=server && end>631152000 && !PositionsTotal() && !OrdersTotal()
         && MathAbs((long)TimeGMT()-stamp)<=10)
         ExportUSD("calendar_past",who,stamp,offset,end-14*86400,end,past_split);
   }
   FileClose(lock);
}

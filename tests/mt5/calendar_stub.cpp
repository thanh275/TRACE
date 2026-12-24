// MQL service logic in isolation. The fake terminal has no real filesystem or order channel.
#define TRACE_READER_TEST
#include "terminal_stub.cpp"
#include <climits>

static int steps=0;
static bool stopped=false;
bool IsStopped(){return stopped;}
void Sleep(int){if(++steps>1) stopped=true;}
static int errorValue=0,queries=0;
void ResetLastError(){errorValue=0;}
int GetLastError(){return errorValue;}
void StringReplace(string &s,string from,string to) {
    size_t pos=0;
    while((pos=s.find(from,pos))!=string::npos) {s.replace(pos,from.size(),to);pos+=to.size();}
}
const int CALENDAR_TIMEMODE_DATETIME=0;
struct MqlCalendarValue {
    long id,event_id,time,period,revision,actual_value,forecast_value,prev_value,revised_prev_value;
};
struct MqlCalendarEvent {
    long id;
    int importance,time_mode;
    string event_code,name;
    int unit,multiplier;
};
bool CalendarEventById(long id,MqlCalendarEvent&ev){
    ev={id,3,0,"cpi","Consumer\tPrice\nIndex",1,0};
    if(scenario=="delay")clockSeconds+=75;
    return id==12 && scenario!="lookup";
}
int CalendarValueHistory(vector<MqlCalendarValue>&data,datetime start,datetime end,void *,string currency) {
    assert(currency=="USD");
    queries++;
    if(scenario=="timeout"){errorValue=5401;return -1;}
    if(scenario=="failed")return -1;
    if(scenario=="split_lost" && queries==5){errorValue=5401;return -1;}
    if(scenario=="empty")return 0;
    bool past=(end-start)==14*86400;
    long t=past?end-3600:clockSeconds+1200;
    data.push_back({past?2:1,12,t,0,0,past?1550000L:LONG_MIN,1800000,0,-100000});
    data.push_back({3,12,end,0,0,0,0,0,0});
    return (int)data.size();
}
#include "calendar-body.hpp"

int main(int argc,char **argv) {
    assert(argc==2);
    scenario=argv[1];
    if(scenario=="offline")connected=false;
    if(scenario=="real")testDemo=false;
    if(scenario=="exposure")heldLots=.1;
    if(scenario=="busy")FileOpen(TRACE_DIR+"calendar.lock",FILE_WRITE|FILE_BIN);
    string uid=scenario=="foreign"?string(32,'f'):Fingerprint();
    long end=clockSeconds/86400*86400;
    if(scenario=="live_only" || scenario=="invalid")end=0;
    if(scenario=="future")end+=86400;
    long stamp=clockSeconds-(scenario=="expired"?13:0);
    if(scenario!="no_request")
        filesystem[TRACE_DIR+"calendar.run"]=TRACE_VERSION+"\t"+uid+"\t"+to_string(stamp)+"\t"+to_string(end)+"\r\n";
    if(scenario=="invalid")filesystem[TRACE_DIR+"calendar.run"]="wrong";
    if(scenario=="split" || scenario=="split_lost"){
        bool split=true;
        bool ok=ExportUSD("calendar",uid,clockSeconds,0,clockSeconds-86400,clockSeconds+604800,split);
        assert(ok==(scenario=="split") && queries==(ok?8:5));
    } else OnStart();
    assert(!sentBuys && !sentCloses);
    for(string name:{"calendar","calendar_past","calendar_state"}) {
        auto entry=filesystem.find(TRACE_DIR+name+".tsv");
        if(entry!=filesystem.end())cout<<name<<" "<<entry->second.size()<<"\n"<<entry->second;
    }
    return 0;
}

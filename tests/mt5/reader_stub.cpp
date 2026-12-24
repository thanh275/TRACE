// Test engine for the exact MQL reader source. No Wine, user files, network or order calls.
#define TRACE_READER_TEST
#include "terminal_stub.cpp"
struct MqlRates { long time;double open,high,low,close;int tick_volume,spread; };
constexpr double EMPTY_VALUE=1e50;
static bool finished=false;
static map<string,string> captured;
static int steps=0;
bool IsStopped(){return finished;}
void Sleep(int){
    captured=filesystem;
    steps++;
    if((scenario=="repeat"||scenario=="ack"||scenario=="bad_ack") && steps<2){
        if(scenario!="repeat"){
            string path="TRACE_R21\\ticks.tsv";
            auto raw=captured.at(path);
            auto end=raw.find("\r\n");
            string token=raw.substr(0,end);
            vector<string> fields;
            assert(StringSplit(token,'\t',fields)==7);
            string uid=scenario=="bad_ack"?string(32,'f'):fields[2];
            filesystem["TRACE_R21\\ticks.ack"]=fields[1]+"\t"+uid+"\t"+fields[3]+"\t"+fields[6]+"\r\n";
        }
        clockSeconds++;return;
    }
    finished=true;
}
long TimeCurrent(){return clockSeconds;}
int SymbolsTotal(bool){return scenario=="ambiguous_gold"?2:1;}
string SymbolName(int n,bool){return n?"XAUUSDx":"XAUUSDm";}
void IndicatorRelease(int){}
int iRSI(string,int,int,int){return 1;}
int iMA(string,int,int,int,int,int){return 2;}
int iATR(string,int,int){return scenario=="indicators"?INVALID_HANDLE:3;}
long iTime(string,int,int){return clockSeconds-clockSeconds%60;}
int Bars(string,int){return 8193;}
int iBarShift(string,int,long from,bool exact){
    assert(exact);
    long seconds=iTime("",0,0)-from;
    if(seconds<0||seconds%60)return -1;
    return static_cast<int>(seconds/60);
}
double OrderGetDouble(int){return .02;}
template<class T> int ArrayResize(vector<T>&a,int n,int){
    a.resize(n);
    return n;
}
double closeAt(int shift){return 2500.-.01*shift;}
int CopyRates(string,int,int start,int n,vector<MqlRates>&out){
    if(scenario=="short_first"&&start==1)n=930;
    if(scenario=="short_second"&&start>1)n=560;
    for(int i=0;i<n;i++){
        int shift=start+n-1-i;
        double px=closeAt(shift);
        out.push_back({iTime("",0,0)-60*shift,px-.01,px+.03,px-.04,px,170,20});
    }
    return n;
}
int CopyBuffer(int handle,int,int start,int n,vector<double>&out){
    for(int i=0;i<n;i++)out.push_back(handle==1?100.:(handle==2?closeAt(start+n-i-1)-.095:.07));
    return n;
}
int CopyTicksRange(string,vector<MqlTick> &out,int,ulong from,ulong to){
    for(ulong ms=to-1000;ms<=to;ms+=1000){
        if(ms<from)continue;
        for(int n=0;n<2;n++){
            MqlTick t;
            t.bid=2500+n*.01;t.ask=t.bid+.2;t.time_msc=ms;
            out.push_back(t);
        }
    }
    return (int)out.size();
}
#include "reader-body.hpp"
int main(int argc,char **argv){
    assert(argc==2);
    scenario=argv[1];
    if(scenario=="offline")connected=false;
    if(scenario=="real")testDemo=false;
    if(scenario=="no_quote")bid=0;
    if(scenario=="position" || scenario=="past_exposed"){heldLots=.1;heldSL=2490;}
    if(scenario!="no_request")filesystem[TRACE_DIR+"reader.run"]=to_string(clockSeconds-(scenario=="expired"?21:0))+"\r\n";
    if(scenario=="paid"||scenario=="monthly_fee"||scenario=="incomplete"){
        MqlTradeRequest one={};
        one.symbol=_Symbol;one.type=ORDER_TYPE_BUY;one.volume=.2;
        deals.push_back(one);times.push_back(clockSeconds-2000);
        one.position=501;one.type=ORDER_TYPE_SELL;one.volume=.1;
        deals.push_back(one);times.push_back(clockSeconds-1000);
        if(scenario!="incomplete"){deals.push_back(one);times.push_back(clockSeconds-500);}
    }
    if(scenario.rfind("past_",0)==0) {
        string uid=scenario=="past_other"?string(32,'1'):Fingerprint();
        long ts=clockSeconds-(scenario=="past_stale"?9:0);
        long end=clockSeconds/900*900000-1;
        if(scenario=="past_future")end+=900000;
        long begin=end-(scenario=="past_large"?1799999:899999);
        filesystem[TRACE_DIR+"past.run"]=TRACE_VERSION+"\t"+uid+"\t"+_Symbol+"\t"+to_string(ts)+"\t"+to_string(begin)+"\t"+to_string(end)+"\r\n";
    }
    OnStart();
    assert(!sentBuys && !sentCloses);
    for(string key:{"status","bars","history","account","ticks","fees","past"}){
        auto row=captured.find(TRACE_DIR+key+".tsv");
        if(row!=captured.end())cout<<key<<" "<<row->second.size()<<"\n"<<row->second;
    }
    return 0;
}

// Only the MQL5 platform functions are simulated. All trading functions below operate in RAM.
#include <CommonCrypto/CommonDigest.h>
#include <string>
#include <sstream>
#include <map>
#include <iostream>
#include <cmath>
#include <cassert>
#include <vector>
#include <algorithm>
using std::string;
using std::vector;
using std::map;
using std::to_string;
using datetime=long;
using ushort=unsigned short;
using uchar=unsigned char;
using ulong=unsigned long;
using ENUM_DAY_OF_WEEK=int;
using ENUM_DEAL_REASON=int;
enum {DEAL_REASON_CLIENT=0,DEAL_REASON_MOBILE=1,DEAL_REASON_WEB=2,DEAL_REASON_SL=4,DEAL_REASON_TP=5,DEAL_REASON_SO=6};
string EnumToString(int x){
    if(x==DEAL_REASON_CLIENT)return "DEAL_REASON_CLIENT";
    if(x==DEAL_REASON_MOBILE)return "DEAL_REASON_MOBILE";
    if(x==DEAL_REASON_WEB)return "DEAL_REASON_WEB";
    if(x==DEAL_REASON_SL)return "DEAL_REASON_SL";
    if(x==DEAL_REASON_TP)return "DEAL_REASON_TP";
    return "DEAL_REASON_EXPERT";
}
using std::cout;

enum { TERMINAL_BUILD,TERMINAL_MAXBARS,ACCOUNT_LEVERAGE,ACCOUNT_BALANCE,SYMBOL_SELECT,
SYMBOL_POINT,SYMBOL_TRADE_TICK_VALUE_LOSS,SYMBOL_TRADE_CONTRACT_SIZE,SYMBOL_SWAP_MODE,SYMBOL_SWAP_LONG,SYMBOL_SWAP_SHORT,
POSITION_PRICE_OPEN,POSITION_PROFIT,POSITION_SWAP,POSITION_TIME_MSC,ORDER_VOLUME_INITIAL,ORDER_VOLUME_CURRENT,ORDER_TIME_SETUP_MSC,
PRICE_CLOSE,MODE_EMA,PERIOD_M1,COPY_TICKS_ALL,ACCOUNT_LOGIN,ACCOUNT_COMPANY,ACCOUNT_SERVER,ACCOUNT_CURRENCY,ACCOUNT_TRADE_MODE,ACCOUNT_TRADE_MODE_DEMO,ACCOUNT_TRADE_MODE_REAL,
ACCOUNT_TRADE_ALLOWED,ACCOUNT_TRADE_EXPERT,ACCOUNT_EQUITY,ACCOUNT_MARGIN_FREE,ACCOUNT_MARGIN_MODE,ACCOUNT_MARGIN_MODE_RETAIL_HEDGING,
SYMBOL_CURRENCY_BASE,SYMBOL_CURRENCY_PROFIT,SYMBOL_TRADE_TICK_SIZE,SYMBOL_TRADE_MODE,SYMBOL_TRADE_MODE_FULL,
SYMBOL_TRADE_STOPS_LEVEL,SYMBOL_TRADE_FREEZE_LEVEL,SYMBOL_VOLUME_MIN,SYMBOL_VOLUME_STEP,SYMBOL_VOLUME_MAX,
SYMBOL_ORDER_MODE,SYMBOL_FILLING_MODE,ORDER_FILLING_FOK,ORDER_FILLING_IOC,
DEAL_COMMENT,DEAL_COMMISSION,DEAL_ENTRY,DEAL_FEE,DEAL_MAGIC,DEAL_ORDER,DEAL_POSITION_ID,DEAL_PRICE,
DEAL_PROFIT,DEAL_REASON,DEAL_SWAP,DEAL_SYMBOL,DEAL_TIME_MSC,DEAL_TYPE,DEAL_TYPE_COMMISSION,
DEAL_TYPE_COMMISSION_DAILY,DEAL_TYPE_COMMISSION_MONTHLY,DEAL_VOLUME,
POSITION_IDENTIFIER,POSITION_MAGIC,POSITION_SL,POSITION_TP,POSITION_SYMBOL,POSITION_TYPE,POSITION_VOLUME,
ORDER_POSITION_ID,ORDER_REASON,ORDER_REASON_CLIENT,ORDER_REASON_WEB,ORDER_REASON_MOBILE,ORDER_REASON_SL,ORDER_REASON_TP,ORDER_REASON_SO,ORDER_TYPE,ORDER_COMMENT,ORDER_SYMBOL,ORDER_MAGIC,ORDER_TYPE_BUY,ORDER_TYPE_SELL,ORDER_TYPE_BUY_LIMIT,
ORDER_TYPE_SELL_STOP_LIMIT,ORDER_STATE,ORDER_STATE_FILLED,ORDER_STATE_CANCELED,ORDER_STATE_REJECTED,ORDER_STATE_EXPIRED,
TRADE_ACTION_DEAL,TRADE_ACTION_SLTP,TRADE_ACTION_REMOVE,TRADE_RETCODE_CLIENT_DISABLES_AT,TRADE_RETCODE_DONE,TRADE_RETCODE_DONE_PARTIAL,
TRADE_RETCODE_INVALID,TRADE_RETCODE_INVALID_FILL,TRADE_RETCODE_INVALID_PRICE,TRADE_RETCODE_INVALID_STOPS,
TRADE_RETCODE_INVALID_VOLUME,TRADE_RETCODE_MARKET_CLOSED,TRADE_RETCODE_NO_MONEY,TRADE_RETCODE_PLACED,TRADE_RETCODE_PRICE_CHANGED,
TRADE_RETCODE_REJECT,TRADE_RETCODE_REQUOTE,TRADE_RETCODE_SERVER_DISABLES_AT,TRADE_RETCODE_TRADE_DISABLED,TRADE_TRANSACTION_DEAL_ADD,
MQL_TESTER,MQL_TRADE_ALLOWED,TERMINAL_CONNECTED,TERMINAL_PING_LAST,TERMINAL_TRADE_ALLOWED,CP_UTF8,CRYPT_HASH_SHA256,WHOLE_ARRAY};
enum {POSITION_TYPE_BUY=0,POSITION_TYPE_SELL=1,DEAL_ENTRY_IN=0,DEAL_ENTRY_OUT=1,
      DEAL_ENTRY_OUT_BY=3,DEAL_TYPE_BUY=0,DEAL_TYPE_SELL=1};
enum {SYMBOL_ORDER_MARKET=1,SYMBOL_ORDER_SL=16,SYMBOL_ORDER_TP=32,SYMBOL_FILLING_FOK=1,SYMBOL_FILLING_IOC=2,
      FILE_ANSI=16,FILE_BIN=8,FILE_CSV=32,FILE_READ=1,FILE_REWRITE=128,FILE_SHARE_READ=64,FILE_TXT=4,FILE_WRITE=2,
      INIT_FAILED=1,INIT_SUCCEEDED=0,INVALID_HANDLE=-1};
struct MqlTick { double bid=2500,ask=2500.2; long time=0,time_msc=0; int flags=6; };
struct MqlTradeRequest { int action,type,type_filling; ulong order,position,magic,deviation; double price,volume,sl,tp; string symbol,comment; };
struct MqlTradeResult { uint retcode; ulong order; };
struct MqlTradeCheckResult { uint retcode; double margin_free; };
struct MqlTradeTransaction { int type; };
struct MqlDateTime { int day_of_week; };

static bool testDemo=true,connected=true,allowed=true,goodIO=true,manual=false,wrongLogin=false,historyAvailable=true;
static double equity=10000,heldLots=0,heldSL=0,bid=2500,ask=2500.2,marginFree=10000;
static long clockSeconds=1765152100;
static string scenario;
static int sentBuys=0,sentCloses=0,cancels=0;
static bool pendingServer=false,wireMode=false;
static double wireTP=2504,wireEntry=2499;
const int _Digits=2;
const double _Point=0.01;
const string _Symbol="XAUUSD";
#define MathRound std::round
#define MathIsValidNumber std::isfinite
#define MathFloor std::floor
#define MathCeil std::ceil
#define MathAbs std::abs
#define MathMax(a,b) ((a)>(b)?(a):(b))
#define MathMin(a,b) ((a)<(b)?(a):(b))

template<class T> string toText(T x){return std::to_string(x);}
int StringLen(const string&s){return (int)s.size();}
ushort StringGetCharacter(const string&s,int i){return s.at(i);}
string StringSubstr(const string&s,int i,size_t n=string::npos){return s.substr(i,n);}
int StringFind(const string&s,const string&q){return (int)s.find(q);}
void StringToLower(string &s){for(char &c:s)c=tolower(c);}
double StringToDouble(const string&s){return std::strtod(s.c_str(),nullptr);}
long StringToInteger(const string&s){return std::strtol(s.c_str(),nullptr,10);}
int StringToCharArray(string s,vector<uchar>&v,int,int,int){v.assign(s.begin(),s.end());v.push_back(0);return (int)v.size();}
int CryptEncode(int,vector<uchar>&v,vector<uchar>&,vector<uchar>&out){out.resize(32);CC_SHA256(v.data(),(CC_LONG)v.size(),out.data());return 32;}
string StringFormat(const string &format,int i){char buf[16];snprintf(buf,sizeof(buf),format.c_str(),i);return buf;}
string DoubleToString(double x,int n){char buf[128];snprintf(buf,sizeof(buf),"%.*f",n,x);return buf;}
double NormalizeDouble(double x,int n){return std::round(x*std::pow(10,n))/std::pow(10,n);}
int StringSplit(string s,char c,vector<string>&out){
    out.clear();
    std::istringstream ss(s);
    string word;
    while(std::getline(ss,word,c))out.push_back(word);
    return (int)out.size();
}
static map<string,string> filesystem;
static map<int,string> handles;
static int nextFile=1;
int FileOpen(string path,int flags,int sep=0,int cp=0){
    if(flags&FILE_WRITE){
        if(!goodIO)return -1;
        for(auto const& [fd,name]:handles)if(name==path)return -1;
        filesystem[path]="";
    }
    if(!filesystem.count(path))return -1;
    handles[nextFile]=path;
    return nextFile++;
}
bool FileIsExist(string path){return filesystem.count(path);}
void FileClose(int h){handles.erase(h);}
void FileFlush(int){}
long FileSize(int h){return filesystem.at(handles.at(h)).size();}
bool FileIsEnding(int){return true;}
string FileReadString(int h){
    auto data=filesystem.at(handles.at(h));
    return data.substr(0,data.find_first_of("\r\n"));
}
int FileWriteString(int h,string s){
    if(!goodIO)return 0;
    filesystem.at(handles.at(h))+=s;
    return (int)s.size();
}
template<class... Args> int FileWrite(int h, Args... args){
    std::ostringstream out;
    int n=0;
    ((out<<(n++?"\t":"")<<args),...);
    return FileWriteString(h,out.str()+"\r\n");
}
bool FileMove(string p,int,string q,int){
    if(!goodIO||!filesystem.count(p))return false;
    filesystem[q]=filesystem.at(p);filesystem.erase(p);
    if(scenario=="lost_close_permission" && equity==7000 && allowed && q.find(".state")!=string::npos){
        allowed=false;scenario="permission_lost";
    }
    return true;
}

long TimeGMT(){return clockSeconds;}
long TimeTradeServer(){return clockSeconds;}
ulong GetTickCount64(){return (ulong)(clockSeconds-1765152000)*1000;}
bool TimeToStruct(long,MqlDateTime&d){d.day_of_week=1;return true;}
bool EventSetMillisecondTimer(int){return true;}
void EventKillTimer(){}
int MQLInfoInteger(int k){return k==MQL_TRADE_ALLOWED && allowed;}
int TerminalInfoInteger(int k){
    if(k==TERMINAL_BUILD)return 5001;
    if(k==TERMINAL_MAXBARS)return 100000;
    if(k==TERMINAL_PING_LAST)return 60000;
    return k==TERMINAL_CONNECTED?connected:allowed;
}
string AccountInfoString(int k){
    if(scenario=="other_demo" || scenario=="real"){
        return k==ACCOUNT_CURRENCY?"EUR":k==ACCOUNT_COMPANY?"Other":"Other Broker";
    }
    if(k==ACCOUNT_SERVER && ((scenario.find("learn")==0 && scenario!="learn_other") || scenario=="sell_learn_wire"))return "Exness-MT5Trial14";
    return k==ACCOUNT_CURRENCY?"USD":k==ACCOUNT_COMPANY?"Exness QA":"Exness-MT5TrialTest";
}
long AccountInfoInteger(int k){
    if(k==ACCOUNT_LEVERAGE)return 100;
    if(k==ACCOUNT_LOGIN)return wrongLogin?22222:11111;
    if(k==ACCOUNT_TRADE_MODE)return testDemo?ACCOUNT_TRADE_MODE_DEMO:ACCOUNT_TRADE_MODE_REAL;
    if(k==ACCOUNT_MARGIN_MODE)return scenario.find("netting")!=string::npos?0:ACCOUNT_MARGIN_MODE_RETAIL_HEDGING;
    return allowed;
}
double AccountInfoDouble(int k){return k==ACCOUNT_EQUITY?equity:marginFree;}
string SymbolInfoString(string,int k){return k==SYMBOL_CURRENCY_BASE?"XAU":"USD";}
long SymbolInfoInteger(string,int k){
    if(k==SYMBOL_SELECT)return scenario!="suffix"&&scenario!="ambiguous_gold";
    if(k==SYMBOL_FILLING_MODE)return SYMBOL_FILLING_FOK|SYMBOL_FILLING_IOC;
    if(k==SYMBOL_TRADE_MODE)return SYMBOL_TRADE_MODE_FULL;
    if(k==SYMBOL_ORDER_MODE)return SYMBOL_ORDER_MARKET|SYMBOL_ORDER_SL|SYMBOL_ORDER_TP;
    return 5;
}
double SymbolInfoDouble(string,int k){
    if(k==SYMBOL_TRADE_TICK_VALUE_LOSS)return 1;
    if(k==SYMBOL_TRADE_CONTRACT_SIZE)return 100;
    return k==SYMBOL_VOLUME_MAX?200:.01;
}
bool SymbolInfoTick(string,MqlTick&t){t.bid=bid;t.ask=ask;t.time=clockSeconds;t.time_msc=clockSeconds*1000;return connected;}
bool SymbolInfoSessionTrade(string,int,int i,datetime&from,datetime&to){
    from=0;to=scenario=="near_close"?clockSeconds%86400+60:86400;
    return i==0;
}

static vector<MqlTradeRequest> deals;
static vector<long> times;
static bool catalogue=true;
bool HistorySelect(datetime,datetime){return historyAvailable;}
int HistoryDealsTotal(){return catalogue?(int(deals.size())+(scenario=="reordered_deal"&&!deals.empty()?1:0)):0;}
ulong HistoryDealGetTicket(int i){return 1001+(scenario=="reordered_deal"?std::max(0,int(deals.size())-i-1):i);}
string HistoryDealGetString(ulong ticket,int key){
    const auto&d=deals.at(ticket-1001);
    return key==DEAL_COMMENT?d.comment:d.symbol;
}
long HistoryDealGetInteger(ulong ticket,int key){
    const auto &d=deals.at(ticket-1001);
    if(key==DEAL_TIME_MSC)return times.at(ticket-1001)*1000;
    if(key==DEAL_TYPE && scenario=="monthly_fee")return DEAL_TYPE_COMMISSION_MONTHLY;
    if(key==DEAL_TYPE && scenario=="cash_lock" && clockSeconds>1765152101)return -10;
    if(key==DEAL_TYPE)return d.type==ORDER_TYPE_BUY?DEAL_TYPE_BUY:DEAL_TYPE_SELL;
    if(key==DEAL_ENTRY)return d.position>0?DEAL_ENTRY_OUT:DEAL_ENTRY_IN;
    if(key==DEAL_ORDER)return d.order;
    if(key==DEAL_POSITION_ID)return d.comment=="outside"?999:500;
    if(key==DEAL_REASON && d.position && scenario=="learn_book_sl")return DEAL_REASON_SL;
    if(key==DEAL_REASON && d.position && scenario=="learn_book_hand")return DEAL_REASON_MOBILE;
    if(key==DEAL_REASON)return 3;
    if(key==DEAL_MAGIC)return d.magic;
    return 0;
}
double HistoryDealGetDouble(ulong ticket,int key){
    const auto &d=deals.at(ticket-1001);
    if(key==DEAL_VOLUME)return d.volume;
    if(key==DEAL_PRICE)return d.price;
    if(key==DEAL_COMMISSION)return -d.volume*3.5;
    return 0;
}
bool HistoryOrderGetInteger(ulong ord,int,long &state){
    if(ord<201||ord>200+deals.size()||!catalogue)return false;
    state=ORDER_STATE_FILLED;
    return true;
}
long HistoryOrderGetInteger(ulong ord,int key){long x=0; HistoryOrderGetInteger(ord,key,x);return x;}
bool HistoryOrderGetDouble(ulong ord,int k,double &value){
    value=0;
    if(!catalogue)return false;
    if(k==ORDER_VOLUME_INITIAL){
        for(const auto &d:deals)if(d.order==ord)value+=d.volume;
        if(scenario=="split_ack"&&ord==201)value=.1;
        return value>0;
    }
    return k==ORDER_VOLUME_CURRENT;
}
static bool independent=false, stopOrder=false, externalSelected=false;
int OrdersTotal(){return pendingServer||independent||stopOrder?1:0;}
bool OrderSelect(ulong order){return order==201 && pendingServer;}
ulong OrderGetTicket(int){return stopOrder?202:independent?999:pendingServer?201:0;}
long OrderGetInteger(int k){
    if(k==ORDER_POSITION_ID && stopOrder)return 500;
    if(stopOrder && scenario=="learn_book_hand"){
        if(k==ORDER_REASON)return ORDER_REASON_MOBILE;
        if(k==ORDER_MAGIC)return 0;
    }
    if(k==ORDER_REASON && stopOrder)return ORDER_REASON_SL;
    if(k==ORDER_TYPE)return stopOrder?ORDER_TYPE_SELL:ORDER_TYPE_BUY_LIMIT;
    if(k==ORDER_MAGIC && independent)return 0;
    if(k==ORDER_MAGIC)return scenario=="outside_order"?0:2100221226;
    return 0;
}
string OrderGetString(int k){return k==ORDER_SYMBOL?_Symbol:"T"+string(20,'d');}
int PositionsTotal(){return (heldLots>1e-8?1:0)+(independent?1:0);}
ulong PositionGetTicket(int i){
    externalSelected=independent&&i==0;
    return externalSelected?999:heldLots>1e-8?501:0;
}
bool PositionSelectByTicket(ulong ticket){externalSelected=ticket==999;return externalSelected?independent:heldLots>1e-8&&ticket==501;}
double PositionGetDouble(int k){return k==POSITION_SL?heldSL:k==POSITION_TP?wireTP:k==POSITION_PRICE_OPEN?wireEntry:heldLots;}
string PositionGetString(int){return _Symbol;}
long PositionGetInteger(int k){
    if(k==POSITION_IDENTIFIER)return externalSelected?999:500;
    if(k==POSITION_MAGIC&&externalSelected)return 0;
    if(k==POSITION_TIME_MSC)return (clockSeconds-1)*1000;
    if(k==POSITION_MAGIC)return manual?0:2100221226;
    return scenario.find("sell_")==0?POSITION_TYPE_SELL:POSITION_TYPE_BUY;
}
bool OrderCalcProfit(int,string,double v,double a,double b,double &loss){loss=-std::abs(a-b)*v*100;return true;}
bool OrderCalcMargin(int,string,double vol,double px,double &m){m=vol*px;return true;}
bool OrderCheck(MqlTradeRequest&,MqlTradeCheckResult&c){
   static int checks=0;
   if(scenario=="learn_size_refresh" && checks++==0){ask-=.20;bid-=.20;}
   if(scenario=="learn_size_repeat"){ask-=.01;bid-=.01;}
   if(scenario=="wrong")wrongLogin=true;
   c.margin_free=marginFree;
   return true;
}
bool OrderSend(MqlTradeRequest req,MqlTradeResult&response){
    assert(allowed&&connected&&testDemo&&!wrongLogin&&req.symbol==_Symbol);
    if(req.action==TRADE_ACTION_REMOVE){
        assert(req.order==201 && pendingServer);
        cancels++;pendingServer=false;
        if(scenario=="cancel_race"){
            MqlTradeRequest f={};
            f.type=ORDER_TYPE_BUY;f.order=201;f.volume=.1;f.magic=2100221226;
            f.comment="T"+string(20,'d');f.symbol=_Symbol;f.price=2500.2;
            heldLots=f.volume;heldSL=0;
            deals.push_back(f);times.push_back(clockSeconds);
        }
        response.retcode=TRADE_RETCODE_DONE;
        return true;
    }
    if(req.action==TRADE_ACTION_SLTP){
        assert(req.position==501 && req.sl>0 && req.tp>0);
        if(wireMode)assert(req.sl<heldSL && req.tp<bid);
        else assert(req.sl>heldSL && req.tp>bid);
        heldSL=req.sl;
        if(scenario!="partial_adjust")wireTP=req.tp;
        response.retcode=TRADE_RETCODE_DONE;return true;
    }
    assert(req.action==TRADE_ACTION_DEAL);
    req.order=201+deals.size();
    response.order=req.order;
    response.retcode=TRADE_RETCODE_DONE;
    if(!req.position){
        sentBuys++;
        if(wireMode){wireTP=req.tp;wireEntry=req.price;}
        assert(req.type==(scenario.find("sell_")==0?ORDER_TYPE_SELL:ORDER_TYPE_BUY)&&req.sl>0&&req.tp>0);
        if(scenario=="unknown"){response.order=0;response.retcode=0;return false;}
        if(scenario=="cancel_race"||scenario=="outside_order"){
            pendingServer=true;response.retcode=TRADE_RETCODE_PLACED;return true;
        }
        if(scenario=="split_ack")req.volume=.04;
        if(scenario=="late_fill")catalogue=false;
        if(scenario=="lost_fill_ack"){response.order=0;response.retcode=0;}
        if(scenario=="partial"||scenario=="sell_partial"){req.volume/=2;response.retcode=TRADE_RETCODE_DONE_PARTIAL;}
        heldLots=req.volume;
        heldSL=scenario=="missing_sl"?0:req.sl;
        if(scenario=="missing_tp")wireTP=0;
        if(scenario=="reordered_deal"){
            req.volume/=2;deals.push_back(req);times.push_back(clockSeconds);
        }
    }else{
        sentCloses++;
        assert(req.type==(scenario.find("sell_")==0?ORDER_TYPE_BUY:ORDER_TYPE_SELL) && req.position==501 && req.volume<=heldLots+1e-8);
        if((scenario=="close_partial" || scenario=="lagged_position" || scenario=="lost_stop_partial") && sentCloses==1){req.volume/=2;response.retcode=TRADE_RETCODE_DONE_PARTIAL;}
        if(scenario=="close_denied"){response.retcode=TRADE_RETCODE_REJECT;response.order=0;return false;}
        if(scenario!="lagged_position"||sentCloses>1)heldLots-=req.volume;
    }
    deals.push_back(req);times.push_back(clockSeconds);return true;
}

#ifndef TRACE_READER_TEST
#include "guard-body.hpp"

static string fp;
const string era(32,'b'),model(20,'c'),id(20,'d'),evidence(64,'e');
static void put(string n,string payload){
    filesystem[TRACE_DIR+n+".tsv"]=TRACE_VERSION+"\t"+fp+"\t"+_Symbol+"\t"+era+"\t"+payload+"\r\n";
}
static void permit(){
    put("permit",to_string(clockSeconds)+"\t10000\t35\t45\t100\t0.10\t7\t"+evidence+"\t-\t"+(scenario.find("learn")==0?"learn":"first"));
}
static void signal(){
    string born=to_string(clockSeconds);
    put("run",born+"\trun\t"+model+"\t1");
    string values=scenario.find("sell_")==0?"-1\t0.1\t2500.00\t2502.00\t2496.00":"1\t0.1\t2500.20\t2498.00\t2504.00";
    if(scenario=="learn" || scenario=="learn_gap" || scenario.find("learn_book")==0)values="1\t0.01\t2500.20\t2498.00\t2504.00";
    if(scenario.find("learn_size")==0){
        string cap=scenario=="learn_size_low"?"24.00000000":scenario=="learn_size_high"?"101.00000000":"25.00000000";
        string binding=scenario=="learn_size_other"?string(64,'0'):evidence;
        values+="\t5\t1.5\tlearn-size-v1\t"+binding+"\t"+cap;
        if(scenario=="learn_size_refresh"||scenario=="learn_size_repeat"||scenario=="learn_size_better"||
           scenario=="learn_size_worse"||scenario=="learn_size_far"||scenario=="learn_size_spread")
            values+="\t0.10000000\t0.30000000\t0.20000000";
    }
    if(scenario=="m5" || scenario=="m5_restart")values+="\t5\t1.5";
    if(scenario=="insufficient_rr")values+="\t15\t3";
    if(scenario=="invalid_frame")values+="\t2\t1";
    put("intent",born+"\t"+to_string(clockSeconds+3)+"\t"+model+"\t"+id+"\t"+values);
}
// Exchange bytes over stdin/stdout only. There are no disk paths or terminals in this stub.
static int wireLoop(){
    string mode,line;
    bool started=false;
    wireMode=true;
    ask=2500.04;
    InpEnableDemo=true;
    scenario="sell_wire";
    while(std::cin>>clockSeconds>>mode){
        std::getline(std::cin,line);
        if(!started){if(mode=="learn")scenario="sell_learn_wire";assert(OnInit()==INIT_SUCCEEDED);started=true;}
        for(const char *name:{"permit","run","intent","manage","halt"}){
            if(!std::getline(std::cin,line))return 2;
            string key=TRACE_DIR+name+".tsv";
            if(line.empty())filesystem.erase(key);
            else filesystem[key]=line+"\r\n";
        }
        connected=mode!="offline";
        allowed=mode!="denied";
        if(mode=="lost_sl")heldSL=0;
        if(mode=="lost_tp")wireTP=0;
        if(mode=="improve"){bid=2498.92;ask=2498.96;}
        if(mode=="adverse"){bid=2500.50;ask=2500.54;}
        if(mode=="threshold")equity=7000;
        if(mode=="moved")ask+=2;
        if(mode=="reject")marginFree=0;
        if(mode=="partial")scenario="sell_partial";
        OnTimer();
        const auto &g=filesystem.at(TRACE_DIR+"guard.tsv"), &d=filesystem.at(TRACE_DIR+"deals.tsv");
        std::cout<<g.size()<<" "<<d.size()<<" "<<sentBuys<<" "<<sentCloses<<" "
                 <<heldLots<<" "<<heldSL<<" "<<wireTP<<" "<<wireEntry<<" "<<equity<<" "<<allowed<<"\n";
        std::cout<<g<<d<<std::flush;
    }
    OnDeinit(0);
    return 0;
}
int main(int argc,char **argv){
    assert(argc==2);
    if(string(argv[1])=="wire")return wireLoop();
    scenario=argv[1];
    if(scenario=="near_rollover")clockSeconds=(clockSeconds/86400+1)*86400-122;
    InpEnableDemo=scenario!="disabled";
    if(scenario=="real")testDemo=false;
    int init=OnInit();
    if(scenario=="real"){assert(init==INIT_FAILED);return 0;}
    assert(init==INIT_SUCCEEDED);
    fp=owner;
    if(scenario=="prearm_reconnect" || scenario=="prearm_reinit"){
        OnTimer();assert(reportedReady && session=="-" && !sentBuys);
        clockSeconds++;
        if(scenario=="prearm_reinit"){
            OnDeinit(0);
            assert(OnInit()==INIT_SUCCEEDED);
        }else{
            connected=false;OnTimer();assert(disconnected);
        }
        connected=true;clockSeconds++;historyAvailable=false;
        OnTimer();assert(!reportedReady && session=="-" && !sentBuys);
        clockSeconds+=4;historyAvailable=true;OnTimer();
        assert(reportedReady && historyOK && session=="-" && paused && !sentBuys);
        return 0;
    }
    permit();
    OnTimer();
    if(scenario=="disabled" || scenario=="learn_other"){
        assert(session=="-");signal();OnTimer();assert(!sentBuys);return 0;
    }
    assert(session==era && diskOK);
    if(scenario=="learn_release"){
        string stop(32,'a'),next(32,'f');
        string stamp=to_string(clockSeconds);
        put("halt",stamp+"\temergency\t"+stop+"\t0\t0\t0");
        put("run",stamp+"\tpause\t"+model+"\t1");
        OnTimer();
        assert(lockReason=="emergency" && paused && liquidate);
        auto release=[&](string key,string moment){
            put("release",evidence+"\t"+key+"\t"+to_string(boot)+"\t"+moment+"\tresume-learning");
            OnTimer();
        };
        release(next,stamp); assert(lockReason=="emergency");
        release(stop,to_string(clockSeconds-6)); assert(lockReason=="emergency");
        dayLock=true; release(stop,stamp); assert(lockReason=="emergency"); dayLock=false;
        put("run",stamp+"\trun\t"+model+"\t1");
        release(stop,stamp); assert(lockReason=="emergency");
        put("run",stamp+"\tpause\t"+model+"\t1");
        double prior=peak;
        release(stop,stamp);
        assert(lockReason=="ok" && paused && !liquidate && lastStop==stop && !sentBuys);
        assert(Restore() && peak==prior && session==era && learningLot==.01 && lockReason=="ok");
        put("halt",stamp+"\temergency\t"+next+"\t0\t0\t0");
        OnTimer();OnTimer();
        assert(lastStop==next && lockReason=="emergency" && paused && !sentBuys);
        return 0;
    }
    if(scenario=="learn_restart"){learningLot=0;assert(Restore() && learningLot==.01);OnTimer();}
    if(scenario=="snapshot"){
        assert(historyOK && filesystem.at(TRACE_DIR+"deals.tsv").find(era)!=string::npos);
        string last=filesystem.at(TRACE_DIR+"deals.tsv");
        for(int n=0;n<35;n++){clockSeconds++;OnTimer();}
        assert(filesystem.at(TRACE_DIR+"deals.tsv")!=last);
        return 0;
    }
    assert(FileOpen(TRACE_DIR+"one-writer.lock",FILE_WRITE|FILE_BIN)==INVALID_HANDLE);
    clockSeconds++;
    signal();
    if(scenario=="learn_book" || scenario=="learn_book_netting"){
        independent=true;
        OnTimer();
        if(scenario=="learn_book_netting"){assert(!sentBuys && lockReason=="foreign");return 0;}
        assert(sentBuys==1 && !cancels && lockReason=="ok");
        OnTimer();assert(positionID==500 && !unverified && !foreign);
        auto other=deals[0];other.magic=0;other.order=888;other.comment="outside";
        deals.push_back(other);times.push_back(++clockSeconds);
        other.position=999;other.order=0;other.type=ORDER_TYPE_SELL;
        deals.push_back(other);times.push_back(++clockSeconds);
        forceHistory=true;OnTimer();
        assert(lastDeal==times[0]*1000 && lockReason=="ok" && !sentCloses);
        assert(filesystem.at(TRACE_DIR+"deals.tsv").find("end\t2")!=string::npos);
        put("halt",to_string(clockSeconds)+"\temergency\t"+string(32,'a')+"\t0\t0\t0");
        OnTimer();OnTimer();assert(sentCloses==1 && !cancels && PositionsTotal()==1 && independent && lockReason=="emergency");
        return 0;
    }
    if(scenario=="quick_drop"){
        connected=false;OnTimer();clockSeconds++;connected=true;OnTimer();
        assert(!sentBuys && lockReason=="ok");
        clockSeconds+=3;OnTimer();
        assert(!sentBuys && result=="rejected" && rejection=="expired");
        return 0;
    }
    if(scenario=="slow"||scenario=="stale_intent")clockSeconds+=5;
    if(scenario=="no_history"){historyAvailable=false;forceHistory=true;}
    if(scenario=="invalid")marginFree=0;
    if(scenario=="slip"){bid+=2;ask+=2;}
    if(scenario=="learn_size_better"){bid-=.20;ask-=.20;}
    if(scenario=="learn_size_worse"){bid+=.11;ask+=.11;}
    if(scenario=="learn_size_far"){bid-=.31;ask-=.31;}
    if(scenario=="learn_size_spread"){bid-=.02;}
    if(scenario=="io")goodIO=false;
    if(scenario=="deleted_state")filesystem.erase(TRACE_DIR+StateFile());
    if(scenario=="damaged_state"){
        string &rec=filesystem.at(TRACE_DIR+StateFile());
        rec[rec.find("10000.")]='2'; // Retained checksum does not cover the modified row.
    }
    OnTimer();
    if(scenario.find("learn_size")==0){
        if(scenario=="learn_size_refresh"||scenario=="learn_size_better"){
            assert(sentBuys==1 && heldLots==.1 && sendElapsed>=0 && checkedPrice==ask);
            OnTimer();assert(sentBuys==1);
        }else if(scenario=="learn_size_repeat")assert(!sentBuys && rejection=="changed");
        else if(scenario=="learn_size_worse"||scenario=="learn_size_far")assert(!sentBuys && rejection=="drift");
        else if(scenario=="learn_size_spread")assert(!sentBuys && rejection=="spread");
        else if(scenario=="learn_size"){assert(sentBuys==1 && heldLots==.1);}
        else {assert(sentBuys==0);
            assert(rejection==(scenario=="learn_size_low"?"adverse":scenario=="learn_size_high"?"budget":"scope"));
        }
        return 0;
    }
    if(scenario=="learn_book_sl" || scenario=="learn_book_hand" || scenario=="learn_book_expert"){
        bool hand=scenario=="learn_book_hand";
        OnTimer();assert(positionID==500 && !unverified);
        stopOrder=true;OnTimer();
        assert(lockReason=="ok" && !foreign && !cancels && !sentCloses);
        auto stop=deals[0];stop.type=ORDER_TYPE_SELL;stop.magic=0;stop.position=501;stop.order=202;
        stop.comment="sl";deals.push_back(stop);times.push_back(++clockSeconds);
        heldLots=0;forceHistory=true;OnTimer();
        if(scenario=="learn_book_expert"){assert(lockReason=="foreign");return 0;}
        assert(lockReason=="ok" && exposed);
        stopOrder=false;OnTimer();assert(!exposed && lockReason=="ok");
        Block("foreign");Persist();
        clockSeconds++;
        put("run",to_string(clockSeconds)+"\tpause\t"+model+"\t1");
        string auth=evidence+"\t"+id+"\t500\t"+to_string(boot)+"\t"+to_string(continuousSince)+"\t"+to_string(lastDeal)+"\t";
        if(hand){
            put("protect",auth+to_string(clockSeconds)+"\t10000\t"+to_string(dayKey)+"\tsettled-protection");
            OnTimer();assert(lockReason=="foreign");
            put("manual",auth+to_string(clockSeconds)+"\t10000\t"+to_string(dayKey)+"\tsettled-manual");
            OnTimer();assert(lockReason=="ok" && paused && !sentCloses && sentBuys==1);
            positionID=0;forceHistory=true;
            assert(Reconcile() && filesystem.at(TRACE_DIR+"deals.tsv").find("DEAL_REASON_MOBILE")!=string::npos);
            return 0;
        }
        put("protect",auth+to_string(clockSeconds-10)+"\t10000\t"+to_string(dayKey)+"\tsettled-protection");
        OnTimer();assert(lockReason=="foreign");
        put("protect",auth+to_string(clockSeconds)+"\t10000\t"+to_string(dayKey)+"\tsettled-protection");
        OnTimer();assert(lockReason=="ok" && paused && !sentCloses && sentBuys==1);
        return 0;
    }
    if(scenario=="learn_gap"){
        assert(sentBuys==1 && heldLots==.01);
        clockSeconds+=2;OnTimer();
        connected=false;OnTimer();clockSeconds+=2;connected=true;OnTimer();
        assert(lockReason=="gap" && paused && !sentCloses);
        auto reconcile=[&](string key,long stamp){
            put("run",to_string(clockSeconds)+"\tpause\t"+model+"\t1");
            put("gap",evidence+"\t"+key+"\t500\t"+to_string(boot)+"\t"+to_string(continuousSince)+
                "\t"+to_string(lastDeal)+"\t"+to_string(stamp)+"\t10001.00\t"+to_string(dayKey)+"\tsettled-gap");
            OnTimer();
        };
        reconcile(id,clockSeconds);assert(lockReason=="gap" && !sentCloses);
        for(int i=0;i<480;i++){clockSeconds++;OnTimer();}
        assert(sentCloses==1 && PositionsTotal()==0 && !closeInFlight && lockReason=="gap");
        reconcile(string(20,'a'),clockSeconds);assert(lockReason=="gap");
        reconcile(id,clockSeconds-8);assert(lockReason=="gap");
        dayLock=true;reconcile(id,clockSeconds);assert(lockReason=="gap");dayLock=false;
        reconcile(id,clockSeconds);
        assert(lockReason=="ok" && paused && !liquidate && sentBuys==1 && peak==10001);
        assert(Restore() && lockReason=="ok" && peak==10001 && session==era);
        Block("gap");Block("ambiguous");assert(lockReason=="ambiguous");
        return 0;
    }
    if(scenario=="learn"){assert(sentBuys==1 && heldLots==.01);return 0;}
    if(scenario=="learn_larger" || scenario=="learn_restart"){assert(sentBuys==0 && learningLot==.01);return 0;}
    if(scenario=="stale_intent"){
        assert(sentBuys==0 && result=="rejected" && decision==id && !unverified);return 0;
    }
    if(scenario=="no_history"){
        assert(!historyOK && sentBuys==0);return 0;
    }
    if(scenario=="deleted_state" || scenario=="damaged_state"){
        assert(sentBuys==0 && !diskOK && lockReason=="storage");
        return 0;
    }
    if(scenario=="insufficient_rr" || scenario=="invalid_frame"){
        assert(sentBuys==0 && !PositionsTotal());return 0;
    }
    if(scenario=="near_close" || scenario=="near_rollover"){
        assert(!sentBuys && result=="rejected" && decision==id);return 0;
    }
    if(scenario=="slip")assert(rejection=="drift" && checkedPrice==ask);
    if(scenario=="wrong"||scenario=="invalid"||scenario=="slow"||scenario=="io"||scenario=="slip"){
        assert(sentBuys==0);return 0;
    }
    assert(sentBuys==1);
    if(scenario=="unknown"){
        clockSeconds++;OnTimer();assert(unverified && sentBuys==1);return 0;
    }
    if(scenario=="cancel_race" || scenario=="outside_order"){
        OnTimer();OnTimer();OnTick();OnTimer();
        if(scenario=="cancel_race")assert(cancels==1 && !pendingServer && sentCloses==1 && !PositionsTotal());
        else assert(cancels==0 && pendingServer && lockReason=="foreign");
        return 0;
    }
    if(scenario=="split_ack"){
        assert(unverified && sentBuys==1);
        auto next=deals.at(0);next.volume=.06;
        deals.push_back(next);times.push_back(clockSeconds);
        heldLots=.10;forceHistory=true;OnTimer();
        assert(!unverified && sentBuys==1 && result=="filled");return 0;
    }
    if(scenario=="late_fill"){
        assert(unverified && !sentCloses);
        catalogue=true;
        OnTradeTransaction({TRADE_TRANSACTION_DEAL_ADD},{},{});
        OnTradeTransaction({TRADE_TRANSACTION_DEAL_ADD},{},{});
        OnTimer();
        assert(sentBuys==1 && !unverified && positionID==500 && lockReason=="ok");
    }
    if(scenario=="missing_sl" || scenario=="missing_tp"){
        assert(sentCloses==1 && lockReason=="sl" && PositionsTotal()==0);return 0;
    }
    assert(positionID==500 && !unverified && !sentCloses && PositionsTotal()==1);
    if(scenario=="partial")assert(result=="partial_final" && heldLots==.05);
    if(scenario=="m5" || scenario=="m5_restart"){
        assert(holdSeconds==2400);
        if(scenario=="m5_restart"){holdSeconds=480;assert(Restore() && holdSeconds==2400);}
        for(int i=0;i<2399;i++){clockSeconds++;OnTimer();}
        assert(PositionsTotal()==1 && !sentCloses);
        clockSeconds++;OnTimer();assert(!PositionsTotal() && sentCloses==1);
        return 0;
    }
    if(scenario=="lost_tp"){
        wireTP=0;OnTick();assert(lockReason=="sl" && sentCloses==1 && !PositionsTotal());return 0;
    }
    if(scenario=="extend_tp" || scenario=="near_tp" || scenario=="no_tp" || scenario=="partial_adjust" || scenario=="bad_extend"){
        string level=scenario=="extend_tp"?"2499.50":"2498.50";
        string take=scenario=="no_tp"?"0":(scenario=="extend_tp"||scenario=="bad_extend")?"2506":"2502";
        put("manage",to_string(clockSeconds)+"\t"+to_string(clockSeconds+3)+"\t"+id+"\t"+model+
            "\t500\t501\t0.1\ttighten\t2498\t"+level+"\t2504\t"+take);
        OnTimer();OnTimer();OnTick();
        if(scenario=="partial_adjust"){
           assert(adjusting && wireTP==2504);
           clockSeconds+=5;OnTimer();assert(lockReason=="ambiguous");
        }else if(scenario=="extend_tp" || scenario=="near_tp"){
           assert(heldSL==stod(level) && wireTP==stod(take) && !adjusting);
        }else assert(wireTP==2504 && heldSL==2498);
        assert(sentBuys==1 && !sentCloses);return 0;
    }
    if(scenario=="tighten" || scenario=="loosen" || scenario=="wrong_volume" || scenario=="stale_edit" || scenario=="reduce"){
        string size=scenario=="wrong_volume"?"0.20":"0.10";
        string action=scenario=="reduce"?"reduce":"tighten";
        string target=scenario=="loosen"?"2497.20":"2499.00";
        put("manage",to_string(clockSeconds)+"\t"+to_string(clockSeconds+3)+"\t"+id+"\t"+model+"\t500\t501\t"+size+
           "\t"+action+"\t2498.00\t"+target+"\t2504.00");
        if(scenario=="stale_edit")clockSeconds+=5;
        OnTimer();OnTimer();OnTick();
        assert(sentBuys==1 && sentCloses==(scenario=="reduce"?1:0));
        assert(heldSL==(scenario=="tighten"?2499:2498));
        return 0;
    }
    if(scenario=="sell_sl_tighter"||scenario=="sell_sl_wider"||scenario=="sell_sl_reverted"||scenario=="sell_netting_stop"){
        assert(bySide==-1 && protectedSL==2502 && heldSL==2502);
        if(scenario=="sell_sl_reverted"){heldSL=2501;OnTick();assert(!sentCloses && lockReason=="ok");}
        heldSL=scenario=="sell_sl_wider"?2502.01:scenario=="sell_netting_stop"?0:scenario=="sell_sl_reverted"?2502:2501;
        OnTick();OnTimer();OnTimer();
        if(scenario=="sell_sl_tighter")assert(!sentCloses && lockReason=="ok" && protectedSL==2501);
        else assert(sentCloses==1 && !PositionsTotal() && lockReason=="sl");
        return 0;
    }
    if(scenario=="netting_manual" || scenario=="netting_increase"){
        if(scenario=="netting_manual"){
            auto changed=deals.at(0);
            changed.magic=0;changed.order=208;changed.comment="";changed.volume=.09;
            deals.push_back(changed);times.push_back(clockSeconds);
        }else heldLots=.11;
        forceHistory=true;heldSL=0;equity=6900;clockSeconds++;
        OnTimer();OnTimer();OnTick();assert(!sentCloses && drawdown && foreign && lockReason=="drawdown");
        return 0;
    }
    if(scenario=="old_journal"){
        string saved=Pack();for(int i=0;i<4;i++)saved=saved.substr(0,saved.rfind('\t'));
        filesystem[TRACE_DIR+StateFile()]=saved+"\t"+Checksum(saved)+"\r\n";
        protectedSL=0;stateHash="";
        assert(Restore() && diskOK && exposed);
        OnTimer();OnTimer();
        assert(lockReason=="gap" && !sentCloses && protectedSL==heldSL && diskOK);
        protectedSL=0;assert(Restore() && protectedSL==heldSL);
        return 0;
    }
    if(scenario=="lost_stop_partial" || scenario=="stop_restored" || scenario=="stop_reboot"){
        if(scenario!="lost_stop_partial")allowed=false;
        heldSL=0;OnTick();
        assert(lockReason=="sl" && liquidate && sentCloses==(scenario=="lost_stop_partial"?1:0));
        if(scenario=="stop_reboot"){
            liquidate=false;lockReason="ok";
            assert(Restore() && liquidate && lockReason=="sl");
        }
        heldSL=2498;allowed=true;clockSeconds++;OnTimer();OnTimer();
        assert(sentCloses==(scenario=="lost_stop_partial"?2:1) && !PositionsTotal() && sentBuys==1);
        return 0;
    }
    if(scenario=="sl_wider" || scenario=="sl_tighter" || scenario=="sl_reverted"){
        if(scenario=="sl_reverted"){
           heldSL=2499;OnTick();assert(!sentCloses && lockReason=="ok");
           assert(Restore());disconnected=false;
        }
        heldSL=scenario=="sl_wider"?2497.99:scenario=="sl_reverted"?2498:2499;
        OnTick();OnTimer();OnTimer();
        if(scenario=="sl_tighter")assert(!sentCloses && lockReason=="ok");
        else assert(sentCloses==1 && !PositionsTotal() && lockReason=="sl");
        return 0;
    }
    if(scenario=="lost_close_permission"){
        equity=7000;OnTick();
        assert(!sentCloses && !closeInFlight && drawdown && !allowed);
        allowed=true;clockSeconds++;OnTimer();OnTimer();
        assert(sentCloses==1 && !PositionsTotal());
        return 0;
    }
    if(scenario=="lagged_position"){
        equity=7000;OnTick();OnTimer();OnTimer();
        assert(sentCloses==1 && closeInFlight);
        heldLots=.05;forceHistory=true;OnTimer();OnTimer();
        assert(sentCloses==2 && !PositionsTotal());return 0;
    }
    if(scenario=="cash_lock"){
        clockSeconds++;forceHistory=true;OnTimer();assert(cashChanged && lockReason=="cash" && sentBuys==1);
        return 0;
    }
    if(scenario=="disabled_close"){
        allowed=false;equity=7000;OnTick();assert(!sentCloses && drawdown);
        allowed=true;OnTimer();OnTimer();assert(sentCloses==1 && !PositionsTotal());return 0;
    }
    if(scenario=="close_partial" || scenario=="close_denied" || scenario=="disk_liquidation"){
        if(scenario=="disk_liquidation")filesystem.erase(TRACE_DIR+StateFile());
        equity=7000;OnTick();OnTimer();OnTimer();OnTimer();
        assert(drawdown && sentBuys==1);
        if(scenario=="close_denied")assert(closeInFlight && heldLots>0 && sentCloses==1);
        else assert(sentCloses==(scenario=="close_partial"?2:1) && heldLots<1e-9);
        return 0;
    }
    if(scenario=="timed_exit"){
        for(int i=0;i<480;i++){clockSeconds++;OnTimer();}
        assert(!PositionsTotal() && sentCloses==1);
        return 0;
    }
    if(scenario=="drawdown"){
        equity=12000;OnTick();
        equity=8400.01;OnTick();assert(!drawdown && sentCloses==0);
        equity=8400;OnTick();OnTimer();OnTimer();
        assert(drawdown&&sentCloses==1&&PositionsTotal()==0);
    }else if(scenario=="daily"){
        equity=9900;OnTick();assert(dayLock&&!sentCloses);clockSeconds+=1;OnTimer();assert(dayLock);
    }else if(scenario=="gap" || scenario=="flat_gap"){
        if(scenario=="flat_gap"){heldLots=0;clockSeconds+=4;OnTimer();clockSeconds+=4;OnTimer();}
        connected=false;OnTimer();clockSeconds+=30;connected=true;OnTimer();
        if(scenario=="gap")assert(lockReason=="gap");
        else assert(lockReason=="ok");
    }else if(scenario=="corrupt"){
        filesystem[TRACE_DIR+StateFile()]="partial";assert(!Restore());
    }else if(scenario=="restart"){
        equity=7000;OnTick();assert(drawdown);drawdown=false;peak=500;
        assert(Restore());assert(drawdown && peak==10000);
    }else if(scenario=="manual_stop"){
        put("halt",to_string(clockSeconds)+"\temergency\t"+string(32,'d')+"\t0\t0\t0");
        OnTimer();OnTimer();OnTimer();assert(sentCloses==1 && lockReason=="emergency");
    }else if(scenario=="foreign"){
        manual=true;heldSL=0;OnTimer();assert(!sentCloses&&lockReason=="foreign");
    }else{
        OnTimer();OnTick();clockSeconds++;OnTimer();
        assert(sentBuys==1 && sentCloses==0);
    }
    OnDeinit(0);
    return 0;
}
#endif

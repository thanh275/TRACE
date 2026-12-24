// Shared definitions only. No account names or raw account numbers on disk.
#define TRACE_DIR "TRACE_R21\\"
#define TRACE_MAGIC 2100221226
#define TRACE_VERSION "21.1"

bool DemoAccount()
{
   string company=AccountInfoString(ACCOUNT_COMPANY);
   string server=AccountInfoString(ACCOUNT_SERVER);
   StringToLower(company);
   StringToLower(server);
   return AccountInfoInteger(ACCOUNT_LOGIN)>0 &&
          AccountInfoInteger(ACCOUNT_TRADE_MODE)==ACCOUNT_TRADE_MODE_DEMO &&
          StringFind(server,"exness-")==0 && StringFind(company,"exness")>=0 &&
          AccountInfoString(ACCOUNT_CURRENCY)=="USD";
}

string Fingerprint()
{
   string source=AccountInfoString(ACCOUNT_SERVER)+"|"+(string)AccountInfoInteger(ACCOUNT_LOGIN);
   uchar data[],key[],digest[];
   int n=StringToCharArray(source,data,0,WHOLE_ARRAY,CP_UTF8);
   if(n<2 || CryptEncode(CRYPT_HASH_SHA256,data,key,digest)!=32) return "";
   string s="";
   for(int i=0;i<16;i++) s+=StringFormat("%02x",digest[i]);
   return s;
}

bool IsTraceGold(const string s)
{
   if(StringFind(s,"XAUUSD")!=0 || StringLen(s)>14) return false;
   for(int i=6;i<StringLen(s);i++){
      ushort c=StringGetCharacter(s,i);
      if((c<'a'||c>'z') && (c<'A'||c>'Z') && (c<'0'||c>'9') && c!='.' && c!='_') return false;
   }
   return SymbolInfoString(s,SYMBOL_CURRENCY_BASE)=="XAU" &&
          SymbolInfoString(s,SYMBOL_CURRENCY_PROFIT)=="USD";
}

int BeginFrame(const string name)
{
   return FileOpen(TRACE_DIR+name+".part",FILE_WRITE|FILE_CSV|FILE_ANSI,'\t',CP_UTF8);
}

bool CommitFrame(int f,const string name,int rows)
{
   bool ok=FileWrite(f,"end",rows)>0;
   FileFlush(f);
   FileClose(f);
   return ok && FileMove(TRACE_DIR+name+".part",0,TRACE_DIR+name+".tsv",FILE_REWRITE);
}

string Num(double x,int digits=8) { return DoubleToString(x,digits); }
string Mode()
{
   return AccountInfoInteger(ACCOUNT_MARGIN_MODE)==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING ?
          "hedging" : "netting";
}

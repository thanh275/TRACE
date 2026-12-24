// Common subset of MQL5 and C++. This exact file is used by TraceGuard and the native simulator.
bool TraceAtDrawdown(double input_peak,double equity)
{
   if(input_peak<=0.0) return true;
   return MathRound(equity*100.0)*10.0<=MathRound(input_peak*100.0)*7.0;
}

bool TraceValidCaps(double per,double total,double daily,double input_base)
{
   return MathIsValidNumber(per) && MathIsValidNumber(total) && MathIsValidNumber(daily) &&
          MathIsValidNumber(input_base) && input_base>0 && per>0 && per<=total && per<=daily && total<=input_base && daily<=input_base;
}

bool TraceWithinRisk(double risk,double reserved,double per,double total,double daily,
                     double day_base,double equity,double input_peak)
{
   if(!MathIsValidNumber(risk) || !MathIsValidNumber(reserved) || risk<=0 || reserved<0 ||
      TraceAtDrawdown(input_peak,equity) || day_base<=0) return false;
   return risk<=per+1e-7 && risk+reserved<=total+1e-7 &&
          MathMax(0.0,day_base-equity)+risk+reserved<=daily+1e-7 &&
          equity-risk-reserved>=0.70*input_peak-1e-7;
}

bool TraceGeometry(int side,double bid,double ask,double sl,double tp,double tick,double stop)
{
   if((side!=1 && side!=-1) || bid<=0 || ask<bid || sl<=0 || tp<=0 || tick<=0 || stop<0) return false;
   double mark=side==1?bid:ask;
   return (mark-sl)*side>stop && (tp-mark)*side>stop &&
          MathAbs(sl/tick-MathRound(sl/tick))<1e-6 && MathAbs(tp/tick-MathRound(tp/tick))<1e-6;
}

bool TraceLots(double volume,double minimum,double maximum,double step)
{
   if(volume<minimum || volume>maximum || minimum<=0 || step<=0) return false;
   double n=(volume-minimum)/step;
   return MathAbs(n-MathRound(n))<1e-6;
}

bool TraceIsFresh(long utc,long input_created,long expiry,long previous,long input_boot)
{
   return input_created>=input_boot && input_created>previous && input_created<=utc+1 && utc<expiry &&
          expiry>input_created && expiry-input_created<=3;
}

bool TraceMustClose(bool known,bool protective_stop,bool liquidation,bool in_flight)
{
   return known && !in_flight && (!protective_stop || liquidation);
}

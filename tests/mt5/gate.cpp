#include <algorithm>
#include <cassert>
#include <cmath>
#include <iostream>
#include <limits>
#define MathRound std::round
#define MathIsValidNumber std::isfinite
#define MathAbs std::abs
#define MathMax std::max
#include "../../apps/mt5/terminal/TraceGate.mqh"

int main() {
    for(int p=100; p<=3000000; p+=7) {
        double peak=p/100.0;
        double edge=std::floor(p*7.0/10.0)/100.0;
        assert(TraceAtDrawdown(peak,edge));
        assert(!TraceAtDrawdown(peak,edge+.01));
    }
    assert(TraceValidCaps(25,50,75,10000));
    assert(!TraceValidCaps(50,25,75,10000));
    assert(!TraceValidCaps(0,25,75,10000));
    assert(!TraceValidCaps(50,100,0,10000));
    assert(!TraceValidCaps(1,2,std::numeric_limits<double>::infinity(),10000));
    assert(!TraceWithinRisk(11,10,20,20,20,10000,10000,10000));
    assert(!TraceWithinRisk(10,0,20,20,20,10000,9989,10000));
    assert(TraceWithinRisk(10,0,20,20,20,10000,9990,10000));
    assert(!TraceWithinRisk(10,0,20,20,20,7001,7001,10000));
    assert(TraceGeometry(1,2500,2500.1,2499,2501,.01,.1));
    assert(TraceGeometry(-1,2500,2500.1,2501,2499,.01,.1));
    assert(!TraceGeometry(-1,2500,2500.1,2501.003,2499,.01,.1));
    assert(!TraceGeometry(0,2500,2500.1,2501,2499,.01,.1));
    assert(!TraceGeometry(1,2500,2500.1,0,2499,.01,.1));
    assert(!TraceLots(.015,.01,1,.01));
    assert(TraceLots(.03,.01,1,.01));
    assert(TraceIsFresh(103,102,105,101,100));
    assert(!TraceIsFresh(105,102,105,101,100));
    assert(!TraceIsFresh(103,102,105,102,100));
    for(int m=0;m<16;m++) {
        bool expected=(m&1) && !(m&8) && ((m&4)||!(m&2));
        assert(TraceMustClose(m&1,m&2,m&4,m&8)==expected);
    }
    std::cout<<"TraceGate OK. Threshold sweep, risk, SL/TP, volume, expiry, protection."<<std::endl;
}

import Foundation

@main struct Check {
    static func main() throws {
        let now: Int64 = 1_770_000_000_000
        var passed = 0
        func expect(_ value: Bool) {precondition(value); passed += 1}
        func reject(_ block: () throws -> Void) {
            do {try block(); fatalError("unexpected acceptance")} catch {passed += 1}
        }
        let raw = #"{"symbols":[{"symbol":"BTCUSDT","status":"TRADING","baseAsset":"BTC","quoteAsset":"USDT","isSpotTradingAllowed":true,"filters":[{"filterType":"PRICE_FILTER","tickSize":"0.01000000"}]}]}"#
        func instrument(_ s:String) throws -> Decimal {
            try JSONDecoder().decode(Market.self,from:Data(s.utf8)).tick()
        }
        let step = try instrument(raw)
        expect(step == Decimal(1)/100)
        for (old,new) in [("BTCUSDT","ETHUSDT"),("TRADING","BREAK"),("true","false"),("PRICE_FILTER","OTHER")] {
            reject { _ = try instrument(raw.replacingOccurrences(of:old,with:new)) }
        }
        func row(_ id:Int64,_ qty:String="0.00000001",_ maker:Bool=false) -> Recent {
            Recent(id:id,time:now,price:"12.3400",qty:qty,isBuyerMaker:maker)
        }
        func parse(_ id:Int64,_ qty:String="0.00000001",_ maker:Bool=false,
                   _ symbol:String="BTCUSDT",_ price:String="12.34",_ event:String="trade") throws -> Trade {
            try Trade(Wire(e:event,s:symbol,p:price,q:qty,t:id,T:now,E:now,m:maker),tick:step)
        }
        for bad in ["0","-1","NaN","1e2","01.","0.1.2","2x"," 2"] {
            reject {_ = try parse(1,bad)}
        }
        reject {_ = try parse(1,"1",true,"ETHUSDT")}
        reject {_ = try parse(1,"1",true,"BTCUSDT","12.345")}
        reject {_ = try parse(1,"1",true,"BTCUSDT","12.34","aggTrade")}
        reject {_ = try Trade(Recent(id:1,time:now*1000,price:"1",qty:"2",isBuyerMaker:true),tick:step)}
        let base = try Tape.history([row(1),row(2)],tick:step)
        var tape = try Tape(before:base)
        reject {try tape.accept(parse(2),now:now)}
        reject {try tape.accept(parse(3),now:now+30001)}
        reject {try tape.reconcile(base)}
        try tape.accept(parse(3,"0.08"),now:now)
        try tape.accept(parse(4,"0.064",true),now:now)
        try tape.accept(parse(4,"0.064",true),now:now)
        let s = tape.sampled
        expect(s.count == 2 && s.duplicates == 1)
        expect(s.delta == Decimal(16)/1000 && s.buy == Decimal(8)/100 && s.sell == Decimal(64)/1000)
        reject {try tape.accept(parse(4,"0.064",false),now:now)}
        reject {try tape.reconcile(base)}
        reject {try tape.reconcile(Tape.history([row(3,"0.08",true)],tick:step))}
        try tape.reconcile(Tape.history([row(3,"0.08"),row(4,"0.064",true)],tick:step))
        expect(tape.sampled.overlap == 2 && tape.sampled.count == 2)
        try tape.accept(parse(6),now:now)
        try tape.accept(parse(5),now:now)
        expect(tape.sampled.regressions == 1 && tape.sampled.jumps == 1)
        reject {_ = try Tape.history([],tick:step)}
        reject {_ = try Tape.history([row(1),row(1,"1")],tick:step)}
        expect(Route.trades.rawValue == "wss://data-stream.binance.vision/ws/btcusdt@trade")
        expect(Route.history.rawValue == "https://data-api.binance.vision/api/v3/trades?symbol=BTCUSDT&limit=500")
        expect(Route.instrument.rawValue == "https://data-api.binance.vision/api/v3/exchangeInfo?symbol=BTCUSDT")
        print("PASS \(passed) checks · synthetic BTCUSDT · no network")
    }
}

import Foundation

@main struct TrialTest {
    static func main() throws {
        let net=GuardedSession.make()
        defer {net.invalidateAndCancel()}
        let config=net.configuration
        precondition(config.httpCookieStorage==nil && config.urlCredentialStorage==nil && config.urlCache==nil)
        for invalid in [-1,0,8,255] {
            let url=try? Venue.socket(invalid)
            precondition(url==nil)
        }
        let channels=["trade","bookTicker","depth@100ms"]
        for mask in 1...7 {
            let selected=channels.enumerated().compactMap{mask & (1 << $0.offset)==0 ? nil : "btcusdt@"+$0.element}
            let url=try Venue.socket(mask)
            precondition(url.absoluteString=="wss://data-stream.binance.vision/stream?streams="+selected.joined(separator:"/"))
        }
        for url in [Venue.info,Venue.recent,Venue.snapshot] {
            precondition(url.scheme=="https" && url.host=="data-api.binance.vision" && url.query?.hasPrefix("symbol=BTCUSDT")==true)
        }
        print("PASS exact REST/WS scope, disabled credentials, cookies and cache")
        let c = try Core(2, Decimal(1)/100)
        defer {c.close()}
        try c.send(#"event {"stream":"btcusdt@bookTicker","data":{"s":"BTCUSDT","b":"100.01","B":"1","a":"100.02","A":"2","u":10}}"#)
        let f=try c.poll()
        precondition(f.ready && f.stats.quotes==1 && f.stats.repaired==0)
        try c.send("reset")
        let disconnected=try c.poll()
        precondition(!disconnected.ready && disconnected.quote==nil)
        var record=Record(); record.stats=f.stats
        let exported=try JSONEncoder().encode(record)
        let fields=try JSONSerialization.jsonObject(with:exported) as! [String:Any]
        precondition(["quote","bids","asks","age","buy","sell","extraBuy","extraSell"].allSatisfy{fields[$0]==nil})
        print("PASS packaged helper, IPC reset and stats-only serialization")
    }
}

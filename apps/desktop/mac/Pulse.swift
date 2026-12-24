import Foundation

// Small, public snapshots. No caller-provided URLs, account or order APIs.
enum Pulse {
    static func requests(_ product: String, _ symbol: String) -> [String: URL] {
        let um = product == "futures"
        guard (um || product == "spot"), Minutes.request(symbol, 60, um) != nil else { return [:] }
        let base = um ? "https://fapi.binance.com/fapi/v1/" : "https://data-api.binance.vision/api/v3/"
        let endpoints = ["ticker/24hr", "depth", "trades"] + (um ? ["premiumIndex", "openInterest"] : [])
        var urls = [String: URL]()
        for path in endpoints {
            let limit = path == "depth" ? "&limit=10" : path == "trades" ? "&limit=20" : ""
            urls[path] = URL(string: base + path + "?symbol=" + symbol + limit)
        }
        return urls
    }

    // Same public Spot endpoint, only on name-resolution/connection failure.
    // HTTP errors (including access and rate limits) never switch hosts.
    static func fetch(_ session: URLSession, _ url: URL) async throws -> (Data, URLResponse) {
        do { return try await session.data(from: url) }
        catch let error as URLError where url.host == "data-api.binance.vision" &&
            [.cannotFindHost, .dnsLookupFailed, .cannotConnectToHost].contains(error.code) {
            var other = URLComponents(url: url, resolvingAgainstBaseURL: false)
            other?.host = "api.binance.com"
            guard let alternative = other?.url else { throw error }
            return try await session.data(from: alternative)
        }
    }

    static func run(_ args: [String]) async throws {
        guard args.count == 4 else { exit(2) }
        let urls = requests(args[2], args[3])
        guard !urls.isEmpty else { exit(2) }
        let session = GuardedSession.make(resourceSeconds: 5)
        defer { session.invalidateAndCancel() }
        var result: [String: Any] = ["product": args[2], "symbol": args[3]]
        var errors = [String: Int]()
        await withTaskGroup(of: (String, Data?, Int, Int).self) { group in
            for (path, url) in urls {
                group.addTask {
                    let data: Data, res: URLResponse
                    do {
                        (data, res) = try await fetch(session, url)
                    } catch {
                        return (path, nil, 0, (error as NSError).code)
                    }
                    guard let http = res as? HTTPURLResponse else { return (path, nil, 0, -1) }
                    if [418,429].contains(http.statusCode) {
                        return (path, nil, max(60, Int(http.value(forHTTPHeaderField: "Retry-After") ?? "") ?? 300), http.statusCode)
                    }
                    guard http.statusCode == 200, data.count <= 32_768 else { return (path, nil, 0, http.statusCode) }
                    return (path, data, 0, 0)
                }
            }
            for await (path, data, retry, code) in group {
                if code != 0 { errors[path] = code }
                if retry > 0 { result["retry"] = max(retry, result["retry"] as? Int ?? 0) }
                guard let data, let v = try? JSONSerialization.jsonObject(with: data) else { continue }
                if path == "trades" {
                    guard let trades = v as? [[String: Any]], trades.count <= 20 else { continue }
                    result[path] = trades.map { $0.filter { ["price","qty","time","isBuyerMaker"].contains($0.key) } }
                } else if let row = v as? [String: Any], path == "depth" || row["symbol"] as? String == args[3] {
                    result[path] = row.filter { ["asks","bids","lastPrice","priceChangePercent","highPrice","lowPrice",
                        "volume","quoteVolume","count","closeTime","time","lastFundingRate","markPrice",
                        "indexPrice","nextFundingTime","openInterest"].contains($0.key) }
                }
            }
        }
        if FuturesSnapshot.eligible(args[2],args[3],errors) {
            let data=await FuturesSnapshot.read()
            for (name,value) in data {result[name]=value}
            result["ws"]=data["ticker/24hr"] != nil || data["premiumIndex"] != nil
        }
        result["errors"] = errors
        result["received"] = Int(Date().timeIntervalSince1970 * 1000)
        try FileHandle.standardOutput.write(contentsOf: JSONSerialization.data(withJSONObject: result))
    }
}

// Public snapshots on the same USD-M contract. An event is never a closed
// candle, a fill, or proof that the missing REST history has been recovered.
enum FuturesSnapshot {
    typealias Row = [String:Any]
    static func eligible(_ product:String, _ symbol:String, _ errors:[String:Int]) -> Bool {
        product=="futures" && symbol=="BTCUSDT" && errors.count==5 &&
        errors.values.allSatisfy { [-1001,-1003,-1004,-1005,-1006].contains($0) }
    }

    static func parse(_ data:Data, at now:Int64) -> (String, Row)? {
        guard data.count<=8192, let obj=(try? JSONSerialization.jsonObject(with:data)) as? Row,
              let row=obj["data"] as? Row, row["s"] as? String=="BTCUSDT",
              let stamp=row["E"] as? Int64, (now-15000...now+2000).contains(stamp) else{return nil}
        func number(_ field:String) -> Double? {
            guard let s=row[field] as? String, let n=Double(s),n.isFinite,abs(n)<1e20 else{return nil}
            return n
        }
        if obj["stream"] as? String=="btcusdt@ticker",row["e"] as? String=="24hrTicker",
           let price=number("c"),let low=number("l"),let high=number("h"),low>0,low<=price,price<=high,
           let move=number("P"),let qty=number("v"),qty>=0,let quote=number("q"),quote>=0,
           let trades=row["n"] as? Int64,trades>=0,let close=row["C"] as? Int64,
           (stamp-15000...stamp+2000).contains(close) {
            return ("ticker/24hr",["lastPrice":price,"lowPrice":low,"highPrice":high,
                "priceChangePercent":move,"volume":qty,"quoteVolume":quote,"count":trades,"closeTime":close])
        }
        if obj["stream"] as? String=="btcusdt@markPrice@1s",row["e"] as? String=="markPriceUpdate",
           let mark=number("p"),mark>0,let index=number("i"),index>0,
           let rate=number("r"),abs(rate)<1,let next=row["T"] as? Int64,next>stamp {
            return ("premiumIndex",["markPrice":mark,"indexPrice":index,"lastFundingRate":rate,
                                    "nextFundingTime":next,"time":stamp])
        }
        return nil
    }

    static func read() async -> Row {
        let session=GuardedSession.make(resourceSeconds:5)
        let url=URL(string:"wss://fstream.binance.com/market/stream?streams=btcusdt@ticker/btcusdt@markPrice@1s")!
        let ws=session.webSocketTask(with:url)
        ws.maximumMessageSize=8192
        ws.resume()
        let deadline=DispatchWorkItem { ws.cancel(with:.goingAway,reason:nil) }
        DispatchQueue.global().asyncAfter(deadline:.now()+5,execute:deadline)
        defer {deadline.cancel();ws.cancel(with:.goingAway,reason:nil);session.invalidateAndCancel()}
        var result=Row()
        for _ in 0..<8 {
            guard let message=try? await ws.receive() else{break}
            let data:Data
            switch message {
            case .string(let s): data=Data(s.utf8)
            case .data(let d): data=d
            @unknown default: return [:]
            }
            if let (k,v)=parse(data,at:Int64(Date().timeIntervalSince1970*1000)) {result[k]=v}
            if result.count==2 {break}
        }
        if let code=(ws.response as? HTTPURLResponse)?.statusCode,code != 101 {
            if [418,429].contains(code){return ["retry":600]}
            if [403,451].contains(code){return ["http":code]}
            return [:]
        }
        return result
    }

    static func test() -> Bool {
        var errors=Dictionary(uniqueKeysWithValues: Pulse.requests("futures","BTCUSDT").keys.map{($0,-1001)})
        guard eligible("futures","BTCUSDT",errors),!eligible("spot","BTCUSDT",errors),!eligible("futures","ETHUSDT",errors) else{return false}
        for code in [403,418,429,451,-1200,-1009] {
            errors["depth"]=code
            if eligible("futures","BTCUSDT",errors) {return false}
        }
        let ticker=#"{"stream":"btcusdt@ticker","data":{"s":"BTCUSDT","e":"24hrTicker","E":90000,"C":89999,"c":"100","h":"110","l":"80","P":"-2","v":"12","q":"1200","n":5}}"#
        let mark=#"{"stream":"btcusdt@markPrice@1s","data":{"s":"BTCUSDT","e":"markPriceUpdate","E":90000,"T":96000,"p":"101","i":"102","r":"0.0001"}}"#
        return parse(Data(ticker.utf8),at:90010)?.1["lastPrice"] as? Double == 100 &&
            parse(Data(mark.utf8),at:90010)?.1["markPrice"] as? Double == 101 &&
            parse(Data(mark.utf8),at:120000)==nil &&
            parse(Data(ticker.replacingOccurrences(of:"BTCUSDT",with:"ETHUSDT").utf8),at:90010)==nil &&
            parse(Data(ticker.replacingOccurrences(of:"110",with:"95").utf8),at:90010)==nil
    }
}

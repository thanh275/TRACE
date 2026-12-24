import Foundation

// Public Spot and USD-M Futures klines only, never receives an API key, account or caller-provided URL.
enum Minutes {
    static func request(_ symbol:String, _ start:Int64,_ futures:Bool=false,limit:Int=1000) -> URL? {
        guard (5...22).contains(symbol.utf8.count),symbol.hasSuffix("USDT"),
              symbol.utf8.allSatisfy({(65...90).contains($0)||(48...57).contains($0)}),
              start>0,start<100_000_000_000,start%60==0 else{return nil}
        let endpoint = futures ? "https://fapi.binance.com/fapi/v1/klines":"https://data-api.binance.vision/api/v3/klines"
        return URL(string:endpoint+"?symbol=\(symbol)&interval=1m&startTime=\(start*1000)&limit=\(limit)")
    }
    static func mark(_ status:String){
        guard let root=FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask).first else{return}
        let base=root.appendingPathComponent("local.trace.lab/M2/Markets/Binance")
        try? Data(status.utf8).write(to:base.appendingPathComponent("feed.status"),options:.atomic)
    }
    static func decode(_ data:Data, until:Int64,archive:Bool=false) throws -> [[Any]] {
        guard data.count<=2_000_000,let rows=try JSONSerialization.jsonObject(with:data) as? [[Any]],rows.count<=1000 else{throw HTTPError(status:0)}
        var out=[[Any]]()
        for row in rows {
            guard row.count==12,let ms=row[0] as? Int64,ms%60000==0,
                  let end=row[6] as? Int64 else{
                throw HTTPError(status:101)
            }
            if ms/1000>=until {break}
            if end != ms+59999 {
                // Keep the exchange record intact for audit. Never synthesize a closing time.
                guard archive else {throw HTTPError(status:101)}
                out.append([ms/1000,row])
                continue
            }
            // OHLC, total base quantity and taker buy base quantity.
            var candle:[Any]=[ms/1000]
            for i in [1,2,3,4,5,9] {
                guard let text=row[i] as? String,let value=Double(text),value.isFinite else{throw HTTPError(status:102)}
                candle.append(value)
            }
            if archive, let values=Array(candle.dropFirst()) as? [Double],
               (values[2]<=0 || values[2]>min(values[0],values[3]) || values[1]<max(values[0],values[3]) || values[5]<0 || values[5]>values[4]){
                out.append([ms/1000,row])
            }else{out.append(candle)}
        }
        return out
    }
    static func run(_ args:[String]) async {
        do {
            if args.count==2 && args[1]=="--test-minutes" {
                let input=Data("[[60000,\"1\",\"3\",\"1\",\"2\",\"4\",119999,\"7\",3,\"2\",\"3\",\"0\"]]".utf8)
                let valid=try decode(input,until:120),partial=try decode(input,until:60)
                guard valid.count==1,valid[0].count==7,partial.isEmpty,
                      request("ETHUSDT",60)?.host=="data-api.binance.vision",request("ETHUSDT",60,true)?.host=="fapi.binance.com",request("ALL&symbol=BTCUSDT",60)==nil else{exit(2)}
                let broken=Data("[[60000,\"1\",\"3\",\"1\",\"2\",\"4\",60000,\"7\",3,\"2\",\"3\",0]]".utf8)
                guard (try? decode(broken,until:120))==nil,try decode(broken,until:120,archive:true).first?.count==2 else{exit(2)}
                let um = Pulse.requests("futures","BTCUSDT")
                guard FuturesSnapshot.test(), um.count == 5, um.values.allSatisfy({ $0.host == "fapi.binance.com" }),
                      um["premiumIndex"]?.path == "/fapi/v1/premiumIndex",
                      Pulse.requests("spot","BTCUSDT").count == 3,
                      Pulse.requests("metal","XAUUSD").isEmpty,
                      Pulse.requests("spot","BTC&symbol=ETHUSDT").isEmpty else { exit(2) }
                let csv=Data("60000,1,3,1,2,4,119999,7,3,2,3,0".utf8)
                guard try ContractData.parse(csv,from:60,to:120,floor:60).first?.count==7,
                      (try? ContractData.parse(csv,from:0,to:60,floor:0))==nil else {exit(2)}
                let funding=Data("calc_time,funding_interval_hours,last_funding_rate\n0,8,0.0001\n28800001,8,-0.0001".utf8)
                guard try ContractData.fundingMinutes(funding,low:0,high:57600)==[0,28800],
                      (try? ContractData.fundingMinutes(funding,low:0,high:86400))==nil else{exit(2)}
                print("OK offline M1")
                return
            }
            guard args.count==4,let start=Int64(args[3]) else{exit(2)}
            let daily=args[1]=="--daily-um",probe=args[1]=="--probe-um"
            guard !(daily || probe) || args[2]=="BTCUSDT" else{exit(2)}
            let historical=(args[1]=="--history-spot" && args[2]=="BTCUSDT") || args[1]=="--history-um"
            guard let url=request(args[2],start,daily || probe || args[1]=="--minutes-um" || args[1]=="--history-um",limit:probe ? 5 : 1000) else{exit(2)}
            let session=GuardedSession.make(resourceSeconds:probe ? 12 : args[1]=="--minutes-um" ? 8 : 25)
            defer {session.invalidateAndCancel()}
            if (daily || args[1]=="--history-um") && args[2]=="BTCUSDT" {
                do {
                    if let month=try await ContractData.archive(start,session:session), !month.isEmpty {
                        try FileHandle.standardOutput.write(contentsOf:JSONSerialization.data(withJSONObject:["monthly":month]))
                        mark("USD-M ZIP "+String(start)+" "+String(month.count))
                        return
                    }
                } catch let e as HTTPError where e.status==418 || e.status==429 {
                    print(#"{"retry":600}"#)
                    return
                } catch let e as HTTPError where e.status==404 {
                    // A just-ended month may not be published yet. Use the official REST source.
                } catch let e as HTTPError {
                    mark("USD-M ZIP HTTP "+String(e.status))
                    exit(4)
                }
                if daily { print(#"{"pendingDaily":true}"#); return }
            }
            let (data,res)=try await session.data(from:url)
            guard let response=res as? HTTPURLResponse,response.statusCode==200 else{
                let status=(res as? HTTPURLResponse)?.statusCode ?? 0
                mark("HTTP "+String(status)+" "+String(start))
                if [418,429].contains(status){
                    let retry=Int((res as? HTTPURLResponse)?.value(forHTTPHeaderField:"Retry-After") ?? "") ?? 300
                    print("{\"retry\":\(max(60,retry))}");return
                }
                if status==403 || status==451 { print("{\"http\":\(status)}");return }
                exit(3)
            }
            var bars=try decode(data,until:Int64(Date().timeIntervalSince1970-3)/60*60,archive:historical)
            if args[1]=="--minutes-um"{bars=await ContractData.enrich(bars,symbol:args[2],session:session)}
            if historical{mark("OK "+String(start)+" "+String(bars.count))}
            try FileHandle.standardOutput.write(contentsOf:JSONSerialization.data(withJSONObject:bars))
        } catch let e as URLError {
            mark(args[1]+" URL "+String(e.code.rawValue))
            if args[1]=="--probe-um", [.timedOut,.cannotConnectToHost,.networkConnectionLost,.cannotFindHost,.dnsLookupFailed].contains(e.code) {
                var snapshot=await FuturesSnapshot.read()
                snapshot["restCode"]=e.code.rawValue
                try? FileHandle.standardOutput.write(contentsOf:JSONSerialization.data(withJSONObject:snapshot))
                return
            }
            if e.code == .timedOut { print(#"{"timeout":true}"#);return }
            switch e.code {
            case .cannotFindHost, .dnsLookupFailed: print(#"{"network":"dns"}"#)
            case .notConnectedToInternet: print(#"{"network":"offline"}"#)
            case .secureConnectionFailed, .serverCertificateUntrusted, .serverCertificateHasBadDate, .serverCertificateHasUnknownRoot: print(#"{"network":"tls"}"#)
            default: exit(4)
            }
        } catch {mark("DATA");exit(4)}
    }
}

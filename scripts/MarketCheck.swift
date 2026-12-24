import Foundation
import Network
import CryptoKit
import Security
import LocalAuthentication

// Only the native vault process can read secrets. One foreground check or a bounded series of closed candles for enabled instruments.
private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

enum MarketCheck {
    typealias Object = [String:Any]
    struct Stop:Error {
        let message:String
        let status:Int?
        let retry:Int?
        init(_ s:String, status:Int?=nil, retry:Int?=nil){message=s;self.status=status;self.retry=retry}
        var retrySeconds:Int? {
            guard let status, [429,502,503,504].contains(status) else{return nil}
            return max(status==429 ? 300:60,retry ?? 0)
        }
    }
    // One budget per authenticated worker across discovery, limits and candles.
    // Unknown errors, credential failures and TLS or access refusals never retry.
    struct FeedRetry {
        private var failures=0
        mutating func success() { failures=0 }
        mutating func pause(_ error:Error) -> Object? {
            guard failures<3 else {return nil}
            let seconds:Int, issue:String
            if let e=error as? Stop, let wait=e.retrySeconds {
                seconds=wait
                issue=e.status==429 ? "limit":"server"
            } else if let e=error as? URLError,
                      [.timedOut,.notConnectedToInternet,.networkConnectionLost,.cannotFindHost,
                       .dnsLookupFailed,.cannotConnectToHost].contains(e.code) {
                seconds=60
                issue="network"
            } else {return nil}
            let delay=max(seconds,60 << failures)
            failures+=1
            return ["retry":delay,"issue":issue,"attempt":failures]
        }
    }
    // Stage labels are fixed strings. Never include a URL, response or account here.
    private static var stageLabel="đọc yêu cầu"
    static func timeoutMessage() -> String {
        dispatchPrecondition(condition:.onQueue(.main))
        let hint=stageLabel=="Keychain" ? "Kiểm tra hộp thoại cấp quyền cho TRACE-Vault trên Mac. Chưa gửi khóa." : "Kiểm tra kết nối."
        return "Hết 18 giây chờ ở bước "+stageLabel+". "+hint+" Không tự thử lại."
    }
    private static func stage(_ name:String){
        guard CommandLine.arguments.dropFirst().first=="--market-info" else{return}
        DispatchQueue.main.async {stageLabel=name}
    }
    private static func credentials(_ venue:Venue,slot:Int=1) throws -> Credentials {
        stage("Keychain")
        var q=venue.profile(slot)
        q[kSecReturnData as String]=true
        let context=LAContext();context.localizedReason="TRACE kiểm tra API chỉ đọc của "+venue.rawValue; q[kSecUseAuthenticationContext as String]=context
        var ref:CFTypeRef?
        let status=SecItemCopyMatching(q as CFDictionary,&ref)
        guard status==errSecSuccess, var data=ref as? Data else{throw Stop("Chưa mở được Keychain (\(status)). Chưa gửi yêu cầu.")}
        defer{data.resetBytes(in:0..<data.count)}
        let value=try JSONDecoder().decode(Credentials.self,from:data)
        try value.validate(venue)
        return value
    }
    private static func b64(_ bytes:Data)->String {
        bytes.base64EncodedString().replacingOccurrences(of:"+",with:"-").replacingOccurrences(of:"/",with:"_").replacingOccurrences(of:"=",with:"")
    }
    private static func signed(_ c:Credentials,_ host:String,_ path:String,now:Int64) throws -> URLRequest{
        guard allowed(host),let url=URL(string:"https://"+host+path),url.host==host else{throw Stop("Sai máy chủ Exness.")}
        var req=URLRequest(url:url)
        let payload:Object=["api_key":c.api,"idempotency_key":"","timestamp":now,"sign_version":1,"method":"GET","path":path,"body_hash":b64(Data(SHA256.hash(data:Data())))]
        let bytes=try JSONSerialization.data(withJSONObject:payload,options:[.sortedKeys,.withoutEscapingSlashes])
        let hex=Array(c.secret.utf8)
        guard hex.count==128 else{throw Problem.invalid}
        var seed=Data()
        defer{seed.resetBytes(in:0..<seed.count)}
        for i in stride(from:0,to:64,by:2) {
            guard let b=UInt8(String(decoding:hex[i...i+1],as:UTF8.self),radix:16) else{throw Problem.invalid}
            seed.append(b)
        }
        let key=try Curve25519.Signing.PrivateKey(rawRepresentation:seed)
        req.allHTTPHeaderFields=["EXN-API-KEY":c.api,"EXN-IDEMPOTENCY-KEY":"","EXN-TIMESTAMP":String(now),"EXN-SIGN-VERSION":"1","EXN-DATA":b64(bytes),"EXN-SIGN":b64(try key.signature(for:bytes))]
        return req
    }
    private static func allowed(_ host:String)->Bool{
        host.utf8.count<254 && host.range(of:"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+exness(-api)?\\.com$",options:.regularExpression) != nil
    }
    private enum AccountHost:String,CaseIterable {
        case primary="api.binance.com", backup="api-gcp.binance.com"
    }
    private static func permissions(_ c:Credentials,host:AccountHost = .primary,now:Int64) throws->URLRequest{
        let query="recvWindow=5000&timestamp=\(now)"
        let sig=HMAC<SHA256>.authenticationCode(for:Data(query.utf8),using:SymmetricKey(data:Data(c.secret.utf8))).map{String(format:"%02x",$0)}.joined()
        guard let url=URL(string:"https://"+host.rawValue+"/sapi/v1/account/apiRestrictions?"+query+"&signature="+sig) else{throw Problem.invalid}
        var req=URLRequest(url:url)
        req.setValue(c.api,forHTTPHeaderField:"X-MBX-APIKEY")
        return req
    }
    private static func get(_ request:URLRequest,_ stage:String,timeout:TimeInterval=8,maxBytes:Int=2_000_000) async throws->Object{
        MarketCheck.stage(stage)
        let config=URLSessionConfiguration.ephemeral
        config.urlCache=nil;config.httpCookieStorage=nil;config.urlCredentialStorage=nil
        config.httpShouldSetCookies=false;config.timeoutIntervalForRequest=timeout;config.timeoutIntervalForResource=timeout+2
        let session=URLSession(configuration:config,delegate:NoRedirect(),delegateQueue:nil)
        defer{session.invalidateAndCancel()}
        var req=request
        req.httpMethod="GET"
        req.setValue("TRACE-Mac/0.2",forHTTPHeaderField:"User-Agent")
        req.setValue("application/json",forHTTPHeaderField:"Accept")
        let (data,res)=try await session.data(for:req)
        guard let http=res as? HTTPURLResponse, data.count<maxBytes else{throw Stop(stage+" · Phản hồi quá lớn hoặc sai định dạng.")}
        let obj=(try? JSONSerialization.jsonObject(with:data)) as? Object
        if stage=="Nến Exness", [200,400,404].contains(http.statusCode),
           let obj, [obj["code"],obj["error_code"],(obj["error"] as? Object)?["code"],obj["error"]].contains(where: { $0 as? String=="MARKET_NO_QUOTES" }) {
            return ["candles":[Object]()]
        }
        guard http.statusCode==200 else{
            let code=obj?["code"] as? Int
            var hint=""
            if let n=code,[-2015,-2014,-1021,-1022,1002,2001,2002].contains(n){hint=" · mã \(n)"}
            if http.statusCode==403 && (obj?["cloudflare_error"] as? Bool)==true && String(describing:obj?["error_code"] ?? "")=="1010"{hint=" · Cloudflare 1010"}
            if http.statusCode==403 && http.mimeType=="text/html"{hint=" · HTML"}
            throw Stop(stage+" · HTTP \(http.statusCode)"+hint+". Đã dừng.",status:http.statusCode,
                       retry:http.value(forHTTPHeaderField:"Retry-After").flatMap(Int.init))
        }
        guard let obj, obj["error"]==nil else{throw Stop(stage+" · Không xác minh được phản hồi.")}
        return obj
    }
    private static func binance(_ data:Object)throws->String {
        guard let read=data["enableReading"] as? Bool else{throw Stop("Chưa xác nhận được quyền đọc.")}
        let capabilities=["enableAlphaWithdrawals","enablePredictionTrading","enableWithdrawals","enableInternalTransfer","permitsUniversalTransfer","enableSpotAndMarginTrading","enableMargin","enableFutures","enableVanillaOptions","enableFixApiTrade","enablePortfolioMarginTrading"]
        let extra=capabilities.filter{data[$0] as? Bool==true}
        if !extra.isEmpty {return "Đã xác thực · Quyền đọc "+(read ? "bật":"tắt")+". Có quyền bổ sung. Nên dùng khóa chỉ đọc."}
        return read ? "Đã xác thực · Quyền đọc bật. Không thấy quyền ghi trong các mục đã kiểm tra.":"Đã xác thực · Chưa bật quyền đọc."
    }
    @discardableResult private static func checkLimits(_ data:Object) throws -> Int {
        guard let limits=data["limits"] as? Object,let rest=limits["rest"] as? Object,
              let global=rest["global_account_rate"] as? Object,(global["limit"] as? Int ?? 0)>2,
              let methods=rest["methods"] as? [Object],
              let candle=methods.first(where:{m in
                  m["http_method"] as? String=="GET" && ["/v1/market-data/accounts/{account_id}/candles","/v1/market-data/accounts/:account_id/candles"].contains(m["path"] as? String ?? "")
              }),let rates=candle["rate_limit"] as? Object,(rates["limit"] as? Int ?? 0)>0,
              let bounds=candle["limits"] as? Object,(bounds["max_candles_per_request"] as? Int ?? 0)>=5
        else{throw Stop("Đã tìm được máy chủ. Chưa xác minh được hạn mức 5 nến.")}
        return min(500,bounds["max_candles_per_request"] as? Int ?? 5)
    }
    private static func checkBars(_ data:Object,from:Int64)throws->String{
        guard let bars=data["candles"] as? [Object],bars.count==5 else{throw Stop("Đã kết nối. Thiếu 5 nến XAUUSD liên tiếp, kiểm tra giờ giao dịch.")}
        let iso=ISO8601DateFormatter()
        let milli=ISO8601DateFormatter()
        milli.formatOptions=[.withInternetDateTime,.withFractionalSeconds]
        for (i,b) in bars.enumerated(){
            guard let s=b["time"] as? String,let dt=iso.date(from:s) ?? milli.date(from:s),
                  dt.timeIntervalSince1970==Double(from+Int64(i*60)),
                  let o=b["open"] as? Double,let h=b["high"] as? Double,let l=b["low"] as? Double,let c=b["close"] as? Double,
                  l>0,l<=min(o,c),h>=max(o,c) else{throw Stop("Nến XAUUSD thiếu mốc hoặc giá không hợp lệ.")}
        }
        return "Đã xác thực · XAUUSD Bid · 5/5 nến M1 liên tục. Không lưu lịch sử."
    }
    private static var now:Int64 {Int64(Date().timeIntervalSince1970*1000)}
    // Only an unsigned clock check may fail over. No retry on HTTP errors,
    // TLS failures, redirects, invalid payloads or after accessing Keychain.
    private static func transient(_ error:URLError)->Bool{
        [.timedOut,.cannotConnectToHost,.networkConnectionLost].contains(error.code)
    }
    private static func clock(_ host:String) async throws->Int64{
        let req=URLRequest(url:URL(string:"https://"+host+(host=="fapi.binance.com" ? "/fapi/v1/time":"/api/v3/time"))!)
        let before=now
        guard let server=try await get(req,"Giờ Binance · "+host,timeout:4)["serverTime"] as? Int64,
              server>0 else{throw Stop("Sai phản hồi giờ Binance. Chưa dùng khóa.")}
        let after=now
        guard server>after-60000,server<after+60000 else{throw Stop("Kiểm tra lại giờ máy. Chưa dùng khóa.")}
        return server-(before+(after-before)/2)
    }
    private static func accountServer() async throws->(AccountHost,Int64) {
        for host in AccountHost.allCases {
            do {return (host,try await clock(host.rawValue))}
            catch let e as URLError where transient(e) {continue}
        }
        let ok=(try? await clock("data-api.binance.vision")) != nil
        throw Stop((ok ? "Spot công khai hoạt động.":"Chưa kết nối được Spot.")+" Máy chủ tài khoản không phản hồi. Chưa gửi khóa.")
    }
    static func run(_ venue:Venue) async -> String{
        var stage="Keychain"
        do{
            if venue == .binance {
                stage="Đồng hồ Binance công khai"
                let (host,delta)=try await accountServer()
                stage="Keychain"
                let c=try credentials(venue)
                stage="Quyền Binance"
                return try binance(await get(permissions(c,host:host,now:now+delta),stage))
            }
            let c=try credentials(venue)
            stage="Máy chủ Exness"
            let (host,id,_)=try await access(c)
            let from=(now/1000-3)/60*60-300
            let time=ISO8601DateFormatter().string(from:Date(timeIntervalSince1970:Double(from)))
            let path="/v1/market-data/accounts/"+id+"/candles?instrument=XAUUSD&price_type=bid&timeframe=M1&from="+time+"&count=5"
            stage="Nến XAUUSD"
            return try checkBars(await get(signed(c,host,path,now:now),stage),from:from)
        }catch let e as Stop{return e.message}
        catch let e as URLError where e.code == .timedOut {return stage+" · Hết thời gian chờ (-1001). "+(stage=="Đồng hồ Binance công khai" ? "Chưa dùng khóa.":"Chưa xác minh được quyền.")}
        catch let e as URLError{return stage+" · Lỗi kết nối \(e.code.rawValue). Đã dừng."}
        catch{return stage+" · Chưa xác minh được. Đã dừng."}
    }
    private static func access(_ c:Credentials) async throws -> (String,String,Int){
            guard let id=c.account else{throw Problem.invalid}
            let stage="Máy chủ Exness"
            let info=try await get(signed(c,"api.exness.com","/v1/trading/access-point?account_id="+id,now:now),stage)
            guard info["account_id"] as? String==id,let ap=info["access_point"] as? String,
                  let url=URLComponents(string:ap),url.scheme=="https",let host=url.host,allowed(host),
                  url.user==nil,url.password==nil,url.query==nil,url.fragment==nil,
                  [nil,443].contains(url.port),["","/"].contains(url.path) else{throw Stop("Chưa xác minh được máy chủ demo.")}
            let limit=try checkLimits(await get(signed(c,host,"/v1/configuration/accounts/"+id+"/limits",now:now),"Hạn mức Exness"))
            return (host,id,limit)
    }
    static func candleRows(_ obj:Object,from:Int64,until:Int64)throws->[[Any]] {
        guard let bars=obj["candles"] as? [Object],bars.count<=500 else{throw Problem.invalid}
        let iso=ISO8601DateFormatter(),milli=ISO8601DateFormatter()
        milli.formatOptions=[.withInternetDateTime,.withFractionalSeconds]
        var rows=[[Any]](),previous=from-60
        for b in bars {
            guard let s=b["time"] as? String,let dt=iso.date(from:s) ?? milli.date(from:s),
                  let at=Int64(exactly:dt.timeIntervalSince1970),at%60==0,at>previous,at<until,
                  let o=b["open"] as? Double,let h=b["high"] as? Double,let l=b["low"] as? Double,let c=b["close"] as? Double,
                  l>0,l<=min(o,c),h>=max(o,c),h.isFinite else{throw Problem.invalid}
            rows.append([at,o,h,l,c]);previous=at
        }
        return rows
    }
    // The worker only accepts instrument identifiers and minute boundaries, never URLs or arbitrary requests.
    static func feed() async throws {
        guard isatty(STDIN_FILENO)==0 else {throw Problem.invalid}
        func output(_ obj:Object)throws {
            var data=try JSONSerialization.data(withJSONObject:obj)
            data.append(10);try FileHandle.standardOutput.write(contentsOf:data)
        }
        func mark(_ status:String) {
            guard let root=FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask).first else{return}
            let file=root.appendingPathComponent("local.trace.lab/M2/Markets/Exness/feed.status")
            try? Data(status.utf8).write(to:file,options:.atomic)
        }
        var phase="OPEN"
        do {
        guard let head=readLine(),let slot=Int(head),(1...99).contains(slot) else{throw Problem.invalid}
        try output(["ready":true])
        mark("READY")
        var account:Credentials?
        var cluster:(String,String,Int)?
        var retry=FeedRetry()
        while let line=readLine() {
            phase="JOB"
            guard line.utf8.count<1024,let j=try JSONSerialization.jsonObject(with:Data(line.utf8)) as? Object,
                  j["apiSlot"] as? Int==slot,let name=j["symbol"] as? String, name.utf8.count==6,name.utf8.allSatisfy({(65...90).contains($0)}),
                  let from=j["start"] as? Int64,let until=j["end"] as? Int64,
                  from>0,until>from,until<=(now/1000-3),from%60==0,until%60==0 else{throw Problem.invalid}
            let step=j["step"] as? Int64 ?? 60
            guard let tf:[Int64:String].Value = [Int64(60):"M1",300:"M5",900:"M15",3600:"H1"][step],
                  step==60 || (name=="XAUUSD" && j["download"] is String),
                  from%step==0,until%step==0,until-from<=step*500 else{throw Problem.invalid}
            alarm(30)
            phase="KEYCHAIN"
            if account==nil {
                mark("KEYCHAIN")
                account=try credentials(.exness,slot:slot)
            }
            guard let c=account else{throw Problem.invalid}
            phase="ACCESS"
            do {
                if cluster==nil {
                    mark("ACCESS")
                    cluster=try await access(c)
                }
                guard let (host,id,limit)=cluster else{throw Problem.invalid}
                let end=min(until,from+Int64(limit)*step)
                let formatter=ISO8601DateFormatter()
                let begin=formatter.string(from:Date(timeIntervalSince1970:Double(from)))
                phase="CANDLES_"+tf
                let path="/v1/market-data/accounts/"+id+"/candles?instrument="+name+"&price_type=bid&timeframe="+tf+"&from="+begin+"&count="+String((end-from)/step)
                let data:Object
                do {data=try await get(signed(c,host,path,now:now),"Nến Exness")}
                catch let e as Stop where j["download"] is String && e.status==400{
                    mark(phase+" HTTP 400");try output(["archiveError":"range"]);alarm(0);continue
                }
                phase="DECODE_"+tf
                let fetched=try candleRows(data,from:from,until:Int64.max)
                let bars=fetched.filter { ($0[0] as? Int64 ?? Int64.max)<end }
                retry.success()
                try output(["bars":bars,"end":end]);alarm(0)
                mark(tf+" OK "+String(bars.count))
            } catch {
                alarm(0)
                guard let pause=retry.pause(error) else {throw error}
                if let code=(error as? Stop)?.status {mark(phase+" HTTP "+String(code))}
                else {mark(phase+" URL "+String((error as NSError).code))}
                try output(pause)
                continue
            }
        }
        } catch let e as Stop {
            alarm(0)
            mark(phase+" ERROR "+(e.status.map(String.init) ?? "FORMAT"))
            let reason=phase=="KEYCHAIN" ? "keychain":e.status.map{"http"+String($0)} ?? "invalid"
            try? output(["stopped":reason])
            throw e
        } catch let e as URLError {
            alarm(0); mark(phase+" URL "+String(e.code.rawValue))
            try? output(["stopped":"network"]);throw e
        } catch {
            alarm(0);mark(phase+" INVALID")
            try? output(["stopped":"invalid"]);throw error
        }
    }
    static func test() throws{
        try testMarketInfo()
        let sampleKey="dGhlIHNhbXBsZSBub25jZQ=="
        let header="HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
        let protocolLine="\r\nSec-WebSocket-Protocol: exness-ws-protocol"
        guard TickSocket.verify(header+protocolLine,sampleKey)==101,
              TickSocket.verify(header+protocolLine+protocolLine,sampleKey) == -6,
              TickSocket.verify(header+protocolLine+"-other",sampleKey) == -5,
              TickSocket.verify(header+"\r\nSec-WebSocket-Extensions: unknown",sampleKey) == -4,
              TickSocket.verify(header,sampleKey)==101, TickSocket.verify(header,"bad")==(-3),
              TickSocket.verify("HTTP/1.1 403 Forbidden",sampleKey)==403,
              try TickSocket.frame(1,Data(repeating:1,count:128)).count==136 else{throw Problem.invalid}
        let hs=["EXN-API-KEY":"sample","EXN-DATA":"sample","EXN-SIGN":"sample","EXN-TIMESTAMP":"1","EXN-IDEMPOTENCY-KEY":"","EXN-SIGN-VERSION":"1"]
        let upgradeTest=try TickSocket.upgrade("api.exness.com","/v1/server-events/accounts/1/ws/ticks",sampleKey,hs)
        guard String(decoding:upgradeTest,as:UTF8.self).contains(protocolLine+"\r\n"),
              String(decoding:upgradeTest,as:UTF8.self).contains("\r\nEXN-IDEMPOTENCY-KEY:\r\n") else{throw Problem.invalid}
        let sample:Object=["instrument":"XAUUSD","bid":"3100.1","ask":"3100.3","account_id":"dummy"]
        guard liveQuote(["tick":sample],"XAUUSD")?.count==3,
              liveQuote(sample,"EURUSD")==nil,
              liveQuote(["instrument":"XAUUSD","bid":11,"ask":10],"XAUUSD")==nil,
              liveQuote(["instrument":"XAUUSD","bid":10,"ask":11,"timestamp":1],"XAUUSD")==nil else{throw Problem.invalid}
        var policy=FeedRetry()
        guard policy.pause(Stop("denied",status:403))==nil,
              policy.pause(URLError(.serverCertificateUntrusted))==nil,
              policy.pause(Stop("unknown"))==nil,
              policy.pause(URLError(.timedOut))?["retry"] as? Int==60,
              policy.pause(Stop("busy",status:503))?["retry"] as? Int==120,
              policy.pause(Stop("limit",status:429,retry:750))?["retry"] as? Int==750,
              policy.pause(URLError(.timedOut))==nil else{throw Problem.verify}
        policy.success()
        guard policy.pause(URLError(.networkConnectionLost))?["attempt"] as? Int==1 else{throw Problem.verify}
        for code in [400,401,403,404,451,500] {
            guard Stop("test",status:code,retry:600).retrySeconds==nil else{throw Problem.verify}
        }
        guard Stop("test",status:503).retrySeconds==60,
              Stop("test",status:429,retry:700).retrySeconds==700 else{throw Problem.verify}
        let c=Credentials(account:nil,api:"example",secret:"not-a-real-key")
        let req=try permissions(c,now:123)
        let backup=try permissions(c,host:.backup,now:123)
        guard backup.url?.host=="api-gcp.binance.com",backup.url?.query==req.url?.query,
              transient(URLError(.timedOut)),!transient(URLError(.serverCertificateUntrusted)),
              AccountHost(rawValue:"data-api.binance.vision")==nil,
              req.url?.host=="api.binance.com",req.httpMethod=="GET",req.url?.path=="/sapi/v1/account/apiRestrictions",
              allowed("api.exness.com"),!allowed("exness.com.other.test"),!allowed("abc.test/x.exness.com"),
              try binance(["enableReading":true,"enableWithdrawals":true]).contains("bổ sung") else{throw Problem.invalid}
        let key=Curve25519.Signing.PrivateKey()
        let hex=(key.rawRepresentation+key.publicKey.rawRepresentation).map{String(format:"%02x",$0)}.joined()
        let demo=Credentials(account:"10",api:"exnsk-synthetic",secret:hex)
        let request=try signed(demo,"api.exness.com","/v1/trading/access-point?account_id=10",now:123)
        guard request.httpMethod=="GET",request.value(forHTTPHeaderField:"EXN-SIGN") != nil else{throw Problem.invalid}
        let bars:[Object]=(0..<5).map{["time":String(format:"2026-12-21T00:%02d:00Z",$0),"open":2.0,"high":3.0,"low":1.0,"close":2.0]}
        let from=Int64(ISO8601DateFormatter().date(from:"2026-12-21T00:00:00Z")!.timeIntervalSince1970)
        _=try checkBars(["candles":bars],from:from)
        let rows=try candleRows(["candles":[bars[0],bars[4]]],from:from,until:from+300)
        guard rows.count==2,rows[0].count==5 else{throw Problem.invalid}
        do{_=try candleRows(["candles":[bars[1],bars[0]]],from:from,until:from+300);throw Stop("test")}catch Problem.invalid {}
        do{_=try checkBars(["candles":bars],from:from+60);throw Problem.invalid}catch is Stop{}
    }
}

extension MarketCheck {
    private static func num(_ raw:Any?) -> Double? {
        guard let raw,let v=Double(String(describing:raw)),v.isFinite, v>=0 else{return nil}
        return v
    }
    private static func supported(_ s:String,_ p:String)->Bool {
        if p=="spot" || p=="futures"{
            return (5...22).contains(s.utf8.count) && s.hasSuffix("USDT") && s.utf8.allSatisfy{(65...90).contains($0)||(48...57).contains($0)}
        }
        if p=="metal" {return ["XAUUSD","XAGUSD","XPTUSD","XPDUSD"].contains(s)}
        let fx=Set("AED AUD BGN BHD BRL CAD CHF CLP CNH CNY COP CZK DKK EGP EUR GBP HKD HUF IDR ILS INR ISK JPY KES KRW KWD MAD MXN MYR NOK NZD OMR PHP PLN QAR RON RUB SAR SEK SGD THB TRY TWD UGX USD VND ZAR".split(separator:" "))
        return p=="forex" && s.count==6 && fx.contains(s.prefix(3)) && fx.contains(s.suffix(3)) && s.prefix(3) != s.suffix(3)
    }
    private static func catalog(_ obj:Object,_ p:String)throws->Object{
        var list=[String]()
        if let rows=obj["symbols"] as? [Object] {
            for r in rows where r["status"] as? String=="TRADING" && r["quoteAsset"] as? String=="USDT" {
                if p=="spot" && r["isSpotTradingAllowed"] as? Bool != true {continue}
                if p=="futures" && r["contractType"] as? String != "PERPETUAL" {continue}
                if let s=r["symbol"] as? String,supported(s,p){list.append(s)}
            }
        } else if let names=obj["instruments"] as? [String] {list=names.filter{supported($0,p)}}
        guard !list.isEmpty else{throw Stop("Sàn chưa trả danh sách mã phù hợp.")}
        return ["symbols":Array(Set(list)).sorted()]
    }
    private static func binanceFees(_ data:Object,_ symbol:String,_ futures:Bool)throws->Object{
        guard data["symbol"] as? String==symbol else{throw Stop("Phí không khớp mã.")}
        if futures, let rate=num(data["takerCommissionRate"]),rate<=1 {
            return ["buy":rate*10000,"sell":rate*10000,"note":"Taker USDⓈ-M, chưa gồm phí tài trợ."]
        }
        var buy=0.0,sell=0.0
        for key in ["standardCommission","specialCommission","taxCommission"] {
            guard let row=data[key] as? Object,let taker=num(row["taker"]),let b=num(row["buyer"]),let a=num(row["seller"]) else{throw Stop("Thiếu thành phần phí.")}
            buy+=taker+b;sell+=taker+a
        }
        guard max(buy,sell)<=1 else{throw Stop("Phí ngoài phạm vi.")}
        return ["buy":buy*10000,"sell":sell*10000,"note":"Taker gồm thuế và phụ phí. Chưa giả định giảm phí bằng BNB."]
    }
    // The official Spot WebSocket API supports the same read-only commission lookup.
    // Only try this route on a transport failure BEFORE opening the Keychain.
    private static func wsFees(_ symbol:String,_ slot:Int) async throws -> Object{
        let config=URLSessionConfiguration.ephemeral
        config.httpCookieStorage=nil;config.urlCredentialStorage=nil;config.urlCache=nil
        config.timeoutIntervalForRequest=5
        let session=URLSession(configuration:config,delegate:NoRedirect(),delegateQueue:nil)
        let socket=session.webSocketTask(with:URL(string:"wss://ws-api.binance.com:443/ws-api/v3")!)
        socket.maximumMessageSize=64000
        socket.resume()
        let stop=Task {try await Task.sleep(nanoseconds:7_000_000_000);socket.cancel(with:.goingAway,reason:nil)}
        defer{stop.cancel();socket.cancel(with:.normalClosure,reason:nil);session.invalidateAndCancel()}
        func query(_ seq:Int,_ op:String,_ params:Object) async throws ->Object{
            let request:Object=["id":seq,"method":op,"params":params]
            let data=try JSONSerialization.data(withJSONObject:request)
            try await socket.send(.string(String(decoding:data,as:UTF8.self)))
            let frame=try await socket.receive()
            let raw:Data
            switch frame {
            case .data(let buf):raw=buf
            case .string(let text):raw=Data(text.utf8)
            @unknown default:throw Problem.invalid
            }
            guard let body=try JSONSerialization.jsonObject(with:raw) as? Object,
                  body["id"] as? Int==seq,let status=body["status"] as? Int else{throw Problem.invalid}
            guard status==200,let result=body["result"] as? Object else{
                throw Stop("Binance WebSocket · trạng thái "+String(status)+". Đã dừng.")
            }
            return result
        }
        stage("giờ Binance WebSocket")
        let before=now
        let clockResult:Object
        do{clockResult=try await query(1,"time",[:])}
        catch let e as Stop{throw e}
        catch{throw Stop("Máy chủ tài khoản Binance REST và WebSocket chưa kết nối. Chưa gửi khóa. Giá công khai vẫn dùng riêng.")}
        let after=now
        guard let server=clockResult["serverTime"] as? Int64,server>after-60000,server<after+60000 else{throw Stop("Kiểm tra giờ trên Mac.")}
        let key=try credentials(.binance,slot:slot)
        guard key.api.utf8.allSatisfy({(48...57).contains($0)||(65...90).contains($0)||(97...122).contains($0)}) else{throw Stop("Kiểm tra định dạng API key HMAC.")}
        let stamp=now+(server-(before+after)/2)
        let payload="apiKey="+key.api+"&symbol="+symbol+"&timestamp="+String(stamp)
        let sig=HMAC<SHA256>.authenticationCode(for:Data(payload.utf8),using:SymmetricKey(data:Data(key.secret.utf8))).map{String(format:"%02x",$0)}.joined()
        stage("phí Binance WebSocket")
        let result=try await query(2,"account.commission",["apiKey":key.api,"symbol":symbol,"timestamp":stamp,"signature":sig])
        return try binanceFees(result,symbol,false)
    }
    private static func commission(_ symbol:String,_ futures:Bool,_ slot:Int) async throws ->Object {
        let host:String, delta:Int64
        if futures {host="fapi.binance.com";delta=try await clock(host)}
        else {
            host=AccountHost.primary.rawValue
            do{delta=try await clock(host)}
            catch let error as URLError where transient(error){return try await wsFees(symbol,slot)}
        }
        let key=try credentials(.binance,slot:slot)
        let q="symbol="+symbol+"&timestamp="+String(now+delta)
        let sig=HMAC<SHA256>.authenticationCode(for:Data(q.utf8),using:SymmetricKey(data:Data(key.secret.utf8))).map{String(format:"%02x",$0)}.joined()
        let path=futures ? "/fapi/v1/commissionRate":"/api/v3/account/commission"
        var req=URLRequest(url:URL(string:"https://"+host+path+"?"+q+"&signature="+sig)!)
        req.setValue(key.api,forHTTPHeaderField:"X-MBX-APIKEY")
        return try binanceFees(await get(req,"Phí Binance"),symbol,futures)
    }
    private static func proSchedule(_ info:Object,_ id:String)throws->Object {
        guard info["account_id"] as? String==id,info["is_demo"] as? Bool==true,
              (info["account_type"] as? String)?.lowercased()=="pro" else{
            throw Stop("Không có phí theo mã và chưa xác nhận được tài khoản Demo Pro.")
        }
        return ["buy":0,"sell":0,"schedule":true,"note":"Ước tính theo biểu phí Exness Pro (0% hoa hồng). Sàn chưa trả phí riêng của mã. Spread tính riêng."]
    }
    private static func exFee(_ data:Object,_ symbol:String)throws->Object{
        let config=(data["conditions"] as? Object) ?? data
        guard (config["instrument"] as? String ?? symbol)==symbol else{throw Stop("Sai mã khi đọc phí.")}
        guard let setting=config["commission_settings"] as? Object else{throw Stop("Điều kiện mã không có biểu phí. Chưa xác minh hoa hồng.")}
        guard let v=setting["commission_value"] as? Object,let amount=num(v["amount"]) else{throw Stop("Biểu phí chưa có số tiền xác định. Chưa tự điền phí.")}
        if amount==0 {return ["buy":0,"sell":0,"note":"Hoa hồng bằng 0 theo điều kiện mã. Chênh lệch Bid/Ask tính riêng."]}
        guard let c=v["currency"] as? String,c.count==3,c.utf8.allSatisfy({(65...90).contains($0)}),
              let type=setting["commission_type"] as? String else{throw Stop("Chưa xác định đơn vị phí.")}
        if type=="per_lot_per_side",let size=num(config["contract_size"]),size>0,c==String(symbol.suffix(3)){
            return ["flat":amount/size,"note":"Hoa hồng theo lot, quy về mỗi đơn vị cơ sở mỗi chiều."]
        }
        let label=["per_lot_per_side":"lot mỗi chiều","per_lot_per_trade":"lot mỗi giao dịch","per_million_usd":"triệu USD"]
        throw Stop("Hoa hồng \(amount) \(c)/\(label[type] ?? "đơn vị"). Chưa đủ căn cứ quy đổi.")
    }
    private struct Tick {let at:Double,bid:Double,ask:Double}
    private static func estimate(_ prices:[Tick],_ latencies:[Double],_ bidOnly:Bool)throws->Object {
        guard prices.count>=4,!latencies.isEmpty,latencies.allSatisfy({$0.isFinite && $0>0 && $0<60000}),
              prices.allSatisfy({$0.at.isFinite && $0.bid.isFinite && $0.ask.isFinite && $0.bid>0 && $0.ask>=$0.bid}),
              zip(prices,prices.dropFirst()).allSatisfy({$0.at<$1.at}) else{throw Stop("Thiếu báo giá hợp lệ. Thử lại khi thị trường hoạt động.")}
        let rtt=latencies.sorted()[latencies.count/2]
        var adverse=[Double](),times=[Double](),spreads=[Double]()
        for (i,t) in prices.enumerated() {
            spreads.append((t.ask-t.bid)/t.bid*10000)
            guard let later=prices.dropFirst(i+1).first(where:{$0.at-t.at>=rtt}) else{continue}
            times.append(later.at-t.at)
            adverse.append(max(0,(later.ask/t.ask-1),(1-later.bid/t.bid))*10000)
        }
        guard adverse.count>=3 else{throw Stop("Chưa đủ mẫu trong khoảng trễ.")}
        let movement=adverse.sorted()[Int(Double(adverse.count-1)*0.75)]
        let spread=spreads.sorted()[prices.count/2]
        return ["slip":movement,"rtt":Int(rtt.rounded()),"window":Int(times.sorted()[times.count/2].rounded()),
                "spread":spread,"samples":adverse.count,"spreadCost":bidOnly ? spread/2:0.0]
    }
    private static var ms:Double {Double(DispatchTime.now().uptimeNanoseconds)/1e6}
    private static func book(_ symbol:String,_ futures:Bool) async throws ->Object {
        let base=futures ? "https://fapi.binance.com/fapi/v1":"https://data-api.binance.vision/api/v3"
        let req=URLRequest(url:URL(string:base+"/ticker/bookTicker?symbol="+symbol)!)
        var ticks=[Tick](),times=[Double]()
        let start=ms
        for i in 0..<10 {
            if i>0 {try await Task.sleep(nanoseconds:200_000_000)}
            let begin=ms
            let row=try await get(req,"Báo giá",timeout:3)
            guard row["symbol"] as? String==symbol,let b=num(row["bidPrice"]),let a=num(row["askPrice"]) else{throw Stop("Báo giá không hợp lệ.")}
            let at=ms
            ticks.append(Tick(at:at,bid:b,ask:a));times.append(at-begin)
            if at-start>=4500 {break}
        }
        return try estimate(ticks,times,false)
    }
    // The native WebSocket transport sends all six headers on the TLS upgrade.
    // No redirects, reconnections or subscription to any other instrument.
    private final class QuoteSession: @unchecked Sendable {
        private let connection:NWConnection
        private let queue=DispatchQueue(label:"local.trace.bidask")
        private let symbol:String
        private let message:Data
        private var quotes=[Tick](),delays=[Double]()
        private var waiting:String?
        private var subscribed=false
        // Report only the failure layer. System error descriptions can contain account paths.
        static func layer(_ error:NWError) -> String {
            switch error {
            case .dns: return "Exness · Chưa phân giải được tên miền báo giá."
            case .tls: return "Exness · Không xác minh được kết nối bảo mật của luồng giá."
            case .posix(let code): return "Exness · Không kết nối được luồng giá (mã "+String(code.rawValue)+")."
            default: return "Exness · Chưa nhận được luồng giá."
            }
        }
        private var completion:CheckedContinuation<Object,Error>?
        init(_ request:URLRequest,_ symbol:String)throws{
            guard let url=request.url,url.scheme=="wss",let host=url.host,allowed(host),
                  let headers=request.allHTTPHeaderFields,
                  headers.filter({$0.key.lowercased().hasPrefix("exn-")}).count==6 else{
                throw Stop("Thiếu thông tin ký luồng Exness.")
            }
            let ws=NWProtocolWebSocket.Options()
            ws.autoReplyPing=true;ws.maximumMessageSize=64000
            ws.setAdditionalHeaders(headers.map{(name:$0.key,value:$0.value)})
            let params=NWParameters(tls:NWProtocolTLS.Options(),tcp:NWProtocolTCP.Options())
            params.defaultProtocolStack.applicationProtocols.insert(ws,at:0)
            connection=NWConnection(to:.url(url),using:params)
            self.symbol=symbol
            let sub:Object=["id":"trace-sample","subscribe":["event":"ticks","instruments":[symbol],"send-last-ticks-on-subscribe":true]]
            message=try JSONSerialization.data(withJSONObject:sub)
        }
        func collect() async throws ->Object {
            try await withCheckedThrowingContinuation { token in
                queue.async { [self] in
                    completion=token
                    connection.stateUpdateHandler={ [self] state in
                        guard completion != nil else{return}
                        switch state{
                        case .ready:
                            waiting=nil
                            guard !subscribed else {return}
                            subscribed=true
                            send(message,NWProtocolWebSocket.Metadata(opcode:.text))
                            receive()
                            for n in 0..<3 {queue.asyncAfter(deadline:.now()+Double(n)*0.7){self.ping()}}
                            queue.asyncAfter(deadline:.now()+5){self.finish()}
                        case .waiting(let error):
                            // A transient path wait can become ready on this same connection.
                            // Do not open a new one or resubscribe after an interrupted sample.
                            waiting=Self.layer(error)
                            if subscribed {finish(waiting)}
                            else if case .tls=error {finish(waiting)}
                        case .failed(let error):finish(Self.layer(error))
                        case .cancelled:finish("Đã ngắt luồng báo giá.")
                        default:break
                        }
                    }
                    connection.start(queue:queue)
                    queue.asyncAfter(deadline:.now()+8){self.finish(self.waiting)}
                }
            }
        }
        private func finish(_ error:String?=nil){
            guard let token=completion else{return}
            completion=nil
            connection.stateUpdateHandler=nil;connection.cancel()
            if let error {token.resume(throwing:Stop(error));return}
            guard !delays.isEmpty,quotes.count>=4 else{
                token.resume(throwing:Stop("Exness · "+String(quotes.count)+" báo giá, "+String(delays.count)+" mẫu trễ. Chưa đủ để tính."));return
            }
            do {token.resume(returning:try estimate(quotes,delays,true))}
            catch {token.resume(throwing:error)}
        }
        private func send(_ bytes:Data,_ metadata:NWProtocolWebSocket.Metadata){
            let context=NWConnection.ContentContext(identifier:"quote",metadata:[metadata])
            connection.send(content:bytes,contentContext:context,isComplete:true,completion:.contentProcessed{ [self] e in
                if e != nil {finish("Không gửi được đăng ký báo giá Exness.")}
            })
        }
        private func ping(){
            guard completion != nil else{return}
            let ping=NWProtocolWebSocket.Metadata(opcode:.ping)
            let start=ms
            ping.setPongHandler(queue){ [self] e in
                if completion != nil && e==nil {delays.append(ms-start)}
            }
            send(Data(),ping)
        }
        private func receive(){
            connection.receiveMessage{ [self] data,context,_,error in
                guard completion != nil else{return}
                let meta=context?.protocolMetadata.first(where:{$0 is NWProtocolWebSocket.Metadata}) as? NWProtocolWebSocket.Metadata
                if error != nil || meta?.opcode == .close {finish("Luồng báo giá đã đóng trước khi đo xong.");return}
                if let data,let root=(try? JSONSerialization.jsonObject(with:data)) as? Object {
                    if root["error"] is Object {finish("Exness từ chối đăng ký luồng giá.");return}
                    let tick=(root["tick"] as? Object) ?? (root["payload"] as? Object) ?? root
                    if tick["instrument"] as? String==symbol,let bid=num(tick["bid"]),let ask=num(tick["ask"]),bid>0,ask>=bid {
                        quotes.append(Tick(at:ms,bid:bid,ask:ask))
                    }
                }
                if quotes.count>=256 {finish()} else {receive()}
            }
        }
    }
    private static func exTicks(_ c:Credentials,_ host:String,_ id:String,_ symbol:String) async throws -> Object{
        let path="/v1/server-events/accounts/"+id+"/ws/ticks"
        var req=try signed(c,host,path,now:now)
        req.url=URL(string:"wss://"+host+path)
        req.setValue("TRACE-Mac/0.2",forHTTPHeaderField:"User-Agent")
        return try await QuoteSession(req,symbol).collect()
    }
    private static func spreadOnly(_ bid:[[Any]],_ ask:[[Any]],_ end:Int64)throws->Object{
        guard bid.count==5,ask.count==5 else{throw Stop("Thiếu 5 cặp nến gần nhất. Không dùng giá cũ.")}
        var spreads=[Double]()
        for i in 0..<5 {
            let at=end-Int64(5-i)*60
            guard bid[i][0] as? Int64==at,ask[i][0] as? Int64==at,
                  let b=bid[i][4] as? Double,let a=ask[i][4] as? Double,b>0,a>=b else{
                throw Stop("Nến Bid và Ask không khớp giờ hoặc giá.")
            }
            spreads.append((a/b-1)*10000)
        }
        let median=spreads.sorted()[2]
        return ["spread":median,"spreadCost":median/2,"end":end]
    }
    private static func recentSpread(_ c:Credentials,_ host:String,_ id:String,_ symbol:String)async throws->Object{
        let end=(now/1000-3)/60*60
        let start=end-300
        let date=ISO8601DateFormatter().string(from:Date(timeIntervalSince1970:Double(start)))
        func rows(_ type:String)async throws->[[Any]]{
            let path="/v1/market-data/accounts/"+id+"/candles?instrument="+symbol+"&price_type="+type+"&timeframe=M1&from="+date+"&count=5"
            let data=try await get(signed(c,host,path,now:now),"Nến "+type+" Exness")
            return try candleRows(data,from:start,until:end)
        }
        let bids=try await rows("bid")
        let asks=try await rows("ask")
        return try spreadOnly(bids,asks,end)
    }
    static func info() async -> Data {
        var reply:Object
        do {
            guard isatty(STDIN_FILENO)==0,let line=readLine(),line.utf8.count<512,
                  let r=try JSONSerialization.jsonObject(with:Data(line.utf8)) as? Object,let kind=r["kind"] as? String,let p=r["product"] as? String,
                  let symbol=r["symbol"] as? String,["catalog","fees","estimate","costs","spread"].contains(kind),
                  !["costs","spread"].contains(kind) || ["metal","forex"].contains(p),
                  ["spot","futures","metal","forex"].contains(p),kind=="catalog" || supported(symbol,p) else{throw Problem.invalid}
            guard let slot=r["apiSlot"] as? Int,(1...99).contains(slot) || (slot==0 && (p=="spot" || p=="futures") && kind != "fees") else{throw Stop("Chọn tài khoản API trước.")}
            if p=="spot" || p=="futures" {
                let f=p=="futures"
                switch kind {
                case "catalog":
                    let url=f ? "https://fapi.binance.com/fapi/v1/exchangeInfo":"https://data-api.binance.vision/api/v3/exchangeInfo?permissions=SPOT&showPermissionSets=false"
                    reply=try catalog(await get(URLRequest(url:URL(string:url)!),"Danh mục Binance",maxBytes:24_000_000),p)
                case "fees":reply=try await commission(symbol,f,slot)
                default:reply=try await book(symbol,f)
                }
            } else {
                let key=try credentials(.exness,slot:slot)
                let (host,id,_)=try await access(key)
                if kind=="spread" {reply=try await recentSpread(key,host,id,symbol)}
                else if kind=="estimate" {stage("báo giá Exness");reply=try await exTicks(key,host,id,symbol)}
                else {
                    let path="/v1/configuration/accounts/"+id+"/instruments"+(kind=="catalog" ? "?tradable_only=true":"/"+symbol+"/conditions")
                    let data=try await get(signed(key,host,path,now:now),"Điều kiện Exness")
                    var schedule:Object?
                    let config=(data["conditions"] as? Object) ?? data
                    if kind != "catalog",config["commission_settings"] == nil,
                       (config["instrument"] as? String ?? symbol)==symbol {
                        let path="/v1/configuration/accounts/"+id+"/account"
                        let meta=try await get(signed(key,host,path,now:now),"Loại tài khoản Exness")
                        schedule=try? proSchedule(meta,id)
                    }
                    if kind=="costs" {
                        // One discovery, one limit check. Do not continue after an HTTP failure.
                        var fee:Object, sample:Object
                        do {fee=try schedule ?? exFee(data,symbol)}
                        catch let e as Stop {fee=["error":e.message]}
                        stage("báo giá Exness")
                        do {sample=try await exTicks(key,host,id,symbol)}
                        catch let e as Stop {sample=["error":e.message]}
                        catch {sample=["error":"Chưa nhận đủ báo giá trực tiếp."]}
                        reply=["fees":fee,"estimate":sample]
                    } else {reply=try kind=="catalog" ? catalog(data,p):(schedule ?? exFee(data,symbol))}
                }
            }
        }catch let e as Stop{reply=["error":e.message]}
        catch {reply=["error":"Chưa nhận được dữ liệu hợp lệ từ sàn."]}
        return (try? JSONSerialization.data(withJSONObject:reply)) ?? Data()
    }
    private static func testMarketInfo()throws {
        let bids:[[Any]]=(1...5).map{[Int64($0*60),100,100,100,100.0]}
        let asks:[[Any]]=(1...5).map{[Int64($0*60),101,101,101,101.0]}
        let spread=try spreadOnly(bids,asks,360)
        guard let half=spread["spreadCost"] as? Double,abs(half-50)<0.000001,spread["slip"]==nil,
              (try? spreadOnly(bids,asks,420))==nil,(try? spreadOnly(asks,bids,360))==nil else{throw Problem.invalid}
        let samplePro:Object=["account_id":"111","is_demo":true,"account_type":"Pro"]
        let schedule=try proSchedule(samplePro,"111")
        guard schedule["schedule"] as? Bool==true,(try? proSchedule(samplePro,"222"))==nil,
            (try? proSchedule(["account_id":"111","is_demo":false,"account_type":"Pro"],"111"))==nil,
            (try? proSchedule(["account_id":"111","is_demo":true,"account_type":"Raw"],"111"))==nil else {throw Problem.invalid}
        let rates=["buyer":"0.0001","seller":"0","taker":"0.00002"]
        let result=try binanceFees(["symbol":"ETHUSDT","standardCommission":rates,"specialCommission":rates,"taxCommission":rates],"ETHUSDT",false)
        let check=try catalog(["instruments":["EURUSD","XAUUSD","ABCDEF"]],"forex")
        var sample=[Tick]()
        for n in 0..<7 {let a=Double(n);sample.append(Tick(at:a*200,bid:100+a,ask:101+a))}
        let measured=try estimate(sample,[210,220,215],true)
        guard (try? estimate(sample,[0],true))==nil,
              (try? estimate(sample,[Double.infinity],true))==nil,
              (try? estimate(sample.reversed(),[200],true))==nil,
              QuoteSession.layer(.posix(.ETIMEDOUT)).contains("mã") else{throw Problem.verify}
        let fee=try exFee(["commission_settings":["commission_value":["amount":"0"]]],"XAUUSD")
        guard let buy=result["buy"] as? Double,abs(buy-3.6)<0.00001,check["symbols"] as? [String]==["EURUSD"],
            measured["window"] as? Int==400,fee["buy"] as? Int==0,!supported("XAUUSD/","metal") else{throw Problem.invalid}
    }
}

// A dedicated read-only child. No headers, account identifiers, or server
// messages may leave the vault. Never request a cached tick on reconnect.
extension MarketCheck {
    private static func liveQuote(_ root:Object, _ symbol:String) -> Object? {
        let payload=(root["payload"] as? Object) ?? root
        let tick=(payload["tick"] as? Object) ?? payload
        guard tick["instrument"] as? String==symbol,
              let bid=num(tick["bid"]),let ask=num(tick["ask"]),bid>0,ask>=bid else{return nil}
        let received=now
        if let n=num(tick["timestamp"] ?? tick["time"]) {
            let millis=n>1e14 ? n/1000 : (n>1e11 ? n:n*1000)
            guard abs(millis-Double(received))<3000 else{return nil}
        }
        return ["bid":bid,"ask":ask,"at":received]
    }
    // Run the same read-only path as the real worker. The window only gets
    // a fixed diagnostic, never an HTTP body, a host, or an account number.
    static func checkQuotes() async -> String {
        await Task.detached {
            let proc=Process(),input=Pipe(),out=Pipe()
            guard let exe=Bundle.main.executableURL else{return "Không tìm thấy Vault."}
            proc.executableURL=exe
            proc.arguments=["--exness-live","--sample"]
            proc.standardInput=input;proc.standardOutput=out;proc.standardError=FileHandle.nullDevice
            do{
                try proc.run()
                defer{if proc.isRunning {proc.terminate()}}
                try input.fileHandleForWriting.write(contentsOf:Data("{\"slot\":1,\"symbol\":\"XAUUSD\",\"product\":\"metal\"}\n".utf8))
                try input.fileHandleForWriting.close()
                let reply=try out.fileHandleForReading.readToEnd() ?? Data()
                proc.waitUntilExit()
                guard proc.terminationReason == .exit else{return "Hết thời gian chờ mở luồng giá. Kiểm tra Keychain."}
                if let result=try? JSONSerialization.jsonObject(with:reply) as? Object {
                    if let count=result["ticks"] as? Int,count>0 {return "Đã nhận "+String(count)+" báo giá XAUUSD mới. Đã ngắt kết nối thử."}
                    if let code=result["http"] as? Int {
                        if code==101{return "Đã mở WebSocket. Chưa nhận được báo giá XAUUSD mới."}
                        if code<=0{return "Chưa xác nhận nâng cấp WebSocket (WS "+String(code)+")."}
                        return "Kênh giá XAUUSD trả HTTP "+String(code)+". Đã dừng kiểm tra."
                    }
                }
                switch proc.terminationStatus {
                case 5:return "Chưa mở được Keychain. Chưa gửi yêu cầu."
                case 6:return "Máy chủ chưa chấp nhận đăng ký XAUUSD."
                case 8:return "Chưa xác nhận được máy chủ của tài khoản demo."
                case 14:return "Exness giới hạn lượt đọc. Không thử lại ngay."
                default:return "Chưa kết nối được kênh giá. Không tự thử lại."
                }
            }catch{return "Không chạy được kiểm tra giá."}
        }.value
    }
    static func live() async -> Int32 {
        let sample=CommandLine.arguments.dropFirst().dropFirst().first=="--sample"
        func result(_ object:Object) {
            if let data=try? JSONSerialization.data(withJSONObject:object){try? FileHandle.standardOutput.write(contentsOf:data)}
        }
        let parent=getppid()
        guard parent>1,isatty(STDIN_FILENO)==0,let line=readLine(),line.utf8.count<256,
              let j=(try? JSONSerialization.jsonObject(with:Data(line.utf8))) as? Object,
              let slot=j["slot"] as? Int,(1...99).contains(slot),
              let product=j["product"] as? String,["metal","forex"].contains(product),
              let symbol=j["symbol"] as? String,supported(symbol,product) else{return 4}
        let timer=DispatchSource.makeTimerSource(queue:.global())
        timer.schedule(deadline:.now()+2,repeating:2)
        timer.setEventHandler{if getppid() != parent {exit(0)}}
        timer.resume()
        defer{timer.cancel()}
        alarm(sample ? 90:35)
        guard let c=try? credentials(.exness,slot:slot) else{return 5}
        do{
            alarm(30)
            let (host,id,_)=try await access(c)
            let path="/v1/server-events/accounts/"+id+"/ws/ticks"
            var request=try signed(c,host,path,now:now)
            request.url=URL(string:"wss://"+host+path)
            request.setValue("TRACE-Mac/0.2",forHTTPHeaderField:"User-Agent")
            let connection=NWConnection(host:NWEndpoint.Host(host),port:443,using:.tls)
            connection.start(queue:DispatchQueue(label:"trace.vault.quotes"))
            defer{connection.cancel()}
            let stream=TickSocket(connection)
            let key=Data((0..<16).map{_ in UInt8.random(in:0...255)}).base64EncodedString()
            guard let headers=request.allHTTPHeaderFields else{return 4}
            let upgrade=try TickSocket.upgrade(host,path,key,headers)
            try await stream.send(upgrade)
            let response=try await stream.header()
            let status=TickSocket.verify(response,key)
            if let root=FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask).first {
                let file=root.appendingPathComponent("local.trace.lab/M2/Markets/Exness/ticks.status")
                let label="WS "+String(status)
                try? Data(label.utf8).write(to:file,options:.atomic)
            }
            guard status==101 else{
                if sample {result(["http":status])}
                switch status {
                case 401:return 11
                case 403:return 12
                case 404:return 13
                case 429:return 14
                case 400:return 15
                case 200:return 16
                case 300...399:return 17
                case 500...599:return 3
                default:return 7
                }
            }
            let sub:Object=["id":"trace-live","subscribe":["event":"ticks","instruments":[symbol],"send-last-ticks-on-subscribe":false]]
            try await stream.send(TickSocket.frame(1,try JSONSerialization.data(withJSONObject:sub)))
            alarm(0)
            if sample {
                let timeout=DispatchSource.makeTimerSource(queue:.global())
                timeout.schedule(deadline:.now()+8)
                timeout.setEventHandler {connection.cancel()}
                timeout.resume()
                defer{timeout.cancel()}
                var count=0
                do{
                    while count<5 {
                        let (fin,op,bytes)=try await stream.receive()
                        if op==8 {break}
                        if op==9 {try await stream.send(TickSocket.frame(10,bytes));continue}
                        guard fin,op==1||op==2,let root=(try? JSONSerialization.jsonObject(with:bytes)) as? Object else{continue}
                        if root["error"] is Object {return 6}
                        if liveQuote(root,symbol) != nil {count+=1}
                    }
                }catch{}
                result(["http":101,"ticks":count])
                return count>0 ? 0:7
            }
            let keepAlive=Task{
                while !Task.isCancelled {
                    do {try await Task.sleep(nanoseconds:20_000_000_000)
                        try Task.checkCancellation()
                        alarm(12)
                        try await stream.send(TickSocket.frame(9,Data()))
                    } catch {connection.cancel();return}
                }
            }
            defer{keepAlive.cancel()}
            var fragments:Data?
            while true{
                let (final,op,data)=try await stream.receive()
                switch op {
                case 8:return 3
                case 9:try await stream.send(TickSocket.frame(10,data));continue
                case 10:alarm(0);continue
                case 0:guard fragments != nil else{return 7}
                case 1,2:guard fragments==nil else{return 7};fragments=Data()
                default:return 7
                }
                fragments?.append(data)
                guard let message=fragments,message.count<=65536 else{return 7}
                if !final {continue}
                fragments=nil
                guard let root=(try? JSONSerialization.jsonObject(with:message)) as? Object else{continue}
                if root["error"] is Object {return 6}
                if let quote=liveQuote(root,symbol) {
                    var out=try JSONSerialization.data(withJSONObject:quote)
                    out.append(10);try FileHandle.standardOutput.write(contentsOf:out)
                }
            }
        }catch let e as Stop {if e.status==429{return 14};return (e.status ?? 0)>=500 ? 3:8}
        catch {return 3}
    }

    // RFC 6455 over system TLS. Preserve the mandatory empty EXN header
    // verbatim, reject redirects and expose only the numeric handshake status.
    private final class TickSocket: @unchecked Sendable {
        let socket:NWConnection
        private var buffer=Data()
        init(_ socket:NWConnection){self.socket=socket}
        // The ticks Access Point selects this subprotocol. Offer it explicitly
        // and reject any unsupported or ambiguous selection.
        static let ticksProtocol="exness-ws-protocol"
        static func upgrade(_ host:String,_ path:String,_ key:String,_ headers:[String:String]) throws ->Data{
            guard allowed(host),path.range(of:"^/v1/server-events/accounts/[0-9]+/ws/ticks$",options:.regularExpression) != nil else{throw Problem.invalid}
            var lines=["GET "+path+" HTTP/1.1","Host: "+host,"Upgrade: websocket","Connection: Upgrade",
                       "Sec-WebSocket-Version: 13","Sec-WebSocket-Protocol: "+ticksProtocol,"Sec-WebSocket-Key: "+key,"User-Agent: TRACE-Mac/0.2"]
            for name in ["EXN-API-KEY","EXN-IDEMPOTENCY-KEY","EXN-TIMESTAMP","EXN-SIGN-VERSION","EXN-DATA","EXN-SIGN"] {
                guard let value=headers.first(where:{$0.key.uppercased()==name})?.value,
                      value.isEmpty==(name=="EXN-IDEMPOTENCY-KEY"),
                      value.utf8.allSatisfy({(33...126).contains($0)}) else{throw Problem.invalid}
                lines.append(name+":"+(value.isEmpty ? "":" "+value))
            }
            return Data((lines.joined(separator:"\r\n")+"\r\n\r\n").utf8)
        }
        static func verify(_ header:String,_ key:String)->Int {
            let lines=header.components(separatedBy:"\r\n")
            guard let first=lines.first,first.hasPrefix("HTTP/1.1 "),let status=Int(first.dropFirst(9).prefix(3)) else{return 0}
            if status != 101 {return status}
            var fields=[String:String]()
            for line in lines.dropFirst(){
                let pair=line.split(separator:":",maxSplits:1,omittingEmptySubsequences:false)
                guard pair.count==2 else{return 0}
                let name=pair[0].lowercased()
                if name.hasPrefix("sec-websocket-") && fields[name] != nil {return -6}
                fields[name]=pair[1].trimmingCharacters(in:.whitespaces)
            }
            let raw=Data((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").utf8)
            let accept=Data(Insecure.SHA1.hash(data:raw)).base64EncodedString()
            func has(_ name:String,_ token:String)->Bool {
                fields[name]?.lowercased().split(separator:",").contains(where:{$0.trimmingCharacters(in:.whitespaces)==token})==true
            }
            guard has("upgrade","websocket") else{return -1}
            guard has("connection","upgrade") else{return -2}
            guard fields["sec-websocket-accept"]==accept else{return -3}
            guard fields["sec-websocket-extensions"]==nil else{return -4}
            if let chosen=fields["sec-websocket-protocol"],chosen != ticksProtocol {return -5}
            return 101
        }
        static func frame(_ op:UInt8,_ data:Data)throws->Data{
            guard data.count<=65535,op<8 || data.count<=125 else{throw Problem.invalid}
            let mask=(0..<4).map{_ in UInt8.random(in:0...255)}
            var out=Data([0x80|op])
            if data.count<=125 {out.append(0x80|UInt8(data.count))}
            else{out.append(contentsOf:[254,UInt8(data.count>>8),UInt8(data.count&255)])}
            out.append(contentsOf:mask)
            for (i,b) in data.enumerated(){out.append(b ^ mask[i%4])}
            return out
        }
        func send(_ data:Data) async throws{
            try await withCheckedThrowingContinuation{(c:CheckedContinuation<Void,Error>) in
                socket.send(content:data,completion:.contentProcessed{error in
                    if let error {c.resume(throwing:error)} else {c.resume()}
                })
            }
        }
        private func read() async throws{
            let bytes:Data=try await withCheckedThrowingContinuation{c in
                socket.receive(minimumIncompleteLength:1,maximumLength:16384){data,_,_,error in
                    if let data,!data.isEmpty{c.resume(returning:data)}
                    else{c.resume(throwing:error ?? NWError.posix(.ECONNRESET))}
                }
            }
            buffer.append(bytes)
        }
        func header() async throws->String{
            let delimiter=Data("\r\n\r\n".utf8)
            while buffer.count<32768{
                if let end=buffer.range(of:delimiter){
                    let text=String(decoding:buffer[..<end.lowerBound],as:UTF8.self)
                    buffer.removeSubrange(buffer.startIndex..<end.upperBound)
                    return text
                }
                try await read()
            }
            throw Problem.invalid
        }
        private func take(_ n:Int) async throws->Data{
            while buffer.count<n {try await read()}
            let data=Data(buffer.prefix(n))
            buffer.removeFirst(n);return data
        }
        func receive() async throws->(Bool,UInt8,Data){
            let bits=try await take(2)
            let final=bits[0]&128 != 0,op=bits[0]&15
            guard bits[0]&112==0,bits[1]&128==0,op<8 || (final && bits[1]<=125) else{throw Problem.invalid}
            var n=Int(bits[1])
            if n>=126 {
                let bytes=try await take(n==126 ? 2:8)
                let size=bytes.reduce(UInt64(0)){$0<<8|UInt64($1)}
                guard size<=65536,size>=(n==126 ? 126:65536) else{throw Problem.invalid}
                n=Int(size)
            }
            return (final,op,try await take(n))
        }
    }
}

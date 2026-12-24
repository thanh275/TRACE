import AppKit
import Foundation

// No clipboard access, cookie store, automatic redirection or API keys on disk.
struct Facts: Codable, Equatable {
    let buy, sell, delta, count: Int
    let unit, formula: String
    var valid: Bool {
        [buy,sell,count].allSatisfy { (0...1_000_000_000).contains($0) }
        && count > 0 && delta == buy - sell && unit == "0.001 BTC" && formula == "buy-sell"
    }
}
enum Failure: Error { case invalid }
struct FlowQuestion {
    let text, operation: String
    init(_ text:String, _ operation:String) throws {
        let allowed=Set("mua bán chủ động khối lượng chênh lệch delta volume giao dịch đã khớp btc là bao nhiêu nhiều hơn ít mạnh yếu bên nào chiếm ưu thế ra sao như hiện tại từ đầu phiên đến giờ này tính cho biết giúp tôi xem hãy so sánh giữa và với tổng cộng hai phía dương âm hay bằng nhau không có mức trừ của đang được trong phần".split(separator:" "))
        let words=text.split(separator:" ",omittingEmptySubsequences:false)
        let sum=words.contains("tổng") || words.contains("cộng")
        guard text.utf8.count<=256, text.utf16.count<=120, words.count<=24,
          words.allSatisfy({allowed.contains($0)}),
          words.contains("delta") || words.contains("volume") || text.contains("khối lượng") || (words.contains("mua") && words.contains("bán")),
          !sum || Set(words).isDisjoint(with:["delta","chênh","trừ","hơn"]),
          operation==(sum ? "buy+sell":"buy-sell") else {throw Failure.invalid}
        self.text=text
        self.operation=operation
    }
}
func makeBody(_ facts: Facts, _ question: FlowQuestion?=nil) throws -> Data {
    guard facts.valid else { throw Failure.invalid }
    let instruction:String
    if let q=question {
        instruction="""
        Simulated flow in units of 0.001 BTC. Question: \(q.text)?
        buy=\(facts.buy), sell=\(facts.sell). Calculate \(q.operation).
        Return only JSON with exactly two keys: formula ("\(q.operation)") and value (integer).
        """
    } else {
        instruction = """
    Simulated trades only. Calculate delta as buy minus sell. Return only a JSON object with exactly these keys:
    buy, sell, delta, count (all integers), unit ("0.001 BTC"), formula ("buy-sell").
    buy=\(facts.buy), sell=\(facts.sell), count=\(facts.count)
    """
    }
    let data = try JSONSerialization.data(withJSONObject: [
        "model":"deepseek-flash", "stream":false, "thinking":["type":"disabled"],
        "max_tokens":256, "response_format":["type":"json_object"],
        "messages":[["role":"user","content":instruction]]
    ])
    guard data.count <= 1024 else {throw Failure.invalid}
    return data
}
func validate(_ data: Data, _ facts: Facts, _ question: FlowQuestion?=nil) throws -> Data {
    guard data.count < 65536,
          let obj=try JSONSerialization.jsonObject(with:data) as? [String:Any],
          let choices=obj["choices"] as? [[String:Any]], choices.count==1,
          choices[0]["finish_reason"] as? String=="stop",
          let message=choices[0]["message"] as? [String:Any],
          let raw=message["content"] as? String,
          let fields=try JSONSerialization.jsonObject(with:Data(raw.utf8)) as? [String:Any] else {throw Failure.invalid}
    if let q=question {
        let expected=q.operation=="buy+sell" ? facts.buy+facts.sell : facts.delta
        guard fields.count==2, fields["formula"] as? String==q.operation,
              let number=fields["value"] as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.decimalValue==Decimal(expected) else {throw Failure.invalid}
    } else {
        guard fields.count==6,try JSONDecoder().decode(Facts.self,from:Data(raw.utf8))==facts else {throw Failure.invalid}
    }
    // Only return known local fields after comparison. Never show remote prose or errors.
    let trusted = try JSONSerialization.jsonObject(with:JSONEncoder().encode(facts))
    var response:[String:Any]=["facts":trusted]
    if let usage=obj["usage"] as? [String:Any], obj["model"] as? String=="deepseek-flash" {
        var counts:[String:Any]=["model":"deepseek-flash"]
        for key in ["prompt_tokens","completion_tokens","total_tokens","prompt_cache_hit_tokens","prompt_cache_miss_tokens"] {
            if let v=usage[key] as? NSNumber, CFGetTypeID(v) != CFBooleanGetTypeID(), (0...1_000_000).contains(v.intValue), v.doubleValue==Double(v.intValue) {
                counts[key]=v.intValue
            }
        }
        response["usage"]=counts
    }
    return try JSONSerialization.data(withJSONObject:response)
}
final class NoRedirect:NSObject, URLSessionTaskDelegate {
    func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,newRequest request:URLRequest,completionHandler:@escaping(URLRequest?)->Void){
        completionHandler(nil)
    }
}
#if LAB_TEST
@main struct LabTest {
    static func main() throws {
        let f=Facts(buy:4748,sell:3709,delta:1039,count:180,unit:"0.001 BTC",formula:"buy-sell")
        let raw=String(decoding:try makeBody(f),as:UTF8.self)
        precondition(!raw.contains("1039") && !raw.contains("Bearer") && !raw.contains("SIM_M3"))
        let good=String(decoding:try JSONEncoder().encode(f),as:UTF8.self)
        func reply(_ content:String,_ reason:String="stop") throws ->Data {
            try JSONSerialization.data(withJSONObject:["choices":[["finish_reason":reason,"message":["content":content]]]])
        }
        for bad in ["delta 123","mua bán người dùng","delta\nmua","delta@abc","delta  mua","tổng delta"] {
            precondition((try? FlowQuestion(bad,"buy-sell"))==nil)
        }
        let q=try FlowQuestion("tổng khối lượng","buy+sell")
        let filtered=String(decoding:try makeBody(f,q),as:UTF8.self)
        precondition(filtered.contains(q.text) && !filtered.contains("count") && !filtered.contains("1039"))
        _=try validate(reply(#"{"formula":"buy+sell","value":8457}"#),f,q)
        for bad in [#"{"formula":"buy-sell","value":8457}"#,#"{"formula":"buy+sell","value":8456}"#,good] {
            precondition((try? validate(reply(bad),f,q))==nil)
        }
        let plain=try validate(reply(good),f)
        let missing=try JSONSerialization.jsonObject(with:plain) as! [String:Any]
        precondition(missing["usage"]==nil && missing["facts"] != nil)
        var billed=try JSONSerialization.jsonObject(with:reply(good)) as! [String:Any]
        billed["model"]="deepseek-flash"
        billed["usage"]=["prompt_tokens":100,"completion_tokens":50,"total_tokens":150,"prompt_cache_hit_tokens":20,"prompt_cache_miss_tokens":80,"extra":1]
        let packet=try validate(JSONSerialization.data(withJSONObject:billed),f)
        let obj=try JSONSerialization.jsonObject(with:packet) as! [String:Any]
        let usage=obj["usage"] as! [String:Any]
        precondition(usage.count==6 && usage["total_tokens"] as? Int==150 && usage["extra"]==nil)
        for bad in [try reply(good,"length"),try reply(good.replacingOccurrences(of:"1039",with:"1")),
                    try reply(good.replacingOccurrences(of:"BTC",with:"USD")),try reply("unexpected"),
                    try reply("{\"extra\":0,"+good.dropFirst()),Data()] {
            precondition((try? validate(bad,f))==nil)
        }
        print("OK DeepSeek request allowlist, correct result, six invalid replies, no network")
    }
}
#else
@main struct Probe {
    @MainActor static func main() async {
        do {
            guard let line=readLine(),line.utf8.count<=512 else {return}
            let facts=try JSONDecoder().decode(Facts.self,from:Data(line.utf8))
            guard let envelope=try JSONSerialization.jsonObject(with:Data(line.utf8)) as? [String:Any] else {return}
            var question:FlowQuestion?
            if envelope["question"] != nil || envelope["operation"] != nil {
                guard let text=envelope["question"] as? String,let op=envelope["operation"] as? String else {return}
                question=try FlowQuestion(text,op)
            }
            let body=try makeBody(facts,question)
            let app=NSApplication.shared
            app.setActivationPolicy(.accessory)
            app.activate(ignoringOtherApps:true)
            let panel=NSAlert()
            panel.messageText="Thử một lần với DeepSeek Flash"
            let summary=question.map { "Câu hỏi “\($0.text)” · \($0.operation) · Mua \(facts.buy), bán \(facts.sell) (0,001 BTC). Chỉ gửi câu đã lọc và hai tổng mô phỏng đến api.deepseek.com." }
            panel.informativeText="""
            \(summary ?? "Gửi số liệu mô phỏng tới api.deepseek.com để kiểm tra phép trừ. Mua \(facts.buy) và bán \(facts.sell) theo đơn vị 0,001 BTC, gồm \(facts.count) giao dịch. Không gửi sổ vốn hay lịch sử.")
            
            TRACE giữ trước 0,001536 USD cho lần gửi này, hoàn phần dư có căn cứ theo số token và đơn giá cao điểm. Nếu thiếu dữ liệu, giữ nguyên khoản dự phòng. DeepSeek tính phí theo mức sử dụng thực tế. Chỉ gửi nếu anh đã kiểm tra giá và đồng ý trả phí.
            
            Nhập khóa API DeepSeek cho riêng lần này. TRACE không lưu khóa.
            """
            let entry=KeyEntry(frame:NSRect(x:0,y:0,width:380,height:64))
            guard let key=entry.ask(panel,placeholder:"Khóa DeepSeek") else{return}
            guard (12...256).contains(key.utf8.count),key.utf8.allSatisfy({$0>=33 && $0<=126}) else {return}
            print("READY")
            fflush(stdout)
            guard readLine()=="SEND_ONCE" else{return}
            let config=URLSessionConfiguration.ephemeral
            config.httpCookieStorage=nil
            config.urlCredentialStorage=nil
            config.urlCache=nil
            config.timeoutIntervalForRequest=12
            config.timeoutIntervalForResource=20
            let session=URLSession(configuration:config,delegate:NoRedirect(),delegateQueue:nil)
            defer{session.invalidateAndCancel()}
            var req=URLRequest(url:URL(string:"https://api.deepseek.com/chat/completions")!)
            req.httpMethod="POST"
            req.httpBody=body
            req.setValue("application/json",forHTTPHeaderField:"Content-Type")
            req.setValue("Bearer "+key,forHTTPHeaderField:"Authorization")
            let (data,response)=try await session.data(for:req)
            guard (response as? HTTPURLResponse)?.statusCode==200 else {throw Failure.invalid}
            let checked=try validate(data,facts,question)
            print(String(decoding:checked,as:UTF8.self))
            fflush(stdout)
        } catch {return}
    }
}
#endif

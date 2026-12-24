import Foundation

// Endpoints are fixed in the signed host. Never follow redirects with credentials.
enum ProviderURL:String {
    case deep = "https://api.deepseek.com/chat/completions"
    case claude = "https://api.anthropic.com/v1/messages"
    case gemini = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
    case catalog = "https://api.openai.com/v1/models"
    case responses = "https://api.openai.com/v1/responses"
    case token = "https://auth.openai.com/api/accounts/oauth/token"
    case revoke = "https://auth.openai.com/api/accounts/oauth/revoke"
    case jwks = "https://auth.openai.com/.well-known/jwks.json"
}

enum ProviderFailure:String, Error {
    case login, permission, model, quota, billing, interrupted, timeout, invalid, cancelled, unavailable, offline, throttled
    var text:String {
        switch self {
        case .login: return "Phiên đăng nhập hoặc khóa không hợp lệ. Hãy kết nối lại trong Cài đặt."
        case .permission: return "Tài khoản chưa cấp quyền cho TRACE hoặc dịch vụ từ chối quyền truy cập."
        case .model: return "Chọn lại mô hình được hỗ trợ."
        case .quota: return "Đã chạm giới hạn. Kiểm tra mức sử dụng của nhà cung cấp."
        case .billing: return "Cần kiểm tra số dư API."
        case .throttled: return "Dịch vụ đang giới hạn tốc độ."
        case .offline: return "Chưa kết nối được dịch vụ AI."
        case .interrupted: return "Kết nối bị gián đoạn."
        case .timeout: return "Quá thời gian chờ phản hồi. Chưa gửi lại yêu cầu."
        case .invalid: return "Không xác minh được dữ liệu trả về."
        case .cancelled: return "Đã hủy thao tác."
        case .unavailable: return "Dịch vụ chưa sẵn sàng."
        }
    }
    static func status(_ code:Int, _ report:JSON? = nil, deep:Bool=false) -> ProviderFailure {
        let detail=(report?["error"] as? JSON) ?? report
        switch detail?["code"] as? String {
        case "rate_limit_exceeded":return .throttled
        case "subscription_sharing_usage_limit_exceeded","insufficient_quota":return .quota
        case "subscription_sharing_user_not_eligible":return .permission
        case "subscription_sharing_usage_unavailable":return .unavailable
        case "subscription_sharing_unsupported_capability":return .model
        default:break
        }
        switch code {
        case 400,404,422:return .model
        case 408:return .interrupted
        case 401:return .login
        case 403:return .permission
        case 402:return .billing
        case 429:return deep ? .throttled : .quota
        case 500...599:return .unavailable
        default:return .invalid
        }
    }
}

typealias TraceHTTP = (ProviderURL, String?, Data?, String) throws -> Data

final class BoundedTransfer:NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private var data=Data()
    private var status=0
    private var complete=false
    private var timedOut=false
    private var offline=false
    private let finished=DispatchSemaphore(value:0)

    func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,
                    newRequest request:URLRequest,completionHandler:@escaping (URLRequest?)->Void) {
        completionHandler(nil)
    }
    func urlSession(_ session:URLSession,dataTask:URLSessionDataTask,didReceive response:URLResponse,
                    completionHandler:@escaping (URLSession.ResponseDisposition)->Void) {
        status=(response as? HTTPURLResponse)?.statusCode ?? 0
        completionHandler(response.expectedContentLength>2_097_152 ? .cancel : .allow)
    }
    func urlSession(_ session:URLSession,dataTask:URLSessionDataTask,didReceive data:Data) {
        if self.data.count+data.count>2_097_152 { dataTask.cancel();return }
        self.data.append(data)
    }
    func urlSession(_ session:URLSession,task:URLSessionTask,didCompleteWithError error:Error?) {
        let cause=(error as? URLError)?.code
        timedOut=cause == .timedOut
        if let code=cause, status==0, data.isEmpty, task.countOfBytesSent==0,
           [URLError.Code.notConnectedToInternet,.cannotFindHost,.cannotConnectToHost,.dnsLookupFailed].contains(code) {
            offline=true
        }
        complete=(error==nil)
        finished.signal()
    }
    static func bot(_ request:URLRequest)throws->Data {
        guard let url=request.url,url.scheme=="https",url.host=="api.telegram.org",url.port==nil,
              url.user==nil,url.password==nil,url.query==nil,url.fragment==nil,
              request.httpMethod=="POST",url.path.hasPrefix("/bot") else { throw BotFailure.invalid }
        let options=URLSessionConfiguration.ephemeral
        options.urlCache=nil
        options.urlCredentialStorage=nil
        options.httpCookieStorage=nil
        options.httpShouldSetCookies=false
        options.requestCachePolicy = .reloadIgnoringLocalCacheData
        options.timeoutIntervalForRequest=22
        options.timeoutIntervalForResource=25
        let receiver=BoundedTransfer()
        let session=URLSession(configuration:options,delegate:receiver,delegateQueue:nil)
        defer { session.invalidateAndCancel() }
        session.dataTask(with:request).resume()
        guard receiver.finished.wait(timeout:.now()+26) == .success,receiver.complete else {throw BotFailure.network}
        guard receiver.status==200 || (400...499).contains(receiver.status) else {throw BotFailure.network}
        return receiver.data
    }

    // Always run on a dedicated serial worker, independent of the trading and UI threads.
    static func limits(_ endpoint:ProviderURL)->(idle:Int,total:Int) {
        // A non-streaming reasoning response can stay silent while the model is generating.
        if endpoint == .deep { return (180,210) }
        if endpoint == .claude || endpoint == .gemini { return (90,110) }
        return (40,endpoint == .responses ? 88:15)
    }
    static func request(_ endpoint:ProviderURL, _ bearer:String?,_ body:Data?,_ mime:String) throws -> URLRequest {
        var req=URLRequest(url:URL(string:endpoint.rawValue)!)
        req.httpMethod=body==nil ? "GET":"POST"
        req.httpBody=body
        if body != nil { req.setValue(mime,forHTTPHeaderField:"Content-Type") }
        req.setValue(endpoint == .responses ? "text/event-stream":"application/json",forHTTPHeaderField:"Accept")
        if let value=bearer {
            guard value.range(of:"^[A-Za-z0-9_.~+/=-]{8,16384}$",options:.regularExpression) != nil,
                  [.deep,.responses,.catalog,.claude,.gemini].contains(endpoint) else { throw ProviderFailure.login }
            switch endpoint {
            case .claude:
                req.setValue(value,forHTTPHeaderField:"x-api-key")
                req.setValue("2023-06-01",forHTTPHeaderField:"anthropic-version")
            case .gemini:req.setValue(value,forHTTPHeaderField:"x-goog-api-key")
            default:req.setValue("Bearer "+value,forHTTPHeaderField:"Authorization")
            }
        }
        return req
    }
    static func send(_ endpoint:ProviderURL, _ bearer:String?,_ body:Data?,_ mime:String) throws -> Data {
        var req=try request(endpoint,bearer,body,mime)
        let receiver=BoundedTransfer()
        let options=URLSessionConfiguration.ephemeral
        options.urlCache=nil
        options.urlCredentialStorage=nil
        options.httpCookieStorage=nil
        options.httpShouldSetCookies=false
        options.requestCachePolicy = .reloadIgnoringLocalCacheData
        let (idle,seconds)=limits(endpoint)
        options.timeoutIntervalForRequest=Double(idle)
        if [.deep,.gemini,.claude].contains(endpoint) { req.timeoutInterval=Double(idle) }
        options.timeoutIntervalForResource=Double(seconds)
        let session=URLSession(configuration:options,delegate:receiver,delegateQueue:nil)
        defer { session.invalidateAndCancel() }
        session.dataTask(with:req).resume()
        guard receiver.finished.wait(timeout:.now()+Double(seconds+2)) == .success else {
            throw endpoint == .deep ? ProviderFailure.timeout : ProviderFailure.interrupted
        }
        if !receiver.complete {
            if receiver.offline && (endpoint == .responses || endpoint == .deep) {throw ProviderFailure.offline}
            throw endpoint == .deep && receiver.timedOut ? ProviderFailure.timeout : ProviderFailure.interrupted
        }
        guard receiver.status==200 else {
            let info=try? JSONSerialization.jsonObject(with:receiver.data) as? JSON
            if endpoint == .token && [400,401].contains(receiver.status) { throw ProviderFailure.login }
            throw ProviderFailure.status(receiver.status,info,deep:endpoint == .deep)
        }
        return receiver.data
    }
}

enum APIService:String,CaseIterable {
    case deepseek, openai, claude, gemini
    var title:String {
        switch self {
        case .deepseek:return "DeepSeek"
        case .openai:return "OpenAI"
        case .claude:return "Claude"
        case .gemini:return "Gemini"
        }
    }
    var models:[String] {
        switch self {
        case .deepseek:return ["deepseek-flash","deepseek-v4-pro"]
        case .openai:return ["gpt-5.4-mini"]
        case .claude:return ["claude-sonnet-4-6"]
        case .gemini:return ["gemini-3.1-flash-lite"]
        }
    }
    var endpoint:ProviderURL {
        switch self {
        case .deepseek:return .deep
        case .openai:return .responses
        case .claude:return .claude
        case .gemini:return .gemini
        }
    }
    var console:String {
        switch self {
        case .deepseek:return "https://platform.deepseek.com/api_keys"
        case .openai:return "https://platform.openai.com/api-keys"
        case .claude:return "https://platform.claude.com/settings/keys"
        case .gemini:return "https://aistudio.google.com/apikey"
        }
    }
    var keyPattern:String {
        switch self {
        case .deepseek:return "^sk-(?!ant-|proj-|svcacct-)[A-Za-z0-9_-]{16,240}$"
        case .openai:return "^sk-(?!ant-)[A-Za-z0-9_-]{16,500}$"
        case .claude:return "^sk-ant-api[A-Za-z0-9_-]{16,500}$"
        case .gemini:return "^(AIza|AQ[.])[A-Za-z0-9_.-]{16,500}$"
        }
    }
}

enum ProviderProtocol {
    static func object(_ data:Data) throws -> JSON {
        guard data.count<=2_097_152,let value=try? JSONSerialization.jsonObject(with:data) as? JSON else {
            throw ProviderFailure.invalid
        }
        return value
    }

    static let reasoning:Set<String>=["none","minimal","low","medium","high","xhigh","max"]

    static func levels(_ row:JSON) -> [String] {
        let raw=(row["supported_reasoning_levels"] ?? row["supported_reasoning_efforts"] ?? row["reasoning_efforts"]) as? [Any] ?? []
        var result=[String]()
        for item in raw {
            let named=(item as? JSON)?["effort"] as? String
            if let value=named ?? item as? String,reasoning.contains(value),!result.contains(value) {
                result.append(value)
            }
        }
        return result
    }

    static func models(_ data:Data) throws -> [[String:String]] {
        let object=try object(data)
        guard let rows=object["models"] as? [JSON] else { throw ProviderFailure.invalid }
        var seen=Set<String>()
        let list=rows.compactMap { row -> [String:String]? in
            guard row["visibility"] as? String=="list",let slug=row["slug"] as? String,
                  slug.range(of:"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$",options:.regularExpression) != nil,
                  seen.insert(slug).inserted else { return nil }
            return ["slug":slug,"name":String((row["display_name"] as? String ?? slug).prefix(90)),
                    "efforts":levels(row).joined(separator:",")]
        }
        if list.isEmpty { throw ProviderFailure.permission }
        return list
    }

    static func payload(_ job:JSON,deep:Bool) throws -> Data {
        guard let model=job["model"] as? String,let prompt=job["prompt"] as? String,
              let system=job["instructions"] as? String,let limit=job["maximum"] as? Int,
              !prompt.isEmpty,prompt.count<=24000,system.count<4096,(1...8192).contains(limit) else {
            throw ProviderFailure.invalid
        }
        let effort=job["effort"] as? String ?? (deep ? "off":"default")
        let user=["role":"user","content":prompt]
        var value:JSON=["model":model]
        let api=(job["provider"] as? String).flatMap(APIService.init(rawValue:))
        if let service=api {
            guard service.models.contains(model), (service == .deepseek || effort=="default") else { throw ProviderFailure.model }
        }
        if api == .claude {
            value["system"]=system
            value["messages"]=[user]
            value["max_tokens"]=limit
        } else if api == .gemini {
            value=["systemInstruction":["parts":[["text":system]]],
                   "contents":[["role":"user","parts":[["text":prompt]]] as JSON],
                   "generationConfig":["maxOutputTokens":limit,
                                       "responseMimeType":job["json"] as? Bool==true ? "application/json":"text/plain"] as JSON]
        } else if deep {
            guard APIService.deepseek.models.contains(model) else { throw ProviderFailure.model }
            value["messages"]=[["role":"system","content":system],user]
            value["max_tokens"]=limit
            guard ["default","off","low","high","max"].contains(effort) else { throw ProviderFailure.model }
            if effort != "default" {
                value["thinking"]=["type":effort=="off" ? "disabled":"enabled"]
                if effort != "off" { value["reasoning_effort"]=effort }
            }
            value["stream"]=false
            if job["json"] as? Bool==true { value["response_format"]=["type":"json_object"] }
        } else {
            if effort != "default" {
                guard reasoning.contains(effort) else { throw ProviderFailure.model }
                value["reasoning"]=["effort":effort]
            }
            if api == .openai { value["max_output_tokens"]=limit }
            value["input"]=[user]
            value["instructions"]=system
            value["store"]=false
            value["stream"]=true
        }
        return try JSONSerialization.data(withJSONObject:value,options:[.withoutEscapingSlashes])
    }

    static func count(_ raw:Any?)->Int? {
        guard let number=raw as? NSNumber,CFGetTypeID(number) != CFBooleanGetTypeID(),
              let n=Int(exactly:number.doubleValue),(0...100_000_000).contains(n) else { return nil }
        return n
    }
    static func response(_ text:String,usage:JSON,deep:Bool) throws -> JSON {
        guard let n=count(usage[deep ? "prompt_tokens":"input_tokens"]),
              let m=count(usage[deep ? "completion_tokens":"output_tokens"]) else { throw ProviderFailure.invalid }
        let cached=deep ? usage["prompt_cache_hit_tokens"]:(usage["input_tokens_details"] as? JSON)?["cached_tokens"]
        var stats=["input":n,"output":m]
        if let cached=cached {
            guard let hits=count(cached),hits<=n else { throw ProviderFailure.invalid }
            stats["hit"]=hits
        }
        guard !text.isEmpty,text.utf8.count<=48000 else { return ["error":"invalid","usage":stats] }
        return ["text":text,"usage":stats]
    }
    static func claudeResult(_ data:Data) throws -> JSON {
        let root=try object(data)
        guard root["type"] as? String=="message",root["role"] as? String=="assistant",
              let parts=root["content"] as? [JSON],let usage=root["usage"] as? JSON,
              let input=count(usage["input_tokens"]),
              let cached=count(usage["cache_read_input_tokens"] ?? 0),
              let created=count(usage["cache_creation_input_tokens"] ?? 0), created==0 else { throw ProviderFailure.invalid }
        var stats=usage
        stats["input_tokens"]=input+cached
        stats["input_tokens_details"]=["cached_tokens":cached]
        let done=root["stop_reason"] as? String=="end_turn" && parts.allSatisfy { $0["type"] as? String=="text" && $0["text"] is String }
        return try response(done ? parts.compactMap{$0["text"] as? String}.joined():"",usage:stats,deep:false)
    }
    static func geminiResult(_ data:Data) throws -> JSON {
        let root=try object(data)
        guard let meta=root["usageMetadata"] as? JSON,
              let input=count(meta["promptTokenCount"]),let total=count(meta["totalTokenCount"]),total>=input,
              let cached=count(meta["cachedContentTokenCount"] ?? 0) else { throw ProviderFailure.invalid }
        let usage:JSON=["input_tokens":input,"output_tokens":total-input,"input_tokens_details":["cached_tokens":cached]]
        guard let candidates=root["candidates"] as? [JSON],candidates.count==1,
              candidates[0]["finishReason"] as? String=="STOP",
              let message=candidates[0]["content"] as? JSON,message["role"] as? String=="model",
              let parts=message["parts"] as? [JSON],parts.allSatisfy({$0["text"] is String && $0["functionCall"]==nil}) else {
            return try response("",usage:usage,deep:false)
        }
        let answer=parts.filter{$0["thought"] as? Bool != true}.compactMap{$0["text"] as? String}.joined()
        return try response(answer,usage:usage,deep:false)
    }
    static func deepResult(_ data:Data) throws -> JSON {
        let root=try object(data)
        guard let choices=root["choices"] as? [JSON],let first=choices.first,
              let usage=root["usage"] as? JSON else { throw ProviderFailure.invalid }
        if first["finish_reason"] as? String=="length" {
            var partial=try response("",usage:usage,deep:true)
            partial["error"]="length"
            return partial
        }
        let content=(first["message"] as? JSON)?["content"] as? String ?? ""
        return try response(first["finish_reason"] as? String=="stop" ? content:"",usage:usage,deep:true)
    }
    static func openAIResult(_ data:Data) throws -> JSON {
        // The HTTP body is an SSE stream. Only commit completed output, never partial text or tool calls.
        guard data.count<=2_097_152,let stream=String(data:data,encoding:.utf8) else { throw ProviderFailure.invalid }
        var text=""
        var completed:JSON?
        for block in stream.replacingOccurrences(of:"\r\n",with:"\n").components(separatedBy:"\n\n") {
            let fields=block.components(separatedBy:"\n").filter{$0.hasPrefix("data:")}.map{String($0.dropFirst(5)).trimmingCharacters(in:.whitespaces)}
            let raw=fields.joined(separator:"\n")
            if raw.isEmpty || raw=="[DONE]" { continue }
            let event=try object(Data(raw.utf8))
            let value=event["response"] as? JSON
            switch event["type"] as? String {
            case "response.output_text.delta":
                if completed != nil { throw ProviderFailure.invalid }
                text += event["delta"] as? String ?? ""
            case "response.failed","error":throw ProviderFailure.status(0,value ?? event)
            case "response.incomplete":
                // A model limit or refusal is a completed provider operation, not a transport retry.
                if let usage=value?["usage"] as? JSON {return try response("",usage:usage,deep:false)}
                throw ProviderFailure.invalid
            case "response.completed":
                guard completed==nil,let final=value,final["status"] as? String=="completed" else {
                    throw ProviderFailure.invalid
                }
                completed=final
            default:break
            }
        }
        guard let final=completed else { throw ProviderFailure.interrupted }
        guard let usage=final["usage"] as? JSON else {throw ProviderFailure.invalid}
        if let items=final["output"] as? [JSON] {
            let message=items.filter{$0["type"] as? String=="message" && $0["role"] as? String=="assistant"}
            let contents=message.flatMap{$0["content"] as? [JSON] ?? []}
            let body=contents.filter{$0["type"] as? String=="output_text"}.compactMap{$0["text"] as? String}.joined()
            if !body.isEmpty { text=body }
            if contents.contains(where:{$0["type"] as? String=="refusal"}) { text="" }
        }
        return try response(text,usage:usage,deep:false)
    }
}

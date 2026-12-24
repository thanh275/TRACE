import Foundation

/// Only native code knows the bot token and the paired Telegram identity.
enum BotFailure:Error {
    case invalid,webhook,conflict,network,expired,permission,rate
    var text:String {
        switch self {
        case .webhook: return "Bot đang dùng webhook. Hãy dùng một bot riêng cho TRACE."
        case .conflict:return "Có chương trình khác đang nhận tin của bot. TRACE đã ngừng nhận."
        case .permission:return "Telegram từ chối. Kiểm tra token hoặc quyền trò chuyện."
        case .expired:return "Mã ghép đã hết hạn. Tạo mã mới trên Mac."
        case .network:return "Chưa kết nối được Telegram. Không tự gửi lại tin nhắn."
        case .rate:return "Telegram đang giới hạn tốc độ. Chờ trước khi kết nối lại."
        case .invalid:return "Không xác minh được thông tin bot Telegram."
        }
    }
}

struct BotSettings:Codable {
    let token:String
    let username:String
    let owner:Int64
    let approvedAt:Int
    let scope:String
    let link:String
    let alerts:Bool
    let ask:Bool
    let control:Bool
    let model:String
    var valid:Bool {
        BotAPI.validToken(token) && BotAPI.username(username) && owner>0 && approvedAt>0 &&
        scope.range(of:"^[0-9a-f]{64}$",options:.regularExpression) != nil &&
        link.range(of:"^[0-9a-f]{32}$",options:.regularExpression) != nil
    }
    var binding:JSON {
        ["op":"nativeTelegramLink","link":link,"scope":scope,"alerts":alerts,"ask":ask,"control":control,"model":model]
    }
    func save(_ store:SecretStore)throws {
        guard valid else { throw BotFailure.invalid }
        try store.put("telegram",JSONEncoder().encode(self))
    }
    static func load(_ store:SecretStore)throws->BotSettings {
        guard let data=try store.get("telegram"),let result=try? JSONDecoder().decode(BotSettings.self,from:data),
              result.valid else { throw BotFailure.invalid }
        return result
    }
}

struct BotPair {
    let token:String
    let username:String
    let code:String
    let issued:Int
    let scope:String
    func accepts(_ message:BotMessage,now:Int)->Bool {
        message.at>=issued && now>=issued && now-issued<300 &&
            message.text=="/start "+code
    }
}

struct BotMessage {
    let sequence:Int
    let sender:Int64
    let at:Int
    let text:String

    static func integer(_ value:Any?)->Int? {
        guard let n=value as? NSNumber,
              CFGetTypeID(n) != CFBooleanGetTypeID(),
              let v=Int(n.stringValue),v>0,v<9_007_199_254_740_992 else { return nil }
        return v
    }

    init?(_ update:JSON,now:Int) {
        guard let id=Self.integer(update["update_id"]),let msg=update["message"] as? JSON,
              update["edited_message"]==nil,msg["edit_date"]==nil,
              msg["sender_chat"]==nil,msg["forward_origin"]==nil,msg["forward_date"]==nil,
              msg["is_automatic_forward"]==nil,msg["via_bot"]==nil,msg["business_connection_id"]==nil,
              let chat=msg["chat"] as? JSON,chat["type"] as? String=="private",
              let from=msg["from"] as? JSON,from["is_bot"] as? Bool==false,
              let user=Self.integer(from["id"]),Self.integer(chat["id"])==user,
              let date=Self.integer(msg["date"]),(-2...35).contains(now-date),
              let content=msg["text"] as? String,!content.isEmpty,content.utf8.count<=6000 else { return nil }
        sequence=id
        at=date
        text=content
        sender=Int64(user)
    }

    func command(for settings:BotSettings)->JSON? {
        guard settings.owner==sender,settings.valid,at>settings.approvedAt else { return nil }
        return ["op":"nativeTelegramMessage","link":settings.link,"seq":sequence,"at":at,"text":text]
    }
}

struct BotAPI {
    enum Method:String {case getMe,getWebhookInfo,getUpdates,sendMessage}
    typealias Transfer=(URLRequest)throws->Data
    let send:Transfer
    init(_ transfer:@escaping Transfer=BoundedTransfer.bot) {send=transfer}

    static func validToken(_ token:String)->Bool {
        token.utf8.count<=120 && token.range(of:"\\A[0-9]{5,16}:[A-Za-z0-9_-]{25,90}\\z",options:.regularExpression) != nil
    }
    static func username(_ value:String)->Bool {
        value.range(of:"\\A[A-Za-z0-9_]{4,40}\\z",options:.regularExpression) != nil
    }

    private func call(_ method:Method,token:String,params:JSON=[:])throws->Any {
        guard Self.validToken(token),let url=URL(string:"https://api.telegram.org/bot"+token+"/"+method.rawValue),
              url.host=="api.telegram.org" else { throw BotFailure.invalid }
        var request=URLRequest(url:url)
        request.httpMethod="POST"
        request.setValue("application/json",forHTTPHeaderField:"Content-Type")
        request.httpBody=try JSONSerialization.data(withJSONObject:params)
        let response:Data
        do { response=try send(request) }
        catch let err as BotFailure {throw err}
        catch {throw BotFailure.network}
        guard response.count<=2_097_152,let result=(try? JSONSerialization.jsonObject(with:response)) as? JSON else {
            throw BotFailure.invalid
        }
        if result["ok"] as? Bool != true {
            switch result["error_code"] as? Int {
            case 409: throw BotFailure.conflict
            case 401,403,404: throw BotFailure.permission
            case 429: throw BotFailure.rate
            default: throw BotFailure.network
            }
        }
        guard let result=result["result"] else {throw BotFailure.invalid}
        return result
    }

    func verify(_ token:String)throws->String {
        guard let me=try call(.getMe,token:token) as? JSON,me["is_bot"] as? Bool==true,
              let name=me["username"] as? String,Self.username(name) else {throw BotFailure.invalid}
        guard let hook=try call(.getWebhookInfo,token:token) as? JSON,let url=hook["url"] as? String else {
            throw BotFailure.invalid
        }
        if !url.isEmpty { throw BotFailure.webhook }
        return name
    }

    func poll(_ token:String,offset:Int)throws->[JSON] {
        let body:JSON=["offset":offset,"limit":32,"timeout":15,"allowed_updates":["message"]]
        guard let rows=try call(.getUpdates,token:token,params:body) as? [JSON],rows.count<=32 else {
            throw BotFailure.invalid
        }
        return rows
    }

    func post(_ config:BotSettings,text:String)throws {
        guard config.valid,!text.isEmpty,text.utf16.count<=4096 else {throw BotFailure.invalid}
        let params:JSON=["chat_id":config.owner,"text":text,"protect_content":true,
                         "link_preview_options":["is_disabled":true]]
        guard let result=try call(.sendMessage,token:config.token,params:params) as? JSON,
              let chat=result["chat"] as? JSON,chat["type"] as? String=="private",
              (chat["id"] as? NSNumber)?.int64Value==config.owner else {throw BotFailure.invalid}
    }
}

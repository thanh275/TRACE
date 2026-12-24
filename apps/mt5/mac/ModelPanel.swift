import AppKit

/// UI commands carry opaque local account handles, never a key or OAuth response.
final class ModelPanel {
    weak var host:TraceHost?
    let accounts=Accounts()
    let work=DispatchQueue(label:"local.trace.mt5.ai",qos:.userInitiated)
    // Draft validation and read-only status must never queue behind a long inference.
    // Only work may write to the Keychain. WebKit and AppKit stay on the main queue.
    private let editor=DispatchQueue(label:"local.trace.mt5.model-editor",qos:.userInitiated)
    private let status=DispatchQueue(label:"local.trace.mt5.model-status",qos:.userInitiated)
    private var latestDraft=0
    private var lock=NSLock()
    private var loop:LoginLoopback?
    var busy=false
    var catalog=[[String:String]]()
    var displayed=""
    var selection:(name:String,provider:String,account:String,link:String,effort:String)?
    var pending:(name:String,provider:String,account:String,link:String,effort:String)?
    init(_ host:TraceHost){ self.host=host }

    private func fail(_ text:String) {
        host?.deliver(["cloudError":text])
    }

    private func alert(_ title:String,_ info:String,_ yes:String)->Bool {
        let a=NSAlert()
        a.messageText=title
        a.informativeText=info
        a.addButton(withTitle:"Hủy")
        a.addButton(withTitle:yes)
        return a.runModal() == .alertSecondButtonReturn
    }

    private func password(_ api:APIService)->String? {
        let a=NSAlert()
        a.messageText="Nhập khóa API \(api.title)"
        a.informativeText="TRACE lưu khóa trong Chuỗi khóa của máy Mac. Chỉ gửi tới \(URL(string:api.endpoint.rawValue)!.host!) sau khi anh chọn mô hình và xác nhận hạn mức. Lưu khóa chưa bắt đầu sử dụng."
        let field=NSSecureTextField(frame:NSRect(x:0,y:0,width:360,height:26))
        field.placeholderString="Khóa API \(api.title)"
        field.isAutomaticTextCompletionEnabled=false
        a.accessoryView=field
        a.addButton(withTitle:"Hủy")
        a.addButton(withTitle:"Lưu vào Chuỗi khóa")
        a.window.initialFirstResponder=field
        defer { field.stringValue="" }
        return a.runModal() == .alertSecondButtonReturn ? field.stringValue:nil
    }

    private func draft(_ obj:JSON) {
        guard let id=obj["id"] as? Int,let raw=obj["count"] as? String,let amount=obj["amount"] as? String,
              let provider=obj["provider"] as? String,provider=="chatgpt" || APIService(rawValue:provider) != nil,
              raw.utf8.count<=16,amount.utf8.count<=16 else { return }
        latestDraft=id
        editor.async { [weak self] in
            let count=Int(raw) ?? 0
            let value=Double(amount.replacingOccurrences(of:",",with:".")) ?? 0
            let text:String
            if !(1...10000).contains(count) {
                text="Nhập từ 1 đến 10.000 lượt cho cả năm khung."
            } else if provider != "chatgpt" && (!(0.01...10000.0).contains(value)
                        || amount.range(of:"^(?:[0-9]+(?:[.,][0-9]{1,2})?|[.,][0-9]{1,2})$",options:.regularExpression)==nil) {
                text="Nhập ngân sách theo USD, tối đa hai chữ số thập phân."
            } else {
                let price=provider != "chatgpt" ? " · "+String(format:"%.2f",value).replacingOccurrences(of:".",with:",")+" USD":""
                text="Bản nháp cho cả năm khung · \(count) lượt"+price+" mỗi ngày UTC."
            }
            DispatchQueue.main.async {
                guard let self=self,self.latestDraft==id else {return}
                self.host?.deliver(["draftHint":["id":id,"summary":text] as JSON])
            }
        }
    }

    private func load(readOnly:Bool=false,_ fn:@escaping ()throws->JSON) {
        if busy { return }
        busy=true
        host?.deliver(["cloudLoading":true])
        (readOnly ? status : work).async { [weak self] in
            guard let self=self else { return }
            do {
                var data=try fn()
                data["saved"]=try self.accounts.accounts()
                data["keys"]=try self.accounts.keyStatus()
                let result=data
                DispatchQueue.main.async {
                    self.busy=false
                    if let handle=result["handle"] as? String {
                        self.displayed=handle
                        self.catalog=result["models"] as? [[String:String]] ?? []
                    }
                    if result["welcome"] as? Bool==true && !UserDefaults.standard.bool(forKey:"trace.plan.welcomed") {
                        let info=NSAlert()
                        info.messageText="Đã kết nối gói ChatGPT"
                        info.informativeText="Khi anh chọn dùng ChatGPT, yêu cầu đủ điều kiện sẽ sử dụng hạn mức gói hoặc tín dụng ChatGPT. Anh có thể quản lý mức sử dụng trong cài đặt ChatGPT."
                        info.addButton(withTitle:"Đã hiểu")
                        info.runModal()
                        UserDefaults.standard.set(true,forKey:"trace.plan.welcomed")
                    }
                    if result["welcome"] as? Bool==true { self.host?.showMain() }
                    self.host?.deliver(["cloud":result])
                }
            } catch {
                let message=(error as? ProviderFailure)?.text ?? "Không đọc được cài đặt bảo mật. Kiểm tra Chuỗi khóa trên Mac."
                DispatchQueue.main.async { self.busy=false; self.fail(message) }
            }
        }
    }

    private func login(_ handle:String?)throws->JSON {
        let listener=try LoginLoopback()
        lock.lock()
        loop=listener
        lock.unlock()
        defer { lock.lock();loop=nil;lock.unlock() }
        let flow=try accounts.attempt(port:listener.port,handle:handle)
        let opened=DispatchQueue.main.sync { NSWorkspace.shared.open(flow.address) }
        guard opened else { throw ProviderFailure.unavailable }
        let result=try listener.receive(flow)
        let row=try accounts.finish(flow,exchange:result)
        var response:JSON=["handle":row.handle,"welcome":row.hasPlan]
        if row.hasPlan {
            do { response["models"]=try accounts.models(row.handle) }
            catch { response["note"]=(error as? ProviderFailure)?.text ?? "Chưa lấy được danh sách mô hình." }
        } else {
            response["note"]="Đã đăng nhập nhưng chưa cấp quyền sử dụng gói. Anh có thể đăng nhập lại để cho phép."
        }
        return response
    }

    func receive(_ obj:JSON) {
        if obj["action"] as? String=="draft" { draft(obj);return }
        #if TRACE_QA
        host?.deliver(["cloud":["saved":[JSON](),"hasDeep":false,"note":"Mẫu cách ly, không đọc Chuỗi khóa hay gọi dịch vụ."]])
        #else
        guard let action=obj["action"] as? String,let host=host else { return }
        let api=APIService(rawValue:obj["provider"] as? String ?? "")
        if action=="portal",let api=api {
            if let url=URL(string:api.console) { NSWorkspace.shared.open(url) }
            return
        }
        if action=="usage" {
            if let url=URL(string:"https://chatgpt.com/settings/usage") { NSWorkspace.shared.open(url) }
            return
        }
        if action=="cancelLogin" {
            lock.lock()
            loop?.cancel()
            lock.unlock()
            return
        }
        guard !busy,pending==nil else { fail("Đang xử lý yêu cầu trước.");return }
        let account=obj["account"] as? String ?? ""
        if action=="status" { load(readOnly:true) { [:] };return }
        if action=="login", let current=selection, current.provider != "ollama",
           (host.lastState["settings"] as? JSON)?["research"] as? Bool==true {
            fail("Hãy dừng nghiên cứu và chờ lượt AI hiện tại kết thúc trước khi đăng nhập thêm.")
            return
        }
        if action=="catalog" {
            load { ["handle":account,"models":try self.accounts.models(account)] }
            return
        }
        if action=="choose" { choose(obj);return }
        let isKey=action=="key" || action=="remove"
        if isKey && api==nil { fail("Chọn lại dịch vụ API.");return }
        if isKey && selection?.provider==api?.rawValue || (!isKey && !account.isEmpty && selection?.account==account) {
            let model=host.lastState["model"] as? JSON
            if model?["ready"] as? Bool==true || model?["reconnecting"] as? Bool==true || host.lastState["ai_busy"] as? Bool==true {
                fail("Hãy chuyển về Ollama trước khi thay khóa hoặc đăng xuất tài khoản đang dùng.")
                return
            }
        }
        switch action {
        case "key":
            if let api=api,let secret=password(api) {
                load { try self.accounts.saveKey(api,secret); return ["note":"Đã lưu khóa trong Chuỗi khóa. Chọn mô hình để sử dụng."] }
            }
        case "remove":
            if let api=api,alert("Xóa khóa \(api.title) trên Mac?","Thao tác chỉ gỡ khóa khỏi TRACE trên máy này.","Xóa khóa") {
                load { try self.accounts.saveKey(api,nil); return ["note":"Đã xóa khóa \(api.title) trên máy."] }
            }
        case "login":
            load { try self.login(account.isEmpty ? nil:account) }
        case "logout":
            if alert("Đăng xuất ChatGPT?","Đăng xuất khỏi phiên TRACE đã chọn trên Mac.","Đăng xuất") {
                load {
                    let done=try self.accounts.signOut(account)
                    return ["handle":"","note":done ? "Đã đăng xuất.":"Đã xóa phiên cục bộ. Chưa xác nhận thu hồi từ xa. Hãy kiểm tra trong cài đặt ChatGPT."]
                }
            }
        default:return
        }
        #endif
    }

    private func choose(_ obj:JSON) {
        guard let host=host,let provider=obj["provider"] as? String,let model=obj["model"] as? String,
              let epoch=host.lastState["market_epoch"] as? Int,epoch==obj["market_epoch"] as? Int else {
            fail("Hãy kiểm tra lại tài khoản và mô hình.");return
        }
        let api=APIService(rawValue:provider)
        let service=api.map { $0.title+" API" } ?? "ChatGPT"
        let account=provider=="chatgpt" ? obj["account"] as? String ?? "" : ""
        let limit=obj["calls"] as? Int ?? 0
        let budget=(obj["budget"] as? NSNumber)?.doubleValue ?? 0
        let effort=obj["effort"] as? String ?? "default"
        let reconnect=provider=="ollama" || obj["reconnect"] as? Bool==true
        let supported:[String]
        if provider=="ollama" {
            guard let models=host.lastState["local_models"] as? [JSON],
                  let selected=models.first(where:{$0["name"] as? String==model}),
                  let levels=selected["efforts"] as? [String] else {
                fail("Hãy làm mới danh sách mô hình trên Mac.");return
            }
            supported=levels
        } else if provider=="chatgpt" {
            let list=catalog.first(where:{$0["slug"]==model})?["efforts"] ?? ""
            supported=list.split(separator:",").map(String.init)
        } else {
            supported=(host.lastState["efforts"] as? JSON)?[provider] as? [String] ?? []
        }
        guard effort=="default" || supported.contains(effort) else {
            fail("Mức suy luận đã thay đổi. Chọn lại theo danh sách của mô hình.");return
        }
        if provider != "ollama" {
            guard (1...10000).contains(limit) else { fail("Nhập số lượt tối đa mỗi ngày từ 1 đến 10.000.");return }
            if let api=api {
                guard api.models.contains(model),budget>=0.01,budget<=10000,
                      abs(budget*100-(budget*100).rounded())<0.000001 else {
                    fail("Nhập ngân sách API mỗi ngày theo USD, tối đa hai chữ số thập phân.");return
                }
            } else if provider != "chatgpt" || account.isEmpty || account != displayed || !catalog.contains(where:{$0["slug"]==model}) {
                fail("Chọn tài khoản và mô hình được hỗ trợ.");return
            }
            let price=api != nil ? String(format:"Ngân sách ước tính %.2f USD mỗi ngày. Hóa đơn do nhà cung cấp API xác định.",budget) :
                "Dùng hạn mức của gói hoặc tín dụng ChatGPT. Quản lý mức sử dụng trong cài đặt ChatGPT."
            let recovery=reconnect ? "Tự nối lại và gửi lại phân tích khi mất mạng. Mỗi lần gửi có thể tính phí riêng, kể cả lượt trước chưa nhận được kết quả. Mọi lượt dùng chung hạn mức." : "Không tự gửi lại yêu cầu nếu kết nối bị ngắt."
            let privacy=api == .gemini ? " Google có thể dùng dữ liệu của gói miễn phí để cải thiện sản phẩm. Kiểm tra điều khoản trước khi gửi." : ""
            let summary="\(privacy) Mức suy luận · \(effort). Tối đa \(limit) lần gọi mỗi ngày UTC cho cả năm khung. \(price)\n\(recovery)\n\nKhi AI đang CHẠY, TRACE có thể gọi dịch vụ kể cả khi đóng cửa sổ. Chỉ gửi câu hỏi, ghi chú đã cho phép dùng riêng với dịch vụ này, chủ đề nghiên cứu, thống kê mẫu học, mã thử và các tỷ lệ ẩn danh của tín hiệu và kết quả Demo để phân tích từng lệnh. Không gửi sổ lệnh, tài khoản MT5, lịch sử trò chuyện hay giá thô. Hãy bỏ thông tin riêng khỏi câu hỏi và chủ đề.\n\nKhông tự cấp quyền giao dịch. Lần mở ứng dụng tiếp theo cần xác nhận lại dịch vụ."
            guard alert("Dùng \(service) · \(model)?",summary,"Xác nhận sử dụng") else { return }
        }
        let link=UUID().uuidString.lowercased().replacingOccurrences(of:"-",with:"")
        let settings:JSON=["provider":provider,"model":model,"calls":limit,"budget":budget,"effort":effort,"reconnect":reconnect]
        pending=(model,provider,account,link,effort)
        host.send(["op":"nativeChoice","link":link,"choice":settings,"market_epoch":epoch])
    }

    func acknowledge(_ packet:JSON) {
        if let p=pending,let tag=packet["choiceReply"] as? String,tag==p.link {
            if packet["selectedModel"] as? String==p.name { selection=p }
            pending=nil
        }
    }

    func execute(_ job:JSON) {
        guard let id=job["id"] as? String else { return }
        guard let setup=selection,job["link"] as? String==setup.link,
              job["model"] as? String==setup.name,job["provider"] as? String==setup.provider,
              job["effort"] as? String==setup.effort else {
            host?.send(["op":"nativeResult","id":id,"reply":["error":"login","unsent":true] as JSON])
            return
        }
        let submitted=ProcessInfo.processInfo.systemUptime
        work.async { [weak self] in
            guard let self=self else { return }
            let allowed=DispatchQueue.main.sync {
                ProcessInfo.processInfo.systemUptime-submitted<5 && self.selection?.link==setup.link && (self.host?.lastState["settings"] as? JSON)?["research"] as? Bool==true
            }
            let reply:JSON=allowed ? self.accounts.infer(job,handle:setup.account):["error":"cancelled","unsent":true]
            DispatchQueue.main.async {
                self.host?.send(["op":"nativeResult","id":id,"reply":reply])
            }
        }
    }
}

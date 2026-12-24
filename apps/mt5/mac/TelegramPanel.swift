import AppKit
import Foundation

/// Main-thread UI and binding state. Transfers and Keychain operations run off the trading loop.
final class TelegramPanel {
    weak var host:TraceHost?
    private let api=BotAPI()
    private let store:SecretStore=LocalKeychain()
    private let work=DispatchQueue(label:"local.trace.mt5.telegram.receive",qos:.utility)
    private let output=DispatchQueue(label:"local.trace.mt5.telegram.output",qos:.utility)
    private let flag="TRACE.Telegram.authorized"
    private var generation=0
    private var scope="",model=""
    private var loaded=false
    private var busy=false
    private var running=false
    private var pairing:BotPair?
    private var settings:BotSettings?
    private var offset=0
    private var lastPoll=0
    private var checking=false
    private var failures=0
    private var queued=0
    private var lastSend=Date.distantPast
    private var note="Chưa kết nối. Bot chỉ nhận lệnh từ một cuộc trò chuyện riêng."
    private var clock:Int { Int(Date().timeIntervalSince1970) }
    private var linked:Bool {settings != nil && settings?.scope==scope}
    init(_ host:TraceHost){self.host=host}

    var view:JSON {
        var item:JSON=["paired":settings != nil,"active":running && linked && failures==0,
                       "busy":busy,"note":note,"scopeMismatch":settings != nil && !linked,
                       "control":settings?.control==true,"alerts":settings?.alerts==true,
                       "ask":settings?.ask==true && settings?.model==model,
                       "bot":settings?.username ?? pairing?.username ?? ""]
        if let p=pairing {
            item["pair"]="/start "+p.code
            item["expires"]=p.issued+300
        }
        return item
    }

    private func tell(_ text:String) {
        note=text
        host?.deliver(["telegram":view])
    }

    private func invalidate() {
        generation+=1
        running=false
        checking=false
        failures=0
        pairing=nil
        host?.send(["op":"nativeTelegramLink","link":""])
    }

    func stop() {
        invalidate()
        settings=nil
    }

    func update(_ data:JSON) {
        let source=data["scope"] as? String ?? ""
        model=data["model"] as? String ?? ""
        if source != scope {
            scope=source
            invalidate()
            busy=false
            if let current=settings {
                if current.scope==source { start(current) }
                else { tell("Nguồn MT5 đã thay đổi. Đã ngắt nhận và gửi tin.") }
            }
        }
        if let pair=pairing,clock-pair.issued>=300 {
            invalidate()
            busy=false
            tell(BotFailure.expired.text)
        }
        #if !TRACE_QA
        if !loaded && !scope.isEmpty {
            loaded=true
            if UserDefaults.standard.bool(forKey:flag) { restore() }
        }
        #endif
    }

    private func restore() {
        busy=true
        let version=generation
        work.async {
            let item=try? BotSettings.load(self.store)
            DispatchQueue.main.async {
                guard self.generation==version else {return}
                self.busy=false
                guard let item=item else { self.tell("Chưa đọc được cấu hình Telegram trong Chuỗi khóa.");return }
                self.settings=item
                if self.linked { self.start(item) }
                else { self.tell("Bot chỉ dùng với tài khoản MT5 đã ghép. Liên kết đang tắt.") }
            }
        }
    }

    private func confirm(_ title:String,_ detail:String,_ accept:String)->Bool {
        let alert=NSAlert()
        alert.messageText=title
        alert.informativeText=detail
        alert.addButton(withTitle:"Hủy")
        alert.addButton(withTitle:accept)
        return alert.runModal() == .alertSecondButtonReturn
    }

    private func enterToken()->String? {
        let dialog=NSAlert()
        dialog.messageText="Ghép bot Telegram riêng"
        dialog.informativeText="Dán token do @BotFather cấp. TRACE kiểm tra tại api.telegram.org và nhận tin bằng getUpdates. Dùng bot riêng, không có webhook hay ứng dụng khác đang đọc. Mã chỉ lưu vào Chuỗi khóa sau khi anh duyệt người ghép."
        let field=NSSecureTextField(frame:NSRect(x:0,y:0,width:376,height:28))
        field.placeholderString="Bot token"
        dialog.accessoryView=field
        dialog.window.initialFirstResponder=field
        dialog.addButton(withTitle:"Hủy")
        dialog.addButton(withTitle:"Kiểm tra và ghép")
        defer { field.stringValue="" }
        guard dialog.runModal() == .alertSecondButtonReturn else {return nil}
        return field.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
    }

    private func pair() {
        guard !scope.isEmpty,host?.online==true else { tell("Chờ MT5 Exness Demo kết nối.");return }
        let expected=scope
        guard let token=enterToken(),scope==expected else {return}
        guard BotAPI.validToken(token) else {tell(BotFailure.invalid.text);return}
        invalidate()
        let version=generation
        busy=true
        tell("Đang xác minh bot với Telegram…")
        work.async {
            do {
                let name=try self.api.verify(token)
                DispatchQueue.main.async {
                    guard self.generation==version else {return}
                    self.busy=false
                    let code=String(UUID().uuidString.replacingOccurrences(of:"-",with:"").prefix(20)).lowercased()
                    self.pairing=BotPair(token:token,username:name,code:code,issued:self.clock,scope:self.scope)
                    self.offset=0
                    self.lastPoll=0
                    self.tell("Gửi lệnh ghép bên dưới trong chat riêng với @"+name+" rồi xác nhận trên Mac. Mã hết hạn sau 5 phút.")
                    self.poll()
                }
            } catch { self.failed(error,version:version) }
        }
    }

    private func choose(_ token:String,_ name:String,_ owner:Int64,previous:BotSettings?=nil) {
        let dialog=NSAlert()
        let version=generation
        let originalModel=model
        let source=scope
        let label=(host?.lastState["service"] as? JSON)?["model"] as? String ?? "AI hiện tại"
        dialog.messageText="Xác nhận chủ bot @"+name
        dialog.informativeText="Chỉ duyệt nếu đây là Telegram ID của anh và anh vừa yêu cầu. ID \(owner).\n\nBot có thể xem /status. Thông báo và quyền lệnh cho phép xem tình trạng vị thế. /ask dùng \(label), có thể tính phí theo hạn mức đã duyệt. Không thể cấp quyền phiên Demo qua Telegram. Tin nhắn đi qua Telegram."
        let list=NSStackView()
        list.orientation = .vertical
        list.alignment = .leading
        list.spacing=8
        func toggle(_ title:String,_ on:Bool)->NSButton {
            let b=NSButton(checkboxWithTitle:title,target:nil,action:nil)
            b.state=on ? .on:.off
            list.addArrangedSubview(b)
            return b
        }
        let alerts=toggle("Đề xuất, khóa và tình trạng vị thế",previous?.alerts ?? true)
        let ask=toggle("Hỏi AI đã chọn trên Mac",previous?.ask==true && previous?.model==model)
        let control=toggle("Điều khiển phiên Demo đã duyệt",previous?.control ?? false)
        list.frame=NSRect(x:0,y:0,width:360,height:95)
        dialog.accessoryView=list
        dialog.addButton(withTitle:"Hủy")
        dialog.addButton(withTitle:"Xác nhận đúng người")
        if dialog.runModal() != .alertSecondButtonReturn {
            if previous==nil && generation==version {invalidate();tell("Đã hủy ghép bot.")}
            return
        }
        guard generation==version,source==scope,model==originalModel,
              previous != nil || (pairing != nil && clock-(pairing?.issued ?? 0)<300) else {
            if generation==version && previous==nil {invalidate()}
            tell("Phiên đã thay đổi. Vui lòng kiểm tra lại.");return
        }
        let link=previous?.link ?? UUID().uuidString.replacingOccurrences(of:"-",with:"").lowercased()
        let item=BotSettings(token:token,username:name,owner:owner,approvedAt:clock,scope:scope,link:link,
                             alerts:alerts.state == .on,ask:ask.state == .on,control:control.state == .on,model:originalModel)
        invalidate()
        busy=true
        let saving=generation
        tell("Đang lưu quyền trong Chuỗi khóa…")
        work.async {
            do {
                try item.save(self.store)
                UserDefaults.standard.set(true,forKey:self.flag)
                DispatchQueue.main.async {
                    guard self.generation==saving else {return}
                    self.settings=item
                    self.start(item)
                }
            } catch { self.failed(error,version:saving) }
        }
    }

    private func start(_ item:BotSettings) {
        invalidate()
        busy=true
        let version=generation
        tell("Đang kiểm tra liên kết Telegram…")
        work.async {
            do {
                guard try self.api.verify(item.token)==item.username else { throw BotFailure.invalid }
                DispatchQueue.main.async {
                    guard self.generation==version,self.linked else {return}
                    self.busy=false
                    self.running=true
                    self.offset=0
                    self.lastPoll=0
                    self.host?.send(item.binding)
                    self.tell("Đã ghép @"+item.username+" · chỉ nhận chat riêng đã duyệt.")
                    self.poll()
                }
            } catch { self.failed(error,version:version) }
        }
    }

    private func failed(_ error:Error,version:Int) {
        let issue=(error as? BotFailure) ?? .invalid
        DispatchQueue.main.async {
            guard self.generation==version else {return}
            self.invalidate()
            self.busy=false
            self.tell(issue.text)
        }
    }

    private func poll() {
        guard !checking,let token=pairing?.token ?? (running && linked ? settings?.token:nil) else {return}
        if let pair=pairing,clock-pair.issued>=300 { invalidate();tell(BotFailure.expired.text);return }
        if clock-lastPoll>6*86400 {offset=0}
        let version=generation
        let marker=offset
        checking=true
        work.async {
            let result=Result{try self.api.poll(token,offset:marker)}
            DispatchQueue.main.async {
                guard version==self.generation else {return}
                self.checking=false
                switch result {
                case .success(let rows):
                    let resumed=self.failures>0 && self.running
                    self.failures=0
                    if resumed {self.tell("Đã kết nối lại Telegram.")}
                    for update in rows {
                        guard let seq=BotMessage.integer(update["update_id"]),seq>=self.offset else {continue}
                        self.offset=seq+1
                        self.lastPoll=self.clock
                        guard let msg=BotMessage(update,now:self.clock) else {continue}
                        if let pair=self.pairing {
                            if pair.accepts(msg,now:self.clock) {
                                self.choose(pair.token,pair.username,msg.sender)
                                return
                            }
                        } else if let item=self.settings,self.running,self.linked,let cmd=msg.command(for:item) {
                            self.host?.send(cmd)
                        }
                    }
                    self.poll()
                case .failure(let error):
                    let failure=(error as? BotFailure) ?? .network
                    guard failure == .network || failure == .rate else { self.failed(failure,version:version);return }
                    self.failures+=1
                    self.tell("Telegram tạm gián đoạn. Đang thử lại kết nối nhận tin.")
                    let wait=failure == .rate ? 60 : min(60,1<<min(6,self.failures))
                    DispatchQueue.main.asyncAfter(deadline:.now()+Double(wait)) {
                        if self.generation==version { self.poll() }
                    }
                }
            }
        }
    }

    func outgoing(_ data:JSON) {
        guard let item=settings,linked,running,item.link==data["link"] as? String,
              let text=data["text"] as? String,let at=data["at"] as? Int,queued<18 else {return}
        let version=generation
        queued+=1
        output.async {
            let pause=self.lastSend.timeIntervalSinceNow+1.1
            if pause>0 {Thread.sleep(forTimeInterval:pause)}
            let allowed=DispatchQueue.main.sync {
                self.generation==version && self.running && self.linked && (-2...44).contains(self.clock-at)
            }
            defer {DispatchQueue.main.async { self.queued-=1 }}
            guard allowed else {return}
            self.lastSend=Date()
            do {try self.api.post(item,text:text)}
            catch {
                DispatchQueue.main.async {
                    if self.generation==version { self.tell("Chưa xác nhận được tin gửi đi. Không tự gửi lại. Kiểm tra trực tiếp trong TRACE.") }
                }
            }
        }
    }

    func receive(_ request:JSON) {
        #if TRACE_QA
        tell("Mẫu cách ly. Không đọc token hay kết nối Telegram.")
        #else
        guard let action=request["action"] as? String,!busy else { return }
        switch action {
        case "pair":
            if settings==nil && pairing==nil {pair()}
        case "cancel":
            if pairing != nil {invalidate();tell("Đã hủy mã ghép.")}
        case "retry":
            if let item=settings,linked {start(item)}
        case "rights":
            if let item=settings,linked {choose(item.token,item.username,item.owner,previous:item)}
        case "remove":
            guard confirm("Ngắt Telegram và xóa token trên Mac?","Để thu hồi token ở Telegram, dùng @BotFather. Nếu đang bật xác nhận từng tín hiệu, TRACE tiếp tục chặn mở tự động.","Ngắt và xóa") else {return}
            invalidate()
            settings=nil
            UserDefaults.standard.set(false,forKey:flag)
            busy=true
            tell("Đã ngắt Telegram. Đang xóa trong Chuỗi khóa…")
            work.async {
                let removed=(try? self.store.put("telegram",nil)) != nil
                DispatchQueue.main.async {
                    self.busy=false
                    self.tell(removed ? "Đã ngắt Telegram và xóa token trên Mac.":"Đã ngắt Telegram. Chưa xóa được token khỏi Chuỗi khóa.")
                }
            }
        default:break
        }
        #endif
    }
}

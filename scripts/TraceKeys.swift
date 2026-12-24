import Foundation
import Security
import CryptoKit
import Darwin

// CLI input stays offline. Network tests are available only via explicit buttons in Vault. No key material in arguments, files, logs, or stdout.
enum Problem: Error { case cancelled, invalid, access(OSStatus), verify }
enum Venue: String, CaseIterable {
    case exness = "Exness-Demo", binance = "Binance-ReadOnly"
    var service: String { "local.trace.market." + rawValue }
    func profile(_ slot:Int)->[String:Any]{
        precondition((1...99).contains(slot))
        var q=query
        if slot>1 {q[kSecAttrAccount as String]="TRACE-API-"+String(slot)}
        return q
    }
    var query: [String:Any] {
        [kSecClass as String:kSecClassGenericPassword, kSecAttrService as String:service,
         kSecAttrAccount as String:"TRACE", kSecAttrSynchronizable as String:false]
    }
}
func inputValue(_ text:String) -> String {
    let padding=CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn:"\u{feff}\u{200b}"))
    return text.trimmingCharacters(in:padding)
}
func binanceError(_ api:String,_ secret:String) -> String? {
    for (field,text) in [("API key",api),("Secret key",secret)] {
        if text.isEmpty {return "Còn thiếu "+field+"."}
        if text.contains("*") || text.contains("•") || text.contains("…") {return field+" đang bị che. Cần chuỗi đầy đủ do Binance cấp."}
        if text.contains("-----BEGIN") {return field+" là tệp PEM. Không nhập khóa bất đối xứng vào ô HMAC."}
        if text.rangeOfCharacter(from:.whitespacesAndNewlines) != nil {return field+" có khoảng trắng hoặc xuống dòng. Chỉ dán giá trị của một ô."}
        if text.count<32 {return field+" quá ngắn. Kiểm tra lại phần đã sao chép, không dùng mã OTP."}
        if text.count>256 {return field+" quá dài. Không dán cả tệp hoặc cả hai giá trị cùng lúc."}
        if text.range(of:"^[A-Za-z0-9_+/=-]+$",options:.regularExpression)==nil {return field+" chứa ký tự lạ. Không dán nhãn, dấu nháy hoặc tên khóa."}
    }
    return api==secret ? "Hai ô trùng nhau. Ô thứ hai cần Secret key." : nil
}
struct Credentials: Codable {
    let account: String?
    let api: String
    let secret: String
    func validate(_ venue: Venue) throws {
        func matches(_ s:String,_ re:String)->Bool {s.range(of:re,options:.regularExpression) != nil}
        switch venue {
        case .exness:
            guard let account, matches(account,"^[1-9][0-9]{0,19}$"),UInt64(account) != nil,
                  matches(api,"^exnsk-[A-Za-z0-9_-]{8,256}$"), matches(secret,"^[a-fA-F0-9]{128}$") else {throw Problem.invalid}
            var bytes=Data()
            var i=secret.startIndex
            while i<secret.endIndex {
                let j=secret.index(i,offsetBy:2)
                guard let byte=UInt8(secret[i..<j],radix:16) else {throw Problem.invalid}
                bytes.append(byte); i=j
            }
            let key=try Curve25519.Signing.PrivateKey(rawRepresentation:bytes.prefix(32))
            guard key.publicKey.rawRepresentation==bytes.suffix(32) else {throw Problem.invalid}
        case .binance:
            guard binanceError(api,secret)==nil else {throw Problem.invalid}
        }
    }
}
func readPrivate(_ prompt:String) throws -> String {
    var buf=[CChar](repeating:0,count:512)
    defer {buf.withUnsafeMutableBytes{_ = memset_s($0.baseAddress!, $0.count, 0, $0.count)}}
    guard readpassphrase(prompt+" ", &buf,buf.count,RPP_REQUIRE_TTY) != nil else {throw Problem.cancelled}
    return inputValue(String(cString:buf))
}
func setup(_ v:Venue,folder:URL) throws {
    let q=v.query
    let existing=SecItemCopyMatching(q as CFDictionary,nil)
    guard existing==errSecSuccess || existing==errSecItemNotFound else {throw Problem.access(existing)}
    let verb=existing==errSecSuccess ? "đã có khóa. Để thay khóa cũ, gõ" : "gõ"
    let choice=v == .exness ? "DEMO" : "READ"
    print(v == .exness ? "\n1/2 · Exness Pro thử nghiệm · Chỉ xem" : "\n2/2 · Binance HMAC · Chỉ đọc. Dữ liệu công khai không cần khóa.")
    guard try readPrivate("Nếu đúng quyền trên, \(verb) \(choice) rồi nhấn Return. Return trống để bỏ qua.")==choice else {print("Đã bỏ qua.");return}
    let account=v == .exness ? try readPrivate("Số tài khoản demo Exness (bỏ dấu #)") : nil
    let api=try readPrivate(v == .exness ? "API key Exness (exnsk-…)" : "API key Binance")
    let secret=try readPrivate(v == .exness ? "Private key Exness (128 ký tự hex)" : "Secret key Binance (HMAC)")
    let credentials=Credentials(account:account,api:api,secret:secret)
    if v == .binance,let problem=binanceError(api,secret) {print(problem);return}
    try credentials.validate(v)
    try save(v,credentials,replace:existing==errSecSuccess)
    print("TRACE_\(v.rawValue)=KEYCHAIN_OK · Đã lưu và đối chiếu tại máy.")
    try writeReference(v,folder:folder)
}
func save(_ v:Venue,_ credentials:Credentials,replace:Bool,slot:Int=1) throws {
    let q=v.profile(slot)
    let data=try JSONEncoder().encode(credentials)
    let change=[kSecValueData as String:data] as [String:Any]
    let code:OSStatus
    if replace {code=SecItemUpdate(q as CFDictionary,change as CFDictionary)}
    else {
        var item=q
        item[kSecAttrLabel as String]="TRACE · "+v.rawValue+" · API "+String(slot)
        item[kSecValueData as String]=data
        item[kSecAttrAccessible as String]=kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        code=SecItemAdd(item as CFDictionary,nil)
    }
    guard code==errSecSuccess else {throw Problem.access(code)}
    var check=q
    check[kSecReturnData as String]=true
    var result:CFTypeRef?
    guard SecItemCopyMatching(check as CFDictionary,&result)==errSecSuccess,result as? Data==data else {throw Problem.verify}
}
func writeReference(_ v:Venue,folder:URL) throws {
    let ref=["service":v.service,"account":"TRACE","storage":"macOS Keychain","scopeRequested":"read-only"]
    try JSONEncoder().encode(ref).write(to:folder.appendingPathComponent(v.rawValue+".json"),options:.atomic)
}
func test() throws {
    let key=Curve25519.Signing.PrivateKey()
    let hex=(key.rawRepresentation+key.publicKey.rawRepresentation).map{String(format:"%02x",$0)}.joined()
    try Credentials(account:"1234",api:"exnsk-synthetic",secret:hex).validate(.exness)
    try Credentials(account:nil,api:String(repeating:"A",count:64),secret:String(repeating:"B",count:64)).validate(.binance)
    for v in Venue.allCases {
        guard v.profile(1)[kSecAttrAccount as String] as? String=="TRACE",
              v.profile(2)[kSecAttrAccount as String] as? String=="TRACE-API-2",
              v.profile(99)[kSecAttrService as String] as? String==v.service else {throw Problem.verify}
        do {try Credentials(account:nil,api:"invalid",secret:"invalid").validate(v); throw Problem.verify}
        catch Problem.invalid {}
    }
    guard binanceError("abc",String(repeating:"Z",count:64))?.contains("API key")==true,
          binanceError(String(repeating:"Z",count:64),"*****")?.contains("Secret key")==true,
          inputValue(" \u{feff}abc\u{200b} ")=="abc" else {throw Problem.verify}
    print("OK · Dữ liệu giả, không ghi Keychain.")
}
#if !KEY_STATUS
if CommandLine.arguments==[CommandLine.arguments[0],"--test"] {try test();exit(0)}
guard CommandLine.arguments.count==1,isatty(0)==1,isatty(1)==1 else{exit(2)}
let folder=URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
print("TRACE · Lưu khóa vào Keychain trên Mac. Tất cả ô nhập đều ẩn, kể cả DEMO và READ.")
print("Dán từng dòng và nhấn Return. Ctrl+C để dừng. Không gọi sàn, không đặt lệnh.")
for venue in Venue.allCases {
    do {try setup(venue,folder:folder)}
    catch Problem.cancelled {exit(1)}
    catch Problem.access(let code) {print("Lỗi Keychain \(code). Chưa xác nhận lưu.")}
    catch Problem.verify {print("Chưa xác nhận đọc lại được mục Keychain.")}
    catch Problem.invalid {print("Sai định dạng hoặc cặp khóa. Chưa ghi thay đổi.")}
    catch {print("Kiểm tra cấu hình cục bộ trước khi thử lại.")}
}
print("Hoàn tất. Chỉ tệp tham chiếu nằm trong runtime/credentials. Không gửi khóa qua chat.")

#else
import AppKit
// Opening the window only inspects item attributes.
func status(_ v:Venue)->OSStatus {
    var query=v.query
    query[kSecReturnAttributes as String]=true
    var result:CFTypeRef?
    return SecItemCopyMatching(query as CFDictionary,&result)
}
// Enumerate metadata only. Never pass an API ID, secret or broker login to the web view.
func slots(_ venue:Venue)throws->[Int] {
    var q=venue.query
    q.removeValue(forKey:kSecAttrAccount as String)
    q[kSecReturnAttributes as String]=true
    q[kSecMatchLimit as String]=kSecMatchLimitAll
    var result:CFTypeRef?
    let code=SecItemCopyMatching(q as CFDictionary,&result)
    if code==errSecItemNotFound{return []}
    guard code==errSecSuccess,let items=result as? [[String:Any]] else {throw Problem.access(code)}
    let accounts=Set(items.compactMap{$0[kSecAttrAccount as String] as? String})
    return (1...99).filter{accounts.contains($0==1 ? "TRACE":"TRACE-API-"+String($0))}
}
func answer(_ object:[String:Any]){
    if let data=try? JSONSerialization.data(withJSONObject:object){try? FileHandle.standardOutput.write(contentsOf:data)}
}
umask(0o077)
final class VaultController: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let window=NSWindow(contentRect:NSRect(x:0,y:0,width:550,height:616),styleMask:[.titled,.closable,.miniaturizable],backing:.buffered,defer:false)
    let folder=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Desktop/TRACE/runtime/credentials")
    let api=NSSecureTextField(),secret=NSSecureTextField(),number=NSSecureTextField()
    let accountLabel=NSTextField(labelWithString:"Tài khoản demo Exness")
    let summary=NSTextField(wrappingLabelWithString:"")
    let result=NSTextField(wrappingLabelWithString:"")
    let saveButton=NSButton(title:"Lưu vào Keychain",target:nil,action:nil)
    let title=NSTextField(labelWithString:"")
    let quotes=NSButton(title:"Thử giá XAUUSD",target:nil,action:nil)
    let checks=[NSButton(title:"Kiểm tra Binance",target:nil,action:nil),NSButton(title:"Thử 5 nến Exness",target:nil,action:nil)]
    let summaries=[NSTextField(wrappingLabelWithString:""),NSTextField(wrappingLabelWithString:"")]
    let venues:[Venue]=[.binance,.exness]
    var selected:Venue?
    var addition:(Venue,Int)?
    var added=false
    func applicationDidFinishLaunching(_ notification:Notification) {
        let main=NSMenu()
        let top=NSMenuItem()
        main.addItem(top)
        let menu=NSMenu(title:"TRACE")
        menu.addItem(withTitle:"Thoát",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        top.submenu=menu
        let edit=NSMenuItem()
        main.addItem(edit)
        let editing=NSMenu(title:"Sửa")
        editing.addItem(withTitle:"Dán",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
        editing.addItem(withTitle:"Chọn tất cả",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
        edit.submenu=editing
        NSApp.mainMenu=main
        window.title="TRACE · Khóa và kết nối"
        window.delegate=self
        window.isReleasedWhenClosed=false
        func put(_ v:NSView,_ x:Int,_ y:Int,_ width:Int,_ height:Int) {
            v.frame=NSRect(x:x,y:y,width:width,height:height)
            window.contentView?.addSubview(v)
        }
        title.font = .boldSystemFont(ofSize:20)
        put(title,24,560,500,32)
        let subtitle=NSTextField(wrappingLabelWithString:"Binance chỉ kiểm tra quyền. Exness thử tài khoản demo và 5 phút XAUUSD. Chỉ thử khi tài khoản được phép và miễn phí. Không đặt lệnh.")
        subtitle.textColor = .secondaryLabelColor
        put(subtitle,24,504,506,49)
        for i in 0...1 {
            let b=checks[i]
            b.tag=i;b.target=self;b.action=#selector(probe(_:))
            put(b,18,456-i*62,175,36)
            summaries[i].font = .systemFont(ofSize:12)
            put(summaries[i],201,441-i*62,325,60)
        }
        quotes.target=self;quotes.action=#selector(checkLive)
        quotes.toolTip="Chỉ đọc tối đa 5 báo giá của Exness Demo API 01, không thay đổi đồng bộ M1."
        put(quotes,142,15,165,36)
        put(summary,24,338,500,39)
        put(accountLabel,24,311,200,24)
        put(number,238,310,281,26)
        let keyLabel=NSTextField(labelWithString:"API key")
        put(keyLabel,24,275,500,22)
        put(api,24,241,500,30)
        put(NSTextField(labelWithString:"Secret key Binance hoặc Private key Exness"),24,204,500,22)
        put(secret,24,170,500,30)
        for field in [api,secret,number] {
            field.isEditable=true
            field.isSelectable=true
            field.placeholderString="Dán bằng ⌘V"
        }
        let help=NSTextField(wrappingLabelWithString:"Chỉ dùng khóa chỉ đọc. Dán từng dòng, không thêm tên trường. Lưu khóa không gửi dữ liệu đến sàn.")
        help.textColor = .secondaryLabelColor
        put(help,24,115,500,43)
        put(result,24,62,500,50)
        let close=NSButton(title:"Đóng",target:self,action:#selector(closeWindow))
        put(close,19,15,110,36)
        saveButton.target=self
        saveButton.action=#selector(storeKey)
        saveButton.bezelStyle = .rounded
        saveButton.keyEquivalent="\r"
        put(saveButton,316,15,210,36)
        if let (venue,slot)=addition {
            selected=venue
            quotes.isHidden=true
            checks.forEach{$0.isHidden=true}
            summaries.forEach{$0.isHidden=true}
            subtitle.stringValue="Chỉ nhập khóa chỉ đọc. Lưu tại Keychain trên Mac, không gửi lên mạng. Khóa cũ được giữ nguyên."
            title.stringValue="Thêm API "+String(format:"%02d",slot)+" · "+(venue == .exness ? "Exness Demo":"Binance HMAC")
            window.title=title.stringValue
            summary.stringValue="Sau khi lưu, chọn Lưu tab trong TRACE để gắn API này với cặp đang chỉnh."
            number.isHidden=venue != .exness
            accountLabel.isHidden=number.isHidden
            title.frame.origin.y-=112; subtitle.frame.origin.y-=112
            window.setContentSize(NSSize(width:550,height:504))
            close.title="Hủy"
        } else {reload()}
        window.center()
        NSApp.activate(ignoringOtherApps:true)
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(selected == .exness ? number:api)
    }
    @objc func checkLive(){
        checks.forEach{$0.isEnabled=false}
        quotes.isEnabled=false
        result.stringValue="Đang thử giá XAUUSD · API 01. Nếu macOS hỏi, xác nhận trong Keychain."
        Task { @MainActor in
            self.result.stringValue=await MarketCheck.checkQuotes()
            for i in 0...1 {self.checks[i].isEnabled=status(self.venues[i])==errSecSuccess}
            // One sample per window. No automatic reconnects or credential retries.
        }
    }
    @objc func probe(_ sender:NSButton){
        let canCheck=quotes.isEnabled;quotes.isEnabled=false
        let n=sender.tag
        let venue=venues[n]
        checks.forEach{$0.isEnabled=false}
        summaries[n].stringValue="Đang kiểm tra…"
        Task { @MainActor in
            let message=await MarketCheck.run(venue)
            self.quotes.isEnabled=canCheck
            self.summaries[n].stringValue=message
            for i in 0...1 {self.checks[i].isEnabled=status(self.venues[i])==errSecSuccess}
        }
    }
    func reload(){
        var lines=[String]()
        selected=nil
        do {try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])}
        catch {result.stringValue="Không mở được thư mục cấu hình."}
        for (n,v) in venues.enumerated() {
            let value=status(v)
            checks[n].isEnabled=value==errSecSuccess
            if summaries[n].stringValue.isEmpty {summaries[n].stringValue="Chưa kiểm tra trong lượt này."}
            let name=v == .binance ? "Binance HMAC":"Exness Demo"
            if value==errSecSuccess {
                do {try writeReference(v,folder:folder);lines.append(name+" · Đã lưu trong Keychain")}
                catch {lines.append(name+" · Đã lưu, thiếu tệp tham chiếu")}
            } else if value==errSecItemNotFound {
                if selected==nil {selected=v}
                lines.append(name+" · Chưa lưu")
            } else { lines.append(name+" · Lỗi kiểm tra Keychain \(value)") }
        }
        summary.stringValue=lines.joined(separator:"\n")
        title.stringValue=selected.map{"Lưu khóa · "+$0.rawValue} ?? "Trạng thái Keychain"
        number.isHidden=selected != .exness
        accountLabel.isHidden=number.isHidden
        api.isEnabled=selected != nil
        secret.isEnabled=selected != nil
        quotes.isEnabled=status(.exness)==errSecSuccess
        saveButton.isHidden=selected == nil
    }
    @objc func storeKey(){
        guard let venue=selected else{return}
        let values=[api,secret,number].map{inputValue($0.stringValue)}
        result.textColor = .systemRed
        if values[0].isEmpty {result.stringValue="Ô API key trống. Chọn ô đầu và nhấn ⌘V.";return}
        if values[1].isEmpty {result.stringValue="Ô khóa bí mật đang trống. Dán Secret key vào ô thứ hai.";return}
        if values[0]==values[1] {result.stringValue="Hai ô đang trùng nhau. Ô thứ hai cần Secret key.";return}
        if venue == .binance,let problem=binanceError(values[0],values[1]) {result.stringValue=problem;return}
        let cred=Credentials(account:venue == .exness ? values[2]:nil,api:values[0],secret:values[1])
        do {
            try cred.validate(venue)
            try save(venue,cred,replace:false,slot:addition?.1 ?? 1)
            if addition != nil {added=true;window.close();return}
            api.stringValue="";secret.stringValue="";number.stringValue=""
            reload()
            result.textColor = .systemGreen
            result.stringValue="Đã lưu và đọc lại thành công · "+venue.rawValue
        } catch Problem.invalid {result.stringValue=venue == .binance ? "Cần cặp khóa HMAC, mỗi ô từ 32 đến 256 ký tự. Không dùng khóa dạng PEM.":"Kiểm tra số tài khoản, API key và khóa riêng 128 ký tự hex."}
          catch Problem.access(let code) {result.stringValue=code==errSecDuplicateItem ? "Hồ sơ đã tồn tại. Hủy và chọn hồ sơ khác.":"Keychain báo mã \(code).";if addition==nil {reload()}}
          catch {result.stringValue="Chưa xác minh được mục sau khi lưu.";reload()}
    }
    @objc func closeWindow(){window.close()}
    func windowWillClose(_ notification:Notification){
        for x in [api,secret,number]{x.stringValue=""}
        if addition != nil {answer(["saved":added])}
        NSApp.terminate(nil)
    }
}
if CommandLine.arguments.dropFirst().first=="--test" {
    do {try test();try MarketCheck.test();print("OK · Kiểm tra yêu cầu chỉ đọc và nến giả.");exit(0)}
    catch {print("Kiểm thử không đạt");exit(2)}
}
if CommandLine.arguments.dropFirst().first=="--market-info" {
    // One foreground request per process. The deadline also covers a stalled
    // Keychain prompt and does not depend on a URLSession callback.
    DispatchQueue.main.asyncAfter(deadline:.now()+18) {
        if let data=try? JSONSerialization.data(withJSONObject:["error":MarketCheck.timeoutMessage()]){
            try? FileHandle.standardOutput.write(contentsOf:data)
        }
        exit(0)
    }
    Task.detached {
        let data=await MarketCheck.info()
        DispatchQueue.main.async {
            try? FileHandle.standardOutput.write(contentsOf:data)
            exit(0)
        }
    }
    dispatchMain()
}
if CommandLine.arguments.dropFirst().first=="--exness-live" {
    Task.detached {exit(await MarketCheck.live())}
    dispatchMain()
}
if CommandLine.arguments.dropFirst().first=="--exness-m1" {
    Task.detached {
        do {try await MarketCheck.feed();exit(0)}
        catch {exit(3)}
    }
    dispatchMain()
}
var addition:(Venue,Int)?
if let mode=CommandLine.arguments.dropFirst().first,["--profiles","--add-profile"].contains(mode){
    guard isatty(STDIN_FILENO)==0,let line=readLine(),line.utf8.count<256,
          let job=try? JSONSerialization.jsonObject(with:Data(line.utf8)) as? [String:Any],
          let product=job["product"] as? String, ["metal","forex","futures","spot"].contains(product) else{exit(2)}
    let venue:Venue=["metal","forex"].contains(product) ? .exness:.binance
    guard let existing=try? slots(venue) else{answer(["error":"Chưa đọc được danh sách Keychain."]);exit(0)}
    if mode=="--profiles"{answer(["slots":existing]);exit(0)}
    guard let slot=job["apiSlot"] as? Int,(1...99).contains(slot),!existing.contains(slot) else{
        answer(["error":"Hồ sơ đã có hoặc sai số. Hãy chọn lại."]);exit(0)
    }
    addition=(venue,slot)
}
let app=NSApplication.shared
let controller=VaultController()
controller.addition=addition
app.delegate=controller
app.setActivationPolicy(.regular)
app.run()
#endif

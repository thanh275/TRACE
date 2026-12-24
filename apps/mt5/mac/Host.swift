import AppKit
import WebKit
import Foundation
import IOKit.ps
import UserNotifications
import ServiceManagement

typealias JSON = [String: Any]

final class TraceHost: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, NSWindowDelegate, UNUserNotificationCenterDelegate {
    lazy var modelPanel=ModelPanel(self)
    lazy var telegramPanel=TelegramPanel(self)
    var window: NSWindow!
    private(set) var backgroundItem:NSStatusItem?
    private var seenApprovals=Set<String>()
    var web: WKWebView!
    let child = Process()
    let inbound = Pipe()
    let outbound = Pipe()
    let writeQueue = DispatchQueue(label: "local.trace.mt5.out")
    var bytes = Data()
    var online = false
    var loaded = false
    var permitExit = false
    var resources: URL { Bundle.main.resourceURL! }
    var webRoot: URL { resources.appendingPathComponent("ui") }
    var lastState: JSON = [:]
    var stopBinding:[String:String]?
    var authorization:(nonce:String, code:String, summary:String)?
    var latestAlert = ""
    var alerts = false
    var memoryLevel = "normal"
    let pressure = DispatchSource.makeMemoryPressureSource(eventMask: [.normal,.warning,.critical],queue:.main)
    var timer: Timer?
    var awake: NSObjectProtocol?
    var working: NSObjectProtocol?
    var lastPacket = Date()
    var lost = false
    var waiting = false
    #if TRACE_QA
    let qa = QA()
    #endif

    private let languages = ["vi","en","es","zh-Hans","ja"]
    func applicationDidFinishLaunching(_ n: Notification) {
        configureMenu()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        config.userContentController.add(self, name:"trace")
        if let language=UserDefaults.standard.string(forKey:"traceLanguage"), languages.contains(language) {
            config.userContentController.addUserScript(WKUserScript(source:"window.traceLanguage='\(language)'",
                injectionTime:.atDocumentStart,forMainFrameOnly:true))
        }
        web = WKWebView(frame:.zero,configuration:config)
        web.navigationDelegate = self
        web.allowsBackForwardNavigationGestures = false
        let available = NSScreen.main?.visibleFrame.size ?? NSSize(width:1300,height:850)
        let size = NSSize(width:min(1320,available.width-50),height:min(875,available.height-72))
        window = NSWindow(contentRect:NSRect(origin:.zero,size:size),
            styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title = "TRACE"
        window.minSize = NSSize(width:900,height:640)
        window.isReleasedWhenClosed=false
        window.delegate=self
        window.contentView=web
        window.backgroundColor=NSColor(calibratedWhite:0.97,alpha:1)
        window.center()
        #if TRACE_QA
        window.setContentSize(NSSize(width:1280,height:824))
        #else
        window.setFrameAutosaveName("TRACE-MT5")
        #endif
        window.makeKeyAndOrderFront(nil)
        #if !TRACE_QA
        NSApplication.shared.activate(ignoringOtherApps:true)
        let center=UNUserNotificationCenter.current()
        center.delegate=self
        center.getNotificationSettings { settings in
            DispatchQueue.main.async { self.alerts = settings.authorizationStatus == .authorized }
        }
        #endif
        web.loadFileURL(webRoot.appendingPathComponent("index.html"),allowingReadAccessTo:webRoot)
        pressure.setEventHandler { [weak self] in
            guard let self=self else { return }
            self.memoryLevel=self.pressure.data.contains(.critical) ? "critical" :
                (self.pressure.data.contains(.warning) ? "warning":"normal")
        }
        pressure.resume()
        startEngine()
        timer = Timer.scheduledTimer(withTimeInterval: 5,repeats:true) { [weak self] _ in
            guard let self=self else { return }
            if self.online && Date().timeIntervalSince(self.lastPacket)>8 && !self.lost {
                self.lost=true
                self.deliver(["fatal":"TRACE chưa phản hồi. Kiểm tra MT5 trước khi tiếp tục."])
            }
            self.send(self.machine())
        }
    }

    func configureMenu() {
        let menu=NSMenu()
        let main=NSMenuItem()
        menu.addItem(main)
        let file=NSMenu(title:"TRACE")
        main.submenu=file
        file.addItem(withTitle:"Hiện TRACE",action:#selector(showMain),keyEquivalent:"1").target=self
        let stop=file.addItem(withTitle:"Dừng khẩn cấp",action:#selector(stopNow),keyEquivalent:".")
        stop.target=self
        stop.keyEquivalentModifierMask=[.command,.shift]
        file.addItem(.separator())
        file.addItem(withTitle:"Ẩn TRACE",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        file.addItem(withTitle:"Thoát TRACE",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit=NSMenuItem()
        menu.addItem(edit)
        edit.submenu=NSMenu(title:"Sửa")
        for (name,sel,key) in [("Hoàn tác","undo:","z"),("Cắt","cut:","x"),("Sao chép","copy:","c"),
                     ("Dán","paste:","v"),("Chọn tất cả","selectAll:","a")] {
            edit.submenu?.addItem(withTitle:name,action:NSSelectorFromString(sel),keyEquivalent:key)
        }
        let win=NSMenuItem()
        menu.addItem(win)
        win.submenu=NSMenu(title:"Cửa sổ")
        win.submenu?.addItem(withTitle:"Thu nhỏ",action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        win.submenu?.addItem(withTitle:"Đóng cửa sổ",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        NSApp.mainMenu=menu
        NSApp.windowsMenu=win.submenu
    }

    func windowShouldClose(_ sender:NSWindow)->Bool {
        guard sender===window else { return true }
        hideWindow()
        return false
    }
    private func hideWindow() {
        if backgroundItem==nil {
            let item=NSStatusBar.system.statusItem(withLength:NSStatusItem.variableLength)
            item.button?.title="TRACE"
            item.button?.toolTip="TRACE đang chạy nền trên Mac. Nhấn để hiện cửa sổ hoặc dừng khẩn cấp."
            let menu=NSMenu()
            menu.addItem(withTitle:"Hiện TRACE",action:#selector(showMain),keyEquivalent:"").target=self
            menu.addItem(withTitle:"Dừng khẩn cấp",action:#selector(stopNow),keyEquivalent:"").target=self
            menu.addItem(.separator())
            menu.addItem(withTitle:"Thoát TRACE…",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"").target=NSApp
            item.menu=menu
            backgroundItem=item
        }
        window.orderOut(nil)
    }

    @objc func showMain() {
        if let item=backgroundItem {
            NSStatusBar.system.removeStatusItem(item)
            backgroundItem=nil
            if !lastState.isEmpty && !lost && online { deliver(["state":lastState]) }
        }
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
    }
    @objc func stopNow() {
        let nonce=UUID().uuidString.replacingOccurrences(of:"-",with:"").lowercased()
        #if TRACE_QA
        let feedback="Chưa xác nhận dừng trong mẫu."
        #else
        var feedback="Chưa xác nhận dừng. Hãy kiểm tra trực tiếp trong MT5."
        #endif
        authorization=nil
        #if !TRACE_QA
        if let binding=stopBinding {
            let rel="Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5/MQL5/Files/TRACE_R21"
            let dir=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(rel)
            do {
                try Emergency.send(binding,root:dir,nonce:nonce,timestamp:Int(Date().timeIntervalSince1970))
                feedback="Đã ghi yêu cầu dừng. Chưa xác nhận EA nhận hoặc đóng hết."
            } catch { feedback="Không ghi được yêu cầu dự phòng. Hãy kiểm tra trực tiếp trong MT5." }
        }
        #endif
        send(["op":"emergency","nonce":nonce])
        if lost || !online {
            deliver(["fatal":feedback])
        }
        showMain()
    }
    func applicationShouldHandleReopen(_ sender:NSApplication,hasVisibleWindows flag:Bool) -> Bool {
        if !flag || backgroundItem != nil || window.isMiniaturized { showMain() }; return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication) -> Bool { false }
    func applicationShouldTerminate(_ sender:NSApplication) -> NSApplication.TerminateReply {
        if permitExit { return .terminateNow }
        showMain()
        if online && loaded && !lost {
            send(["op":"quit"]); return .terminateCancel
        }
        let alert=NSAlert()
        alert.messageText="Chưa xác minh được bảo vệ"
        alert.informativeText="Kiểm tra vị thế và cắt lỗ trực tiếp trong MT5. Nếu thoát, TRACE không thể tiếp tục theo dõi."
        alert.addButton(withTitle:"Ở lại")
        alert.addButton(withTitle:"Tôi đã kiểm tra, thoát")
        return alert.runModal() == .alertSecondButtonReturn ? .terminateNow : .terminateCancel
    }
    // Keep the engine and its IPC responsive while the screen is dark. Never
    // request idleDisplaySleepDisabled. Prevent idle Mac sleep only by opt-in on AC.
    func activity(running:Bool,hold:Bool) {
        let process=ProcessInfo.processInfo
        if running && working==nil {
            working=process.beginActivity(options:[.userInitiatedAllowingIdleSystemSleep],
                                          reason:"TRACE đang nghiên cứu và theo dõi MT5.")
        } else if !running, let token=working {
            process.endActivity(token)
            working=nil
        }
        if hold && running && awake==nil {
            awake=process.beginActivity(options:[.idleSystemSleepDisabled],
                                        reason:"TRACE giữ Mac thức theo cài đặt của người dùng.")
        } else if (!hold || !running), let token=awake {
            process.endActivity(token)
            awake=nil
        }
    }

    func applicationWillTerminate(_ n:Notification) {
        timer?.invalidate()
        online=false
        telegramPanel.stop()
        activity(running:false,hold:false)
        // Drain already queued messages before closing their handle. Never
        // wait on a blocked pipe from AppKit's main thread.
        writeQueue.async { [inbound] in try? inbound.fileHandleForWriting.close() }
        if child.isRunning {
            let until=Date().addingTimeInterval(0.9)
            while child.isRunning && Date()<until { Thread.sleep(forTimeInterval:0.03) }
            if child.isRunning { child.terminate() }
        }
    }

    func startEngine() {
        child.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        child.currentDirectoryURL=resources
        var args=["-I","-S","-B","-u",resources.appendingPathComponent("engine/main.py").path]
        #if TRACE_QA
        args += ["--fixture",qa.base.path]
        #endif
        child.arguments=args
        child.environment=["HOME":NSHomeDirectory(),"PATH":"/usr/bin:/bin","LANG":"en_US.UTF-8","TMPDIR":NSTemporaryDirectory()]
        child.standardInput=inbound
        child.standardOutput=outbound
        child.standardError=FileHandle.nullDevice
        child.terminationHandler={ [weak self] _ in
            DispatchQueue.main.async {
                guard let self=self else { return }
                self.online=false
                self.telegramPanel.stop()
                self.activity(running:false,hold:false)
                if !self.permitExit { self.deliver(["fatal":"Bộ điều phối đã dừng. Hãy kiểm tra MT5."]) }
            }
        }
        do { try child.run() } catch {
            deliver(["fatal":"Không thể mở bộ điều phối cục bộ."]); return
        }
        online=true
        DispatchQueue.global(qos:.userInitiated).async { [weak self] in
            guard let self=self else { return }
            let stream=self.outbound.fileHandleForReading
            while true {
                let part=stream.availableData
                if part.isEmpty { break }
                self.bytes.append(part)
                while let end=self.bytes.firstIndex(of:10) {
                    let data=self.bytes[..<end]
                    self.bytes.removeSubrange(...end)
                    if let obj=try? JSONSerialization.jsonObject(with:data) as? JSON {
                        DispatchQueue.main.async { self.receive(obj) }
                    }
                }
                if self.bytes.count>16*1024*1024 { break }
            }
        }
        send(machine())
    }

    func send(_ object:JSON) {
        guard online,JSONSerialization.isValidJSONObject(object),var data=try? JSONSerialization.data(withJSONObject:object) else { return }
        data.append(10)
        let payload=data
        writeQueue.async { [weak self] in try? self?.inbound.fileHandleForWriting.write(contentsOf:payload) }
    }

    func deliver(_ packet:JSON) {
        guard loaded else { return }
        // Keep processing engine events and confirmations while the window is hidden.
        if backgroundItem != nil && packet.count==1 && packet["state"] != nil { return }
        // Data is supplied as an argument, never part of an executable source string.
        web.callAsyncJavaScript("return window.traceReceive(packet)",arguments:["packet":packet],in:nil,in:.page) { result in
            #if TRACE_QA
            if case .failure(let err)=result { self.qa.failed("IPC " + err.localizedDescription) }
            #endif
        }
    }

    func receive(_ input:JSON) {
        guard online else {return}
        if let job=input["nativeJob"] as? JSON {
            modelPanel.execute(job)
            return
        }
        if let reply=input["nativeTelegram"] as? JSON {
            telegramPanel.outgoing(reply)
            return
        }
        var packet=input
        if let scope=packet.removeValue(forKey:"nativeScope") as? JSON {telegramPanel.update(scope)}
        if var state=packet["state"] as? JSON {
            state["telegram"]=telegramPanel.view
            packet["state"]=state
        }
        modelPanel.acknowledge(input)
        packet.removeValue(forKey:"choiceReply")
        let approval=packet.removeValue(forKey:"nativeApproval") as? String
        if let q=packet["confirm"] as? JSON {
            authorization=nil
            if let code=approval, let nonce=q["nonce"] as? String, let detail=q["detail"] as? JSON,
               let action=q["text"] as? String, let account=detail["account"] as? String,
               let server=detail["server"] as? String, let symbol=detail["symbol"] as? String,
               let profile=detail["profile"] as? JSON, let minutes=profile["minutes"] as? Int,
               let adaptive=profile["adaptive"] as? Bool, let model=detail["model"] as? String,
               let base=detail["base"] as? NSNumber, let caps=detail["caps"] as? JSON,
               let one=caps["position"] as? NSNumber, let all=caps["total"] as? NSNumber, let day=caps["daily"] as? NSNumber {
                let frame = minutes == 60 ? "H1" : "M\(minutes)"
                let rr = (profile["rr"] as? NSNumber).map { "1 ∶ \($0.stringValue)" } ?? "theo chiến lược"
                let stop = (profile["stop"] as? NSNumber).map { "\($0.stringValue) ATR" } ?? "theo chiến lược"
                let protection = adaptive ? "Tự điều chỉnh TP/SL, chỉ siết SL" : "Giữ TP/SL ban đầu"
                let limits="Mỗi vị thế \(one.stringValue) USD\nTổng rủi ro \(all.stringValue) USD\nLỗ trong ngày \(day.stringValue) USD"
                let terms:String
                var setup="\(frame)\n\(model)\nRR \(rr) · SL \(stop)\n\(protection)"
                if let selections=detail["frames"] as? JSON,let periods=detail["minutes"] as? [Int],
                   let lot=detail["lot"] as? NSNumber,detail["learning"] as? Bool==true {
                    let rows=periods.compactMap { m -> String? in
                        guard let item=selections[String(m)] as? JSON,let sl=item["stop"] as? NSNumber,
                              let cfg=item["profile"] as? JSON,let adapt=cfg["adaptive"] as? Bool,
                              (cfg["minutes"] as? Int)==m, [1,5,15,30,60].contains(m) else {return nil}
                        let target:String
                        if let ratio=cfg["rr"] as? NSNumber {target="RR ≥ "+ratio.stringValue}
                        else if let tp=item["take"] as? NSNumber {target="TP "+tp.stringValue+" ATR"}
                        else {return nil}
                        var text=(m==60 ? "H1" : "M\(m)")+" · SL "+sl.stringValue+" ATR · "+target
                        text+=adapt ? " · Chỉ siết SL" : " · Giữ nguyên"
                        if let custom=cfg["limits"] as? JSON {
                            guard let p=custom["position"] as? NSNumber,let t=custom["total"] as? NSNumber,
                                  let d=custom["daily"] as? NSNumber else {return nil}
                            text+="\nLệnh / tổng / ngày · \(p.stringValue) / \(t.stringValue) / \(d.stringValue) USD"
                        }
                        return text
                    }
                    guard !rows.isEmpty,rows.count==periods.count,Set(periods).count==selections.count,
                          rows.count==selections.count else {send(["op":"cancel"]);return}
                    setup=model+"\n\n"+rows.joined(separator:"\n")
                    if let cfg=detail["extras"] as? JSON {
                        guard let mode=cfg["mode"] as? String, let calls=cfg["calls"] as? Int,
                              let usd=cfg["usd"] as? NSNumber, let early=cfg["exit"] as? Bool,
                              let adapt=cfg["adapt"] as? Bool,
                              ["off","auto","tick","5","10","30","60"].contains(mode) else {
                            send(["op":"cancel"]);return
                        }
                        let pace=["auto":"Tự chọn","tick":"Tick mới nhất khi AI rảnh","off":"Tắt"][mode] ?? "\(mode) giây"
                        setup+="\nXem lại vị thế · "+pace
                        if mode != "off" {
                            setup+=" · \(calls) lượt/giờ"
                            if usd.doubleValue>0 {setup+=" · \(usd.stringValue) USD/ngày UTC"}
                        }
                        setup+="\nĐóng sớm · "+(early ? "Khi căn cứ mất hiệu lực" : "Tắt")
                        setup+="\nĐổi và lùi chiến lược · "+(adapt ? "Trong phạm vi đã kiểm chứng" : "Tắt")
                        let anticipatory=cfg["plans"] as? Bool ?? false
                        let alternate=cfg["backup_ai"] as? Bool ?? false
                        guard !alternate || anticipatory else { send(["op":"cancel"]);return }
                        setup+="\nKế hoạch trước · "+(anticipatory ? "DeepSeek, có phí. Khi mất kết nối chỉ dùng kế hoạch còn hạn." : "Tắt")
                        if anticipatory {
                            setup+="\nTick xác nhận trong 15 giây đầu sau khi đóng nến. Giữ mọi giới hạn."
                            setup+="\nOllama dự phòng · "+(alternate ? "Chỉ khi mất kết nối và đã đạt kiểm chứng" : "Tắt")
                        }
                        if early && adapt { setup+="\nĐược dùng cách thoát sớm đã kiểm chứng. Không nới SL." }
                    }
                    let sizing = detail["auto_lot"] as? Bool == true
                        ? "AI tự tính lot theo SL và ngân sách. Không có trần lot riêng ngoài quy định sàn. Ngân sách trước điều chỉnh tối đa 1/30 khoảng vốn đến mức dừng và trong các trần đã duyệt."
                        : "\(lot.stringValue) lot."
                    terms="Tối đa một vị thế. \(sizing) Dừng khẩn cấp khi giảm 30% từ đỉnh.\nGiới hạn chung\n"+limits
                    + "\nDùng thống kê mô phỏng và kết quả Demo tách biệt. AI có thể đứng ngoài. Phân tích có thể tính phí trong hạn mức."
                } else if detail["learning"] as? Bool==true, let lot=detail["lot"] as? NSNumber {
                    let budget=profile["limits"] is JSON ? "\n"+limits : "\nKhông đặt ba trần USD riêng."
                    terms="Học trực tiếp · \(lot.stringValue) lot mỗi lệnh.\(budget)\nMột vị thế. Dừng khẩn cấp khi giảm 30% từ đỉnh. AI có thể đứng ngoài. Mỗi lượt phân tích có thể tính phí theo hạn mức đã chọn."
                } else {
                    terms=limits+"\n\nChỉ duyệt sau khi đã xem bằng chứng bảo vệ."
                }
                let details="\(action)\n\n\(server) · \(account) · \(symbol) · \(setup)\n\nMốc vốn \(base.stringValue) USD\n\(terms)"
                authorization=(nonce,code,details)
            }
        }
        if let native=packet.removeValue(forKey:"nativeStop") as? [String:String] {
            stopBinding=native
        }
        if let s=packet["state"] as? JSON,let control=s["safety"] as? JSON,control["enabled"] as? Bool==false, control["broken"] as? Bool != true {
            stopBinding=nil
        }
        lastPacket=Date(); lost=false
        if let s=packet["state"] as? JSON {
            lastState=s
            let controls=s["settings"] as? JSON
            let account=s["account"] as? JSON
            let positions=account?["positions"] as? [JSON]
            let ac=power().0
            let requested=controls?["keep_awake"] as? Bool == true
            let protection=(s["safety"] as? JSON)?["enabled"] as? Bool==true
            let running=controls?["research"] as? Bool==true || protection || positions?.isEmpty==false
            activity(running:running,hold:requested && ac)
            var reviews=s["other_reviews"] as? [JSON] ?? []
            if let review=s["review"] as? JSON {reviews.append(review)}
            for review in reviews where alerts {
                guard let tag=review["tag"] as? String,let title=review["title"] as? String,
                      seenApprovals.insert(tag).inserted else {continue}
                let identifier=(review["frame"] as? String).map{"approval."+$0} ?? "approval"
                let content=UNMutableNotificationContent()
                content.title="TRACE · Phê duyệt Demo"
                content.body=title
                UNUserNotificationCenter.current().add(UNNotificationRequest(identifier:identifier,content:content,trigger:nil))
            }
            if let item=s["alert"] as? JSON,let title=item["title"] as? String,let kind=item["kind"] as? String {
                let key=String(describing:item["t"] ?? "")+kind+title
                if latestAlert != key && alerts && ["warning","danger","report","failure","research","recovery"].contains(kind) {
                    let content=UNMutableNotificationContent()
                    content.title="TRACE · Exness Demo"
                    content.body=title
                    content.sound = kind=="danger" ? .default : nil
                    let request=UNNotificationRequest(identifier:kind,content:content,trigger:nil)
                    UNUserNotificationCenter.current().add(request)
                }
                latestAlert=key
            }
            if s["exit_safe"] as? Bool == true {
                permitExit=true
                NSApp.terminate(nil)
                return
            }
        }
        deliver(packet)
        #if TRACE_QA
        if loaded && !lastState.isEmpty { qa.ready(self) }
        #endif
    }

    func power() -> (Bool,Int) {
        guard let info=IOPSCopyPowerSourcesInfo()?.takeRetainedValue(),
              let sources=IOPSCopyPowerSourcesList(info)?.takeRetainedValue() as? [CFTypeRef] else { return (false,50) }
        for source in sources {
            if let info=IOPSGetPowerSourceDescription(info,source)?.takeUnretainedValue() as? JSON,
               let value=info[kIOPSCurrentCapacityKey] as? Int {
                let maxValue=info[kIOPSMaxCapacityKey] as? Int ?? 100
                return (info[kIOPSPowerSourceStateKey] as? String==kIOPSACPowerValue,value*100/max(1,maxValue))
            }
        }
        return (true,100)
    }

    func machine() -> JSON {
        let (plug,battery)=power()
        let process=ProcessInfo.processInfo
        let levels=["nominal","fair","serious","critical"]
        var loads=[Double](repeating:0,count:3)
        let busy=getloadavg(&loads,3)>0 && loads[0]>Double(process.activeProcessorCount)*0.85
        return ["op":"host","ac":plug,"battery":battery,"thermal":levels[min(3,process.thermalState.rawValue)],
                "memory":memoryLevel,"low_power":process.isLowPowerModeEnabled,"busy":busy,"alerts":alerts,"awake":awake != nil,"working":working != nil,
                "login":SMAppService.mainApp.status == .enabled]
    }

    func userNotificationCenter(_ center:UNUserNotificationCenter,willPresent notification:UNNotification,
        withCompletionHandler completionHandler:@escaping (UNNotificationPresentationOptions)->Void) {
        completionHandler([.list,.banner])
    }

    func userNotificationCenter(_ center:UNUserNotificationCenter,didReceive response:UNNotificationResponse,
        withCompletionHandler completionHandler:@escaping ()->Void) {
        DispatchQueue.main.async {
            self.showMain()
            if response.notification.request.identifier=="approval" || response.notification.request.identifier.hasPrefix("approval.") {
                self.send(["op":"view","view":"trades"])
            }
            completionHandler()
        }
    }

    func systemOption(_ option:String) {
        #if TRACE_QA
        return
        #else
        if option=="notifications" {
            if alerts {
                if let url=URL(string:"x-apple.systempreferences:com.apple.Notifications-Settings.extension") {
                    NSWorkspace.shared.open(url)
                }
            } else {
                UNUserNotificationCenter.current().requestAuthorization(options:[.alert,.sound]) { granted,_ in
                    DispatchQueue.main.async {
                        self.alerts=granted
                        self.send(self.machine())
                        if !granted { self.deliver(["error":"Cho phép TRACE trong Cài đặt hệ thống → Thông báo."]) }
                    }
                }
            }
        } else if option=="login" {
            let enabled=SMAppService.mainApp.status == .enabled
            let modal=NSAlert()
            modal.messageText=enabled ? "Ngừng tự mở TRACE khi đăng nhập?" : "Mở TRACE khi đăng nhập macOS?"
            modal.informativeText="Ứng dụng kiểm tra dữ liệu và khóa trước khi hoạt động. Không tự bật Demo."
            modal.addButton(withTitle:"Xác nhận")
            modal.addButton(withTitle:"Hủy")
            if modal.runModal() == .alertFirstButtonReturn {
                do {
                    if enabled { try SMAppService.mainApp.unregister() }
                    else { try SMAppService.mainApp.register() }
                    if SMAppService.mainApp.status == .requiresApproval {
                        SMAppService.openSystemSettingsLoginItems()
                    }
                } catch {
                    deliver(["error":"macOS chưa cho đổi mục đăng nhập của TRACE."])
                }
                send(machine())
            }
        } else if option=="showReference" {
            NSWorkspace.shared.activateFileViewerSelecting([resources.appendingPathComponent("terminal/TraceReference.java")])
        } else if option=="linkReference" || option=="unlinkReference" {
            guard !lost, online else { return }
            if option=="unlinkReference" {
                send(["op":"nativeReference","folder":""])
                return
            }
            let picker=NSOpenPanel()
            picker.canChooseFiles=false
            picker.canChooseDirectories=true
            picker.canCreateDirectories=false
            picker.allowsMultipleSelection=false
            picker.resolvesAliases=false
            picker.message="Chọn thư mục TraceXAU từ JForex hoặc dữ liệu được phép lưu."
            guard picker.runModal() == .OK, let url=picker.url else { return }
            guard url.isFileURL,url.lastPathComponent=="TraceXAU",
                  url.standardizedFileURL.path==url.path,url.resolvingSymlinksInPath().path==url.path else {
                deliver(["error":"Chọn đúng thư mục TraceXAU, không dùng liên kết."])
                return
            }
            let alert=NSAlert()
            alert.messageText="Cho phép đọc dữ liệu Dukascopy trên Mac?"
            alert.informativeText="Chỉ tiếp tục khi anh có quyền lưu và nghiên cứu riêng dữ liệu XAU/USD, SWFX và tin đã chọn. TRACE đọc các phần liên quan trong thư mục này khi nghiên cứu, lưu bản cục bộ và giữ riêng giá MT5. Không tải trang web, không đăng nhập hay bật phí."
            alert.addButton(withTitle:"Hủy")
            alert.addButton(withTitle:"Tôi có quyền và đồng ý")
            if alert.runModal() == .alertSecondButtonReturn {
                send(["op":"nativeReference","folder":url.path])
            }
        } else if option=="prepareReader" || option=="prepareCalendar" || option=="prepareGuard" {
            let program:TerminalProgram = option=="prepareReader" ? .reader:(option=="prepareCalendar" ? .calendar:.guardEA)
            guard !lost, online, let safety=lastState["safety"] as? JSON,
                  safety["enabled"] as? Bool==false,safety["broken"] as? Bool==false else {
                deliver(["error":"Chỉ chuẩn bị tệp khi Demo chưa bật và TRACE đã đọc được trạng thái."])
                return
            }
            let alert=NSAlert()
            alert.messageText="Chuẩn bị "+program.file+" cho MT5?"
            alert.informativeText="Chỉ chép tệp đã kiểm tra vào MQL5/"+program.destination+" trên Mac. Không ghi đè tệp khác, không gắn chương trình, không đổi quyền, không đặt lệnh."
            alert.addButton(withTitle:"Hủy")
            alert.addButton(withTitle:"Tôi đồng ý chép tệp")
            guard alert.runModal() == .alertSecondButtonReturn else { return }
            do {
                let target=try program.prepare(resources:resources,root:TerminalProgram.terminalRoot)
                NSWorkspace.shared.activateFileViewerSelecting([target])
                deliver(["notice":"Đã kiểm tra "+program.file+" trong "+program.destination+". Chưa thay đổi quyền giao dịch."])
            } catch {
                deliver(["error":"Chưa chép tệp. Kiểm tra thư mục MT5 hoặc phiên bản đã có. TRACE không ghi đè bản khác."])
            }
        } else if option=="reader" {
            let path="Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5/MQL5/Services/TraceReader.ex5"
            let target=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(path)
            let bundled=resources.appendingPathComponent("terminal/TraceReader.ex5")
            NSWorkspace.shared.activateFileViewerSelecting([FileManager.default.fileExists(atPath:target.path) ? target:bundled])
        } else if option=="guard" {
            NSWorkspace.shared.activateFileViewerSelecting([resources.appendingPathComponent("terminal/TraceGuard.ex5")])
        }
        #endif
    }

    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage) {
        guard message.frameInfo.isMainFrame,message.name=="trace", message.webView===web,
              message.frameInfo.request.url?.isFileURL==true,let obj=message.body as? JSON,let op=obj["op"] as? String else { return }
        if op=="language" {
            if let language=obj["value"] as? String, languages.contains(language) {
                UserDefaults.standard.set(language,forKey:"traceLanguage")
            }
            return
        }
        if op=="cloud" { modelPanel.receive(obj);return }
        if op=="telegram" { telegramPanel.receive(obj);return }
        if op.hasPrefix("native") || op=="host" || op=="shutdown" { return }
        if op=="emergency" { stopNow();return }
        if op=="background" { hideWindow();return }
        if op=="system" { systemOption(obj["value"] as? String ?? "");return }
        var command=obj
        command.removeValue(forKey:"nativeApproval")
        command.removeValue(forKey:"link")
        if op=="cancel" { authorization=nil }
        if op=="confirm",let pending=authorization {
            authorization=nil
            guard obj["nonce"] as? String==pending.nonce else { send(["op":"cancel"]);return }
            let modal=NSAlert()
            modal.messageText="Xác nhận quyền tự giao dịch Demo"
            modal.informativeText=pending.summary
            modal.addButton(withTitle:"Hủy")
            modal.addButton(withTitle:"Tôi duyệt phiên Demo này")
            modal.addButton(withTitle:"Dừng khẩn cấp")
            let response=modal.runModal()
            if response == .alertThirdButtonReturn { stopNow();return }
            if response != .alertSecondButtonReturn { send(["op":"cancel"]);return }
            command["nativeApproval"]=pending.code
        }
        send(command)
    }

    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,
                 decisionHandler:@escaping (WKNavigationActionPolicy)->Void) {
        let target=action.request.url?.standardizedFileURL
        decisionHandler((target?.isFileURL==true && target?.path==webRoot.appendingPathComponent("index.html").path) ? .allow:.cancel)
    }
    func webView(_ webView:WKWebView,didFinish navigation:WKNavigation!) {
        loaded=true
        if !lastState.isEmpty { deliver(["state":lastState]) }
        if !online { deliver(["fatal":"Không có bộ điều phối. Kiểm tra TRACE đang chạy ở cửa sổ khác."]) }
        else { send(["op":"get"]) }
    }
    func webViewWebContentProcessDidTerminate(_ webView:WKWebView) {
        loaded=false
        web.loadFileURL(webRoot.appendingPathComponent("index.html"),allowingReadAccessTo:webRoot)
    }
}

@main
struct Main {
    static func main() {
        let app=NSApplication.shared
        let host=TraceHost()
        app.delegate=host
        app.setActivationPolicy(.regular)
        withExtendedLifetime(host) { app.run() }
    }
}

import Foundation
import Darwin
import IOKit.ps
import Combine

struct Frame: Codable {
    var ready = false, need = false
    var fault: String?
    var mask = 0
    var closedRules: [Int64]?
    var last_price: Int64?
    var quote: [Int64]?
    var bids = [[Int64]](), asks = [[Int64]]()
    var age = [Int?]()
    var buy = "0", sell = "0", extraBuy = "0", extraSell = "0"
    var stats = Stats()
    struct Stats: Codable {
        var trades = 0, quotes = 0, depth = 0, snapshots = 0, matched = 0, mismatch = 0
        var gaps = 0, resets = 0, old = 0, invalid = 0, missing = 0, duplicates = 0, overlap = 0
        var samples = 0, repaired = 0, gap_count = 0
        var processing_us_upper = [Int]()
        var last_reset: String?
    }
}
struct Record: Codable {
    var id = UUID().uuidString
    var startUTC = "", endUTC = "", status = "START", channels = [String]()
    var duration = 0, elapsed = 0, reconnects = 0, snapshotsRequested = 0
    var build = 2, repairRequests = 0
    var firstReadyMs: Int?, cutMs: Int?, restoredMs: Int?
    var events = [String]()
    var stats = Frame.Stats()
}
func utc() -> String {ISO8601DateFormatter().string(from: Date())}
struct Fail: Error {let reason: String; init(_ value: String){reason=value}}

final class Core {
    private let child = Process(), input = Pipe(), output = Pipe()
    init(_ mask:Int, _ tick:Decimal) throws {
        child.executableURL = Bundle.main.executableURL!.deletingLastPathComponent().appendingPathComponent("trace-market-core")
        guard !FileManager.default.contentsEqual(atPath:child.executableURL!.path,andPath:Bundle.main.executableURL!.path) else {throw Fail("BUNDLE")}
        #if TRACE_INTEGRATED
        let args=CommandLine.arguments
        if args.count==5 {child.arguments=["--capture",args[3],args[4]]}
        #endif
        child.standardInput = input; child.standardOutput = output
        child.standardError = FileHandle.nullDevice
        try child.run()
        signal(SIGPIPE, SIG_IGN)
        let fd=input.fileHandleForWriting.fileDescriptor
        if fcntl(fd,F_SETFL,fcntl(fd,F_GETFL) | O_NONBLOCK) == -1 {close();throw Fail("PIPE")}
        try send("init {\"mask\":\(mask),\"tick\":\"\(NSDecimalNumber(decimal:tick).stringValue)\"}")
    }
    func send(_ line:String) throws {
        guard child.isRunning, !line.contains("\n"), !line.contains("\r"), line.utf8.count < 2_000_000 else {throw Fail("IPC")}
        let fd=input.fileHandleForWriting.fileDescriptor
        let deadline=ContinuousClock.now + .seconds(1)
        try Data((line+"\n").utf8).withUnsafeBytes { bytes in
            var offset=0
            while offset < bytes.count {
                guard ContinuousClock.now < deadline else {throw Fail("PIPE_TIMEOUT")}
                let n=Darwin.write(fd,bytes.baseAddress!.advanced(by:offset),bytes.count-offset)
                if n>0 {offset+=n;continue}
                guard n<0 && (errno==EAGAIN || errno==EINTR) else {throw Fail("PIPE_WRITE")}
                var writable=pollfd(fd:fd,events:Int16(POLLOUT),revents:0)
                guard Darwin.poll(&writable,1,250)>0 else {throw Fail("PIPE_TIMEOUT")}
            }
        }
    }
    func poll() throws -> Frame {
        try send("poll")
        var buf = Data()
        repeat {
            var reading = pollfd(fd:output.fileHandleForReading.fileDescriptor,events:Int16(POLLIN),revents:0)
            guard Darwin.poll(&reading,1,1000)>0 else {throw Fail("TIMEOUT")}
            let chunk = output.fileHandleForReading.availableData
            if chunk.isEmpty || buf.count > 65_536 {throw Fail("CORE")}
            buf.append(chunk)
        } while buf.last != 10
        return try JSONDecoder().decode(Frame.self,from:buf)
    }
    func close() {
        try? input.fileHandleForWriting.close()
        try? output.fileHandleForReading.close()
        if child.isRunning {child.terminate()}
    }
}

enum Venue {
    static let info = URL(string:"https://data-api.binance.vision/api/v3/exchangeInfo?symbol=BTCUSDT")!
    static let snapshot = URL(string:"https://data-api.binance.vision/api/v3/depth?symbol=BTCUSDT&limit=500")!
    static let recent = URL(string:"https://data-api.binance.vision/api/v3/trades?symbol=BTCUSDT&limit=500")!
    static func names(_ mask:Int) -> [String] {
        [(1,"trade"),(2,"bookTicker"),(4,"depth@100ms")].compactMap{mask & $0.0 != 0 ? "btcusdt@"+$0.1 : nil}
    }
    static func socket(_ mask:Int) throws -> URL {
        guard 1...7 ~= mask, let url=URL(string:"wss://data-stream.binance.vision/stream?streams="+names(mask).joined(separator:"/")) else {throw Fail("SCOPE")}
        return url
    }
    static func get(_ url:URL,_ session:URLSession) async throws -> Data {
        guard [info,snapshot,recent].contains(url) else {throw Fail("SCOPE")}
        let (data,raw) = try await session.data(from:url)
        guard let response=raw as? HTTPURLResponse, response.url == url else {throw Fail("REDIRECT")}
        guard response.statusCode==200 else {throw HTTPError(status:response.statusCode)}
        guard data.count<1_500_000, response.mimeType=="application/json" else {throw Fail("FORMAT")}
        return data
    }
}

@MainActor final class Session: ObservableObject {
    @Published var trades=false
    @Published var quotes=false
    @Published var depth=false
    @Published var seconds=30
    @Published var quickCut=false
    @Published var frame = Frame()
    @Published var note = "Chọn kênh để bắt đầu"
    @Published var active = false
    @Published var locked = false
    @Published var record = Record()
    @Published var results = [Record]()
    @Published var storageError = false
    static let logDir = FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask)[0]
        .appendingPathComponent("TRACE/M3/Checks")
    private var task:Task<Void,Never>?
    private var link:URLSessionWebSocketTask?
    private var session:URLSession?
    private var reader:Task<Void,Never>?
    private var readFailure:String?
    private var generation=UUID()
    private var cancel = false
    private let clock=ContinuousClock()
    private var started=ContinuousClock.now
    private var elapsedMs:Int {
        let d=(clock.now-started).components
        return Int(d.seconds*1000+d.attoseconds/1_000_000_000_000_000)
    }
    private var preventSleep:NSObjectProtocol?
    private func power(_ collecting:Bool) {
        let ac = collecting && (IOPSGetProvidingPowerSourceType(nil)?.takeUnretainedValue() as String?) == "AC Power"
        if ac && preventSleep==nil {
            preventSleep=ProcessInfo.processInfo.beginActivity(options:.idleSystemSleepDisabled,reason:"TRACE · Đang thu khi cắm điện")
        } else if !ac,let token=preventSleep {
            ProcessInfo.processInfo.endActivity(token);preventSleep=nil
        }
    }
    func begin(mask:Int,seconds:Int,suite:Bool=false) {
        guard !active, !locked, (1...7).contains(mask), [30,900,3600].contains(seconds), !suite || mask==7 else {return}
        active=true; cancel=false; storageError=false
        let plan = suite ? [(2,30),(4,30),(7,900),(7,3600)] : [(mask,seconds)]
        task=Task {
            let token=ProcessInfo.processInfo.beginActivity(options:.userInitiatedAllowingIdleSystemSleep,reason:"TRACE · Kiểm tra kết nối Binance")
            defer {power(false);ProcessInfo.processInfo.endActivity(token); active=false; task=nil}
            for (m,span) in plan {
                if cancel {break}
                await run(m,span,quick:quickCut && !suite && span==30)
                if cancel || storageError || record.status != "OK" {break}
            }
        }
    }
    func exiting(){
        if active && (record.status=="RUNNING" || record.status=="START") && !record.startUTC.isEmpty {
            record.status="STOPPED"; record.endUTC=utc();save()
        }
        stop()
    }
    func stop(){
        cancel=true;power(false); task?.cancel(); disconnect(); session?.invalidateAndCancel()
    }
    private func disconnect() {
        generation=UUID()
        reader?.cancel();reader=nil
        link?.cancel(with:.goingAway,reason:nil); link=nil
    }
    private func connect(_ mask:Int,_ core:Core,_ net:URLSession) throws {
        let key = UUID()
        generation=key;readFailure=nil
        let ws=net.webSocketTask(with:try Venue.socket(mask))
        link=ws;ws.maximumMessageSize=1_500_000;ws.resume()
        reader=Task {
            do {
                while generation==key {
                    let message=try await ws.receive()
                    guard generation==key else {return}
                    guard case .string(let raw)=message else {throw Fail("WIRE")}
                    try core.send("event "+raw)
                }
            } catch {
                if generation==key {
                    if let response=ws.response as? HTTPURLResponse,response.statusCode>=300 {
                        readFailure="HTTP_\(response.statusCode)"
                    } else {readFailure=error is Fail ? "WIRE" : "SOCKET"}
                }
            }
        }
    }
    private func save() {
        record.stats=frame.stats
        do {
            try FileManager.default.createDirectory(at:Self.logDir,withIntermediateDirectories:true)
            let enc=JSONEncoder();enc.outputFormatting=[.prettyPrinted,.sortedKeys]
            try enc.encode(record).write(to:Self.logDir.appendingPathComponent(record.id+".json"),options:.atomic)
        } catch {storageError=true}
    }
    private func run(_ mask:Int,_ span:Int,quick:Bool) async {
        power(true)
        record=Record();record.channels=Venue.names(mask);record.duration=span
        frame=Frame();frame.mask=mask;note="Kiểm tra BTCUSDT Spot"
        record.startUTC=utc();save()
        let net=GuardedSession.make(resourceSeconds:3900)
        session=net
        var core:Core?
        defer {
            disconnect();net.invalidateAndCancel();session=nil;core?.close()
            record.endUTC=utc();save();results.append(record)
            if results.count>12 {results.removeFirst()}
        }
        do {
            let info=try await Venue.get(Venue.info,net)
            let tick=try JSONDecoder().decode(Market.self,from:info).tick()
            try Task.checkCancellation()
            let worker=try Core(mask,tick);core=worker
            started=clock.now;try connect(mask,worker,net)
            note="Chờ bản tin hợp lệ";record.status="RUNNING"
            var lastCheckpoint = -1, lastSnap = -5000, nextCut = span==3600 ? 120000 : (quick ? 10000 : Int.max)
            var waitingSince = 0, warm = false, backoffs = 0, observedGap = 0, prevPower = -1, lastRepair = -5000
            while elapsedMs < span*1000 {
                try await Task.sleep(nanoseconds:200_000_000)
                var t=elapsedMs
                record.elapsed=min(span,t/1000)
                if record.elapsed != prevPower {power(true);prevPower=record.elapsed}
                if let failure=readFailure, failure != "SOCKET" {throw Fail(failure)}
                if (t>=nextCut && frame.ready) || readFailure != nil {
                    let planned=readFailure==nil
                    if planned {nextCut=Int.max;record.cutMs=t}
                    else {backoffs+=1;if backoffs>3 {throw Fail("RETRIES")}}
                    record.events.append("\(t) " + (planned ? "CONTROLLED_CLOSE" : "LINK_DOWN"))
                    disconnect();try worker.send("reset")
                    frame=try worker.poll();note="Đã ngắt · Đang kết nối lại";save()
                    try await Task.sleep(nanoseconds:UInt64(planned ? 2 : 1 << backoffs)*1_000_000_000)
                    guard elapsedMs < span*1000 else {throw Fail("SHORT")}
                    try connect(mask,worker,net);record.reconnects+=1;waitingSince=elapsedMs;warm=false
                    continue
                }
                frame=try worker.poll()
                if let err=frame.fault {throw Fail(err)}
                if frame.stats.gap_count > observedGap && t-lastRepair>=2000 && record.repairRequests<10 {
                    observedGap=frame.stats.gap_count
                    lastRepair=t; record.repairRequests+=1
                    record.events.append("\(t) TRADE_GAP")
                    let recent=try await Venue.get(Venue.recent,net)
                    try Task.checkCancellation()
                    try worker.send("repair "+String(decoding:recent,as:UTF8.self))
                    frame=try worker.poll()
                    if let err=frame.fault {throw Fail(err)}
                    t=elapsedMs;record.events.append("\(t) REST_CHECK")
                }
                if frame.need && t-lastSnap>=1200 {
                    guard record.snapshotsRequested<20 else {throw Fail("SNAPSHOT_LIMIT")}
                    lastSnap=t;record.snapshotsRequested+=1;note="Đang ghép sổ lệnh"
                    let data=try await Venue.get(Venue.snapshot,net)
                    try Task.checkCancellation()
                    try worker.send("snap "+String(decoding:data,as:UTF8.self))
                }
                if frame.ready {
                    if !warm {
                        record.events.append("\(t) READY")
                        if record.firstReadyMs==nil {record.firstReadyMs=t}
                        if record.cutMs != nil && record.restoredMs==nil {record.restoredMs=t}
                        warm=true
                    }
                    note="Đang nhận trực tiếp"
                } else {
                    if warm {waitingSince=t;warm=false;record.events.append("\(t) PARTIAL")}
                    if t-waitingSince>30000 {throw Fail("NOT_READY")}
                    note="Đang xác minh dữ liệu"
                }
                if record.elapsed/10 != lastCheckpoint {lastCheckpoint=record.elapsed/10;save()}
            }
            record.elapsed=min(span,elapsedMs/1000)
            disconnect()
            frame=try worker.poll()
            if let err=frame.fault {throw Fail(err)}
            if mask&1 != 0 {
                note="Đang đối chiếu các giao dịch REST"
                let recent=try await Venue.get(Venue.recent,net)
                try worker.send("history "+String(decoding:recent,as:UTF8.self))
                frame=try worker.poll()
                if let err=frame.fault {throw Fail(err)}
                if frame.stats.overlap==0 {throw Fail("NO_OVERLAP")}
            }
            guard frame.ready,record.firstReadyMs != nil,record.elapsed==span else {throw Fail("INCOMPLETE")}
            if mask&6==6 && (frame.stats.matched==0 || frame.stats.mismatch>0) {throw Fail("CROSSCHECK")}
            if (span==3600 || quick) && record.restoredMs==nil {throw Fail("NO_RECOVERY")}
            if frame.stats.gaps>0 || backoffs>0 || frame.stats.missing>frame.stats.repaired || frame.stats.gap_count > (record.cutMs==nil ? 0:1) {throw Fail("GAP_REVIEW")}
            if storageError {throw Fail("STORAGE")}
            record.status="OK";note="Đã kết thúc · Mẫu cuối phiên"
        } catch {
            if let c=core,let last=try? c.poll(){frame=last}
            if cancel {record.status="STOPPED"}
            else if let e=error as? HTTPError {record.status="HTTP_\(e.status)"}
            else if let e=error as? Fail {record.status=e.reason}
            else if let e=error as? URLError {record.status="NET_\(e.errorCode)"}
            else {record.status="FORMAT"}
            if record.status.hasPrefix("HTTP_"){locked=true}
            note="Đã dừng · "+record.status
        }
    }
}

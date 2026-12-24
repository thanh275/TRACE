import Foundation
import Darwin

// Only public BTCUSDT. The existing M3 session owns subscriptions, sequencing,
// recovery and provider checks. No incoming URLs, passwords or order methods.
@main struct MarketFeed {
    struct Update: Encodable {
        let frame: Frame
        let state: String
        let note: String
        let elapsed: Int
        let active: Bool
    }
    static func write(_ value: Update) throws {
        var bytes = try JSONEncoder().encode(value)
        bytes.append(10)
        try FileHandle.standardOutput.write(contentsOf: bytes)
    }
    @MainActor static func main() async throws {
        let args = CommandLine.arguments
        if args.count > 1 && args[1] == "--pulse" { try await Pulse.run(args); return }
        if args.count>1 && ["--minutes","--minutes-um","--daily-um","--probe-um","--test-minutes","--history-spot","--history-um"].contains(args[1]) { await Minutes.run(args);return }
        if args.count == 2 && args[1] == "--offline-smoke" {
            let core = try Core(1, Decimal(1) / 100)
            defer { core.close() }
            try write(Update(frame: core.poll(),state:"OFFLINE",note:"QA",elapsed:0,active:false))
            return
        }
        guard [3,5].contains(args.count),let mask=Int(args[1]),(1...7).contains(mask),
              let span=Int(args[2]),[30,900,3600].contains(span) else {exit(2)}
        let session=Session()
        let owner=getppid()
        guard owner>1 else {exit(2)}
        session.begin(mask:mask,seconds:span)
        defer {session.exiting()}
        while true {
            try await Task.sleep(nanoseconds:250_000_000)
            guard getppid()==owner else {return}
            try write(Update(frame:session.frame,state:session.record.status,note:session.note,
                             elapsed:session.record.elapsed,active:session.active))
            if !session.active {return}
        }
    }
}

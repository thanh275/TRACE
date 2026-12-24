import Foundation
import Combine

enum Route: String {
    case instrument = "https://data-api.binance.vision/api/v3/exchangeInfo?symbol=BTCUSDT"
    case history = "https://data-api.binance.vision/api/v3/trades?symbol=BTCUSDT&limit=500"
    case trades = "wss://data-stream.binance.vision/ws/btcusdt@trade"
    var url: URL { URL(string: rawValue)! }
}

private func fetch<T:Decodable>(_ type: T.Type, _ route: Route, _ session: URLSession) async throws -> T {
    let (data,response) = try await session.data(from:route.url)
    guard let http = response as? HTTPURLResponse, http.url == route.url else {throw Issue.invalid}
    guard http.statusCode == 200 else {throw HTTPError(status:http.statusCode)}
    guard data.count <= 1_000_000, http.mimeType == "application/json" else {throw Issue.invalid}
    return try JSONDecoder().decode(type, from:data)
}

@MainActor final class Feed: ObservableObject {
    @Published var sample = Sample()
    @Published var phase = "Sẵn sàng thử 30 giây"
    @Published var running = false
    @Published var finished = false
    @Published var locked = false
    @Published var details = "Chỉ kết nối sau khi bấm Bắt đầu"
    private var active: Task<Void,Never>?
    private var socket: URLSessionWebSocketTask?
    private var session: URLSession?
    private var tape: Tape?
    private var elapsed = 0
    private var started = false
    private var expired = false
    private var token = UUID()

    func stop() {
        guard running else {return}
        token = UUID()
        active?.cancel()
        socket?.cancel(with:.goingAway, reason:nil)
        session?.invalidateAndCancel()
        phase = "Đã dừng theo yêu cầu"
        details = "Chỉ có mẫu một phần"
        end()
    }
    private func publish() {
        var snap = tape?.sampled ?? Sample()
        snap.seconds = elapsed
        sample = snap
    }
    private func end() {
        publish()
        session?.invalidateAndCancel()
        session = nil; socket = nil; tape = nil; active = nil; running = false
    }
    func begin() {
        guard !running, !locked else {return}
        running = true; finished = false; started = false; expired = false
        elapsed = 0; sample = Sample()
        let run = UUID()
        token = run
        active = Task { await test(run) }
    }
    private func test(_ run: UUID) async {
        let connection = GuardedSession.make()
        session = connection
        var stage = "Thông tin mã"
        defer { if token == run { end() } }
        do {
            phase = "Kiểm tra BTCUSDT Spot"
            details = "Đang đọc thông tin mã"
            let market = try await fetch(Market.self,.instrument,connection)
            guard token == run else {return}
            let tick = try market.tick()
            stage = "Lịch sử trước phiên"
            phase = "Đối chiếu lịch sử gần nhất"
            let before = try await fetch([Recent].self,.history,connection)
            guard token == run else {return}
            let history = try Tape.history(before, tick:tick)
            tape = try Tape(before:history)
            details = "REST · " + String(history.count) + " ID trước phiên"
            stage = "WebSocket"
            phase = "Chờ giao dịch mới"
            let ws = connection.webSocketTask(with: Route.trades.url)
            socket = ws
            ws.maximumMessageSize = 16384
            ws.resume()
            try await collect(ws, tick:tick, run:run)
            guard token == run else {return}
            stage = "Lịch sử sau phiên"
            phase = "Đang đối chiếu REST với WebSocket"
            let after = try await fetch([Recent].self,.history,connection)
            guard token == run else {return}
            try tape?.reconcile(Tape.history(after,tick:tick))
            publish()
            finished = sample.jumps == 0 && sample.regressions == 0
            phase = finished ? "Hoàn tất mẫu 30 giây" : "Cần kiểm tra thứ tự ID"
            details = "REST · " + String(history.count) + " ID trước phiên / " + String(sample.overlap) + " ID khớp sau phiên"
        } catch {
            guard token == run else {return}
            phase = "Dừng ở bước " + stage
            if let err = error as? HTTPError {
                details = "HTTP " + String(err.status) + " · Không tự thử lại"
                locked = [403,418,429,451].contains(err.status)
            } else if let err = error as? Issue { details = err.rawValue }
            else if let err = error as? URLError { details = "Lỗi kết nối " + String(err.errorCode) }
            else { details = "Không xác nhận được phản hồi" }
        }
    }
    private func collect(_ ws: URLSessionWebSocketTask, tick: Decimal, run: UUID) async throws {
        let clock = ContinuousClock()
        let start = clock.now
        let timer = Task {
            while !Task.isCancelled && token == run {
                do {try await Task.sleep(nanoseconds:200_000_000)} catch {return}
                guard token == run else {return}
                elapsed = min(30,Int((clock.now-start).components.seconds))
                publish()
                if elapsed >= 30 {
                    expired = true
                    ws.cancel(with:.normalClosure,reason:nil)
                    return
                }
            }
        }
        defer { timer.cancel(); ws.cancel(with:.normalClosure,reason:nil) }
        while token == run {
            let msg: URLSessionWebSocketTask.Message
            do {msg = try await ws.receive()}
            catch {if expired && token == run {break}; throw error}
            guard token == run else {return}
            if expired || clock.now-start >= .seconds(30) {elapsed = 30; break}
            guard case .string(let text) = msg else {throw Issue.invalid}
            let record = try JSONDecoder().decode(Wire.self,from:Data(text.utf8))
            try tape?.accept(Trade(record,tick:tick),now:Int64(Date().timeIntervalSince1970 * 1000))
            if !started {started = true; phase = "Đang nhận giao dịch khớp"; publish()}
        }
        guard started else {throw Issue.noStream}
    }
}

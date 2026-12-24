import Foundation

enum Issue: String, Error {
    case invalid = "Dữ liệu sai định dạng hoặc khác phạm vi"
    case symbol = "Chưa xác nhận BTCUSDT Spot đang giao dịch"
    case conflict = "Cùng ID nhưng khác nội dung"
    case noHistory = "Không có lịch sử gần nhất"
    case noOverlap = "Chưa đủ ID chung để đối chiếu"
    case stale = "Chưa xác nhận độ mới so với đồng hồ Mac"
    case capacity = "Đã chạm giới hạn bộ nhớ của phép thử"
    case noStream = "Chưa nhận được giao dịch mới"
}

struct Market: Decodable {
    struct Symbol: Decodable {
        let symbol, baseAsset, quoteAsset, status: String
        let isSpotTradingAllowed: Bool
        struct Filter: Decodable { let filterType: String; let tickSize: String? }
        let filters: [Filter]
    }
    let symbols: [Symbol]
    func tick() throws -> Decimal {
        guard symbols.count == 1, let s = symbols.first,
              s.symbol == "BTCUSDT", s.baseAsset == "BTC", s.quoteAsset == "USDT",
              s.isSpotTradingAllowed, s.status == "TRADING",
              let value = s.filters.first(where: {$0.filterType == "PRICE_FILTER"})?.tickSize
        else { throw Issue.symbol }
        return try positive(value)
    }
}

func positive(_ s: String) throws -> Decimal {
    let parts = s.split(separator: ".", omittingEmptySubsequences: false)
    guard (1...2).contains(parts.count), parts.allSatisfy({(1...12).contains($0.utf8.count)}),
          parts.allSatisfy({$0.utf8.allSatisfy({(48...57).contains($0)})}),
          let number = Decimal(string: s, locale: Locale(identifier: "en_US_POSIX")), number > 0
    else { throw Issue.invalid }
    return number
}

struct Recent: Decodable {
    let id, time: Int64
    let price, qty: String
    let isBuyerMaker: Bool
}
struct Wire: Decodable {
    let e, s, p, q: String
    let t, T, E: Int64
    let m: Bool
}
struct Trade: Equatable {
    let id, ms: Int64
    let price, qty: Decimal
    let buyerMaker: Bool
    init(_ r: Recent, tick: Decimal) throws {
        guard r.id > 0, (1_000_000_000_000..<10_000_000_000_000).contains(r.time), tick > 0 else {throw Issue.invalid}
        id = r.id; ms = r.time; buyerMaker = r.isBuyerMaker
        price = try positive(r.price); qty = try positive(r.qty)
        var ratio = price / tick, rounded = Decimal()
        NSDecimalRound(&rounded, &ratio, 0, .plain)
        guard rounded * tick == price else {throw Issue.invalid}
    }
    init(_ w: Wire, tick: Decimal) throws {
        guard w.e == "trade", w.s == "BTCUSDT", (1_000_000_000_000..<10_000_000_000_000).contains(w.E)
        else { throw Issue.invalid }
        try self.init(Recent(id:w.t,time:w.T,price:w.p,qty:w.q,isBuyerMaker:w.m), tick:tick)
    }
}

struct Sample {
    var buy: Decimal = 0, sell: Decimal = 0
    var count = 0, duplicates = 0, jumps = 0, regressions = 0, overlap = 0
    var seconds = 0
    var first: Int64?, last: Int64?
    var delta: Decimal { buy - sell }
    var share: Double { count == 0 ? 0 : NSDecimalNumber(decimal: buy / (buy + sell)).doubleValue }
}
struct Tape {
    private(set) var sampled = Sample()
    private var live = [Int64:Trade]()
    private var lastID: Int64?
    let baseline: Int64

    static func history(_ input: [Recent], tick: Decimal) throws -> [Int64:Trade] {
        guard !input.isEmpty, input.count <= 500 else {throw Issue.noHistory}
        var rows = [Int64:Trade]()
        for r in input {
            let v = try Trade(r, tick: tick)
            if let old = rows[v.id], old != v {throw Issue.conflict}
            rows[v.id] = v
        }
        return rows
    }
    init(before: [Int64:Trade]) throws {
        guard let greatest = before.keys.max() else {throw Issue.noHistory}
        baseline = greatest
    }
    mutating func accept(_ t: Trade, now: Int64) throws {
        if let prev = live[t.id] {
            guard t == prev else {throw Issue.conflict}
            sampled.duplicates += 1
            return
        }
        guard t.id > baseline, abs(t.ms - now) <= 30_000 else {throw Issue.stale}
        guard live.count < 120_000 else {throw Issue.capacity}
        if let lastID {
            if t.id <= lastID || t.ms < sampled.last! { sampled.regressions += 1 }
            else if t.id - lastID > 1 {sampled.jumps += 1}
        }
        lastID = t.id
        live[t.id] = t
        sampled.first = sampled.first ?? t.ms
        sampled.last = t.ms
        sampled.count += 1
        // m = true means a resting buyer and an aggressive seller.
        if t.buyerMaker { sampled.sell += t.qty } else { sampled.buy += t.qty }
    }
    mutating func reconcile(_ after: [Int64:Trade]) throws {
        guard !live.isEmpty else {throw Issue.noStream}
        var matched = 0
        for (id,value) in after {
            if let here = live[id] {
                guard here == value else {throw Issue.conflict}
                matched += 1
            }
        }
        guard matched > 0 else {throw Issue.noOverlap}
        sampled.overlap = matched
    }
}

import SwiftUI

@main struct BinanceProbe: App {
    @StateObject private var feed = Feed()
    var body: some Scene {
        Window("TRACE · Binance Spot",id:"binance") {
            Dashboard(feed:feed)
                .onDisappear { feed.stop() }
        }.windowResizability(.contentSize)
    }
}

struct Dashboard: View {
    @ObservedObject var feed: Feed
    let green = Color(red:0.23,green:0.86,blue:0.71)
    let red = Color(red:1,green:0.51,blue:0.46)
    func amount(_ value: Decimal) -> String {
        feed.sample.count == 0 ? "—" : NSDecimalNumber(decimal:value).stringValue
    }
    func stamp(_ ms: Int64?) -> String {
        guard let ms else {return "—"}
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier:"en_US_POSIX")
        fmt.timeZone = TimeZone(secondsFromGMT:0)
        fmt.dateFormat = "HH:mm:ss.SSS"
        return fmt.string(from:Date(timeIntervalSince1970:Double(ms)/1000))
    }
    func stat(_ label:String, _ value:String, _ color: Color = .white) -> some View {
        VStack(alignment:.leading,spacing:8) {
            Text(label).foregroundStyle(.secondary)
            Text(verbatim:value).font(.system(size:20,weight:.semibold,design:.monospaced))
                .lineLimit(1).minimumScaleFactor(0.65).foregroundStyle(color)
        }.frame(maxWidth:.infinity,alignment:.leading)
    }
    var body: some View {
        let s = feed.sample
        VStack(alignment:.leading,spacing:19) {
            HStack {
                Text("TRACE").font(.system(size:14,weight:.heavy)).tracking(3).foregroundStyle(green)
                Spacer()
                Text("BINANCE SPOT    /    TRADE").font(.caption.weight(.semibold)).tracking(1.4)
            }
            HStack {
                Text("BTC / USDT").font(.largeTitle.bold())
                Spacer()
                Text(feed.phase).font(.headline).foregroundStyle(feed.finished ? green : .primary)
            }
            VStack(alignment:.leading,spacing:12) {
                HStack {
                    stat("Mua chủ động · BTC",amount(s.buy),green)
                    stat("Bán chủ động · BTC",amount(s.sell),red)
                    stat("Chênh lệch · BTC",amount(s.delta))
                }
                GeometryReader { g in
                    HStack(spacing:0) {
                        green.frame(width:g.size.width * s.share)
                        (s.count == 0 ? Color.gray.opacity(0.3) : red)
                    }.clipShape(Capsule())
                }.frame(height:8)
                Text(s.count > 0 ? String(format:"Tỷ lệ mua %.2f%%    ·    Tỷ lệ bán %.2f%%",s.share*100,100-s.share*100) : "Đang chờ giao dịch hợp lệ")
                    .font(.callout.monospacedDigit())
            }.padding(18).background(.white.opacity(0.055),in:RoundedRectangle(cornerRadius:14))
            HStack {
                stat("Khớp duy nhất",String(s.count))
                stat("Trùng đã bỏ",String(s.duplicates))
                stat("Nhảy ID",String(s.jumps))
                stat("Sai thứ tự",String(s.regressions))
            }
            Text("Giờ khớp UTC    \(stamp(s.first))  –  \(stamp(s.last))").monospacedDigit().foregroundStyle(.secondary)
            Divider()
            HStack {
                VStack(alignment:.leading,spacing:6) {
                    Text(feed.details).fontWeight(.semibold)
                    Text("Công khai · Không cần khóa · Không lưu lịch sử").foregroundStyle(.secondary)
                }
                Spacer()
                Text("\(s.seconds) / 30 s").monospacedDigit()
                Button(feed.running ? "Dừng" : "Bắt đầu") {
                    if feed.running {feed.stop()} else {feed.begin()}
                }.controlSize(.large).buttonStyle(.borderedProminent).tint(.teal).disabled(feed.locked)
            }
            ProgressView(value:Double(s.seconds),total:30).tint(green)
        }.padding(26).frame(width:690).background(Color(red:0.048,green:0.077,blue:0.126))
            .preferredColorScheme(.dark)
    }
}

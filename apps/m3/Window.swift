import SwiftUI
@main struct TRACETrial:App {
    @StateObject var session = Session()
    var body:some Scene {
        Window("TRACE · Thử nguồn M3",id:"m3"){
            Panel(s:session)
                .onReceive(NotificationCenter.default.publisher(for:NSApplication.willTerminateNotification)){_ in session.exiting()}
        }.windowResizability(.contentSize)
        MenuBarExtra("TRACE M3",systemImage:"chart.xyaxis.line"){
            TrialMenu(s:session)
                .onReceive(NotificationCenter.default.publisher(for:NSApplication.willTerminateNotification)){_ in session.exiting()}
        }
    }
}

struct TrialMenu:View {
    @Environment(\.openWindow) var openWindow
    @ObservedObject var s:Session
    var body:some View {
        Text("TRACE M3  ·  " + s.note)
        Button("Hiện TRACE M3"){
            openWindow(id:"m3")
            NSApp.activate(ignoringOtherApps:true)
        }
        Button("Dừng phiên"){s.stop()}.disabled(!s.active)
        Button("Thoát TRACE M3"){s.exiting();NSApp.terminate(nil)}
    }
}
struct Panel:View {
    @ObservedObject var s:Session
    let mint=Color(red:0.24,green:0.85,blue:0.71)
    let coral=Color(red:1,green:0.52,blue:0.45)
    var mask:Int{(s.trades ? 1:0)+(s.quotes ? 2:0)+(s.depth ? 4:0)}
    var f:Frame{s.frame}
    func value(_ x:Int64,_ decimals:Int=8)->String{
        String(format:"%.\(decimals)f", Double(x)/1e8)
    }
    func tm(_ x:Int)->String{String(format:"%02d:%02d",x/60,x%60)}
    func metric(_ label:String,_ number:String,_ color:Color = .white)->some View{
        VStack(alignment:.leading,spacing:5){
            Text(label).font(.callout).foregroundStyle(.secondary)
            Text(verbatim:number).font(.system(size:17,weight:.semibold,design:.monospaced)).foregroundStyle(color).lineLimit(1).minimumScaleFactor(0.65)
        }.frame(maxWidth:.infinity,alignment:.leading)
    }
    func column(_ rows:[[Int64]],_ title:String,_ color:Color)->some View{
        let maxQ = max(rows.map{$0[1]}.max() ?? 1,1)
        return VStack(spacing:3) {
            HStack {Text(title);Spacer();Text("Lượng chờ · BTC")}.font(.caption).foregroundStyle(.secondary)
            ForEach(0..<10,id:\.self){i in
                let row = i<rows.count ? rows[i]:[]
                HStack {
                    Text(verbatim:row.isEmpty ? "—":value(row[0],2)).foregroundStyle(color)
                    Spacer()
                    Text(verbatim:row.isEmpty ? "—":value(row[1]))
                }.font(.system(size:13,design:.monospaced))
                 .padding(.horizontal,7).frame(height:19).background{
                     GeometryReader {g in
                         color.opacity(0.15).frame(width:row.isEmpty ? 0:g.size.width*Double(row[1])/Double(maxQ))
                     }
                 }
            }
        }
    }
    var toolbar:some View{
        HStack(spacing:15) {
            Group{
                Toggle("Khớp lệnh",isOn:$s.trades)
                Toggle("Bid/Ask",isOn:$s.quotes)
                Toggle("Độ sâu",isOn:$s.depth)
                Picker("",selection:$s.seconds){
                    Text("30 giây").tag(30)
                    Text("15 phút").tag(900)
                    Text("60 phút · phục hồi").tag(3600)
                }.frame(width:150)
                if s.seconds==30 {
                    Toggle("Ngắt giây 10",isOn:$s.quickCut)
                        .help("Chỉ áp dụng cho nút Bắt đầu, tự nối lại sau 2 giây")
                }
            }.disabled(s.active)
            Spacer()
            Button("Chạy chuỗi M3"){s.begin(mask:mask,seconds:30,suite:true)}
                .disabled(s.active || mask != 7 || s.locked)
            Button(s.active ? "Dừng":"Bắt đầu"){
                if s.active{s.stop()}else{s.begin(mask:mask,seconds:s.seconds)}
            }.buttonStyle(.borderedProminent).tint(.teal).disabled(!s.active && (mask==0 || s.locked))
        }
    }
    var body:some View{
        VStack(alignment:.leading,spacing:13){
            HStack {
                Text("TRACE").tracking(3).font(.headline.bold()).foregroundStyle(mint)
                Text("M3    /    BINANCE SPOT").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                Spacer()
                Text("BTC / USDT").font(.title2.bold())
            }
            toolbar
            Text("Chuỗi M3   ·   Bid/Ask 30 s   →   Độ sâu 30 s   →   3 kênh 15 phút   →   3 kênh 60 phút, ngắt thử sau 2 phút")
                .font(.caption).foregroundStyle(.secondary)
            HStack {
                Circle().fill(s.active && f.ready ? mint : Color.orange).frame(width:8,height:8)
                Text(s.note).fontWeight(.semibold)
                Spacer()
                Text(s.record.channels.map{$0.replacingOccurrences(of:"btcusdt@",with:"")}.joined(separator:"   ·   ")).foregroundStyle(.secondary)
                Text(tm(s.record.elapsed)+" / "+tm(s.record.duration)).monospacedDigit()
            }
            ProgressView(value:Double(s.record.elapsed),total:Double(max(s.record.duration,1))).tint(mint)
            HStack{
                metric("Bid · USDT",f.quote.map{value($0[0],2)} ?? "—",mint)
                metric("Ask · USDT",f.quote.map{value($0[2],2)} ?? "—",coral)
                metric("Chênh giá",f.quote.map{value($0[2]-$0[0],2)} ?? "—")
                metric("Mua chủ động · BTC",f.stats.trades>0 ? value(Int64(f.buy) ?? 0):"—",mint)
                metric("Bán chủ động · BTC",f.stats.trades>0 ? value(Int64(f.sell) ?? 0):"—",coral)
            }.padding(14).background(.white.opacity(0.05),in:RoundedRectangle(cornerRadius:10))
            HStack(spacing:26){
                column(f.bids,"10 mức mua · USDT",mint)
                column(f.asks,"10 mức bán · USDT",coral)
            }
            Divider()
            HStack{
                metric("Khớp",String(f.stats.trades))
                metric("Bid/Ask",String(f.stats.quotes))
                metric("Độ sâu",String(f.stats.depth))
                metric("Cùng ID khớp",String(f.stats.matched))
                metric("Lệch",String(f.stats.mismatch))
                metric("Thiếu ID khớp",String(f.stats.missing))
                metric("Đứt sổ",String(f.stats.gaps))
            }
            Text("Ảnh REST  \(f.stats.snapshots)     ·     Kết nối lại  \(s.record.reconnects)     ·     ID khớp REST  \(f.stats.overlap)     ·     Lỗi dữ liệu  \(f.stats.invalid)").foregroundStyle(.secondary)
            if f.stats.missing>0 {Text("Đã bù \(f.stats.repaired)/\(f.stats.missing) ID   ·   Mua bù \(value(Int64(f.extraBuy) ?? 0)) BTC   ·   Bán bù \(value(Int64(f.extraSell) ?? 0)) BTC   ·   Tách khỏi số trực tiếp.").foregroundStyle(.orange)}
            HStack{
                Text(s.storageError ? "Không lưu được báo cáo" : "Bản 2 · Chỉ lưu chỉ số kỹ thuật · Đóng cửa sổ vẫn chạy nền").font(.caption)
                Spacer()
                ForEach(s.results.suffix(4),id:\.id){r in
                    Text("\(tm(r.duration)) \(r.status)").font(.caption.monospacedDigit()).foregroundStyle(r.status=="OK" ? mint:coral)
                }
                Button("Nhật ký"){NSWorkspace.shared.open(Session.logDir)}.disabled(s.record.startUTC.isEmpty)
            }
        }.padding(22).frame(width:918).background(Color(red:0.048,green:0.077,blue:0.126)).preferredColorScheme(.dark)
    }
}

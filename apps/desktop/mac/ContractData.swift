import Foundation
import CryptoKit

enum ContractData {
    // Monthly files are public USD-M contracts only. The ZIP is never
    // extracted to disk. Only the exact CSV member is read, with a byte cap.
    static func archive(_ start: Int64, session: URLSession, dayOnly: Bool = false) async throws -> [[Any]]? {
        let utc = TimeZone(secondsFromGMT: 0)!
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = utc
        // The public monthly BTCUSDT 1m files for Sep–Dec 2019
        // returned 404. Keep the missing prefix visible in the download.
        let date = Date(timeIntervalSince1970: Double(max(start,1577836800)))
        let now=Date()
        guard let whole=calendar.dateInterval(of:.month,for:date) else{return nil}
        let daily=dayOnly || whole.end>=now
        guard let month=calendar.dateInterval(of:daily ? .day : .month,for:date), month.end<now else{return nil}
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.timeZone = utc
        fmt.dateFormat = daily ? "yyyy-MM-dd" : "yyyy-MM"
        let stem = "BTCUSDT-1m-" + fmt.string(from: date)
        let prefix = "https://data.binance.vision/data/futures/um/" + (daily ? "daily/" : "monthly/")
        let path=stem+".zip"
        let raw: Data
        do {
            raw=try await verified(prefix+"klines/BTCUSDT/1m/"+path,stem:stem,session:session)
        } catch let e as HTTPError where !daily && e.status == 404 {
            // At a month boundary the last daily file can precede the monthly ZIP.
            // Retry only an unpublished file, never an invalid checksum or rate limit.
            return try await archive(start,session:session,dayOnly:true)
        }
        let low=Int64(month.start.timeIntervalSince1970),high=Int64(month.end.timeIntervalSince1970)
        let rows=try parse(raw, from:max(low,start), to:high, floor:low)
        // An archive mark candle is not the actual settlement tick. Retain
        // the mark OHLC for risk checks, never invent a settlement price.
        do {
            let markData=try await verified(prefix+"markPriceKlines/BTCUSDT/1m/"+path,stem:stem,session:session)
            let markRows=try parse(markData,from:max(low,start),to:high,floor:low)
            var marks=[Int64:[Any]]()
            for v in markRows where v.count==7 {if let t=v[0] as? Int64{marks[t]=Array(v[1...4])}}
            var settlements:Set<Int64>?
            if !daily {
                let fundingName=stem.replacingOccurrences(of:"-1m-",with:"-fundingRate-")
                do {
                    let data=try await verified(prefix+"fundingRate/BTCUSDT/"+fundingName+".zip",stem:fundingName,session:session)
                    settlements=try fundingMinutes(data,low:low,high:high)
                }catch let e as HTTPError where e.status==418 || e.status==429 {throw e}
                catch {settlements=nil}
            }
            return rows.map{r in
                guard r.count==7,let t=r[0] as? Int64,let m=marks[t] else{return r}
                // Only mark a non-settlement minute after validating the
                // entire monthly schedule. On funding ticks the archive rate
                // alone is insufficient to claim a precise settlement.
                if let times=settlements,!times.contains(t){return r+[m+[0,0]]}
                return r+[m]
            }
        }catch let e as HTTPError where e.status==418 || e.status==429 {throw e}
        catch {return rows}
    }

    static func fundingMinutes(_ data:Data,low:Int64,high:Int64)throws ->Set<Int64> {
        var prior:Int64?
        var ticks=Set<Int64>()
        for (i,l) in String(decoding:data,as:UTF8.self).split(whereSeparator:{$0.isNewline}).enumerated(){
            if i==0 && l.hasPrefix("calc_time,"){continue}
            let x=l.split(separator:",")
            guard x.count==3,let ms=Int64(x[0]),ms>=low*1000,ms<high*1000,
                  let hours=Int64(x[1]),(1...8).contains(hours),
                  let rate=Double(x[2]),rate.isFinite,abs(rate)<1 else{throw HTTPError(status:107)}
            let at=ms/60000*60
            guard prior.map({at-$0==hours*3600}) ?? (at==low) else{throw HTTPError(status:108)}
            ticks.insert(at)
            prior=at
        }
        guard let t=prior, high-t<=8*3600 else{throw HTTPError(status:109)}
        return ticks
    }

    static func verified(_ url:String,stem:String,session:URLSession) async throws -> Data {
        func read(_ suffix: String, max: Int) async throws -> Data {
            let (bytes,res) = try await session.data(from: URL(string:url + suffix)!)
            let status = (res as? HTTPURLResponse)?.statusCode ?? 0
            guard status == 200, bytes.count <= max else { throw HTTPError(status:status) }
            return bytes
        }
        let check = try await read(".CHECKSUM",max:512)
        let bytes = try await read("",max:8_000_000)
        let actual = SHA256.hash(data:bytes).map{String(format:"%02x",$0)}.joined()
        guard String(decoding:check,as:UTF8.self).split(whereSeparator:{$0.isWhitespace}).first.map({String($0)}) == actual else { throw HTTPError(status:102) }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString+".zip")
        try bytes.write(to:file,options:.withoutOverwriting)
        defer { try? FileManager.default.removeItem(at:file) }
        let proc = Process(), pipe = Pipe()
        proc.executableURL = URL(fileURLWithPath:"/usr/bin/unzip")
        proc.arguments = ["-p",file.path,stem+".csv"]
        proc.standardOutput = pipe
        proc.standardError = FileHandle.nullDevice
        proc.standardInput = FileHandle.nullDevice
        try proc.run()
        var raw=Data()
        while let chunk=try pipe.fileHandleForReading.read(upToCount:65536), !chunk.isEmpty {
            raw.append(chunk)
            if raw.count > 16_000_000 { proc.terminate(); throw HTTPError(status:103) }
        }
        proc.waitUntilExit()
        guard proc.terminationStatus==0 else { throw HTTPError(status:104) }
        return raw
    }

    static func parse(_ raw: Data, from: Int64, to: Int64, floor: Int64) throws -> [[Any]] {
        var bars=[[Any]](), last:Int64=0
        for (i,line) in String(decoding:raw,as:UTF8.self).split(whereSeparator:{$0.isNewline}).enumerated() {
            if i==0 && line.hasPrefix("open_time,"){continue}
            let x=line.split(separator:",",omittingEmptySubsequences:false)
            guard x.count==12,let ms=Int64(x[0]),ms%60000==0,let end=Int64(x[6]),
                  ms/1000>=floor,ms/1000<to,ms>last else { throw HTTPError(status:105) }
            last=ms
            if ms/1000<from {continue}
            let v=[1,2,3,4,5,9].compactMap{Double(x[$0])}
            guard v.count==6,v.allSatisfy({$0.isFinite}) else { throw HTTPError(status:106) }
            if end != ms+59999 || v[2]<=0 || v[2]>min(v[0],v[3]) || v[1]<max(v[0],v[3]) || v[5]<0 || v[5]>v[4] {
                var original:[Any]=x.map(String.init)
                original[0]=ms
                bars.append([ms/1000,original])
            } else {
                var row:[Any]=[ms/1000]
                row.append(contentsOf:v)
                bars.append(row)
            }
        }
        return bars
    }

    // A missing side channel must not stop price collection. Missing evidence
    // is explicit and may never be replaced by Spot quotes or today's rate.
    static func enrich(_ bars:[[Any]], symbol:String, session:URLSession) async -> [[Any]] {
        guard let first=bars.first?.first as? Int64,let last=bars.last?.first as? Int64 else {return bars}
        let lo=first*1000,hi=(last+60)*1000-1
        func get(_ endpoint:String) async -> Any? {
            let u="https://fapi.binance.com/fapi/v1/"+endpoint+"symbol="+symbol+"&startTime=\(lo)&endTime=\(hi)&limit=1000"
            guard let url=URL(string:u),let (data,res)=try? await session.data(from:url),
                  (res as? HTTPURLResponse)?.statusCode==200,data.count<=2_000_000 else{return nil}
            return try? JSONSerialization.jsonObject(with:data)
        }
        var marks=[Int64:[Double]](), settlement=[Int64:[Double]]()
        if let rows=await get("markPriceKlines?interval=1m&") as? [[Any]] {
            for x in rows {
                guard x.count>=7,let ms=x[0] as? Int64, ms%60000==0,x[6] as? Int64 == ms+59999 else{continue}
                let v=x[1...4].compactMap{Double($0 as? String ?? "")}
                if v.count==4 && v.allSatisfy({$0.isFinite && $0>0}) && v[2]<=min(v[0],v[3]) && v[1]>=max(v[0],v[3]) {marks[ms/1000]=v}
            }
        }
        var known=false
        if let rows=await get("fundingRate?") as? [[String:Any]], rows.count<1000 {
            known=true
            for r in rows {
                guard r["symbol"] as? String == symbol,let ms=r["fundingTime"] as? Int64,ms>=lo,ms<=hi,
                      let rate=Double(r["fundingRate"] as? String ?? ""),rate.isFinite,abs(rate)<1,
                      let price=Double(r["markPrice"] as? String ?? ""),price>0,price.isFinite,
                      settlement[ms/60000*60]==nil else {known=false;break}
                settlement[ms/60000*60]=[rate,price]
            }
        }
        return bars.map{row in
            guard let t=row.first as? Int64,let mark=marks[t] else{return row}
            // A successful bounded funding history query identifies non-payment minutes.
            if !known {return row+[mark]}
            return row+[mark+(settlement[t] ?? [0,0])]
        }
    }
}

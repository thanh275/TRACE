// Daily UTC blocks by venue and product. Closed candles only. CSV and sealed captures never enter this store.
use super::*;
use std::os::unix::fs::OpenOptionsExt;
const DAY: u64 = 86400;
fn valid_mark(value:&V)->bool {
    let Some(a)=value.as_array() else {return false};
    let v:Vec<_>=a.iter().filter_map(|n|n.as_f64().filter(|x|x.abs()<1e20)).collect();
    a.len()==v.len() && matches!(v.len(),4|6) && v[2]>0. && v[2]<=v[0].min(v[3]) && v[1]>=v[0].max(v[3])
      && (v.len()==4 || (v[4].abs()<1. && (v[5]>0. || (v[4]==0. && v[5]==0.))))
}
fn valid_symbol(s: &str) -> bool {
    if let Some(code) = s.strip_prefix("exm_").or_else(|| s.strip_prefix("exf_")) {
        let code = if let Some((symbol, slot)) = code.split_once('_') {
            if !matches!(slot.parse::<u8>(), Ok(2..=99))
                || slot.starts_with('0')
                || !slot.bytes().all(|c| c.is_ascii_digit())
            {
                return false;
            }
            symbol
        } else {
            code
        };
        return code.len() == 6 && code.bytes().all(|b| b.is_ascii_uppercase());
    }
    let s = s.strip_prefix("um_").unwrap_or(s);
    s.ends_with("USDT")
        && (5..=22).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit())
}
fn read(path: &Path) -> Res<Vec<V>> {
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW)
        .open(path)
        .map_err(io)?;
    if f.metadata().map_err(io)?.len() > 4 * 1024 * 1024 {
        return Err("Lỗi kích thước kho M1".into());
    }
    serde_json::from_reader(std::io::BufReader::new(f)).map_err(|_| "Lỗi đọc nến Binance".into())
}
fn layout(sym: &str) -> PathBuf {
    let (venue, code) = if let Some(c) = sym
        .strip_prefix("exm_")
        .or_else(|| sym.strip_prefix("exf_"))
    {
        ("Exness", c)
    } else {
        ("Binance", sym)
    };
    PathBuf::from("Markets").join(venue).join(code)
}
impl Store {
    // Existing single-level stores remain readable, including days written by older releases.
    pub(crate) fn save_rejected(
        &self,
        sym: &str,
        lo: u64,
        rows: &[V],
        quota: u64,
        active: &str,
    ) -> Res<()> {
        if sym != "BTCUSDT" && !(sym.starts_with("um_") && valid_symbol(sym)) {
            return Err("Sai nguồn".into());
        }
        self.prepare_market(sym)?;
        let dest = self
            .root
            .join(layout(sym))
            .join(format!("rejected-{lo}.json"));
        let data = serde_json::to_vec(rows).map_err(|_| "Lỗi lưu cách ly")?;
        self.make_space(quota, data.len() as u64, active)?;
        let tmp = dest.with_extension(format!("{}.tmp", std::process::id()));
        let mut f = OpenOptions::new()
            .create_new(true)
            .write(true)
            .mode(0o600)
            .open(&tmp)
            .map_err(io)?;
        f.write_all(&data)
            .and_then(|_| f.sync_all())
            .and_then(|_| fs::rename(&tmp, dest))
            .map_err(io)
    }
    pub(crate) fn prepare_market(&self, sym: &str) -> Res<()> {
        if !valid_symbol(sym) {
            return Err("Sai mã kho".into());
        }
        let mut path = self.root.clone();
        for part in layout(sym).iter() {
            path.push(part);
            if let Err(e) = fs::create_dir(&path) {
                if e.kind() != std::io::ErrorKind::AlreadyExists {
                    return Err(io(e));
                }
            }
            if !path.symlink_metadata().map_err(io)?.is_dir() {
                return Err("Sai thư mục dữ liệu".into());
            }
        }
        Ok(())
    }
    fn market_path(&self, sym: &str, day: u64, ext: &str) -> Res<PathBuf> {
        let name = format!("bn-{sym}-{day}.{ext}");
        let old = self.root.join(&name);
        if old.try_exists().map_err(io)? {
            return Ok(old);
        }
        let folder = self.root.join(layout(sym));
        if !folder.exists() {
            return Ok(old);
        }
        self.prepare_market(sym)?;
        Ok(folder.join(name))
    }
    pub(super) fn market_folders(&self) -> Res<Vec<PathBuf>> {
        let mut dirs = vec![self.root.clone()];
        let root = self.root.join("Markets");
        if !root.symlink_metadata().is_ok_and(|m| m.is_dir()) {
            return Ok(dirs);
        }
        for venue in ["Binance", "Exness"] {
            let path = root.join(venue);
            if !path.symlink_metadata().is_ok_and(|m| m.is_dir()) {
                continue;
            }
            for f in fs::read_dir(path).map_err(io)? {
                let f = f.map_err(io)?;
                if f.file_type().map_err(io)?.is_dir() {
                    dirs.push(f.path())
                }
            }
        }
        Ok(dirs)
    }
    pub(super) fn minute_blocks(&self) -> Res<Vec<V>> {
        let mut blocks = vec![];
        for dir in self.market_folders()? {
            for entry in fs::read_dir(&dir).map_err(io)? {
                let f = entry.map_err(io)?;
                let name = f.file_name().to_string_lossy().into_owned();
                let Some((stem, ext)) = name.rsplit_once('.') else {
                    continue;
                };
                if !matches!(ext, "m1" | "m5" | "m15" | "h1") {
                    continue;
                }
                let Some((sym, day)) = stem.strip_prefix("bn-").and_then(|s| s.split_once('-'))
                else {
                    continue;
                };
                let Ok(start) = day.parse::<u64>() else {
                    continue;
                };
                if !valid_symbol(sym)
                    || start > 100_000_000_000
                    || start % DAY != 0
                    || !f.file_type().map_err(io)?.is_file()
                {
                    continue;
                }
                let origin = trace_domain::market::journal::iso(&(start * 1000).to_string())?;
                if dir != self.root && dir != self.root.join(layout(sym)) {
                    continue;
                }
                let relative = f
                    .path()
                    .strip_prefix(&self.root)
                    .map_err(|_| "Sai đường dẫn")?
                    .to_path_buf();
                blocks.push(json!({"id":relative,"origin":origin,"m1":true,"interval":ext,"symbol":sym,"day":start}))
            }
        }
        Ok(blocks)
    }
    pub(crate) fn first_minute(&self, symbol: &str) -> Res<Option<u64>> {
        let blocks = self.minute_blocks()?;
        let Some(first) = blocks
            .iter()
            .filter(|b| b["symbol"] == symbol && b["interval"] == "m1")
            .min_by_key(|b| b["day"].as_u64())
        else {
            return Ok(None);
        };
        let rows = read(&self.root.join(first["id"].as_str().ok_or("M1")?))?;
        Ok(rows.first().and_then(|r| r[0].as_u64()))
    }
    // Replay one bounded UTC range, without loading the whole archive into RAM.
    pub(crate) fn minute_range(&self, symbol: &str, start: u64, end: u64) -> Res<Vec<V>> {
        if !valid_symbol(symbol) || end <= start || end - start > DAY {
            return Err("Sai khoảng phát lại".into());
        }
        let mut rows = vec![];
        for day in start / DAY..=(end - 1) / DAY {
            let path = self.market_path(symbol, day * DAY, "m1")?;
            if path.try_exists().map_err(io)? {
                rows.extend(
                    read(&path)?
                        .into_iter()
                        .filter(|r| r[0].as_u64().is_some_and(|t| t >= start && t < end)),
                );
            }
        }
        Ok(rows)
    }
    // Read only a bounded page. The caller paginates on UTC candle boundaries.
    // Lower resolution archives are never expanded into artificial minute bars.
    // Count only minutes physically present. Do not fill missing prices,
    // infer trading sessions, or equate a mark candle with funding settlement.
    pub(crate) fn minute_coverage(&self, symbol: &str, r: &V) -> Res<V> {
        let from = r["from"].as_u64().ok_or("Thiếu mốc đầu")?;
        let to = r["to"].as_u64().ok_or("Thiếu mốc cuối")?;
        if from >= to || to > 100_000_000_000 || to - from > 7 * DAY
            || !from.is_multiple_of(60) || !to.is_multiple_of(60) || !valid_symbol(symbol) {
            return Err("Sai khoảng kiểm tra M1".into());
        }
        let mut cursor = from;
        let mut gaps = vec![];
        let mut rows = 0;
        let mut marks = 0;
        let mut settled = 0;
        let mut clear = 0;
        let mut first = None;
        for i in from / DAY..=(to - 1) / DAY {
            let path = self.market_path(symbol, i * DAY, "m1")?;
            if !path.try_exists().map_err(io)? { continue; }
            for bar in read(&path)? {
                let at = bar[0].as_u64().ok_or("Sai thời gian M1")?;
                if !(from..to).contains(&at) { continue; }
                if at < cursor || at / DAY != i || !at.is_multiple_of(60) {
                    return Err("M1 bị trùng hoặc sai thứ tự".into());
                }
                first.get_or_insert(at);
                if at > cursor { gaps.push([cursor, at]); }
                rows += 1;
                cursor = at + 60;
                if symbol.starts_with("um_") && valid_mark(&bar[7]) {
                    marks += 1;
                    if let Some(price) = bar[7][5].as_f64() {
                        if price > 0. { settled += 1; } else { clear += 1; }
                    }
                }
            }
        }
        if cursor < to { gaps.push([cursor, to]); }
        Ok(json!({"from":from,"to":to,"first":first,"through":first.map(|_|cursor),
            "rows":rows,"marks":marks,"settled":settled,"clear":clear,"gaps":gaps}))
    }

    pub(crate) fn chart_page(&self, symbol: &str, request: &V) -> Res<V> {
        let from = request["from"].as_u64().ok_or("Thiếu ngày đầu")?;
        let to = request["to"].as_u64().ok_or("Thiếu ngày cuối")?;
        let frame = request["frame"]
            .as_u64()
            .filter(|n| {
                matches!(
                    *n,
                    60 | 180
                        | 300
                        | 900
                        | 1800
                        | 3600
                        | 7200
                        | 14400
                        | 21600
                        | 43200
                        | 86400
                        | 259200
                        | 604800
                )
            })
            .ok_or("Sai khung xem")?;
        let shift = if frame == 604800 { 345600 } else { 0 };
        if !valid_symbol(symbol)
            || from < shift
            || to <= from
            || to > 100_000_000_000
            || to - from > 210 * DAY
            || to - from > frame * 20000
            || (from - shift) % frame != 0
            || (to - shift) % frame != 0
        {
            return Err("Sai khoảng xem biểu đồ".into());
        }
        #[derive(Default)]
        struct Bucket {
            first: u64,
            end: u64,
            seconds: u64,
            open: f64,
            high: f64,
            low: f64,
            close: f64,
            vol: f64,
            buy: f64,
        }
        let mut output = std::collections::BTreeMap::<u64, Bucket>::new();
        let ex = symbol.starts_with("ex");
        let mut sources = vec![];
        for (ext, step, span) in [
            ("m1", 60, DAY),
            ("m5", 300, 30 * DAY),
            ("m15", 900, 30 * DAY),
            ("h1", 3600, 30 * DAY),
        ] {
            if frame % step != 0 || (!ex && step != 60) {
                continue;
            }
            let mut used = false;
            for i in from / span..=(to - 1) / span {
                let path = self.market_path(symbol, i * span, ext)?;
                if !path.try_exists().map_err(io)? {
                    continue;
                }
                for row in read(&path)? {
                    let t = row[0].as_u64().ok_or("Sai thời gian nến")?;
                    if t < from || t >= to {
                        continue;
                    }
                    let at = from + (t - from) / frame * frame;
                    let v = output.entry(at).or_default();
                    let num = |j: usize| row[j].as_f64().ok_or("Lỗi số liệu nến");
                    if t % step != 0 || (v.seconds > 0 && t < v.end && t + step > v.first) {
                        return Err("Kho nến trùng thời gian".into());
                    }
                    if v.seconds == 0 || t < v.first {
                        v.first = t;
                        v.open = num(1)?;
                    }
                    if v.seconds == 0 || t >= v.end {
                        v.end = t + step;
                        v.close = num(4)?;
                    }
                    v.high = v.high.max(num(2)?);
                    v.low = if v.seconds == 0 {
                        num(3)?
                    } else {
                        v.low.min(num(3)?)
                    };
                    if !ex {
                        v.vol += num(5)?;
                        v.buy += num(6)?;
                    }
                    v.seconds += step;
                    used = true;
                }
            }
            if used {
                sources.push(step);
            }
        }
        let mut partial = vec![];
        let bars: Vec<_> = output
            .into_iter()
            .map(|(time, v)| {
                if v.seconds != frame {
                    partial.push(time);
                }
                if ex {
                    json!([time, v.open, v.high, v.low, v.close])
                } else {
                    json!([time, v.open, v.high, v.low, v.close, v.vol, v.buy])
                }
            })
            .collect();
        Ok(json!({"bars":bars,"partial":partial,"sources":sources}))
    }
    pub(crate) fn minute_tail(&self, symbol: &str) -> Res<V> {
        let mut blocks = self.minute_blocks()?;
        blocks.retain(|x| x["symbol"] == symbol && x["interval"] == "m1");
        blocks.sort_by_key(|x| x["day"].as_u64());
        let mut tail = vec![];
        for b in blocks.iter().rev() {
            let path = self.root.join(b["id"].as_str().ok_or("M1")?);
            tail.extend(read(&path)?.into_iter().rev().take(50000 - tail.len()));
            if tail.len() == 50000 {
                break;
            }
        }
        tail.reverse();
        Ok(V::Array(tail))
    }
    pub(crate) fn erase_minutes(&self, symbol: &str) -> Res<()> {
        for b in self
            .minute_blocks()?
            .iter()
            .filter(|b| b["symbol"] == symbol)
        {
            fs::remove_file(self.root.join(b["id"].as_str().ok_or("M1")?)).map_err(io)?
        }
        Ok(())
    }
    pub(crate) fn append_minutes(
        &self,
        symbol: &str,
        start: u64,
        until: u64,
        rows: &[V],
        quota: u64,
        active: &str,
    ) -> Res<u64> {
        self.write_candles(symbol, start..until, rows, quota, active, None)
    }
    pub(crate) fn write_candles(
        &self,
        symbol: &str,
        range: std::ops::Range<u64>,
        rows: &[V],
        quota: u64,
        active: &str,
        archive: Option<u64>,
    ) -> Res<u64> {
        let start = range.start;
        let until = range.end;
        let step = archive.unwrap_or(60);
        let ext = match step {
            60 => "m1",
            300 => "m5",
            900 => "m15",
            3600 => "h1",
            _ => return Err("Sai độ dài nến".into()),
        };
        let span = if step == 60 { DAY } else { DAY * 30 };
        if !valid_symbol(symbol)
            || rows.is_empty()
            || rows.len() > 1000
            || !start.is_multiple_of(60)
        {
            return Err("Thiếu nến M1".into());
        }
        let mut blocks = std::collections::BTreeMap::<u64, Vec<V>>::new();
        let ex = symbol.starts_with("ex");
        let mut next = start;
        for row in rows {
            let a = row
                .as_array()
                .filter(|v| v.len() == if ex { 5 } else { 7 } || (symbol.starts_with("um_") && v.len()==8 && valid_mark(&v[7])))
                .ok_or("Sai nến M1")?;
            let t = a[0]
                .as_u64()
                .filter(|t| {
                    (*t == next || ((ex || archive.is_some()) && *t > next))
                        && *t < until
                        && *t % step == 0
                })
                .ok_or("Đứt chuỗi M1")?;
            let n: Vec<_> = a[1..a.len().min(7)]
                .iter()
                .filter_map(|v| v.as_f64().filter(|x| *x >= 0.0 && *x < 1e20))
                .collect();
            if n.len() != (if ex { 4 } else { 6 })
                || n[2] <= 0.0
                || n[2] > n[0].min(n[3])
                || n[1] < n[0].max(n[3])
                || (!ex && n[5] > n[4])
            {
                return Err("Sai OHLCV".into());
            }
            blocks.entry(t / span * span).or_default().push(row.clone());
            next = t + step
        }
        self.make_space(quota, 524288, active)?;
        for (day, add) in blocks {
            let dest = self.market_path(symbol, day, ext)?;
            let mut data = if dest.try_exists().map_err(io)? {
                read(&dest)?
            } else {
                vec![]
            };
            for candle in add {
                let at = candle[0].as_u64().ok_or("Sai phút")?;
                match data.binary_search_by_key(&at, |x| x[0].as_u64().unwrap_or(0)) {
                    Ok(i) if data[i] != candle => return Err("Nến nguồn thay đổi".into()),
                    Ok(_) => (),
                    Err(i) => data.insert(i, candle),
                }
            }
            let tmp = dest.with_extension(format!(
                "{}.{}.tmp",
                std::process::id(),
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .map_err(|_| "Đồng hồ")?
                    .as_nanos()
            ));
            let mut f = OpenOptions::new()
                .create_new(true)
                .write(true)
                .mode(0o600)
                .open(&tmp)
                .map_err(io)?;
            let result = f
                .write_all(&serde_json::to_vec(&data).map_err(|_| "M1")?)
                .and_then(|_| f.sync_all())
                .and_then(|_| fs::rename(&tmp, &dest));
            if let Err(e) = result {
                let _ = fs::remove_file(tmp);
                return Err(io(e));
            }
            File::open(dest.parent().ok_or("Thiếu thư mục")?)
                .and_then(|f| f.sync_all())
                .map_err(io)?;
        }
        Ok(next)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn tiny_quota_removes_oldest_day_and_preserves_newest() {
        let _guard = STORE_PROCESS_TEST.lock().unwrap();
        let dir = std::env::temp_dir().join(format!(
            "trace-small-store-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&dir).unwrap();
        let store = Store::new(&dir).unwrap();
        let newer = dir.join("bn-BTCUSDT-1704153600.m1");
        let older = dir.join("bn-BTCUSDT-1704067200.m1");
        fs::write(&newer, "[[1704153600,1,2,1,2,4,3]]").unwrap();
        fs::write(&older, "[[1704067200,1,2,1,2,4,3]]").unwrap();
        let cap = store.used().unwrap();
        assert!(cap < 1_000_000);
        store.make_space(cap, 10, "").unwrap();
        assert!(!older.exists() && newer.exists());
        drop(store);
        assert_eq!(
            Store::new(&dir).unwrap().minute_tail("BTCUSDT").unwrap()[0][0],
            1704153600
        );
        fs::remove_dir_all(dir).unwrap();
    }
}

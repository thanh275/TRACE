//! Private, source-specific capture. Only validated wire commands enter a file.
//! A batch is durable at each poll. Broken tails never become replay frames.
use super::{json, now, Engine, R, V};
use std::{
    fs::{File, OpenOptions},
    io::{BufRead, BufReader, BufWriter, Read, Write},
    os::unix::fs::OpenOptionsExt,
    path::Path,
};

pub fn iso(id: &str) -> R<String> {
    let time =
        chrono::DateTime::from_timestamp_millis(id.parse().map_err(|_| "TIME")?).ok_or("TIME")?;
    Ok(time.to_rfc3339_opts(chrono::SecondsFormat::Millis, true))
}
const LINE: u64 = 2_100_000;
pub(super) struct Capture {
    file: BufWriter<File>,
    index: File,
    segment: coverage::Segment,
    counters: [u64; 5],
    written: u64,
    left: u64,
    first: u64,
    last: u64,
    n: u64,
}
impl Capture {
    pub(super) fn begin(path: &Path, limit: u64) -> R<Self> {
        let file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(path)
            .map_err(|_| "ARCHIVE_CREATE")?;
        let index = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(path.with_extension("m3cov"))
            .map_err(|_| "ARCHIVE_INDEX")?;
        let first = now();
        Ok(Self {
            file: BufWriter::new(file),
            index,
            segment: coverage::Segment {
                start: first,
                ..Default::default()
            },
            counters: [0; 5],
            written: 0,
            left: limit.saturating_sub(196608),
            first,
            last: first,
            n: 0,
        })
    }
    pub(super) fn append(&mut self, at: u64, line: &str, e: &Engine) -> R<()> {
        use std::io::Seek;
        let counts = [e.traded, e.tickers, e.updates, e.gap_count, e.resets];
        if line == "reset" {
            self.segment.disrupt(at, 7)
        }
        if counts[0] != self.counters[0] {
            self.segment.observe(at, 0, e.last_trade)
        }
        if counts[1] != self.counters[1] {
            if let Some((u, _)) = e.quote {
                self.segment.observe(at, 1, u)
            }
        }
        if counts[2] != self.counters[2] {
            if let Some(b) = &e.book {
                self.segment.observe(at, 2, b.seq)
            }
        }
        if counts[3] != self.counters[3] {
            self.segment.disrupt(at, 1)
        }
        if counts[4] != self.counters[4] {
            self.segment.disrupt(at, 4)
        }
        self.counters = counts;
        if at < self.last || at - self.first > 4_200_000 {
            return Err("ARCHIVE_CLOCK");
        }
        self.n += 1;
        self.last = at;
        let data = format!("{} {} {} {}\n", self.n, self.first, at, line);
        if data.len() as u64 > LINE {
            return Err("ARCHIVE_SIZE");
        }
        self.left = self
            .left
            .checked_sub(data.len() as u64)
            .ok_or("ARCHIVE_QUOTA")?;
        self.file
            .write_all(data.as_bytes())
            .map_err(|_| "ARCHIVE_WRITE")?;
        self.written += data.len() as u64;
        if line == "poll" {
            self.file
                .flush()
                .and_then(|_| self.file.get_ref().sync_data())
                .map_err(|_| "ARCHIVE_SYNC")?;
            self.segment.mask = e.mask;
            self.segment.tick = e.tick;
            self.segment.end = at;
            self.segment.usable = e.mismatch == 0 && e.bad == 0 && e.fault.is_none();
            let buf = self.segment.technical(self.written).to_string();
            if buf.len() > 196608 {
                return Err("ARCHIVE_INDEX");
            }
            self.index
                .rewind()
                .and_then(|_| self.index.write_all(buf.as_bytes()))
                .and_then(|_| self.index.set_len(buf.len() as u64))
                .and_then(|_| self.index.sync_data())
                .map_err(|_| "ARCHIVE_INDEX")?;
        }
        Ok(())
    }
}
pub mod coverage;
pub mod liquidity;
pub mod registration;
pub(super) mod recent;
pub mod settlement;
mod signals;
pub mod ranking;
pub fn replay(file: File, at: u64) -> R<V> {
    inspect(file, at).map(|x| x.0)
}
pub fn inspect(file: impl Read, at: u64) -> R<(V, coverage::Segment)> {
    inspect_mode(file, at, false,false)
}
pub fn inspect_for_score(file: File) -> R<(V, coverage::Segment)> {
    inspect_mode(file, 4_200_000, true,false)
}
pub fn inspect_for_paper(file:impl Read)->R<(V,coverage::Segment)>{inspect_mode(file,4_200_000,false,true)}
fn inspect_mode(file: impl Read, at: u64, retain_bids: bool, retain_events:bool) -> R<(V, coverage::Segment)> {
    let mut segment = coverage::Segment::default();
    let mut input = BufReader::new(file);
    let mut engine = Engine::default();
    let (mut n, mut origin, mut previous, mut through) = (0, 0, 0, 0);
    let mut frame = V::Null;
    let mut series: Vec<V> = vec![];
    let mut partial = false;
    let mut more = false;
    let mut bars = std::collections::BTreeMap::<u64, [i64; 6]>::new();
    let mut quotes = std::collections::BTreeMap::new();
    let mut mids = std::collections::BTreeMap::new();
    let mut breaks = vec![];
    let mut recorded = 0;
    let mut buf = String::new();
    loop {
        buf.clear();
        let len = (&mut input)
            .take(LINE)
            .read_line(&mut buf)
            .map_err(|_| "ARCHIVE_READ")?;
        if len == 0 {
            break;
        }
        if !buf.ends_with('\n') {
            partial = true;
            break;
        }
        let mut parts = buf.trim_end().splitn(4, ' ');
        let mut number = || {
            parts
                .next()
                .and_then(|v| v.parse::<u64>().ok())
                .ok_or("ARCHIVE_FORMAT")
        };
        let (seq, start, ms) = (number()?, number()?, number()?);
        if n == 0 {
            origin = start
        }
        if start != origin
            || ms < origin
            || ms < previous
            || ms - origin > 4_200_000
            || seq != n + 1
        {
            return Err("ARCHIVE_SEQUENCE");
        }
        let elapsed = ms - origin;
        if elapsed > at {
            more = true;
            break;
        }
        let line = parts.next().ok_or("ARCHIVE_FORMAT")?;
        if n == 0 && !line.starts_with("init ") {
            return Err("ARCHIVE_SCOPE");
        }
        engine.clock_ms = ms;
        n += 1;
        previous = ms;
        match line {
            "poll" => {
                frame = engine.report();
                through = elapsed;
                recorded = n;
                let last = frame["last_price"].as_i64();
                let mid = frame["quote"][0]
                    .as_i64()
                    .zip(frame["quote"][2].as_i64())
                    .map(|(b, a)| (a + b) / 2);
                let p = if engine.mask & 1 != 0 { last } else { mid };
                let point = json!([elapsed, p, frame["ready"]]);
                if series
                    .last()
                    .and_then(|v| v[0].as_u64())
                    .is_some_and(|x| x / 1000 == elapsed / 1000)
                {
                    series.pop();
                }
                series.push(point);
            }
            "reset" => {
                segment.disrupt(ms, 7);
                breaks.push(elapsed / 1000);
                engine.reset()
            }
            _ => {
                let (cmd, raw) = line.split_once(' ').ok_or("ARCHIVE_FORMAT")?;
                let count = engine.traded;
                let quote_count = engine.tickers;
                let (depth, gaps, resets) = (engine.updates, engine.gap_count, engine.resets);
                engine.input(cmd, raw)?;
                if resets != engine.resets {
                    segment.disrupt(ms, 4)
                }
                if depth != engine.updates {
                    if let Some(book) = &engine.book {
                        segment.observe(ms, 2, book.seq)
                    }
                }
                if gaps != engine.gap_count {
                    segment.disrupt(ms, 1)
                }
                if engine.tickers > quote_count {
                    let (seq, q) = engine.quote.ok_or("ARCHIVE_QUOTE")?;
                    segment.observe(ms, 1, seq);
                    if retain_events {segment.events.entry(ms/1000).or_default().push((ms,q));}
                    if retain_bids {
                        // Only a new low can be the first crossing of a fixed stop.
                        let lows = segment.bids.entry(ms / 1000).or_default();
                        if lows.last().is_none_or(|a| q[0] < a[0]) {
                            lows.push([q[0], q[1]])
                        }
                    }
                    segment.prices.entry(ms / 1000).or_default().quote = Some(q);
                    quotes.insert(elapsed / 1000, q);
                    // Twice the midpoint preserves half-ticks exactly.
                    mids.insert(
                        elapsed / 1000,
                        q[0].checked_add(q[2]).ok_or("ARCHIVE_PRICE")?,
                    );
                }
                if engine.traded > count {
                    segment.observe(ms, 0, engine.last_trade);
                    let (_, p, q, sell) = engine.trades[&engine.last_trade];
                    segment.prices.entry(ms / 1000).or_default().last = Some(p);
                    let b = bars.entry(elapsed / 1000).or_insert([p, p, p, p, 0, 0]);
                    b[1] = b[1].max(p);
                    b[2] = b[2].min(p);
                    b[3] = p;
                    let i = if sell { 5 } else { 4 };
                    b[i] = b[i].checked_add(q).ok_or("ARCHIVE_SIZE")?;
                }
            }
        }
    }
    if recorded == 0 {
        return Err("ARCHIVE_EMPTY");
    }
    // The frame is as of the last poll. Never use uncommitted trades after it.
    let quotes: Vec<_> = quotes
        .into_iter()
        .filter(|(s, _)| (*s + 1) * 1000 <= through)
        .map(|(s, q)| json!([s, q]))
        .collect();
    let mids: Vec<_> = mids
        .into_iter()
        .filter(|(s, _)| (*s + 1) * 1000 <= through)
        .map(|(s, twice)| json!([s, twice]))
        .collect();
    let bars: Vec<_> = bars
        .into_iter()
        .filter(|(s, _)| (*s + 1) * 1000 <= through)
        .map(|(s, b)| json!([s, b]))
        .collect();
    segment.start = origin;
    segment.end = origin + through;
    segment.mask = engine.mask;
    segment.tick = engine.tick;
    segment.usable = !partial && !more && recorded == n && engine.mismatch == 0 && engine.bad == 0;
    Ok((
        json!({"source":"BINANCE_SPOT","symbol":"BTCUSDT","origin":origin,"at":through,
      "records":recorded,"partial":partial||!more&&recorded!=n,"more":more,
      "frame":frame,"points":series,"bars":bars,"quotes":quotes,"mid_twice":mids,"breaks":breaks,"basis":"receipt_ms","live":false}),
        segment,
    ))
}

/// One observation per closed receipt second. Only pairs with every
/// intervening second observed qualify. A pair is not an independent trial.
#[derive(Default)]
struct Coverage {
    runs: Vec<u64>,
    next: Option<u64>,
}
impl Coverage {
    fn push(&mut self, s: u64) {
        if self.next != Some(s) {
            self.runs.push(0)
        }
        *self.runs.last_mut().unwrap() += 1;
        self.next = Some(s + 1);
    }
    fn pairs(&self, h: u64) -> u64 {
        self.runs.iter().map(|n| n.saturating_sub(h)).sum()
    }
}
pub fn readiness(data: &V) -> R<V> {
    let frame = &data["frame"];
    let stats = &frame["stats"];
    let mask = frame["mask"].as_u64().ok_or("Thiếu kênh")?;
    if data["partial"] != false
        || data["more"] != false
        || frame["ready"] != true
        || mask & 3 == 0
        || ["resets", "mismatch", "invalid"]
            .iter()
            .any(|k| stats[*k] != 0)
    {
        return Err("Cần phiên hoàn chỉnh, đồng bộ, có kênh khớp hoặc Bid/Ask");
    }
    let trade = mask & 1 != 0 && stats["gap_count"] == 0 && stats["repaired"] == 0;
    let mid = mask & 2 != 0;
    let mut streams = std::collections::BTreeMap::<u64, u8>::new();
    for (name, enabled, bit) in [("bars", trade, 1), ("mid_twice", mid, 2)] {
        if enabled {
            for bar in data[name].as_array().ok_or("Thiếu chuỗi")? {
                let s = bar[0].as_u64().ok_or("Thiếu giây")?;
                *streams.entry(s).or_default() |= bit;
            }
        }
    }
    // A feed reset can occur inside one second, even without a depth
    // subscription. Exclude that second to prevent bridging a disconnect.
    for s in data["breaks"]
        .as_array()
        .ok_or("Thiếu trạng thái kết nối")?
    {
        streams.remove(&s.as_u64().ok_or("Sai mốc ngắt")?);
    }
    let mut trades = Coverage::default();
    let mut mids = Coverage::default();
    let mut both = Coverage::default();
    for (s, bits) in streams {
        if bits & 1 != 0 {
            trades.push(s)
        }
        if bits & 2 != 0 {
            mids.push(s)
        }
        if bits == 3 {
            both.push(s)
        }
    }
    let horizons:Vec<_>=crate::evaluation::HORIZONS_S.into_iter().map(|seconds|{
        json!({"seconds":seconds,"pairs":trade.then(||trades.pairs(seconds)),
            "mid":mid.then(||mids.pairs(seconds)),"common":(mid&&trade).then(||both.pairs(seconds))})
    }).collect();
    Ok(json!({"horizons":horizons,"trained":false,"trade_gap":mask&1!=0&&!trade}))
}

#[cfg(test)]
mod readiness_tests {
    use super::*;
    #[test]
    fn targets_do_not_cross_gaps_or_include_incomplete_tails() {
        let bars: Vec<_> = (0..301).chain(302..602).map(|s| json!([s])).collect();
        let mut d = json!({"frame":{"ready":true,"mask":3,"stats":{"invalid":0,"gap_count":0,"resets":0,"mismatch":0,"repaired":0}},
            "partial":false,"more":false,"bars":bars,"breaks":[],"mid_twice":[[0],[1],[3],[4],[5],[301],[302]]});
        let v = readiness(&d).unwrap();
        let h = v["horizons"].as_array().unwrap();
        assert_eq!(h.iter().find(|a| a["seconds"] == 300).unwrap()["pairs"], 1);
        assert_eq!(h.len(), 17);
        assert_eq!(h.iter().find(|a| a["seconds"] == 60).unwrap()["pairs"], 481);
        assert_eq!(h[0]["common"], 3);
        assert_eq!(h[0]["mid"], 4);
        d["breaks"] = json!([1]);
        assert_eq!(readiness(&d).unwrap()["horizons"][0]["mid"], 3);
        d["breaks"] = json!([]);
        d["partial"] = json!(true);
        assert!(readiness(&d).is_err());
        d["partial"] = json!(false);
        d["frame"]["stats"]["gap_count"] = json!(1);
        let v = readiness(&d).unwrap();
        assert!(v["horizons"][0]["pairs"].is_null());
        assert_eq!(v["horizons"][0]["mid"], 4);
        assert!(v["horizons"][0]["common"].is_null());
    }
}

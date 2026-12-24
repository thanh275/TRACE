//! TRACE M3. Public BTCUSDT Spot only. Optional local journal, no account or trading API.
pub mod journal;
use serde_json::{json, Value as V};
use std::{
    collections::{BTreeMap as Map, VecDeque},
    time::{SystemTime, UNIX_EPOCH},
};
type R<T> = Result<T, &'static str>;
type Levels = Map<i64, i64>;
type Quote = [i64; 4];
type Trade = (u64, i64, i64, bool);
fn id(v: &V) -> R<u64> {
    v.as_u64()
        .filter(|n| *n > 0 && *n < i64::MAX as u64)
        .ok_or("ID")
}
fn fixed(v: &V, zero: bool) -> R<i64> {
    let s = v.as_str().ok_or("DECIMAL")?;
    let (a, b) = s.split_once('.').unwrap_or((s, ""));
    if a.is_empty()
        || a.len() > 9
        || b.len() > 8
        || s.ends_with('.')
        || !a.bytes().chain(b.bytes()).all(|x| x.is_ascii_digit())
    {
        return Err("DECIMAL");
    }
    let n = format!("{a}{b:0<8}")
        .parse::<i64>()
        .map_err(|_| "DECIMAL")?;
    if n == 0 && !zero {
        return Err("ZERO");
    }
    Ok(n)
}
fn price(v: &V, tick: i64) -> R<i64> {
    let p = fixed(v, false)?;
    if tick <= 0 || p % tick != 0 {
        return Err("TICK");
    }
    Ok(p)
}
fn levels(v: &V, tick: i64, zero: bool) -> R<Levels> {
    let mut out = Map::new();
    let rows = v.as_array().ok_or("ROWS")?;
    if rows.len() > 7500 {
        return Err("SIZE");
    }
    for row in rows {
        if row.as_array().map(Vec::len) != Some(2)
            || out
                .insert(price(&row[0], tick)?, fixed(&row[1], zero)?)
                .is_some()
        {
            return Err("LEVEL");
        }
    }
    Ok(out)
}
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}
fn stamp(v: &V) -> R<u64> {
    let n = id(v)?;
    if !(1_000_000_000_000..10_000_000_000_000).contains(&n) {
        return Err("TIME_UNIT");
    }
    Ok(n)
}
#[derive(Default)]
struct Book {
    seq: u64,
    bids: Levels,
    asks: Levels,
    floor: i64,
    ceiling: i64,
}
impl Book {
    fn load(v: &V, tick: i64) -> R<Self> {
        let bids = levels(&v["bids"], tick, false)?;
        let asks = levels(&v["asks"], tick, false)?;
        let floor = *bids.keys().next().ok_or("EMPTY")?;
        let ceiling = *asks.keys().next_back().ok_or("EMPTY")?;
        let book = Self {
            seq: id(&v["lastUpdateId"])?,
            bids,
            asks,
            floor,
            ceiling,
        };
        book.top()?;
        Ok(book)
    }
    fn top(&self) -> R<Quote> {
        let (&b, &q) = self.bids.last_key_value().ok_or("THIN")?;
        let (&a, &w) = self.asks.first_key_value().ok_or("THIN")?;
        if b >= a {
            return Err("CROSS");
        }
        Ok([b, q, a, w])
    }
    fn apply(&mut self, v: &V, tick: i64) -> R<bool> {
        let u = id(&v["u"])?;
        let first = id(&v["U"])?;
        if first > u {
            return Err("RANGE");
        }
        if u <= self.seq {
            return Ok(false);
        }
        if first > self.seq + 1 {
            return Err("GAP");
        }
        for (side, updates, bid) in [
            (&mut self.bids, &v["b"], true),
            (&mut self.asks, &v["a"], false),
        ] {
            for (p, q) in levels(updates, tick, true)? {
                if (bid && p < self.floor) || (!bid && p > self.ceiling) {
                    continue;
                }
                if q == 0 {
                    side.remove(&p);
                } else {
                    side.insert(p, q);
                }
            }
            if side.len() < 10 {
                return Err("THIN");
            }
        }
        self.top()?;
        self.seq = u;
        Ok(true)
    }
}
#[derive(Default)]
struct Engine {
    clock_ms: u64,
    mask: u8,
    tick: i64,
    quote: Option<(u64, Quote)>,
    book: Option<Book>,
    pending: VecDeque<V>,
    synced: bool,
    quotes: Map<u64, Quote>,
    tops: Map<u64, Quote>,
    matches: u64,
    mismatch: u64,
    tickers: u64,
    updates: u64,
    snaps: u64,
    gaps: u64,
    resets: u64,
    old: u64,
    bad: u64,
    trades: Map<u64, Trade>,
    holes: VecDeque<(u64, u64)>,
    repaired: u64,
    backfilled_buy: i128,
    backfilled_sell: i128,
    gap_count: u64,
    last_trade: u64,
    traded: u64,
    buy: i128,
    sell: i128,
    missing: u64,
    dupes: u64,
    overlap: u64,
    trade_live: bool,
    last_seen: [u64; 3],
    fault: Option<&'static str>,
    last_gap: Option<&'static str>,
    process_us: [u64; 24],
}
impl Engine {
    fn time(&self)->u64 { if self.clock_ms==0 {now()} else {self.clock_ms} }
    fn invalidate(&mut self, why: &'static str) {
        self.book = None;
        self.synced = false;
        self.pending.clear();
        self.tops.clear();
        self.resets += 1;
        self.last_gap = Some(why);
        if why == "GAP" {
            self.gaps += 1
        }
    }
    fn reset(&mut self) {
        self.quote = None;
        self.quotes.clear();
        self.trade_live = false;
        self.last_seen = [0; 3];
        if self.mask & 4 != 0 {
            self.invalidate("RECONNECT")
        }
    }
    fn compare(&mut self, seq: u64, q: Quote, is_quote: bool) {
        if self.mask & 6 != 6 {
            return;
        }
        let (own, other) = if is_quote {
            (&mut self.quotes, &mut self.tops)
        } else {
            (&mut self.tops, &mut self.quotes)
        };
        if let Some(peer) = other.remove(&seq) {
            if peer == q {
                self.matches += 1
            } else {
                self.mismatch += 1
            }
        } else {
            own.insert(seq, q);
            if own.len() > 4096 {
                own.pop_first();
            }
        }
    }
    fn update(&mut self, v: &V) -> R<()> {
        let book = self.book.as_mut().ok_or("NO_BOOK")?;
        match book.apply(v, self.tick) {
            Ok(true) => {
                self.synced = true;
                self.updates += 1;
                let seq = book.seq;
                let q = book.top()?;
                self.compare(seq, q, false);
                self.last_seen[2] = self.time();
            }
            Ok(false) => self.old += 1,
            Err(why @ ("GAP" | "THIN" | "CROSS")) => {
                self.invalidate(why);
                self.pending.push_back(v.clone());
            }
            Err(e) => return Err(e),
        }
        Ok(())
    }
    fn snapshot(&mut self, v: &V) -> R<()> {
        if self.mask & 4 == 0 || self.book.is_some() || self.pending.is_empty() {
            return Err("UNSOLICITED");
        }
        let book = Book::load(v, self.tick)?;
        self.snaps += 1;
        if book.seq < id(&self.pending[0]["U"])? {
            self.last_gap = Some("OLD_SNAPSHOT");
            return Ok(());
        }
        self.book = Some(book);
        while let Some(ev) = self.pending.pop_front() {
            self.update(&ev)?;
            if self.book.is_none() {
                break;
            }
        }
        Ok(())
    }
    fn event(&mut self, msg: &V) -> R<()> {
        let d = &msg["data"];
        if d["s"] != "BTCUSDT" {
            return Err("SYMBOL");
        }
        match msg["stream"].as_str() {
            Some("btcusdt@bookTicker") if self.mask & 2 != 0 => {
                let u = id(&d["u"])?;
                let q = [
                    price(&d["b"], self.tick)?,
                    fixed(&d["B"], false)?,
                    price(&d["a"], self.tick)?,
                    fixed(&d["A"], false)?,
                ];
                if q[0] >= q[2] {
                    return Err("CROSS");
                }
                if let Some((last, old)) = self.quote {
                    if u == last && old != q {
                        return Err("CONFLICT");
                    }
                    if u <= last {
                        self.old += 1;
                        return Ok(());
                    }
                }
                self.quote = Some((u, q));
                self.tickers += 1;
                self.compare(u, q, true);
                self.last_seen[1] = self.time();
            }
            Some("btcusdt@depth@100ms") if self.mask & 4 != 0 && d["e"] == "depthUpdate" => {
                if stamp(&d["E"])?.abs_diff(self.time()) > 30000 {
                    return Err("STALE");
                }
                if id(&d["U"])? > id(&d["u"])? {
                    return Err("RANGE");
                }
                if self.book.is_some() {
                    self.update(d)?;
                } else {
                    if self.pending.len() >= 256 {
                        return Err("BACKLOG");
                    }
                    self.pending.push_back(d.clone())
                }
            }
            Some("btcusdt@trade") if self.mask & 1 != 0 && d["e"] == "trade" => {
                let seq = id(&d["t"])?;
                let t = stamp(&d["T"])?;
                let p = price(&d["p"], self.tick)?;
                let q = fixed(&d["q"], false)?;
                let maker = d["m"].as_bool().ok_or("MAKER")?;
                if t.abs_diff(self.time()) > 30000 {
                    return Err("STALE");
                }
                if seq <= self.last_trade {
                    if self.trades.get(&seq) != Some(&(t, p, q, maker)) {
                        return Err("CONFLICT");
                    }
                    self.dupes += 1;
                    return Ok(());
                }
                if self.last_trade > 0 {
                    let missed = seq - self.last_trade - 1;
                    if missed > 0 {
                        self.gap_count += 1;
                        self.missing += missed;
                        if self.holes.len() >= 64 {
                            self.holes.pop_front();
                        }
                        self.holes.push_back((self.last_trade, seq));
                    }
                }
                self.trades.insert(seq, (t, p, q, maker));
                if self.trades.len() > 4096 {
                    self.trades.pop_first();
                }
                self.last_trade = seq;
                self.traded += 1;
                if maker {
                    self.sell += q as i128
                } else {
                    self.buy += q as i128
                }
                self.last_seen[0] = self.time();
                self.trade_live = true;
            }
            _ => return Err("CHANNEL"),
        }
        Ok(())
    }
    fn history(&mut self, rows: &V, repair: bool) -> R<()> {
        if self.mask & 1 == 0 {
            return Err("CHANNEL");
        }
        let mut count = 0;
        let mut recent = Map::new();
        let mut prev = 0;
        let rows = rows.as_array().ok_or("ROWS")?;
        if rows.len() > 500 {
            return Err("SIZE");
        }
        for r in rows {
            let seq = id(&r["id"])?;
            if seq <= prev {
                return Err("SEQUENCE");
            }
            prev = seq;
            let peer = (
                stamp(&r["time"])?,
                price(&r["price"], self.tick)?,
                fixed(&r["qty"], false)?,
                r["isBuyerMaker"].as_bool().ok_or("MAKER")?,
            );
            recent.insert(seq, peer);
            if let Some(t) = self.trades.get(&seq) {
                if &peer != t {
                    return Err("HISTORY_CONFLICT");
                }
                count += 1
            }
        }
        if !repair {
            self.overlap = count;
            return Ok(());
        }
        // Only bridge a complete bounded interval with both observed endpoints verified.
        // Late trades are kept out of the live sums and previous decisions.
        let mut pending = VecDeque::new();
        for &(lo, hi) in &self.holes {
            if hi - lo >= 500
                || !self.trades.contains_key(&lo)
                || !self.trades.contains_key(&hi)
                || recent.range(lo..=hi).count() as u64 != hi - lo + 1
            {
                pending.push_back((lo, hi));
                continue;
            }
            let first = recent[&lo].0;
            let last = recent[&hi].0;
            let mut time = first;
            if self.time().saturating_sub(first) > 86_400_000
                || recent.range(lo..=hi).any(|(_, r)| {
                    let bad = r.0 < time || r.0 > last;
                    time = r.0;
                    bad
                })
            {
                pending.push_back((lo, hi));
                continue;
            }
            for (_, (_, _, amount, maker)) in recent.range(lo + 1..hi) {
                if *maker {
                    self.backfilled_sell += *amount as i128
                } else {
                    self.backfilled_buy += *amount as i128
                }
                self.repaired += 1;
            }
        }
        self.holes = pending;
        Ok(())
    }
    fn report(&self) -> V {
        let ms = self.time();
        let age = self.last_seen.map(|n| {
            if n > 0 {
                Some(ms.saturating_sub(n))
            } else {
                None
            }
        });
        let active = |idx: usize| age[idx].is_some_and(|n| n < 10000) && self.fault.is_none();
        let q = self.quote.filter(|_| active(1)).map(|x| x.1);
        let book = self.book.as_ref().filter(|_| self.synced && active(2));
        let bid = book
            .map(|b| b.bids.iter().rev().take(10).collect::<Vec<_>>())
            .unwrap_or_default();
        let ask = book
            .map(|b| b.asks.iter().take(10).collect::<Vec<_>>())
            .unwrap_or_default();
        let ready = self.mask != 0
            && self.fault.is_none()
            && (self.mask & 1 == 0 || (self.trade_live && active(0)))
            && (self.mask & 2 == 0 || q.is_some())
            && (self.mask & 4 == 0 || book.is_some());
        let total: u64 = self.process_us.iter().sum();
        let percentiles = [50, 95, 99].map(|p| {
            if total == 0 {
                return 0;
            }
            let mut accum = 0;
            for (i, count) in self.process_us.iter().enumerate() {
                accum += count;
                if accum * 100 >= p * total {
                    return 1_u64 << i;
                }
            }
            0
        });
        json!({"ready":ready,"fault":self.fault,"need":self.book.is_none()&&!self.pending.is_empty(),
        "last_price":self.trades.get(&self.last_trade).filter(|_|self.trade_live && active(0)).map(|t|t.1),"quote":q,"bids":bid,"asks":ask,"age":age,"mask":self.mask,
        "stats":{"trades":self.traded,"quotes":self.tickers,"depth":self.updates,"snapshots":self.snaps,
        "matched":self.matches,"mismatch":self.mismatch,"gaps":self.gaps,"resets":self.resets,"old":self.old,
        "invalid":self.bad,"missing":self.missing,"duplicates":self.dupes,"overlap":self.overlap,
        "samples":total,"processing_us_upper":percentiles,"last_reset":self.last_gap,
        "repaired":self.repaired,"gap_count":self.gap_count},
        "buy":self.buy.to_string(),"sell":self.sell.to_string(),
        "extraBuy":self.backfilled_buy.to_string(),"extraSell":self.backfilled_sell.to_string()})
    }
    fn input(&mut self, cmd: &str, s: &str) -> R<()> {
        let v: V = serde_json::from_str(s).map_err(|_| "JSON")?;
        match cmd {
            "init" if self.mask == 0 => {
                self.tick = fixed(&v["tick"], false)?;
                let mask = id(&v["mask"])?;
                if mask > 7 {
                    return Err("MASK");
                }
                self.mask = mask as u8;
                Ok(())
            }
            "event" => self.event(&v),
            "snap" => self.snapshot(&v),
            "history" => self.history(&v, false),
            "repair" => self.history(&v, true),
            _ => Err("COMMAND"),
        }
    }
}
pub fn run_cli() {
    use std::io::{self, BufRead, Write};
    let mut e = Engine::default();
    let mut recent=journal::recent::Recent::default();
    let mut paper=match std::env::var_os("TRACE_SPOT_STATE"){
        Some(path)=>match journal::settlement::rehearsal::checkpoint::Stream::open(path.into()){Ok(x)=>Some(x),Err(_)=>return},
        None=>None
    };
    let args:Vec<_>=std::env::args_os().collect();
    let mut capture=if args.len()==4&&args[1]=="--capture"{
        let Some(limit)=args[3].to_str().and_then(|s|s.parse().ok()) else{return};
        let Ok(file)=journal::Capture::begin(std::path::Path::new(&args[2]),limit) else{return};
        Some(file)
    }else if args.len()==1 {None} else{return};
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines().map_while(Result::ok) {
        e.clock_ms=now();
        if line == "poll" {
            if let Some(writer)=capture.as_mut(){
                if e.fault.is_none(){
                    if let Err(err)=writer.append(e.clock_ms,&line,&e){e.fault=Some(err);}
                }
            }
            if let Some(s)=paper.as_mut(){if s.observe(&e,false).is_err(){return}}
            recent.advance(&e,false);
            let mut frame=e.report();
            if frame["ready"]==true{frame["closedRules"]=json!(recent.values(&e));}
            if writeln!(out, "{}", frame)
                .and_then(|_| out.flush())
                .is_err()
            {
                break;
            }
        } else if line == "reset" {
            e.reset();
            if let Some(s)=paper.as_mut(){if s.observe(&e,true).is_err(){return}}
            recent.advance(&e,true);
            if let Some(writer)=capture.as_mut(){
                if let Err(err)=writer.append(e.clock_ms,&line,&e){e.fault=Some(err);}
            }
        } else if e.fault.is_none() {
            let (cmd, val) = line.split_once(' ').unwrap_or(("", ""));
            let instant = std::time::Instant::now();
            if let Err(err) = e.input(cmd, val) {
                e.bad += 1;
                e.fault = Some(err);
                e.reset();
            }
            if e.fault.is_none(){
                if let Some(writer)=capture.as_mut(){
                    if let Err(err)=writer.append(e.clock_ms,&line,&e){e.fault=Some(err);}
                }
            }
            if let Some(s)=paper.as_mut(){if s.observe(&e,e.fault.is_some()).is_err(){return}}
            recent.advance(&e,e.fault.is_some());
            if cmd == "event" {
                let us = instant.elapsed().as_micros().max(1);
                let index = (128 - (us - 1).leading_zeros()).min(23);
                e.process_us[index as usize] += 1;
            }
        }
    }
}

mod replay;
pub(crate) use replay::sample;

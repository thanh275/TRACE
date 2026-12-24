use super::*;
use crate::market::Engine;
use std::{
    fs::{self, OpenOptions},
    io::Write,
    os::unix::fs::OpenOptionsExt,
    path::{Path, PathBuf},
};

pub fn read(path: &Path) -> Res<V> {
    let meta = fs::symlink_metadata(path).map_err(|_| "Thiếu trạng thái sổ")?;
    if !meta.is_file() || meta.len() > 32 * 1024 * 1024 {
        return Err("Trạng thái sổ không hợp lệ".into());
    }
    serde_json::from_slice(&fs::read(path).map_err(|_| "Không đọc được sổ")?)
        .map_err(|_| "Lỗi trạng thái sổ".into())
}
pub fn save(path: &Path, state: &V) -> Res<()> {
    let tmp = path.with_extension(format!("{}.tmp", std::process::id()));
    let bytes = serde_json::to_vec(state).map_err(|_| "Lỗi mã hóa sổ")?;
    if bytes.len() as u64 > state["limit"].as_u64().unwrap_or(0).min(32 * 1024 * 1024) {
        return Err("Hết dung lượng sổ trực tiếp".into());
    }
    let mut f = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&tmp)
        .map_err(|_| "Không thể lưu sổ")?;
    if f.write_all(&bytes)
        .and_then(|_| f.sync_all())
        .and_then(|_| fs::rename(&tmp, path))
        .is_err()
    {
        let _ = fs::remove_file(tmp);
        return Err("Không thể chốt trạng thái".into());
    }
    Ok(())
}

impl Replay {
    fn checkpoint(&self) -> V {
        let proof = self
            .clock
            .previous
            .as_ref()
            .map(|s| json!({"end":s.end,"last":s.last}));
        json!({"proof":proof,"lanes":self.lanes,"window":self.window,"gaps":self.gaps})
    }
    fn restore(run: &V, snap: &V) -> Res<Self> {
        let mut replay = Self::new(&run["config"], &run["group"])?;
        if snap.is_null() {
            return Ok(replay);
        }
        let lanes: Vec<Lane> =
            serde_json::from_value(snap["lanes"].clone()).map_err(|_| "Lỗi tài khoản")?;
        if lanes.len() != replay.lanes.len()
            || lanes.iter().zip(&replay.lanes).any(|(a, b)| {
                a.role != b.role
                    || a.delay != b.delay
                    || a.scenario != b.scenario
                    || a.small != b.small
            })
        {
            return Err("Khác nhóm".into());
        }
        replay.lanes = lanes;
        replay.gaps = num(&snap["gaps"])?;
        replay.window = serde_json::from_value(snap["window"].clone()).map_err(|_| "Sai cửa sổ")?;
        let proof = &snap["proof"];
        if !proof.is_null() {
            replay.clock.previous = Some(Segment {
                end: num(&proof["end"])?,
                last: serde_json::from_value(proof["last"].clone()).map_err(|_| "Sai chỉ mục")?,
                tick: replay.terms.tick,
                mask: replay.mask,
                usable: true,
                ..Default::default()
            });
        } else if replay
            .lanes
            .iter()
            .any(|l| l.open.is_some() || l.pending.is_some())
        {
            replay.gap()
        }
        Ok(replay)
    }
}

pub struct Recovery {
    replay: Replay,
    initial: u64,
}
impl Recovery {
    pub fn new(state: &V) -> Res<Self> {
        if state["anchor"].is_null() {
            return Err("Không có mốc cô lập".into());
        }
        let replay = Replay::restore(state, &state["anchor"])?;
        Ok(Self {
            initial: replay.gaps,
            replay,
        })
    }
    pub fn push(&mut self, s: Segment) -> Res<()> {
        if self
            .replay
            .clock
            .previous
            .as_ref()
            .is_none_or(|p| s.start != p.end)
            || !self.replay.clock.follows(&s)
        {
            return Err("Chưa chứng minh được nối phiên".into());
        }
        self.replay.push(s, false)?;
        if self.replay.gaps != self.initial {
            return Err("Vẫn thiếu dữ liệu".into());
        }
        Ok(())
    }
    pub fn finish(self, state: &V) -> Res<V> {
        let mut current = Replay::restore(state, &state["snapshot"])?;
        let proof = &state["snapshot"]["proof"];
        let other = self.replay.checkpoint();
        if proof.is_null()
            || other["proof"] != *proof
            || other["window"] != state["snapshot"]["window"]
            || !self.replay.tail.is_empty()
        {
            return Err("Cần khớp mốc cuối, ID và cửa sổ giá".into());
        }
        let mut count = 0;
        for (old, new) in current.lanes.iter_mut().zip(self.replay.lanes) {
            if old.blocked {
                if new.blocked {
                    return Err("Sổ vẫn bị cô lập".into());
                }
                *old = new;
                count += 1
            }
        }
        if count == 0 {
            return Err("Không có vị thế cần khôi phục".into());
        }
        Ok(json!({"snapshot":current.checkpoint(),"report":current.view(),"changed":count}))
    }
}

// Only the closed-second state is persisted. Wire messages and the current
// second's event queue never enter the checkpoint.
pub(in crate::market) struct Stream {
    path: PathBuf,
    state: V,
    replay: Replay,
    segment: Segment,
    counts: [u64; 5],
    first: bool,
}
impl Stream {
    pub(in crate::market) fn open(path: PathBuf) -> Res<Self> {
        let state = read(&path)?;
        if state["config"]["live"] != true
            || state["source"] != "BINANCE_SPOT"
            || state["symbol"] != "BTCUSDT"
        {
            return Err("Sai nguồn".into());
        }
        let replay = Replay::restore(&state, &state["snapshot"])?;
        Ok(Self {
            path,
            state,
            replay,
            segment: Segment::default(),
            counts: [0; 5],
            first: true,
        })
    }
    pub(in crate::market) fn observe(&mut self, e: &Engine, reset: bool) -> Res<()> {
        let ms = e.clock_ms;
        if e.tick != self.replay.terms.tick || e.mask != self.replay.mask {
            return Err("Sai kênh hoặc bước giá".into());
        }
        if self.segment.start == 0 {
            self.segment = Segment {
                start: ms,
                end: ms,
                usable: true,
                tick: e.tick,
                mask: e.mask,
                ..Default::default()
            };
        }
        if ms < self.segment.end {
            return Err("Đồng hồ lùi".into());
        }
        if ms / 1000 > self.segment.start / 1000 {
            let end = ms / 1000 * 1000;
            self.segment.end = end;
            let next = Segment {
                start: end,
                end,
                usable: true,
                tick: e.tick,
                mask: e.mask,
                ..Default::default()
            };
            let old = std::mem::replace(&mut self.segment, next);
            let gaps = self.replay.gaps;
            let uncertain = self.first
                && self
                    .replay
                    .clock
                    .previous
                    .as_ref()
                    .is_some_and(|p| old.start != p.end);
            self.replay.process(old, uncertain, !self.first)?;
            self.first = false;
            if self.replay.gaps != gaps
                && self.state["anchor"].is_null()
                && self.replay.lanes.iter().any(|l| l.blocked)
            {
                self.state["anchor"] = self.state["snapshot"].clone()
            }
            self.state["snapshot"] = self.replay.checkpoint();
            self.state["updated_ms"] = json!(end);
            save(&self.path, &self.state)?;
        }
        let s = &mut self.segment;
        s.end = ms;
        if reset || e.mismatch > 0 || e.bad > 0 || e.fault.is_some() {
            s.disrupt(ms, 7)
        }
        if e.traded != self.counts[0] {
            s.observe(ms, 0, e.last_trade);
            s.prices.entry(ms / 1000).or_default().last = e.trades.get(&e.last_trade).map(|t| t.1);
        }
        if e.tickers != self.counts[1] {
            if let Some((id, q)) = e.quote {
                s.observe(ms, 1, id);
                s.prices.entry(ms / 1000).or_default().quote = Some(q);
                s.events.entry(ms / 1000).or_default().push((ms, q));
            }
        }
        if e.updates != self.counts[2] {
            if let Some(book) = &e.book {
                s.observe(ms, 2, book.seq)
            }
        }
        if e.gap_count != self.counts[3] || e.resets != self.counts[4] {
            s.disrupt(ms, 7)
        }
        self.counts = [e.traded, e.tickers, e.updates, e.gap_count, e.resets];
        Ok(())
    }
}
pub fn report(state: &V) -> Res<V> {
    let replay = Replay::restore(state, &state["snapshot"])?;
    Ok(replay.view())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture(end: u64) -> V {
        let e = eligibility::lock(&json!({"main_bp":5000,"standard_bp":5000}), &V::Null).unwrap();
        let lim = json!({"mode":"amount","value":100000});
        json!({"source":"BINANCE_SPOT","symbol":"BTCUSDT","limit":5000000,
      "config":{"live":true,"mask":2,"execution":e,"personal_s":15,"rules":[{"basis":"mid","horizon_s":15,"id":7,"expires_ms":end}],
       "frames":{"mid":{"leader":15,"frames":[15]}},"registration":{"tick_e8":1000000,"sizing":{"quantity_e8":"50000000","stop_ppm":10000},"costs":{"fees":[0,0],"slippage":{"normal":[0,0],"adverse":[0,0]}}}},
      "group":{"zone":"UTC","step":"0.1","capital":1000000,"currency":"USDT","fee":0,"position":lim,"portfolio":lim,"daily":lim}})
    }
    const BASE: u64 = 1700000000000;
    fn segment(first: u64, last: u64) -> Segment {
        let mut s = Segment {
            start: BASE + first * 1000,
            end: BASE + last * 1000,
            mask: 2,
            tick: 1000000,
            usable: true,
            ..Default::default()
        };
        for i in first..last {
            let ms = BASE + i * 1000 + 100;
            let p = 10_000_000_000 + i as i64 * 100_000_000;
            let q = [p, 100_000_000, p + 1_000_000, 100_000_000];
            s.observe(ms, 1, i + 1);
            s.prices.entry(ms / 1000).or_default().quote = Some(q);
            s.events.entry(ms / 1000).or_default().push((ms, q));
        }
        s
    }
    fn mid(r: &Replay, d: u64) -> &Lane {
        r.lanes
            .iter()
            .find(|l| l.role == "mid" && l.delay == d)
            .unwrap()
    }
    #[test]
    fn expiry_preserves_open_and_cancels_waiting() {
        let state = fixture(BASE + 11000);
        let mut r = Replay::restore(&state, &V::Null).unwrap();
        r.push(segment(0, 10), false).unwrap();
        assert!(mid(&r, 1).open.is_some() && mid(&r, 3).pending.is_some());
        let stored = serde_json::to_string(&r.checkpoint()).unwrap();
        let mut r = Replay::restore(&state, &serde_json::from_str(&stored).unwrap()).unwrap();
        r.push(segment(10, 25), false).unwrap();
        assert_eq!(mid(&r, 3).counts["cancelled_expiry"], 1);
        assert_eq!(mid(&r, 1).fills.len(), 1);
        assert_eq!(mid(&r, 1).fills[0]["exit"], BASE + 24000);
        assert_eq!(mid(&r, 1).counts["bought"], 1);
    }
    #[test]
    fn recovery_only_proposes_and_needs_both_boundaries() {
        let mut state = fixture(BASE + 99000);
        let mut r = Replay::restore(&state, &V::Null).unwrap();
        r.push(segment(0, 10), false).unwrap();
        state["anchor"] = r.checkpoint();
        r.push(segment(13, 28), false).unwrap();
        state["snapshot"] = r.checkpoint();
        assert!(mid(&r, 1).blocked);
        let mut recovery = Recovery::new(&state).unwrap();
        assert!(recovery.push(segment(11, 28)).is_err());
        let mut wrong = Recovery::new(&state).unwrap();
        wrong.push(segment(10, 27)).unwrap();
        assert!(wrong.finish(&state).is_err());
        let mut verified = Recovery::new(&state).unwrap();
        verified.push(segment(10, 28)).unwrap();
        let proposed = verified.finish(&state).unwrap();
        let after = Replay::restore(&state, &proposed["snapshot"]).unwrap();
        assert!(!mid(&after, 1).blocked && mid(&r, 1).blocked);
    }
    // Only invoked by tests/integration/recovery.py. No fixture hooks in release builds.
    #[test]
    #[ignore = "generates an isolated checkpoint for the cross-process recovery test"]
    fn export_recovery_fixture() {
        let mut state = fixture(BASE + 99000);
        let mut replay = Replay::restore(&state, &V::Null).unwrap();
        replay.push(segment(0, 10), false).unwrap();
        state["anchor"] = replay.checkpoint();
        replay.push(segment(13, 28), false).unwrap();
        state["snapshot"] = replay.checkpoint();
        state["updated_ms"] = json!(BASE + 28000);
        state["version"] = json!(1);
        state["history"] = json!([]);
        println!("TRACE_FIXTURE={state}");
    }

    #[test]
    fn stream_reopens_without_wire_capture() {
        let path = std::env::temp_dir().join(format!("trace-spot-{}.state", std::process::id()));
        let state = fixture(BASE + 99000);
        save(&path, &state).unwrap();
        let mut stream = Stream::open(path.clone()).unwrap();
        let mut e = Engine {
            mask: 2,
            tick: 1_000_000,
            clock_ms: BASE,
            ..Default::default()
        };
        stream.observe(&e, false).unwrap();
        for i in 0..10 {
            let p = 10_000_000_000 + i as i64 * 100_000_000;
            e.clock_ms = BASE + i * 1000 + 100;
            e.tickers += 1;
            e.quote = Some((i + 1, [p, 100_000_000, p + 1_000_000, 100_000_000]));
            stream.observe(&e, false).unwrap();
        }
        e.clock_ms = BASE + 10000;
        stream.observe(&e, false).unwrap();
        drop(stream);
        let reopened = Stream::open(path.clone()).unwrap();
        assert!(mid(&reopened.replay, 1).open.is_some());
        assert!(!read(&path).unwrap().to_string().contains("bookTicker"));
        fs::remove_file(path).unwrap()
    }
}

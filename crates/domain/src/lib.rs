//! Deterministic, network-free replay. A bar is eligible only by knowledge time.
pub mod advisor;
pub mod assistant;
pub mod calendar;
pub mod evaluation;
pub mod events;
pub mod exits;
pub mod market;
pub mod paper;
pub mod preflight;
pub mod session;
use serde_json::{json, Value as V};
use std::collections::{BTreeMap, HashSet};

pub type Res<T> = Result<T, String>;
pub const MARKET_IDS: [&str; 7] = ["M1", "M2", "M3", "M4", "M5", "M6", "M"];
pub const BTC_IDS: [&str; 8] = ["T", "M1", "M2", "M3", "M4", "M5", "M6", "M"];
pub const TAPE_IDS: [&str; 10] = ["Q", "T", "L", "M1", "M2", "M3", "M4", "M5", "M6", "M"];
pub const INTERVALS: [u64; 5] = [1, 5, 15, 30, 60];
pub fn market_mask(id: &str) -> Option<u8> {
    MARKET_IDS
        .iter()
        .position(|k| *k == id)
        .map(|i| i as u8 + 1)
}
pub struct Tape {
    pub id: String,
    pub symbol: String,
    pub source: String,
    pub start: String,
    pub duration: u64,
    pub events: Vec<V>,
    pub duplicate: usize,
    pub excluded: usize,
}
fn units(value: &V, places: u32) -> Res<i64> {
    let raw = value.as_str().ok_or("decimal string")?;
    let (a, b) = raw.split_once('.').unwrap_or((raw, ""));
    if b.len() > places as usize || !raw.chars().all(|c| c == '.' || c.is_ascii_digit()) {
        return Err("precision".into());
    }
    let n = format!("{}{:0<width$}", a, b, width = places as usize)
        .parse::<i64>()
        .map_err(|_| "invalid decimal")?;
    if n <= 0 || n > 1_000_000_000_000 {
        return Err("invalid range".into());
    }
    Ok(n)
}
impl Tape {
    pub fn load(id: &str) -> Res<Self> {
        if let Some(mask) = market_mask(id) {
            return market::sample(id, mask);
        }
        let src: V = serde_json::from_str(match id {
            "L" => include_str!("../../../tests/fixtures/gold.json"),
            "Q" | "T" => include_str!("../../../tests/fixtures/small.json"),
            _ => return Err("Mã ngoài phạm vi".into()),
        })
        .map_err(|e| e.to_string())?;
        if src["network"] != false || src["time_unit"] != "ms" {
            return Err("fixture metadata".into());
        }
        let case = if id == "L" {
            &src
        } else {
            &src["cases"][if id == "Q" { 0 } else { 1 }]
        };
        let (symbol, source, stream, duration) = match id {
            "Q" => ("XAUUSD", "SIM_QUOTE", "bid_ask", 1200),
            "T" => ("BTCUSDT", "SIM_SPOT", "trade", 1000),
            _ => ("XAUUSD", "SIM_QUOTE_R18", "bid_ask", 300000),
        };
        if case["scope"]["symbol"] != symbol
            || case["scope"]["source"] != source
            || case["scope"]["stream"] != stream
        {
            return Err("scope mismatch".into());
        }
        let mut tape = Tape {
            id: id.to_string(),
            symbol: symbol.into(),
            source: source.into(),
            start: src["origin_utc"].as_str().unwrap().into(),
            duration,
            events: Vec::new(),
            duplicate: 0,
            excluded: 0,
        };
        let mut seen = HashSet::new();
        let mut last = 0;
        for (seq, r) in case["rows"].as_array().ok_or("no rows")?.iter().enumerate() {
            let offset = usize::from(id != "L");
            if offset == 1 && r[1] != symbol {
                tape.excluded += 1;
                continue;
            }
            let eid = r[0].as_str().ok_or("id")?;
            if !seen.insert(eid) {
                tape.duplicate += 1;
                continue;
            }
            let t = r[1 + offset].as_u64().ok_or("event_ms")?;
            let k = r[2 + offset].as_u64().ok_or("known_ms")?;
            if k < t || k < last || k > duration {
                return Err("invalid timestamp".into());
            }
            last = k;
            let a = units(&r[3 + offset], 2)?;
            let b = units(&r[4 + offset], if id == "T" { 3 } else { 2 })?;
            if id != "T" && a > b {
                return Err("inverted quote".into());
            }
            let maker = if id == "T" {
                Some(r[6].as_bool().ok_or("maker")?)
            } else {
                None
            };
            tape.events.push(
                json!({"id":eid,"seq":seq+1,"event":t,"known":k,"a":a,"b":b,"maker":maker,"raw":r}),
            );
        }
        Ok(tape)
    }
    fn trades(&self) -> bool {
        self.id == "T" || market_mask(&self.id).is_some_and(|m| m & 1 != 0)
    }
    pub fn multi_interval(&self) -> bool {
        self.id == "L" || market_mask(&self.id).is_some_and(|m| m & 3 != 0)
    }
    pub fn meta(&self) -> V {
        let mask = market_mask(&self.id);
        let stream = match mask {
            Some(m) => [(1, "trade"), (2, "bookTicker"), (4, "depth")]
                .into_iter()
                .filter_map(|(bit, label)| (bit & m != 0).then_some(label))
                .collect::<Vec<_>>()
                .join("+"),
            None if self.trades() => "trade".into(),
            None => "bid_ask".into(),
        };
        json!({"v":1,"id":self.id,"symbol":self.symbol,"source":self.source,"origin":self.start,
            "duration":self.duration,"unit":"ms","product":if BTC_IDS.contains(&self.id.as_str()){"spot"}else{"quote"},
            "stream":stream,"mask":mask,"multi":self.multi_interval(),"duplicate":self.duplicate,"excluded":self.excluded,
            "ticks":self.events.iter().map(|x|x["known"].as_u64().unwrap()).collect::<Vec<_>>()})
    }
    pub fn frame(&self, at: u64, basis: &str) -> Res<V> {
        self.candles(at, basis, 1)
    }
    pub fn candles(&self, at: u64, basis: &str, seconds: u64) -> Res<V> {
        if !INTERVALS.contains(&seconds) || seconds != 1 && !self.multi_interval() {
            return Err("Độ dài nến không hợp lệ".into());
        }
        let mask = market_mask(&self.id);
        let trades = self.trades();
        let mut issue = V::Null;
        if at > self.duration || !matches!(basis, "mid" | "ask" | "bid") {
            return Err("Khung hoặc nền giá không hợp lệ".into());
        }
        let mut groups: BTreeMap<u64, Vec<&V>> = BTreeMap::new();
        let mut buy = 0i64;
        let mut sell = 0i64;
        let mut count = 0;
        for e in &self.events {
            if e["known"].as_u64().unwrap() > at {
                break;
            }
            count += 1;
            if mask.is_some_and(|m| m & 4 != 0) {
                let book = &e["market"];
                if book["ready"] == false && issue.is_null() {
                    issue = json!({"channel":"depth","start":e["known"],"restored":null});
                } else if book["ready"] == true && !issue.is_null() && issue["restored"].is_null() {
                    issue["restored"] = e["known"].clone();
                }
            }
            if mask == Some(4) {
                continue;
            }
            groups
                .entry(e["event"].as_u64().unwrap() / 1000 / seconds * seconds)
                .or_default()
                .push(e);
            if trades {
                let q = e["b"].as_i64().unwrap();
                if e["maker"] == true {
                    sell += q
                } else {
                    buy += q
                }
            }
        }
        let mut bars = Vec::new();
        for (time, mut g) in groups {
            g.sort_by_key(|e| (e["event"].as_u64().unwrap(), e["seq"].as_u64().unwrap()));
            let mut prices = Vec::new();
            let mut flow = [0i64; 2];
            for e in &g {
                let a = e["a"].as_i64().unwrap();
                let b = e["b"].as_i64().unwrap();
                if mask.is_some() && trades {
                    flow[usize::from(e["maker"] == true)] += b;
                }
                let ticks = if trades || basis == "bid" {
                    a * 2
                } else if basis == "ask" {
                    b * 2
                } else {
                    a + b
                };
                prices.push(ticks)
            }
            let price = |v: &i64| *v as f64 / 200.;
            bars.push(json!({"time":time,"o":price(prices.first().unwrap()),"h":price(prices.iter().max().unwrap()),"l":price(prices.iter().min().unwrap()),"c":price(prices.last().unwrap()),"ids":g.iter().map(|e|&e["id"]).collect::<Vec<_>>()}));
            if mask.is_some() && trades {
                let bar = bars.last_mut().unwrap();
                bar["buy"] = json!(flow[0] as f64 / 1000.);
                bar["sell"] = json!(flow[1] as f64 / 1000.);
            }
        }
        let volume = if trades && count > 0 {
            json!({"buy":buy as f64/1000.,"sell":sell as f64/1000.,"delta":(buy-sell) as f64/1000.})
        } else {
            V::Null
        };
        let mut frame = json!({"at":at,"basis":if trades{"last"}else{basis},"bars":bars,"count":count,"volume":volume});
        frame["seconds"] = json!(seconds);
        if let Some(m) = mask {
            if m == 4 {
                frame["basis"] = json!("depth");
            }
            frame["incident"] = issue;
            frame["market"] = if count == 0 {
                V::Null
            } else {
                self.events[count - 1]["market"].clone()
            };
        }
        Ok(frame)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn late() {
        let q = Tape::load("Q").unwrap();
        assert_eq!((q.duplicate, q.excluded, q.events.len()), (1, 1, 6));
        for (at, c) in [(1000, 100.2), (1200, 100.7), (1000, 100.2)] {
            let v = q.frame(at, "mid").unwrap();
            assert_eq!(v["bars"][0]["c"], c);
            assert!(v["volume"].is_null());
        }
        assert_eq!(q.frame(1200, "mid").unwrap()["bars"][1]["o"], 100.3);
    }
    #[test]
    fn volume() {
        let t = Tape::load("T").unwrap();
        assert_eq!(
            t.frame(1000, "mid").unwrap()["volume"],
            json!({"buy":0.023,"sell":0.007,"delta":0.016})
        );
    }
    #[test]
    fn scope() {
        assert!(Tape::load("XAUUSD").is_err());
        assert!(Tape::load("L").unwrap().frame(100, "other").is_err());
    }
    #[test]
    fn quote() {
        let t = Tape::load("L").unwrap();
        let src: V =
            serde_json::from_str(include_str!("../../../tests/fixtures/gold.json")).unwrap();
        for b in ["bid", "ask", "mid"] {
            let v = t.frame(300000, b).unwrap();
            let bars = v["bars"].as_array().unwrap();
            assert_eq!(bars.len(), 300);
            for i in [1usize, 20, 150, 300] {
                for (j, key) in ["o", "h", "l", "c"].iter().enumerate() {
                    assert_eq!(
                        bars[i - 1][*key],
                        src["expected"]["basis"][b]["ohlc_1s_by_ordinal"][i.to_string()][j]
                            .as_str()
                            .unwrap()
                            .parse::<f64>()
                            .unwrap()
                    );
                }
            }
        }
    }
}

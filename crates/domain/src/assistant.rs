//! Local read-only evidence for replay queries. Never render untrusted prose.
//! No account data, raw trades, credentials or model calls in public aggregates.
use crate::{Res, Tape};
use serde_json::{json, Value};

#[derive(Clone, Copy)]
pub struct Query {
    pub generation: u64,
    pub request: u64,
    pub at_ms: u64,
    pub candle_s: u64,
}
pub struct Evidence {
    scope: Value,
    totals: Value,
    ids: Vec<String>,
}
impl Evidence {
    pub fn flow(t: &Tape, q: Query) -> Res<Self> {
        if !t.trades() || t.symbol != "BTCUSDT" {
            return Err(
                "Cần kênh khớp lệnh. Không suy ra khối lượng từ báo giá hoặc độ sâu.".into(),
            );
        }
        let frame = t.candles(q.at_ms, "mid", q.candle_s)?;
        let mut amounts = [0_i64; 2];
        let mut ids = Vec::new();
        for e in &t.events {
            if e["known"].as_u64().ok_or("Thiếu thời điểm")? > q.at_ms {
                continue;
            }
            let index = usize::from(e["maker"].as_bool().ok_or("Thiếu phía khớp")?);
            let amount = e["b"]
                .as_i64()
                .filter(|n| *n > 0)
                .ok_or("Thiếu khối lượng")?;
            amounts[index] = amounts[index].checked_add(amount).ok_or("Vượt giới hạn")?;
            ids.push(e["id"].as_str().ok_or("Thiếu mã")?.to_owned());
        }
        if ids.is_empty() {
            return Err("Chưa có giao dịch tại mốc này.".into());
        }
        let [buy, sell] = amounts;
        let delta = buy - sell;
        for (key, n) in [("buy", buy), ("sell", sell), ("delta", delta)] {
            if frame["volume"][key].as_f64() != Some(n as f64 / 1000.) {
                return Err("Khối lượng không khớp dữ liệu gốc.".into());
            }
        }
        Ok(Self {
            scope: json!({"symbol":t.symbol,"source":t.source,"tape":t.id,"origin":t.start,
                "generation":q.generation,"request":q.request,"at_ms":q.at_ms,"candle_s":q.candle_s,
                "mode":"replay","basis":"last","product":"spot"}),
            totals: json!({"unit":"0.001 BTC","buy":buy,"sell":sell,"delta":delta,
                "formula":"buy-sell","count":ids.len()}),
            ids,
        })
    }
    pub fn aggregate(&self) -> Value {
        self.totals.clone()
    }
    pub fn answer(&self, active: &Tape, query: Query, claim: Option<&Value>) -> Res<Value> {
        let actual = Self::flow(active, query)?;
        if self.scope != actual.scope || self.ids != actual.ids || self.totals != actual.totals {
            return Err("Ngữ cảnh đã thay đổi. Giữ kết quả ở yêu cầu gốc.".into());
        }
        let amount = |k: &str| {
            format!("{:.3}", self.totals[k].as_i64().unwrap() as f64 / 1000.).replace('.', ",")
        };
        let line=format!("{} · Từ đầu phiên đến {} ms, mua chủ động {} BTC, bán chủ động {} BTC. Chênh lệch mua trừ bán {} BTC trên {} giao dịch.",
            active.symbol,query.at_ms,amount("buy"),amount("sell"),amount("delta"),self.ids.len());
        let status = match claim {
            None => "local",
            Some(v) if v == &self.totals => "verified",
            _ => "unconfirmed",
        };
        Ok(
            json!({"text":line,"status":status,"scope":self.scope,"records":self.ids,"aggregate":self.totals}),
        )
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    const Q: Query = Query {
        generation: 1,
        request: 4,
        at_ms: 45000,
        candle_s: 1,
    };
    #[test]
    fn verified_totals_are_recomputed_and_minimal() {
        let t = Tape::load("M").unwrap();
        let e = Evidence::flow(&t, Q).unwrap();
        let v = e.aggregate();
        assert_eq!(
            v,
            json!({"unit":"0.001 BTC","count":180,"buy":4748,"sell":3709,"delta":1039,"formula":"buy-sell"})
        );
        let a = e.answer(&t, Q, Some(&v)).unwrap();
        assert_eq!(a["status"], "verified");
        assert_eq!(a["records"][179], "m180");
        assert!(a["text"].as_str().unwrap().contains("1,039 BTC"));
    }
    #[test]
    fn wrong_data_or_extra_text_is_suppressed() {
        let t = Tape::load("M").unwrap();
        let e = Evidence::flow(&t, Q).unwrap();
        for key in [
            "unit",
            "buy",
            "sell",
            "count",
            "delta",
            "formula",
            "instruction",
        ] {
            let mut claim = e.aggregate();
            claim[key] = json!("untrusted");
            let a = e.answer(&t, Q, Some(&claim)).unwrap();
            assert_eq!(a["status"], "unconfirmed");
            assert!(!a.to_string().contains("untrusted"));
        }
    }
    #[test]
    fn stale_result_cannot_cross_request_time_source_or_symbol() {
        let t = Tape::load("M").unwrap();
        let e = Evidence::flow(&t, Q).unwrap();
        for q in [
            Query { at_ms: 45001, ..Q },
            Query { generation: 2, ..Q },
            Query { request: 8, ..Q },
            Query { candle_s: 5, ..Q },
        ] {
            assert!(e.answer(&t, q, None).is_err())
        }
        for id in ["L", "M1", "M2", "M4", "M6"] {
            assert!(e.answer(&Tape::load(id).unwrap(), Q, None).is_err());
        }
    }
    #[test]
    fn missing_channels_and_future_data() {
        for id in ["L", "Q", "M2", "M4", "M6"] {
            assert!(Evidence::flow(&Tape::load(id).unwrap(), Q).is_err());
        }
        let mut t = Tape::load("M").unwrap();
        assert!(Evidence::flow(&t, Query { at_ms: 249, ..Q }).is_err());
        let e = Evidence::flow(&t, Q).unwrap();
        t.events[180]["b"] = json!(999999);
        assert!(e.answer(&t, Q, None).is_ok());
        t.events[179]["b"] = json!(999999);
        assert!(e.answer(&t, Q, None).is_err());
    }
}

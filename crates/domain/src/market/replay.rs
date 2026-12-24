//! Fixed offline BTCUSDT tape. One replay step groups a trade, quote and book update.
//! Only relative knowledge times are saved. Transport timestamps never enter the journal.
use super::{now, Engine};
use crate::{Res, Tape};
use serde_json::{json, Value as V};
use std::collections::BTreeMap;

fn decimal(n: i64, scale: i64) -> String {
    let digits = scale.ilog10() as usize;
    format!("{}.{:0digits$}", n / scale, n % scale)
}
fn changes(old: &BTreeMap<i64, i64>, new: &BTreeMap<i64, i64>) -> Vec<V> {
    old.keys()
        .filter(|p| !new.contains_key(p))
        .map(|p| json!([decimal(*p, 100), "0"]))
        .chain(
            new.iter()
                .map(|(p, q)| json!([decimal(*p, 100), decimal(*q, 1000)])),
        )
        .collect()
}
fn side(price: i64, step: i64, seed: i64) -> BTreeMap<i64, i64> {
    (0..10)
        .map(|k| {
            (
                price + step * k,
                10 + (seed * 13 + k * 41 + k * k * 19) % 477,
            )
        })
        .collect()
}
pub(crate) fn sample(id: &str, mask: u8) -> Res<Tape> {
    let mut engine = Engine {
        mask,
        tick: 1_000_000,
        ..Engine::default()
    };
    let mut events = Vec::with_capacity(480);
    let mut previous = (BTreeMap::new(), BTreeMap::new());
    let mut price = 6_400_000i64;
    let mut seed = 73921u32;
    for i in 1..=480i64 {
        seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        let known = i * 250;
        let maker = seed % 100 < if (i / 64) % 2 == 0 { 40 } else { 60 };
        price += (i64::from(seed >> 8) % 401) - 200 + if maker { -50 } else { 50 };
        let ask = price + 20;
        let u = 10000 + i + if i >= 240 { 1 } else { 0 };
        let t = now();
        let quantity = 1 + i64::from(seed >> 12) % 95;
        let px = if maker { price } else { ask };
        if mask & 1 != 0 {
            engine.event(
                &json!({"stream":"btcusdt@trade","data":{"s":"BTCUSDT","e":"trade",
            "t":i,"T":t,"m":maker,"p":decimal(px,100),"q":decimal(quantity,1000)}}),
            )?;
        }
        let (bids, asks) = if mask & 6 != 0 {
            (side(price, -50, i), side(ask, 50, i + 17))
        } else {
            Default::default()
        };
        if mask & 2 != 0 {
            engine.event(
                &json!({"stream":"btcusdt@bookTicker","data":{"s":"BTCUSDT","u":u,
            "b":decimal(price,100),"B":decimal(bids[&price],1000),
            "a":decimal(ask,100),"A":decimal(asks[&ask],1000)}}),
            )?;
        }
        if mask & 4 != 0 {
            engine.event(
            &json!({"stream":"btcusdt@depth@100ms","data":{"s":"BTCUSDT","e":"depthUpdate",
            "U":if i==1 {u-1} else {u},"u":u,"E":t,"b":changes(&previous.0,&bids),"a":changes(&previous.1,&asks)}}),
        )?;
            // Deliberately skip a sequence at 60 s, withhold the new snapshot until 63 s.
            if i == 1 || i == 252 {
                let mut base = if i == 1 {
                    (bids.clone(), asks.clone())
                } else {
                    previous
                };
                base.0.insert(6_000_000, 1);
                base.1.insert(7_000_000, 1);
                engine.snapshot(
                    &json!({"lastUpdateId":u-1,"bids":changes(&BTreeMap::new(),&base.0),
                "asks":changes(&BTreeMap::new(),&base.1)}),
                )?;
            }
            previous = (bids, asks);
        }
        let data = engine.report();
        let levels = |name: &str| {
            data[name]
                .as_array()
                .unwrap()
                .iter()
                .map(|r| {
                    json!([
                        r[0].as_i64().unwrap() / 1_000_000,
                        r[1].as_i64().unwrap() / 100_000
                    ])
                })
                .collect::<Vec<_>>()
        };
        let mut market = json!({"known":known,"ready":data["ready"]});
        if let Some((u, q)) = engine.quote {
            market["bid"] = json!(q[0] / 1_000_000);
            market["ask"] = json!(q[2] / 1_000_000);
            market["update"] = json!(u);
        }
        if mask & 4 != 0 {
            market["bids"] = json!(levels("bids"));
            market["asks"] = json!(levels("asks"));
            market["gaps"] = json!(engine.gaps);
            market["snapshots"] = json!(engine.snaps);
        }
        if mask & 6 == 6 {
            market["matched"] = json!(engine.matches);
            market["mismatch"] = json!(engine.mismatch);
        }
        let mut row =
            json!({"id":format!("m{i}"),"seq":i,"event":known-50,"known":known,"market":market});
        if mask & 1 != 0 {
            let (_, last, amount, seller) = engine.trades[&(i as u64)];
            row["a"] = json!(last / 1_000_000);
            row["b"] = json!(amount / 100_000);
            row["maker"] = json!(seller);
        } else if mask & 2 != 0 {
            row["a"] = row["market"]["bid"].clone();
            row["b"] = row["market"]["ask"].clone();
            row["maker"] = V::Null;
        }
        events.push(row);
    }
    Ok(Tape {
        id: id.into(),
        symbol: "BTCUSDT".into(),
        source: "SIM_M3".into(),
        start: "2026-12-20T00:00:00Z".into(),
        duration: 120000,
        events,
        duplicate: 0,
        excluded: 0,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn m3_same_input_and_no_lookahead() {
        let t = sample("M", 7).unwrap();
        assert_eq!(t.events, sample("M", 7).unwrap().events);
        assert!(t.frame(249, "mid").unwrap()["market"].is_null());
        for (idx, e) in t.events.iter().enumerate() {
            let m = &e["market"];
            assert_eq!(m["mismatch"], 0);
            let valid = !(239..251).contains(&idx);
            assert_eq!(m["ready"], valid);
            for (key, px) in [("bids", "bid"), ("asks", "ask")] {
                assert_eq!(m[key].as_array().unwrap().len(), if valid { 10 } else { 0 });
                if valid {
                    assert_eq!(m[key][0][0], m[px]);
                }
            }
        }
        let f = t.frame(120000, "mid").unwrap();
        assert_eq!(f["market"]["matched"], 468);
        assert_eq!(f["market"]["gaps"], 1);
        assert_eq!(f["market"]["snapshots"], 2);
        assert_eq!(f["bars"].as_array().unwrap().len(), 120);
        for key in ["buy", "sell"] {
            let total: f64 = f["bars"]
                .as_array()
                .unwrap()
                .iter()
                .map(|b| b[key].as_f64().unwrap())
                .sum();
            assert!((total - f["volume"][key].as_f64().unwrap()).abs() < 1e-9);
        }
        let gap = t.frame(61000, "mid").unwrap();
        assert_eq!(gap["market"]["ready"], false);
        assert_eq!(gap["market"]["snapshots"], 1);
        assert_eq!(gap["count"], 244);
        assert_eq!(t.frame(59999, "mid").unwrap()["market"]["gaps"], 0);
    }
}

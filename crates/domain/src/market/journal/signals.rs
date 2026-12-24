// Signal ledger only. No balances, orders, or synthetic fills.
use serde_json::{json, Value};

#[derive(Default)]
pub(super) struct Signals {
    last: u64,
    rows: Vec<Value>,
    missing: u64,
}

fn signal(visible: &[Value], basis: &str, h: u64) -> Option<bool> {
    visible
        .iter()
        .find(|v| v["basis"] == basis && v["horizon_s"] == h)?["participate"]
        .as_bool()
}
fn joint(a: Option<bool>, b: Option<bool>) -> &'static str {
    match (a, b) {
        (Some(true), Some(true)) => "buy",
        (Some(false), Some(false)) => "outside",
        (Some(_), Some(_)) => "disagree",
        _ => "missing",
    }
}

impl Signals {
    pub(super) fn update(&mut self, config: &Value, visible: &[Value], stamp: u64) -> Value {
        if stamp == 0 || stamp <= self.last {
            return Value::Null;
        }
        if self.last > 0 {
            self.missing += (stamp - self.last).saturating_div(1000).saturating_sub(1)
        }
        self.last = stamp;
        let f = &config["frames"];
        let personal = config["personal_s"].as_u64().unwrap_or(0);
        let required = &config["execution"]["required"];
        let primary = required
            .as_array()
            .filter(|a| !a.is_empty() && config["execution"]["measured"] == true)
            .and_then(|a| a.iter().filter_map(Value::as_u64).max());
        let delays = config["execution"]["delays"]
            .as_array()
            .map(|a| a.iter().filter_map(Value::as_u64).collect::<Vec<_>>())
            .unwrap_or_else(|| vec![1, 3, 5, 10]);
        let bases = ["mid", "trade"];
        let leaders = bases.map(|b| {
            if let Some(h) = f[b]["leader"].as_u64() {
                return h;
            }
            if signal(visible, b, personal).is_some() {
                return personal;
            }
            // A sole available rule may rehearse on its own independent lane.
            // Never choose among unranked alternatives.
            let mut hs = visible
                .iter()
                .filter(|v| v["basis"] == b)
                .filter_map(|v| v["horizon_s"].as_u64());
            match (hs.next(), hs.next()) {
                (Some(h), None) => h,
                _ => personal,
            }
        });
        let own = bases.map(|b| signal(visible, b, personal));
        let branch = [
            signal(visible, "mid", leaders[0]),
            signal(visible, "trade", leaders[1]),
        ];
        let both = branch.iter().all(Option::is_some);
        let complete = bases.iter().all(|&b| {
            f[b]["frames"].as_array().is_some_and(|hs| {
                hs.iter()
                    .all(|h| signal(visible, b, h.as_u64().unwrap_or(0)).is_some())
            })
        });
        let change = complete
            && personal > 0
            && f["common"].is_u64()
            && bases.iter().all(|&b| f[b]["beats_personal"] == true);
        let h = if change { leaders[0] } else { personal };
        let primary_action = if !both {
            "missing"
        } else if change {
            joint(branch[0], branch[1])
        } else {
            joint(own[0], own[1])
        };
        let lanes = [
            ("main", h, primary_action),
            ("personal", personal, joint(own[0], own[1])),
            ("mid", leaders[0], joint(branch[0], branch[0])),
            ("trade", leaders[1], joint(branch[1], branch[1])),
        ];
        for (index, (name, target, decision)) in lanes.iter().enumerate() {
            for (j, &d) in delays.iter().enumerate() {
                let k = index * delays.len() + j;
                if self.rows.len() == k {
                    self.rows.push(json!({"book":name,"delay_s":d,"primary":primary==Some(d),"buy":0,"outside":0,"missing":0,"disagree":0,"expired":0}))
                }
                let row = &mut self.rows[k];
                let status = if *decision == "buy" && d >= *target {
                    "expired"
                } else {
                    *decision
                };
                row["horizon_s"] = json!(target);
                row["status"] = json!(status);
                row[status] = json!(row[status].as_u64().unwrap_or(0) + 1);
            }
        }
        json!({"stamp":stamp,"primary":primary,"rows":self.rows,"gap":self.missing,"change":change,
          "split":leaders[0]!=leaders[1],"personal_s":personal})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn config() -> Value {
        json!({"personal_s":30,"execution":{"required":[1,12,5],"delays":[1,3,5,10,12],"measured":true},
        "frames":{"mid":{"leader":5,"beats_personal":true,"frames":[5,15]},"trade":{"leader":15,"beats_personal":true,"frames":[5,15]}}})
    }
    fn signals() -> Vec<Value> {
        ["mid", "trade"]
            .into_iter()
            .flat_map(|b| [5, 15, 30].map(|h| json!({"basis":b,"horizon_s":h,"participate":true})))
            .collect()
    }
    #[test]
    fn split_missing_expiry_and_unmeasured() {
        let mut s = Signals::default();
        let mut config = config();
        let mut v = signals();
        let a = s.update(&config, &v, 1000);
        assert_eq!(a["primary"], 12);
        assert_eq!(a["rows"][4]["horizon_s"], 30);
        assert_eq!(a["rows"][4]["status"], "buy");
        assert_eq!(a["rows"][14]["status"], "expired");
        assert_eq!(a["rows"][19]["horizon_s"], 15);
        assert!(s.update(&config, &v, 1000).is_null());
        v.retain(|x| x["basis"] == "mid");
        let b = s.update(&config, &v, 3000);
        assert_eq!(b["rows"][0]["status"], "missing");
        assert_eq!(b["rows"][10]["buy"], 2);
        assert_eq!(b["gap"], 1);
        config["execution"] = Value::Null;
        let c = Signals::default().update(&config, &v, 4000);
        assert!(c["primary"].is_null());
        assert_eq!(c["rows"].as_array().unwrap().len(), 16);
    }
    #[test]
    fn common_requires_both_confirmations_and_no_direction_conflict() {
        let mut cfg = config();
        cfg["frames"]["common"] = json!(15);
        cfg["frames"]["mid"]["leader"] = json!(15);
        let mut v = signals();
        v[1]["participate"] = json!(false);
        let mut s = Signals::default();
        let r = s.update(&cfg, &v, 1000);
        assert_eq!(r["rows"][0]["status"], "disagree");
        assert_eq!(r["rows"][0]["horizon_s"], 15);
        cfg["frames"]["mid"]["beats_personal"] = json!(false);
        assert_eq!(s.update(&cfg, &v, 2000)["rows"][0]["horizon_s"], 30);
    }
}

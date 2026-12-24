//! Serialized USD budget. Settings are cents, arithmetic uses 10^-9 USD.
//! The reservation and receipt are local, never an account balance.
use super::*;
use trace_domain::calendar::{Zone, ZONES};

const CENT: u64 = 10_000_000;
const SETTINGS: &str = "deepseek-budget-v1";
const USAGE: &str = "ds-usage-v1";
// deepseek-flash peak tariff checked 2026-12-21. Do not infer discounts.
// The helper bounds this fixed prompt to 1024 bytes, with 4096 tokens
// provisioned for input incl. protocol overhead and 256 for output.
const HOLD: u64 = 4096 * 300 + 256 * 1200;
// Provider-specific caps, all charged to the same budget. Existing tickets are DeepSeek.
fn hold_for(model: &str) -> Option<u64> {
    match model {
        "gpt-5-mini" => Some(4096 * 250 + 512 * 2000),
        "claude-haiku-4-5-20251001" => Some(4096 * 1000 + 256 * 5000),
        "deepseek-flash" => Some(HOLD),
        _ => None,
    }
}
fn cost(u: &V) -> Option<u64> {
    if matches!(
        u["model"].as_str(),
        Some("gpt-5-mini" | "claude-haiku-4-5-20251001")
    ) {
        let input = u["input_tokens"]
            .as_u64()
            .filter(|i| (1..=4096).contains(i))?;
        let out = u["output_tokens"].as_u64()?;
        return match u["model"].as_str()? {
            "gpt-5-mini" if (1..=512).contains(&out) => Some(input * 250 + out * 2000),
            "claude-haiku-4-5-20251001" if (1..=256).contains(&out) => {
                Some(input * 1000 + out * 5000)
            }
            _ => None,
        };
    }
    if u["model"] != "deepseek-flash" {
        return None;
    }
    let hit = u["prompt_cache_hit_tokens"].as_u64()?;
    let miss = u["prompt_cache_miss_tokens"].as_u64()?;
    let input = u["prompt_tokens"].as_u64()?;
    let out = u["completion_tokens"].as_u64()?;
    if !(1..=4096).contains(&input)
        || !(1..=256).contains(&out)
        || hit.checked_add(miss)? != input
        || input + out != u["total_tokens"].as_u64()?
    {
        return None;
    }
    Some(hit * 6 + miss * 300 + out * 1200)
}

fn zone(b: &V) -> Res<Zone> {
    Zone::new(b["zone"].as_str().unwrap_or("UTC"))
}
fn increment(b: &mut V) -> Res<u64> {
    let rev = b["version"]
        .as_u64()
        .and_then(|v| v.checked_add(1))
        .ok_or("Sai phiên bản ngân sách")?;
    b["version"] = json!(rev);
    Ok(rev)
}
fn normalize(used: &V, date: u32) -> Res<V> {
    if used.is_null() {
        return Ok(
            json!({"date":date,"day":0,"month":0,"pending_day":0,"pending_month":0,"unit":"nano"}),
        );
    }
    let old = used["date"].as_u64().ok_or("Thiếu ngày sử dụng")?;
    if old > u64::from(date) {
        return Err("Đồng hồ lùi. Tạm khóa thử API.".into());
    }
    let legacy = used.get("unit").is_none();
    if !legacy && used["unit"] != "nano" {
        return Err("Sai đơn vị sổ AI".into());
    }
    let mut out = normalize(&V::Null, date)?;
    for k in ["day", "month"] {
        let same = if k == "day" {
            old == u64::from(date)
        } else {
            old / 100 == u64::from(date / 100)
        };
        if !same {
            continue;
        }
        let v = used[k].as_u64().ok_or("Sai sổ AI")?;
        let pending = format!("pending_{k}");
        if legacy {
            let n = v.checked_mul(CENT).ok_or("Vượt giới hạn")?;
            out[k] = json!(n);
            out[&pending] = json!(n);
        } else {
            out[k] = json!(v);
            out[&pending] = json!(used[&pending]
                .as_u64()
                .filter(|p| *p <= v)
                .ok_or("Sai khoản dự phòng")?);
        }
    }
    Ok(out)
}
fn capacity(b: &V, mut used: V) -> Res<V> {
    let left = |k: &str| -> Res<u64> {
        let cap = b[k]
            .as_u64()
            .unwrap_or(0)
            .checked_mul(CENT)
            .ok_or("Vượt trần tiền")?;
        Ok(cap.saturating_sub(used[k].as_u64().ok_or("Sai sổ sử dụng")?))
    };
    let available = left("day")?.min(left("month")?);
    used["remaining"] = json!(available / HOLD);
    used["available"] = json!(available);
    used["hold"] = json!(HOLD);
    Ok(used)
}
impl App {
    pub(super) fn budget(&self) -> Res<V> {
        let b = self.store.get(SETTINGS)?;
        if b.is_null() {
            Ok(json!({"version":0}))
        } else {
            Ok(b)
        }
    }
    pub(super) fn capacity(&self, b: &V) -> Res<V> {
        capacity(b, normalize(&self.store.get(USAGE)?, zone(b)?.today()?)?)
    }
    pub(super) fn settings(&self, r: &V, write: bool) -> Res<V> {
        let mut b = self.budget()?;
        if write {
            if r["version"] != b["version"] {
                return Err("Ngân sách đã đổi ở cửa sổ khác. Hãy mở lại Cài đặt.".into());
            }
            let field = |k: &str| {
                r[k].as_u64()
                    .filter(|n| *n <= 1_000_000_000)
                    .ok_or("Nhập cả hai trần ngày và tháng theo USD")
            };
            let mut next = json!({"version":b["version"],"currency":"USD","unit":"cent","day":field("day")?,"month":field("month")?});
            increment(&mut next)?;
            if let Some(z) = r.get("zone").or_else(|| b.get("zone")) {
                next["zone"] = json!(z.as_str().ok_or("Múi giờ không hợp lệ")?);
            }
            let new_day = zone(&next)?.today()?;
            if b["zone"].as_str().unwrap_or("UTC") != next["zone"].as_str().unwrap_or("UTC") {
                let used = self.store.get(USAGE)?;
                if normalize(&used, zone(&b)?.today()?)?["month"] != 0
                    || normalize(&used, new_day)?["month"] != 0
                {
                    return Err(
                        "Tháng này đã có chi phí hoặc dự phòng. Giữ múi giờ đến kỳ sau.".into(),
                    );
                }
            }
            if self.store.used()?.saturating_add(32768) > self.quota {
                return Err("Không đủ dung lượng lưu ngân sách".into());
            }
            self.store.put(SETTINGS, &next)?;
            b = next
        }
        Ok(
            json!({"gen":self.generation,"provider":"DeepSeek","network":false,"enabled":false,"zones":ZONES,
           "budget":b,"capacity":self.capacity(&b).unwrap_or(V::Null)}),
        )
    }
    pub(super) fn debit(&self, req: &V, b: &V) -> Res<V> {
        self.debit_model(req, b, "deepseek-flash")
    }
    pub(super) fn debit_model(&self, req: &V, b: &V, model: &str) -> Res<V> {
        let hold = hold_for(model).ok_or("Chưa biết chi phí model")?;
        let day = zone(b)?.today()?;
        let mut used = normalize(&self.store.get(USAGE)?, day)?;
        if req["version"] != b["version"]
            || req["date"] != day
            || capacity(b, used.clone())?["available"]
                .as_u64()
                .unwrap_or(0)
                < hold
        {
            return Err("Hết ngân sách hoặc thiết lập vừa đổi. Mở lại bảng.".into());
        }
        let mut next = b.clone();
        let id = increment(&mut next)?;
        let slot = format!("ds-ticket-{id}");
        for k in ["day", "month", "pending_day", "pending_month"] {
            used[k] = json!(used[k].as_u64().unwrap() + hold);
        }
        self.store.transaction(|| {
            if !self.store.get(&slot)?.is_null() {
                return Err("Mã dự phòng đã tồn tại".into());
            }
            self.store.put(
                &slot,
                &json!({"date":day,"hold":hold,"provider_model":model,"status":"pending"}),
            )?;
            self.store.put(USAGE, &used)?;
            storage::cut("budget_hold")?;
            self.store.put(SETTINGS, &next)
        })?;
        Ok(json!({"reserved":true,"ticket":id,"budget":next,"capacity":capacity(&next,used)?}))
    }
    // A reply may arrive after the chart changed or the original period ended.
    // Settle the matching reservation only, independently of the active tape.
    pub(super) fn settle(&self, r: &V) -> Res<V> {
        let id = r["ticket"].as_u64().ok_or("Thiếu mã dự phòng")?;
        let slot = format!("ds-ticket-{id}");
        let mut receipt = self.store.get(&slot)?;
        let model = receipt["provider_model"]
            .as_str()
            .unwrap_or("deepseek-flash");
        let hold = hold_for(model).ok_or("Không rõ mức giữ")?;
        if receipt["status"] != "pending" || receipt["hold"] != hold || r["usage"]["model"] != model
        {
            return Err("Mã dự phòng không còn hiệu lực".into());
        }
        let charge = cost(&r["usage"]).ok_or("Thiếu căn cứ đối soát. Giữ dự phòng.".to_string())?;
        let mut b = self.budget()?;
        let day = zone(&b)?.today()?;
        let mut used = normalize(&self.store.get(USAGE)?, day)?;
        let when = receipt["date"].as_u64().ok_or("Sai ngày cấp")?;
        for k in ["day", "month"] {
            let span = if k == "day" { 1 } else { 100 };
            if when / span == u64::from(day) / span {
                let pending = format!("pending_{k}");
                used[&pending] = json!(used[&pending]
                    .as_u64()
                    .and_then(|n| n.checked_sub(hold))
                    .ok_or("Thiếu khoản giữ")?);
                used[k] = json!(
                    used[k]
                        .as_u64()
                        .and_then(|n| n.checked_sub(hold))
                        .ok_or("Sai tổng chi")?
                        + charge
                );
            }
        }
        increment(&mut b)?;
        receipt["status"] = json!("settled");
        receipt["charge"] = json!(charge);
        receipt["released"] = json!(hold - charge);
        for key in [
            "model",
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
            "input_tokens",
            "output_tokens",
            "completion_tokens",
        ] {
            receipt[key] = r["usage"][key].clone();
        }
        self.store.transaction(|| {
            self.store.put(&slot, &receipt)?;
            self.store.put(USAGE, &used)?;
            storage::cut("budget_settle")?;
            self.store.put(SETTINGS, &b)
        })?;
        Ok(json!({"receipt":receipt,"budget":b,"capacity":capacity(&b,used)?}))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn legacy_periods() {
        let old = json!({"day":2,"month":3,"date":20261221});
        let b = json!({"day":2,"month":3});
        for (d, n) in [(20261221, 0), (20261222, 0), (20270101, 2 * CENT)] {
            assert_eq!(
                capacity(&b, normalize(&old, d).unwrap()).unwrap()["available"],
                n
            );
        }
        assert!(normalize(&old, 20261220).is_err());
    }
    #[test]
    fn usage_guard() {
        let mut u = json!({"model":"deepseek-flash","prompt_cache_hit_tokens":20,"prompt_cache_miss_tokens":80,"prompt_tokens":100,"completion_tokens":50,"total_tokens":150});
        assert_eq!(cost(&u), Some(84120));
        for key in [
            "model",
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
        ] {
            let mut bad = u.clone();
            bad[key] = V::Null;
            assert!(cost(&bad).is_none());
        }
        u["prompt_cache_hit_tokens"] = json!(u64::MAX);
        assert!(cost(&u).is_none());
    }
}

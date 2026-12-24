//! M3 preparation. A declaration is NOT a capability or a command to connect.
use crate::Res;
use serde_json::{json, Value as V};

fn choice<'a>(v: &'a V, key: &str, allowed: &[&str]) -> Res<&'a str> {
    let s = v[key].as_str().ok_or("Thiếu trạng thái kiểm tra")?;
    if !allowed.contains(&s) {
        return Err("Chỉ nhận lựa chọn trong biểu mẫu".into());
    }
    Ok(s)
}

pub fn review(v: &V) -> Res<V> {
    const KEYS: [&str; 8] = [
        "access",
        "fee",
        "retention",
        "symbol",
        "confirmed",
        "backup",
        "evidence",
        "backup_evidence",
    ];
    let fields = v.as_object().ok_or("Sai biểu mẫu")?;
    if fields.len() != KEYS.len() || fields.keys().any(|k| !KEYS.contains(&k.as_str())) {
        return Err("Không nhập thêm thông tin tài khoản".into());
    }
    let access = choice(
        v,
        "access",
        &[
            "unknown",
            "missing_menu",
            "mt_only",
            "confirmed_no",
            "read_only",
            "technical",
        ],
    )?;
    let cost = choice(v, "fee", &["unknown", "free", "paid"])?;
    let retention = choice(v, "retention", &["unknown", "allowed", "denied"])?;
    let symbol = choice(
        v,
        "symbol",
        &["unknown", "XAUUSD", "XAUUSDm", "XAUUSDc", "other"],
    )?;
    let confirmed = v["confirmed"].as_bool().ok_or("Chưa kiểm tra mã")?;
    let backup = choice(v, "backup", &["unknown", "eligible", "blocked"])?;
    let proof = choice(v, "evidence", &["unknown", "provider", "support"])?;
    let bproof = choice(v, "backup_evidence", &["unknown", "provider", "support"])?;
    let rejected =
        matches!(access, "mt_only" | "confirmed_no") || cost == "paid" || retention == "denied";
    let decision = |state: &str, reason: &str, plan: V| {
        Ok(
            json!({"status":state,"reason":reason,"plan":plan,"offline":true,"can_connect":false,
            "show_backup":rejected&&proof!="unknown"}),
        )
    };
    let wait = |why: &str| decision("wait", why, V::Null);
    if rejected {
        if proof == "unknown" {
            return wait("Xác minh lý do loại Exness với nhà cung cấp. Chưa chuyển nguồn.");
        }
        if backup == "blocked" {
            return wait(
                "Binance chưa đáp ứng điều kiện. Giữ ngoại tuyến và không mở nguồn thứ ba.",
            );
        }
        if backup != "eligible" || bproof == "unknown" {
            return wait("Cần kiểm tra riêng quyền truy cập Binance Spot tại nơi sử dụng, phí và quyền lưu mẫu.");
        }
        return decision(
            "review_b",
            "Có thể đối chiếu lịch sử BTCUSDT đã được phép. Chưa mở phiên trực tiếp.",
            json!({"provider":"Binance Spot","symbol":"BTCUSDT","channel":"trade","volume":"taker"}),
        );
    }
    match access {
        "technical"=>return wait("Lỗi đăng nhập, cấu hình hoặc đường truyền chưa chứng minh tài khoản bị từ chối. Kiểm tra lại Exness."),
        "missing_menu"=>return wait("Không thấy Quản lý API chưa đủ để kết luận. Hãy hỏi hỗ trợ Exness về tài khoản được phép dùng Trader API."),
        "unknown"=>return wait("Kiểm tra loại tài khoản và quyền Trading → Read-only trong Khu vực cá nhân Exness."),
        _=>{}
    }
    if cost != "free" {
        return wait(
            "Hỏi riêng về phí dữ liệu Bid/Ask XAUUSD. Không tự nâng hạng, nạp tiền hoặc mua gói.",
        );
    }
    if retention != "allowed" {
        return wait("Xác nhận quyền lưu cục bộ và phát lại đoạn lịch sử ngắn trên Mac.");
    }
    if proof == "unknown" {
        return wait("Chọn căn cứ từ nhà cung cấp trước khi xem phương án nguồn.");
    }
    if matches!(symbol, "unknown" | "other") {
        return wait(
            "Đối chiếu đúng mã vàng trên tài khoản. Giữ nguyên tên gốc, không đoán hậu tố.",
        );
    }
    if symbol != "XAUUSD" && !confirmed {
        return wait("Xác nhận lần đầu rằng mã có hậu tố đúng là mã vàng bạn muốn theo dõi.");
    }
    decision(
        "review_a",
        "Có thể đối chiếu lịch sử đã được phép của đúng mã vàng. Chưa mở phiên trực tiếp.",
        json!({"provider":"Exness","symbol":symbol,"channel":"ticks","volume":null}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    fn base() -> V {
        json!({"access":"read_only","fee":"free","retention":"allowed","symbol":"XAUUSD",
            "confirmed":false,"backup":"eligible","evidence":"support","backup_evidence":"provider"})
    }
    #[test]
    fn scope() {
        let mut v = base();
        assert_eq!(review(&v).unwrap()["status"], "review_a");
        v["symbol"] = json!("XAUUSDm");
        assert!(review(&v).unwrap()["plan"].is_null());
        v["confirmed"] = json!(true);
        assert_eq!(review(&v).unwrap()["plan"]["symbol"], "XAUUSDm");
        v["symbol"] = json!("XAUUSD,BTCUSDT");
        assert!(review(&v).is_err());
        v = base();
        v["extra"] = json!("sensitive");
        assert!(review(&v).is_err());
    }
    #[test]
    fn failures_are_not_denials() {
        for a in ["unknown", "technical", "missing_menu"] {
            let mut v = base();
            v["access"] = json!(a);
            let r = review(&v).unwrap();
            assert_eq!(r["show_backup"], false);
            assert!(r["plan"].is_null());
        }
    }
    #[test]
    fn no_switch_without_evidence() {
        let mut v = base();
        v["fee"] = json!("paid");
        v["backup_evidence"] = json!("unknown");
        assert!(review(&v).unwrap()["plan"].is_null());
        v["backup_evidence"] = json!("provider");
        assert_eq!(review(&v).unwrap()["status"], "review_b");
        v["evidence"] = json!("unknown");
        assert!(review(&v).unwrap()["plan"].is_null());
    }
}

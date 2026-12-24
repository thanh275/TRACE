//! Day keys use macOS time zone rules at the recorded instant, never the
//! current machine offset. No process-global TZ changes.
use crate::Res;
use chrono::{DateTime, Datelike, Utc};
use core_foundation::{
    base::TCFType,
    string::CFString,
    timezone::{CFTimeZone, CFTimeZoneCreateWithName, CFTimeZoneGetSecondsFromGMT},
};

pub const ZONES: &[&str] = &[
    "UTC",
    "Asia/Ho_Chi_Minh",
    "Asia/Kuala_Lumpur",
    "Asia/Bangkok",
    "Asia/Singapore",
    "Asia/Hong_Kong",
    "Asia/Tokyo",
    "Asia/Kolkata",
    "Asia/Dubai",
    "Europe/London",
    "Europe/Berlin",
    "Europe/Rome",
    "America/New_York",
    "America/Chicago",
    "America/Los_Angeles",
    "Australia/Sydney",
];
pub struct Zone(CFTimeZone);
impl Zone {
    pub fn new(name: &str) -> Res<Self> {
        if !ZONES.contains(&name) {
            return Err("Múi giờ không được hỗ trợ".into());
        }
        if name == "UTC" {
            return Ok(Self(CFTimeZone::new(0.)));
        }
        let id = CFString::new(name);
        // The create rule transfers ownership. Reject any missing zone.
        unsafe {
            let ptr = CFTimeZoneCreateWithName(std::ptr::null(), id.as_concrete_TypeRef(), 0);
            if ptr.is_null() {
                return Err("Không tải được múi giờ".into());
            }
            Ok(Self(CFTimeZone::wrap_under_create_rule(ptr)))
        }
    }
    pub fn day(&self, ms: i64) -> Res<u32> {
        let sec = ms.div_euclid(1000);
        let delta = unsafe {
            CFTimeZoneGetSecondsFromGMT(self.0.as_concrete_TypeRef(), sec as f64 - 978307200.)
        } as i64;
        let d = DateTime::<Utc>::from_timestamp(sec + delta, 0)
            .filter(|d| (1970..=9999).contains(&d.year()))
            .ok_or("Ngày không hợp lệ")?;
        Ok(d.year() as u32 * 10000 + d.month() * 100 + d.day())
    }
    pub fn today(&self) -> Res<u32> {
        self.day(
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| "Đồng hồ không hợp lệ")?
                .as_millis() as i64,
        )
    }
}
pub fn origin(s: &str) -> Res<i64> {
    DateTime::parse_from_rfc3339(s)
        .map(|d| d.timestamp_millis())
        .map_err(|_| "Thiếu giờ bắt đầu phiên".into())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn calendar_offsets() {
        for name in ZONES {
            Zone::new(name).unwrap();
        }
        let v = origin("2026-12-31T16:30:00Z").unwrap();
        assert_eq!(
            Zone::new("Asia/Ho_Chi_Minh").unwrap().day(v).unwrap(),
            20261231
        );
        assert_eq!(
            Zone::new("Asia/Kuala_Lumpur").unwrap().day(v).unwrap(),
            20270101
        );
        let ny = Zone::new("America/New_York").unwrap();
        assert_eq!(
            ny.day(origin("2026-07-01T04:30:00Z").unwrap()).unwrap(),
            20260701
        );
        assert_eq!(
            ny.day(origin("2026-12-01T04:30:00Z").unwrap()).unwrap(),
            20261130
        );
        assert!(Zone::new("Fake/Zone").is_err());
    }
}

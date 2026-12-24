//! Single-process writer for replay and closed, registered feed archives.
mod archive;
mod minutes;
use serde_json::{json, Value as V};
use std::{
    ffi::{c_char, c_int, c_void, CStr, CString},
    fs::{self, File, OpenOptions},
    io::Write,
    os::fd::AsRawFd,
    path::{Path, PathBuf},
    ptr,
};
use trace_domain::{Res, Tape, INTERVALS, TAPE_IDS};
// Compiled out of the application. Integration tests use disposable directories.
#[inline]
pub fn cut(_point: &str) -> Res<()> {
    #[cfg(feature = "fault-injection")]
    if std::env::var("TRACE_TEST_CUT").as_deref() == Ok(_point) {
        if _point == "no_space" {
            return Err(io(std::io::Error::from_raw_os_error(libc::ENOSPC)));
        }
        std::process::exit(89)
    }
    Ok(())
}
type Callback =
    unsafe extern "C" fn(*mut c_void, c_int, *mut *mut c_char, *mut *mut c_char) -> c_int;
#[link(name = "sqlite3")]
extern "C" {
    fn sqlite3_open(filename: *const c_char, db: *mut *mut c_void) -> c_int;
    fn sqlite3_close(db: *mut c_void) -> c_int;
    fn sqlite3_exec(
        db: *mut c_void,
        sql: *const c_char,
        cb: Option<Callback>,
        data: *mut c_void,
        err: *mut *mut c_char,
    ) -> c_int;
    fn sqlite3_errmsg(db: *mut c_void) -> *const c_char;
}
unsafe extern "C" fn collect(
    p: *mut c_void,
    n: c_int,
    v: *mut *mut c_char,
    _: *mut *mut c_char,
) -> c_int {
    if n > 0 && !v.is_null() && !(*v).is_null() {
        *(p as *mut String) = CStr::from_ptr(*v).to_string_lossy().into_owned()
    }
    0
}
// Avoid spawning the recovery child between close and immediate reopen
// of a different fixture. A child may briefly inherit the flock until exec.
#[cfg(test)]
pub(crate) static STORE_PROCESS_TEST:std::sync::Mutex<()>=std::sync::Mutex::new(());

pub struct Store {
    db: *mut c_void,
    root: PathBuf,
    _lock: File,
}
impl Drop for Store {
    fn drop(&mut self) {
        unsafe {
            sqlite3_close(self.db);
        }
    }
}
pub fn io(e: std::io::Error) -> String {
    e.to_string()
}
impl Store {
    pub fn new(dir: &Path) -> Res<Self> {
        fs::create_dir_all(dir).map_err(io)?;
        let lock = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(dir.join("writer.lock"))
            .map_err(io)?;
        if unsafe { libc::flock(lock.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0 {
            return Err("Đã có lõi TRACE quản lý dữ liệu".into());
        }
        let name = CString::new(dir.join("state.sqlite").as_os_str().as_encoded_bytes())
            .map_err(|_| "path")?;
        let mut db = ptr::null_mut();
        if unsafe { sqlite3_open(name.as_ptr(), &mut db) } != 0 {
            return Err("Không mở được SQLite".into());
        }
        let s = Store {
            db,
            root: dir.to_owned(),
            _lock: lock,
        };
        if s.exec("PRAGMA journal_mode=WAL;")? != "wal" {
            return Err("SQLite WAL unavailable".into());
        }
        s.exec("PRAGMA synchronous=FULL; PRAGMA wal_autocheckpoint=12; PRAGMA journal_size_limit=65536; CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);")?;
        Ok(s)
    }
    fn exec(&self, sql: &str) -> Res<String> {
        let sql = CString::new(sql).map_err(|_| "Invalid SQL")?;
        let mut result = String::new();
        // sqlite3_exec calls collect synchronously, with a live, exclusive result buffer.
        unsafe {
            if sqlite3_exec(
                self.db,
                sql.as_ptr(),
                Some(collect),
                &mut result as *mut String as *mut c_void,
                ptr::null_mut(),
            ) != 0
            {
                return Err(CStr::from_ptr(sqlite3_errmsg(self.db))
                    .to_string_lossy()
                    .into_owned());
            }
        }
        Ok(result)
    }
    fn encoded_value(&self, key: &str) -> Res<String> {
        self.exec(&format!(
            "SELECT v FROM kv WHERE k='{}'",
            key.replace('\'', "''")
        ))
    }
    pub fn get(&self, key: &str) -> Res<V> {
        let txt = self.encoded_value(key)?;
        if txt.is_empty() {
            Ok(V::Null)
        } else {
            serde_json::from_str(&txt).map_err(|_| "Trạng thái không đọc được".into())
        }
    }
    pub fn put(&self, key: &str, v: &V) -> Res<()> {
        self.put_encoded(key, &v.to_string())
    }
    fn put_encoded(&self, key: &str, v: &str) -> Res<()> {
        let sql = format!(
            "INSERT OR REPLACE INTO kv VALUES ('{}','{}')",
            key.replace('\'', "''"),
            v.replace('\'', "''")
        );
        self.exec(&sql).map(|_| ())
    }
    // One writer owns the offline replay. Store the issued pair and its later
    // outcome separately. A rewind must never read a previously verified outcome.
    pub fn record_review(&self, key: &str, row: &V) -> Res<bool> {
        let mut issued = row.clone();
        let mut outcomes = json!({});
        for basis in ["mid", "trade"] {
            let fields = issued[basis].as_object_mut().ok_or("Thiếu bản dự báo")?;
            if !fields.contains_key("p") {
                continue;
            }
            let mut result = json!({});
            for name in ["state", "outcome", "brier", "log_loss"] {
                if let Some(v) = fields.remove(name) {
                    result[name] = v;
                }
            }
            if result["state"] == "scored" {
                outcomes[basis] = result;
            }
        }
        // Compare the exact stored representation. Parsing a decimal float and
        // encoding it again can change the last bit of a score.
        let issued = issued.to_string();
        let prev = self.encoded_value(key)?;
        if !prev.is_empty() && prev != issued {
            return Err("Mẫu gốc thay đổi. Không ghi đè dự báo.".into());
        }
        let result_key = format!("{key}-verified");
        let score = outcomes != json!({});
        let outcomes = outcomes.to_string();
        let old = if score {
            self.encoded_value(&result_key)?
        } else {
            String::new()
        };
        if !old.is_empty() && old != outcomes {
            return Err("Kết quả đã chốt thay đổi.".into());
        }
        if prev.is_empty() || (score && old.is_empty()) {
            self.transaction(|| {
                if prev.is_empty() {
                    self.put_encoded(key, &issued)?;
                }
                if score && old.is_empty() {
                    self.put_encoded(&result_key, &outcomes)?;
                }
                Ok(())
            })?;
        }
        Ok(prev.is_empty())
    }
    fn file(&self, id: &str) -> Res<PathBuf> {
        if !TAPE_IDS.contains(&id) {
            return Err("Sai mã".into());
        }
        Ok(self.root.join(format!("{id}.ndjson")))
    }
    pub fn transaction(&self, write: impl FnOnce() -> Res<()>) -> Res<()> {
        self.exec("BEGIN IMMEDIATE")?;
        if let Err(e) = write().and_then(|_| self.exec("COMMIT").map(|_| ())) {
            let _ = self.exec("ROLLBACK");
            return Err(e);
        }
        Ok(())
    }
    fn purge(&self, id: &str) -> Res<()> {
        let path = self.file(id)?;
        for f in [&path, &path.with_extension("part")] {
            if f.exists() {
                fs::remove_file(f).map_err(io)?
            }
        }
        Ok(())
    }
    // A committed tombstone is authoritative even if unlink is interrupted.
    pub fn remove_group(&self, ids: &[&str], clear_settings: bool, active: &str) -> Res<()> {
        self.transaction(|| {
            for id in ids {
                self.file(id)?;
                if self.get(id)?["pin"] == true {
                    return Err("Hãy bỏ ghim trước khi xóa".into());
                }
                self.put(id, &json!({"removed":true}))?;
                self.exec(&format!("DELETE FROM kv WHERE k GLOB 'notify-{id}-*'"))?;
                self.exec(&format!("DELETE FROM kv WHERE k GLOB 'shadow-{id}-*'"))?;
                // file() above restricts id to a known tape. The dash keeps M separate from M1.
                self.exec(&format!("DELETE FROM kv WHERE k GLOB 'review-{id}-*'"))?;
                self.exec(&format!("DELETE FROM kv WHERE k GLOB 'bench-{id}-*'"))?;
                self.exec(&format!("DELETE FROM kv WHERE k GLOB 'paper-{id}-*'"))?;
                if clear_settings && ids.len() > 1 {
                    let symbol = if super::BTC_IDS.contains(id) {
                        "BTCUSDT"
                    } else {
                        "XAUUSD"
                    };
                    self.put(&format!("desk-{symbol}"),&V::Null)?;
                    self.put(&format!("response-{symbol}"),&V::Null)?;
                    self.put(&format!("bench-pref-{symbol}"), &V::Null)?;
                    // Erase group history on explicit pair removal. A sequence number
                    // alone survives, so a consumed fixture cannot be issued again.
                    self.exec(&format!("DELETE FROM kv WHERE k GLOB 'confirmation-{symbol}-*'"))?;
                }
                if clear_settings {
                    for n in INTERVALS {
                        let key = super::pref_key(id, n);
                        if !self.get(&key)?.is_null() {
                            self.put(&key, &V::Null)?;
                        }
                    }
                }
                cut("during_delete")?;
            }
            if ids.contains(&active) {
                self.put("session", &json!({"dirty":false,"id":null,"at":0}))?
            }
            Ok(())
        })?;
        cut("committed_delete")?;
        for id in ids {
            if let Err(e) = self.purge(id) {
                eprintln!("TRACE: chờ dọn {id}: {e}")
            }
        }
        Ok(())
    }
    fn quarantine(&self, path: &Path) -> Res<()> {
        let tag = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_err(|_| "clock")?
            .as_nanos();
        fs::rename(path, path.with_extension(format!("{tag}-incomplete"))).map_err(io)
    }
    pub fn recover(&self) -> Res<String> {
        let mut notes = vec![];
        for id in TAPE_IDS {
            let entry = self.get(id)?;
            let path = self.file(id)?;
            let tmp = path.with_extension("part");
            if entry["removed"] == true {
                if self.purge(id).is_err() {
                    notes.push(format!("{id} đã gỡ, còn tệp chờ dọn."))
                }
                continue;
            }
            if tmp.exists() {
                self.quarantine(&tmp)?;
                notes.push(format!("{id} đã cách ly đoạn ghi dở chưa xác nhận."));
                cut("during_recovery")?;
            }
            if path.exists() && entry.is_null() {
                let mut tape = Tape::load(id)?;
                match self.attach(&mut tape, u64::MAX, "", true) {
                    Ok(_) => notes.push(format!("{id} đã lập lại chỉ mục đoạn hoàn chỉnh.")),
                    Err(e) => notes.push(format!("{id} chưa thể lập chỉ mục. {e}")),
                }
            }
        }
        let count = fs::read_dir(&self.root)
            .map_err(io)?
            .flatten()
            .filter(|e| e.file_name().to_string_lossy().ends_with("-incomplete"))
            .count();
        if count > 0 {
            notes.push(format!(
                "Có {count} đoạn đã cách ly, không đưa vào biểu đồ."
            ));
        }
        Ok(notes.join(" "))
    }
    pub fn list(&self) -> Res<Vec<V>> {
        let mut items = vec![];
        for id in TAPE_IDS {
            let entry = self.get(id)?;
            if !entry.is_null() && entry["removed"] != true {
                items.push(entry)
            }
        }
        Ok(items)
    }
    pub fn used(&self) -> Res<u64> {
        let mut n = 0;
        for dir in self.market_folders()? {
        for f in fs::read_dir(dir).map_err(io)? {
            let f = f.map_err(io)?;
            if f.file_type().map_err(io)?.is_file() {
                n += f.metadata().map_err(io)?.len()
            }
        }
        }
        Ok(n)
    }
    pub fn make_space(&self, quota: u64, incoming: u64, active: &str) -> Res<()> {
        if self.used()?.saturating_add(incoming)<=quota{return Ok(())}
        let mut all = self.list()?;
        all.extend(self.minute_blocks()?);
        all.extend(self.captures()?);
        all.sort_by_key(|v| v["origin"].as_str().unwrap_or("").to_string());
        for entry in all {
            if self.used()?.saturating_add(incoming) <= quota {
                return Ok(());
            }
            let id = entry["id"].as_str().ok_or("metadata")?;
            if id != active && entry["pin"] != true {
                if entry["m1"]==true{fs::remove_file(self.root.join(id)).map_err(io)?;}else if entry["archive"]==true{
                    self.archive(&json!({"op":"archive_delete","key":id,"confirm":true}),quota)?;
                }else{
                    self.remove_group(&[id], false, active)?
                }
            }
        }
        if self.used()?.saturating_add(incoming) > quota {
            return Err("Hạn mức không đủ. Giữ phiên đang mở và phần ghim.".into());
        }
        Ok(())
    }
    // For the deterministic lab a complete tape is one journal block. An event
    // is admitted to the view only once its knowledge time has been reached.
    fn encoded(t: &Tape) -> Res<Vec<u8>> {
        let mut data = Vec::new();
        for row in &t.events {
            let line = row.to_string();
            writeln!(
                &mut data,
                "{:08x} {}",
                crc32fast::hash(line.as_bytes()),
                line
            )
            .map_err(io)?
        }
        Ok(data)
    }
    // Comparison never attaches, recreates or repairs an archived tape.
    pub fn archived(&self, id: &str) -> Res<Tape> {
        let item = self.get(id)?;
        if item["id"] != id || item["removed"] == true {
            return Err("Chưa lưu mẫu này hoặc mẫu đã được gỡ.".into());
        }
        let tape = Tape::load(id)?;
        let reference = Self::encoded(&tape)?;
        let path = self.file(id)?;
        if item["bytes"] != reference.len()
            || item["crc"] != crc32fast::hash(&reference)
            || fs::symlink_metadata(&path).map_err(io)?.len() != reference.len() as u64
            || fs::read(path).map_err(io)? != reference
        {
            return Err("Mẫu lưu không khớp. Giữ nguyên tệp và dừng đối chiếu.".into());
        }
        Ok(tape)
    }
    pub fn attach(&self, t: &mut Tape, quota: u64, active: &str, restore: bool) -> Res<String> {
        let path = self.file(&t.id)?;
        let tmp = path.with_extension("part");
        let entry = self.get(&t.id)?;
        let confirmed = entry["bytes"].is_u64();
        let mut msg = String::new();
        if entry["removed"] == true && restore {
            return Err("Đoạn đã gỡ. Không tự nạp lại.".into());
        }
        if entry["removed"] == true {
            for f in [&path, &tmp] {
                if f.exists() {
                    fs::remove_file(f).map_err(io)?
                }
            }
        }
        if tmp.exists() {
            self.quarantine(&tmp)?;
            msg = "Đã cách ly đoạn ghi dở chưa xác nhận.".into()
        }
        if !path.exists() && confirmed {
            return Err("Mất đoạn đã xác nhận. Tạm khóa phiên, kiểm tra kho.".into());
        }
        let data = Self::encoded(t)?;
        let digest = crc32fast::hash(&data);
        if !path.exists() {
            if restore {
                return Err("Chưa có dữ liệu đã ghi".into());
            }
            self.make_space(quota, data.len() as u64 + 32768, active)?;
            let mut f = OpenOptions::new()
                .create_new(true)
                .append(true)
                .open(&tmp)
                .map_err(io)?;
            let (first, second) = data.split_at(data.len() / 2);
            f.write_all(first).map_err(io)?;
            cut("partial")?;
            cut("no_space")?;
            f.write_all(second).map_err(io)?;
            f.sync_all().map_err(io)?;
            cut("synced_temp")?;
            fs::rename(&tmp, &path).map_err(io)?;
            File::open(&self.root)
                .and_then(|d| d.sync_all())
                .map_err(io)?;
            cut("before_index")?;
        } else if !confirmed {
            msg = "Đã kiểm tra và lập lại chỉ mục của đoạn hoàn tất.".into()
        }
        let bytes = fs::read(&path).map_err(io)?;
        if bytes != data || confirmed && (entry["crc"] != digest || entry["bytes"] != bytes.len()) {
            return Err("Sai dữ liệu đã ghi. Dừng phiên và giữ tệp để đối chiếu.".into());
        }
        let mut events = Vec::new();
        for line in std::str::from_utf8(&bytes).map_err(|_| "encoding")?.lines() {
            let (_, body) = line.split_once(' ').ok_or("framing")?;
            events.push(serde_json::from_str(body).map_err(|_| "record")?)
        }
        t.events = events;
        if !confirmed {
            self.put(&t.id,&json!({"id":t.id,"origin":t.start,"bytes":bytes.len(),"crc":digest,"pin":false,"rows":t.events.len()}))?
        }
        if !confirmed {
            cut("after_index")?;
        }
        Ok(msg)
    }
}

//! User-initiated check. The helper accepts aggregate facts and an optional filtered question. A key never
//! goes through Rust, the WebView, arguments, logs or persisted TRACE state.
use super::*;

struct Probe(Child);
impl Drop for Probe {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
pub fn check(app: AppHandle, mut req: Value) -> Result<Value, String> {
    let state = app.state::<Mutex<Host>>();
    let dispatch = |p: &Value| -> Result<Value, String> {
        let mut h = state.lock().map_err(|_| "Lõi bận")?;
        if h.test {
            return Err("QA không dùng mạng".into());
        }
        let v = h.call(p)?;
        if let Some(e) = v["error"].as_str() {
            return Err(e.to_owned());
        }
        Ok(v)
    };
    let filtered = req["op"] == "ask_filtered";
    req["op"] = json!("lab_read");
    let pre = dispatch(&req)?;
    if pre["capacity"]["remaining"].as_u64().unwrap_or(0) == 0
        || pre["budget"]["version"] != req["version"]
        || pre["capacity"]["date"] != req["date"]
    {
        return Err("Hạn mức không khả dụng. Kiểm tra lại hai trần.".into());
    }
    req["op"] = json!("lab_flow");
    let snapshot = dispatch(&req)?;
    let facts = &snapshot["answer"]["aggregate"];
    let mut packet = facts.clone();
    if filtered {
        let question = req["question"]
            .as_str()
            .filter(|q| !q.is_empty() && q.len() <= 256)
            .ok_or("Câu hỏi không hợp lệ")?;
        if req["consent"] != "ONCE"
            || !matches!(req["formula"].as_str(), Some("buy-sell" | "buy+sell"))
            || req["preview"] != json!({"buy":facts["buy"],"sell":facts["sell"]})
        {
            return Err("Hãy xem lại nội dung trước khi gửi".into());
        }
        packet["question"] = json!(question);
        packet["operation"] = req["formula"].clone();
    }
    let raw = packet.to_string();
    if raw.len() > 512 || facts["formula"] != "buy-sell" {
        return Err("Thiếu bằng chứng".into());
    }
    let mut p = Probe(
        Command::new(
            std::env::current_exe()
                .map_err(|_| "Thiếu đường dẫn")?
                .with_file_name("trace-deepseek"),
        )
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "Không mở được bước xác nhận trên Mac")?,
    );
    let mut input = p.0.stdin.take().ok_or("Không mở được đầu vào")?;
    let mut out = BufReader::new(p.0.stdout.take().ok_or("Không mở được đầu ra")?);
    let mut line = String::new();
    writeln!(input, "{raw}").map_err(|_| "Không mở được xác nhận")?;
    out.read_line(&mut line).map_err(|_| "Xác nhận bị ngắt")?;
    if line.trim() != "READY" {
        return Err("Đã dừng trước khi gửi. Không trừ hạn mức.".into());
    }
    // Recheck generation, view time and aggregate after the user interaction.
    if dispatch(&req)?["answer"] != snapshot["answer"] {
        return Err("Dữ liệu đã thay đổi".into());
    }
    req["op"] = json!("lab_ticket");
    let mut ticket = dispatch(&req)?;
    if ticket["reserved"] != true {
        return Err("Chưa cấp hạn mức".into());
    }
    line.clear();
    let returned = writeln!(input, "SEND_ONCE").is_ok() && out.read_line(&mut line).is_ok();
    let result = if returned {
        serde_json::from_str::<Value>(&line).unwrap_or(Value::Null)
    } else {
        Value::Null
    };
    let verified = &result["facts"] == facts;
    if verified {
        let receipt =
            json!({"v":1,"op":"budget_receipt","ticket":ticket["ticket"],"usage":result["usage"]});
        if let Ok(settled) = dispatch(&receipt) {
            ticket = settled;
        }
    }
    ticket["verified"] = json!(verified);
    ticket["answer"] = snapshot["answer"].clone();
    ticket["id"] = snapshot["id"].clone();
    ticket["gen"] = snapshot["gen"].clone();
    ticket["at"] = snapshot["at"].clone();
    Ok(ticket)
}

use super::*;
use std::sync::atomic::{AtomicBool, Ordering};
static BUSY: AtomicBool = AtomicBool::new(false);
static API_BUSY: AtomicBool = AtomicBool::new(false);
struct Lock(&'static AtomicBool);
impl Drop for Lock {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Release)
    }
}
struct Worker(Child);
impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
fn dispatch(app: &AppHandle, r: &Value) -> Result<Value, String> {
    let state = app.try_state::<Mutex<Host>>().ok_or("Ứng dụng đã đóng")?;
    let mut h = state.lock().map_err(|_| "Lỗi lõi")?;
    if h.test {
        return Err("Kiểm thử không dùng mạng".into());
    }
    let result = h.call(r)?;
    if let Some(e) = result["error"].as_str() {
        return Err(e.to_owned());
    }
    Ok(result)
}
fn helper(mode: &str) -> Result<Worker, String> {
    let exe = std::env::current_exe()
        .map_err(|_| "Không tìm thấy ứng dụng")?
        .with_file_name("trace-advisor");
    Ok(Worker(
        Command::new(exe)
            .arg(mode)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "Thiếu trợ lý")?,
    ))
}
fn line(reader: &mut BufReader<ChildStdout>) -> Result<String, String> {
    let mut s = String::new();
    reader.read_line(&mut s).map_err(|_| "Lỗi đọc phản hồi")?;
    Ok(s.trim().into())
}
fn local(text: &str, bench: bool) -> Result<Value, String> {
    let mut worker = helper(if bench { "benchmark" } else { "local" })?;
    {
        writeln!(worker.0.stdin.take().ok_or("Đầu vào")?, "{text}")
            .map_err(|_| "Lỗi gói dữ liệu")?
    }
    let s = line(&mut BufReader::new(worker.0.stdout.take().ok_or("Đầu ra")?))?;
    let result: Value = serde_json::from_str(&s).map_err(|_| {
        "Ollama chưa phản hồi hợp lệ. Kiểm tra dịch vụ và model qwen3.8:27b-mlx trên Mac."
    })?;
    if result["status"] == "missing" {
        return Err("Chưa có bản local. Mở Terminal và chạy ollama pull qwen3.8:27b-mlx. TRACE không tự tải hoặc đổi model.".into());
    }
    if bench && matches!(result["status"].as_str(), Some("formula" | "length")) {
        return Ok(result);
    }
    if result["status"] == "formula" {
        return Err("Model trả công thức ngoài phạm vi. Đã loại phản hồi.".into());
    }
    if result["status"] == "length" {
        return Err("Model vượt giới hạn độ dài. Đã loại phản hồi.".into());
    }
    Ok(result)
}
fn chat_login(packet: &Value, consent: &Value) -> Result<Value, String> {
    if consent != "CHATGPT_ONCE" {
        return Err("Cần xác nhận gửi một lần tới ChatGPT".into());
    }
    let mut worker = helper("codex")?;
    writeln!(worker.0.stdin.take().ok_or("Đầu vào")?, "{packet}")
        .map_err(|_| "Không gửi được gói tổng hợp")?;
    let text = line(&mut BufReader::new(worker.0.stdout.take().ok_or("Đầu ra")?))?;
    let result: Value =
        serde_json::from_str(&text).map_err(|_| "Chưa nhận được bốn trọng số hợp lệ từ Codex")?;
    match result["status"].as_str() {
        Some("missing") => Err("Chưa tìm thấy Codex CLI. Có thể chọn ChatGPT thủ công.".into()),
        Some("login") => Err("Mở Terminal, chạy codex login và chọn đăng nhập ChatGPT.".into()),
        Some(_) => Err(
            "Codex chưa trả lời. Kiểm tra mạng và hạn mức ChatGPT. TRACE không tự thử lại.".into(),
        ),
        None => Ok(result),
    }
}
pub fn request(app: &AppHandle, p: &Value, background: bool) -> Result<Value, String> {
    // Local inference and one consented cloud call can run alongside each other.
    let bench = p["op"] == "advisor_bench";
    let chat_test = bench && p["engine"] == "codex";
    let key = &p["key"];
    let current = if bench {
        Value::Null
    } else {
        dispatch(app, &json!({"v":1,"op":"study_snapshot","key":key}))?
    };
    let busy = if chat_test
        || matches!(
            current["mode"].as_str(),
            Some("cloud" | "openai" | "anthropic" | "codex")
        ) {
        &API_BUSY
    } else {
        &BUSY
    };
    if busy.swap(true, Ordering::AcqRel) {
        return Err("Đang có một lượt cùng loại. Chờ lượt này hoàn tất.".into());
    }
    let _lock = Lock(busy);
    if p["op"] == "advisor_bench" {
        let mut rows = Vec::new();
        for case in 0..(if chat_test { 1 } else { 3 }) {
            let packet = dispatch(app, &json!({"v":1,"op":"study_probe","case":case}))?;
            let response = if chat_test {
                chat_login(&packet, &p["consent"])
            } else {
                local(&packet.to_string(), true)
            }
            .map_err(|e| format!("Mẫu {}/3 · {e}", case + 1))?;
            if response["status"].is_string() {
                rows.push(response);
                continue;
            }
            let validated = dispatch(
                app,
                &json!({"v":1,"op":"study_probe","case":case,"weights":response["weights"]}),
            )?;
            if validated["checked"] != true {
                return Err("Chưa đối chiếu được kết quả".into());
            }
            rows.push(response);
        }
        return Ok(json!({"rows":rows}));
    }

    let mode = current["mode"].as_str().ok_or("Chưa chọn AI")?;
    if current["packet"]["ready"] != true {
        return Err("Cần ít nhất 20 nến hoàn chỉnh".into());
    }
    if current["library"].as_array().is_some_and(|a| a.len() >= 24) {
        return Err("Đã đủ 24 công thức bổ sung. Đang chấm, không gọi thêm.".into());
    }
    if !background && p["stamp"] != current["stamp"] {
        return Err("Mốc đã đổi, mở lại bảng".into());
    }
    if background
        && (!matches!(mode, "local" | "hybrid")
            || current["online"] != true
            || current["autoLocal"] != true
            || p["end"] != current["state"]["last"])
    {
        return Err("Không chạy nền".into());
    }
    let mut packet = current["packet"].clone();
    let mut result = Value::Null;
    let mut local_ms = 0;
    if mode == "codex" {
        result = chat_login(&packet, &p["consent"])?;
    }
    if matches!(mode, "local" | "hybrid") {
        result = local(&packet.to_string(), false)?;
        local_ms = result["ms"].as_u64().unwrap_or(0);
        packet["proposal"] = result["weights"].clone()
    }
    let cloud = !background && matches!(mode, "cloud" | "hybrid" | "openai" | "anthropic");
    if cloud {
        let b = dispatch(app, &json!({"v":1,"op":"budget_read","gen":p["gen"]}))?;
        let (provider, hold) = match mode {
            "openai" => ("openai", 2_048_000),
            "anthropic" => ("anthropic", 5_376_000),
            _ => ("cloud", 1_536_000),
        };
        if b["capacity"]["available"].as_u64().unwrap_or(0) < hold {
            return Err("Cần đủ ngân sách ngày và tháng".into());
        }
        let mut worker = helper(provider)?;
        let mut input = worker.0.stdin.take().ok_or("Đầu vào")?;
        let mut out = BufReader::new(worker.0.stdout.take().ok_or("Đầu ra")?);
        writeln!(input, "{packet}").map_err(|_| "Lỗi gửi tóm tắt")?;
        if line(&mut out)? != "READY" {
            return Err("Đã dừng trước khi trừ hạn mức".into());
        }
        let auth = dispatch(
            app,
            &json!({"v":1,"op":"study_ticket","key":key,"stamp":current["stamp"],"packet":current["packet"],
     "version":b["budget"]["version"],"date":b["capacity"]["date"]}),
        )?;
        if auth["reserved"] != true {
            return Err("Chưa giữ được ngân sách".into());
        }
        writeln!(input, "SEND_ONCE").map_err(|_| "Kiểm tra khoản dự phòng")?;
        result = serde_json::from_str(&line(&mut out)?)
            .map_err(|_| "Thiếu phản hồi, giữ nguyên dự phòng")?;
        let settled = dispatch(
            app,
            &json!({"v":1,"op":"budget_receipt","ticket":auth["ticket"],"usage":result["usage"]}),
        )?;
        result["charge"] = settled["receipt"]["charge"].clone();
        result["ms"] = json!(local_ms.saturating_add(result["ms"].as_u64().unwrap_or(0)));
    } else if result.is_null() {
        return Err("Chưa bật nhà cung cấp".into());
    }
    let engine = if background { "local" } else { mode };
    dispatch(
        app,
        &json!({"v":1,"op":"study_propose","stamp":current["stamp"],"packet":current["packet"],"engine":engine,"key":key,
     "weights":result["weights"],"model":result["model"],"ms":result["ms"],"charge":result["charge"],"localProposal":packet["proposal"]}),
    )?;
    Ok(result)
}

// A chat has its own process and never calls study_propose, even for a JSON answer.
static CHAT_BUSY: AtomicBool = AtomicBool::new(false);
pub fn chat(app: &AppHandle, p: &Value) -> Result<Value, String> {
    let key = &p["key"];
    let demo = p["sample"] == true;
    let current = if demo {
        if !matches!(p["engine"].as_str(), Some("codex" | "local")) {
            return Err("Chọn AI thử chat".into());
        }
        if app
            .state::<Mutex<Host>>()
            .lock()
            .map_err(|_| "Không đọc được trạng thái")?
            .test
        {
            return Err("Kiểm thử ngoại tuyến".into());
        }
        json!({"mode":p["engine"],"context":{"pair":"TESTUSDT","frameSec":60,
          "closedBarsUtcOHLC":[[1800,5,6,3,4],[1860,4,9,2,7]],"lastUTC":1920}})
    } else {
        dispatch(app, &json!({"op":"chat_snapshot","key":key,"v":1}))?
    };
    let mode = current["mode"].as_str().ok_or("Chọn AI cho tab")?;
    if current["session"] != p["session"] {
        return Err("Cấu hình tab đã đổi. Mở lại khung chat.".into());
    }
    let question = if demo {
        "Dữ liệu giả. Chỉ nêu tên cặp và giá đóng cửa mới nhất trong mảng nến [giờ,mở,cao,thấp,đóng]."
    } else {
        p["question"]
            .as_str()
            .map(str::trim)
            .filter(|s| !s.is_empty() && s.len() <= 800)
            .ok_or("Câu hỏi trống hoặc quá dài")?
    };
    let previous = p["previous"].as_str().unwrap_or("");
    let mut packet = json!({"data":current["context"],"question":question});
    if !demo && !previous.is_empty() && previous.len() <= 720 {
        packet["previous"] = json!(previous)
    }
    if packet.to_string().len() > 2700 {
        packet.as_object_mut().unwrap().remove("previous");
    }
    // Prioritize current prices over optional chart decoration for long messages.
    if packet.to_string().len() > 2700 {
        packet["data"].as_object_mut().unwrap().remove("layers");
    }
    if packet.to_string().len() > 2700 {
        if let Some(bars) = packet["data"]["closedBarsUtcOHLC"].as_array_mut() {
            bars.drain(..bars.len().saturating_sub(1));
        }
    }
    if packet.to_string().len() > 2700 {
        return Err("Rút gọn câu hỏi để vừa giới hạn ngữ cảnh".into());
    }
    if p["consent"] != "CHAT_ONCE" {
        return Err("Cần xác nhận gửi tin".into());
    }
    if CHAT_BUSY.swap(true, Ordering::AcqRel) {
        return Err("Đang trả lời tin nhắn trước".into());
    }
    let _lock = Lock(&CHAT_BUSY);
    let paid = matches!(mode, "cloud" | "openai" | "anthropic");
    if !paid && !matches!(mode, "codex" | "local") {
        return Err("Chọn AI có kết nối trực tiếp".into());
    }
    let mut worker = helper(&format!("chat-{mode}"))?;
    let mut input = worker.0.stdin.take().ok_or("Đầu vào")?;
    let mut out = BufReader::new(worker.0.stdout.take().ok_or("Đầu ra")?);
    let budget = if paid {
        Some(dispatch(
            app,
            &json!({"v":1,"op":"budget_read","gen":p["gen"]}),
        )?)
    } else {
        None
    };
    if let Some(b) = &budget {
        let need = match mode {
            "openai" => 2_048_000,
            "anthropic" => 5_376_000,
            _ => 1_536_000,
        };
        if b["capacity"]["available"].as_u64().unwrap_or(0) < need {
            return Err("Cần đặt đủ ngân sách API ngày và tháng".into());
        }
    }
    writeln!(input, "{packet}").map_err(|_| "Lỗi gói chat")?;
    let ticket = if let Some(b) = budget {
        if line(&mut out)? != "READY" {
            return Err("Đã hủy trước khi gửi".into());
        }
        let auth = dispatch(
            app,
            &json!({"v":1,"op":"chat_ticket","key":key,"session":current["session"],
            "version":b["budget"]["version"],"date":b["capacity"]["date"]}),
        )?;
        if auth["reserved"] != true {
            return Err("Không đủ hạn mức".into());
        }
        writeln!(input, "SEND_ONCE").map_err(|_| "Kiểm tra khoản dự phòng")?;
        Some(auth["ticket"].clone())
    } else {
        None
    };
    drop(input);
    let result: Value = serde_json::from_str(&line(&mut out)?)
        .map_err(|_| "Không nhận được câu trả lời. Kiểm tra kết nối AI.")?;
    if let Some(ticket) = ticket {
        dispatch(
            app,
            &json!({"v":1,"op":"budget_receipt","ticket":ticket,"usage":result["usage"]}),
        )?;
    }
    let msg = result["answer"]
        .as_str()
        .map(str::trim)
        .filter(|s| !s.is_empty() && s.len() <= 12000)
        .ok_or(match result["status"].as_str() {
            Some("login") => "Hãy đăng nhập ChatGPT trong Codex",
            Some("missing") => "Thiếu model hoặc ứng dụng đã chọn",
            _ => "AI chưa trả lời. Kiểm tra kết nối và hạn mức.",
        })?;
    Ok(json!({"answer":msg,"asOf":current["context"]["lastUTC"]}))
}

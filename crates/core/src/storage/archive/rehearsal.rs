use super::*;
use trace_domain::market::journal::{inspect_for_paper, settlement::rehearsal::Replay};

impl Store {
    pub(super) fn rehearse(&self, items: &[V], r: &V, quota: u64) -> Res<V> {
        let mask = r["mask"]
            .as_u64()
            .filter(|m| (2..=7).contains(m) && m & 2 != 0)
            .ok_or("Cần Bid/Ask")?;
        let root = format!("m5-research-BTCUSDT-{mask}");
        let latest = self.get(&root)?.as_u64().unwrap_or(0);
        let version = r["version"].as_u64().unwrap_or(latest);
        if version > latest || version == 0 && latest > 0 {
            return Err("Sai lượt".into());
        }
        let prev = self.get(&format!("{root}-{version}"))?;
        let compared = self.active_frames(mask)?;
        let actions = r["action"].as_str();
        if actions == Some("read") {
            return Ok(
                json!({"latest":latest,"run":prev,"available":!compared.is_null(),"plan":compared["key"],"sizing":compared["registration"]["sizing"],"zones":trace_domain::calendar::ZONES}),
            );
        }
        let append = actions == Some("extend");
        if !matches!(actions, Some("extend" | "start"))
            || r["ack"] != "REPLAY_ONLY"
            || r["latest"] != latest
        {
            return Err("Mở lại lượt diễn tập".into());
        }
        let (config, group, first, number) = if append {
            if prev.is_null() || r["length"] != prev["seals"].as_array().map_or(0, Vec::len) {
                return Err("Dữ liệu đã thay đổi".into());
            }
            (
                prev["config"].clone(),
                prev["group"].clone(),
                prev["first"].clone(),
                version,
            )
        } else {
            if compared.is_null() || r["plan"] != compared["key"] {
                return Err("Cần lượt đa khung còn hiệu lực".into());
            }
            let mut config = compared;
            config["rules"]=json!(self.compare_options(mask,now_ms()?)?.into_iter().map(|v|json!({"id":v["rule"]["id"],"basis":v["basis"],"horizon_s":v["horizon_s"],"key":v["key"],"expires_ms":v["expires_ms"]})).collect::<Vec<_>>());
            let mut group = json!({"fee":0,"currency":"USDT"});
            for k in [
                "capital",
                "step",
                "daily",
                "position",
                "portfolio",
                "zone",
                "drawdown_bps",
                "loss_streak",
            ] {
                if !r["group"][k].is_null() {
                    group[k] = r["group"][k].clone()
                }
            }
            if r["group"]["currency"] != "USDT" {
                return Err("Chọn USDT cho BTCUSDT".into());
            }
            (config, group, r["first"].clone(), latest + 1)
        };
        let mut replay = Replay::new(&config, &group)?;
        let mut seals = vec![];
        let mut previous = None;
        let mut finished = false;
        for (index, item) in items
            .iter()
            .enumerate()
            .skip_while(|(_, x)| x["id"] != first)
        {
            if item["purpose"] != "research" || item["mask"] != mask {
                continue;
            }
            let id = item["id"].as_str().ok_or("Sai mã phiên")?;
            let f = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW)
                .open(self.root.join(format!("btc-{id}.m3log")))
                .map_err(io)?;
            let mut file = ResearchFile(f, crc32fast::Hasher::new());
            let (data, segment) = inspect_for_paper(&mut file)?;
            if data["source"] != "BINANCE_SPOT"
                || data["symbol"] != "BTCUSDT"
                || data["frame"]["mask"] != mask
            {
                return Err("Sai phạm vi".into());
            }
            let separate = previous.is_some_and(|p| p + 1 != index);
            let seal =
                json!({"id":id,"bytes":item["bytes"],"crc":file.1.finalize(),"separate":separate});
            if append && prev["seals"].get(seals.len()).is_some_and(|s| s != &seal) {
                return Err("Lịch sử gốc đã đổi. Giữ nguyên sổ cũ.".into());
            }
            seals.push(seal);
            previous = Some(index);
            replay.push(segment, separate)?;
            if item["id"] == r["last"] {
                finished = true;
                break;
            }
        }
        if !finished
            || seals[0]["id"] != first
            || append && seals.len() <= prev["seals"].as_array().unwrap().len()
        {
            return Err("Chọn đúng khoảng phiên nghiên cứu, chỉ nối thêm về sau".into());
        }
        let run = json!({"version":number,"group":group,"config":config,"first":first,"last":r["last"],"seals":seals,"report":replay.view()});
        if self
            .used()?
            .saturating_add(run.to_string().len() as u64 + 32768)
            > quota
        {
            return Err("Chưa đủ dung lượng lưu sổ".into());
        }
        self.transaction(|| {
            self.put(&format!("{root}-{number}"), &run)?;
            if !append {
                self.put(&root, &json!(number))?
            }
            Ok(())
        })?;
        Ok(json!({"run":run}))
    }
}

impl Store {
    pub(super) fn live_book(&self, items: &[V], r: &V, quota: u64) -> Res<V> {
        use trace_domain::market::journal::settlement::rehearsal::checkpoint::{
            read, report, save, Recovery,
        };
        let mask = r["mask"]
            .as_u64()
            .filter(|m| (2..=7).contains(m) && m & 2 != 0)
            .ok_or("Sai kênh")?;
        let version = r["version"]
            .as_u64()
            .filter(|n| *n > 0)
            .ok_or("Chọn nhóm nguồn")?;
        let model = self.get(&format!("m5-research-BTCUSDT-{mask}-{version}"))?;
        if model["version"] != version {
            return Err("Không có nhóm".into());
        }
        let name = format!("spot-{mask}-{version}.state");
        let path = self.root.join(&name);
        let action = r["action"].as_str().ok_or("Thiếu thao tác")?;
        let mut state = if path.try_exists().map_err(io)? {
            read(&path)?
        } else {
            V::Null
        };
        if !state.is_null()
            && (state["version"] != version
                || state["config"]["mask"] != mask
                || state["group"] != model["group"])
        {
            return Err("Trạng thái sai nhóm".into());
        }
        if action == "read" {
            if state.is_null() {
                return Ok(json!({"run":null}));
            }
            return Ok(
                json!({"run":{"version":version,"group":state["group"],"report":report(&state)?,"updated":state["updated_ms"],"proof":state["snapshot"]["proof"]["end"],"anchor":state["anchor"]["proof"]["end"],"history":state["history"]}}),
            );
        }
        let free = quota.saturating_sub(self.used()?).saturating_sub(65536);
        if action == "attach" {
            if r["ack"] != "SIMULATE_ONLY"
                || !matches!(r["purpose"].as_str(), Some("research" | "preview"))
            {
                return Err("Sổ trực tiếp chỉ dùng khi xem hoặc nghiên cứu".into());
            }
            if state.is_null() {
                let compared = self.active_frames(mask)?;
                if compared.is_null() || compared["key"] != model["config"]["key"] {
                    return Err("Khung đã đổi hoặc hết hạn. Cần nhóm đã kiểm chứng mới".into());
                }
                let mut config = model["config"].clone();
                config["live"] = json!(true);
                config["rules"]=json!(self.compare_options(mask,now_ms()?)?.into_iter().map(|v|json!({"id":v["rule"]["id"],"basis":v["basis"],"horizon_s":v["horizon_s"],"key":v["key"],"expires_ms":v["expires_ms"]})).collect::<Vec<_>>());
                state = json!({"version":version,"source":"BINANCE_SPOT","symbol":"BTCUSDT","purpose":"paper","config":config,"group":model["group"],"history":[],"created_ms":now_ms()?});
            } else {
                let current = self.active_frames(mask)?;
                if current["key"] != state["config"]["key"] {
                    state["config"]["exit_only"] = json!(true)
                }
            }
            state["limit"] = json!(free.min(32 * 1024 * 1024));
            if free < state.to_string().len() as u64 + 1048576 {
                return Err("Thiếu chỗ lưu sổ".into());
            }
            report(&state)?;
            save(&path, &state)?;
            return Ok(json!({"name":name}));
        }
        if state.is_null() || !matches!(action, "preview" | "approve") {
            return Err("Thiếu sổ trực tiếp".into());
        }
        let mut recovery = Recovery::new(&state)?;
        let mut ids = vec![];
        for it in items.iter().skip_while(|i| i["id"] != r["first"]) {
            if it["mask"] != mask || it["purpose"] != "research" {
                return Err("Chỉ dùng phiên nghiên cứu liên tiếp cùng kênh".into());
            }
            let id = it["id"].as_str().ok_or("Sai mã")?;
            let file = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW)
                .open(self.root.join(format!("btc-{id}.m3log")))
                .map_err(io)?;
            let mut reader = ResearchFile(file, crc32fast::Hasher::new());
            let (meta, s) = inspect_for_paper(&mut reader)?;
            if meta["symbol"] != "BTCUSDT" || meta["source"] != "BINANCE_SPOT" {
                return Err("Sai nguồn".into());
            }
            recovery.push(s)?;
            ids.push(json!([id, reader.1.finalize()]));
            if it["id"] == r["last"] {
                break;
            }
        }
        if ids.last().is_none_or(|v| v[0] != r["last"]) {
            return Err("Thiếu phiên cuối".into());
        }
        let proposed = recovery.finish(&state)?;
        let preview = json!({"version":version,"mask":mask,"updated":state["updated_ms"],"ids":ids,"before":report(&state)?,"after":proposed["report"],"changed":proposed["changed"]});
        if action == "preview" {
            return Ok(json!({"preview":preview}));
        }
        if r["ack"] != "APPROVE_RECOVERY" || r["preview"] != preview {
            return Err("Cần duyệt lại chênh lệch".into());
        }
        state["history"]
            .as_array_mut()
            .ok_or("Sai lịch sử")?
            .push(json!({"approved_ms":now_ms()?,"review":preview}));
        state["snapshot"] = proposed["snapshot"].clone();
        state["anchor"] = V::Null;
        if state.to_string().len() as u64 > free {
            return Err("Thiếu chỗ lưu đối soát".into());
        }
        save(&path, &state)?;
        Ok(json!({"approved":true}))
    }
}

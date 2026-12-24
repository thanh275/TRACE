//! M5 simulated replay. One step = 0.01 BTC or 0.01 oz. Quotes in
//! cents therefore give exact amounts in 1/10000 quote currency per step.
mod protection;
pub mod research;
use crate::{
    market_mask,
    paper::{Action, Book, Error, Limits},
    Res, Tape,
};
use protection::Protection;
use serde_json::{json, Value as V};

const MAX: u64 = 1_000_000_000_000;
fn number(v: &V) -> Res<u64> {
    v.as_u64()
        .filter(|x| *x > 0 && *x <= MAX)
        .ok_or_else(|| "Số tiền không hợp lệ".into())
}
pub fn terms(t: &Tape, config: &V) -> Res<(u64, Limits, u64)> {
    let currency = if t.symbol == "BTCUSDT" { "USDT" } else { "USD" };
    group_limits(currency,config)
}
pub fn group_limits(currency:&str,config:&V)->Res<(u64,Limits,u64)>{
    if config["currency"] != currency {
        return Err(format!(
            "Cần {currency} cho cặp này vì chưa có tỷ giá quy đổi"
        ));
    }
    if let Some(limit) = config.get("loss_streak") {
        if !limit.as_u64().is_some_and(|n| (1..=1_000_000).contains(&n)) {
            return Err(
                "Ngưỡng chuỗi thua phải là số nguyên từ 1 đến 1.000.000 hoặc để trống".into(),
            );
        }
    }
    if let Some(limit) = config.get("drawdown_bps") {
        if !limit.as_u64().is_some_and(|n| (1..=10_000).contains(&n)) {
            return Err("Trần sụt giảm phải từ 0,01% đến 100% hoặc để trống".into());
        }
    }
    let capital = number(&config["capital"])?;
    let fee = config["fee"]
        .as_u64()
        .filter(|v| *v <= MAX)
        .ok_or("Nhập phí mỗi chiều, kể cả khi bằng 0")?;
    let limit = |key: &str| -> Res<u64> {
        let item = &config[key];
        let n = number(&item["value"])?;
        match item["mode"].as_str() {
            Some("amount") => Ok(n),
            Some("pct") if n <= 10000 => {
                let effective = capital * n / 10000;
                if effective == 0 {
                    return Err("Hạn mức dưới 0,0001 đơn vị tiền".into());
                }
                Ok(effective)
            }
            _ => Err("Chọn số tiền hoặc tỷ lệ trên 0 và tối đa 100%".into()),
        }
    };
    Ok((
        capital,
        Limits {
            position: limit("position")?,
            portfolio: limit("portfolio")?,
            daily_loss: limit("daily")?,
        },
        fee,
    ))
}

pub(crate) fn quote(t: &Tape, e: &V) -> Option<(u64, u64)> {
    let (bid, ask) = match market_mask(&t.id) {
        Some(m) if m & 2 != 0 => (e["market"]["bid"].as_u64()?, e["market"]["ask"].as_u64()?),
        None if t.symbol == "XAUUSD" => (e["a"].as_u64()?, e["b"].as_u64()?),
        _ => return None,
    };
    (bid > 0 && bid <= ask && ask <= 1_000_000_000).then_some((bid, ask))
}

pub fn prices(t: &Tape, at: u64) -> Option<(u64, u64)> {
    let e = t
        .events
        .iter()
        .rev()
        .find(|v| v["known"].as_u64().is_some_and(|n| n <= at))?;
    quote(t, e)
}

struct Wallet {
    book: Book,
    guard: Protection,
    seq: u64,
    order: u64,
    paid: u64,
    ceiling: u64,
    day: u32,
    stop: u64,
    target: u64,
}
impl Wallet {
    fn step(&mut self, op: Action) -> Result<(), Error> {
        self.seq += 1;
        self.book.apply(self.seq, op)
    }
    fn value(&self, bid: u64) -> i64 {
        self.book
            .position(self.order)
            .map_or(0, |p| (bid * u64::from(p.filled)) as i64 - self.paid as i64)
    }
    fn mark(&mut self, bid: u64) -> Res<()> {
        if self.book.position(self.order).is_some_and(|p| p.filled > 0) {
            self.step(Action::Mark {
                day: self.day,
                floating: self.value(bid),
                reliable: true,
            })
            .map_err(|_| "Lỗi định giá")?;
        }
        Ok(())
    }
    fn tick(
        &mut self,
        at: u64,
        bid: u64,
        day: u32,
        daily_bps: Option<u64>,
        fee: u64,
    ) -> Res<Option<&'static str>> {
        if self.day != day {
            self.day = day;
            self.step(Action::Mark {
                day,
                floating: self.value(bid),
                reliable: true,
            })
            .map_err(|_| "Không thể chốt ngày")?;
            if let Some(p) = daily_bps {
                self.book.set_day_limit(p)
            }
        } else {
            self.mark(bid)?;
        }
        self.guard.observe(&self.book, at, day);
        let Some(p) = self.book.position(self.order) else {
            return Ok(None);
        };
        let reason = if self.stop > 0 && bid <= self.stop {
            "stop"
        } else if self.target > 0 && bid >= self.target {
            "target"
        } else {
            return Ok(None);
        };
        if p.pending > 0 {
            self.step(Action::Cancel { order: self.order })
                .map_err(|_| "Không hủy được phần chờ")?;
        }
        if p.filled > 0 {
            self.step(Action::Close {
                order: self.order,
                steps: p.filled,
                gross: self.value(bid),
                fee: fee * u64::from(p.filled),
            })
            .map_err(|_| "Không thể đóng theo giá bảo vệ")?;
            self.paid = 0;
            self.guard.closed(&self.book, at, reason);
            self.guard.observe(&self.book, at, day);
        }
        Ok(Some(reason))
    }
    fn summary(&self, bid: u64) -> V {
        let pos = self.book.position(self.order);
        let (risk, held) = self.book.reserved();
        let floating = self.value(bid);
        let mut summary = json!({"pending":pos.map_or(0,|p|p.pending),"filled":pos.map_or(0,|p|p.filled),
          "risk":risk,"held":held,"fee":self.book.fees(),"locked":self.book.reduce_only(),
          "balance":self.book.balance(),"floating":floating,"equity":self.book.balance()+i128::from(floating),
          "drawdown":self.book.max_drawdown()});
        if pos.is_some() && self.stop != 0 {
            summary["stop"] = json!(self.stop);
            summary["target"] = json!(self.target);
        }
        summary
    }
    fn process(&mut self, cmd: &V, bid: u64, ask: u64, fee: u64) -> Res<&'static str> {
        let steps = || {
            cmd["steps"]
                .as_u64()
                .filter(|n| (1..=1_000_000).contains(n))
                .map(|n| n as u32)
                .ok_or("Nhập số bước nguyên từ 1 đến 1.000.000")
        };
        let order = self.order;
        let result = match cmd["kind"].as_str() {
            Some("reserve") => {
                let steps = steps()?;
                let risk = number(&cmd["risk"])?;
                if risk < ask - bid + 2 * fee {
                    return Ok("Rủi ro khai báo thấp hơn chênh lệch và phí");
                }
                let res = self.step(Action::Reserve {
                    symbol: 1,
                    steps,
                    risk_per_step: risk,
                    collateral_per_step: ask + fee,
                });
                if res.is_ok() {
                    self.order = self.seq;
                    self.ceiling = ask;
                    self.paid = 0;
                    self.stop = cmd["stop"].as_u64().unwrap_or(0);
                    self.target = cmd["target"].as_u64().unwrap_or(0);
                }
                res
            }
            Some("fill") => {
                let steps = steps()?;
                if ask > self.ceiling && self.book.position(order).is_some() {
                    return Ok("Ask vượt giá đã giữ chỗ");
                }
                let res = self.step(Action::Fill {
                    order,
                    steps,
                    fee: fee * u64::from(steps),
                });
                if res.is_ok() {
                    self.paid += ask * u64::from(steps);
                }
                res
            }
            Some("cancel") => self.step(Action::Cancel { order }),
            Some("close") => {
                let Some(p) = self.book.position(order) else {
                    return Ok("Chưa có vị thế");
                };
                if p.filled == 0 {
                    return Ok("Chưa khớp bước nào");
                }
                if p.pending > 0 {
                    return Ok("Hủy phần chờ trước khi đóng");
                }
                let gross = self.value(bid);
                let res = self.step(Action::Close {
                    order,
                    steps: p.filled,
                    gross,
                    fee: fee * u64::from(p.filled),
                });
                if res.is_ok() {
                    self.paid = 0;
                }
                res
            }
            _ => return Err("Thao tác không hợp lệ".into()),
        };
        self.mark(bid)?;
        Ok(match result {
            Ok(()) => "Đã ghi",
            Err(Error::PositionExists) => "Đã có vị thế hoặc phần chờ",
            Err(Error::Locked) if self.book.session_locked() => "Đã chạm trần sụt giảm của phiên",
            Err(Error::Locked) => "Đã chạm giới hạn lỗ ngày",
            Err(Error::Risk) => "Vượt trần rủi ro",
            Err(Error::Funds) => "Không đủ vốn",
            Err(Error::Missing) => "Chưa giữ chỗ",
            _ => "Số bước không hợp lệ",
        })
    }
}

// Rebuild each account from locked inputs. No event beyond the requested cursor
// contributes to amounts, quotes or the response history.
pub fn replay(t: &Tape, at: u64, config: &V, start: u64, log: &[V]) -> Res<V> {
    if at < start || at > t.duration {
        return Err("Mốc xem nằm ngoài phiên ảo".into());
    }
    let (capital, limits, fee) = terms(t, config)?;
    let zone = crate::calendar::Zone::new(config["zone"].as_str().unwrap_or("UTC"))?;
    let origin = crate::calendar::origin(&t.start)?;
    let day = zone.day(origin + start as i64)?;
    let daily_bps = if config["daily"]["mode"] == "pct" {
        config["daily"]["value"].as_u64()
    } else {
        None
    };
    let init = Book::new(capital, day, limits)
        .map_err(|_| "Hạn mức không hợp lệ")?
        .with_drawdown(config["drawdown_bps"].as_u64());
    let mut wallets: [Wallet; 3] = std::array::from_fn(|_| Wallet {
        book: init.clone(),
        guard: Protection::new(capital, config["loss_streak"].as_u64(), start),
        seq: 0,
        order: 0,
        paid: 0,
        ceiling: 0,
        day,
        stop: 0,
        target: 0,
    });
    let mut cursor = start;
    let mut rows = Vec::new();
    let (mut bid, mut ask) = prices(t, start).ok_or("Thiếu Bid/Ask ở đầu phiên")?;
    let mut ticks = t
        .events
        .iter()
        .skip_while(|e| e["known"].as_u64().unwrap_or(0) <= start)
        .peekable();
    for event in log.iter().map(Some).chain(std::iter::once(None)) {
        let moment = match event {
            Some(e) => e["at"].as_u64().ok_or("Thiếu thời điểm thao tác")?,
            None => at,
        };
        if moment < cursor || moment > t.duration {
            return Err("Sai thứ tự nhật ký".into());
        }
        if moment > at {
            continue;
        }
        cursor = moment;
        while ticks
            .peek()
            .is_some_and(|e| e["known"].as_u64().is_some_and(|x| x <= cursor))
        {
            let tick = ticks.next().unwrap();
            (bid, ask) = quote(t, tick).ok_or("Thiếu báo giá")?;
            let stamp = tick["known"].as_u64().ok_or("Thiếu mốc giá")?;
            let local = zone.day(origin + stamp as i64)?;
            for (i, w) in wallets.iter_mut().enumerate() {
                let pos = w.book.position(w.order);
                if let Some(reason) = w.tick(stamp, bid, local, daily_bps, fee)? {
                    let filled = pos.map_or(0, |p| p.filled);
                    rows.push(json!({"at":stamp,"account":i,"kind":reason,"steps":filled,
                        "stop":w.stop,"target":w.target,"bid":bid,"ask":ask,"result":if filled>0{"Đã đóng tại Bid"}else{"Đã hủy chờ"}}));
                }
            }
        }
        if let Some(e) = event {
            let who = e["account"]
                .as_u64()
                .filter(|n| *n < 3)
                .ok_or("Sai tài khoản")? as usize;
            let mut cmd = e.clone();
            if e["kind"] == "reserve" && e.get("stop").is_some() {
                let stop = number(&e["stop"])?;
                let target = number(&e["target"])?;
                let requested = number(&e["steps"])?;
                if stop >= bid || target <= ask || requested > 1_000_000 {
                    return Err(
                        "Đặt cắt lỗ dưới Bid và chốt lời trên Ask, tối đa 1.000.000 bước".into(),
                    );
                }
                let risk = ask - stop + fee * 2;
                let max = u64::from(wallets[who].book.capacity_steps(risk, ask + fee));
                if requested > max {
                    if max == 0 {
                        return Err(
                            "Không thể giữ thêm một bước. Kiểm tra vị thế, vốn và trần rủi ro."
                                .into(),
                        );
                    }
                    if e.get("accept_steps").is_none() {
                        return Ok(
                            json!({"suggestion":{"requested":requested,"allowed":max,"risk":risk,"stop":stop,"target":target,"ask":ask}}),
                        );
                    }
                    if e["accept_steps"] != max {
                        return Err("Khối lượng xác nhận đã thay đổi".into());
                    }
                    cmd["steps"] = json!(max);
                } else if e.get("accept_steps").is_some() {
                    return Err("Không có đề nghị giảm phù hợp".into());
                }
                cmd["risk"] = json!(risk);
            }
            let w = &mut wallets[who];
            let outcome = w.process(&cmd, bid, ask, fee)?;
            if cmd["kind"] == "close" && outcome == "Đã ghi" {
                w.guard.closed(&w.book, cursor, "close");
            }
            w.guard.observe(&w.book, cursor, w.day);
            rows.push(json!({"at":cursor,"account":who,"kind":e["kind"],"steps":cmd["steps"],"risk":cmd["risk"],
                "requested":e["steps"],"stop":cmd["stop"],"target":cmd["target"],"result":outcome,"bid":bid,"ask":ask}));
        }
    }
    Ok(
        json!({"protection":wallets.each_ref().map(|w|w.guard.summary(&w.book,at)),"day":wallets[0].day,"daily_limits":wallets.each_ref().map(|w|w.book.daily_limit()),"balances":wallets.map(|w|w.summary(bid)),"log":rows,"limits":[limits.position,limits.portfolio,limits.daily_loss]}),
    )
}

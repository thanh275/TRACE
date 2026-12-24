//! Single-writer paper ledger. Integers in minor currency units and whole lot steps.
//! Feed ordering, instrument cost/mark conversion and day boundaries are inputs.
//! No broker or model integration.
use std::collections::BTreeMap;

#[derive(serde::Serialize,serde::Deserialize,Clone, Copy, Debug, PartialEq, Eq)]
pub struct Limits {
    pub position: u64,
    pub portfolio: u64,
    pub daily_loss: u64,
}
#[derive(serde::Serialize,serde::Deserialize,Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Reserve {
        symbol: u32,
        steps: u32,
        risk_per_step: u64,
        collateral_per_step: u64,
    },
    Fill {
        order: u64,
        steps: u32,
        fee: u64,
    },
    Cancel {
        order: u64,
    },
    Close {
        order: u64,
        steps: u32,
        gross: i64,
        fee: u64,
    },
    Mark {
        day: u32,
        floating: i64,
        reliable: bool,
    },
}
#[derive(serde::Serialize,serde::Deserialize,Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    Invalid,
    DuplicateId,
    OutOfSequence,
    PositionExists,
    Missing,
    Risk,
    Funds,
    Locked,
    NoInventory,
}
#[derive(serde::Serialize,serde::Deserialize,Clone, Copy, Debug, PartialEq, Eq)]
pub struct Position {
    pub symbol: u32,
    pub pending: u32,
    pub filled: u32,
    risk: u64,
    collateral: u64,
}
#[derive(serde::Serialize,serde::Deserialize,Clone, Debug, PartialEq, Eq)]
pub struct Book {
    limits: Limits,
    positions: BTreeMap<u64, Position>,
    #[serde(skip)]
    history: BTreeMap<u64, (Action, Result<(), Error>)>,
    balance: i128,
    equity: i128,
    fees: u128,
    day: u32,
    opening: i128,
    high: i128,
    drawdown: i128,
    halted: bool,
    drawdown_bps: Option<u64>,
    session_locked: bool,
    peak_loss_ppm: i128,
    forced_cancels: u64,
    fresh: bool,
}
impl Book {
    pub fn new(capital: u64, day: u32, limits: Limits) -> Result<Self, Error> {
        if capital == 0 || limits.position == 0 || limits.portfolio == 0 || limits.daily_loss == 0 {
            return Err(Error::Invalid);
        }
        let initial = i128::from(capital);
        Ok(Self {
            limits,
            positions: BTreeMap::new(),
            history: BTreeMap::new(),
            balance: initial,
            equity: initial,
            fees: 0,
            day,
            opening: initial,
            high: initial,
            drawdown: 0,
            halted: false,
            drawdown_bps: None,
            session_locked: false,
            peak_loss_ppm: 0,
            forced_cancels: 0,
            fresh: true,
        })
    }
    // A new replay session starts flat. Today's loss budget must not restart
    // when the previous session closed on the same local calendar day.
    pub(crate) fn carry_day(&mut self, previous: &Self) {
        if previous.day == self.day {
            self.opening = previous.opening;
            self.limits.daily_loss = previous.limits.daily_loss;
            self.halted = previous.halted;
            self.check_equity(self.equity);
        }
    }
    pub(crate) fn with_drawdown(mut self, bps: Option<u64>) -> Self {
        self.drawdown_bps = bps;
        self
    }
    pub(crate) fn session_locked(&self) -> bool {
        self.session_locked
    }
    pub(crate) fn daily_locked(&self) -> bool {
        self.halted
    }
    pub(crate) fn cancelled_steps(&self) -> u64 {
        self.forced_cancels
    }
    pub(crate) fn peak(&self) -> i128 {
        self.high
    }
    pub(crate) fn fall_ppm(&self) -> i128 {
        (self.high - self.equity) * 1_000_000 / self.high
    }
    pub(crate) fn max_fall_ppm(&self) -> i128 {
        self.peak_loss_ppm
    }
    pub fn position(&self, id: u64) -> Option<Position> {
        self.positions.get(&id).copied()
    }
    pub fn balance(&self) -> i128 {
        self.balance
    }
    pub(crate) fn equity(&self) -> i128 {
        self.equity
    }
    pub fn fees(&self) -> u128 {
        self.fees
    }
    pub fn max_drawdown(&self) -> i128 {
        self.drawdown
    }
    pub fn capacity_steps(&self, risk: u64, collateral: u64) -> u32 {
        if self.reduce_only() || risk == 0 || collateral == 0 || !self.positions.is_empty() {
            return 0;
        }
        let available = self.balance.min(self.equity).max(0) as u128;
        let headroom =
            (self.equity - self.opening + i128::from(self.limits.daily_loss)).max(0) as u128;
        let risk_cap = u128::from(self.limits.position.min(self.limits.portfolio)).min(headroom);
        (available / u128::from(collateral))
            .min(risk_cap / u128::from(risk))
            .min(1_000_000) as u32
    }
    pub fn set_day_limit(&mut self, bps: u64) {
        self.limits.daily_loss = (self.opening.max(0) as u128 * u128::from(bps) / 10000)
            .min(u128::from(u64::MAX)) as u64;
        self.check_equity(self.equity)
    }
    pub fn daily_limit(&self) -> u64 {
        self.limits.daily_loss
    }
    pub fn reduce_only(&self) -> bool {
        !self.fresh || self.halted || self.session_locked
    }
    pub fn reserved(&self) -> (u128, u128) {
        self.positions.values().fold((0, 0), |(risk, margin), p| {
            let steps = u128::from(p.pending) + u128::from(p.filled);
            (
                risk + steps * u128::from(p.risk),
                margin + steps * u128::from(p.collateral),
            )
        })
    }
    // The event sequence is unique within one immutable account branch.
    // Record refusals too. Retrying an old rejection cannot turn into a fill.
    // Rebuilt from the immutable ordered capture. Do not retain an additional
    // idempotency record for every best quote during offline replay.
    pub(crate) fn replay_step(&mut self,id:u64,action:Action)->Result<(),Error>{self.transition(id,action)}
    pub(crate) fn replay_mark(&mut self,day:u32,floating:i64)->Result<(),Error>{
        self.transition(0,Action::Mark{day,floating,reliable:true})
    }
    pub fn apply(&mut self, seq: u64, action: Action) -> Result<(), Error> {
        if let Some((old, res)) = self.history.get(&seq) {
            return if old == &action {
                *res
            } else {
                Err(Error::DuplicateId)
            };
        }
        if seq != self.history.len() as u64 + 1 {
            return Err(Error::OutOfSequence);
        }
        let outcome = self.transition(seq, action);
        self.history.insert(seq, (action, outcome));
        outcome
    }
    fn check_equity(&mut self, equity: i128) {
        self.equity = equity;
        self.high = self.high.max(equity);
        self.drawdown = self.drawdown.max(self.high - equity);
        if self.opening - equity >= i128::from(self.limits.daily_loss) || equity <= 0 {
            self.halted = true;
        }
        self.peak_loss_ppm = self.peak_loss_ppm.max(self.fall_ppm());
        // Compare exact integer amounts. Only the display ratio is truncated.
        if self
            .drawdown_bps
            .is_some_and(|bps| (self.high - equity) * 10_000 >= self.high * i128::from(bps))
        {
            self.session_locked = true;
        }
        if self.halted || self.session_locked {
            self.positions.retain(|_, p| {
                self.forced_cancels += u64::from(p.pending);
                p.pending = 0;
                p.filled > 0
            });
        }
    }
    fn transition(&mut self, id: u64, action: Action) -> Result<(), Error> {
        match action {
            Action::Reserve {
                symbol,
                steps,
                risk_per_step,
                collateral_per_step,
            } => {
                if self.reduce_only() {
                    return Err(Error::Locked);
                }
                if steps == 0 || risk_per_step == 0 || collateral_per_step == 0 {
                    return Err(Error::Invalid);
                }
                if self.positions.values().any(|p| p.symbol == symbol) {
                    return Err(Error::PositionExists);
                }
                let (used, held) = self.reserved();
                let risk = u128::from(steps) * u128::from(risk_per_step);
                if risk > u128::from(self.limits.position)
                    || used + risk > u128::from(self.limits.portfolio)
                {
                    return Err(Error::Risk);
                }
                if held + u128::from(steps) * u128::from(collateral_per_step)
                    > self.balance.min(self.equity).max(0) as u128
                {
                    return Err(Error::Funds);
                }
                self.positions.insert(
                    id,
                    Position {
                        symbol,
                        pending: steps,
                        filled: 0,
                        risk: risk_per_step,
                        collateral: collateral_per_step,
                    },
                );
            }
            Action::Cancel { order } => {
                let p = self.positions.get_mut(&order).ok_or(Error::Missing)?;
                if p.pending == 0 {
                    return Err(Error::Invalid);
                }
                p.pending = 0;
                if p.filled == 0 {
                    self.positions.remove(&order);
                }
            }
            Action::Mark {
                day,
                floating,
                reliable,
            } => {
                if day < self.day {
                    return Err(Error::OutOfSequence);
                }
                self.fresh = reliable;
                if !reliable {
                    return Ok(());
                }
                let equity = self.balance + i128::from(floating);
                if day > self.day {
                    self.day = day;
                    self.opening = equity;
                    self.halted = false;
                }
                self.check_equity(equity);
            }
            Action::Fill { order, steps, fee }
            | Action::Close {
                order, steps, fee, ..
            } => {
                let close = matches!(action, Action::Close { .. });
                if !self.fresh || (self.halted || self.session_locked) && !close {
                    return Err(Error::Locked);
                }
                if steps == 0 {
                    return Err(Error::Invalid);
                }
                let p = self.positions.get_mut(&order).ok_or(Error::Missing)?;
                let gross = if let Action::Close { gross, .. } = action {
                    if steps > p.filled {
                        return Err(Error::NoInventory);
                    }
                    p.filled -= steps;
                    i128::from(gross)
                } else {
                    if steps > p.pending {
                        return Err(Error::Invalid);
                    }
                    p.pending -= steps;
                    p.filled += steps;
                    0
                };
                if p.pending == 0 && p.filled == 0 {
                    self.positions.remove(&order);
                }
                self.balance += gross - i128::from(fee);
                self.fees += u128::from(fee);
                // Floating P/L changes after fills. Require a fresh mark for
                // any remaining exposure before further entries or fills.
                if self.positions.values().any(|p| p.filled > 0) {
                    self.fresh = false
                } else {
                    self.check_equity(self.balance)
                }
            }
        }
        Ok(())
    }
}

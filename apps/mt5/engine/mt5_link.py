"""Revalidate the live MT5 channel. No credentials, owner actions or order writes."""
from .safety import matches


class DemoLink:
    def __init__(self):
        self.channel=None
        self._reset()

    def _reset(self):
        self.since=None
        self.sample=None
        self.message=""
        self.warning=None

    def note_warning(self,alert):
        self.warning=alert

    def observe(self,app,t,interrupted=False):
        d,a,g=app.d,app.account,app.guard
        if not d["enabled"] or not (d["proof"] or {}).get("accepted"):
            self.channel=None
            self._reset()
            return
        reader=bool(a and a["connected"] and not app.read_error)
        guard=reader and matches(d,a,g) and g["ready"] and g["history"]
        # Guard may have lost and regained transport between two Mac polls.
        if guard and g.get("revision") in ("23.17","23.18","23.21"):
            channel=(d["session"],g["boot"],g["continuous_since"])
            if self.channel and channel!=self.channel and self.since is None:
                interrupted=True
            self.channel=channel
        if not guard or d["gap"] or interrupted:
            if self.since is None:
                self.since=t
                # A temporary outage does not change account or the user’s selected frame.
                app.frame_book.notes.clear()
                app.watch.invalidate(app,t)
                app.plans.clear("Mất xác nhận MT5. Cần phân tích lại.")
                app.reviews_ai.invalidate(app,t)
                app.report_due=True
            # Force a new deal snapshot read even when order IDs have not changed.
            app.last_history=None
            app.timers.pop("fees",None)
            self.sample=None
            self.message=("Đang kết nối lại với MT5. "+app.market_status if not reader else
                          "Đang chờ TraceGuard và lịch sử khớp đúng phiên.")
            return
        if self.since is None:
            return
        if not a["fresh"] or min(a["utc"],g["utc"],app.last_snapshot)<self.since:
            self.sample=None
            self.message="Đang chờ báo giá và xác nhận mới từ MT5."
            return
        current=(a["utc"],g["utc"],a["tick_ms"])
        identity=(d["session"],g["boot"],d["proof"]["version"],d["source"])
        if self.sample is None or self.sample[0]!=identity or any(
                new<old for new,old in zip(current,self.sample[1])):
            self.sample=identity,current
            self.message="MT5 đã phản hồi. Chờ giá và xác nhận EA tiếp theo."
            return
        if not all(new>old for new,old in zip(current,self.sample[1])):
            return
        app.next_scan=True
        app.report_due=True
        if app.alert is self.warning:
            app.alert=None
        if not app.control.broken:
            app.j.event("recovery","Đã kết nối lại MT5 và đối chiếu EA. Giữ nguyên quyền và các khóa.",
                        dict(seconds=max(0,t-self.since),paused=d["paused"],locked=bool(d["locks"])))
        self._reset()

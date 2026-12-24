"""Telegram control policy. No token, HTTP client or Telegram user ID reaches this module."""
from collections import deque
import re
import json
import secrets
import time
from . import chat, frames, qwen
from .journal import now
from .safeio import digest
from .safety import Denied, insist, matches, exit_options, gate

HELP=("TRACE · XAUUSD Exness Demo\n/status · tình trạng\n/positions · vị thế TRACE\n"
      "/ask câu hỏi · hỏi AI\n/pause · dừng mở mới\n/resume · tiếp tục phiên đã duyệt\n"
      "/open buy M1 hoặc /open sell M1 · xác nhận tín hiệu hiện tại trên khung đã duyệt\n"
      "/close · đóng vị thế TRACE\n/cancel · hủy xác nhận\n"
      "Giao dịch cần bật quyền trên Mac. Không gửi mật khẩu, mã đăng nhập hoặc khóa.")
RIGHTS=("alerts","ask","control")


def source_tag(src):
    return digest(["telegram-account",src]) if src else ""


def clean(text):
    return isinstance(text,str) and bool(text.strip()) and not chat.sensitive(text) and not any(
        ord(c)<32 and c not in "\t\n\r" or "\u202a"<=c<="\u202e" or "\u2066"<=c<="\u2069" for c in text)


def answer(question,summary):
    # Separate from App.message: neither free text nor model output can invoke a command.
    fields=("học_Demo_trực_tiếp","khung_đang_xem","khung_xét_Demo","kiểm_tra_độc_lập","sổ_quan_sát","tiến_độ_Demo","đang_tạm_dừng","demo_đã_duyệt","giá_mới")
    return qwen.answer(question,"",{k:summary[k] for k in fields if k in summary})


class Telegram:
    def __init__(self):
        self.link=self.scope=self.model=""
        self.rights=set()
        self.queue=deque(maxlen=24)
        self.challenge=self.signal=self.question=None
        self.last_ask=-1e10
        self.last_position=None
        self.last_update=self.last_seen=0
        self.seen={}
        self.connected=False

    def attach(self,app,config):
        self.__init__()
        link=config.get("link")
        if not link:
            return
        insist(not app.offline and re.fullmatch(r"[a-f0-9]{32}",link) and app.src and
               config.get("scope")==source_tag(app.src),"Cần ghép lại trên đúng nguồn Demo.")
        self.link=link
        self.scope=config["scope"]
        self.model=config.get("model","")
        self.rights={k for k in RIGHTS if config.get(k) is True}
        self.connected=True
        seen=app.j.get("bot_seen:"+link,{})
        if isinstance(seen,dict):
            self.last_update,self.last_seen=seen.get("seq",0),seen.get("at",0)
        else:
            self.last_update=seen

    def valid(self,app):
        return bool(self.connected and self.link and not app.offline and self.scope==source_tag(app.src))

    def reply(self,text):
        if self.connected and clean(text):
            self.queue.append(dict(link=self.link,text=text.strip()[:3500],at=now()))

    def pop(self,app):
        while self.queue:
            item=self.queue.popleft()
            if self.valid(app) and item["link"]==self.link and 0<=now()-item["at"]<45:
                return item

    def status(self,app):
        a=app.account
        research="đang dừng" if not app.settings["research"] else "đang chờ" if app.research_wait() else "đang chạy"
        market="giá mới" if a and a["fresh"] else "chưa có giá mới"
        d=app.d
        demo=("đang khóa" if d["locks"] else "chưa bật" if not d["enabled"] else
              "đang dừng mở mới" if d["paused"] else "chờ xác nhận từng tín hiệu" if app.settings["manual"]
              else "tự động trong phiên đã duyệt")
        frame=frames.name(app.profile["minutes"])
        task=frames.name(app.active.get("minutes",1)) if app.active and not app.cancel.is_set() else None
        return ("TRACE · XAUUSD · "+frame+" · Exness Demo\nAI "+research+" · "+market+
                (" · nghiên cứu "+task if task else "")+"\nDemo "+demo+
                (" · còn điều kiện chặn" if d["enabled"] and app.runtime_blockers else "")+
                ("\nCó yêu cầu đang đối chiếu." if d["pending"] else ""))

    @staticmethod
    def positions(app):
        a=app.account
        if not a or not a["connected"] or app.read_error:
            return "Mất kết nối MT5. Chưa xác minh trạng thái vị thế."
        if a["foreign"]:
            return "Có hoạt động ngoài TRACE. Hãy kiểm tra trực tiếp MT5."
        entries=[p for p in a["positions"] if p["ours"] and p["gold"]]
        if not entries:
            if app.d["pending"] or app.d["exposure"]:
                return "Đang đối chiếu vị thế với EA."
            return "MT5 chưa ghi nhận vị thế XAUUSD của TRACE."
        if not matches(app.d,a,app.guard) or any(p["id"] not in app.guard["owned"] for p in entries):
            return "Chưa xác nhận vị thế đúng phiên TRACE. Kiểm tra MT5."
        body=["XAUUSD Demo"+("" if a["fresh"] else " · giá chưa cập nhật")]
        for p in entries[:4]:
            side="MUA" if p["side"]==0 else "BÁN"
            body.append(f'{side} {p["volume"]:g} lot · vào {p["entry"]:g} · SL {p["sl"]:g} · TP {p["tp"]:g} · thả nổi {p["profit"]:.2f} USD')
        return "\n".join(body)

    def once(self,app,name,tag,text,interval=0):
        prior,stamp=self.seen.get(name,(None,0))
        if prior==tag and (not interval or now()-stamp<interval):
            return
        self.seen[name]=(tag,now())
        self.reply(text)

    def monitor(self,app):
        if not self.valid(app):
            return
        if self.challenge and not 0<=now()-self.challenge["at"]<45:
            self.challenge=None
        if self.signal and self.signal["until"]<=now():
            self.signal=None
        if "alerts" not in self.rights:
            return
        a=app.account
        d=app.d
        if a and a["connected"]:
            positions=[(p["id"],p["volume"],p["sl"],p["tp"]) for p in a["positions"] if p["ours"] and p["gold"]]
            if positions or self.last_position:
                key=digest(positions)
                # Limit trailing-stop notifications without delaying a close notification.
                if not positions or not self.last_position or now()-self.seen.get("positions",(None,0))[1]>=30:
                    self.once(app,"positions",key,self.positions(app),300 if positions else 0)
                    self.last_position=positions
        if d["locks"] or app.protection_warning:
            self.once(app,"alarm",digest([d["locks"],app.protection_warning]),
                      "TRACE đang có khóa hoặc cảnh báo bảo vệ. Kiểm tra trực tiếp trên Mac và MT5.")
        else:
            self.seen.pop("alarm",None)
        if not app.due("bot_notices",8):
            return
        review=app._review_state(app.eligible())
        if review:
            self.once(app,"approval",review["tag"],review["title"]+" Duyệt trực tiếp trên Mac.")
        proposal=app.j.db.execute("""SELECT id FROM proposals WHERE src IN (?, '') AND state='pending' AND kind!='28C'
                                      ORDER BY t DESC,rowid DESC LIMIT 1""",(app.src,)).fetchone()
        if proposal:
            self.once(app,"proposal",proposal[0],"TRACE có đề xuất mới. Xem bằng chứng và quyết định trên Mac.")
        for item in app.other_reviews():
            self.once(app,"offer"+item["frame"],item["tag"],item["title"])

    def offer(self,app,p,chosen):
        # A signal lives in RAM for this bar only. Nothing is placed on the server.
        if not self.valid(app) or "control" not in self.rights:
            return
        until=min(p["created"]+45,p["signal"]+frames.span(chosen["policy"])+60-p["offset"])
        if until<=now():
            return
        self.signal=dict(p=p,scope=app._scope(),until=until,ref=chosen["id"],event=app.event_key)
        side="buy" if p["side"]==1 else "sell"
        name=frames.name(app.profile["minutes"])
        self.reply(f'Tín hiệu Demo {name}. Kiểm tra bằng /open {side} {name} trong {until-now()} giây. Chưa mở lệnh.')

    def eligible_signal(self,app,side,frame):
        d=app.d
        s=self.signal
        insist(app.settings["manual"],"Để mở từng lệnh từ xa, bật chế độ xác nhận từng tín hiệu trên Mac trước.")
        insist(app.settings["research"] and not d["paused"] and s and 0<=now()-s["p"]["created"]<45
               and s["until"]>now() and s["scope"]==app._scope() and s["event"]==app.event_key,
               "Chưa có tín hiệu đã kiểm chứng còn hiệu lực. Không giữ lệnh chờ.")
        p=s["p"]
        insist(frame==frames.name(app.profile["minutes"]) and side==p["side"],
               "Hướng hoặc khung khác tín hiệu được duyệt.")
        a,g=app.account,app.guard
        insist(app.live and app.live["id"]==s["ref"] and app.live.get("ok") and app.live["until"]>now()
               and app.live["policy"]["id"]==p["strategy"]==d["strategy"] and not p.get("preview")
               and not app.runtime_blockers and not app.read_error and not app.next_scan
               and not gate(d,a,g,d["strategy"]) and frames.matches(app.live["policy"],a),
               "Điều kiện giao dịch đã thay đổi. Giữ chặn mở mới.")
        row=app.j.db.execute("SELECT payload FROM signals WHERE id=? AND src=? AND policy=? AND book='pair' AND status='open'",
                             (p["id"],app.src,s["ref"])).fetchone()
        current=json.loads(row[0]) if row else None
        insist(current and current["side"]==side and all(not current[k]["closed"] for k in ("A","B")) and
               now()-a["utc"]<=3,"Tín hiệu đã hết hạn hoặc đã chạm TP/SL.")
        leg=p["A"]
        insist(abs(a["ask" if side>0 else "bid"]-p["ask" if side>0 else "bid"])<=d["proof"]["slippage"]+1e-8,
               "Giá đã đổi quá giới hạn. Chờ tín hiệu khác.")
        return p,app.control.plan(a,g,d["strategy"],side,leg["sl"],leg["tp"],now())

    def require_session(self,app):
        insist(self.valid(app) and "control" in self.rights and not app.control.broken and app.d["enabled"]
               and app.d.get("proof") and app.d["proof"].get("accepted") and matches(app.d,app.account,app.guard)
               and app.guard["enabled"] and not app.read_error,
               "Chưa có phiên Demo được duyệt, đúng quyền và được EA xác nhận trên Mac.")

    def prepare(self,app,action,words):
        self.challenge=None
        self.require_session(app)
        app.observe()
        self.require_session(app)
        detail={}
        if action=="open":
            insist(len(words)==2 and words[0] in ("buy","sell"),"Dùng /open buy M1 hoặc /open sell M1 theo tín hiệu.")
            insist(app.settings["manual"],"Cần bật xác nhận từng tín hiệu trên Mac.")
            app._portfolio()
            side=1 if words[0]=="buy" else -1
            frame=words[1].upper()
            p,plan=self.eligible_signal(app,side,frame)
            detail=dict(side=side,frame=frame,signal=p["id"],volume=plan["volume"])
            label=(f'{words[0].upper()} {frame} · tối đa {plan["volume"]:g} lot · giá tham khảo {plan["price"]:g} · '
                   f'SL {plan["sl"]:g} · TP {plan["tp"]:g}. Hết hạn theo tín hiệu.')
        elif action=="close":
            insist(not words and "close" in exit_options(app.account,app.guard) and not app.d["pending"]
                   and not app.guard["pending"] and app.account["positions"][0]["ours"]
                   and app.account["positions"][0]["gold"],"Chưa xác minh được một vị thế riêng đủ quyền đóng.")
            label="Đóng vị thế và tạm dừng mở mới. "+self.positions(app)
        else:
            insist(action in ("pause","resume") and not words,"Lệnh không hợp lệ.")
            label="Tạm dừng mở mới, giữ bảo vệ." if action=="pause" else "Tiếp tục phiên đã duyệt trên Mac."
        code=secrets.token_hex(4)
        self.challenge=dict(code=code,action=action,scope=app._scope(),args=detail,at=now())
        self.reply("XAUUSD · Exness Demo\n"+label+"\nXác nhận trong tối đa 45 giây bằng /confirm "+code+" hoặc /cancel.")

    def confirm(self,app,words):
        q,self.challenge=self.challenge,None
        insist(q and len(words)==1 and words[0]==q["code"] and 0<=now()-q["at"]<45,
               "Mã sai, đã dùng hoặc hết hạn. Không gửi lệnh.")
        app.observe()
        self.require_session(app)
        insist(q["scope"]==app._scope(),"Phiên, vị thế hoặc giới hạn đã đổi. Hủy yêu cầu.")
        action,params=q["action"],q["args"]
        if action=="open":
            insist(app.settings["manual"],"Chế độ đã đổi.")
            app._portfolio()
            p,plan=self.eligible_signal(app,params["side"],params["frame"])
            insist(p["id"]==params["signal"] and plan["volume"]<=params["volume"],
                   "Khối lượng hoặc tín hiệu đã thay đổi.")
            self.signal=None
            sent=app._dispatch(app.account,app.guard,app.live,p,remote=True)
            self.reply("Đã chuyển đến EA, đang chờ đối chiếu. Chưa xác nhận khớp." if sent else
                       "Không chuyển lệnh. Kiểm tra thông báo trên Mac.")
        elif action=="close":
            insist(not app.d["pending"] and not app.guard["pending"] and not app.guard["closing"],
                   "Đã có yêu cầu đang xử lý.")
            app._close_owned(False)
            self.reply("Đã yêu cầu EA đóng. Chờ xác nhận từ MT5.")
        else:
            if action=="resume":
                insist(app.d["paused"],"Phiên không tạm dừng.")
                app._portfolio()
                self.require_session(app)
                insist(q["scope"]==app._scope(),"Điều kiện đã thay đổi. Hủy yêu cầu.")
            app._pause(action=="pause")
            self.reply(self.status(app))
        app.j.event("notice","Đã xử lý yêu cầu đã xác nhận qua Telegram.",dict(action=action))

    def receive(self,app,obj):
        if not self.valid(app) or obj.get("link")!=self.link:
            return
        seq,at,text=obj.get("seq"),obj.get("at"),obj.get("text")
        if type(seq) is not int or not 0<seq<2**53 or type(at) is not int or not -2<=now()-at<=35:
            return
        # After a quiet week Telegram may assign a new, lower update_id.
        if seq<=self.last_update and (not self.last_seen or at-self.last_seen<7*86400):
            return
        # Acknowledge locally *before* handling. No restart or redelivery can repeat a command.
        self.last_update,self.last_seen=seq,at
        app.j.put("bot_seen:"+self.link,dict(seq=seq,at=at))
        if not isinstance(text,str) or len(text)>1650:
            return
        if not clean(text):
            self.reply("Đã bỏ qua nội dung nhạy cảm. Không gửi khóa hoặc thông tin đăng nhập.")
            return
        command,*parts=text.strip().split(maxsplit=1)
        words=parts[0].lower().split() if parts else []
        command=command.lower()
        try:
            if command in ("/help","/start"):
                self.reply(HELP)
            elif command=="/status":
                self.reply(self.status(app))
            elif command=="/positions":
                insist("alerts" in self.rights or "control" in self.rights,"Chưa bật quyền xem vị thế trên Mac.")
                self.reply(self.positions(app))
            elif command=="/cancel":
                self.challenge=None
                self.reply("Đã bỏ yêu cầu xác nhận.")
            elif command=="/ask":
                insist("ask" in self.rights and self.model==model_tag(app),"Bật lại quyền hỏi với mô hình đang chọn trên Mac.")
                insist(parts and len(parts[0])<=1500 and app.settings["research"] and app.model.get("ready")
                       and not ({"bot","compare"} & app.pending.keys()) and not (app.router.external and "chat" in app.pending)
                       and time.monotonic()-self.last_ask>=10,
                       "AI chưa sẵn sàng hoặc đang bận. Hãy dùng /ask kèm câu hỏi ngắn.")
                self.last_ask=time.monotonic()
                self.question=(self.link,self.scope,self.model)
                app.submit("bot",answer,parts[0],app._chat_context())
            elif command=="/confirm":
                self.confirm(app,words)
            elif command in ("/pause","/resume","/close","/open"):
                self.prepare(app,command[1:],words)
            else:
                self.reply("Dùng /help để xem lệnh. Đặt câu hỏi sau /ask.")
        except Denied as exc:
            self.reply(str(exc))

    def finish(self,app,value):
        stamp,self.question=self.question,None
        if stamp==(self.link,self.scope,model_tag(app)) and self.valid(app) and "ask" in self.rights:
            self.reply("AI · tham khảo\n"+value[:2600] if clean(value) else "Chưa có câu trả lời an toàn.")


def model_tag(app):
    return digest([app.router.choice.get(k) for k in ("provider","model","effort")])

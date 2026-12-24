"""Parse a command without side effects. Only a new owner message can request execution."""
import re
from .journal import normalize


FRAME={"m1":1,"m5":5,"m15":15,"m30":30,"h1":60}
NUMBER=r"\d{1,7}(?:[.,]\d{1,6})?"
SET=r"(?:dat|chinh|dieu chinh|doi|tang|nang|ha|giam|siet|cap nhat)"
TARGET=r"(?: (?:len|xuong|thanh|ve|o|bang|tai|la))? *[=:]? *"
PERIOD=r"(?:m1|m5|m15|m30|h1)"
FEATURES={"nghien cuu":"research","ai":"research","doc tin":"web","giu may thuc":"keep",
          "xac nhan tung lenh":"manual","ollama ho tro":"assistant","theo doi tick":"watch",
          "phan tich tick":"watch","lap ke hoach truoc":"plans"}
HELP=("Anh có thể nói “Tắt vào lệnh Demo”, “Bật Demo M5”, “Đặt RR 2 và SL 1,5 ATR M5”, "
      "“Tắt tự điều chỉnh TP/SL H1”, “Đóng lệnh TRACE” hoặc “Trạng thái Demo”. "
      "TP cho lệnh mới tính theo R. Với vị thế đang mở, ghi rõ giá SL mới và TP nếu cần. "
      "Chỉ thực hiện thay đổi sau khi anh kiểm tra và xác nhận trên Mac.")


def number(raw):
    return float(raw.replace(",","."))


def settings(key):
    """Only a complete instruction with explicit units can describe a change."""
    m=re.fullmatch(SET+r" (?:sl|cat lo) (?:cho )?(?:lenh|vi the)(?: trace)? dang mo"+TARGET+
                   "("+NUMBER+r")(?: (?:va )?(?:tp|chot loi)"+TARGET+"("+NUMBER+"))?",key)
    if m:
        return "protect",dict(sl=number(m[1]),tp=number(m[2]) if m[2] else None)
    period=None
    m=re.fullmatch(r"(.+?) (?:cho |tren |cua )?(?:khung )?("+PERIOD+")",key)
    if m:
        key,period=m[1],FRAME[m[2]]
    m=re.fullmatch(r"dat (?:ba )?tran rui ro (?:tung lenh )?("+NUMBER+r") (?:tong )?("+NUMBER+r") (?:ngay )?("+NUMBER+r") usd",key)
    if m:
        return "settings",dict(minutes=period,limits=dict(zip(("position","total","daily"),map(number,m.groups()))))
    if key=="dat tran rui ro theo ai":
        return "settings",dict(minutes=period,limits=None)
    m=re.fullmatch(r"(bat|tat) (?:tu dong |tu )?(?:dieu chinh|doi) (?:tp/sl|sl/tp|tp va sl)",key)
    if m:
        return "settings",dict(minutes=period,adaptive=m[1]=="bat")
    m=re.fullmatch(SET+r" (.+)",key)
    if not m:
        return
    values={}
    for part in re.split(r" va |, ",m[1]):
        field=re.fullmatch(r"(rr(?: toi thieu)?|r:r|tp|sl|chot loi|cat lo)"+TARGET+
                           r"("+NUMBER+r"|theo ai|theo chien luoc|tu dong) *(atr|r)?",part)
        if not field:
            return
        name,raw,unit=field.groups()
        arg="stop" if name in ("sl","cat lo") else "rr"
        manual=raw[0].isdigit()
        if arg in values or not manual and unit:
            return
        if manual:
            if arg=="stop" and unit!="atr" or arg=="rr" and unit=="atr":
                return
            if name in ("tp","chot loi") and unit!="r":
                return
        values[arg]=number(raw) if manual else None
    return "settings",dict(minutes=period,**values)


def control(key):
    if key in ("lenh chat","tro giup","huong dan dieu khien","quyen cua ai"):
        return "help",None
    if key in ("chon ai","doi model","chon model","doi mo hinh","doi ai"):
        return "providers",None
    if key in ("cai dat giao dich","cai dat","doi cau hinh","doi gioi han rui ro","xem gioi han rui ro","mo cau hinh"):
        return "profile",None
    if key in ("bat quyen bo sung","quyen bo sung","chon khung demo","doi khung demo"):
        return "controls",None
    m=re.fullmatch(r"(bat|tat)(?: lai)? (.+)",key)
    if m:
        on=m[1]=="bat"
        if m[2] in ("lot ai","ai chon lot","tu tinh lot","lot tu dong"):
            return "auto_lot",on
        if m[2] in FEATURES:
            return FEATURES[m[2]]+("_on" if on else "_off"),None
        t=re.fullmatch(r"(?:vao lenh(?: demo)?|giao dich demo|demo|mo lenh(?: demo)?)"
                       r"(?: (?:cho |tren )?(?:khung )?("+PERIOD+r"|(?:ca |tat ca )?5 khung|tat ca cac khung))?",m[2])
        if t:
            if t[1] in FRAME:
                return "frames",dict(minutes=FRAME[t[1]],on=on)
            if t[1] and on:
                return "frames",dict(minutes=None,on=True)
            return ("demo_on" if on else "pause"),None
    if key in ("dong lenh trace","dong vi the trace","dong lenh demo","dong lenh dang mo"):
        return "close",None
    return settings(key)


DRAFT="Bản nháp chưa thực hiện · "


def draft(question):
    """One untrusted suggestion. No account data, history, request, write or confirmation."""
    from . import qwen
    import json
    schema={"type":"object","properties":{"command":{"type":"string"}},"required":["command"],"additionalProperties":False}
    prompt=("Chỉ dịch yêu cầu mới thành một câu lệnh TRACE bằng tiếng Việt. Trả JSON command. "
            "Không tự chọn giá, mức, khung hoặc quyền. Nếu mơ hồ, phủ định, hỏi, thiếu đơn vị hoặc nhiều thao tác thì trả chuỗi rỗng. "
            "Mẫu hợp lệ gồm Bật vào lệnh Demo, Tắt vào lệnh Demo, Bật Demo M5, Tắt Demo M5, "
            "Đặt RR 2 và SL 1,5 ATR M5, Đặt TP 2R M1, Tắt tự điều chỉnh TP/SL H1, "
            "Bật nghiên cứu, Tắt đọc tin, Bật theo dõi tick, Bật Ollama hỗ trợ, Bật lập kế hoạch trước. "
            "Chỉ dùng khung được yêu cầu. Yêu cầu mới "+json.dumps(question,ensure_ascii=False))
    raw,_=qwen.respond(prompt,schema=schema,cap=150)
    try:
        data=json.loads(raw)
        cmd=data.get("command") if type(data) is dict else None
        if isinstance(cmd,str) and 0<len(cmd)<=120 and not sensitive(cmd) and interpret(cmd)[0] in {
            "demo_on","pause","resume","frames","settings","research_on","research_off","web_on","web_off",
            "watch_on","watch_off","plans_on","plans_off","assistant_on","assistant_off","keep_on","keep_off"}:
            return DRAFT+cmd
    except (TypeError,ValueError):
        pass
    return "Chưa xác định được một thao tác rõ ràng. "+HELP


def diagnostic(text):
    key=normalize(" ".join(text.split()))
    if re.search(r"\b(vi du|gia su|neu|dich|trich dan)\b",key):
        return
    if re.search(r"\b(trang thai demo|tai sao.*(?:vao lenh|demo)|vi sao.*(?:vao lenh|demo)|"
                 r"chua co tin hieu|da vao.*lenh.*chua|khong can doi du so nen|tim diem vao lenh)\b",key):
        periods=set(re.findall(r"\b"+PERIOD+r"\b",key))
        if len(periods)<=1:
            return FRAME[next(iter(periods))] if periods else 0


def interpret(message):
    text=" ".join(message.strip().split())
    key=normalize(text).rstrip(".!")
    if "\n" in message.strip() or "\r" in message.strip() or not key or any(c in key for c in "?“”«»\"'‘’\n") or re.search(r"\b(neu|gia su|khong|gia dinh|tai sao|co nen|vi du)\b",key):
        return "question",text
    key=re.sub(r"^(?:xin |hay |vui long |giup toi |ban hay |toi muon |toi yeu cau |trace |ban |ai )+","",key)
    key=re.sub(r" (?:giup toi|cho toi|nhe|di)$","",key)
    command=control(key)
    if command:
        return command
    if re.match(r"^"+SET+r" (?:rr|tp|sl|cat lo|chot loi)\b",key):
        return "clarify",None
    if key in ("dong toan bo vi the cua ai","dong tat ca lenh cua ai","dong tat ca vi the cua ai","dong lenh cua ai"):
        return "close",None
    if key in ("tam dung giao dich","dung mo lenh moi","tam dung mo moi","tam dung demo"):
        return "pause",None
    if key in ("tiep tuc giao dich","tiep tuc demo","cho phep mo moi"):
        return "resume",None
    if key in ("dung khan cap","dung toan bo ngay"):
        return "stop",None
    if key in ("tam dung nghien cuu","tiep tuc nghien cuu"):
        return ("research_off" if key.startswith("tam") else "research_on"),None
    if key in ("bat doc tin","tat doc tin"):
        return ("web_on" if key.startswith("bat") else "web_off"),None
    if re.match(r"^(nghien cuu|thu nghiem|kiem chung|hay thu|thu |tim hieu|giao viec|so sanh)\b",key) and len(key)>9:
        return "task",text
    return "question",text


def sensitive(text):
    return bool(re.search(r"(?i)(?:password|mật khẩu|api[ _-]?key|access[ _-]?token|private[ _-]?key|refresh[ _-]?token)\s*[:=]\s*\S+"
                          r"|\b(?:sk[-_]?|mq-|eyJ|AIza|AQ\.)[a-z0-9._-]{18,}|\bbearer\s+\S{8,}|\b[0-9a-f]{32,}\b"
                          r"|\b\d{5,16}:[A-Za-z0-9_-]{22,90}\b|\b(?:bot[ _-]?token|telegram[ _-]?token)\s*[:=]\s*\S+"
                          r"|\bExness-[\w.-]{3,}|[\w.+-]+@[\w.-]+\.[a-z]{2,}",text))

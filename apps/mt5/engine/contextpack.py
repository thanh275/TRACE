"""Deterministic compression. No inference calls, hidden reasoning traces or provider-side sessions."""
from dataclasses import dataclass
import math
import re
import unicodedata

SKIP=set("anh toi la cho vao nhung mot gia voi nhu tren duoc dang nao day hay khong nay cua thi nhat la sau cho roi xin gi khi va nhu the tai".split())


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFD",text.casefold().replace("đ","d"))
                   if unicodedata.category(c)!="Mn")


def words(text):
    return {x for x in re.findall("[a-z0-9]+",normalize(text)) if 1<len(x)<=48 and x not in SKIP}


def approx(text):
    # Clearly labelled UI estimate. Billing always uses the server's usage fields.
    return math.ceil(len(text.encode("utf-8"))/3)


def excerpt(text,query,n):
    """Keep a complete matching sentence or the beginning and the latest correction."""
    body=" ".join(text.split())
    if len(body)<=n:
        return body
    parts=re.split(r"(?<=[.!?])\s+",body)
    if query and len(parts)>1:
        best=max(range(len(parts)),key=lambda i:(len(words(parts[i])&query),-i))
        if words(parts[best])&query:
            body=("… " if best else "")+" ".join(parts[best:])
    if len(body)<=n:
        return body
    start=(n-3)*2//3
    abbreviated=body[:start].rstrip()+" … "+body[-(n-3-start):].lstrip()
    if query and (words(body)&query)-words(abbreviated):
        # Long single-paragraph notes can contain a match between the two ends.
        stride=max(1,(n-4)//2)
        windows=(body[i:i+n-4] for i in range(0,len(body),stride))
        best=max(windows,key=lambda s:len(words(s)&query))
        if len(words(best)&query)>len(words(abbreviated)&query):
            return "… "+best.strip()+" …"
    return abbreviated


@dataclass(frozen=True)
class Pack:
    provider:str
    text:str
    stats:dict


def compose(provider,query,pinned,recent,similar,older,total,raw_bytes):
    """Compress repeated material, surface relevant older sessions, keep current turns last."""
    budget=4900 if provider=="ollama" else 2700
    cap=2450 if provider=="ollama" else 1400
    used=byte_count=0
    selected=[]
    ids=set()
    snippets=set()
    q=words(query)
    # First reserve room across categories. Long pinned notes must not crowd
    # out the latest correction or an exact match from an older conversation.
    groups=(("Ghi nhớ",pinned,355,5),("Gần đây",recent,265,4),
            ("Liên quan",similar,300,4),("Tóm tắt trước",older,155,4))
    for turn in range(5):
        for kind,items,size,limit in groups:
            if turn>=limit:
                continue
            remaining=min(cap-used,budget-byte_count)
            if remaining<68:
                break
            for entry in items:
                if entry["id"] in ids:
                    continue
                speaker={"ai":"TRACE","owner":"Chủ dự án","note":"Ghi chú"}.get(entry["role"],"Khác")
                prefix=kind+" · "+speaker+" · "
                body=excerpt(entry["text"],q,min(size,remaining-len(prefix)-1))
                key=normalize(body)
                if not key or key in snippets:
                    continue
                line=prefix+body
                if len(line.encode())+1>budget-byte_count:
                    line=line.encode()[:budget-byte_count-4].decode("utf-8","ignore")+"…"
                if len(line)<=len(prefix):
                    continue
                ids.add(entry["id"])
                snippets.add(key)
                used+=len(line)+1
                byte_count+=len(line.encode())+1
                selected.append((kind,entry["id"],line))
                break
    # Mark stale snippets so an earlier suggestion cannot supersede a correction.
    order={"Ghi nhớ":0,"Tóm tắt trước":1,"Liên quan":2,"Gần đây":3}
    lines=[s[2] for s in sorted(selected,key=lambda s:(order[s[0]],s[1]))]
    text="\n".join(lines)
    return Pack(provider,text,dict(provider=provider,available=total,used=len(ids),matched=sum(k=="Liên quan" for k,_,_ in selected),
                     before=math.ceil(raw_bytes/3),after=approx(text),chars=len(text),compressed=total>len(ids) or raw_bytes>len(text.encode())))


def recall_requested(text):
    # Only the owner's current message can request archived material.
    key=" ".join(normalize(text).split())
    if re.search(r"\b(khong|dung|khoi) (can |hay )?(doc|nhac|xem|tim|nho|mo|truy) lai\b",key):
        return False
    return bool(re.search(r"\b((doc|nhac|xem|tim|nho|mo|truy) lai|lich su (chat|tro chuyen|hoi thoai)|"
                          r"tin nhan (cu|truoc)|lan truoc (toi|chung ta)|con nho|recall|previous messages)\b",key))


def summarize(rows):
    """Extract a short, attributed digest, retaining recent corrections and decisions."""
    selected=[]
    seen=set()
    for i,(role,body) in enumerate(rows):
        marker=normalize(body)
        if marker in seen:
            continue
        seen.add(marker)
        priority=2 if re.search(r"\b(dinh chinh|sua lai|da chon|thong nhat|ket luan|ghi nho)\b",marker) else 0
        priority+=int(i in (0,len(rows)-1))
        selected.append((priority,i,("Anh" if role=="owner" else "TRACE")+" · "+excerpt(body,set(),114)))
    keep=sorted(selected,key=lambda v:(v[0],v[1]),reverse=True)[:5]
    return "\n".join(line for _,_,line in sorted(keep,key=lambda v:v[1]))


def notes(text,query,limit):
    """Bound research notes independently from the immutable price split and the prompt."""
    out=[]
    seen=set()
    tokens=words(query)
    for row in text.splitlines():
        if not row.strip() or row.strip() in seen:
            continue
        seen.add(row.strip())
        out.append((len(tokens&words(row)),excerpt(row,tokens,320)))
    return "\n".join(s for _,s in sorted(out,key=lambda r:-r[0]))[:limit]


def for_question(memory,provider):
    if isinstance(memory,Pack):
        return memory.text if memory.provider==provider else ""
    return notes(memory,"",2450) if provider=="ollama" else ""

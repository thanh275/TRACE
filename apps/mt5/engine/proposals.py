"""Owner review of a single immutable experiment. This module has no installer or trainer."""
from .journal import now
from . import evolution
from .safeio import digest
from .safety import insist

def register(j,src,kind,ref,signature,body):
    item=dict(body,kind=kind,source=src,evidence=ref,executed=False)
    key=j.archive.store(item)
    with j.db:
        created=j.db.execute("INSERT OR IGNORE INTO proposals VALUES(?,?,?,?,?,?,?,NULL)",
                (key,src,now(),kind,ref,signature,"auto" if kind=="28C" else "pending")).rowcount
    if created and kind!="28C":
        j.event("research","Đã chuẩn bị đề xuất để anh xem.",dict(title=body["title"]),key)
    return j.db.execute("SELECT id FROM proposals WHERE src=? AND kind=? AND signature=?",
                        (src,kind,signature)).fetchone()[0]


def from_comparison(j,ref):
    r=j.archive.load(ref)
    if not r.get("comparison") or r.get("deployable") is not False:
        return None
    errors={v for row in r["variants"] for v in row["errors"]}
    groups=sorted(set(t["group"] for t in r["tests"] if t["id"] in errors))
    if not groups:
        return None
    return register(j,"","4B",ref,digest([r["version"],ref]),dict(
        title="Thử cải thiện cách Qwen đọc dữ kiện",model=r["model"],version=r["version"],
        evidence_note="Nhóm có lỗi gồm "+", ".join(groups)+". Mỗi chế độ đã thử "+str(r["n"])+" câu.",
        scope="Một lượt thử trên bản sao cục bộ. Dùng tình huống giả lập mới cho nhóm có lỗi. Không dùng trò chuyện hay dữ liệu tài khoản.",
        check="So lại bản gốc, trí nhớ và công cụ trên bộ chưa học. Nếu chưa kiểm chứng tài nguyên và khả năng phục hồi, giữ nguyên bản gốc.",
        rollback="Giữ Qwen gốc, loại bản thử khỏi danh sách sử dụng. Không tự thay model.",
        cost="Chưa đo chi phí huấn luyện. Không tải model, phát sinh phí hoặc tự khởi chạy.",
        signature=ref))


def from_sandbox(j,src,ref):
    data=j.archive.load(ref)
    item=data.get("experiment") if "report" in data else data
    evolution.enqueue(j,src,ref,item)
    lab=item.get("lab") or {}
    evidence=lab.get("diagnostic",{})
    if lab.get("deployable") is not False or lab.get("scope")!="training" or lab.get("equivalent") or \
       evidence.get("n",0)<80 or (evidence.get("mean_atr") or 0)<=0 or not item.get("experiment"):
        return None
    signature=digest(item["experiment"])
    return register(j,src,"28C",ref,signature,dict(title="Cải tiến bộ tính chỉ báo · "+item["title"][:120],
        scope="Thư viện tự đối chiếu công thức theo 34C. Mã JavaScript chỉ chạy trong phòng thử.",
        evidence_note="Cùng hướng trên "+str(evidence["aligned"])+"/"+str(evidence["n"])+
            " mẫu học. Chưa trừ phí. Chưa chứng minh mã thử tương đương công thức hoặc hiệu quả độc lập.",
        check="So hai cách tính trên cùng đầu vào, kiểm tra không nhìn trước, đo thời gian và chạy lại thử nghiệm độc lập.",
        rollback="Giữ bộ tính đang dùng và bằng chứng của phiên bản cũ. Không thay EA hoặc quyền.",
        cost="Chưa ước lượng công tích hợp. Không cấp quyền, cài thư viện hay thay đổi TRACE.",signature=signature))


def inspect(j,src,ident):
    row=j.db.execute("SELECT src,t,kind,ref,state,decided FROM proposals WHERE id=? AND src IN (?, '')",(ident,src)).fetchone()
    insist(row,"Không có đề xuất đúng phạm vi.")
    item=j.archive.load(ident)
    insist((item["source"],item["kind"],item["evidence"])==(row[0],row[2],row[3]),"Bằng chứng đã đổi.")
    j.archive.load(row[3])
    return dict(item,id=ident,t=row[1],state=row[4],decided=row[5])


def list_for_review(j,src):
    entries=j.db.execute("""SELECT id FROM proposals WHERE src IN (?, '') AND kind!='28C'
            ORDER BY state='pending' DESC,t DESC LIMIT 8""",(src,))
    return [inspect(j,src,row[0]) for row in entries]


def decide(j,ident,action):
    insist(action in ("review","accept","reject"),"Chỉ được duyệt từng đề xuất.")
    with j.db:
        ok=j.db.execute("UPDATE proposals SET state=?,decided=? WHERE id=? AND state='pending'",
                        (action,now(),ident)).rowcount
        insist(ok==1,"Đề xuất đã có quyết định hoặc không còn hiệu lực.")
    j.event("notice","Đã ghi lựa chọn cho đề xuất. Chưa thực thi thay đổi.",dict(action=action),ident)

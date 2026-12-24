"""Deterministic, bounded strategy language and independent frozen numeric models.

No eval, imports, memory, indexing by the candidate or access to holdout labels.
The last expression is a signed score computed on CLOSED bars only.
"""
import ast
import math
import operator
from statistics import fmean
from .safeio import digest
from . import frames, indicators, council

VARIABLES=("time","open","high","low","close","volume","spread","rsi","ema","atr")
BASE="(close-ema)/(atr+0.01)"
WINDOWS={"mean","std","lag","delta","zscore","highest","lowest","rank","smooth"}
UNARY={"abs":abs,"sign":lambda x:(x>0)-(x<0),"log":lambda x:math.copysign(math.log1p(abs(x)),x),
       "sqrt":lambda x:math.sqrt(abs(x)),"tanh":math.tanh,"sin":math.sin}
BINARY={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
        ast.Div:lambda a,b:a/b if abs(b)>1e-10 else 0,ast.Gt:operator.gt,ast.Lt:operator.lt}
GAP=12
ENGINE_VERSION=2


class ModelError(ValueError):
    pass


def bounded(x,limit=1e8):
    if not math.isfinite(x):
        raise ModelError("Kết quả không hữu hạn.")
    return float(max(-limit,min(limit,x)))


def window(op,values,n):
    out=[]
    avg=values[0]
    total=sq=0.
    for i,x in enumerate(values):
        total+=x
        sq+=x*x
        if i>=n:
            total-=values[i-n]
            sq-=values[i-n]**2
        count=min(i+1,n)
        if op=="mean":
            y=total/count
        elif op=="smooth":
            avg+=(x-avg)*2/(n+1)
            y=avg
        elif op in ("std","zscore"):
            sd=math.sqrt(max(0,sq/count-(total/count)**2))
            y=sd if op=="std" else ((x-total/count)/sd if sd>1e-8 else 0)
        elif op=="lag":
            y=values[max(0,i-n)]
        elif op=="delta":
            y=x-values[max(0,i-n)]
        else:
            w=values[i+1-count:i+1]
            y=max(w) if op=="highest" else min(w) if op=="lowest" else sum(a<=x for a in w)/count
        out.append(bounded(y))
    return out


def profile_feature(name,rows):
    """The same closed-bar quantities used in the training profile, never its future labels."""
    if name=="range":
        return [bounded(r[2]-r[3]) for r in rows]
    if name not in ("range_atr","ema_gap_atr"):
        raise ModelError("Tên biến chưa khai báo. Cần dùng cột nến hoặc biến đã tính ở dòng trước.")
    left,right=(2,3) if name=="range_atr" else (4,8)
    return [bounded(BINARY[ast.Div](bounded(r[left]-r[right]),r[9])) for r in rows]


def formula(source,rows,*,columns=None):
    if not isinstance(source,str) or not 1<=len(source)<=800 or not rows or len(rows)>20000:
        raise ModelError("Kích thước công thức hoặc dữ liệu không hợp lệ.")
    try:
        root=ast.parse(source.strip(),mode="exec")
    except (SyntaxError,ValueError,RecursionError):
        raise ModelError("Công thức sai cú pháp.") from None
    if not root.body or not isinstance(root.body[-1],ast.Expr) or len(root.body)>9 or \
       len(list(ast.walk(root)))>128:
        raise ModelError("Cần một biểu thức cuối và tối đa tám biến trung gian.")
    env={name:[float(row[j]) for row in rows] for j,name in enumerate(VARIABLES)}

    derived={} if columns is None else columns

    def compute(node):
        if isinstance(node,ast.Name):
            # A previous formula may already define a local variable called range.
            if node.id in env:
                return env[node.id]
            if node.id in ("range","range_atr","ema_gap_atr"):
                return profile_feature(node.id,rows)
            if not derived:
                derived.update(indicators.catalog(rows))
            if node.id in derived:
                return [bounded(v) for v in derived[node.id]]
            raise ModelError("Tên chỉ báo hoặc biến chưa khai báo.")
        if isinstance(node,ast.Constant) and type(node.value) in (float,int) and abs(node.value)<=1e6:
            return [float(node.value)]*len(rows)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):
            return [-v for v in compute(node.operand)]
        if isinstance(node,ast.BinOp) and type(node.op) in BINARY:
            fn=BINARY[type(node.op)]
            return [bounded(fn(x,y)) for x,y in zip(compute(node.left),compute(node.right))]
        if isinstance(node,ast.Compare) and len(node.ops)==1 and type(node.ops[0]) in BINARY:
            fn=BINARY[type(node.ops[0])]
            return [float(fn(x,y)) for x,y in zip(compute(node.left),compute(node.comparators[0]))]
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
            f=node.func.id
            if f in indicators.AVERAGES:
                n=node.args[1] if len(node.args)==2 else None
                if not isinstance(n,ast.Constant) or type(n.value) is not int or not 1<=n.value<=200:
                    raise ModelError("Hàm MA cần chuỗi và chu kỳ từ 1 đến 200.")
                return [bounded(x) for x in indicators.ma(f,compute(node.args[0]),n.value)]
            if f in UNARY and len(node.args)==1:
                return list(map(UNARY[f],compute(node.args[0])))
            if f in WINDOWS and len(node.args)==2:
                size=node.args[1]
                if isinstance(size,ast.Constant) and type(size.value)==int and 1<=size.value<=120:
                    return window(f,compute(node.args[0]),size.value)
            if f in ("min","max") and len(node.args)==2:
                return list(map(min if f=="min" else max,compute(node.args[0]),compute(node.args[1])))
            if f=="choose" and len(node.args)==3:
                return [x if c>0 else y for c,x,y in zip(*(compute(arg) for arg in node.args))]
            if f in WINDOWS:
                raise ModelError("Hàm cửa sổ cần chuỗi và số nguyên từ 1 đến 120.")
            if f=="count":
                raise ModelError("Không có count. Dùng mean(close>open, 5) để đo tỷ lệ nến tăng trên tối đa 5 nến.")
            if f in UNARY or f in ("min","max","choose"):
                n=1 if f in UNARY else 3 if f=="choose" else 2
                raise ModelError(f+" cần "+str(n)+" tham số.")
        if isinstance(node,ast.Subscript):
            raise ModelError("Không dùng chỉ mục. Dùng lag(close, 1) để đọc giá đóng trước đó.")
        raise ModelError("Phép tính chưa được bộ chạy cho phép.")

    for stmt in root.body[:-1]:
        if not isinstance(stmt,ast.Assign) or len(stmt.targets)!=1 or not isinstance(stmt.targets[0],ast.Name):
            raise ModelError("Chỉ dùng biến cục bộ.")
        name=stmt.targets[0].id
        if name in env or not name.isascii() or name.startswith("_") or len(name)>24:
            raise ModelError("Tên biến trùng hoặc không hợp lệ.")
        env[name]=compute(stmt.value)
    return compute(root.body[-1].value)


def split_rows(rows):
    if len(rows)<900 or any(a[0]>=b[0] for a,b in zip(rows,rows[1:])):
        raise ModelError("Cần tối thiểu 900 nến đã đóng theo đúng thứ tự.")
    i,j=int(len(rows)*.55),int(len(rows)*.77)
    return rows[:i],rows[i+GAP:j],rows[j+GAP:]


def label(rows,i):
    # Decide at close, enter the NEXT open, exit three bars later. Never label over a gap.
    if i<0 or i+4>=len(rows) or rows[i+4][0]-rows[i][0]!=4*frames.seconds(rows[i]):
        return None
    return bounded((rows[i+4][1]-rows[i+1][1])/max(1e-8,rows[i][9]),3)


def features(rows,source):
    values=formula(source,rows)
    def row_at(i,row,v):
        atr=max(row[9],1e-8)
        return [1.,math.tanh(v),math.tanh((row[4]-row[8])/atr),
                (row[7]-50)/50, math.tanh((row[4]-rows[max(0,i-3)][4])/atr),
                math.tanh((row[4]-row[1])/atr),math.tanh((row[2]-row[3])/atr-1),
                math.tanh(v)*(row[7]-50)/50]
    return [row_at(i,row,v) for i,(row,v) in enumerate(zip(rows,values))]


def ridge(xs,ys,penalty):
    # Solve the small regularised normal equations by pivoted elimination.
    p=len(xs[0])
    a=[[sum(x[i]*x[j] for x in xs)+(penalty if i==j else 0.) for j in range(p)]
       +[sum(x[i]*y for x,y in zip(xs,ys))] for i in range(p)]
    for i in range(p):
        j=max(range(i,p),key=lambda k:abs(a[k][i]))
        a[i],a[j]=a[j],a[i]
        pivot=a[i][i]
        a[i]=[x/pivot for x in a[i]]
        for j in range(p):
            if i!=j:
                r=a[j][i]
                a[j]=[x-r*y for x,y in zip(a[j],a[i])]
    return [row[-1] for row in a]


def bucket(v):
    return int(v>-.6)+int(v>-.1)+int(v>.1)+int(v>.6)


def state(x):
    return bucket(x[1])*5+bucket(x[4])


def qlearn(rows,xs,friction):
    # Multi-step choices. State includes prior inventory. Counterfactual rewards
    # are available for all three actions in the historical simulator.
    table=[[0.]*3 for _ in range(25*3)]
    for epoch in range(5):
        rate=.12/(1+epoch*.15)
        for i in range(len(rows)-3,119,-1):
            if rows[i+2][0]-rows[i][0]!=2*frames.seconds(rows[i]):
                continue
            change=bounded((rows[i+2][1]-rows[i+1][1])/max(rows[i][9],1e-8),2)
            current=state(xs[i])*3
            nxt=state(xs[i+1])*3
            for old in range(3):
                for act in range(3):
                    cost=abs(act-old)*friction
                    target=(act-1)*change-cost+.88*max(table[nxt+act])
                    table[current+old][act]+=rate*(target-table[current+old][act])
    return table


def fit_policy(kind,train,source=BASE,*,stop=1.6,take=2.5,threshold=.36,style="",profile=None):
    if len(train)<250 or kind not in ("factor","ridge","q"):
        raise ModelError("Chưa đủ mẫu học hoặc kiểu mô hình không hợp lệ.")
    if not (0.5<=stop<=6 and 0.5<=take<=10 and .05<=threshold<=.95):
        raise ModelError("Phạm vi tham số nghiên cứu không hợp lệ.")
    xs=features(train,source)
    policy=dict(kind=kind,source=source,stop=stop,take=take,threshold=threshold,style=style,
                version=ENGINE_VERSION,trained=train[-1][0],dataset=digest(train))
    if profile is not None:
        policy["profile"]=frames.normalize(profile)
        if frames.span(policy)!=frames.seconds(train[-1]):
            raise ModelError("Khung huấn luyện khác cấu hình.")
    if kind=="ridge":
        samples=[(xs[i],label(train,i)) for i in range(120,len(train))]
        pairs=[(x,y) for x,y in samples if y is not None]
        if len(pairs)<80:
            raise ModelError("Mẫu học có quá nhiều khoảng ngắt.")
        policy["weights"]=ridge(*zip(*pairs),penalty=3.)
    if kind=="q":
        policy["q"]=qlearn(train,xs,.12)
    policy["id"]=digest(policy)[:20]
    return policy


def moving_averages(policy):
    """Explicit MA references in the sealed score, not the candidate pool or the advisory panel."""
    names={k+"20":(k,20) for k in indicators.AVERAGES}
    names.update({key:("ema",20) for key in ("ema","ema_gap_atr","ema_slope_atr","keltner_z")})
    def parse(source,raw=None):
        local={}
        def refs(node):
            if isinstance(node,ast.Name):
                if node.id in local:
                    return set(local[node.id])
                if node.id=="raw" and raw is not None:
                    return set(raw)
                return {names[node.id]} if node.id in names else set()
            if isinstance(node,ast.Call):
                found=refs(node.args[0])
                kind=node.func.id
                if kind in indicators.AVERAGES or kind in ("mean","smooth"):
                    found.add(({"mean":"sma","smooth":"ema"}.get(kind,kind),node.args[1].value))
                return found.union(*(refs(arg) for arg in node.args[1:]))
            return set().union(*(refs(child) for child in ast.iter_child_nodes(node)))
        body=ast.parse(source.strip()).body
        for stmt in body[:-1]:
            local[stmt.targets[0].id]=refs(stmt.value)
        return refs(body[-1].value)
    try:
        raw=parse(policy["source"])
        if policy["kind"]=="council":
            used=set().union(*(parse(member["expr"],raw) for member in policy["members"].values()))
        elif policy["kind"] in ("ridge","compact"):
            weights=policy["weights"]
            used=set(raw) if weights[1] or len(weights)>7 and weights[7] else set()
            if weights[2]:
                used.add(("ema",20))
        else:
            used=raw
        return [f"{k.upper()} {n}" for k,n in sorted(used)]
    except (SyntaxError,AttributeError,TypeError,IndexError,KeyError,RecursionError,ValueError):
        return None


def scores(policy,rows):
    if policy.get("version")!=ENGINE_VERSION or policy.get("id")!=digest({k:v for k,v in policy.items() if k!="id"})[:20]:
        raise ModelError("Phiên bản không khớp bằng chứng.")
    if frames.span(policy)!=frames.seconds(rows[-1]):
        raise ModelError("Khung tín hiệu khác khung huấn luyện.")
    if policy["kind"]=="council":
        return council.series(policy,rows)
    xs=features(rows,policy["source"])
    if policy["kind"] in ("ridge","compact"):
        return [math.tanh(sum(x*w for x,w in zip(row,policy["weights"]))) for row in xs]
    if policy["kind"]=="q":
        out=[]
        old=1
        for row in xs:
            values=policy["q"][3*state(row)+old]
            old=max((1,0,2),key=lambda a:values[a])
            out.append(float(old-1))
        return out
    if policy["kind"]!="factor":
        raise ModelError("Thiếu bộ chạy chiến lược.")
    return [row[1] for row in xs]


def population(train,invention=None,profile=None):
    # Fixed comparators are always present. Qwen can add a novel feature learned three ways.
    plans=[("factor",BASE,"Theo xu hướng"),("factor","(50-rsi)/20","Hồi về trung bình"),
           ("ridge",BASE,"Hồi quy có điều chuẩn"),("q","delta(close, 4)/(atr+0.01)","Học tăng cường")]
    sources=invention if isinstance(invention,(tuple,list)) else [invention]
    for i,source in enumerate(dict.fromkeys(sources)):
        if not source or source==BASE or i>=3:
            continue
        prefix="Công thức mới" if i==0 else "Công thức "+str(i+1)
        plans.extend((kind,source,prefix+suffix) for kind,suffix in
                     (("factor",""),("ridge"," và ML"),("q"," và RL")))
    return [fit_policy(kind,train,code,style=name,profile=profile) for kind,code,name in plans]

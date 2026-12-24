"""Train a small causal direction classifier in the disposable lab. Independent numeric replay."""
import math
from . import lab, learning
from .safeio import digest

# The AI writes and tests its feature separately. The learner sees only normalized features,
# labels and an eligibility mask from the training partition. No future partition is opened.
PROGRAM="""
const w = Array(8).fill(0);
for(let epoch=0;epoch<6;epoch++){
 const lr=0.045/(1+epoch*0.35);
 for(const row of bars){
  if(row[9]!==1) continue;
  let z=0;
  for(let i=0;i<8;i++) z+=row[i]*w[i];
  const err=row[8]-Math.tanh(z);
  for(let i=0;i<8;i++) w[i]=w[i]*(1-lr*0.015)+lr*err*row[i];
 }
}
return bars.map((_,i)=>i<8?w[i]:0);
"""


def sample(rows,source):
    x=learning.features(rows,source)
    data=[]
    for i,inputs in enumerate(x):
        label=learning.label(rows,i) if i>=120 else None
        use=label is not None and abs(label)>.04
        data.append([*inputs,(1 if label>0 else -1) if use else 0,int(use)])
    if sum(r[9] for r in data)<80 or not all(math.isfinite(v) and abs(v)<=1.001 for row in data for v in row):
        raise lab.LabError("Mẫu huấn luyện chưa đủ nhãn hợp lệ.")
    return data


def reproduce(data):
    w=[0.]*8
    for epoch in range(6):
        rate=.045/(1+.35*epoch)
        for row in data:
            if row[-1]:
                err=row[8]-math.tanh(sum(a*b for a,b in zip(row,w)))
                w=[v*(1-rate*.015)+rate*err*x for v,x in zip(w,row)]
    return [round(v,8) for v in w]


def receipt(rows,data,weights):
    return dict(engine="compact/1",trainer=digest(PROGRAM),sample=digest(rows),labels=sum(r[-1] for r in data),
                weights=digest(weights),scope="training",isolated=True)


def train(rows,source,profile,cancel):
    if cancel():
        raise lab.LabError("Nhiệm vụ đã dừng.")
    data=sample(rows,source)
    result=lab.trial(PROGRAM,data,cancelled=cancel)
    weights=reproduce(data)
    if (len(result)!=len(rows) or any(result[8:]) or
            any(not math.isfinite(v) or abs(v-r)>1e-7 for v,r in zip(result,weights))):
        raise lab.LabError("Không tái lập được trọng số đã học trong phòng thử.")
    p=learning.fit_policy("factor",rows,source,profile=profile,style="Công thức mới và học tuần tự")
    p.update(kind="compact",weights=weights)
    p["id"]=digest({k:v for k,v in p.items() if k!="id"})[:20]
    return p,receipt(rows,data,weights)


def verified(policy,rows,record):
    if not record or policy.get("kind")!="compact" or digest(rows)!=policy.get("dataset"):
        return False
    data=sample(rows,policy["source"])
    weights=reproduce(data)
    return (policy["weights"]==weights and receipt(rows,data,weights)==record and
            policy["id"]==digest({k:v for k,v in policy.items() if k!="id"})[:20])

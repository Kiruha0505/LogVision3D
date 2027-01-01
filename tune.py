from app.analysis import Encoder,compare
from app.generator import TOPICS,RARE
from tests.quality import EXTRA,pair_metrics
import json,time,resource,sys,onnxruntime,numpy as np,hashlib
from pathlib import Path
from download import HASHES
for key,digest in HASHES.items():
 assert hashlib.sha256((Path("model")/Path(key).name).read_bytes()).hexdigest()==digest

from statistics import median
import gc
texts=[s for topic in TOPICS.values() for s in topic[3]]+RARE+[s for group in EXTRA for s in group]
clock=time.perf_counter

from collections import Counter
import os
src=Path("app/analysis.py").read_text().replace("num_threads = 4","num_threads = 2")
ns={"__name__":"testencoder","__file__":"/srv/app/analysis.py"}
exec(src,ns)
model=ns["Encoder"]()
def encode(batch,sort):
 order=list(range(len(texts)))
 if sort:
  order.sort(key=lambda i:len(texts[i]))
 x=np.concatenate([model.encode([texts[i] for i in order[o:o+batch]]) for o in range(0,len(order),batch)])
 return x[np.argsort(order)]
ref=encode(32,False)
for batch,sort in [(32,False),(32,True),(16,True),(8,True),(4,True),(1,False)]:
 times=[]
 for _ in range(5):
  t=clock()
  x=encode(batch,sort)
  times.append(round((clock()-t)*1000,1))
 print("TUNE",onnxruntime.__version__,batch,sort,"cos",np.min(np.sum(ref*x,axis=1)),"median",median(times),"ms",times,flush=True)
opt=onnxruntime.SessionOptions()
opt.intra_op_num_threads=2
opt.enable_profiling=True
model.model=onnxruntime.InferenceSession("model/model_quint8_avx2.onnx",opt,providers=["CPUExecutionProvider"])
for _ in range(4):model.encode(texts[:32])
prof=json.load(open(model.model.end_profiling()))
c=Counter()
for record in prof:
 if record.get("cat")=="Node":c[record["args"].get("op_name")]+=record["dur"]
print("PROFILE",c.most_common(9))

from app.analysis import Encoder,compare
from app.generator import TOPICS,RARE
from tests.quality import EXTRA,pair_metrics
import json,time,resource,sys,onnxruntime,numpy as np,hashlib
from pathlib import Path
from download import HASHES
for key,digest in HASHES.items():
 assert hashlib.sha256((Path("model")/Path(key).name).read_bytes()).hexdigest()==digest
clock=time.perf_counter
t=clock()
model=Encoder()
r=dict(threads=model.model.get_session_options().intra_op_num_threads,python=sys.version.split()[0],ort=onnxruntime.__version__,init=1000*(clock()-t),samples={},perf={})
alltexts=[]
for name,topics,noise in [("demo",[v[3] for v in TOPICS.values()],RARE),("extra",EXTRA,[])]:
 pairs=[(s,i) for i,group in enumerate(topics) for s in group]+[(s,-1) for s in noise]
 texts,truth=zip(*pairs)
 alltexts.extend(texts)
 x=model.encode(list(texts))
 xyz,labels,metrics=compare(x,truth)
 assert np.isfinite(xyz).all()
 r["samples"][name]={k:dict(**pair_metrics(truth,v),ari=metrics[k]["ari"],noise=metrics[k]["noise"],labels=v.tolist()) for k,v in labels.items()}
alltexts+=["Ошибка доступа /v1/login", "WARN ⚠️","error "*500,"Ошибка\nсервиса","", "кириллица Москва"]
x=model.encode(alltexts)
assert x.shape==(len(alltexts),384) and np.isfinite(x).all() and np.allclose(np.linalg.norm(x,axis=1),1)
r["vectors"]=x.tolist()
for key,fn,n in [("single",lambda:model.encode(alltexts[:1]),30),("batch32",lambda:model.encode(alltexts[:32]),15),("encode105",lambda:model.encode(alltexts[:105]),10),("pipeline105",lambda:compare(model.encode(alltexts[:105])),6)]:
 fn()
 times=[]
 for _ in range(n):
  t=clock()
  fn()
  times.append(round(1000*(clock()-t),3))
 r["perf"][key]=times
r["rss"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
print(json.dumps(r))

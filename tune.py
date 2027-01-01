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
original=onnxruntime.SessionOptions
first=None
for threads,spin,level in [(4,True,None),(2,True,None),(1,True,None),(2,False,None),(4,False,None),(2,True,"ORT_ENABLE_EXTENDED"),(2,True,"ORT_ENABLE_BASIC")]:
 def options():
  config=original()
  if not spin:config.add_session_config_entry("session.intra_op.allow_spinning","0")
  if level:config.graph_optimization_level=getattr(onnxruntime.GraphOptimizationLevel,level)
  return config
 onnxruntime.SessionOptions=options
 src=Path("app/analysis.py").read_text().replace("num_threads = 4","num_threads = "+str(threads))
 ns={"__name__":"testencoder","__file__":"/srv/app/analysis.py"}
 exec(src,ns)
 model=ns["Encoder"]()
 x=model.encode(texts)
 if first is None:first=x
 t0=clock()
 times=[]
 for _ in range(8):
  t=clock()
  model.encode(texts)
  times.append(round((clock()-t)*1000,1))
 print("TUNE",onnxruntime.__version__,threads,spin,level,"diff",float(abs(x-first).max()),"median",median(times),"ms",times,flush=True)
 del model
 gc.collect()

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
from concurrent.futures import ThreadPoolExecutor
import math
model=Encoder()
ref=model.encode(texts)
def bench(name,fn,n):
 first=fn()
 times=[]
 for _ in range(n):
  t=clock()
  x=fn()
  times.append(round(1000*(clock()-t),2))
 print("ISOLATE",sys.version.split()[0],onnxruntime.__version__,name,"median_ms",round(median(times),2),"p95",sorted(times)[math.ceil(.95*n)-1],"cos",np.min(np.sum(first*ref,axis=1)),flush=True)
bench("encode105",lambda:model.encode(texts),10)

if sys.version_info.minor==14:
 for workers in [2,4]:
  opt=onnxruntime.SessionOptions()
  opt.intra_op_num_threads=4//workers
  model.model=onnxruntime.InferenceSession("model/model_quint8_avx2.onnx",opt,providers=["CPUExecutionProvider"])
  with ThreadPoolExecutor(workers) as executor:
   parts=[texts[i:i+32] for i in range(0,len(texts),32)]
   bench("parallel"+str(workers),lambda:np.concatenate(list(executor.map(model.encode,parts))),10)
   parts=[list(x) for x in np.array_split(texts,workers)]
   bench("balanced"+str(workers),lambda:np.concatenate(list(executor.map(model.encode,parts))),10)

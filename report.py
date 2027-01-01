import json,statistics,math,itertools
def group(name):
 return [json.load(open(name+str(i)+".json")) for i in [1,2]]
a,b=group("previous"),group("candidate")
for runs in (a,b):
 print("RESULT versions",runs[0]["python"],runs[0]["ort"],"threads",runs[0]["threads"],"init_ms",[round(r["init"]) for r in runs],"peak_MiB",[round(r["rss"]) for r in runs])
 for key in runs[0]["perf"]:
  v=sorted(runs[0]["perf"][key]+runs[1]["perf"][key])
  print("RESULT",key,len(v),"median",round(statistics.median(v),2),"p95",v[math.ceil(.95*len(v))-1],"rounds",[round(statistics.median(r["perf"][key]),2) for r in runs])
 for name,sc in runs[0]["samples"].items():
  for k,v in sc.items():
   print("RESULT",name,k,{m:s for m,s in v.items() if m!="labels"})
def pairs(y):return {(i,j) for i,j in itertools.combinations(range(len(y)),2) if y[i]==y[j] and y[i]>=0}
for x in [a[1],b[0],b[1]]:
 z=list(zip(a[0]["vectors"],x["vectors"],strict=True))
 diff=max(abs(i-j) for u,v in z for i,j in zip(u,v,strict=True))
 cos=min(sum(i*j for i,j in zip(u,v))/math.sqrt(sum(i*i for i in u)*sum(j*j for j in v)) for u,v in z)
 print("RESULT",len(z),"max_abs",diff,"min_cos",cos)
 for name,sc in x["samples"].items():
  for k,v in sc.items():
   y=a[0]["samples"][name][k]["labels"]
   print("RESULT",name,k,"changed pairs",len(pairs(y)^pairs(v["labels"])))

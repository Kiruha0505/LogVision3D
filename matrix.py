from pathlib import Path
import math, json, statistics, subprocess, sys
versions=[s.split()[0].split("==")[1] for s in Path("wheels.txt").read_text().splitlines()]
if sys.argv[1]=="reverse":versions.reverse()
def run(v):
    cmd=["docker","run","--rm","--network","none","--cpus=4","--memory=3g","-i"]
    if v:
        cmd+=["-v",str(Path("wheels",v).resolve())+":/ort:ro","-e","PYTHONPATH=/ort"]
    cmd+=["candidate" if v else "previous","python","-"]
    res=json.loads(subprocess.check_output(cmd,input=Path("probe.py").read_bytes()))
    assert res["ort"]==(v or "1.23.2")
    return res
base=run(None)
def report(r):
    times=[round(statistics.median(r["perf"][k]),2) for k in ("single","batch32","encode105","pipeline105")]
    paired=list(zip(base["vectors"],r["vectors"],strict=True))
    diff=max(abs(i-j) for u,v in paired for i,j in zip(u,v,strict=True))
    cosine=min(sum(i*j for i,j in zip(u,v))/math.sqrt(sum(i*i for i in u)*sum(j*j for j in v)) for u,v in paired)
    stats=[]
    for group in ("demo","extra"):
        for mode in ("semantic","projected"):
            m=r["samples"][group][mode]
            stats.append([m[k] for k in ("precision","recall","ari","noise")])
    print("MATRIX",r["ort"],*times,round(r["rss"]),round(diff,7),round(cosine,7),stats,flush=True)
report(base)
fail=[]
for v in versions:
    try:report(run(v))
    except Exception as exc:
        print("FAILED",v,type(exc).__name__)
        fail.append(v)
report(run(None))
assert not fail,fail

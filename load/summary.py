import csv, json, math, sys, re
from pathlib import Path
from datetime import datetime
from collections import defaultdict
label, version, scenario, rate, duration = sys.argv[1:]
path=Path("results")/label
duration=float(duration.rstrip("s"))
values=[]; op=defaultdict(list); success=[]; starts=[]; failures=0; requests=0; dropped=0
def stamp(s):
    return datetime.fromisoformat(re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6,"0"), s).replace("Z","+00:00")).timestamp()
with (path/"raw.jsonl").open() as f:
    for line in f:
        rec=json.loads(line)
        if rec.get("type")!="Point": continue
        m=rec["metric"]; d=rec["data"]; v=d["value"]
        if m=="load_http_wall_ms": values.append(v);op[d["tags"]["op"]].append(v)
        elif m=="load_requests_started": starts.append(stamp(d["time"]))
        elif m=="load_requests_successful": success.append(stamp(d["time"]))
        elif m=="load_request_failure": requests+=1;failures+=v
        elif m=="dropped_iterations": dropped+=v
assert values and starts and requests
def percentile(a,p): return sorted(a)[max(0,math.ceil(len(a)*p)-1)]
window=min(starts)+duration
p95=percentile(values,.95)
worst=max(percentile(a,.95) for a in op.values())
row={"label":label,"version":version,"scenario":scenario,"rate":rate,"duration":duration,
     "actual":round(sum(t<window for t in success)/duration,2),"p50":percentile(values,.5),
     "p95":p95,"max":max(values),"errors_pct":round(100*failures/requests,3),"dropped":int(dropped),
     "worst_p95":worst,"SLO":"PASS" if worst<500 and p95<500 and failures/requests<.01 and dropped==0 else "FAIL"}
print("karina_plokhuta",json.dumps(row,ensure_ascii=False))
(path/"metrics.json").write_text(json.dumps(row,indent=2))
rows=[json.loads(p.read_text()) for p in Path("results").glob("*/metrics.json")]
with Path("results/comparison.csv").open("w") as f:
    w=csv.DictWriter(f,fieldnames=list(row));w.writeheader();w.writerows(sorted(rows,key=lambda r:(r["scenario"],r["version"],float(r["rate"]))))

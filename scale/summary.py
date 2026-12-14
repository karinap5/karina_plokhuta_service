"""Compute the same metrics as DZ3, and count actual measured upstream requests."""
import csv,json,math,re,sys,statistics
from pathlib import Path
from datetime import datetime
label,count,rate,duration=sys.argv[1:]
base=Path('results/scale'); folder=base/label
rate=int(rate); duration=float(duration.rstrip('s')); count=int(count)
def stamp(s):
    return datetime.fromisoformat(re.sub(r"\.(\d+)",lambda m:"."+m.group(1)[:6].ljust(6,"0"),s).replace("Z","+00:00")).timestamp()
values=[];starts=[];success=[];failures=0;requests=0;dropped=0
for line in (folder/'raw.jsonl').open():
    rec=json.loads(line)
    if rec.get('type')!='Point':continue
    m=rec['metric'];d=rec['data'];v=d['value']
    if m=='load_http_wall_ms':values.append(v)
    elif m=='load_requests_started':starts.append(stamp(d['time']))
    elif m=='load_requests_successful':success.append(stamp(d['time']))
    elif m=='load_request_failure':requests+=1;failures+=v
    elif m=='dropped_iterations':dropped+=v
assert values and starts and requests
def percentile(p):return sorted(values)[max(0,math.ceil(len(values)*p)-1)]
window=min(starts)+duration
upstreams={}
for line in (folder/'upstreams.txt').open():
    m=re.search(r'\b200\s+([0-9.]+:8000)\s+[0-9.]+\s+"GET /api/slots\?',line)
    if m:upstreams[m.group(1)]=upstreams.get(m.group(1),0)+1
assert len(upstreams)==count, f'Expected traffic on {count} replicas, got {upstreams}'
stats={}
for line in (folder/'resources.txt').open():
    m=re.match(r'karina_dz3_scale-(api2|api|db|lb)-1\s+([0-9.]+)%',line)
    if m:stats.setdefault(m.group(1),[]).append(float(m.group(2)))
p95=percentile(.95)
row=dict(label=label,instances=count,rate=rate,duration=duration,actual=round(sum(t<window for t in success)/duration,2),p50=percentile(.5),p95=p95,max=max(values),errors_pct=round(100*failures/requests,3),dropped=int(dropped),SLO='PASS' if p95<500 and failures/requests<.01 and dropped==0 else 'FAIL',upstreams=upstreams,mean_cpu={k:round(statistics.mean(v),2) for k,v in stats.items()})
(folder/'metrics.json').write_text(json.dumps(row,indent=2))
print(json.dumps(row,ensure_ascii=False))
rows=[json.loads(p.read_text()) for p in base.glob('*/metrics.json')]
with (base/'comparison.csv').open('w') as f:
    w=csv.DictWriter(f,fieldnames=list(row));w.writeheader();w.writerows(sorted(rows,key=lambda x:(x['rate'],x['instances'])))

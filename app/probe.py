"""One reproducible request or real EXPLAIN on the same working dataset."""
import argparse
import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
import httpx
from app.db import DB

BASE = "http://localhost:8000"
P = {"service_id":1,"start":"2026-10-01T00:00:00Z","end":"2027-02-04T00:00:00Z","page":1,"size":20}
DAY = {**P, "specialist_id":1,"start":"2026-10-02T00:00:00Z","end":"2026-10-03T00:00:00Z"}
def read(client, params):
    start = time.perf_counter()
    r=client.get(BASE+"/api/slots",params=params)
    r.raise_for_status()
    body=r.json()
    ms=(time.perf_counter()-start)*1000
    digest=hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    print(f"karina_plokhuta | HTTP {r.status_code} | {ms:.2f} ms | SQL={r.headers['x-query-count']} | rows={len(body['items'])} | total={body['total']} | sha256={digest}",flush=True)
    return body
def explain():
    condition = """s.service_id=%s AND sl.starts_at >= %s AND sl.starts_at < %s
          AND sl.ends_at-sl.starts_at >= make_interval(mins => %s)
          AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.specialist_id=sl.specialist_id
            AND a.status='booked' AND a.starts_at < sl.starts_at+make_interval(mins => %s) AND a.ends_at > sl.starts_at)"""
    params=[1,datetime.fromisoformat(P["start"].replace("Z","+00:00")),datetime.fromisoformat(P["end"].replace("Z","+00:00")),30,30]
    query=f"SELECT sl.id,sl.specialist_id,s.name AS specialist,sl.starts_at,sl.ends_at FROM slots sl JOIN specialists s ON s.id=sl.specialist_id WHERE {condition} ORDER BY sl.starts_at,sl.id LIMIT %s OFFSET %s"
    with DB() as db:
        for row in db.query("EXPLAIN (ANALYZE, BUFFERS) "+query,params+[20,0]):
            print(row["QUERY PLAN"])
def main():
    a=argparse.ArgumentParser();a.add_argument("mode",choices=["sql","day","cache","explain","behavior","book","cancel"]);mode=a.parse_args().mode
    if mode=="explain":
        explain();return
    with httpx.Client(auth=("demo","demo"),timeout=60) as c:
        if mode=="sql": read(c,P)
        elif mode=="day": read(c,DAY)
        elif mode=="cache":
            print("EMPTY");first=read(c,DAY);print("FILLED");assert first==read(c,DAY)
            print("Cache interface: http://localhost:20813/api/cache-view")
        else:
            state = Path("results/shot_booking.json")
            if mode == "cancel":
                saved = json.loads(state.read_text())
                r=c.post(BASE+f"/api/appointments/{saved['appointment_id']}/cancel");r.raise_for_status()
                assert saved["before"]==read(c,DAY)
                print("Slot returned:",saved["slot_id"])
                print("Other period:");read(c,{**DAY,"start":"2026-10-03T00:00:00Z","end":"2026-10-04T00:00:00Z"})
                state.unlink()
                return
            if mode == "book" and state.exists():
                raise RuntimeError("Booking already created. Run shot 11 11 to cancel it first.")
            before=read(c,DAY);slot=before["items"][0]["id"];print("Slot:",slot)
            from concurrent.futures import ThreadPoolExecutor
            def book(_):
                with httpx.Client(auth=("demo","demo"),timeout=60) as client:
                    return client.post(BASE+"/api/appointments",json={"slot_id":slot,"service_id":1})
            with ThreadPoolExecutor(2) as pool: responses=list(pool.map(book, range(2)))
            print("Concurrent booking:",sorted(r.status_code for r in responses))
            assert sorted(r.status_code for r in responses)==[201,409]
            aid=next(r.json()["id"] for r in responses if r.status_code==201)
            after=read(c,DAY);assert slot not in {x["id"] for x in after["items"]}
            print("Slot disappeared:",slot)
            if mode == "book":
                state.parent.mkdir(parents=True,exist_ok=True)
                state.write_text(json.dumps({"appointment_id":aid,"slot_id":slot,"before":before},ensure_ascii=False))
                print("Screenshot now. To cancel: shot 11 11")
                return
            input("Сделай скрин интерфейса приложения, затем Enter для отмены: ")
            r=c.post(BASE+f"/api/appointments/{aid}/cancel");r.raise_for_status()
            assert before==read(c,DAY)
            print("Slot returned:",slot)
            print("Other period:");read(c,{**DAY,"start":"2026-10-03T00:00:00Z","end":"2026-10-04T00:00:00Z"})
if __name__=="__main__": main()

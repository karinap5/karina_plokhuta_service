"""Single-worker schedule cache. Keys describe all inputs that affect the response."""
import os
from threading import RLock
from time import monotonic
from datetime import timezone

enabled = os.getenv("CACHE_ENABLED", "0") == "1"
lock = RLock()
entries = {}
generations = {}
TTL = 60
MAX_ENTRIES = 512

def key_for(service_id, specialist_id, start, end, page, size):
    return (service_id, specialist_id, start.astimezone(timezone.utc).isoformat(),
            end.astimezone(timezone.utc).isoformat(), page, size)

def get(key):
    with lock:
        item = entries.get(key)
        if item and item[0] > monotonic():
            return item[1], generations.get(key[0], 0)
        entries.pop(key, None)
        return None, generations.setdefault(key[0], 0)

def put(key, value, generation):
    with lock:
        if generations.get(key[0], 0) != generation:
            return
        if len(entries) >= MAX_ENTRIES:
            entries.pop(next(iter(entries)))
        entries[key] = (monotonic() + TTL, value)

def invalidate(service_id):
    with lock:
        generations[service_id] = generations.get(service_id, 0) + 1
        for key in list(entries):
            if key[0] == service_id:
                del entries[key]

def clear():
    with lock:
        entries.clear()
        # Preserve monotonicity for in-flight reads.
        for service_id in generations:
            generations[service_id] += 1

def inspect():
    with lock:
        return [{"key": f"schedule:service={k[0]}:specialist={k[1]}:start={k[2]}:end={k[3]}:page={k[4]}:size={k[5]}",
                 "ttl_seconds": round(exp - monotonic(), 1), "value": value}
                for k, (exp, value) in entries.items() if exp > monotonic()]

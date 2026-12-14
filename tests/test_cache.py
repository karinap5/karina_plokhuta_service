from concurrent.futures import ThreadPoolExecutor
import pytest
from app import cache

@pytest.mark.skipif(not cache.enabled, reason="only for optimized version")
def test_cache_invalidation_and_keys(client, auth):
    p = {"service_id":1, "specialist_id":1, "start":"2026-10-01T00:00:00Z",
         "end":"2027-02-04T00:00:00Z", "size":100}
    def read(params=p):
        response = client.get("/api/slots", params=params, auth=auth)
        assert response.status_code == 200
        return response
    first, second = read(), read()
    assert first.json() == second.json()
    assert int(first.headers["x-query-count"]) > int(second.headers["x-query-count"])
    other = read({**p, "start":"2026-10-02T00:00:00Z"})
    assert other.json() != first.json()
    assert len(cache.inspect()) == 2
    slot = first.json()["items"][0]["id"]
    def book(_):
        return client.post("/api/appointments",json={"slot_id":slot,"service_id":1},auth=auth)
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(book, range(2)))
    assert sorted(r.status_code for r in responses) == [201,409]
    appointment = next(r.json() for r in responses if r.status_code==201)
    assert slot not in {x["id"] for x in read().json()["items"]}
    assert client.post(f"/api/appointments/{appointment['id']}/cancel", auth=auth).status_code == 200
    assert read().json() == first.json()

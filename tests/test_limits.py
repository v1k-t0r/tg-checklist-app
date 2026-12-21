from datetime import datetime

import pytest

from api import create_app
from limits import QUOTA_TZ, Limited, Limiter
from test_app import LIST, TOKEN, MemoryStore, sign

# 23:59:00 Pacific, one minute before the daily reset
BEFORE_MIDNIGHT = datetime(2026, 12, 1, 23, 59, tzinfo=QUOTA_TZ).timestamp()


class Clock:
    def __init__(self, now=BEFORE_MIDNIGHT - 3600):  # 22:59 Pacific
        self.now = now

    def __call__(self):
        return self.now


def make(clock=None, **limits):
    limits = {"reads_per_minute": 5, "writes_per_minute": 3, "new_lists_per_day": 2,
              "daily_writes": 100} | limits
    return Limiter(clock=clock or Clock(), **limits)


# --- Limiter ---

def test_per_minute_and_per_user():
    clock = Clock(BEFORE_MIDNIGHT - 600)  # on a minute boundary
    lim = make(clock)
    for _ in range(3):
        lim.check_request(1, "write")
    with pytest.raises(Limited) as e:
        lim.check_request(1, "write")
    assert e.value.retry_after == 60
    lim.check_request(2, "write")  # another user
    lim.check_request(1, "read")   # reads counted separately
    clock.now += 60
    lim.check_request(1, "write")


def test_daily_writes_reset_at_midnight_pacific():
    clock = Clock(BEFORE_MIDNIGHT - 600)  # 23:49
    lim = make(clock, daily_writes=4)
    lim.reserve_writes(2)
    lim.reserve_writes(2)
    with pytest.raises(Limited) as e:
        lim.reserve_writes(2)
    assert e.value.retry_after == 660
    clock.now = BEFORE_MIDNIGHT + 61  # 00:00:01 Pacific
    lim.reserve_writes(4)


def test_new_lists_per_day():
    clock = Clock()
    lim = make(clock)
    for user in (1, 1):
        assert lim.may_create_list(user)
        lim.list_created(user)
    assert not lim.may_create_list(1)
    assert lim.may_create_list(2)
    clock.now = BEFORE_MIDNIGHT + 61
    assert lim.may_create_list(1)


def test_old_minutes_are_dropped():
    clock = Clock()
    lim = make(clock)
    for user in range(10001):
        lim.check_request(user, "read")
    clock.now += 60
    lim.check_request(0, "read")
    assert len(lim._minutes) == 1


# --- API ---

@pytest.fixture
def setup():
    clock = Clock()
    store = MemoryStore()
    lim = make(clock)
    return create_app(store, TOKEN, limiter=lim).test_client(), clock


def headers(user_id=42):
    return {"Authorization": "tma " + sign(user=f'{{"id":{user_id}}}')}


def other_list(n):
    return f"{n:032x}"


def test_api_rate_limit(setup):
    client, clock = setup
    post = lambda: client.post(f"/lists/{LIST}/items", json={"text": "x"}, headers=headers())
    assert [post().status_code for _ in range(4)] == [201, 201, 201, 429]
    r = post()
    assert r.headers["Retry-After"] and "Too many requests" in r.json["error"]
    assert r.json["reason"] == "requests"
    assert client.get(f"/lists/{LIST}", headers=headers()).status_code == 200
    assert client.post(f"/lists/{LIST}/items", json={"text": "x"},
                       headers=headers(7)).status_code == 201


def test_api_new_lists(setup):
    client, clock = setup
    post = lambda list_id: client.post(f"/lists/{list_id}/items", json={"text": "x"},
                                       headers=headers()).status_code
    assert post(other_list(1)) == post(other_list(2)) == 201
    clock.now += 60
    r = client.post(f"/lists/{other_list(3)}/items", json={"text": "x"}, headers=headers())
    assert r.status_code == 429 and "new lists" in r.json["error"]
    assert r.json["reason"] == "new_lists"
    assert post(other_list(1)) == 201  # existing lists still work
    clock.now += 60
    rename = lambda list_id: client.patch(f"/lists/{list_id}", json={"name": "n"},
                                          headers=headers())
    assert rename(other_list(1)).status_code == 200
    r = rename(other_list(3))
    assert r.status_code == 429 and "new lists" in r.json["error"]


def test_api_daily_writes(setup):
    client, clock = setup
    statuses = []
    for i in range(52):
        if i % 3 == 0:
            clock.now += 60
        r = client.post(f"/lists/{LIST}/items", json={"text": "x"}, headers=headers(1000 + i))
        statuses.append(r.status_code)
    assert statuses == [201] * 50 + [429] * 2  # 100 writes / 2 per change
    assert "paused until tomorrow" in r.json["error"] and r.json["reason"] == "paused"
    item = client.get(f"/lists/{LIST}", headers=headers()).json["items"][0]
    assert client.delete(f"/items/{item['id']}", headers=headers()).status_code == 429
    clock.now = BEFORE_MIDNIGHT + 61
    assert client.delete(f"/items/{item['id']}", headers=headers()).status_code == 204

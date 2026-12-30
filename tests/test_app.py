import hashlib
import hmac
import json
import time
from unittest.mock import patch
from urllib.parse import urlencode

import pytest

import api
import store as store_module
from api import create_app
from auth import AuthError, validate_init_data
from limits import Limiter

TOKEN = "123456:test-token"
LIST = "ab" * 16


def sign(token=TOKEN, **fields):
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": 42}),
              "query_id": "AA+b c", "signature": "x"} | fields
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class MemoryStore:
    def __init__(self):
        self.versions, self.names, self.changes, self.items, self.orders = {}, {}, {}, {}, {}
        self.deleted = set()

    def list_version(self, list_id):
        return self.versions.get(list_id, 0)

    def list_info(self, list_id):
        by = self.changes.get(list_id, {})
        return {"version": self.list_version(list_id), "name": self.names.get(list_id, ""),
                "deleted": list_id in self.deleted, "order": self.orders.get(list_id, []),
                "item_count": len(self.list_items(list_id)),
                "updated_by": by.get("updated_by"), "updated_by_name": by.get("updated_by_name", "")}

    def copy_list(self, list_id, to_id, name, change, new_id):
        if list_id not in self.versions:
            raise store_module.NotFound
        if list_id in self.deleted:
            raise store_module.Gone
        if to_id in self.versions:
            raise store_module.Exists
        copies = [{"id": new_id(), "list_id": to_id, "text": i["text"], "done": False}
                  | ({"header": True} if i.get("header") else {}) | change
                  for i in self.list_items(list_id, self.orders.get(list_id, []))]
        for item in copies:
            self.items[item["id"]] = item
        self.orders[to_id] = [i["id"] for i in copies]
        if name:
            self.names[to_id] = name
        self._bump(to_id, change)
        return len(copies)

    def rename_list(self, list_id, name, change):
        if list_id in self.deleted:
            raise store_module.Gone
        created = self.list_version(list_id) == 0
        self.names[list_id] = name
        self._bump(list_id, change)
        return created

    def list_items(self, list_id, order=()):
        return store_module.sort_items((i for i in self.items.values() if i["list_id"] == list_id),
                                       order)

    def move_items(self, list_id, ids, before, change):
        if list_id not in self.versions:
            raise store_module.NotFound
        if list_id in self.deleted:
            raise store_module.Gone
        order = [i["id"] for i in self.list_items(list_id, self.orders.get(list_id, []))]
        moving = [i for i in ids if i in order]
        if not moving:
            return
        rest = [i for i in order if i not in moving]
        at = rest.index(before) if before in rest else len(rest)
        self.orders[list_id] = rest[:at] + moving + rest[at:]
        self._bump(list_id, change)

    def _bump(self, list_id, change):
        self.versions[list_id] = self.list_version(list_id) + 1
        self.changes[list_id] = change

    def add_item(self, item, after=None):
        return self.add_items([item], after)

    def add_items(self, items, after=None):
        list_id = items[0]["list_id"]
        if list_id in self.deleted:
            raise store_module.Gone
        if len(self.list_items(list_id)) + len(items) > store_module.MAX_ITEMS:
            raise store_module.ListFull
        created = self.list_version(list_id) == 0
        order = [i["id"] for i in self.list_items(list_id, self.orders.get(list_id, []))]
        for item in items:
            self.items[item["id"]] = item
        self.orders[list_id] = store_module.insert_after(order, after, *(i["id"] for i in items))
        self._bump(list_id, items[-1])
        return created

    def patch_item(self, item_id, changes):
        if item_id not in self.items:
            raise store_module.NotFound
        self.items[item_id] = self.items[item_id] | changes
        self._bump(self.items[item_id]["list_id"], changes)
        return self.items[item_id]

    def add_bill(self, item_id, bill, change):
        key = "url" if "url" in bill else "id"

        def add(bills):
            if any(b.get(key) == bill[key] for b in bills):
                return bills
            if len(bills) >= store_module.MAX_BILLS:
                raise store_module.BillsFull
            return bills + [bill]

        return self._change_bills(item_id, add, change)

    def remove_bill(self, item_id, key, value, change):
        return self._change_bills(item_id, lambda bills: [b for b in bills if b.get(key) != value],
                                  change)

    def _change_bills(self, item_id, update, change):
        item = self.items.get(item_id)
        if item is None:
            raise store_module.NotFound
        if not item.get("header"):
            raise store_module.NotSection
        return self.patch_item(item_id, {"bills": update(item.get("bills", []))} | change)

    def delete_list(self, list_id, change):
        if list_id not in self.versions:
            raise store_module.NotFound
        if list_id in self.deleted:
            return
        for item in self.list_items(list_id):
            del self.items[item["id"]]
        self.deleted.add(list_id)
        self.orders.pop(list_id, None)
        self._bump(list_id, change)

    def expire_inactive(self, now, limit=100):
        old = [i for i, by in self.changes.items() if i not in self.deleted
               and by["updated_at"] < now - store_module.INACTIVE_AFTER][:limit]
        for list_id in old:
            self.delete_list(list_id, {"updated_by": 0, "updated_by_name": "", "updated_at": now})
        return len(old)

    def delete_items(self, list_id, ids, change):
        gone = [i for i in ids if self.items.get(i, {}).get("list_id") == list_id]
        for item_id in gone:
            del self.items[item_id]
            self.orders[list_id].remove(item_id)
        if gone:
            self._bump(list_id, change)
        return len(gone)

    def delete_item(self, item_id, change):
        if item_id not in self.items:
            raise store_module.NotFound
        list_id = self.items.pop(item_id)["list_id"]
        self.orders[list_id].remove(item_id)
        self._bump(list_id, change)


@pytest.fixture
def client():
    return create_app(MemoryStore(), TOKEN).test_client()


@pytest.fixture
def auth():
    return {"Authorization": "tma " + sign()}


# --- auth ---

def check(init_data, now=None):
    return validate_init_data(init_data, TOKEN, 3600, now or time.time())


def test_valid():
    assert check(sign()) == (42, "", "en")


@pytest.mark.parametrize("user,name", [
    ({"id": 1, "username": "ann", "first_name": "Ann"}, "@ann"),
    ({"id": 1, "username": "", "first_name": " Ann \n Lee "}, "Ann Lee"),
    ({"id": 1, "first_name": "x" * 100}, "x" * 64),
    ({"id": 1, "username": 5, "first_name": None}, ""),
])
def test_user_name(user, name):
    assert check(sign(user=json.dumps(user))) == (1, name, "en")


@pytest.mark.parametrize("code,lang", [
    ("ru", "ru"), ("RU-ru", "ru"), ("en", "en"), ("uk", "en"), ("rus", "en"), (None, "en"), (5, "en"),
])
def test_user_language(code, lang):
    assert check(sign(user=json.dumps({"id": 1, "language_code": code}))).lang == lang


@pytest.mark.parametrize("bad", [
    "", "garbage", "hash=", "a=1&hash=é",
    sign(token="999:other"),
    sign() + "&extra=1",
    sign() + "&auth_date=1",
    sign().replace("42", "43"),
    sign(user=""), sign(user="[]"), sign(user='{"id":"42"}'), sign(user='{"id":true}'),
    sign(auth_date="x"),
])
def test_invalid(bad):
    with pytest.raises(AuthError):
        check(bad)


@pytest.mark.parametrize("offset", [-3700, 400])
def test_stale_or_future(offset):
    with pytest.raises(AuthError, match="stale"):
        check(sign(auth_date=str(int(time.time()) + offset)))


# --- API ---

@pytest.mark.parametrize("method,path", [
    ("get", f"/lists/{LIST}"), ("patch", f"/lists/{LIST}"), ("post", f"/lists/{LIST}/items"),
    ("delete", f"/lists/{LIST}"),
    ("patch", "/items/" + "0" * 28), ("delete", "/items/" + "0" * 28),
])
def test_auth_required(client, method, path):
    assert getattr(client, method)(path).status_code == 401
    r = getattr(client, method)(path, headers={"Authorization": "tma a=b&hash=00"})
    assert r.status_code == 401


def test_crud(client, auth):
    url = f"/lists/{LIST}"
    assert client.get(url, headers=auth).json == {"id": LIST, "name": "", "version": 0,
                                                  "deleted": False,
                                                  "updated_by": None, "updated_by_name": "",
                                                  "items": []}

    r = client.post(url + "/items", json={"text": "  milk "}, headers=auth)
    assert r.status_code == 201
    item = r.json
    assert (item["text"], item["done"], item["updated_by"]) == ("milk", False, 42)
    time.sleep(0.002)
    client.post(url + "/items", json={"text": "eggs"}, headers=auth)

    got = client.get(url, headers=auth).json
    assert [i["text"] for i in got["items"]] == ["milk", "eggs"]
    assert client.get(f"{url}?since={got['version']}", headers=auth).status_code == 204

    r = client.patch(f"/items/{item['id']}", json={"done": True}, headers=auth)
    assert r.json["done"] is True
    assert client.get(f"{url}?since={got['version']}", headers=auth).status_code == 200

    ann = {"Authorization": "tma " + sign(user='{"id":7,"username":"ann"}')}
    assert client.delete(f"/items/{item['id']}", headers=ann).status_code == 204
    got = client.get(url, headers=auth).json
    assert (got["updated_by"], got["updated_by_name"]) == (7, "@ann")
    assert client.delete(f"/items/{item['id']}", headers=auth).status_code == 404
    assert [i["text"] for i in client.get(url, headers=auth).json["items"]] == ["eggs"]

    version = client.get(url, headers=auth).json["version"]
    r = client.patch(url, json={"name": "  Weekend \n trip "}, headers=auth)
    assert r.json == {"id": LIST, "name": "Weekend trip"}
    got = client.get(f"{url}?since={version}", headers=auth).json
    assert (got["name"], [i["text"] for i in got["items"]]) == ("Weekend trip", ["eggs"])
    assert client.patch(url, json={"name": " "}, headers=auth).status_code == 400
    assert client.get(url, headers=auth).json["name"] == "Weekend trip"


def test_copy_list(client, auth):
    url, to = f"/lists/{LIST}", "/lists/" + "cd" * 16
    assert client.post(url + "/copy", json={"to": "cd" * 16}, headers=auth).status_code == 404
    client.patch(url, json={"name": "Trip"}, headers=auth)
    client.post(url + "/items", json={"text": "Food", "header": True}, headers=auth)
    milk = client.post(url + "/items", json={"text": "milk"}, headers=auth).json
    client.post(url + "/items", json={"text": "eggs"}, headers=auth)
    client.patch(f"/items/{milk['id']}", json={"done": True}, headers=auth)
    for body in ({}, {"to": "x"}, {"to": LIST}):
        assert client.post(url + "/copy", json=body, headers=auth).status_code == 400

    r = client.post(url + "/copy", json={"to": "cd" * 16}, headers=auth)
    assert (r.status_code, r.json) == (201, {"id": "cd" * 16, "name": "Trip (copy)"})
    got = client.get(to, headers=auth).json
    assert got["name"] == "Trip (copy)"
    assert [(i["text"], i["done"], i.get("header", False)) for i in got["items"]] == [
        ("Food", False, True), ("milk", False, False), ("eggs", False, False)]
    orig = client.get(url, headers=auth).json["items"]
    assert not {i["id"] for i in orig} & {i["id"] for i in got["items"]}
    assert orig[1]["done"]  # the original keeps its ticks
    r = client.post(url + "/copy", json={"to": "cd" * 16}, headers=auth)
    assert (r.status_code, r.json["error"]) == (409, "list already exists")

    client.delete(url, headers=auth)
    assert client.post(url + "/copy", json={"to": "ef" * 16}, headers=auth).status_code == 410


def test_copy_name():
    assert api.copy_name("") == ""
    assert api.copy_name("Trip") == "Trip (copy)"
    assert api.copy_name("x" * 100) == "x" * 93 + " (copy)"
    assert api.copy_name("Поход", "ru") == "Поход (копия)"
    assert api.copy_name("x" * 100, "ru") == "x" * 92 + " (копия)"


def test_copy_counts_as_new_list(auth):
    app = create_app(MemoryStore(), TOKEN, limiter=Limiter(new_lists_per_day=1))
    client = app.test_client()
    client.post(f"/lists/{LIST}/items", json={"text": "a"}, headers=auth)
    r = client.post(f"/lists/{LIST}/copy", json={"to": "cd" * 16}, headers=auth)
    assert r.status_code == 429


def test_expire_lists(client, auth):
    url = f"/lists/{LIST}"
    client.post(url + "/items", json={"text": "a"}, headers=auth)
    assert client.get("/cron/expire-lists").status_code == 403
    cron = {"X-Appengine-Cron": "true"}
    assert client.get("/cron/expire-lists", headers=cron).json == {"deleted": 0}
    year_on = api.utcnow() + store_module.INACTIVE_AFTER
    with patch.object(api, "utcnow", return_value=year_on):
        assert client.get("/cron/expire-lists", headers=cron).json == {"deleted": 1}
        assert client.get("/cron/expire-lists", headers=cron).json == {"deleted": 0}
    got = client.get(url, headers=auth).json
    assert (got["deleted"], got["items"], got["updated_by_name"]) == (True, [], "")


def test_delete_list(client, auth):
    url = f"/lists/{LIST}"
    assert client.delete(url, headers=auth).status_code == 404  # never used
    for text in ("a", "b"):
        client.post(url + "/items", json={"text": text}, headers=auth)
    other = "/lists/" + "cd" * 16
    client.post(other + "/items", json={"text": "other"}, headers=auth)
    client.patch(url, json={"name": "Trip"}, headers=auth)

    ann = {"Authorization": "tma " + sign(user='{"id":7,"username":"ann"}')}
    assert client.delete(url, headers=ann).status_code == 204
    got = client.get(url, headers=auth).json
    assert (got["deleted"], got["name"], got["items"], got["updated_by_name"]) == (True, "Trip", [], "@ann")
    assert client.delete(url, headers=auth).status_code == 204  # already deleted
    for r in (client.post(url + "/items", json={"text": "x"}, headers=auth),
              client.patch(url, json={"name": "x"}, headers=auth)):
        assert r.status_code == 410
    assert [i["text"] for i in client.get(other, headers=auth).json["items"]] == ["other"]


def test_rename_new_list(client, auth):
    url = "/lists/" + "cd" * 16
    assert client.patch(url, json={"name": "Trip"}, headers=auth).status_code == 200
    got = client.get(url, headers=auth).json
    assert (got["name"], got["version"], got["updated_by"], got["items"]) == ("Trip", 1, 42, [])


def test_validation(client, auth):
    post = lambda body: client.post(f"/lists/{LIST}/items", json=body, headers=auth).status_code
    assert post({"text": " "}) == post({"text": "x" * 501}) == post({"text": 5}) == 400
    assert post([]) == 400
    assert post({"text": "x" * 9000}) in (400, 413)
    assert client.get("/lists/nope", headers=auth).status_code == 404
    path = "/items/" + "0" * 28
    for body in ({}, {"done": "yes"}, {"list_id": "x"}):
        assert client.patch(path, json=body, headers=auth).status_code == 400
    for body in ({}, {"name": 5}, {"name": ""}, {"name": " \n "}, {"name": "x" * 101}, []):
        assert client.patch(f"/lists/{LIST}", json=body, headers=auth).status_code == 400


def test_move(client, auth):
    url = f"/lists/{LIST}"
    ids = []
    for text in "abcd":
        ids.append(client.post(url + "/items", json={"text": text}, headers=auth).json["id"])
        time.sleep(0.002)
    texts = lambda: "".join(i["text"] for i in client.get(url, headers=auth).json["items"])
    move = lambda moving, before, list_url=url: client.post(
        list_url + "/move", json={"ids": [ids[i] for i in moving], "before": before},
        headers=auth).status_code

    version = client.get(url, headers=auth).json["version"]
    assert move([3], ids[0]) == 204  # d first
    assert texts() == "dabc"
    assert client.get(f"{url}?since={version}", headers=auth).status_code == 200
    assert move([0], None) == 204  # a last
    assert texts() == "dbca"
    assert move([3, 1], ids[2]) == 204  # a group, in the given order
    assert texts() == "dbca"
    assert move([1, 2], None) == 204
    assert texts() == "dabc"
    client.delete(f"/items/{ids[1]}", headers=auth)
    assert move([1, 3], ids[0]) == 204  # deleted ids are ignored
    assert texts() == "dac"
    assert move([2], ids[1]) == 204  # before a deleted item: last
    e = client.post(url + "/items", json={"text": "e"}, headers=auth).json
    assert texts() == "dace"  # new items go last
    assert move([0], e["id"]) == 204
    assert texts() == "dcae"

    for moving, before in (([0], ids[0]), ([], None), ([0, 0], None), ([0], 5), ([0], "x")):
        assert move(moving, before) == 400
    for bad in ("x", ["0" * 27], [5], ["0" * 28] * 201):
        assert client.post(url + "/move", json={"ids": bad, "before": None},
                           headers=auth).status_code in (400, 413)
    assert move([0], None, "/lists/" + "cd" * 16) == 404  # no such list
    client.delete(url, headers=auth)
    assert move([0], None) == 410


def test_header(client, auth):
    url = f"/lists/{LIST}"
    r = client.post(url + "/items", json={"text": " Dairy ", "header": True}, headers=auth)
    assert r.status_code == 201
    assert (r.json["text"], r.json["header"], r.json["done"]) == ("Dairy", True, False)
    assert "header" not in client.post(url + "/items", json={"text": "milk", "header": False},
                                       headers=auth).json
    patched = client.patch(f"/items/{r.json['id']}", json={"text": "Fridge"}, headers=auth).json
    assert (patched["text"], patched["header"]) == ("Fridge", True)
    got = client.get(url, headers=auth).json["items"]
    assert [(i["text"], i.get("header", False)) for i in got] == [("Fridge", True), ("milk", False)]
    for header in ("yes", 1, None):
        assert client.post(url + "/items", json={"text": "x", "header": header},
                           headers=auth).status_code == 400


def test_add_after(client, auth):
    url = f"/lists/{LIST}"
    food = client.post(url + "/items", json={"text": "Food", "header": True}, headers=auth).json
    client.post(url + "/items", json={"text": "milk"}, headers=auth)
    for text in ("eggs", "bread"):
        r = client.post(url + "/items", json={"text": text, "after": food["id"]}, headers=auth)
        assert r.status_code == 201
    # after an item no longer in the list: last
    client.post(url + "/items", json={"text": "tea", "after": "0" * 28}, headers=auth)
    got = client.get(url, headers=auth).json["items"]
    assert [i["text"] for i in got] == ["Food", "bread", "eggs", "milk", "tea"]
    for after in (1, "nope", True):
        assert client.post(url + "/items", json={"text": "x", "after": after},
                           headers=auth).status_code == 400


def test_delete_items(client, auth):
    url = f"/lists/{LIST}"
    ids = [client.post(url + "/items", json={"text": t, "header": t.isupper()}, headers=auth).json["id"]
           for t in ("a", "S", "s1", "s2", "T", "t1")]
    other = client.post("/lists/" + "cd" * 16 + "/items", json={"text": "o"}, headers=auth).json["id"]
    texts = lambda: [i["text"] for i in client.get(url, headers=auth).json["items"]]
    delete = lambda body: client.post(url + "/items/delete", json=body, headers=auth).status_code
    version = client.get(url, headers=auth).json["version"]
    assert delete({"ids": ids[1:4]}) == 204  # section S and its items
    assert texts() == ["a", "T", "t1"]
    assert client.get(url, headers=auth).json["version"] == version + 1  # one change
    assert delete({"ids": [ids[1], other]}) == 204  # gone, or in another list: ignored
    assert client.get(url, headers=auth).json["version"] == version + 1
    assert texts() == ["a", "T", "t1"]
    for bad in ({}, {"ids": []}, {"ids": [ids[0], ids[0]]}, {"ids": ["x"]}, {"ids": ids[0]}):
        assert delete(bad) == 400


def test_list_full(client, auth, monkeypatch):
    monkeypatch.setattr(store_module, "MAX_ITEMS", 1)
    post = lambda: client.post(f"/lists/{LIST}/items", json={"text": "x"}, headers=auth)
    assert (post().status_code, post().status_code) == (201, 409)


def add_hand(client, auth, section, body):
    return client.post(f"/items/{section}/bills", json=body, headers=auth)


BILL = "https://mapr.tax.gov.me/ic/#/verify?iic=0E68&tin=02739500&crtd=2026-12-12T16:43:28%2001:00&prc="


def test_bills(auth, monkeypatch):
    client = create_app(MemoryStore(), TOKEN, limiter=Limiter(writes_per_minute=100)).test_client()
    url = f"/lists/{LIST}"
    section = client.post(url + "/items", json={"text": "Food", "header": True}, headers=auth).json["id"]
    item = client.post(url + "/items", json={"text": "milk"}, headers=auth).json["id"]
    add = lambda link, i=section: client.post(f"/items/{i}/bills", json={"url": link}, headers=auth)
    r = add(BILL + "13.02")
    assert r.status_code == 201 and r.json["bills"] == [{"url": BILL + "13.02", "amount": 1302}]
    assert add(BILL + "13.02").json["bills"] == r.json["bills"]  # the same bill again: kept once
    assert add(BILL + "7.5").json["bills"][1]["amount"] == 750
    assert add("https://mapr.tax.gov.me/ic/?prc=1").json["bills"][2]["amount"] == 100
    got = client.get(url, headers=auth).json["items"][0]["bills"]
    assert [b["amount"] for b in got] == [1302, 750, 100]
    for bad in (None, 5, BILL, BILL + "1.234", BILL + "-1", BILL + "1e3",
                BILL.replace("https", "http") + "1", BILL.replace("tax.gov.me", "tax.gov.me.evil.com") + "1",
                "https://evil.com/#mapr.tax.gov.me?prc=1", BILL.replace("mapr", "x@mapr") + "1",
                BILL + "1&x=" + "a" * 1000):
        assert add(bad).status_code == 400, bad
    assert add(BILL + "1", item).status_code == 400  # not a section
    assert add(BILL + "1", "0" * 28).status_code == 404
    remove = lambda body: client.post(f"/items/{section}/bills/delete", json=body, headers=auth)
    assert [b["amount"] for b in remove({"url": BILL + "7.5"}).json["bills"]] == [1302, 100]
    # Amounts entered by hand: a client-made id, and cents.
    hand = {"id": "ab" * 8, "amount": 1250}
    assert add_hand(client, auth, section, hand).json["bills"][-1] == hand
    assert len(add_hand(client, auth, section, hand).json["bills"]) == 3  # kept once
    for bad in ({"id": "ab" * 8}, {"amount": 5}, {"id": "x", "amount": 5}, {"id": "cd" * 8, "amount": 0},
                {"id": "cd" * 8, "amount": 10**9 + 1}, {"id": "cd" * 8, "amount": 1.5},
                {"id": "cd" * 8, "amount": True}, {"id": "cd" * 8, "amount": 5, "url": BILL + "1"}):
        assert add_hand(client, auth, section, bad).status_code == 400, bad
    assert [b["amount"] for b in remove({"id": hand["id"]}).json["bills"]] == [1302, 100]
    for bad in ({}, {"url": 5}, {"id": 5}, {"url": BILL, "id": "ab" * 8}):
        assert remove(bad).status_code == 400, bad
    monkeypatch.setattr(store_module, "MAX_BILLS", 2)
    assert add(BILL + "9").status_code == 409
    # Copies start without bills.
    copy = client.post(url + "/copy", json={"to": "cd" * 16}, headers=auth)
    assert "bills" not in client.get("/lists/" + "cd" * 16, headers=auth).json["items"][0]
    assert copy.status_code == 201


def test_bill_section(client, auth):
    url = f"/lists/{LIST}"
    add = lambda body: client.post(url + "/bills", json=body, headers=auth)
    link = BILL + "13.02"
    r = add({"url": link, "text": "  Hard diskont "})
    assert r.status_code == 201
    assert (r.json["text"], r.json["header"], r.json["bills"]) == ("Hard diskont", True,
                                                                   [{"url": link, "amount": 1302}])
    assert add({"url": BILL + "5"}).json["text"] == "Bill 12.12.2026"  # not named
    assert add({"url": BILL + "5", "text": " "}).json["text"] == "Bill 12.12.2026"
    assert add({"url": BILL.replace("crtd=", "x=") + "5"}).json["text"] == "Bill"
    got = client.get(url, headers=auth).json["items"]
    assert [(i["text"], i["bills"][0]["amount"]) for i in got] == [
        ("Hard diskont", 1302), ("Bill 12.12.2026", 500), ("Bill 12.12.2026", 500), ("Bill", 500)]
    for bad in ({"url": None}, {"url": BILL}, {"url": "https://evil.com/?prc=1"},
                {"url": link, "text": 5}, {"url": link, "text": "x" * 501}):
        assert add(bad).status_code == 400, bad
    client.delete(url, headers=auth)
    assert add({"url": link}).status_code == 410


def test_dictated_section(client, auth, monkeypatch):
    url = f"/lists/{LIST}"
    add = lambda body: client.post(url + "/sections", json=body, headers=auth)
    client.post(url + "/items", json={"text": "tea"}, headers=auth)
    r = add({"text": " Market ", "items": ["milk", " eggs "]})
    assert r.status_code == 201
    assert [(i["text"], i.get("header", False)) for i in r.json] == [
        ("Market", True), ("milk", False), ("eggs", False)]
    assert add({"text": "Empty"}).status_code == 201  # a section with no items yet
    got = client.get(url, headers=auth).json["items"]
    assert [i["text"] for i in got] == ["tea", "Market", "milk", "eggs", "Empty"]
    for bad in ({}, {"text": " "}, {"text": "x", "items": "milk"}, {"text": "x", "items": ["milk", ""]},
                {"text": "x", "items": [5]}, {"text": "x", "items": ["y"] * store_module.MAX_ITEMS}):
        assert add(bad).status_code == 400, bad
    monkeypatch.setattr(store_module, "MAX_ITEMS", 7)
    assert add({"text": "Home", "items": ["a", "b"]}).status_code == 409  # all or nothing
    assert len(client.get(url, headers=auth).json["items"]) == 5
    client.delete(url, headers=auth)
    assert add({"text": "Late"}).status_code == 410


# --- share messages ---

class FakeBot:
    def __init__(self, error=None):
        self.calls, self.error = [], error

    def prepare(self, user_id, list_id, name, items, lang):
        if self.error:
            raise self.error
        self.calls.append((user_id, list_id, name, [i["text"] for i in items], lang))
        return "prepared-1"


def test_share(auth):
    bot = FakeBot()
    client = create_app(MemoryStore(), TOKEN, bot=bot).test_client()
    url = f"/lists/{LIST}"
    client.post(url + "/items", json={"text": "milk"}, headers=auth)
    client.patch(url, json={"name": "Shop"}, headers=auth)
    r = client.post(url + "/share", headers=auth)
    assert (r.status_code, r.json) == (200, {"id": "prepared-1"})
    assert bot.calls == [(42, LIST, "Shop", ["milk"], "en")]
    ru = {"Authorization": "tma " + sign(user=json.dumps({"id": 42, "language_code": "ru"}))}
    client.post(url + "/share", headers=ru)
    assert bot.calls[-1][-1] == "ru"
    assert client.post(url + "/share").status_code == 401
    client.delete(url, headers=auth)
    assert client.post(url + "/share", headers=auth).status_code == 410


def test_share_not_set_up(client, auth):
    assert client.post(f"/lists/{LIST}/share", headers=auth).status_code == 501


def test_share_telegram_down(auth):
    from bot import BotError
    client = create_app(MemoryStore(), TOKEN, bot=FakeBot(BotError(0, "timed out"))).test_client()
    assert client.post(f"/lists/{LIST}/share", headers=auth).status_code == 502

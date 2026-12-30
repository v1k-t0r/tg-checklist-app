"""Runs against the Firestore emulator; skipped unless FIRESTORE_EMULATOR_HOST is set."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, UTC

import pytest
from google.cloud import firestore

import store as store_module
from api import create_app
from store import (DELETED_TTL, INACTIVE_AFTER, BillsFull, Exists, FirestoreStore, Gone, ListFull,
                   NotFound, NotSection)
from test_app import TOKEN, sign, test_crud  # noqa: F401 (runs it against Firestore too)

pytestmark = pytest.mark.skipif(
    not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="needs the Firestore emulator"
)

NOW = datetime(2026, 1, 2, 3, 4, 5, 678901, tzinfo=UTC)
BY = {"updated_by": 42, "updated_by_name": "@ann", "updated_at": NOW}


@pytest.fixture
def store():
    # A fresh project is a fresh database on the emulator.
    return FirestoreStore(firestore.Client(project="test-" + secrets.token_hex(6)))


# Overrides for the imported test_crud.
@pytest.fixture
def client(store):
    return create_app(store, TOKEN).test_client()


@pytest.fixture
def auth():
    return {"Authorization": "tma " + sign()}


def new_item(list_id="L", item_id=None, text="milk"):
    return {"id": item_id or secrets.token_hex(14), "list_id": list_id, "text": text,
            "done": False} | BY


def meta(store, list_id="L"):
    return store.db.collection("lists").document(list_id).get().to_dict()


def test_missing_list(store):
    assert store.list_version("L") == 0
    assert store.list_items("L") == []


def test_add_creates_list_and_round_trips(store):
    item = new_item(item_id="a")
    assert store.add_item(item) is True
    assert store.add_item(new_item(item_id="b", text="eggs")) is False
    assert store.list_items("L")[0] == item
    assert meta(store) == {"id": "L", "version": 2, "item_count": 2, "order": ["a", "b"]} | BY


def test_rename(store):
    assert store.list_info("L") == {"version": 0, "name": "", "deleted": False, "order": [],
                                    "item_count": 0, "updated_by": None, "updated_by_name": ""}
    assert store.rename_list("L", "Trip", BY) is True
    assert meta(store) == {"id": "L", "name": "Trip", "version": 1, "item_count": 0} | BY
    assert store.add_item(new_item(item_id="a")) is False
    bob = {"updated_by": 7, "updated_by_name": "Bob", "updated_at": NOW}
    assert store.rename_list("L", "Trip 2", bob) is False
    assert store.list_info("L") == {"version": 3, "name": "Trip 2", "deleted": False, "order": ["a"],
                                    "item_count": 1, "updated_by": 7, "updated_by_name": "Bob"}


def test_order_and_isolation(store):
    for item_id in ("c", "a", "b"):
        store.add_item(new_item(item_id=item_id))
    store.add_item(new_item(list_id="other", item_id="z"))
    assert [i["id"] for i in store.list_items("L")] == ["a", "b", "c"]
    assert store.list_version("L") == 3
    assert store.list_version("other") == 1


def test_move(store):
    for item_id in "abc":
        store.add_item(new_item(item_id=item_id))
    store.add_item(new_item(list_id="other", item_id="z"))
    ids = lambda: [i["id"] for i in store.list_items("L", store.list_info("L")["order"])]
    bob = BY | {"updated_by": 7, "updated_by_name": "Bob"}
    store.move_items("L", ["c"], "a", bob)
    assert ids() == ["c", "a", "b"]
    assert meta(store) == {"id": "L", "version": 4, "item_count": 3, "order": ["c", "a", "b"]} | bob
    store.rename_list("L", "Trip", BY)
    assert ids() == ["c", "a", "b"]  # renaming keeps the order
    store.add_item(new_item(item_id="d"))
    store.delete_item("a", BY)
    assert ids() == ["c", "b", "d"]
    assert meta(store)["order"] == ["c", "b", "d"]
    store.move_items("L", ["b"], None, BY)
    store.move_items("L", ["c"], "gone", BY)
    assert ids() == ["d", "b", "c"]
    store.move_items("L", ["b", "d"], "c", BY)  # a group
    assert ids() == ["b", "d", "c"]
    version = meta(store)["version"]
    store.move_items("L", ["a"], None, BY)  # deleted: nothing to move
    assert meta(store)["version"] == version
    with pytest.raises(NotFound):
        store.move_items("nope", ["a"], None, BY)
    store.delete_list("L", BY)
    with pytest.raises(Gone):
        store.move_items("L", ["b"], None, BY)
    assert [i["id"] for i in store.list_items("other")] == ["z"]


def test_order_built_for_old_lists(store):
    """Lists from before order was kept: built once from their items, oldest first."""
    for item_id in "cab":
        store.add_item(new_item(item_id=item_id))
    lists = store.db.collection("lists")
    lists.document("L").update({"order": firestore.DELETE_FIELD})
    store.delete_item("b", BY)
    assert meta(store)["order"] == []  # short, so not trusted
    store.add_item(new_item(item_id="d"))
    assert meta(store)["order"] == ["a", "c", "d"]
    lists.document("L").update({"order": firestore.DELETE_FIELD})
    store.move_items("L", ["a"], None, BY)
    assert meta(store)["order"] == ["c", "d", "a"]
    assert [i["id"] for i in store.list_items("L", store.list_info("L")["order"])] == ["c", "d", "a"]


def test_add_after(store):
    for item_id in "abc":
        store.add_item(new_item(item_id=item_id))
    store.add_item(new_item(item_id="d"), after="a")
    store.add_item(new_item(item_id="e"), after="gone")
    assert [i["id"] for i in store.list_items("L", meta(store)["order"])] == list("adbce")
    assert meta(store)["order"] == list("adbce")


def test_patch(store):
    item = new_item(item_id="i")
    store.add_item(item)
    later = NOW + timedelta(seconds=1)
    by = {"updated_by": 7, "updated_by_name": "Bob", "updated_at": later}
    changes = {"done": True} | by
    assert store.patch_item("i", changes) == item | changes
    assert store.list_items("L") == [item | changes]
    assert meta(store) == {"id": "L", "version": 2, "item_count": 1, "order": ["i"]} | by


def test_bills(store, monkeypatch):
    store.add_item(new_item(item_id="h", text="Food") | {"header": True})
    store.add_item(new_item(item_id="i"))
    bob = BY | {"updated_by": 7, "updated_by_name": "Bob"}
    a, b = {"url": "https://x/a", "amount": 1302}, {"url": "https://x/b", "amount": 5}
    assert store.add_bill("h", a, bob)["bills"] == [a]
    assert store.add_bill("h", a, BY)["bills"] == [a]  # kept once
    assert store.add_bill("h", b, BY)["bills"] == [a, b]
    assert store.list_items("L")[0]["bills"] == [a, b]
    assert store.remove_bill("h", "url", a["url"], bob)["bills"] == [b]
    assert (meta(store)["version"], meta(store)["updated_by"]) == (6, 7)
    hand = {"id": "ab" * 8, "amount": 1250}
    assert store.add_bill("h", hand, BY)["bills"] == [b, hand]
    assert store.add_bill("h", hand, BY)["bills"] == [b, hand]
    assert store.remove_bill("h", "id", hand["id"], BY)["bills"] == [b]
    monkeypatch.setattr(store_module, "MAX_BILLS", 1)
    with pytest.raises(BillsFull):
        store.add_bill("h", a, BY)
    with pytest.raises(NotSection):
        store.add_bill("i", a, BY)
    with pytest.raises(NotFound):
        store.add_bill("nope", a, BY)


def test_delete(store):
    store.add_item(new_item(item_id="i"))
    store.delete_item("i", BY | {"updated_by": 7})
    assert store.list_items("L") == []
    assert (meta(store)["version"], meta(store)["item_count"], meta(store)["updated_by"]) == (2, 0, 7)


def test_delete_list(store):
    with pytest.raises(NotFound):
        store.delete_list("L", BY)
    store.rename_list("L", "Trip", BY)
    for item_id in ("a", "b"):
        store.add_item(new_item(item_id=item_id))
    store.add_item(new_item(list_id="other", item_id="z"))
    bob = BY | {"updated_by": 7, "updated_by_name": "Bob"}
    before = datetime.now(UTC)
    store.delete_list("L", bob)
    assert store.list_items("L") == []
    got = meta(store)
    assert before + DELETED_TTL <= got.pop("expire_at") <= datetime.now(UTC) + DELETED_TTL
    assert got == {"id": "L", "name": "Trip", "deleted": True, "version": 4,
                   "item_count": 0} | bob
    store.delete_list("L", BY)  # no-op
    assert meta(store)["version"] == 4
    for call in (lambda: store.add_item(new_item()), lambda: store.rename_list("L", "x", BY)):
        with pytest.raises(Gone):
            call()
    assert len(store.list_items("other")) == 1


def test_copy_list(store):
    with pytest.raises(NotFound):
        store.copy_list("L", "M", "", BY, None)
    store.rename_list("L", "Trip", BY)
    for item_id, text in (("b", "milk"), ("a", "eggs")):
        store.add_item(new_item(item_id=item_id, text=text))
    store.patch_item("b", {"done": True} | BY)
    store.add_item(new_item(item_id="h", text="Food") | {"header": True})
    store.move_items("L", ["h"], "b", BY)
    ids = iter(("x1", "x2", "x3"))
    bob = BY | {"updated_by": 7, "updated_by_name": "Bob"}
    assert store.copy_list("L", "M", "Trip (copy)", bob, lambda: next(ids)) == 3
    got = store.list_items("M", store.list_info("M")["order"])
    assert [(i["id"], i["text"], i["done"], i.get("header", False)) for i in got] == [
        ("x1", "Food", False, True), ("x2", "milk", False, False), ("x3", "eggs", False, False)]
    assert meta(store, "M") == {"id": "M", "name": "Trip (copy)", "version": 1, "item_count": 3,
                                "order": ["x1", "x2", "x3"]} | bob
    assert store.db.collection("items").document("b").get().get("done") is True  # kept
    with pytest.raises(Exists):
        store.copy_list("L", "M", "", BY, lambda: "y")
    store.delete_list("L", BY)
    with pytest.raises(Gone):
        store.copy_list("L", "N", "", BY, lambda: "y")


def test_expire_inactive(store):
    store.rename_list("L", "Old", BY)
    store.add_item(new_item(item_id="a"))
    store.add_item(new_item(list_id="new", item_id="b") | {"updated_at": NOW + timedelta(days=30)})
    store.rename_list("gone", "x", BY)
    store.delete_list("gone", BY)
    later = NOW + INACTIVE_AFTER + timedelta(days=1)
    assert store.expire_inactive(later) == 1  # not "new", nor the already deleted "gone"
    assert store.list_items("L") == []
    got = meta(store)
    keys = ("deleted", "updated_by", "updated_by_name", "updated_at")
    assert [got[k] for k in keys] == [True, 0, "", later]
    assert len(store.list_items("new")) == 1
    assert store.expire_inactive(later) == 0


def test_missing_item(store):
    with pytest.raises(NotFound):
        store.patch_item("nope", {"done": True} | BY)
    with pytest.raises(NotFound):
        store.delete_item("nope", BY)
    assert meta(store) is None


def test_add_items(store, monkeypatch):
    store.add_item(new_item(item_id="a"))
    store.add_item(new_item(item_id="b"))
    section = [new_item(item_id="h") | {"header": True}, new_item(item_id="i")]
    assert store.add_items(section, after="a") is False
    assert meta(store)["order"] == list("ahib")
    assert (meta(store)["item_count"], meta(store)["version"]) == (4, 3)
    monkeypatch.setattr(store_module, "MAX_ITEMS", 5)
    with pytest.raises(ListFull):  # all or nothing
        store.add_items([new_item(item_id="x"), new_item(item_id="y")])
    assert [i["id"] for i in store.list_items("L")] == list("abhi")
    assert store.add_items([new_item(list_id="new", item_id="n")]) is True


def test_list_full(store, monkeypatch):
    monkeypatch.setattr(store_module, "MAX_ITEMS", 1)
    store.add_item(new_item(item_id="a"))
    with pytest.raises(ListFull):
        store.add_item(new_item())
    assert meta(store)["version"] == 1
    store.delete_item("a", BY)
    store.add_item(new_item())


def test_delete_items(store):
    for item_id in "abcd":
        store.add_item(new_item(item_id=item_id))
    store.add_item(new_item(list_id="other", item_id="z"))
    version = meta(store)["version"]
    assert store.delete_items("L", ["b", "c", "z", "nope"], BY) == 2  # z is another list's
    assert [i["id"] for i in store.list_items("L", store.list_info("L")["order"])] == ["a", "d"]
    assert meta(store) == {"id": "L", "version": version + 1, "item_count": 2, "order": ["a", "d"]} | BY
    assert store.delete_items("L", ["b"], BY) == 0  # already gone: no change
    assert meta(store)["version"] == version + 1
    assert [i["id"] for i in store.list_items("other")] == ["z"]


def run_concurrently(fn, args):
    def call(arg):
        try:
            return fn(arg)
        except Exception as e:
            return e
    with ThreadPoolExecutor(len(args)) as pool:
        return list(pool.map(call, args))


def test_concurrent_adds(store):
    results = run_concurrently(store.add_item, [new_item() for _ in range(8)])
    assert sorted(results) == [False] * 7 + [True]  # exactly one created the list
    assert (meta(store)["version"], meta(store)["item_count"]) == (8, 8)
    assert len(store.list_items("L")) == 8


def test_concurrent_adds_respect_limit(store, monkeypatch):
    monkeypatch.setattr(store_module, "MAX_ITEMS", 2)
    results = run_concurrently(store.add_item, [new_item() for _ in range(4)])
    assert sorted(type(r).__name__ for r in results) == ["ListFull"] * 2 + ["bool"] * 2
    assert len(store.list_items("L")) == 2


def test_concurrent_delete_counts_once(store):
    store.add_item(new_item(item_id="i"))
    store.add_item(new_item(item_id="j"))
    results = run_concurrently(lambda _: store.delete_item("i", BY), range(3))
    assert sorted(type(r).__name__ for r in results) == ["NoneType", "NotFound", "NotFound"]
    assert meta(store)["item_count"] == 1


def test_transactions_hold_across_processes(store):
    # Two stores don't share a lock, like two instances during a deploy. They can
    # abort each other until one, or both, runs out of attempts (a ValueError); the
    # page then says so and the change is made again. Either way nothing is lost.
    other = FirestoreStore(store.db)
    items = [new_item(), new_item()]
    stores = [store, other]
    results = run_concurrently(lambda i: stores[i].add_item(items[i]), range(2))
    for i, result in enumerate(results):
        if isinstance(result, ValueError) and "attempts" in str(result):
            results[i] = stores[i].add_item(items[i])
    assert sorted(results) == [False, True]  # exactly one created the list
    assert (meta(store)["version"], meta(store)["item_count"]) == (2, 2)
    assert {i["id"] for i in store.list_items("L")} == {i["id"] for i in items}

"""What each API call costs in Firestore: the documents it reads and writes.

Firestore bills per document, and each read or write is a round trip, so these numbers
are the API's cost and most of its latency. COSTS holds them for every call; a call
that reads or writes more than it did fails here. If the change is meant, update COSTS
(and README.md "Costs" if polling changes).

Runs against the Firestore emulator; skipped unless FIRESTORE_EMULATOR_HOST is set.
"""

import os
import secrets

import pytest
from google.cloud import firestore

from api import create_app
from limits import Limiter
from store import FirestoreStore
from test_app import LIST, TOKEN, sign

pytestmark = pytest.mark.skipif(
    not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="needs the Firestore emulator"
)

OTHER = "cd" * 16
BILL = "https://mapr.tax.gov.me/ic/#/verify?iic=1&crtd=2026-12-12T16:43:28+01:00&prc=13.02"


class Cost:
    """Counts what Firestore bills: a read per document read (a query that finds
    nothing, or a get of a missing document, still costs one), a write per document
    written."""

    def __init__(self, db):
        self.reads = self.writes = 0
        api = db._firestore_api  # the RPC client, made once per Firestore client
        batch_get, run_query, commit = api.batch_get_documents, api.run_query, api.commit

        def counted_batch_get(*args, **kwargs):
            for response in batch_get(*args, **kwargs):
                if response._pb.HasField("found") or response._pb.HasField("missing"):
                    self.reads += 1
                yield response

        def counted_query(*args, **kwargs):
            found = 0
            for response in run_query(*args, **kwargs):
                found += response._pb.HasField("document")
                yield response
            self.reads += max(found, 1)

        def counted_commit(*args, request, **kwargs):
            self.writes += len(request["writes"])
            return commit(*args, request=request, **kwargs)

        api.batch_get_documents, api.run_query, api.commit = (
            counted_batch_get, counted_query, counted_commit)

    def reset(self):
        self.reads = self.writes = 0


class FakeBot:
    def prepare(self, user_id, list_id, name, items, lang):
        return "prepared"


class Reserved(Limiter):
    """Records the writes the API reserves against the daily cap."""

    def __init__(self):
        super().__init__(reads_per_minute=10**6, writes_per_minute=10**6, new_lists_per_day=10**6)
        self.reserved = 0

    def reserve_writes(self, n):
        self.reserved += n
        super().reserve_writes(n)


@pytest.fixture
def setup():
    db = firestore.Client(project="test-" + secrets.token_hex(6))
    limiter = Reserved()
    client = create_app(FirestoreStore(db), TOKEN, limiter=limiter, bot=FakeBot()).test_client()
    auth = {"Authorization": "tma " + sign()}
    url = f"/lists/{LIST}"

    def call(method, path, **kwargs):
        r = getattr(client, method)(path, headers=auth, **kwargs)
        assert r.status_code < 300, (path, r.status_code, r.get_json())
        return r

    # A named list: two items, then a section with a bill and an item.
    call("patch", url, json={"name": "Trip"})
    milk = call("post", url + "/items", json={"text": "milk"}).json
    call("post", url + "/items", json={"text": "eggs"})
    shop = call("post", url + "/bills", json={"url": BILL, "text": "Shop"}).json
    call("post", url + "/items", json={"text": "bread"})
    version = call("get", url).json["version"]
    ids = {"milk": milk["id"], "shop": shop["id"], "version": version}
    cost = Cost(db)
    limiter.reserved = 0
    return call, ids, cost, limiter


# Each API call on that list of 4 rows: (Firestore reads, writes).
CALLS = {
    "poll, unchanged": lambda call, ids: call("get", f"/lists/{LIST}?since={ids['version']}"),
    "poll, changed": lambda call, ids: call("get", f"/lists/{LIST}?since=0"),
    "rename list": lambda call, ids: call("patch", f"/lists/{LIST}", json={"name": "Walk"}),
    "add item": lambda call, ids: call("post", f"/lists/{LIST}/items", json={"text": "tea"}),
    "add item to section": lambda call, ids: call("post", f"/lists/{LIST}/items",
                                                  json={"text": "tea", "after": ids["shop"]}),
    "add section": lambda call, ids: call("post", f"/lists/{LIST}/items",
                                          json={"text": "Home", "header": True}),
    "add section from bill": lambda call, ids: call("post", f"/lists/{LIST}/bills",
                                                    json={"url": BILL.replace("iic=1", "iic=2")}),
    "dictate section": lambda call, ids: call("post", f"/lists/{LIST}/sections",
                                              json={"text": "Home", "items": ["soap", "salt"]}),
    "check item": lambda call, ids: call("patch", f"/items/{ids['milk']}", json={"done": True}),
    "rename section": lambda call, ids: call("patch", f"/items/{ids['shop']}", json={"text": "Market"}),
    "add amount": lambda call, ids: call("post", f"/items/{ids['shop']}/bills",
                                         json={"id": "0" * 16, "amount": 500}),
    "remove bill": lambda call, ids: call("post", f"/items/{ids['shop']}/bills/delete",
                                          json={"url": BILL}),
    "move item": lambda call, ids: call("post", f"/lists/{LIST}/move",
                                        json={"ids": [ids["milk"]], "before": None}),
    "delete item": lambda call, ids: call("delete", f"/items/{ids['milk']}"),
    "delete section": lambda call, ids: call("post", f"/lists/{LIST}/items/delete",
                                             json={"ids": [ids["shop"]]}),
    "duplicate list": lambda call, ids: call("post", f"/lists/{LIST}/copy", json={"to": OTHER}),
    "share": lambda call, ids: call("post", f"/lists/{LIST}/share"),
    "delete list": lambda call, ids: call("delete", f"/lists/{LIST}"),
}


# (reads, writes) of each call. Reads that grow with the list: a changed poll, share,
# duplicate and delete read its 4 rows.
COSTS = {
    "poll, unchanged": (1, 0),  # the list's version only: what an open page costs every 5 s
    "poll, changed": (5, 0),
    "rename list": (1, 1),
    "add item": (1, 2),
    "add item to section": (1, 2),
    "add section": (1, 2),
    "add section from bill": (1, 2),
    "dictate section": (1, 4),  # the list, the section and its 2 items
    "check item": (1, 2),
    "rename section": (1, 2),
    "add amount": (1, 2),
    "remove bill": (1, 2),
    "move item": (1, 1),
    "delete item": (1, 2),
    "delete section": (1, 2),
    "duplicate list": (7, 5),
    "share": (5, 0),
    "delete list": (9, 5),
}


def test_every_call_has_a_cost():
    assert COSTS.keys() == CALLS.keys()


@pytest.mark.parametrize("name", CALLS)
def test_cost(setup, name):
    call, ids, cost, limiter = setup
    CALLS[name](call, ids)
    assert (cost.reads, cost.writes) == COSTS[name], (
        f"{name} now costs {cost.reads} reads and {cost.writes} writes; if that's meant, "
        "update COSTS")
    # The daily write cap counts on each call reserving what it writes.
    assert cost.writes <= limiter.reserved

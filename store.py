"""Firestore storage.

lists/{id}: id, name (absent until renamed), version, item_count, deleted (set once
            the list is deleted, with no items left), expire_at (set with deleted;
            a Firestore TTL policy then removes the list), order (all item ids, in the
            list's order; see _full_order), and the last change:
            updated_by, updated_by_name, updated_at
items/{id}: id, list_id, text, done, header (true for section headers, which
            are never done; absent otherwise), bills (sections only, absent until one
            is added: [{url, amount}] for a scanned bill, [{id, amount}] for an amount
            entered by hand; amount in cents), updated_by, updated_by_name, updated_at

updated_by_name is the Telegram "@username" or first name, shown to others
with the list's link.

Each change to a list's items bumps lists.version in the same transaction, so
an unchanged poll costs one document read instead of one per item.
"""

import threading
from datetime import UTC, datetime, timedelta

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

MAX_ITEMS = 200
MAX_BILLS = 50  # per section
# A deleted list is kept this long, so its link says it was deleted, then removed.
DELETED_TTL = timedelta(days=15)
# A list nobody has changed for this long is deleted (expire_inactive).
INACTIVE_AFTER = timedelta(days=365)


def sort_items(items, order=()):
    """In the list's order. Items not in it follow, oldest first (item ids are
    time-prefixed): all of them in lists from before order was kept."""
    rank = {item_id: i for i, item_id in enumerate(order)}
    return sorted(items, key=lambda i: (rank.get(i["id"], len(rank)), i["id"]))


class NotFound(Exception):
    pass


class ListFull(Exception):
    pass


class NotSection(Exception):
    """Bills belong to sections, not items."""


class BillsFull(Exception):
    pass


class Gone(Exception):
    """The list was deleted."""


class Exists(Exception):
    """A list with that id already exists."""


class FirestoreStore:
    def __init__(self, client=None):
        self.db = client or firestore.Client()
        # Threads writing to the same list would otherwise collide and exhaust
        # Firestore's 5 transaction attempts. This only avoids contention within
        # the one instance; the transactions are what keep the data correct.
        self._write_lock = threading.Lock()

    def _run(self, txn):
        with self._write_lock:
            return txn(self.db.transaction())

    def _list(self, list_id):
        return self.db.collection("lists").document(list_id)

    def _item(self, item_id):
        return self.db.collection("items").document(item_id)

    def list_version(self, list_id):
        """0 for a list nobody has added to yet."""
        doc = self._list(list_id).get()
        return doc.get("version") if doc.exists else 0

    def list_info(self, list_id):
        """Version, name, item count, order and last change; version 0 for a list that
        doesn't exist."""
        doc = self._list(list_id).get()
        lst = doc.to_dict() if doc.exists else {}
        return {"version": lst.get("version", 0), "name": lst.get("name", ""),
                "deleted": lst.get("deleted", False), "order": lst.get("order", []),
                "item_count": lst.get("item_count", 0), "updated_by": lst.get("updated_by"),
                "updated_by_name": lst.get("updated_by_name", "")}

    def _items_query(self, list_id):
        return self.db.collection("items").where(filter=FieldFilter("list_id", "==", list_id))

    def list_items(self, list_id, order=()):
        return sort_items((d.to_dict() for d in self._items_query(list_id).stream()), order)

    def add_item(self, item, after=None):
        """Create the item, and its list if this is the first one. It goes right
        after the item after, or last if after is None or no longer in the list.

        Returns True if the list was created."""
        return self.add_items([item], after)

    def add_items(self, items, after=None):
        """add_item for several items of one list, in one transaction: all go in, in
        their order, right after after (or last), or none do if the list can't hold
        them all."""
        list_id = items[0]["list_id"]
        ref = self._list(list_id)

        @firestore.transactional
        def txn(tx):
            doc = ref.get(transaction=tx)
            lst = doc.to_dict() if doc.exists else {"version": 0, "item_count": 0}
            if lst.get("deleted"):
                raise Gone
            if lst["item_count"] + len(items) > MAX_ITEMS:
                raise ListFull
            order = self._full_order(tx, list_id, lst)
            tx.set(ref, {
                "id": list_id,
                "version": lst["version"] + 1,
                "item_count": lst["item_count"] + len(items),
                "order": insert_after(order, after, *(i["id"] for i in items)),
                **_change(items[-1]),
            }, merge=True)  # keep the name
            for item in items:
                tx.create(self._item(item["id"]), item)
            return not doc.exists

        return self._run(txn)

    def copy_list(self, list_id, to_id, name, change, new_id):
        """Create list to_id, named name (unnamed if empty), with copies of the list's
        items in order, all unchecked; new_id() makes their ids. Returns how many."""
        src_ref, dst_ref = self._list(list_id), self._list(to_id)
        query = self._items_query(list_id)

        @firestore.transactional
        def txn(tx):
            src = self._get(src_ref, tx)
            if src.get("deleted"):
                raise Gone
            if dst_ref.get(transaction=tx).exists:
                raise Exists
            items = sort_items((d.to_dict() for d in query.stream(transaction=tx)),
                               src.get("order", []))
            copies = [{"id": new_id(), "list_id": to_id, "text": i["text"], "done": False}
                      | ({"header": True} if i.get("header") else {}) | _change(change)
                      for i in items]
            for item in copies:
                tx.create(self._item(item["id"]), item)
            tx.create(dst_ref, {
                "id": to_id,
                **({"name": name} if name else {}),
                "version": 1,
                "item_count": len(copies),
                "order": [i["id"] for i in copies],
                **_change(change),
            })
            return len(copies)

        return self._run(txn)

    def rename_list(self, list_id, name, change):
        """Returns True if the list was created."""
        ref = self._list(list_id)

        @firestore.transactional
        def txn(tx):
            doc = ref.get(transaction=tx)
            lst = doc.to_dict() if doc.exists else {"version": 0, "item_count": 0}
            if lst.get("deleted"):
                raise Gone
            tx.set(ref, {
                "id": list_id,
                "name": name,
                "version": lst["version"] + 1,
                "item_count": lst["item_count"],
                **_change(change),
            }, merge=True)  # keep the order
            return not doc.exists

        return self._run(txn)

    def delete_list(self, list_id, change):
        """Delete all items, and keep the list as a record that it was deleted."""
        ref = self._list(list_id)
        query = self._items_query(list_id)

        @firestore.transactional
        def txn(tx):
            lst = self._get(ref, tx)
            if lst.get("deleted"):
                return
            for doc in query.stream(transaction=tx):
                tx.delete(doc.reference)
            tx.set(ref, {
                "id": list_id,
                **({"name": lst["name"]} if "name" in lst else {}),
                "deleted": True,
                "expire_at": datetime.now(UTC) + DELETED_TTL,
                "version": lst["version"] + 1,
                "item_count": 0,
                **_change(change),
            })

        self._run(txn)

    def expire_inactive(self, now, limit=100):
        """Delete up to limit lists unchanged since INACTIVE_AFTER before now, with
        nobody named as deleting them. Returns how many it deleted."""
        old = (self.db.collection("lists")
               .where(filter=FieldFilter("updated_at", "<", now - INACTIVE_AFTER))
               .limit(limit).stream())
        n = 0
        for doc in old:
            if not doc.to_dict().get("deleted"):
                self.delete_list(doc.id, {"updated_by": 0, "updated_by_name": "", "updated_at": now})
                n += 1
        return n

    def patch_item(self, item_id, changes):
        ref = self._item(item_id)

        @firestore.transactional
        def txn(tx):
            item = self._get(ref, tx) | changes
            tx.update(ref, changes)
            self._bump(tx, item["list_id"], changes)
            return item

        return self._run(txn)

    def add_bill(self, item_id, bill, change):
        """Adds a bill ({url, amount} or {id, amount}) to a section. A bill it has
        already (the same url or id) stays once."""
        key = "url" if "url" in bill else "id"

        def add(bills):
            if any(b.get(key) == bill[key] for b in bills):
                return bills
            if len(bills) >= MAX_BILLS:
                raise BillsFull
            return bills + [bill]

        return self._change_bills(item_id, add, change)

    def remove_bill(self, item_id, key, value, change):
        """Removes the bill whose key ("url" or "id") is value."""
        return self._change_bills(item_id, lambda bills: [b for b in bills if b.get(key) != value],
                                  change)

    def _change_bills(self, item_id, update, change):
        ref = self._item(item_id)

        @firestore.transactional
        def txn(tx):
            item = self._get(ref, tx)
            if not item.get("header"):
                raise NotSection
            changes = {"bills": update(item.get("bills", [])), **_change(change)}
            tx.update(ref, changes)
            self._bump(tx, item["list_id"], changes)
            return item | changes

        return self._run(txn)

    def move_items(self, list_id, ids, before, change):
        """Move items, in the given order, before another item, or last if before is
        None or no longer in the list. Ids no longer in the list are ignored.
        Reads and writes only the list."""
        ref = self._list(list_id)

        @firestore.transactional
        def txn(tx):
            lst = self._get(ref, tx)
            if lst.get("deleted"):
                raise Gone
            order = self._full_order(tx, list_id, lst)
            moving = [i for i in ids if i in set(order)]
            if not moving:
                return
            rest = [i for i in order if i not in set(moving)]
            at = rest.index(before) if before in rest else len(rest)
            tx.update(ref, {
                "order": rest[:at] + moving + rest[at:],
                "version": firestore.Increment(1),
                **_change(change),
            })

        self._run(txn)

    def delete_item(self, item_id, change):
        ref = self._item(item_id)

        @firestore.transactional
        def txn(tx):
            item = self._get(ref, tx)
            tx.delete(ref)
            # Without reading the list. In a list from before order was kept this
            # leaves order short, and _full_order rebuilds it.
            self._bump(tx, item["list_id"], change, count=-1,
                       order=firestore.ArrayRemove([item_id]))

        self._run(txn)

    def delete_items(self, list_id, ids, change):
        """Deletes the list's items with these ids (a section with its items), in
        one change. Ids not in the list are ignored. Returns how many were deleted."""

        @firestore.transactional
        def txn(tx):
            docs = tx.get_all([self._item(i) for i in ids])
            gone = [d.id for d in docs if d.exists and d.to_dict()["list_id"] == list_id]
            if not gone:
                return 0
            for item_id in gone:
                tx.delete(self._item(item_id))
            self._bump(tx, list_id, change, count=-len(gone), order=firestore.ArrayRemove(gone))
            return len(gone)

        return self._run(txn)

    @staticmethod
    def _get(ref, tx):
        doc = ref.get(transaction=tx)
        if not doc.exists:
            raise NotFound
        return doc.to_dict()

    def _bump(self, tx, list_id, change, count=0, **fields):
        tx.update(self._list(list_id), {
            "version": firestore.Increment(1),
            "item_count": firestore.Increment(count),
            **_change(change),
            **fields,
        })

    def _full_order(self, tx, list_id, lst):
        """The ids of all the list's items, in order. order is complete when it has
        item_count ids; lists from before it was kept get it built from their items,
        once, which reads them all."""
        order = lst.get("order", [])
        if len(order) == lst.get("item_count", 0):
            return list(order)
        items = (d.to_dict() for d in self._items_query(list_id).stream(transaction=tx))
        return [i["id"] for i in sort_items(items, order)]


def insert_after(order, after, *item_ids):
    """order with item_ids right after after, or last if after isn't in it."""
    at = order.index(after) + 1 if after in order else len(order)
    return order[:at] + list(item_ids) + order[at:]


def _change(fields):
    return {k: fields[k] for k in ("updated_by", "updated_by_name", "updated_at")}

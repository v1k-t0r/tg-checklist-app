"""Firestore storage.

lists/{id}: id, name (absent until renamed), version, item_count, deleted (set once
            the list is deleted, with no items left), and the last change:
            updated_by, updated_by_name, updated_at
items/{id}: id, list_id, text, done, updated_by, updated_by_name, updated_at

shares/{inline_message_id}: list_id, created_at; share messages to edit (bot.py)

updated_by_name is the Telegram "@username" or first name, shown to others
with the list's link.

Each change to a list's items bumps lists.version in the same transaction, so
an unchanged poll costs one document read instead of one per item.
"""

import threading

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

MAX_ITEMS = 200


class NotFound(Exception):
    pass


class ListFull(Exception):
    pass


class Gone(Exception):
    """The list was deleted."""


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
        """Version, name and last change; version 0 for a list that doesn't exist."""
        doc = self._list(list_id).get()
        lst = doc.to_dict() if doc.exists else {}
        return {"version": lst.get("version", 0), "name": lst.get("name", ""),
                "deleted": lst.get("deleted", False),
                "updated_by": lst.get("updated_by"),
                "updated_by_name": lst.get("updated_by_name", "")}

    def list_items(self, list_id):
        query = self.db.collection("items").where(
            filter=FieldFilter("list_id", "==", list_id)
        )
        # Item ids are time-prefixed, so id order is creation order.
        return sorted((d.to_dict() for d in query.stream()), key=lambda i: i["id"])

    def add_item(self, item):
        """Create the item, and its list if this is the first one.

        Returns True if the list was created."""
        ref = self._list(item["list_id"])

        @firestore.transactional
        def txn(tx):
            doc = ref.get(transaction=tx)
            lst = doc.to_dict() if doc.exists else {"version": 0, "item_count": 0}
            if lst.get("deleted"):
                raise Gone
            if lst["item_count"] >= MAX_ITEMS:
                raise ListFull
            tx.set(ref, {
                "id": item["list_id"],
                "version": lst["version"] + 1,
                "item_count": lst["item_count"] + 1,
                **_change(item),
            }, merge=True)  # keep the name
            tx.create(self._item(item["id"]), item)
            return not doc.exists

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
            })
            return not doc.exists

        return self._run(txn)

    def delete_list(self, list_id, change):
        """Delete all items, and keep the list as a record that it was deleted."""
        ref = self._list(list_id)
        query = self.db.collection("items").where(filter=FieldFilter("list_id", "==", list_id))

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
                "version": lst["version"] + 1,
                "item_count": 0,
                **_change(change),
            })

        self._run(txn)

    def add_share(self, list_id, message_id, now):
        self.db.collection("shares").document(message_id).set(
            {"list_id": list_id, "created_at": now})

    def list_shares(self, list_id):
        """Message ids, newest first."""
        query = self.db.collection("shares").where(filter=FieldFilter("list_id", "==", list_id))
        docs = sorted(query.stream(), key=lambda d: d.get("created_at"), reverse=True)
        return [d.id for d in docs]

    def remove_share(self, message_id):
        self.db.collection("shares").document(message_id).delete()

    def patch_item(self, item_id, changes):
        ref = self._item(item_id)

        @firestore.transactional
        def txn(tx):
            item = self._get(ref, tx) | changes
            tx.update(ref, changes)
            self._bump(tx, item["list_id"], changes)
            return item

        return self._run(txn)

    def delete_item(self, item_id, change):
        ref = self._item(item_id)

        @firestore.transactional
        def txn(tx):
            item = self._get(ref, tx)
            tx.delete(ref)
            self._bump(tx, item["list_id"], change, count=-1)

        self._run(txn)

    @staticmethod
    def _get(ref, tx):
        doc = ref.get(transaction=tx)
        if not doc.exists:
            raise NotFound
        return doc.to_dict()

    def _bump(self, tx, list_id, change, count=0):
        tx.update(self._list(list_id), {
            "version": firestore.Increment(1),
            "item_count": firestore.Increment(count),
            **_change(change),
        })


def _change(fields):
    return {k: fields[k] for k in ("updated_by", "updated_by_name", "updated_at")}

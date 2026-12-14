"""Bills: the links in fiscal receipts' QR codes.

Montenegro's look like https://mapr.tax.gov.me/ic/#/verify?iic=...&tin=...&crtd=...&prc=13.02:
prc is the total, and crtd when the bill was issued.
"""

import re
from urllib.parse import parse_qs, urlsplit

# Only these hosts: everyone with a list's link can open its bills.
HOSTS = {"mapr.tax.gov.me"}
MAX_URL = 1000
AMOUNT = re.compile(r"(\d{1,7})(?:\.(\d{1,2}))?")
CREATED = re.compile(r"(\d{4})-(\d{2})-(\d{2})T")


class NotABill(ValueError):
    pass


def params(url):
    """The link's parameters, from its query and after the #. Raises NotABill."""
    if not isinstance(url, str) or len(url) > MAX_URL:
        raise NotABill("url must be a bill link")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS or parts.username or parts.port:
        raise NotABill("url must be a bill link")
    found = parse_qs(parts.query) | parse_qs(parts.fragment.partition("?")[2])
    return {k: v[0] for k, v in found.items()}


def amount(bill):
    """The total in cents. Raises NotABill."""
    match = AMOUNT.fullmatch(bill.get("prc", ""))
    if not match:
        raise NotABill("bill link has no amount")
    return int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))


def fallback_name(bill):
    """For a section from a bill that wasn't named: "Bill 12.12.2026"."""
    match = CREATED.match(bill.get("crtd", ""))
    return f"Bill {match[3]}.{match[2]}.{match[1]}" if match else "Bill"

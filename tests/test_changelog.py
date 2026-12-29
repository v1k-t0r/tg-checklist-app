"""CHANGELOG.md has notes for VERSION, which its GitHub release is given (deploy.yml)."""

import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def sections():
    """The changelog's notes by version, as deploy.yml's awk reads them."""
    return dict(re.findall(r"^## (\S+)\n(.*?)(?=^## |\Z)", read("CHANGELOG.md"), flags=re.M | re.S))


def test_version_has_notes():
    version = read("VERSION").strip()
    assert sections().get(version, "").strip(), f"CHANGELOG.md has no notes for {version}"


def test_newest_first_without_repeats():
    versions = [tuple(map(int, v.split("."))) for v in sections()]
    assert versions == sorted(set(versions), reverse=True)

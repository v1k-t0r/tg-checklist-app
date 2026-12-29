"""CHANGELOG.md has notes for VERSION, which its GitHub release is given (deploy.yml), and
release_notes.py turns a section into what the release shows."""

import importlib.util
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
spec = importlib.util.spec_from_file_location(
    "release_notes", os.path.join(ROOT, ".github", "scripts", "release_notes.py"))
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def test_version_has_notes():
    version = read("VERSION").strip()
    assert release_notes.notes(version), f"CHANGELOG.md has no notes for {version}"


def test_newest_first_without_repeats():
    versions = [tuple(map(int, v.split("."))) for v in release_notes.sections(read("CHANGELOG.md"))]
    assert versions == sorted(set(versions), reverse=True)


def test_notes_join_wrapped_lines():
    """A release renders every line break, so each paragraph and item is one line."""
    text = ("# Changelog\n\nAbout.\n\n## 2.0.0\n\nThe first\nline.\n\n- One item\n  wrapped.\n"
            "- Two\n\n## 1.0.0\n\n- Old\n")
    assert release_notes.notes("2.0.0", text) == "The first line.\n\n- One item wrapped.\n- Two"
    assert release_notes.notes("1.0.0", text) == "- Old"
    assert release_notes.notes("3.0.0", text) == ""

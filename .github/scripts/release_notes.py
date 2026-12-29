"""Prints a version's notes from CHANGELOG.md, as its GitHub release shows them.

The changelog's lines are wrapped for reading in an editor, but a release renders every line
break, so the lines of each paragraph and list item are joined into one. Prints nothing for a
version without a section. Run by deploy.yml (promote) and release-notes.yml:
python3 .github/scripts/release_notes.py 1.10.0
"""

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[2] / "CHANGELOG.md"


def sections(text):
    """The changelog's sections by version, as written."""
    return dict(re.findall(r"^## (\S+)\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S))


def unwrap(text):
    """Joins each paragraph's or list item's lines; blocks stay apart."""
    blocks = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = []
        for line in block.splitlines():
            if lines and not line.startswith("- "):
                lines[-1] += " " + line.strip()
            else:
                lines.append(line.strip())
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def notes(version, text=None):
    text = CHANGELOG.read_text(encoding="utf-8") if text is None else text
    return unwrap(sections(text).get(version, ""))


if __name__ == "__main__":
    if found := notes(sys.argv[1]):
        print(found)

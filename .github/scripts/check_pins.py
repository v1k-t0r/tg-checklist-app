"""Compares the tools Dependabot can't update with their latest releases.

The Trivy and gitleaks binaries and the Firestore emulator jar are pinned in deploy.yml
by version and SHA-256, ZAP's image in deploy.yml and dast.yml by digest. Writes a
Markdown report of those with newer releases, with the new checksums, to the file named
by the argument, and prints behind=true or behind=false for $GITHUB_OUTPUT.
Only releases at least AGE old count, as in dependabot.yml's cooldown: a hijacked release
is usually found and pulled by then, and its checksum alone wouldn't catch it.
Run by .github/workflows/pins.yml; locally: python3 .github/scripts/check_pins.py out.md
"""

import json
import os
import re
import sys
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / ".github/workflows/deploy.yml"
DAST = ROOT / ".github/workflows/dast.yml"
AGE = timedelta(days=7)
CUTOFF = datetime.now(UTC) - AGE
FIREBASE = "firebase/firebase-tools"
EMULATORS = "src/emulator/downloadableEmulatorInfo.json"
ZAP = "zaproxy/zaproxy"
INDEX = ("application/vnd.oci.image.index.v1+json, "
         "application/vnd.docker.distribution.manifest.list.v2+json")


def fetch(url, headers=None):
    """The response body and headers."""
    if not url.startswith("https://"):
        raise ValueError(url)
    req = urllib.request.Request(url, headers=headers or {})  # noqa: S310 (https only)
    with urllib.request.urlopen(req, timeout=30) as res:  # noqa: S310 (https only)
        return res.read().decode(), res.headers


def github(path):
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return json.loads(fetch("https://api.github.com/" + path, headers)[0])


def version(text):
    return tuple(int(n) for n in text.split("."))


def date(text):
    """An RFC 3339 time, such as GitHub's or an image's, nanoseconds and all."""
    return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", text.replace("Z", "+00:00")))


def pinned(text, name):
    match = re.search(rf"^\s*{name}: (\S+)$", text, re.M)
    if not match:
        sys.exit(f"{name} not found in deploy.yml")
    return match[1]


def release(repo, pin, asset, checksums):
    """A report line if the repo's newest release of at least AGE is newer than pin."""
    tags = [r["tag_name"].removeprefix("v") for r in github(f"repos/{repo}/releases?per_page=50")
            if not r["draft"] and not r["prerelease"] and r["published_at"]
            and date(r["published_at"]) <= CUTOFF]
    tags = [t for t in tags if re.fullmatch(r"\d+(\.\d+)*", t)]
    if not tags:
        return None
    latest = max(tags, key=version)
    if version(latest) <= version(pin):
        return None
    sums = fetch(f"https://github.com/{repo}/releases/download/v{latest}/{checksums(latest)}")[0]
    name = asset(latest)
    sha = next((line.split()[0] for line in sums.splitlines() if line.endswith("  " + name)), "?")
    return f"| {repo} | {pin} | {latest} | `{sha}` |"


def emulator(jar):
    """A report line if firebase-tools has used a newer emulator for at least AGE.

    Its list gives no release dates, so this reads the list as it stood AGE ago."""
    pin = re.fullmatch(r"cloud-firestore-emulator-v([\d.]+)\.jar", jar)[1]
    until = CUTOFF.strftime("%Y-%m-%dT%H:%M:%SZ")
    commits = github(f"repos/{FIREBASE}/commits?path={EMULATORS}&until={until}&per_page=1")
    if not commits:
        return None
    url = f"https://raw.githubusercontent.com/{FIREBASE}/{commits[0]['sha']}/{EMULATORS}"
    latest = json.loads(fetch(url)[0])["firestore"]
    if version(latest["version"]) <= version(pin):
        return None
    return (f"| Firestore emulator | {pin} | {latest['version']} | "
            f"`{latest['expectedChecksumSHA256']}` |")


def zap(digests):
    """ZAP's stable tag's index digest, if the pins differ from it and it's at least AGE old.

    The registry keeps no earlier stable digests, so a newer one only waits its turn."""
    token = json.loads(fetch(f"https://ghcr.io/token?scope=repository:{ZAP}:pull")[0])["token"]
    auth = {"Authorization": f"Bearer {token}"}
    body, headers = fetch(f"https://ghcr.io/v2/{ZAP}/manifests/stable", {**auth, "Accept": INDEX})
    stable = headers["Docker-Content-Digest"]
    if digests == {stable}:
        return None
    amd64 = next(m for m in json.loads(body)["manifests"]
                 if m.get("platform", {}).get("architecture") == "amd64")
    manifest = json.loads(fetch(f"https://ghcr.io/v2/{ZAP}/manifests/{amd64['digest']}",
                                {**auth, "Accept": amd64["mediaType"]})[0])
    config = json.loads(fetch(f"https://ghcr.io/v2/{ZAP}/blobs/{manifest['config']['digest']}",
                              auth)[0])
    if date(config["created"]) > CUTOFF:
        return None
    return f"| ZAP (`ghcr.io/{ZAP}:stable`) | {', '.join(sorted(digests))} | {stable} | the digest |"


def main(out):
    deploy, dast = DEPLOY.read_text(), DAST.read_text()
    rows = [
        release("aquasecurity/trivy", pinned(deploy, "TRIVY_VERSION"),
                lambda v: f"trivy_{v}_Linux-64bit.tar.gz", lambda v: f"trivy_{v}_checksums.txt"),
        release("gitleaks/gitleaks", pinned(deploy, "GITLEAKS_VERSION"),
                lambda v: f"gitleaks_{v}_linux_x64.tar.gz", lambda v: f"gitleaks_{v}_checksums.txt"),
        emulator(pinned(deploy, "EMULATOR_JAR")),
        zap(set(re.findall(rf"{ZAP}@(sha256:[0-9a-f]{{64}})", deploy + dast))),
    ]
    rows = [r for r in rows if r]
    Path(out).write_text(
        "These tools are pinned by version and checksum, or digest, which Dependabot can't "
        f"update. Newer releases, at least {AGE.days} days old:\n\n"
        "| Tool | Pinned | Latest | New SHA-256 |\n| --- | --- | --- | --- |\n"
        + "\n".join(rows) + "\n\n"
        "Update the version and checksum together in `.github/workflows/deploy.yml` (ZAP: the "
        "digest in `deploy.yml` and `dast.yml`). Read the release notes first, and check the "
        "signature where the project publishes one (Trivy: cosign). This issue "
        "closes itself once they match.\n")
    print(f"behind={'true' if rows else 'false'}")


if __name__ == "__main__":
    main(sys.argv[1])

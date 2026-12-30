# CLAUDE.md

Telegram Mini App shared checklist: Flask on App Engine standard, Firestore, one static
`static/index.html`. README.md covers usage, layout, setup and the API; README.ru.md is its
Usage in Russian (the app's "How to use" links to both): keep it in step with Usage.

## Testing

- `ruff check .` must pass (CI fails on it); rules are in `ruff.toml`.
- `pytest` skips `tests/test_store.py` and `tests/test_cost.py`; run the full suite against the Firestore emulator:
  `FIRESTORE_EMULATOR_HOST=localhost:8081 pytest` (emulator: `gcloud emulators firestore start --host-port=localhost:8081`;
  it's the `google-cloud-cli-firestore-emulator` dnf package, as gcloud's component manager is disabled here).
- Dependencies: edit `requirements.in` or `requirements-dev.in`, never the `.txt` files;
  regenerate them with the `pip-compile` commands in README.md (CI checks they match).
- `tests/test_app.py` uses an in-memory `MemoryStore`; keep it in step with `store.py` when the
  store changes.
- UI changes: check them in a browser against a local server, not just with tests.
- Regression tests for speed and cost; when one fails, find what got slower before touching it:
  - `tests/test_cost.py`: Firestore reads and writes of every API call, exactly (`COSTS`).
  - `tests/test_page.py`: the page in a headless browser (Playwright's Chromium, else Google
    Chrome, as on CI, else the system's `chromium-browser`) with a stubbed Telegram script: startup without waiting for
    CloudStorage, polling, requests per change, a 200-row list's load and redraw times,
    page weight. Its budgets have room for CI's slower runners.
  - Change `COSTS` or a budget only for a change that's meant to cost more, and say so.
- Dictation (`static/asr/`) runs TinyASR in a worker. Its WebAssembly is vendored from the
  upstream commit named in `worker.js`; the model's hashes are in `worker.js` and
  `.github/scripts/upload_asr_models.sh` (which checks they agree), and its bucket in
  `ASR_MODELS` (`index.html`) and both CSPs in `app.yaml`. The page tests fake the worker; to
  run the real model: `TINYASR_MODELS=<folder with the two .gz files> TINYASR_SPEECH=<WAV>
  pytest tests/test_page.py -k real_model` (`espeak-ng -w` makes the WAV). The page imports
  the dialog (`dialog.js`) by its hash in `DIALOG`, as `/asr` is cached for an hour: after
  editing it, copy the hash `tests/test_page.py` prints into `index.html` (and then its CSP hash).
- Any edit to `index.html`'s inline `<script>` or `<style>` changes its CSP hash: copy the new
  hash that `tests/test_headers.py` prints into `app.yaml`. The page may load scripts only from
  itself and telegram.org, and may not use inline event handlers or `style` attributes.

## Deploying

- Pushing to `master` deploys: GitHub Actions tests and scans while it deploys version
  `r<run>-<attempt>` without traffic, then (all passed) moves all traffic to it and deletes
  the other versions but `preview`; a failed test deletes the new version instead. A push
  that changes only paths in `deploy.yml`'s `paths-ignore` doesn't deploy: docs, `.claude/`,
  `terraform/`, `branding/` and most of `.github/` (scripts, rulesets, the other workflows,
  Dependabot).
- Run by hand (Actions > Deploy > Run workflow) on another branch, the workflow tests and
  scans it, then deploys it as version `preview` (replacing the last; no traffic, no
  instance kept, kept by `master` deploys) as `github-preview`, which can't move traffic.
  In Telegram it's a second Mini App on its URL (`terraform output preview_url`); it uses the
  live Firestore and bot token. At most `PREVIEW_DEPLOYS_PER_DAY` (default 5) a day; the
  "Stop preview" workflow (`preview-stop.yml`, run on `master`) deletes it. See README.md
  "Previews from a branch".
- Pull requests to `master`, Dependabot's weekly ones among them (`.github/dependabot.yml`), run
  the same workflow's test, scan and zap jobs only, whatever they change; merging one deploys
  it. `zap` is ZAP's baseline scan of the app run on the runner (`tests/serve.py`), so a
  finding that would stop `dast` after a merge shows up on the pull request; `master` runs
  skip it (`dast` scans the deployed version instead).
- The `master` ruleset (`.github/rulesets/master.json`, imported in Settings > Rules) makes
  pull requests squash-merge only, after `test`, `scan`, `zap` and CodeQL pass, and requires
  signed commits. Admins bypass it, so pushing to `master` still deploys. If a check's job is
  renamed, update the ruleset too (and import it again), or pull requests wait for it for ever.
- The tools pinned by checksum or digest (Trivy, gitleaks, the emulator jar, ZAP) are checked
  weekly by `.github/workflows/pins.yml`, which keeps an issue open while any is behind a
  release at least 7 days old (as Dependabot's cooldown). Check Trivy's signature with cosign.
- After a push, use the `check-deploy` skill to confirm it.
- To retry a failed deploy, use "Re-run all jobs", not "Re-run failed jobs": cleanup has
  already deleted the version, and the ZAP job now fails if it's gone.
- `VERSION` is the semver; the first deploy of a new one tags `vX.Y.Z` and makes a GitHub
  release. Bump it only when asked (patch: fixes, minor: features, major: breaking). A bump
  adds the version's section to `CHANGELOG.md`, newest first: what changed for the app's
  users, in plain English (behind-the-scenes changes in a line). It's the release's notes, and
  a test fails without it; `release-notes.yml` copies later edits of it to the releases.

## Rules

- Commit or push only when asked. Commits: GPG-signed, the repo's noreply email, a one-line
  subject, no body or trailers.
- Never print the bot token. It lives in Secret Manager (`bot-token`).
- Kill only processes you started, by PID; never `pkill` by name (it can hit the user's browser).
- Keep the UI consistent: the list name field, the Share button (disabled until the list is
  named) and the deleted-list state are deliberate; see README.md "Usage".

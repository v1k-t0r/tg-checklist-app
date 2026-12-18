# CLAUDE.md

Telegram Mini App shared checklist: Flask on App Engine standard, Firestore, one static
`static/index.html`. README.md covers usage, layout, setup and the API.

## Testing

- `ruff check .` must pass (CI fails on it); rules are in `ruff.toml`.
- `pytest` skips `tests/test_store.py`; run the full suite against the Firestore emulator:
  `FIRESTORE_EMULATOR_HOST=localhost:8081 pytest` (emulator: `gcloud emulators firestore start --host-port=localhost:8081`;
  it's the `google-cloud-cli-firestore-emulator` dnf package, as gcloud's component manager is disabled here).
- `tests/test_app.py` uses an in-memory `MemoryStore`; keep it in step with `store.py` when the
  store changes.
- UI changes: check them in a browser against a local server, not just with tests.
- Any edit to `index.html`'s inline `<script>` or `<style>` changes its CSP hash: copy the new
  hash that `tests/test_headers.py` prints into `app.yaml`. The page may load scripts only from
  itself and telegram.org, and may not use inline event handlers or `style` attributes.

## Deploying

- Pushing to `master` deploys: GitHub Actions tests, scans, deploys version `r<run>-<attempt>`,
  moves all traffic to it and deletes the other versions. Changes to README.md, CLAUDE.md,
  `.claude/`, `terraform/` and `branding/` don't deploy.
- After a push, use the `check-deploy` skill to confirm it.
- To retry a failed deploy, use "Re-run all jobs", not "Re-run failed jobs": cleanup has
  already deleted the version, and the ZAP job now fails if it's gone.
- `VERSION` is the semver; the first deploy of a new one tags `vX.Y.Z` and makes a GitHub
  release. Bump it only when asked (patch: fixes, minor: features, major: breaking).

## Rules

- Commit or push only when asked. Commits: GPG-signed, the repo's noreply email, a one-line
  subject, no body or trailers.
- Never print the bot token. It lives in Secret Manager (`bot-token`).
- The `share-messages` branch (editing sent share messages after a rename) is on hold: don't
  merge it unless asked.
- Kill only processes you started, by PID; never `pkill` by name (it can hit the user's browser).
- Keep the UI consistent: the list name field, the Share button (disabled until the list is
  named) and the deleted-list state are deliberate; see README.md "Usage".

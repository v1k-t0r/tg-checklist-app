---
name: check-deploy
description: Check that the latest push to master deployed to App Engine and is healthy. Use after pushing, or when asked for deploy status.
---

# Check the deploy

1. **Workflow run:** `gh` isn't installed; the repo is public, so use the API:
   ```sh
   repo=$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')
   curl -s "https://api.github.com/repos/$repo/actions/workflows/deploy.yml/runs?per_page=3" |
     python3 -c 'import json,sys; [print(r["run_number"], r["status"], r["conclusion"], r["head_sha"][:7]) for r in json.load(sys.stdin)["workflow_runs"]]'
   ```
   Check the newest run is for `git rev-parse --short origin/master`. If it is still running,
   wait in the background (a loop that re-checks every 30 s until `status` is `completed`)
   rather than polling turn by turn. If it failed, say which run and link
   `https://github.com/$repo/actions/runs/<id>`.
2. **Versions:** `gcloud app versions list --service=default`. Expect exactly one version,
   `r<run number>-<attempt>` of that run, at traffic 1.00 and SERVING. Extra versions cost money
   (`min_instances: 1`).
3. **Smoke test** the live app (`host=$(gcloud app describe --format='value(defaultHostname)')`):
   - `https://$host/` returns 200 (static frontend).
   - `https://$host/lists/check` returns 401 (the app started and read the bot token).
   - `https://$host/version` reports `VERSION` and the pushed commit as `revision`. If
     `VERSION` changed, check the GitHub release `v<VERSION>` exists.
4. **Logs since the deploy:**
   `gcloud logging read 'resource.type="gae_app" AND severity>=WARNING' --freshness=30m --limit 20`.
   Report any warnings or errors.

Report in a few lines: run result, serving version, the two status codes, and log findings.
Never print the bot token or Secret Manager contents.

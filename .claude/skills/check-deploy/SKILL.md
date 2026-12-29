---
name: check-deploy
description: Check that the latest push to master deployed to App Engine and is healthy. Use after pushing, or when asked for deploy status.
---

# Check the deploy

1. **Workflow run:** `gh` isn't installed; the repo is public, so use the API:
   ```sh
   repo=$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')
   curl -s "https://api.github.com/repos/$repo/actions/workflows/deploy.yml/runs?branch=master&per_page=3" |
     python3 -c 'import json,sys; [print(r["id"], r["run_number"], r["run_attempt"], r["status"], r["conclusion"], r["head_sha"][:7]) for r in json.load(sys.stdin)["workflow_runs"]]'
   ```
   `branch=master` leaves out pull requests' runs, which only test. Check the newest run is
   for `git rev-parse --short origin/master` (`git fetch` first: the user may have re-run it
   from the web). If it is still running, wait in the background (a loop that re-checks
   every 30 s until `status` is `completed`) rather than polling turn by turn.
2. **If it failed**, find the job and step, and the step's error (job logs need a login, but
   jobs and annotations don't):
   ```sh
   curl -s "https://api.github.com/repos/$repo/actions/runs/<id>/attempts/<attempt>/jobs" |
     python3 -c '
   import json,sys
   for j in json.load(sys.stdin)["jobs"]:
       print(j["id"], j["name"], j["conclusion"])
       for s in j["steps"]:
           if s["conclusion"] not in ("success", "skipped"): print("   ", s["name"], s["conclusion"])'
   curl -s "https://api.github.com/repos/$repo/check-runs/<job id>/annotations" |
     python3 -c 'import json,sys; [print(a["annotation_level"], a["message"]) for a in json.load(sys.stdin)]'
   ```
   - The live app is unaffected: a version only gets traffic in `promote`, and `cleanup`
     deletes one that didn't. Check step 3 still shows the previous version serving.
   - ZAP (`dast`) exiting with code 3 is a scanner error, usually transient; 1 or 2 means
     alerts not accepted in `.zap/rules.tsv`, which need a look, not a retry.
   - To retry, the user clicks **Re-run all jobs** (not "Re-run failed jobs": cleanup has
     already deleted the version) at `https://github.com/$repo/actions/runs/<id>`; re-running
     needs a login, so it can't be done from here. Pushing a new commit also works.
   Say which run, job and step failed, with the error and the link.
3. **Versions:** `gcloud app versions list --service=default`. Expect exactly one version,
   `r<run number>-<attempt>` of the attempt that ran `deploy`, at traffic 1.00 and SERVING,
   and at most one more, `preview` (a branch's preview: traffic 0, no instance kept), which
   is expected. Any other extra version costs money (`min_instances: 1`).
4. **Smoke test** the live app (`host=$(gcloud app describe --format='value(defaultHostname)')`):
   - `https://$host/` returns 200 (static frontend).
   - `https://$host/lists/check` returns 401 (the app started and read the bot token).
   - `https://$host/version` reports `VERSION` and the pushed commit as `revision`. If
     `VERSION` changed, check the release exists:
     `curl -s https://api.github.com/repos/$repo/releases/tags/v<VERSION>` (a `tag_name`, not
     "Not Found"). It's made by `promote`, so a failed run leaves it for the next one.
5. **Logs since the deploy:**
   `gcloud logging read 'resource.type="gae_app" AND severity>=WARNING' --freshness=30m --limit 20`.
   This includes audit logs of the workflow's own gcloud calls (an `ERROR` with no
   `textPayload`); read those with `--format=json` and `protoPayload.status`. Report any
   warnings or errors, and say which ones came from a failed run rather than the app.

Report in a few lines: run result, serving version, the two status codes, the release if
`VERSION` changed, and log findings. Never print the bot token or Secret Manager contents.

# Telegram shared checklist

A Telegram Mini App: one shared checklist per link. Flask on App Engine
standard, Firestore storage, and a single static `index.html`.

## Usage

English | [Русский](README.ru.md)

Open [t.me/V1KListBot/checklist](https://t.me/V1KListBot/checklist) in Telegram.

The app is in Russian if your Telegram is, and in English otherwise; so is the message
**Share** sends, and a duplicate's name. The list's own names and items aren't translated.

- **Start a list:** the first time you open the app without a list link it starts a new,
  empty list and asks for its name. It's saved when you name it or add the first item.
- **My lists:** opening the app without a link reopens the last list you opened on that
  device. Tap <img src="branding/icons/menu.svg" height="16" alt="☰"> to see the
  lists you've opened (up to 20, newest first): tap one to switch to it, **×** to remove it
  from the menu (the list itself stays), or **New list**. The menu is kept in Telegram's
  CloudStorage, so it's the same on all your devices (before Telegram 6.9, on this device
  only); deleted lists drop out of it. A copy on the device lets the app start without
  waiting for CloudStorage.
- **Add an item:** type it and tap **Add** (up to 500 characters, 200 items per list).
  If the list has it already, ticked off or not (case and spaces aside), the app asks first;
  declined, the text stays in the field.
- **Tick it off:** tap the checkbox. Tap again to untick.
- **Delete an item:** tap **×**.
- **Sections:** tap **Add section**, type its name and press Enter. A section is a header
  row at the end of the list; the items below it, up to the next section, are in it. Drag it
  and its items come along. Tap its name (with <img src="branding/icons/chevron.svg" height="12" alt="⌄"> before it) to collapse or expand it (a long name is cut short to
  fit the buttons), **✎** next to it to rename it, **+** to add an item at the top of it (type
  it and press Enter), or **⋮** for its menu: **Hide checked items** (and **Show checked
  items** to bring them back; the header says how many are hidden) and **Delete section**, which
  deletes it with its items (a section with items or bills asks first). Collapsed sections and
  hidden checked items are remembered on each device, not shared. An item moved or added into a collapsed section opens it. Sections count toward
  the 200-item limit.
- **Dictate a section:** tap the microphone button <img src="branding/icons/mic.svg" height="16" alt="microphone"> next to **Add section**, then **Speak**, and say the section's name,
  then its items, pausing after each. The box shows the section as it will look in the list: the
  first thing you say names it, and each sentence or comma after that is an item, with a
  capital. Fix any row in place (Enter goes to the next, × or Backspace in an empty one takes
  it out, typing in the last adds one), then tap **Add section**: the
  section and its items go in at the end of the list, all at once. The speech is recognized on
  your phone, by [TinyASR](https://github.com/dkaraush/tinyasr), Telegram's own recognizer:
  nothing you say leaves it. The first **Speak** downloads its 35 MB model, which stays on the
  device; after that, dictation starts as the box opens, though loading the model takes a few
  seconds on each visit. It hears one language at a time: English, Russian or Ukrainian, as
  chosen with **EN**, **RU** or **UA** at the top of the box (switching while you speak keeps
  what's already in and goes on in the new one). It starts with your Telegram's language
  (English for any other), then keeps your last choice on the device. Where it can't run (no microphone access, or an old phone or
  browser), type the rows, paste lines (each becomes a row), or use the keyboard's microphone.
- **Bills:** on a phone, tap a section's QR code button <img src="branding/icons/qr.svg" height="16" alt="QR code"> and scan the QR code on a fiscal
  receipt (Montenegro's, `mapr.tax.gov.me`). Or tap the QR code button <img src="branding/icons/qr.svg" height="16" alt="QR code"> next to **Add section**
  to scan one into a new section: name it in the dialog that opens (left empty, it's "Bill" and
  the receipt's date) and tap **Add section**. To add an amount without a receipt, tap **+€**,
  type it (like 12.50 or 12,50) and tap **Add**. The QR code button then shows the total spent
  in that section, and the list's total, for all its sections, shows under the list. Tap the total to see what's in it: tap a scanned bill to open its link,
  **×** to remove a bill or an amount, or **Scan another bill**. A bill already in the section
  isn't added twice; a section holds up to 50 bills and amounts. They're shared like
  everything else; a duplicated list starts without them. Telegram scans QR codes only in its
  phone apps, so elsewhere sections show their totals and take amounts typed in, but can't
  scan.
- **Reorder items:** drag an item by its handle <img src="branding/icons/grip.svg" height="16" alt="handle"> (the dots on the left). With a keyboard,
  focus the handle and press the up or down arrow (a section moves past the next section).
  New items go to the end, or, added with a section's **+**, to the top of that section.
- **Duplicate the list:** tap **Duplicate list** to start a new list, "<name> (copy)", with
  the same items and sections, all unchecked, and switch to it. Rename it with its title. The
  copy counts as a new list toward the daily limit.
- **Delete the list:** tap **Delete list** and confirm. It's deleted for everyone: the link
  then only says who deleted it and offers to start a new list. This can't be undone.
  After 15 days the list is removed from the database, and the link starts a new, empty list.
- **Rename the list:** tap its title, type a name (up to 100 characters) and press Enter.
  A name can be changed but not removed. Until a list has one, the title is a name field
  that says **Name this list to enable sharing**.
- **Share the list:** tap **Share** and pick a chat (a list needs a name first). The bot sends
  a message with the list's name, a summary (items, how many are done, what was spent) and an
  **Open list** button; it isn't updated later. Older Telegram apps send a plain link instead.
  Everyone who opens the list from it sees and edits the same list.
  Changes appear for everyone within about 5 seconds, highlighted, with a note saying who
  made them.
- **Unused lists:** a list nobody has changed for 12 months is deleted automatically; its link
  then just says the list was deleted.
- **Home screen shortcut:** **Add to home screen** in the <img src="branding/icons/menu.svg" height="16" alt="☰"> menu puts a shortcut to the app on
  the phone's home screen, where Telegram supports that (Android does). It opens your last
  list. The button goes once the shortcut is there.
- **How to use, privacy policy and version:** at the bottom of the <img src="branding/icons/menu.svg" height="16" alt="☰"> menu (the policy is at `/privacy`).
  The version opens its GitHub release. **How to use** opens this section (in Russian, [README.ru.md](README.ru.md)); an empty list
  links to it too.

Anyone with the link can edit the list, so share it only with people you trust. They also see
your Telegram @username (or first name, if you have none) on the changes you make. There is
no way to revoke a link: start a new list instead. Lists you've opened are in the <img src="branding/icons/menu.svg" height="16" alt="☰"> menu;
once you remove one from it, only its link leads back, so keep the shared message, or pin it.

Messages you might see:

| Message | Meaning |
| --- | --- |
| Your session has expired | The app was open for over 24 hours. Close and reopen it. |
| Too many requests | More than 30 changes in a minute. Wait a minute. |
| Too many new lists today | You started 20 lists today. Use an existing one, or wait until tomorrow. |
| Changes are paused until tomorrow | The app's daily change limit is reached; lists can still be viewed. It resets at midnight Pacific time. |
| Can't reach the server | Connection problem; the app keeps retrying. |
| This list is full | The list has 200 items. Delete some, or start a new list. |

## Project layout

| Path | Contents |
| --- | --- |
| `static/index.html` | The whole frontend; App Engine serves it directly, without the app |
| `README.ru.md` | Usage in Russian, which the app's **How to use** opens for Russian users |
| `static/privacy.html` | The privacy policy, served by the app at `/privacy` |
| `static/asr/` | On-device dictation: its dialog `dialog.js` (imported by the page when it first opens) and `dictate.js`, its worker running TinyASR, the audio worklet, TinyASR's WebAssembly (pinned, built upstream) and the licenses; served at `/asr` with headers of their own (`app.yaml`) |
| `main.py`, `api.py` | Entrypoint and HTTP API |
| `bills.py` | Reading receipts' QR code links |
| `auth.py` | Validation of Telegram's signed init data |
| `bot.py` | Bot API: preparing the message Share sends |
| `i18n.py` | The server's English and Russian words (the page's are in `index.html`) |
| `store.py` | Firestore access |
| `limits.py` | Per-user rate limits and the daily write cap |
| `.gcloudignore` | What `gcloud app deploy` leaves out: tests, docs, Terraform, branding, CI |
| `app.yaml` | App Engine settings: one F1 instance, always on; the page's security headers |
| `cron.yaml` | Daily job deleting lists unchanged for 12 months |
| `VERSION` | The app's version (semver), shown in the ☰ menu and at `/version` |
| `CHANGELOG.md` | What changed in each version, for users; each section is its GitHub release's notes |
| `.github/workflows/release-notes.yml` | When `CHANGELOG.md` changes, brings every release's notes in line with it, from `.github/scripts/release_notes.py` (a version's section, its wrapped lines joined) |
| `requirements.in`, `requirements-dev.in` | The packages the app and its tests need, as version ranges |
| `requirements.txt`, `requirements-dev.txt` | Exact versions with hashes, generated from the `.in` files; App Engine installs `requirements.txt` |
| `terraform/` | Google Cloud setup |
| `branding/` | The bot's profile picture (`bot-icon.svg`, rendered to the 640×640 `bot-icon.png` set in BotFather), also the home-screen shortcut icon, and `icons/`, the page's icons for this README; not deployed |
| `.github/workflows/deploy.yml` | Ruff lint, tests, Trivy and gitleaks scans, deploy, ZAP scan of the new version, promote, release |
| `.github/dependabot.yml` | Weekly Dependabot pull requests for the Python packages, the Actions and the Terraform provider, each a week after its release |
| `.github/workflows/pins.yml` | Weekly check of what Dependabot can't update (Trivy, gitleaks, the Firestore emulator, ZAP's image) with `.github/scripts/check_pins.py`; keeps an issue open while any is behind a release at least 7 days old, like Dependabot's cooldown |
| `.github/rulesets/master.json` | The `master` branch ruleset, imported by hand (see step 5) |
| `.github/workflows/codeql.yml` | CodeQL code scanning: pushes, PRs and weekly; doesn't block deploys |
| `.github/workflows/dast.yml` | Weekly ZAP baseline scan of the live app; fails (and emails) on new findings |
| `ruff.toml` | Lint and security rules for Ruff |
| `.zap/rules.tsv` | ZAP findings accepted on purpose, with the reasons |
| `tests/` | Unit tests; `test_store.py` and `test_cost.py` (Firestore reads and writes per API call) need the Firestore emulator; `test_page.py` runs the page in a headless browser (on CI, the runner's Google Chrome) |

## Setup

### 1. Create the bot

Message [@BotFather](https://t.me/BotFather), send `/newbot`, and keep the **token** for step 2.

### 2. Set up Google Cloud

Requires the [gcloud CLI](https://cloud.google.com/sdk/docs/install),
[Terraform](https://developer.hashicorp.com/terraform/install), a project with billing,
and permission to create budgets on its billing account.

`terraform/` creates the App Engine application and Firestore database (with the TTL policy
that removes deleted lists), the bot token secret, the app's service account roles (instead
of `Editor`), the budget alert, cost allocation labels and project tags, the GitHub Actions
deploy identity, and a cleanup policy for old build images. It does not deploy the app or hold the token.

```sh
export PROJECT_ID=your-project
gcloud auth login
gcloud auth application-default login
gcloud config set project $PROJECT_ID
# Terraform needs these before it can enable the rest
gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com \
  storage.googleapis.com

# Bucket for the Terraform state, in a US region covered by the free tier;
# versioning allows recovering an older state
gcloud storage buckets create gs://$PROJECT_ID-tfstate --location=us-central1 \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://$PROJECT_ID-tfstate --versioning

cd terraform
cp terraform.tfvars.example terraform.tfvars    # edit it; the two locations are permanent
terraform init -backend-config="bucket=$PROJECT_ID-tfstate"
terraform plan -out=setup.tfplan                # review, then
terraform apply setup.tfplan

# Bot token: the prompt keeps it out of your shell history
read -rs BOT_TOKEN && printf %s "$BOT_TOKEN" | \
  gcloud secrets versions add bot-token --data-file=- ; unset BOT_TOKEN
cd ..
```

The image repository and the app's service account roles only exist after the first deploy:
if `plan` fails on them, deploy (step 3), then run `plan` and `apply` again.

If the project already has an App Engine app or a default Firestore database, import them
before `plan`, with the locations in `terraform.tfvars` matching:

```sh
terraform import google_app_engine_application.app $PROJECT_ID
terraform import google_firestore_database.default "projects/$PROJECT_ID/databases/(default)"
```

Dictation's speech model goes in the bucket Terraform made for it (`terraform/asr.tf`),
public and in a US region of the free tier. Put it there once, and again only for a new
TinyASR version; the script checks the files against the hashes `static/asr/worker.js` has:

```sh
.github/scripts/upload_asr_models.sh "$(terraform output -raw asr_models_bucket)"
```

The page names the bucket in `ASR_MODELS` (`static/index.html`), and its CSP and the `/asr`
handler's in `app.yaml` allow it: with another project ID, change all three.

Terraform's state lives in the state bucket made above, which Terraform itself does not manage, and is locked during
runs. If you already applied with local state, add `-migrate-state` to `init`.
`terraform destroy` is blocked on purpose: an App Engine app can't be deleted, and the
database holds the data. To remove everything, delete the project.

### 3. Deploy by hand once

```sh
gcloud app deploy app.yaml cron.yaml
```

Manual deploys leave the previous version behind, and with `min_instances: 1` it can keep an
instance running. List versions with `gcloud app versions list` and delete old ones with
`gcloud app versions delete <version id>`. Deploys from GitHub Actions (step 5) do this for you.

### 4. Register the Mini App

1. Send `/newapp` to BotFather, choose the bot, and fill in the title, description and a
   640x360 photo. Set the **Web App URL** to the output of `terraform output -raw app_url`,
   and choose a **short name**.
   Set the bot's privacy policy URL to `<app_url>/privacy` in BotFather's settings for the bot.
2. Set `BOT` (username without `@`) and `APP` (short name) at the top of the script in
   `static/index.html`, and `MINI_APP_LINK` (`https://t.me/<bot>/<app>`) in `app.yaml`,
   then deploy again.
3. Set the bot's description, which an empty chat with the bot shows: a default one, and a
   Russian one for Telegram in Russian, each with its "How to use" link (point them at your
   repo). In BotFather: **Edit Bot** > **Edit Description**, once for the default and once
   more with Russian chosen as the language. This bot's are:

   > A shared checklist in Telegram: items, sections and bills, kept together with everyone
   > you send the link to.
   >
   > How to use: https://github.com/v1k-t0r/tg-checklist-app#usage

   > Общий список в Telegram: пункты, разделы и чеки, которые вы ведёте вместе с теми, кому
   > отправили ссылку.
   >
   > Как пользоваться: https://github.com/v1k-t0r/tg-checklist-app/blob/master/README.ru.md

The app is now at `https://t.me/<bot>/<app>`. **Share** has the bot prepare a message
(`savePreparedInlineMessage`) whose button opens `https://t.me/<bot>/<app>?startapp=<listId>`,
and sends it with `Telegram.WebApp.shareMessage`. Without `MINI_APP_LINK`, on Telegram before
8.0, or if the bot can't prepare it, Share sends that link as plain text.

### 5. Deploy from GitHub Actions

Set the values from `terraform output github_variables` under **Settings > Secrets and
variables > Actions > Variables**. There is no key to store: GitHub's OIDC token is exchanged
for short-lived Google credentials (`terraform/deploy.tf`).

`.github/workflows/deploy.yml` runs on pushes to `master` (except those that change only
the paths in its `paths-ignore`: docs, Terraform, branding and the other workflows) or
manually (on another branch, as a preview: see below); on every pull request, Dependabot's
among them, it only tests and scans (`test`, `scan` and `zap`, below).
The `master` ruleset (`.github/rulesets/master.json`; import it under **Settings > Rules >
Rulesets > New ruleset > Import a ruleset**) lets a pull request merge only by squashing,
once those checks and CodeQL pass, and requires signed commits. Repository admins bypass
it, so a signed push to `master` still deploys directly.
It runs Ruff, the tests, a Trivy scan and a gitleaks scan of the git history; on pull
requests and previews also `zap`, a ZAP baseline scan of the app run on the runner
(`tests/serve.py`: the in-memory store, and `app.yaml`'s headers on the page and dictation's
files), which needs no deploy. On `master` it skips that and, alongside the rest, deploys a
version without traffic and checks that it starts. ZAP then scans
that version (and dictation's worker, which its crawl can't find), in a job without Google Cloud credentials; any finding not accepted in
`.zap/rules.tsv`, or a failed test or scan, stops the release. Otherwise the run moves
traffic to it, deploys `cron.yaml`, **deletes every other version without traffic**, and
creates the GitHub release for a new `VERSION`. A version that wasn't promoted is deleted too.

Only `deploy.yml` on `master` of this repository can sign in. It acts as `github-deploy`:

| Role | Granted on | Allows |
| --- | --- | --- |
| `appengine.deployer` | project | Create versions; delete versions without traffic |
| `appengine.serviceAdmin` | project | Move traffic; change or delete versions and services |
| `cloudbuild.builds.editor` | project | Start, view and cancel builds |
| `cloudscheduler.admin` | project | Deploy `cron.yaml` (App Engine cron jobs are Cloud Scheduler jobs) |
| `storage.objectAdmin` | staging bucket | Upload the source; not the Terraform state bucket |
| `iam.serviceAccountUser` | the app's service account | Deploy code that runs as that account |

The last role is the powerful one: deployed code has all permissions of the app's account.
App Engine gives that account the project-wide `Editor` role; `terraform/app_account.tf`
replaces it with what the app and its builds need (Firestore, the bot token, logs, the staging
bucket and the image repository). Push access to `master` still means access to the app's data.

#### Previews from a branch

**Actions > Deploy > Run workflow** on a branch other than `master` tests and scans it,
then deploys it as the version `preview`, replacing the last one. It never gets traffic and
keeps no instance running (`min_instances: 0`), so an idle preview costs nothing; `master`
deploys keep it. Its URL stays the same: `terraform output preview_url`. To open it in
Telegram, register that URL once as a second Mini App of the bot (BotFather's `/newapp`,
short name `preview`, say) and open `https://t.me/<bot>/preview`, with `?startapp=<listId>`
for a list. It shares the live app's Firestore and bot token: its lists are real lists.

At most 5 previews a day (repository variable `PREVIEW_DEPLOYS_PER_DAY`): the preview job
counts the workflow's runs by hand on other branches in the last 24 hours, cancelled ones
aside, and fails past the limit. **Actions > Stop preview > Run workflow** (on `master`;
`.github/workflows/preview-stop.yml`) deletes the preview, so nothing of it runs or answers
until the next one.

Both sign in through a pool of their own, as `github-preview`, which has the roles above but
`appengine.serviceAdmin` and `cloudscheduler.admin`. So it can't move traffic or change cron
jobs, even if the branch's copy of `deploy.yml` tries to. Only `deploy.yml` on a branch
other than `master`, or `preview-stop.yml` on `master`, in a run started by hand by the
repository's owner, can sign in, so Dependabot's branches and anyone else's can't. Set
`GCP_PREVIEW_WIF_PROVIDER` and `GCP_PREVIEW_SA` from `terraform output github_variables`.

## Operations

- **Logs:** `gcloud app logs tail`
- **Roll back:** revert the commit and push. Old versions are deleted on each deploy, so there
  is no older version to move traffic back to.
- **Rotate the bot token:** `/revoke` in BotFather, then
  `gcloud secrets versions add bot-token --data-file=-` and redeploy (Actions > Deploy > Run
  workflow). The token is read at startup.
- **Release a version:** bump `VERSION` (`MAJOR.MINOR.PATCH`: patch for fixes, minor for
  features, major for changes that break existing lists or the API) and add its section to
  `CHANGELOG.md` (`## X.Y.Z`, newest first; a test fails without it) in the commit, and push.
  The first successful deploy of a new version tags that commit `vX.Y.Z` and creates a GitHub
  release: that section, then GitHub's generated notes. Pushes without a bump still deploy,
  under the same version.
- **Cron:** each deploy also deploys `cron.yaml`, after moving traffic. Check runs with
  `gcloud logging read 'resource.type="gae_app" AND httpRequest.requestUrl:"/cron/"' --limit 5`.
- **Change a limit:** set it in `app.yaml` `env_variables` (see [Abuse limits](#abuse-limits))
  and push.
- **Security headers:** the page's are in `app.yaml`, the API's in `api.py`. The page's
  Content-Security-Policy allows its inline script and style by hash: after editing either,
  `pytest tests/test_headers.py` fails and prints the new hash for `app.yaml`.
- **Security scans:** CodeQL findings are under the repository's **Security > Code scanning**.
  ZAP reports are the `zap_scan` artifact of each **Deploy** and **DAST** run. Also turn on
  GitHub's own **Secret Protection** (secret scanning and push protection) under **Settings >
  Advanced Security**: it blocks pushes that contain known token formats, such as a bot token.

## Costs

App Engine and Firestore have free daily quotas (28 F1 instance-hours, 50k reads and
20k writes at the time of writing), so one always-on F1 instance normally fits. Extra
versions or heavy use do not.

- **Budget alert:** Terraform creates a budget that emails the billing account's admins at
  50% and 100% of `budget_amount` (default 1 a month, in the account's currency). Budgets
  only send **alerts**; they do not stop spending.
- **Cost allocation:** `labels` in `terraform.tfvars` (default `app=tg-checklist`,
  `environment=production`) label every resource that supports labels, and are bound to the
  project as tags (`terraform/tags.tf`), which all its resources inherit. Billing reports and
  the billing export can group costs by them. Terraform does not manage the project itself,
  so the project's own labels are set by hand and not restored if removed:
  `gcloud alpha projects update $PROJECT_ID --update-labels=app=tg-checklist,environment=production`.
- **Compute:** `max_instances: 1` caps it.
- **Firestore:** polling every 5 s costs about 720 reads per open viewer per hour, whatever the
  list size (see `store.py`). That is about 69 viewer-hours a day on the free quota. Writes
  are capped below the free quota (see [Abuse limits](#abuse-limits)).
- **Build images:** a cleanup policy keeps the newest 3 (`terraform/images.tf`).
- **Speech model:** 35 MB stored, and 35 MB downloaded by each device the first time it
  dictates. Both fit Cloud Storage's always-free tier (5 GB stored and 100 GB of downloads a
  month, in a US region), about 2,800 first dictations a month; past that, downloads cost
  about $0.12 a GB.
- **Cron:** one Cloud Scheduler job; free within Scheduler's 3 free jobs per billing account,
  else $0.10 a month.

## Local development

Dependencies are pinned: App Engine installs the exact versions and hashes in
`requirements.txt`, so a new release reaches the app only through a Dependabot pull request,
which comes a week after the release and runs the tests first.

Use Python 3.13, App Engine's runtime (`app.yaml`) and CI's.

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .                                          # lint, as CI does
playwright install chromium-headless-shell            # for tests/test_page.py (or have Chrome or chromium-browser)
pytest                                                # skips tests/test_store.py and test_cost.py
FIRESTORE_EMULATOR_HOST=localhost:8081 pytest         # all, with the emulator below running

# After changing requirements.in or requirements-dev.in (CI fails until the .txt files match).
# The pins that still fit stay; add --upgrade-package NAME to move one on purpose.
pip-compile --allow-unsafe --generate-hashes --strip-extras requirements.in
pip-compile --allow-unsafe --generate-hashes --strip-extras requirements-dev.in

# Run it against the Firestore emulator (needs Java; CI runs its pinned jar on Java 25)
gcloud emulators firestore start --host-port=localhost:8081
GOOGLE_CLOUD_PROJECT=demo FIRESTORE_EMULATOR_HOST=localhost:8081 \
  BOT_TOKEN=... python main.py
```

`BOT_TOKEN` takes precedence over `BOT_TOKEN_SECRET`. The page needs signed init data, so
outside Telegram it only shows "Open this app from Telegram".

## API

The calls below need `Authorization: tma <Telegram.WebApp.initData>`. Init data older than
`AUTH_MAX_AGE_SECONDS` is rejected with 401.

| Call | Body | Result |
| --- | --- | --- |
| `GET /lists/:id[?since=version]` | | list with its name, last change and items in order, or 204 if unchanged |
| `PATCH /lists/:id` | `{"name"}` | the list's id and name (1-100 characters); creates the list if needed |
| `POST /lists/:id/items` | `{"text", "header"?, "after"?}` | 201 and the item (a section header if `header` is true), last in the list, or right after the item `after` while that's in it; creates the list if needed |
| `POST /lists/:id/bills` | `{"url", "text"?}` | 201 and a new section named `text` with that scanned bill in it; "Bill DD.MM.YYYY" (the bill's date) if `text` is missing or blank; creates the list if needed |
| `POST /lists/:id/sections` | `{"text", "items"?}` | 201 and the new rows: a section named `text`, last in the list, with the items `items` (texts, in order) in it, all in one change; 409 and nothing added if the list can't hold them all; creates the list if needed |
| `POST /lists/:id/copy` | `{"to"}` | 201 and the new list's id and name; copies the list to the new id `to`, items unchecked (409 if `to` exists) |
| `PATCH /items/:id` | `{"text"?, "done"?}` | the item |
| `POST /items/:id/bills` | `{"url"}` or `{"id", "amount"}` | 201 and the section with the bill added: a scanned bill, its `amount` (cents) read from the link's `prc`, or an amount in cents typed in, with an id of 16 hex digits the client makes; 400 if the link isn't a bill or the item isn't a section, 409 past 50 bills |
| `POST /items/:id/bills/delete` | `{"url"}` or `{"id"}` | the section without that bill |
| `POST /lists/:id/move` | `{"ids", "before"}` | 204; moves those items, in that order, before the item `before`, or last if `null` |
| `POST /lists/:id/items/delete` | `{"ids"}` | 204; deletes those items (a section and its items) as one change; ids not in the list are ignored |
| `DELETE /items/:id` | | 204 |
| `DELETE /lists/:id` | | 204; deletes all items and marks the list deleted |
| `POST /lists/:id/share` | | `{"id"}` for `Telegram.WebApp.shareMessage`; 501 if not set up, 502 if Telegram fails |

Adding to, renaming or sharing a deleted list returns 410. A deleted list is removed by a Firestore TTL
policy on `lists.expire_at` 15 days later.

Three routes need no init data: `GET /version` (`{"version", "revision"}`: `VERSION` and the
deployed commit, or `dev` locally), `GET /privacy` (the privacy policy) and
`GET /cron/expire-lists`, which deletes up to 100 lists unchanged for 12 months and answers
`{"deleted"}`. It is 403
without the `X-Appengine-Cron` header, which App Engine removes from outside requests.

Anyone with a list's link can read and edit it: the random 128-bit list id is the
access control. Limits: 200 items per list, 500 characters per item, 100 per list name.

### Abuse limits

Bots need a real Telegram account to call the API, but one account can be scripted. The
app answers `429` with a `Retry-After` header past these limits (`limits.py`), and an `error`
message with a `reason` (`requests`, `new_lists` or `paused`) that the page words in the
user's language:

| Limit | Default | Setting in `app.yaml` `env_variables` |
| --- | --- | --- |
| Reads per user per minute | 120 (the page polls 12 times) | `READS_PER_MINUTE` |
| Changes per user per minute | 30 | `CHANGES_PER_MINUTE` |
| New lists per user per day | 20 | `NEW_LISTS_PER_DAY` |
| Firestore writes per day, all users | 15,000 (free quota: 20,000) | `DAILY_FIRESTORE_WRITES` |

The daily limits reset at midnight Pacific time, when Firestore's free quota does. Once the
write limit is reached, lists stay readable but changes are refused until then, so abuse can't
run up a Firestore bill. Counters are kept in memory, which is exact with the single instance;
a restart or deploy resets them.

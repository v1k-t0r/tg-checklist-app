# Telegram shared checklist

A Telegram Mini App: one shared checklist per link. Flask on App Engine
standard, Firestore storage, and a single static `index.html`.

## Usage

Open [t.me/V1KListBot/checklist](https://t.me/V1KListBot/checklist) in Telegram.

- **Start a list:** opening the app without a list link starts a new, empty list. It's saved
  when you add the first item.
- **Add an item:** type it and tap **Add** (up to 500 characters, 200 items per list).
- **Tick it off:** tap the checkbox. Tap again to untick.
- **Delete an item:** tap **×**.
- **Delete the list:** tap **Delete list** and confirm. It's deleted for everyone: the link
  then only says who deleted it and offers to start a new list. This can't be undone.
- **Rename the list:** tap its title, type a name (up to 100 characters) and press Enter.
  Clear it to go back to "Checklist".
- **Share the list:** tap **Share** and pick a chat. The bot sends the message for you, with
  the list's name and an **Open checklist** button; renaming or deleting the list updates
  that message. (Older Telegram apps share a plain link instead, which doesn't update.)
  Everyone who opens that link sees and edits the same list. Changes appear for everyone
  within about 5 seconds, highlighted, with a note saying who made them.

Anyone with the link can edit the list, so share it only with people you trust. They also see
your Telegram @username (or first name, if you have none) on the changes you make. There is
no way to revoke a link: start a new list instead. A list only stays reachable through its link,
so keep the shared message, or pin it. Opening the app from the bot without a link starts a
new list.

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
| `main.py`, `api.py` | Entrypoint and HTTP API |
| `auth.py` | Validation of Telegram's signed init data |
| `bot.py` | Bot API: share messages, and editing them when the list changes |
| `set_webhook.py` | Registers the bot's webhook (setup step 4) |
| `store.py` | Firestore access |
| `limits.py` | Per-user rate limits and the daily write cap |
| `app.yaml` | App Engine settings: one F1 instance, always on |
| `terraform/` | Google Cloud setup |
| `.github/workflows/deploy.yml` | Tests, Trivy scan and deploy on push |
| `tests/` | Unit tests; `test_store.py` needs the Firestore emulator |

## Setup

### 1. Create the bot

Message [@BotFather](https://t.me/BotFather), send `/newbot`, and keep the **token** for step 2.

### 2. Set up Google Cloud

Requires the [gcloud CLI](https://cloud.google.com/sdk/docs/install),
[Terraform](https://developer.hashicorp.com/terraform/install), a project with billing,
and permission to create budgets on its billing account.

`terraform/` creates the App Engine application and Firestore database, the bot token
secret, the app's service account roles (instead of `Editor`), the budget alert, the
GitHub Actions deploy identity, and a cleanup policy for old build images. It does not
deploy the app or hold the token.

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

State lives in that bucket, which Terraform itself does not manage, and is locked during
runs. If you already applied with local state, add `-migrate-state` to `init`.
`terraform destroy` is blocked on purpose: an App Engine app can't be deleted, and the
database holds the data. To remove everything, delete the project.

### 3. Deploy by hand once

```sh
gcloud app deploy
```

Manual deploys leave the previous version behind, and with `min_instances: 1` it can keep an
instance running. List versions with `gcloud app versions list` and delete old ones with
`gcloud app versions delete VERSION`. Deploys from GitHub Actions (step 5) do this for you.

### 4. Register the Mini App

1. Send `/newapp` to BotFather, choose the bot, and fill in the title, description and a
   640x360 photo. Set the **Web App URL** to the output of `terraform output -raw app_url`,
   and choose a **short name**.
2. Set `BOT` (username without `@`) and `APP` (short name) at the top of the script in
   `static/index.html`, and `MINI_APP_LINK` (`https://t.me/<bot>/<app>`) in `app.yaml`,
   then deploy again.
3. For share messages that follow renames: in BotFather, `/setinline` (any placeholder),
   then `/setinlinefeedback` and pick **Enabled**. Then point the bot's webhook at the app:

   ```sh
   GOOGLE_CLOUD_PROJECT=$PROJECT_ID BOT_TOKEN_SECRET=bot-token \
     python set_webhook.py "$(cd terraform && terraform output -raw app_url)"
   ```

The app is now at `https://t.me/<bot>/<app>`. **Share** has the bot prepare a message with
a button to `https://t.me/<bot>/<app>?startapp=<listId>`. When it's sent, Telegram tells the
webhook the message's id, and renaming or deleting the list edits it (the newest 20 per
list). Telegram signs webhook calls with a secret derived from the bot token. Without
`MINI_APP_LINK`, or on Telegram before 8.0, Share sends a plain link instead.

### 5. Deploy from GitHub Actions

Set the three values from `terraform output github_variables` under **Settings > Secrets and
variables > Actions > Variables**. There is no key to store: GitHub's OIDC token is exchanged
for short-lived Google credentials (`terraform/deploy.tf`).

`.github/workflows/deploy.yml` runs on pushes to `master` (except README and Terraform-only
changes) or manually. It runs the tests and a Trivy scan, deploys a version without traffic,
checks that it starts, moves traffic to it, then **deletes every other version without
traffic**.

Only `deploy.yml` on `master` of this repository can sign in. It acts as `github-deploy`:

| Role | Granted on | Allows |
| --- | --- | --- |
| `appengine.deployer` | project | Create versions; delete versions without traffic |
| `appengine.serviceAdmin` | project | Move traffic; change or delete versions and services |
| `cloudbuild.builds.editor` | project | Start, view and cancel builds |
| `storage.objectAdmin` | staging bucket | Upload the source; not the Terraform state bucket |
| `iam.serviceAccountUser` | the app's service account | Deploy code that runs as that account |

The last role is the powerful one: deployed code has all permissions of the app's account.
App Engine gives that account the project-wide `Editor` role; `terraform/app_account.tf`
replaces it with what the app and its builds need (Firestore, the bot token, logs, the staging
bucket and the image repository). Push access to `master` still means access to the app's data.

## Operations

- **Logs:** `gcloud app logs tail`
- **Roll back:** revert the commit and push. Old versions are deleted on each deploy, so there
  is no older version to move traffic back to.
- **Rotate the bot token:** `/revoke` in BotFather, then
  `gcloud secrets versions add bot-token --data-file=-` and redeploy (Actions > Deploy > Run
  workflow). The token is read at startup. Then run `set_webhook.py` again (setup step 4):
  the webhook's secret is derived from the token.
- **Change a limit:** set it in `app.yaml` `env_variables` (see [Abuse limits](#abuse-limits))
  and push.

## Costs

App Engine and Firestore have free daily quotas (28 F1 instance-hours, 50k reads and
20k writes at the time of writing), so one always-on F1 instance normally fits. Extra
versions or heavy use do not.

- **Budget alert:** Terraform creates a budget that emails the billing account's admins at
  50% and 100% of `budget_amount` (default 1 a month, in the account's currency). Budgets
  only send **alerts**; they do not stop spending.
- **Compute:** `max_instances: 1` caps it.
- **Firestore:** polling every 5 s costs about 720 reads per open viewer per hour, whatever the
  list size (see `store.py`). That is about 69 viewer-hours a day on the free quota. Writes
  are capped below the free quota (see [Abuse limits](#abuse-limits)).
- **Build images:** a cleanup policy keeps the newest 3 (`terraform/images.tf`).

## Local development

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                                                # skips tests/test_store.py
FIRESTORE_EMULATOR_HOST=localhost:8081 pytest         # all, with the emulator below running

# Run it against the Firestore emulator (needs Java)
gcloud emulators firestore start --host-port=localhost:8081
GOOGLE_CLOUD_PROJECT=demo FIRESTORE_EMULATOR_HOST=localhost:8081 \
  BOT_TOKEN=... python main.py
```

`BOT_TOKEN` takes precedence over `BOT_TOKEN_SECRET`. The page needs signed init data, so
outside Telegram it only shows "Open this app from Telegram".

## API

All calls need `Authorization: tma <Telegram.WebApp.initData>`. Init data older than
`AUTH_MAX_AGE_SECONDS` is rejected with 401.

| Call | Body | Result |
| --- | --- | --- |
| `GET /lists/:id[?since=version]` | | list with its name and last change, or 204 if unchanged |
| `PATCH /lists/:id` | `{"name"}` | the list's id and name; `""` clears it; creates the list if needed |
| `POST /lists/:id/items` | `{"text"}` | 201 and the item; creates the list if needed |
| `PATCH /items/:id` | `{"text"?, "done"?}` | the item |
| `DELETE /items/:id` | | 204 |
| `DELETE /lists/:id` | | 204; deletes all items and marks the list deleted |
| `POST /lists/:id/share` | | `{"id"}` for `Telegram.WebApp.shareMessage`; 501 if not set up |

Adding to, renaming or sharing a deleted list returns 410. `POST /telegram/webhook` is for
Telegram only: it needs the webhook's secret header instead of init data.

Anyone with a list's link can read and edit it: the random 128-bit list id is the
access control. Limits: 200 items per list, 500 characters per item, 100 per list name.

### Abuse limits

Bots need a real Telegram account to call the API, but one account can be scripted. The
app answers `429` with a `Retry-After` header past these limits (`limits.py`):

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

# Telegram shared checklist

A Telegram Mini App: one shared checklist per link. Flask on App Engine
standard, Firestore storage, and a single static `index.html`.

## 1. Create the bot and Mini App (BotFather)

1. Message [@BotFather](https://t.me/BotFather), send `/newbot`, and save the **token**.
2. Deploy once (below) to get your URL, then send `/newapp`, choose the bot, fill in
   the title, description and photo, and set the **Web App URL** to
   `https://PROJECT_ID.REGION_ID.r.appspot.com/` (`gcloud app browse` shows it).
   Choose a **short name**.
3. Set `BOT` (username without `@`) and `APP` (short name) at the top of the script
   in `static/index.html`, then deploy again.

The app is now at `https://t.me/<bot>/<app>`. Opening it without `?startapp=` starts a
new list; **Share** sends `https://t.me/<bot>/<app>?startapp=<listId>`.

## 2. Set up Google Cloud (once)

Requires the [gcloud CLI](https://cloud.google.com/sdk/docs/install) and a project with billing.

```sh
export PROJECT_ID=your-project REGION=europe-west   # the App Engine region is permanent
gcloud config set project $PROJECT_ID

gcloud services enable appengine.googleapis.com cloudbuild.googleapis.com \
  firestore.googleapis.com secretmanager.googleapis.com
gcloud app create --region=$REGION
gcloud firestore databases create --location=eur3 --type=firestore-native   # near $REGION; permanent

# Bot token: the prompt keeps it out of your shell history
read -rs BOT_TOKEN && printf %s "$BOT_TOKEN" | \
  gcloud secrets create bot-token --data-file=- ; unset BOT_TOKEN

SA=$PROJECT_ID@appspot.gserviceaccount.com
gcloud secrets add-iam-policy-binding bot-token \
  --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member=serviceAccount:$SA --role=roles/datastore.user
```

Set up the budget alert below before deploying.

To rotate the token: `/revoke` in BotFather, `gcloud secrets versions add bot-token
--data-file=-`, then redeploy (the token is read at startup).

## 3. Deploy

```sh
gcloud app deploy
gcloud app logs tail
```

Old versions with `min_instances: 1` can keep an instance running. After each deploy,
list them with `gcloud app versions list` and remove them with
`gcloud app versions delete VERSION`.

## Budget alert

App Engine and Firestore have free daily quotas (28 F1 instance-hours, 50k reads and
20k writes at the time of writing), so one always-on F1 instance normally fits. Extra
versions or heavy use do not. Create an alert under **Billing > Budgets & alerts**, or:

```sh
gcloud services enable billingbudgets.googleapis.com
gcloud billing budgets create --billing-account=BILLING_ACCOUNT_ID \
  --display-name=tg-checklist --budget-amount=5USD \
  --filter-projects=projects/$PROJECT_ID \
  --threshold-rule=percent=0.5 --threshold-rule=percent=1.0
```

Budgets only send **alerts**; they do not stop spending. `max_instances: 1` caps compute.

Polling every 5 s costs about 720 Firestore reads per open viewer per hour, whatever
the list size (see `store.py`). That is about 69 viewer-hours a day on the free quota.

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
| `GET /lists/:id[?since=version]` | | list, or 204 if unchanged |
| `POST /lists/:id/items` | `{"text"}` | 201 and the item; creates the list if needed |
| `PATCH /items/:id` | `{"text"?, "done"?}` | the item |
| `DELETE /items/:id` | | 204 |

Anyone with a list's link can read and edit it: the random 128-bit list id is the
access control. Limits: 200 items per list, 500 characters per item.

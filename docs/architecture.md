# Architecture

## Layers

| Layer | Folder | Responsibility |
|---|---|---|
| Data | src/data | Generate or load posts, remove exact duplicates, clean text, stratified train/val/test split |
| Bot filtering | src/bot_detection | Per-account features, Random Forest, flag posts above a probability cutoff |
| Sentiment | src/sentiment | TF-IDF+LogReg and DistilBERT behind one predict(); shared evaluation |
| Drift | src/drift | Weekly sentiment shares, rolling baseline, Z-score alerts |
| Explainability | src/explain | SHAP (exact LinearExplainer) on a selected sample |
| Storage | src/storage | SQLite write and read helpers |
| Insights | src/insights | Facts per brand, rule-based writer, optional AI rewrite with checks |
| API | api/ | FastAPI endpoints reading SQLite, plus live prediction and summaries |
| Dashboard | frontend/ | React, Vite and Tailwind: public website and five dashboard pages |

## Data flow

    posts -> clean -> bot filter -> sentiment -> weekly drift -> SHAP -> SQLite
    SQLite -> REST API -> dashboard
    SQLite -> facts -> verified draft -> optional AI rewrite -> checks -> summary panel

## Design decisions

- **Training and serving are separate.** Scripts produce models in models/; the API only loads them.
- **One predict()** for both sentiment models, so evaluation and serving share code.
- **Thresholds live in config/config.yaml** (window, Z threshold, bot cutoff, summary provider), so sensitivity is tunable without code changes.
- **Store before serve.** pipeline.py writes predictions, weekly aggregates, alerts, explanations and metrics to SQLite. SHAP is precomputed because it is slow on transformers.
- **Bot-flagged posts stay in the database** (flagged, not deleted), so before and after comparisons are possible.
- **The frontend only talks to the API.** Any other client can use the same endpoints.
- **Alerts are flags that need review**, never verdicts.
- **Summaries are grounded.** Statistics produce a verified draft; a language model may only rewrite it, and checks reject invented numbers or dropped key figures. See docs/summarizer.md.

## Drift method

For each brand and week, the share of negative and positive posts is compared with a rolling baseline:

    z = (x_t - mean(baseline)) / max(std(baseline), 1 percentage point)

- Baseline = previous 12 weeks that were not flagged (minimum 8), so a sustained shift keeps alerting instead of becoming the new normal.
- A week is flagged when |z| >= 3.0 for the negative or positive share.
- The first sustained alert is the first run of 2 consecutive flagged weeks.
- The standard deviation floor avoids huge z-scores from a near-flat baseline.

## Data schema

- Required: post_id, brand, text, timestamp.
- For bot detection: user_id, followers, following, account_age_days, statuses_count.
- For training and evaluation: label in {negative, neutral, positive}; is_bot (0 or 1) if available.

Account features: followers, following, follower ratio, account age, posting frequency, URL ratio, hashtag rate, mention rate, duplicate-text ratio, post count.

## SQLite tables

predictions, weekly_drift, alerts, bot_stats, model_metrics, explanations.

## Splitting and leakage

Exact duplicates are removed before splitting. The bot classifier is split by account. Sentiment models train only on posts that survived bot filtering. Near-duplicate spam is kept through preprocessing on purpose, because the duplicate ratio is a bot feature.

## Running it

See README.md. Order of start-up for a demo: local model (optional), API, dashboard.

## Access control

- Accounts and sessions live in their own SQLite file (`data/auth.db`), so rebuilding the analytics database never touches logins.
- Every `/api` route sits behind one guard (`authorize` in `api/auth.py`). Only `/api/health`, sign-in and sign-out are public. A test walks every route in the OpenAPI schema and fails if one answers without a login, so a new route cannot be left open by accident.
- A brand admin reaches a brand's routes only if that brand is on their account. The check runs on the server, not only in the interface. An explained post is matched to its brand before it is returned.
- `/api/compare` returns headline numbers for the other brands and never their alerts, explained posts, summaries or bot details. `compare.anonymize_others` shows them as Brand A, Brand B.
- Sessions use a random token in an `httpOnly`, `SameSite=Lax` cookie; only its SHA-256 hash is stored. Passwords use scrypt with a per-user salt. Five failed sign-ins lock an email for 15 minutes.

## Datasets and the drift detector

- `load_config()` uses an explicit path, else `$BRANDLENS_CONFIG`, else `config/config.yaml`. Each config names its own folders (data, models, reports and database), so the demo data and the Yelp data never overwrite each other. The accounts database is shared.
- `bot.enabled: false` keeps every post and skips the bot classifier. The API reports `bot_filter_enabled` and a `data_label` from `/api/config`, and the dashboard hides bot figures and says why. Data built from the test generator is always labelled as mock.
- The drift detector compares each week with a baseline of the previous `window` weeks that were not flagged. On pure random noise this method raises false flags, so `blip_return` is available: a flagged week followed by a normal week goes back into the baseline, and two or more flagged weeks in a row stay out, so a real shift cannot become the new normal. The Yelp config monitors calendar months (`drift.period: month`, because one chain has only tens of reviews a week) with a 24-month window and `blip_return`; the demo config keeps weekly periods and the original settings so its results do not change. In simulation a 24-month baseline gave clearly fewer false sustained alerts than a 12-month one, with the same ability to catch a real shift. The dashboard and the plain-English summaries name the period in use.
- Measured by `python -m scripts.drift_false_alarms` (300 simulated 60-week series, no real change anywhere, and a +8 point shift in negative posts at week 40):

| posts a week | setting | false flags per week | false sustained alert | real shift caught |
|---|---|---|---|---|
| 120 | original, 12 weeks | 4.6% | 20.7% | 95.0% |
| 120 | 26 weeks, `blip_return` | 1.9% | 5.7% | 90.7% |
| 300 | original, 12 weeks | 4.4% | 16.7% | 99.3% |
| 300 | 26 weeks, `blip_return` | 1.9% | 4.3% | 100.0% |

  The steadier setting costs a little sensitivity at 120 posts a week and none at 300. Flags are prompts to look, not verdicts.

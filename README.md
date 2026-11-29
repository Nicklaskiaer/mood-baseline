# Mood Baseline

A proof of concept from a DTU research project (Advanced Project in Digital Media Engineering).
It learns one person's normal sleep and activity from smartwatch and phone data, starting from an
onboarding questionnaire. When their data moves away from that baseline for several days, in a
way the person said to watch for, it sends a short plain-language message.

It is **not a diagnostic tool**. It describes changes from a person's own baseline, never names
a mood state, and has not been clinically validated.

Try the demo app (Ally) at **https://nicklaskiaer-ally.hf.space**. It replays real data day by
day after you answer the onboarding questions.

## How it works

1. **Daily features.** Raw Apple Health records become one row per day: sleep duration,
   bedtime, wake time, awakenings, sleep regularity, steps, activity timing and variability, and
   phone distance. A day counts only if the watch was worn long enough.
2. **Onboarding.** Structured answers give a typical value and spread for each feature. Free-text
   answers ("when I'm high I barely sleep") are scored with a local NLI model
   (`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`, Danish and English). They set how sensitive each
   feature is in high and low periods, and in which direction. Unanswered or vague questions fall
   back to population defaults.
3. **Baseline.** On day 0 the baseline is the questionnaire alone. Each valid day shifts weight
   towards the sensor data: λ = max(0.1, k / (k + n)), where n is the number of valid days and k
   is how many days the answer is worth. Weekdays and weekends have separate baselines, and each
   day only uses earlier days.
4. **Daily score.** Each feature gets a z-score against its baseline. Only deviations outside the
   person's tolerance band, in the expected direction, count. They are combined into a
   mania-like and a depression-like score per day.
5. **Alerts.** The scores are smoothed, and an alert fires only if the raw score crossed the
   threshold on k of the last n days (2 of 3, or 4 of 7 for slow onset), followed by a cooldown.
   Only one message covers a stretch of days, and days the user tagged (travel, exams) are
   skipped. If the user confirms a message, the episode updates the feature weights.

The full algorithm, with formulas, pseudocode, parameter choices and evaluation, is in
[docs/APPENDIX_ALGORITHM.md](docs/APPENDIX_ALGORITHM.md) (LaTeX:
[docs/appendix/appendix_algorithm.tex](docs/appendix/appendix_algorithm.tex)).

No answer or sensor data leaves the machine. The NLI model loads from the local cache only.

## Setup

Python 3.11 or newer; tested on 3.13 with the versions pinned in `pyproject.toml` and `uv.lock`.

```bash
uv sync
```

```bash
python -m pipeline download-model    # once: ~1 GB model into the Hugging Face cache
```

**Data.** Put the flattened Apple Health export at `data/raw/health_data.csv`. It needs the
columns `type, sourceName, m_startDate, m_startTime, m_endDate, m_endTime, value`, with
HeartRate, StepCount, SleepAnalysis (with sleep stages) and DistanceWalkingRunning records. The
onboarding date and device names are set in `config/pipeline.yaml`.

`data/` (except `data/personas/`) and `outputs/` are git-ignored. Health data is special-category
data under GDPR Art. 9 and must not be committed.

## Running the pipeline

| Command | What it does | Time |
| --- | --- | --- |
| `python -m pipeline run --persona sleep_sensitive` | One persona end to end: features, onboarding, baseline, daily scores, alerts and messages, figures | ~30 s |
| `python -m pipeline evaluate` | Threshold calibration, injected episodes and confounders, ablations, metrics and figures | ~3 min |
| `python -m pipeline all` | Features, `run` for every persona, `evaluate`, then the dashboard | a few min |
| `python -m pipeline dashboard` | One self-contained HTML page (`outputs/dashboard.html`) explaining every alert | seconds |
| `python -m pipeline features` / `onboard` / `baseline` | Single steps (`--help` for options) | |

The personas are `sleep_sensitive`, `activity_sensitive` and `vague` (`data/personas/`). For the
ablations, `run` also takes `--mode sr_only` or `--mode sensor_only`, and `--no-sensitivity`
(equal weight for every feature).

## Running the app

```bash
uv run python app/server.py          # then open http://127.0.0.1:8765
```

The app replays the dataset as one simulated user:

1. Answer the onboarding questions yourself, or fill them in from a persona.
2. Step forward a day at a time, or jump to the next message.
3. Look around the three tabs: **Home** shows today, **My data** shows the trends for a period
   you choose, and **Notes** holds one note per day.

Your answer to a message feeds back into the baseline. The server only listens on localhost, and
its state is kept in `outputs/app/`.

**Hosted demo.** `deploy/hf/deploy.sh <user>/<space>` uploads the app, the code and
`data/processed/features.parquet` to a Hugging Face Space. It needs `hf auth login` first. The
Docker image includes the NLI model, so scoring stays offline there too. Each browser gets its
own session (`--sessions`).

## Outputs

Everything is written to `outputs/`.

| Path | Content |
| --- | --- |
| `alerts.jsonl` | One record per alert: date, internal pattern label, score, top 3 features, message |
| `feedback.jsonl` | Replies to messages. Confirmed alerts become episodes |
| `results/<persona>.jsonl` | One result per day: z per feature, raw and smoothed scores, alerts |
| `scores/`, `baseline/` | Daily scores, and the baseline history (self-report part, sensor part, λ inputs) |
| `onboarding/<persona>.json` | The scored onboarding profile |
| `metrics/summary.md` | Evaluation results, with the detailed tables as CSV next to it |
| `figures/` | Feature overview, λ over time, baselines, scores, and `paper_*.png` for the report |
| `dashboard.html` | The interactive dashboard |

## Configuration

Every tunable number lives in `config/`. The files are validated on load, so a typo fails
loudly. Why each value was chosen is recorded in [PLAN.md](PLAN.md) and summarised in the
appendix.

| File | Content |
| --- | --- |
| `pipeline.yaml` | Cleaning, features, baseline (k, λ_min, day weights), tolerance bands, alert rule, simulation |
| `questions.yaml` | The 25 onboarding questions: wording, type, role, answer-to-value maps, NLI targets |
| `hypotheses.yaml` | The NLI sentences per feature, state and direction |
| `population_priors.yaml` | Fallback values by age group and diagnosis. Hand-set; only the weekend gaps come from the literature ([docs/LITERATURE_STATUS.md](docs/LITERATURE_STATUS.md)) |
| `messages.yaml` | Message templates per tone, wording per feature, forbidden words |

## Tests

```bash
pytest -m "not nli"     # 143 tests, ~10 s, no model needed
```

```bash
pytest                  # all 159, including the NLI scorer tests, ~1 min
```

Tests marked `realdata` are skipped when the CSV is missing. The suite covers the checks in the
project brief, among them:

- λ is 1 with no data, 0.5 at n = k, and never below λ_min.
- The day-0 baseline equals the onboarding answers exactly.
- No day ever sees later days.
- A deviation in the unexpected direction adds nothing.
- A single outlier day never fires an alert; a sustained change does.
- No message contains a state name.

## Results

These numbers come from synthetic personas on one person's real data, with injected episodes.
They show that the method separates clearly normal data from clearly deviating data. They are not
clinical performance. Details and confidence intervals are in the appendix.

- **Threshold.** 0.15, calibrated on unmodified data before any episode was scored. This gives
  at most 0.8 false alerts per 30 days for every persona.
- **Detection.** 44 % of injected episodes are detected, after a median of 5 days. The rate
  grows with time since onboarding: 27 % for episodes starting on day 3, 48 % on day 14 and
  57 % around day 65. In the first days, the baseline still rests on the questionnaire, whose
  spread is wide.
- **Blending works.** Counting only alerts that the injected episode caused, the blended
  baseline (34 %) beats self-report only (29 %) and sensor only (31 %). Sensor only looks better
  on raw detection, but more than a third of its hits are alerts that also fire with no episode.
- **Personalisation helps only when the answers match the episode.** It catches more for
  `sleep_sensitive` sleep changes and fewer for `activity_sensitive`, who said their sleep doesn't
  change. Overall the difference is not significant.
- **Travel weeks look like a high period** and usually trigger an alert; exam weeks less often.
  Tagged confounder days therefore cannot trigger alerts. This also hides a real episode during
  a tagged week.
- **Watch wear is measured but not scored.** With it in, about half the alerts said "you've
  worn your watch less".

## Limitations

- All sensor data comes from one person, and the personas' answers don't describe that person.
- The injected episodes are generic, with fixed sizes.
- The threshold is calibrated on the same data the false alerts are counted on.
- The population priors are mostly hand-set.
- There is no clinical data.

## Repository layout

```
app/               Ally web app: server.py (HTTP + JSON API), engine.py, static/ (the front end)
config/            pipeline, question, hypothesis, prior and message configuration
data/personas/     onboarding answers for the three synthetic personas (tracked)
data/raw/, data/processed/   health export and daily features (git-ignored)
deploy/hf/         Hugging Face Space: Dockerfile, deploy script
docs/              project brief, algorithm appendix, literature notes, message review
src/pipeline/      the pipeline (one module per step)
tests/             pytest suite
PLAN.md            design decisions and phase log
```

Other documents in `docs/`:

- [PROJECT_BRIEF.md](docs/PROJECT_BRIEF.md): the original brief.
- [MESSAGES_FOR_REVIEW.md](docs/MESSAGES_FOR_REVIEW.md): example messages and open questions,
  for review by a professional.
- [LITERATURE_PRIORS.md](docs/LITERATURE_PRIORS.md): the literature check of the population
  priors.
- [QUESTION_UPDATE_CHECKLIST.md](docs/QUESTION_UPDATE_CHECKLIST.md): what to change when a
  question changes.

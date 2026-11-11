# Mood Baseline MVP

A data proof of concept for a university research project (DTU, digital media engineering).
It learns one person's **personal baseline** from smartwatch and phone data plus an onboarding
questionnaire, and flags **sustained changes** from that baseline that look mania-like or
depression-like. Each alert is turned into a short plain-language message.

> **Not a diagnostic tool.** The pipeline describes changes from a person's own baseline. It never
> diagnoses or names a mood state, and its messages are checked for this. Nothing here has been
> clinically validated.

The project brief is in [`docs/PROJECT_BRIEF.md`](docs/PROJECT_BRIEF.md). Every design decision,
and the reason for it, is in [`PLAN.md`](PLAN.md).

## How it works

```
 Apple Health CSV ──► features ──► daily sleep / activity / phone / wear features + validity flags
                                          │
 onboarding answers ──► scoring ──► priors (typical values, spread) and sensitivities (which
 (data/personas/*.json)  (local NLI)      features change in high/low periods, and in which direction)
                                          │
                                          ▼
                                     baseline ── self-report blended with sensor data:
                                          │      λ = max(λ_min, k / (k + n_eff)), 1 on day 0
                                          ▼
                                     deviation ── z-scores, personal tolerance bands, daily
                                          │       mania-like and depression-like scores D
                                          ▼
                                     alerts ── smoothing, "k of the last n days", cooldown
                                          │
                                          ▼
                                     notify ── message in the person's preferred tone
                                          │    → outputs/alerts.jsonl; feedback updates sensitivities
```

- **Day 0 has no history.** Every decision on the first day rests on the questionnaire alone.
  Sensor data takes over gradually as valid days accumulate. Weekdays and weekends have
  separate baselines.
- **Free-text answers are scored locally** with a multilingual zero-shot NLI model
  (`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`; Danish and English). No answer or sensor data ever
  leaves the machine. The model loads from the local cache only.
- **Replay is offline.** The real data is replayed day by day as if it arrived live after onboarding.
  Each day's baseline uses earlier days only (no look-ahead).

## Setup

Requires Python 3.11+. Tested with Python 3.13; the exact tested versions are pinned in
`pyproject.toml` and `uv.lock`.

```bash
uv sync                                   # creates .venv with the locked versions
# or, into an existing environment:  uv pip install -e . pytest

python -m pipeline download-model         # once: ~1 GB NLI model into the Hugging Face cache
```

**Data.** Put the flattened Apple Health export at `data/raw/health_data.csv`. It needs the columns
`type, sourceName, m_startDate, m_startTime, m_endDate, m_endTime, value`, with HeartRate,
StepCount, SleepAnalysis (with sleep stages) and DistanceWalkingRunning records. The onboarding
date and device names are set in `config/pipeline.yaml` (`data:`).

`data/` (except `data/personas/`) and `outputs/` are git-ignored: health data is special-category
data under GDPR Art. 9 and must never be committed.

## Commands

| Command | What it does |
| --- | --- |
| `python -m pipeline run --persona sleep_sensitive` | **End to end for one persona:** features (rebuilt if the data or config changed) → onboarding → baseline → daily scores → alerts and messages → figures. About 30 s. |
| `python -m pipeline all` | Features, `run` for every persona, then `evaluate`. About 4 min. |
| `python -m pipeline evaluate` | Threshold calibration, injected episodes and confounders, ablations, metrics and paper figures. |
| `python -m pipeline run --persona X --mode sr_only` | Ablation: self-report-only (`sensor_only` also available); `--no-sensitivity` gives every feature equal weight. |
| `python -m pipeline features` / `onboard` / `baseline` | Single steps (`--help` for options). |

Personas: `sleep_sensitive`, `activity_sensitive`, `vague` (see `data/personas/`).

## Outputs (`outputs/`)

| Path | Content |
| --- | --- |
| `alerts.jsonl` | One record per alert: id, date, internal pattern label, score, top 3 features, message |
| `feedback.jsonl` | User replies (confirmed / not); confirmed alerts become episodes that update sensitivities |
| `results/<persona>.jsonl` | One `DailyResult` per day: z per feature, raw and smoothed scores, alerts |
| `scores/`, `baseline/` | Daily scores, and baseline history (self-report part, sensor part, λ inputs per day) |
| `onboarding/<persona>.json` | Scored onboarding profile: priors, sensitivities, settings |
| `metrics/summary.md` + `*.csv` | Evaluation: calibration, detection, delays, false alerts, ablations, confounders |
| `figures/` | Feature overview, λ over time, baselines, scores; `paper_*.png` for the paper |

## Configuration (`config/`)

| File | Content |
| --- | --- |
| `pipeline.yaml` | Every tunable number: cleaning, features, baseline (k, λ_min), bands, alert rule, simulation |
| `questions.yaml` | Question bank: wording, type (S, S+F, C, C+F), role (A–E), option → value maps, NLI targets |
| `hypotheses.yaml` | NLI sentences per feature × state × direction |
| `population_priors.yaml` | Fallbacks by age group and diagnosis. **Hand-set placeholders, not literature values.** |
| `messages.yaml` | Message templates per tone, phrasing per feature, forbidden words |

## Tests

```bash
pytest -m "not nli"     # 105 fast tests, ~10 s, no model needed
pytest                  # all 121, including the NLI scorer separation tests (~1 min)
```

The tests cover every check listed in the brief, among them:
- λ is 1 at n_eff = 0, 0.5 at n_eff = k, and never below λ_min.
- The day-0 profile equals the onboarding values exactly.
- Days without enough wear don't change the baseline.
- A deviation in the unexpected direction adds nothing to the score.
- A single outlier day never fires an alert; a sustained episode does.
- High and low example answers separate for every feature.

They also cover no look-ahead, the wording rules and feedback handling. Tests marked `realdata`
skip when the CSV is missing.

## Results in brief

Detailed numbers are in `outputs/metrics/summary.md` (regenerated by `python -m pipeline all`);
the interpretation is in the Phase 5 entry of `PLAN.md`.

- **Threshold.** The alert threshold (0.15) was calibrated on unmodified data to at most 1 false
  alert per 30 days of data for every persona, before any episode was scored.
- **Watch wear is measured but not scored** (`deviation.adherence_in_score: false`). With it in
  the score, about half the alerts on the real data said "you've worn your watch less".
- **Detection grows with time since onboarding.** It is low for episodes starting on day 3 and
  higher from day 14. In the first days the self-report spread is wide.
- **Self-report anchors early detection.** In the first days the sensor baseline rests on a
  handful of days with a wide spread. A delayed baseline (`baseline.delay_days`) did not help and
  is off. A biased self-report can also hide an episode that
  shifts in the same direction.
- **Personalisation helps only when the episode matches what the person described.**
- **Travel weeks look mania-like and often alert; exam weeks rarely do.** Days the user tags as a
  known confounder therefore cannot trigger alerts (`alerts.suppress_tagged_days: true`, a group
  decision beyond the brief). This removes most confounder alerts, but it also hides a real episode
  during a tagged week.

**Limitations.**
- One person's data, with synthetic personas whose answers do not describe that person.
- Generic injected episodes.
- 5 repeats per evaluation cell.
- Hand-set population priors.
- No clinical data.

## Open decisions for the group

- Population priors and sensitivity fallbacks should be replaced with literature values before
  any claims are made.

## Project structure

```
config/            pipeline.yaml, questions.yaml, hypotheses.yaml, population_priors.yaml, messages.yaml
data/raw/          Apple Health CSV (git-ignored, read-only)
data/processed/    features.parquet (git-ignored)
data/personas/     onboarding fixtures (tracked)
src/pipeline/      load, features, questions, scoring, onboarding, baseline, deviation, alerts,
                   notify, replay, simulate, evaluate, plots, cli, config, contracts
tests/             pytest suite (fixtures in tests/fixtures/)
outputs/           alerts, results, metrics, figures (git-ignored)
docs/              PROJECT_BRIEF.md
PLAN.md            plan, decisions and phase log
```

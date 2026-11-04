# Mood Baseline MVP — Project Brief for Claude Code

Nov 4, 2026 · @Nicklas Thorvald Kiær

## How to use this brief

You are Claude Code, helping build an MVP data pipeline for a university research project. Plan first; do not write implementation code until the plan is agreed.

1. Read the whole brief, then inspect the dataset in `data/raw/` and report what it actually contains (columns, date range, sampling rate, missingness, how many users).
2. Produce a written plan in `PLAN.md`: module breakdown, data contracts between modules, the feature list you can actually compute, test strategy, and every open question from the last section answered or flagged.
3. Wait for approval of the plan. Then build in the phases listed at the end, one phase at a time, each with tests passing before moving on.
4. Keep this brief in the repo as `docs/PROJECT_BRIEF.md` and update `PLAN.md` when decisions change.

Ground rules:

- Python 3.11+, pandas, numpy, pydantic for configs and data contracts, pytest for tests. Add libraries only when needed and say why.
- Every tunable number lives in a YAML config, never hard-coded.
- Simple and explainable beats clever. Accuracy of the scores is not the goal yet; a visible, explainable difference between clearly normal and clearly deviating data is.
- When something in this brief is ambiguous or contradicts the data, stop and ask rather than guess.

## Project context and goal

The goal is a working pipeline that learns one user's personal baseline from smartwatch and smartphone data plus an onboarding questionnaire, then flags sustained deviations that look manic-like or depressive-like.

- **Course:** group project in a digital media engineering course. The deliverable is a scientific paper; this pipeline is its data proof-of-concept. A Figma prototype and user tests (including a comparison with Monsenso) come later and are out of scope here.
- **Target users:** people with bipolar disorder or depression.
- **Core idea:** self-reported information from onboarding is deliberately mixed with sensor data to build the baseline. Self-report dominates at the start, the assumption is that no historical data is available; its weight declines as valid sensor data accumulates. Self-report is also used to judge deviations: it tells the model how strongly this specific user reacts in each signal during an episode, and in which direction.
- **Output of the MVP:** for each day, a mania-like and a depression-like deviation score, an alert decision, and a plain-language explanation naming the features that drove it.

## MVP scope

The MVP runs offline: the Kaggle data is replayed day by day as if it were arriving live after onboarding. The user has no history at onboarding, so on day 0 every decision rests on the questionnaire alone.

| In scope | Out of scope |
| --- | --- |
| Loading and cleaning the Kaggle / Apple Health CSV data | Real-time streaming from devices |
| Daily feature extraction for sleep, activity, mobility and adherence | Mobile app, backend server, user accounts |
| Onboarding answers as JSON fixtures for 2–3 synthetic personas | Collecting answers through a real UI |
| Zero-shot scoring of free-text answers to 0–1 | Training or fine-tuning any model |
| Baseline that blends self-report and sensor data | Clinical validation or diagnostic claims |
| Daily deviation scores, alert rule, explanation text | Push notifications (print or log the message instead) |
| Synthetic episode injection, evaluation, plots for the paper | Multi-user population models |

## Data sources and sensor features

The input is a public Kaggle dataset of one user's Apple Health export (CSV), placed in `data/raw/`. Claude Code must first confirm which of the features below it actually supports; any feature the data cannot provide is dropped from the MVP or simulated, and the decision is written in `PLAN.md`.

The dataset's first day is treated as the first day after onboarding. No data from before onboarding exists, and no part of the dataset may be used to pre-build the baseline.

All features are computed per day (a "day" for sleep runs noon to noon, so a night belongs to the day it ends on).

| Group | Feature | Unit | Notes |
| --- | --- | --- | --- |
| Sleep | `sleep_duration` | hours | total asleep time per night |
| Sleep | `sleep_onset` | minutes after 18:00 | avoids midnight wrap-around |
| Sleep | `wake_time` | minutes after 00:00 |  |
| Sleep | `sleep_variability` | minutes | rolling 7-day SD of sleep onset |
| Sleep | `night_awakenings` | count | only if the data has sleep stages or awake segments |
| Activity | `steps` | steps/day |  |
| Activity | `activity_timing` | hour | step-weighted mean hour of activity |
| Activity | `activity_variability` | steps | rolling 7-day SD of steps |
| Mobility (phone) | `distance`, `time_at_home`, `location_diversity`, `stops`, `routine_regularity` | various | likely not in the dataset; simulate or drop |
| Adherence | `watch_wear_hours`, `watch_worn_at_night` | hours, bool | drives which days count as valid |

Keep raw data read-only. Write cleaned daily features to `data/processed/features.parquet` with one row per date and one column per feature, plus a `valid_<group>` flag per feature group.

## Onboarding questionnaire and parameter roles

Every onboarding item has exactly one main role, and the role decides how it enters the model. Question types: **S** = structured (yes/no, multiple choice, number), **S+F** = structured plus a free-text follow-up, **C** = conversational (free text), C+F = conversational plus a follow-up.

| Item | Type | Role | How it is used |
| --- | --- | --- | --- |
| Typical sleep duration | S | A. Baseline prior | starting μ for `sleep_duration` |
| Typical bedtime / wake time | S | A. Baseline prior | starting μ for `sleep_onset`, `wake_time` |
| Normal variation in sleep | S+F | A. Baseline prior | starting σ for sleep features (regular / variable / shift-based) |
| Typical activity level | S+F | A. Baseline prior | starting μ for `steps` (category mapped to a step range) |
| Normal weekday/weekend differences | C | A. Baseline prior | starting gap between weekday and weekend baselines |
| Known early signs of depression | C | B. Sensitivity | w and direction per feature, depression |
| Known early signs of hypomania/mania | C | B. Sensitivity | w and direction per feature, mania |
| Which warning signs usually appear first | C+F | B. Sensitivity | boost w for the first-appearing features (e.g. ×1.5) |
| How quickly changes normally develop | S+F | B. Sensitivity | sets the smoothing window and persistence rule |
| Device use changes during high/low periods | C | B. Sensitivity | w for adherence and phone features |
| Current mood state | S+F | C. Data quality | days during a reported episode get low weight in the baseline |
| Current treatment (and recent changes) | S+F | C. Data quality | a recent change lowers the weight of the first weeks of data while things settle |
| Wears smartwatch every day / sleeps with it | S | C. Data quality | expected wear; low adherence keeps self-report weighted longer |
| Normally carries phone | S | C. Data quality | gates phone features |
| Things that change sleep/activity without mood change | C | C. Context | known confounders; tagged days get low weight |
| Alcohol, nicotine, recreational drugs, caffeine | S+F | C. Context | widen starting σ on the affected features |
| Age | S | D. Population prior | fallback values when an answer is missing or vague |
| Bipolar type | S | D. Population prior | fallback sensitivity weights |
| Preferred communication style | S+F | E. Notification | message tone |
| Wants to see underlying data | S | E. Notification | include numbers in the message or not |
| Wants follow-up questions on detected changes | S | E. Notification | ask "does this match how you feel?" or not |
| Who/what normally helps | C | E. Notification | suggested action in the message |

For the MVP, onboarding answers are JSON fixtures in `data/personas/<name>.json`, one file per synthetic persona. Each answer stores its question id, type, raw value and (for free text) the answer string. The question bank with ids, wording, type, role and target features lives in `config/questions.yaml`.

## Scoring free-text answers

Free-text answers become per-feature scores between 0 and 1 using a zero-shot NLI model, run locally: `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` (multilingual, so Danish and English answers both work). No training.

How it works:

1. `config/hypotheses.yaml` holds one short hypothesis sentence per feature, state and direction, e.g. `sleep_duration / mania / down`: "This person sleeps much less than usual when manic." Write both directions for each feature.
2. Split the answer into sentences. For each hypothesis, take the highest entailment probability over the sentences.
3. For each feature and state: `p_down` and `p_up` are the two directional scores. The sensitivity score is `a = max(p_down, p_up)`, the direction is `s = -1` if `p_down > p_up` else `+1`, and the answer confidence is `c = |p_down - p_up|`.
4. Only score features the question is mapped to in `config/questions.yaml`. Unmapped features stay `null`, never 0.5.

Structured answers skip the model: `config/questions.yaml` maps each option directly to a value (e.g. "shift-based" → starting sleep SD of 120 min) with confidence `c = 1`.

The scorer sits behind a small interface, `score(question_id, answer) -> dict[feature, Score | None]`, so it can later be swapped for an LLM-based scorer without touching the rest of the pipeline. Sanity test: hand-written clearly-high and clearly-low answers per feature must separate (mean high score above mean low score by a margin set in config).

## Baseline model

The baseline for each feature is a blend of the self-reported prior and the sensor data, where the self-report share falls as valid days accumulate. Weekday and weekend get separate baselines, each with its own count of valid days.

**Day 0: no historical data.** Build the model on the assumption that a new user has no sensor history. At onboarding n\_eff = 0, so λ\_f = 1 for every feature and the whole profile comes from the questionnaire: μ\_f = SR\_f, σ\_f = SR\_σ,f, plus the sensitivities, directions and bands from the answers. Deviation scoring and alerts run from the first incoming day against this self-report baseline, and sensor data takes over gradually through λ.

Every feature therefore needs a day-0 value and spread: from an answer where one exists, otherwise from the population default. Because a self-report baseline is least certain on day 0, the spread used for z-scores includes the uncertainty of the mean (config switch, on by default):

```latex
\sigma_{f,\text{eff}}^2 = \sigma_f^2 \left(1 + \frac{1}{k_f + n_{\text{eff}}}\right)
```

**Level (mean).** For feature f:

```latex
\mu_f(n) = \lambda_f(n)\, SR_f + \big(1-\lambda_f(n)\big)\, \bar{x}_f
```

**Self-report share.** It starts at 1 and decays with the effective number of valid days, with an optional floor:

```latex
\lambda_f(n) = \max\left(\lambda_{\min},\; \frac{k_f}{k_f + n_{\text{eff}}}\right), \qquad k_f = k_{\text{base}} \cdot r_f \cdot c_f
```

- SR\_f = self-reported value; x̄\_f = robust mean (median) of valid sensor days.
- k\_f = how many days of data the self-report is worth. r\_f = item reliability (config), c\_f = answer confidence.
- Starting values: bedtime/wake k = 10, sleep duration k = 7, sleep variation k = 5, activity level k = 3. λ\_min = 0.1, switchable to 0.

**Spread.** Same blend on the variance; the sensor part uses a robust estimate (1.4826 × MAD):

```latex
\sigma_f^2(n) = \lambda_f(n)\, SR_{\sigma,f}^2 + \big(1-\lambda_f(n)\big)\, s_f^2
```

**Effective valid days.** Each day d gets a weight between 0 and 1; only weighted days count towards n\_eff and the sensor mean:

```latex
n_{\text{eff}} = \sum_d v_d, \qquad v_d = \text{wear}_d \cdot \text{state}_d \cdot \text{context}_d
```

- wear\_d: 0 if the watch was not worn enough that day (threshold in config; night wear required for sleep features).
- state\_d: low weight while the user reports or is confirmed to be in an episode.
- context\_d: low weight on days tagged with a known confounder (exams, travel, illness) and during a settling period after a recent treatment change.
- Substance and caffeine answers widen SR\_σ on the affected features instead of changing day weights.
- No historical data exists at onboarding: n\_eff starts at 0, and every counted day arrives after onboarding.

**Missing self-report.** If an answer is missing or c\_f is very low, fall back to a population default chosen by age group and bipolar type (`config/population_priors.yaml`, hand-set for the MVP).

Store the self-report part, the sensor part and λ separately for every feature and day. They are combined only at runtime, so the evaluation can run sensor-only, self-report-only and blended versions on the same data.

## Deviation scoring and alert rule

Each day gets two scores, mania-like and depression-like. Only deviations that leave the user's personal tolerance band in the direction the user said to expect count.

**1. Standardised deviation** against the blended baseline (weekday or weekend):

```latex
z_{f,t} = \frac{x_{f,t} - \mu_f}{\sigma_f}
```

**2. Sensitivity per feature and state.** Several questions can inform one feature; combine them, weighted by question reliability r\_q and answer confidence c\_q:

```latex
w_f^{S} = \frac{\sum_q r_q\, c_q\, a_q}{\sum_q r_q\, c_q}, \qquad S \in \{M, D\}
```

If the total confidence is below a config threshold, use the population default instead. Multiply w by the "appears first" boost where it applies.

**3. Personal tolerance band.** Sensitive features get a narrow band, insensitive ones a wide band (defaults τ\_min = 1.5, τ\_max = 3):

```latex
\tau_f = \tau_{\max} - (\tau_{\max} - \tau_{\min})\, w_f
```

**4. Daily score per state.** s\_f is the expected direction (+1 or −1) for that state:

```latex
D_t^{S} = \frac{\sum_f w_f^{S} \cdot \max\big(0,\; s_f^{S}\, z_{f,t} - \tau_f\big)}{\sum_f w_f^{S}}
```

**5. Sensitivity updates from episodes.** Sensitivity weights do not fade with ordinary days. They update only with confirmed episodes m (k\_w ≈ 2), where ŵ\_f is the observed normalised deviation of feature f during those episodes. In the MVP m is normally 0; implement the function and test it with synthetic confirmed episodes.

```latex
w_f(m) = \frac{k_w\, w_f^{SR} + m\, \hat{w}_f}{k_w + m}
```

**6. Alert rule.** Smooth each score with an EWMA. The window comes from "how quickly changes develop": hours/days → short window and alert when above threshold on 2 of the last 3 days; weeks → longer window and 4 of the last 7 days. Fire at most one alert per state per cooldown period (config). Each alert records the top three contributing features with their z-scores and the direction.

## Notification layer

In the MVP an alert is a generated message written to the log and to `outputs/alerts.jsonl`; nothing is sent to a device.

- **Content:** what changed, in plain words and the user's own terms, e.g. "You've slept about 2 hours less than usual for 4 nights." Name at most three features.
- **Personalisation (role E):** tone from "preferred communication style", numbers included only if the user wants to see underlying data, a closing check-in question only if they want follow-ups, and a suggestion drawn from "who/what normally helps".
- **Wording rules:** never diagnose or name a state ("you may be manic" is not allowed); describe the change and invite reflection. Templates live in `config/messages.yaml`.
- **Feedback hook:** every alert gets an id, and the user's reply (confirmed / not confirmed) is stored. Confirmed alerts become the episodes that update sensitivity weights.

## Architecture, repo structure and config

&#91;embedded content: pipeline · data and onboarding into one baseline profile\]

Sensor features and scored onboarding answers both feed one baseline profile; deviation scoring compares each new day against it, and confirmed alerts flow back to update the sensitivity weights. Role E answers (communication preferences) go straight to the notification step.

```
mood-baseline/
├── config/
│   ├── pipeline.yaml           # k values, λ_min, τ, thresholds, windows, caps
│   ├── questions.yaml          # id, wording, type, role, target features, option maps
│   ├── hypotheses.yaml         # NLI sentences per feature × state × direction
│   ├── population_priors.yaml  # fallbacks by age group and bipolar type
│   └── messages.yaml           # notification templates
├── data/
│   ├── raw/                    # Kaggle CSV, read-only
│   ├── processed/              # features.parquet
│   └── personas/               # onboarding fixtures (JSON)
├── src/pipeline/
│   ├── load.py  features.py  onboarding.py  scoring.py
│   ├── baseline.py  deviation.py  alerts.py  notify.py
│   ├── simulate.py  evaluate.py  plots.py
│   └── cli.py                  # python -m pipeline run --persona <name>
├── tests/
├── outputs/                    # alerts.jsonl, metrics, figures/
├── docs/PROJECT_BRIEF.md
└── PLAN.md
```

**Data contracts** (pydantic models, the only things passed between modules):

- `DailyFeatures`: date, one value per feature, `valid_<group>` flags, wear hours.
- `Score`: value a (0–1), direction s (+1/−1), confidence c, source question id.
- `FeatureProfile`: per feature and day type, the self-report part (SR, SR\_σ, k), the sensor part (x̄, s, n\_eff), λ, w and s per state, τ.
- `DailyResult`: date, z per feature, D^M and D^D raw and smoothed, alert flag, top contributing features.

The pipeline replays the data one day at a time: on each day the profile is rebuilt from days before it only, so there is no look-ahead.

## Testing and evaluation

The dataset almost certainly has no labelled episodes, so evaluation is built on synthetic personas and injected episodes with known start and end dates.

**Synthetic personas** (`data/personas/`), each a full set of onboarding answers:

| Persona | Profile | What it should show |
| --- | --- | --- |
| `sleep_sensitive` | Sleep drops sharply in mania, oversleeps in depression; fast onset (days) | Sleep-driven alerts fire early |
| `activity_sensitive` | Activity and mobility change most; sleep stable; slow onset (weeks) | Activity-driven alerts, longer window |
| `vague` | Mostly "not sure" answers, low confidence | Falls back to population defaults; slower, less specific alerts |

**Episode injection** (`src/pipeline/simulate.py`): take a stable stretch of the real data and modify it, e.g. a mania-like episode = sleep −2 h and onset 90 min later plus steps +40% for 5–10 days, ramping in over 2–3 days; a depression-like episode = sleep +1.5 h, steps −50%, later wake time for 10–21 days. Magnitudes and ramps live in config. Also inject non-mood confounders (a travel week, an exam week) to test false alarms.

**Unit tests (pytest):**

- λ equals 1 at n\_eff = 0, equals 0.5 at n\_eff = k, never drops below λ\_min.
- On day 0 the profile equals the onboarding-derived values exactly (λ = 1), and the pipeline produces scores and can alert without any sensor history.
- Days with wear\_d = 0 do not change the baseline.
- A deviation in the unexpected direction adds nothing to D.
- Scorer: clearly-high and clearly-low example answers separate for every feature.
- Alert rule: a single outlier day never fires; a sustained injected episode does.

**Evaluation metrics** per persona and episode type: detection rate, days from episode start to first alert, false alerts per 30 days (on unmodified data and on confounder weeks). Report each by how long after onboarding the episode starts (e.g. day 3, 14 and 60).

**Ablations for the paper:** run the same data and episodes with sensor-only, self-report-only and blended baselines, and with sensitivity weights on and off. Sensor-only cannot score before it has data, so it starts after a warm-up of valid days (config); the first weeks it misses are exactly what the self-report baseline covers. Report the metrics side by side.

**Plots** (`outputs/figures/`): λ over time for one persona; one feature's raw values with baseline and tolerance band; D^M and D^D over time with injected episodes shaded and alerts marked.

## Constraints

- **Not a diagnostic tool.** Code, messages, README and paper wording describe changes from a personal baseline, never a diagnosis. Diagnostic claims would bring in EU medical device rules (MDR).
- **Privacy.** Mood, treatment and substance answers are health data under GDPR (Article 9). All scoring runs locally; no answers or sensor data go to external APIs. Real participant data (the later trial period) stays out of git: add `data/` (except `data/personas/`) and `outputs/` to `.gitignore`.
- **Reproducibility.** Fixed random seeds for simulation, pinned dependencies, and one command that runs the whole pipeline end to end from config.

## Phased plan and open questions

Build in this order. Each phase ends with passing tests and a short note in `PLAN.md` on what was decided.

1. **Phase 0 — Plan.** Inspect the dataset, confirm the feature list, write `PLAN.md`, answer or flag the open questions below. No implementation code.
2. **Phase 1 — Data and features.** Loader, cleaning, daily features, validity flags. Plot each feature over the full period to sanity-check.
3. **Phase 2 — Onboarding.** Question bank, persona fixtures, structured-answer mapping, NLI scorer with its separation test.
4. **Phase 3 — Baseline.** Day-0 profile from onboarding alone, then blended μ and σ, day weights, n\_eff, population fallback. λ-over-time plot.
5. **Phase 4 — Deviation and alerts.** z-scores, sensitivities, bands, D^M and D^D, smoothing, alert rule, explanation messages.
6. **Phase 5 — Simulation and evaluation.** Episode and confounder injection, metrics, ablations, figures for the paper.
7. **Phase 6 — Wrap-up.** One-command run (`python -m pipeline run --persona sleep_sensitive`), README, cleaned configs.

**Open questions to resolve in Phase 0:**

- Which features does the Kaggle dataset actually support, and for how many days? Is there any phone mobility data at all? Which features have no matching onboarding question and therefore need a population default on day 0?
- Are the early-warning-sign questions asked separately for mania and depression? (Assumed yes.)
- Are all sensitivity items markers (a feature changes when mood changes) rather than triggers (mood follows a feature change)? (Assumed markers; triggers would need a time lag.)
- Keep λ\_min = 0.1 so self-report never vanishes, or let it decay to 0?
- Starting values for r\_q, k\_base, τ\_min, τ\_max, alert thresholds and cooldown: propose defaults with a one-line justification each.
- Day boundary for sleep (noon to noon assumed) and the minimum wear hours for a valid day.

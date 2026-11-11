# Mood Baseline MVP: Plan

Status: **Plan approved 2026-11-04 (all proposals in §2 and §7 accepted). All phases (0–6) done.** See `README.md` for how to run it.
Brief: `docs/PROJECT_BRIEF.md`.

---

## 1. What the dataset contains

File: `data/raw/health_data.csv` (178 MB, 1,072,129 records). It is a flattened Apple Health export from **one person**, with one row per HealthKit record: `type, sourceName, unit, start/end/creation date+time, timezone, value, device`.

- **Sources:** a **Zepp (Amazfit) watch** and an **iPhone**.
- **Timezone:** always `+0530`, so there are no timezone jumps from travel.
- **Date range:** 2022-09-28 to 2025-07-11 (1,018 calendar days). Steady watch use starts in **March 2023**; from Oct 2022 to Feb 2023 there is only scattered heart rate.

| Type | Records | Source | Use |
| --- | --- | --- | --- |
| HeartRate | 844,509 | watch | **wear detection** (about 1 sample/min when worn); 10,188 duplicate timestamps to remove |
| StepCount | 20,452 / 16,799 | watch / phone | steps per 10-min block (watch) or about 6-min block (phone) |
| SleepAnalysis | 8,566 / 2,351 | watch / phone | watch: stages `AsleepCore/Deep/REM`, `Awake`, `InBed`; phone: `InBed` only (schedule-based, ignored) |
| DistanceWalkingRunning | 16,796 | phone | possible phone mobility feature |
| ActiveEnergy, BasalEnergy, WalkingSpeed/StepLength/Asymmetry/DoubleSupport, FlightsClimbed, HeadphoneAudio | 1k–42k each | mixed | not used in the MVP |
| RestingHR, BodyMass, BMI, Height, SpO₂ | < 40 each | — | not used |

**Sampling and coverage:**

- **Wear is irregular.** Of 1,018 days, 304 have no heart rate at all, and only 335 have heart rate in ≥ 18 of 24 hours. On days the watch was worn, the median is 592 HR minutes.
- **Best stretch:** 2023-03-26 to 2023-07-13, about 110 days with ≥ 10 h of HR on about 95 of them. A second good stretch runs 2025-05-12 to 2025-07-11 (53 of 61 days).
  - Mid-2023 to early 2025 is sparse: 0–15 well-worn days per month.
- **Sleep:** 421 nights from the watch.
  - Segments are 1-minute-resolution stage blocks under an `InBed` envelope, and `Awake` segments exist, so `night_awakenings` is possible.
  - After merging stage blocks into sessions, the main night starts around **00:00–02:00** and ends around **06:00–09:00**, with a median of about 5.7 h asleep. This person sleeps late and short.
  - 59 short sessions (< 3 h) exist. Most start around 23:00–01:00, which suggests nights split in two by a gap rather than daytime naps.
- **Steps:** watch and phone both write steps, and on the 650 days with both, their totals are almost identical (median ratio 1.02). Summing them would double-count, so **one source must be chosen**.
- **Privacy:** `sourceName` contains a first name ("…'s iPhone"). The loader maps sources to `watch` / `phone`, so the name never reaches the processed data.

## 2. Data decisions

**History:** the first file (`unclean_smartwatch_health_data.csv`) had no timestamps and no single user, so it could not be used. The Fitbit dataset was chosen next, then replaced by this Apple Health export (2026-11-04). The loader still goes through a small internal format (timestamped sleep segments and timestamped samples), so another source only needs a new adapter.

Proposed decisions (**need approval**):

1. **Onboarding date ≠ first row of the file.**
   - The file starts with 5 months of near-empty data. Treating 2022-09-28 as onboarding would make the first months all invalid days, and the "episode at day 3/14/60" evaluation would land on missing data.
   - Proposal: a configurable `onboarding_date`, default **2023-03-26**. Everything before it is discarded, never used for the baseline, so the brief's "no history at onboarding" rule still holds.
   - The replay runs to the end of the file (2025-07-11). The long sparse period then tests how the pipeline handles low adherence and how many false alarms it raises over time.
2. **Steps come from the watch only.** This avoids double counting and ties steps to the wear signal. Phone steps are used only to tell whether the phone was carried that day.
3. **Sleep comes from the watch only.** Phone `InBed` comes from a bedtime schedule, not from measurement.
4. **Wear detection from heart rate.**
   - Consecutive HR samples ≤ 10 min apart count as continuous wear, and `watch_wear_hours` is the total.
   - `watch_worn_at_night` = ≥ 4 h of wear between 22:00 and 10:00.
5. **Sleep sessions.**
   - Asleep segments with gaps < 90 min are merged into one session.
   - A night = all sessions **starting** between 18:00 and 08:00, assigned to the noon-to-noon window they start in (named by the date it ends on). This matches the brief's "a night belongs to the day it ends on". Onsets here run 20:00–07:00 and some wake times are after 12:00, so assigning by onset avoids splitting a night at noon.
   - Daytime sleep is ignored.
   - `sleep_duration` = total asleep minutes in the night's sessions, `sleep_onset` = first asleep minute, `wake_time` = last asleep minute.
   - `night_awakenings` = number of `Awake` segments plus gaps of ≥ 5 min between sessions.

## 3. Feature list

| Feature | Supported? | How | Day-0 source |
| --- | --- | --- | --- |
| `sleep_duration` | yes | watch sleep stages | Q: typical sleep duration |
| `sleep_onset` (min after 18:00) | yes | first asleep minute | Q: typical bedtime |
| `wake_time` (min after 00:00) | yes | last asleep minute | Q: typical wake time |
| `sleep_variability` | yes | 7-day SD of onset, needs ≥ 4 valid nights in the window | Q: normal sleep variation (μ); **σ from population default** |
| `night_awakenings` | yes | `Awake` segments + gaps | **population default** |
| `steps` | yes | watch steps, daily total | Q: typical activity level |
| `activity_timing` | yes | step-weighted mean hour (10-min blocks) | **population default** |
| `activity_variability` | yes | 7-day SD of steps, needs ≥ 4 valid days | **population default** |
| `watch_wear_hours`, `watch_worn_at_night` | yes | from HR (decision 4); gate validity and are also features for "device use changes" | Q: wears watch every day / sleeps with it |
| `distance` (phone) | yes | iPhone `DistanceWalkingRunning`, daily km; valid only if the phone was carried (phone steps > 0) | **population default**, scaled from the activity answer |
| `time_at_home`, `location_diversity`, `stops`, `routine_regularity` | **no** (no GPS) | **dropped**, not simulated: simulated mobility would only contain what we inject | — |

**Features with no onboarding question** (they need a population default on day 0): `night_awakenings`, `activity_timing`, `activity_variability`, `distance`, the σ of `sleep_variability`, and the σ of most features where the answer only gives a mean.

**"Normally carries phone"** now has a purpose: it gates `distance`.

## 4. Module breakdown

| Module | Responsibility | Input → Output |
| --- | --- | --- |
| `load.py` | source adapter, cleaning, type fixes | raw files → `SleepSegments`, `MinuteSamples` (internal tables) |
| `features.py` | daily features, validity flags, wear | internal tables → `list[DailyFeatures]` → `features.parquet` |
| `onboarding.py` | load question bank and persona JSON, validate, map structured answers | YAML + JSON → `list[Answer]` |
| `scoring.py` | `Scorer` protocol; `StructuredScorer`, `NLIScorer` | `(question_id, answer)` → `dict[feature, Score \| None]` |
| `baseline.py` | SR part, sensor part, λ, day weights, n_eff, population fallback | answers + past `DailyFeatures` → `FeatureProfile` |
| `deviation.py` | z, w, s, τ, D^M and D^D, episode-based weight update | `DailyFeatures` + `FeatureProfile` → `DailyResult` (raw) |
| `alerts.py` | EWMA, k-of-n rule, cooldown, top-3 contributors | `DailyResult` series → `DailyResult` with alert flags |
| `notify.py` | message templating, `alerts.jsonl`, feedback storage | alert + role-E answers → message |
| `simulate.py` | episode and confounder injection (seeded) | `DailyFeatures` + episode spec → modified features + ground truth |
| `evaluate.py` | metrics, ablations | results + ground truth → metrics tables |
| `plots.py` | the three paper figures | results → PNG/PDF |
| `cli.py` | `python -m pipeline run --persona X` | config → everything |

**Note on injection:** episodes are injected at the **daily-feature level** (after `features.py`). This is simpler, matches how the brief states the magnitudes, and keeps simulation separate from parsing.

## 5. Data contracts (pydantic)

```text
DailyFeatures   date, day_type (weekday/weekend), one optional float per feature,
                valid_sleep, valid_activity, valid_adherence, wear_hours, worn_at_night,
                tags: list[str]   # confounder tags (from simulation or user)

Score           value a ∈ [0,1], direction s ∈ {-1,+1}, confidence c ∈ [0,1], question_id

FeatureProfile  feature, day_type, date_built,
                sr: (SR, SR_sigma, k, source: "answer" | "population"),
                sensor: (x_bar, s, n_eff),
                lam, sigma_eff,
                per state M/D: (w, s, tau, w_source)

DailyResult     date, z: dict[feature, float|None],
                D_M_raw, D_D_raw, D_M_smooth, D_D_smooth,
                alert_M, alert_D, top_features: list[(feature, z, direction)]
```

**No look-ahead:** the profile for day t is built only from days < t. A test checks this by changing day t's data and confirming that day t's profile does not change.

**Ablations:** SR, sensor and λ are stored separately, so `baseline_mode ∈ {blended, sr_only, sensor_only}` is a runtime switch.

## 6. Configuration

All tunable numbers go in `config/pipeline.yaml`, validated by a pydantic model so typos fail loudly. The other config files are the ones the brief names: `questions.yaml`, `hypotheses.yaml`, `population_priors.yaml` and `messages.yaml`.

### Proposed defaults (answers to the open question on starting values)

| Parameter | Default | Justification |
| --- | --- | --- |
| r_q (reliability) by type | S 1.0, S+F 0.9, C+F 0.8, C 0.7 | Structured answers are the least ambiguous. Free text goes through an imperfect NLI step. |
| k_base per feature | onset/wake 10, duration 7, sleep variation 5, steps 3, others 3 | Brief values. "Others" uses the lowest value because those features fall back to population priors, which deserve the least trust. |
| λ_min | 0.1 (ablation: 0) | See §7. |
| σ_eff uncertainty term | on | Brief default. Without it, day-0 z-scores are overconfident. |
| τ_min / τ_max | 1.5 / 3.0 | Brief values. 1.5 SD is unusual but common; 3 SD is rare under normal data. |
| "Appears first" boost | ×1.5, w capped at 1 | Brief value. The cap keeps w a valid weight. |
| Min total confidence Σ r·c for w | 0.3 | Below this, the answer is close to "not sure", so use the population prior. |
| Min answer confidence c for SR | 0.2 | Same reasoning for baseline priors. |
| EWMA α: fast / slow onset | 0.5 / 0.25 | Fast ≈ 3-day span reacts within days; slow ≈ 7-day span suits episodes that build over weeks. |
| Persistence rule: fast / slow | 2 of 3 / 4 of 7 days | Brief values. |
| Alert threshold on smoothed D | 0.2, calibrated in Phase 5 | Rough estimate: a brief-sized mania episode gives D ≈ 0.3–0.5 for a sleep-sensitive persona. The final value is set on unmodified data to target ≤ 1 false alert per 30 days, then frozen before episodes are evaluated. |
| Cooldown per state: fast / slow | 7 / 14 days | Avoids repeat alerts within one episode. |
| k_w (episode update) | 2 | Brief value. Two confirmed episodes count as much as the self-report. |
| Day weights: in reported episode / confounder tag / treatment settling | 0.2 / 0.3 / 0.5 | Down-weighted, not zero, so a long reported episode doesn't freeze learning completely. |
| Treatment settling period | 28 days | Typical period for medication changes to stabilise. |
| Substance σ widening | ×1.25 per relevant substance on affected features, capped at ×1.5 | Simple and explainable. |
| Sensor-only warm-up | 7 valid days | Smallest window that covers a full week. |
| Scorer separation margin | 0.3 | Mean high − mean low entailment. Lower than this, the NLI step is not adding real information. |
| Random seed | 42 | Reproducibility. |

## 7. Open questions from the brief

| Question | Answer / proposal |
| --- | --- |
| Which features does the dataset support, for how long, any phone mobility? | Every watch feature plus phone `distance`. No GPS, so the other mobility features are dropped. About 110 well-covered days from the proposed onboarding date, then about 2 years of irregular wear (§1–3). |
| Which features need a population default on day 0? | `night_awakenings`, `activity_timing`, `activity_variability`, the σ of `sleep_variability`, and any feature whose answer is missing or vague (§3). |
| Early-warning-sign questions asked separately for mania and depression? | **Yes, as assumed.** The question bank has separate items, and each maps to one state. |
| Markers or triggers? | **Markers, as assumed.** Same-day z-scores, no time lag. Triggers are noted as future work. |
| λ_min = 0.1 or 0? | **Keep 0.1.** The self-report anchors the baseline so it can't slowly drift into a long low-grade episode and treat it as normal. It also keeps the user's own account in the model, which is the paper's point. λ_min = 0 runs as an ablation. |
| Defaults for r_q, k_base, τ, thresholds, cooldown | See §6. |
| Day boundary and minimum wear | Sleep: noon to noon, with nights assigned by onset (§2, decision 5). Activity: midnight to midnight. A day is valid for activity at ≥ 10 h of HR-based wear; the median on worn days is about 10 h, so 10 h keeps roughly the better half of worn days. A day is valid for sleep at ≥ 4 h of wear between 22:00 and 10:00 plus at least one night session of ≥ 3 h. |

### Additional ambiguities found in the brief (need a decision)

1. **Weekday/weekend gap from a conversational answer.** NLI produces 0–1 scores, not minutes or steps. Proposal: NLI scores "big difference" vs "no difference" per feature, and the score scales a configured maximum gap (e.g. sleep onset +60 min and wake +90 min on weekends at a = 1). Weekend baselines also see only about 2/7 of the valid days, so they converge much more slowly. *Alternative: make this a structured item.*
2. **z uses σ_f or σ_eff?** Step 1 of the deviation section writes σ_f, while the baseline section says z uses σ_eff. Proposal: use σ_eff (switch on by default), and σ_f when it is off.
3. **k_f formula vs per-feature k values.** Proposal: the listed numbers (10/7/5/3) are per-feature k_base, and k_f = k_base,f · r_f · c_f.
4. **Where the persistence rule applies.** Proposal: on the smoothed score (above threshold on 2 of 3 days).
5. **Which onset speed decides the window when a persona is "days" for mania but "weeks" for depression?** Proposal: the window is set per state, if the question is asked per state; otherwise one shared window.
6. **Simulated feedback.** In the offline replay, an alert counts as "confirmed" if it falls inside an injected episode (config switch, default off for the main metrics so the weights stay fixed). This needs agreement because it changes w during evaluation.
7. **Extra signals** (heart rate, energy, walking metrics, headphone audio) are outside the brief's feature list. Proposal: use heart rate only for wear detection; ignore the rest in the MVP. Resting HR could be future work.

## 8. Test strategy

- **Unit tests (pytest):** every test listed in the brief, plus:
  - Contract validation: bad persona JSON fails with a clear error.
  - No look-ahead (§5).
  - Feature extraction on small hand-built fixtures with known answers (e.g. a night from 23:30 to 07:00 gives onset 330, wake 420, duration 7.5).
  - Unmapped features stay `None`, never 0.5.
  - Population fallback triggers when c is below the threshold.
  - `w(m)` episode update with synthetic confirmed episodes.
  - Cooldown blocks a second alert.
  - Message wording never contains state names (a forbidden-word test: manic, mania, depressed, depression, bipolar, episode).
- **NLI tests** are marked `@pytest.mark.nli` because they download about 1 GB of model weights once. The fast suite runs without them; CI and phase gates run everything.
- **Phase gate:** each phase ends with all tests green and a short note added to §10.

## 9. Environment and dependencies

- Python 3.11+ (the machine has 3.13). Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`. Day to day, the project is installed in editable mode into the user's existing venv `~/pyscratch/.venv` with `uv pip install -e .`. `uv sync` is **not** used on that venv, because it would remove its other packages. That venv already has torch and transformers for Phase 2.
- Core: pandas, numpy, pydantic, pyyaml, pyarrow (for parquet), pytest, matplotlib (paper figures).
- Phase 2: `transformers`, `torch` (CPU) and `sentencepiece` for the local NLI model. Weights are downloaded once from Hugging Face; no answers or sensor data leave the machine.
- `.gitignore`: `data/` except `data/personas/`, plus `outputs/`. There is no git repository yet; I will run `git init` in Phase 1 unless told otherwise.

## 10. Phase log

- **Phase 0 (2026-11-04):** the first CSV turned out unusable (no timestamps, no single user). The user replaced it with a one-person Apple Health export (Zepp watch + iPhone), which was profiled (§1). Drafted the plan and copied the brief to `docs/PROJECT_BRIEF.md` (the original is still in the repo root and can be deleted). **Waiting on:** approval of the data decisions in §2 (especially the onboarding date) and the ambiguities in §7.
- **Phase 1 (2026-11-04): data and features.** Built `config.py`, `contracts.py` (`DailyFeatures`), `load.py`, `features.py`, `plots.py` and `cli.py`. 21 tests pass, including 4 on the real file (skipped if the file is missing). Run with `python -m pipeline features`; it writes `data/processed/features.parquet` (839 days, 2023-03-26 to 2025-07-11) and `outputs/figures/features_overview.png`.
  - **Valid days:** sleep 310, activity 478, mobility 832, adherence 839. In the first 110 days: sleep 92, activity 95.
  - **Decision: overlapping watch step records.** 44 watch step records are longer than 10 min and overlap the regular 10-min blocks (workout summaries). They are dropped to avoid double counting (`step_block_max_s`).
  - **Decision: step sync gaps.** On 2023-05-31 to 06-10 the watch logged heart rate but no steps or sleep, while the phone shows 4–9 km walked per day. A day is therefore only valid for activity if the watch logged at least one step record; wear time alone is not enough.
  - **Decision: awakenings.** Awakenings are counted as gaps of ≥ 1 min between asleep segments, including gaps between merged sessions. Consecutive segments are 1 s apart in the export, and a 1-min `Awake` record shows up as a 61 s gap.
  - **Observed:** from Dec 2024 to Mar 2025 the watch was worn about 14 h/day but not at night, so activity is valid and sleep is not. Bedtime is later and steps are lower on weekends (median onset 486 vs 439 min after 18:00; 4,100 vs 6,854 steps), which supports separate weekday/weekend baselines.
  - **Known limitation:** a night where the watch was worn but recorded no sleep is treated as missing, not as "no sleep". A watch that fails to record looks the same as a night without sleep, so the MVP cannot tell them apart.
- **Phase 2 (2026-11-04): onboarding.**
  - **Built:**
    - `config/questions.yaml`: 25 items across roles A–E.
    - `config/hypotheses.yaml`: sets mania, depression, weekend and first_signs.
    - `data/personas/` with 3 personas.
    - Code: `questions.py` (bank and hypothesis models), `scoring.py` (`NLIScorer`), `onboarding.py` (answers → `OnboardingProfile`).
    - Contracts: `Answer`, `Persona`, `Score`, `PriorValue`, `OnboardingSettings`, `OnboardingProfile`.
    - CLI: `python -m pipeline onboard --persona X` and `download-model`.
    - Tests: 61 passing. 45 fast tests use a scripted fake model; 16 marked `nli` use the real model (about 1 min).
  - **Deviation from the brief: scorer return type.** The interface is `score(question_id, answer) -> {hypothesis_set: {feature: Score | None}}`, one level deeper than the brief, because some items score more than one set. It is still one swappable method.
  - **Deviation from the brief: device use split.** "Device use changes" is two questions, `device_use_high` and `device_use_low`. Hypotheses that name the state ("when my mood is high …") did not work: the model mixed up high and low periods (e.g. a "depressed" answer scored 0.83 on the high-mood sentence). Every sensitivity question is now asked per state, and hypotheses do not name the state.
  - **Deviation from the brief: watch questions.** "Wears smartwatch every day / sleeps with it" is two S items, one per behaviour.
  - **Decision: onset speed.** It is a single shared question, so there is one smoothing window for both states (§7, ambiguity 5).
  - **Decision: weekend gap.** `weekend_gap = (p_up − p_down) · max_gap = s · c · max_gap`, with confidence c; max gaps are in `pipeline.yaml`. A "no difference" answer gives no gap, and so does an answer that is ambiguous about the direction. (In Phase 3 this replaced `s · a · max_gap`, which turned an ambiguous answer into a full +1.5 h gap.)
  - **Decision: first-appearing signs.** The answer is scored against the directional sets and a direction-free `first_signs` set ("How much I sleep changes first."). Any feature with a ≥ 0.5 in any set is boosted in both states. Recall is good but precision is low ("I sleep less" also flags night awakenings and sleep regularity). This is acceptable because the boost multiplies an existing w: features the early-signs answers rated low stay low.
  - **Decision: privacy.** The model loads with `local_files_only: true`, so scoring never touches the network. `download-model` is the only online step.
  - **Hypothesis wording findings** (from separation tests on mDeBERTa):
    - Comparative wording ("… much later than usual") leaks between sleep features. Concrete wording ("I go to sleep late at night") does not.
    - "On weekends I …" works; "… than on weekdays" confuses the direction.
    - Clock times ("until four in the morning") are handled poorly.
    - "I wear my watch all the time" was entailed by "my watch use doesn't change", so the "up" sentence is now "I start wearing my watch more". As a result, an increase in watch wear is barely detectable.
  - **Separation result:** every feature in the mania/depression and weekend sets separates by ≥ 0.3 (margin in config) with the correct direction, including Danish examples. The personas behave as intended:
    - `activity_sensitive`: steps, distance and activity variability are ≥ 0.95 with the correct sign; sleep is ≤ 0.2.
    - `sleep_sensitive`: sleep features dominate.
    - `vague`: every score is < 0.2, so Phase 3 will fall back to population defaults.
  - **Known leakage:** in `sleep_sensitive`, the depression answer ("I stay in bed late") also raises sleep onset (0.77). The scores are explainable but not precise; per the brief, a visible difference matters more than accuracy here.
- **Phase 3 (2026-11-04): baseline.**
  - **Built:**
    - `config/population_priors.yaml`: hand-set means/SDs/weekend gaps by age group, plus sensitivity fallbacks by diagnosis for Phase 4.
    - `baseline.py`: self-report part, day weights, sensor part, replay history, and `combine(mode)` for blended / sr_only / sensor_only.
    - Contracts: `SelfReportPart`, `SensorPart`, `FeatureProfile` (`sensitivity` is left empty until Phase 4).
    - CLI: `python -m pipeline baseline --persona X` writes `outputs/baseline/<persona>.parquet` (SR part and sensor part per date × feature × day type) plus `lambda_<persona>.png` and `baseline_sleep_duration_<persona>.png`.
    - Tests: 75 passing, including every Phase 3 test from the brief (λ = 1 / 0.5 / floor, day 0 = onboarding exactly, invalid days don't move the baseline), plus no look-ahead, separate weekday/weekend counts, fallbacks, weights and modes.
  - **Decision: day weights.** v_d = (group valid flag) × state × context. The first 14 days get 0.2 if mood at onboarding is not "stable", as do confirmed-episode dates. Confounder-tagged days get 0.3. The first 28 days after a recent treatment change get 0.5. Weights multiply.
  - **Decision: k for population fallbacks.** Population fallbacks use r = 0.5, so the sensor takes over twice as fast as from an answer. Low expected wear ("sometimes"/"never") multiplies k by 1.5/2.
  - **Decision: sensor spread.**
    - Until a feature has 5 valid days, the sensor SD is replaced by the self-report SD; an SD from 1–4 days is unreliable and would collapse the band.
    - If the MAD is 0 (discrete features such as `watch_worn_at_night`), the weighted SD is used instead.
    - The weighted median takes the lower middle value for an even number of days.
  - **Decision: weekend gap.** The answered gap is used whenever the question was answered ("I don't know" scores ~0, so no gap); the population gap is used only if the question was skipped. Max steps gap lowered from 4,000 to 2,500 (4,000 put sleep_sensitive's weekend steps at 1,636).
  - **Decision: watch questions also give day-0 priors.** `wears_watch_daily` and `sleeps_with_watch` now set day-0 values for `watch_wear_hours` and `watch_worn_at_night`.
  - **Decision: phone gate.** "Carries phone: sometimes/never" switches off `distance` (the `enabled` flag).
  - **Decision: sensor-only ablation.** It has no baseline until max(7 warm-up days, 5 spread days) valid days.
  - **Correction to Phase 2:** the weekend gap is now `(p_up − p_down) · max_gap` (see the Phase 2 entry).
  - **Observed on the real data (sleep_sensitive):**
    - Day 0 uses answers for 8 features and the population for 3. The vague persona uses the population for 8 of 11.
    - Weekday λ for bedtime (k = 10) is 0.5 after 10 nights and 0.13 at day 120; activity timing (population, k = 1.5) reaches the floor in about 3 weeks.
    - Weekend baselines learn about half as fast. They are worth keeping: weekend sleep median is 8.3 h vs 5.6 h on weekdays.
    - Sleep duration moves from the reported 6.0 h towards the measured ~5.6 h.
  - **Known:** the band width jumps while few days are in, because the MAD from small samples moves around. This is visible in `baseline_sleep_duration_sleep_sensitive.png` in the first weeks.
- **Phase 4 (2026-11-04): deviation, alerts, messages.**
  - **Built:**
    - `deviation.py`: sensitivities w/s/τ, z against the matching weekday/weekend baseline, capped contributions, D per state, episode update w(m).
    - `alerts.py`: smoothing, k-of-n rule, cooldown, top-3 contributors.
    - `notify.py` and `config/messages.yaml`: tone, data and follow-up personalisation, a forbidden-word check on every message, `alerts.jsonl`, feedback → episodes.
    - `replay.py`: segments the replay at confirmation dates.
    - Contracts: `Contribution`, `DailyResult`, `AlertRecord`.
    - CLI: `python -m pipeline run --persona X [--mode sr_only|sensor_only] [--no-sensitivity]` writes `outputs/alerts.jsonl`, `outputs/scores/<persona>.parquet` and `scores_<persona>.png`.
    - Tests: 115 passing, including every Phase 4 test from the brief.
  - **Decision: c_q in the w formula is the answer's overall confidence,** not the per-feature c. The per-feature c is low both when an answer is vague and when it simply does not mention a feature. With it, "my sleep doesn't really change" (activity_sensitive) would fall back to the population's high sleep sensitivity. Now a clear answer keeps low w for features it does not mention, and vague answers (overall c ≈ 0.1) still fall back. The direction falls back to the population when the feature's own |p_up − p_down| < 0.2.
  - **Decision: persistence on raw D (replaces §7 ambiguity 4).** The k-of-n count uses the raw daily D, and the smoothed D must also be ≥ threshold on the alert day. Persistence on the smoothed score alone cannot satisfy "a single outlier never fires": one extreme day stays above threshold for several smoothed days.
  - **Decision: smoothing over gaps.** Smoothing skips days without a score (no carried value) and restarts after a gap of ≥ n days.
  - **Decision: watch wear cannot produce a score on its own** (`adherence_needs_behaviour`). The "enough data today" share (30%) counts sleep/activity/phone features only; watch-wear features still add to D when other data exists.
    - Before this, sleep_sensitive had 44 depression-like alerts on the real data, 30 of them on days with no sleep or activity data: weekly "you stopped wearing your watch" alerts through a year of lower wear.
    - After: 8.
  - **Decision: excess cap.** The per-feature excess (s·z − τ) is capped at 4, so one data glitch cannot dominate.
  - **Decision: D over observed features.** Features missing that day leave both sums.
  - **Decision: default onset speed.** When unanswered, onset speed defaults to "slow" (fewer false alarms).
  - **Decision: messages.**
    - The person's "what helps" answer is quoted as written: it is in their own voice ("my sister").
    - Alert ids are `<persona>-<pattern>-<date>`. The pattern (`mania_like`/`depression_like`) is internal only and never appears in a message.
    - A confirmed alert becomes an episode covering its window.
  - **Decision: confirmed episodes take effect only after they are confirmed.** The replay is cut at each confirmation date, and later segments use the known episodes for day weights (0.2) and the w update. A test checks that nothing before the confirmation changes.
  - **Real data (unlabelled, so every alert is a candidate false alarm; threshold 0.2 not yet calibrated):**
    - sleep_sensitive: 14 alerts in 839 days (6 mania-like, 8 depression-like) ≈ 0.5–0.6 per 30 observed days.
    - activity_sensitive: 17 (5 / 12).
    - vague: 0. Its population w are moderate, so the bands are wide; Phase 5 will show whether it still catches injected episodes.
  - **To watch in Phase 5:** activity_sensitive has long depression-like stretches (Jul–Aug 2023, Oct 2023–Jan 2024). The real person barely wore the watch then while carrying the phone every day. Phone distance alone gives enough data for a score, and this persona's watch-wear w is 0.99 ("When I'm down I don't bother putting my watch on"). The alerts are consistent with the persona's answers, but they come from a mismatch between a synthetic persona and the real person's habits.
  - **Known limitation:** the sensor baseline uses all past valid days (no forgetting window), so a lasting change in habits, such as wearing the watch less, is absorbed only slowly. This is not in the brief; noted as future work.
- **Phase 5 (2026-11-04): simulation and evaluation.**
  - **Built:**
    - `simulate.py`: seeded injection on daily features (valid days only), linear ramp-in, rolling features recomputed, optional confounder tags, coverage-aware placement.
    - `evaluate.py`: calibration, episode and confounder trials, background-aware metrics, 7 settings.
    - `plots.py`: band, scores-with-episodes and ablation figures.
    - CLI: `python -m pipeline evaluate` (about 2 min) writes `outputs/metrics/{summary.md, *.csv}` and `outputs/figures/paper_*.png`.
    - Tests: 121 passing.
  - **Injection.** Mania-like: sleep −2 h, onset +90 min, steps +40% (brief), 5–10 days, 2-day ramp. Depression-like: sleep +1.5 h, wake +90 min, steps −50%, 10–21 days, 3-day ramp. Additions to the brief:
    - Wake time −30 min for mania and onset unchanged for depression, so wake = onset + duration stays consistent.
    - Distance scaled like steps.
    - Confounders: travel (onset/wake +2 h, activity timing +2 h, steps ×1.3, distance ×3) and exam (sleep −1.5 h, onset +60 min, steps ×0.7), 7 days each, tagged and untagged.
  - **Calibration (before any episode was scored).** Lowest threshold with ≤ 1 false alert per 30 observed days for every persona on unmodified data: **0.2** (sleep_sensitive is binding at 0.87). This equals the Phase 0 guess, so the config is unchanged. `evaluate` refuses to run if calibration and config disagree, so the threshold is always frozen explicitly.
  - **Change to Phase 4: D's denominator is the brief's** (sum of w over all enabled features; a missing feature adds 0). The Phase 4 version left missing features out of the denominator, which inflated D whenever few features had a baseline. In sensor-only mode, one feature over its band gave D = 0.49 vs 0.17 in blended, which made sensor-only look better in the ablation. The 30% "enough data" gate stays. Calibration still gives 0.2.
  - **Decision: coverage-aware placement.** Events start at the nominal day (3/14/60 ± 2) but move forward (max 30 days) to the first start where ≥ 60% of their days have sleep and activity data. Without this, every day-60 event landed in the June 2023 watch sync gap and measured the gap. Day 60 became ~65 (mania-like) / ~70 (depression-like); the actual start is reported.
  - **Decision: background-aware metrics.** Each setting is also replayed on unmodified data. Alerts that also occur there in the same window are reported separately (`*_without_injection`, `extra_alerts`): e.g. 60–100% of the "wrong state" alerts during depression-like episodes were real-data alerts that happened anyway.
  - **Decision: `alerts.suppress_tagged_days`, default off (brief behaviour).** Per the brief, tags only lower the baseline weight, so a tagged week stays visible as a deviation. Tagging raised the share of exam weeks with an alert from 7% to 20% and travel from 83% to 90%. With suppression on: 0% and 20%. **Open question for the group:** suppression also hides a real episode that coincides with a tagged week.
  - **Results** (5 repeats per cell, so rates move in steps of 0.2; details in `outputs/metrics/summary.md`):
    - Blended, sensitivity on: detection 0.32 overall, rising with time since onboarding (day 3: 0.07, day 14: 0.40, day ~65–70: 0.50); median delay 5 days.
    - False alerts on unmodified data: ≤ 0.87 per 30 observed days. vague gets 0 false alerts but also detects almost nothing until day ~70.
  - **Findings for the paper:**
    1. **The first days are hard.** The day-0 spread comes from self-report and includes the mean-uncertainty term, so the brief's magnitudes (−2 h, +1.5 h) are only ~1–1.5 SD there.
    2. **Early episodes are absorbed into a young sensor baseline.** After a few days the median of a handful of days includes the episode's own days. Self-report-only has no such problem: it catches sleep_sensitive's mania-like episodes at days 3 and 14 at 100% (blended 40% / 80%). It then fails later (day ~65: 40%) because it never adapts to the real person, and it has the most false alerts (up to 0.97). This supports the brief's core idea: self-report early, sensor later.
    3. **A biased self-report hides episodes in the same direction.** sleep_sensitive reports waking at 07:30, while the real person wakes around 06:35. This shifts the early blended baseline later and hides the +90 min wake shift at day 14 (blended 0%, sensor-only 100%).
    4. **Personalisation only helps when the episode matches the answers.** activity_sensitive said its sleep doesn't change, but the injected depression-like episode changes sleep a lot. Its sleep weight is ~0, so sensitivity off detects better at day ~70 (0.8 vs 0.0). Sensitivity off also gives 0 false alerts for every persona but detects less in most other cells.
    5. **Travel weeks look mania-like** (later rhythm, more movement and travel). 83% of untagged travel weeks raise an alert. Exam weeks rarely do (7%).
    6. **The brief's injected step changes are small relative to this person's step variability** (SD ≈ 40% of the mean). Activity-only detection is therefore weak after day 14.
  - **Limitations:**
    - One person's data with synthetic personas: the personas' answers do not describe this person, which drives findings 3–4.
    - Injected episodes are generic, not shaped by each persona's own answers.
    - 5 repeats per cell.
    - The calibration is done on the same data it is evaluated on (no separate held-out period).
- **Phase 6 (2026-11-04): wrap-up.**
  - **One command:** `python -m pipeline run --persona sleep_sensitive` runs end to end from config.
    - Steps: features (rebuilt only when the raw data or config is newer than `features.parquet`) → onboarding (saved to `outputs/onboarding/`) → baseline history and figures → replay → alerts and messages → `DailyResult` records (`outputs/results/<persona>.jsonl`) → scores figure.
    - `python -m pipeline all` runs every persona plus `evaluate`, loading the NLI model once.
    - Ablation runs (`--mode`, `--no-sensitivity`) are written under their own name, so they never overwrite the default run.
    - A missing model gives a clear message pointing to `download-model`.
  - **Pinned dependencies.**
    - The NLI libraries (torch, transformers, sentencepiece, protobuf) are now declared in `pyproject.toml`; before, they only happened to be installed in the venv.
    - The exact versions used for the full test run are pinned as uv constraints for Python 3.13, and `uv.lock` is resolved within them. Python 3.11/3.12 stay installable (brief) but resolve freely and are untested; numpy 2.5.2 does not support 3.11.
    - `.python-version` is set to 3.13.
  - **Config cleanup.** `pipeline.yaml` was reorganised with a header listing the sections and every config file; values are unchanged (checked against a snapshot). Phase references in configs and code were replaced by plain descriptions. Every config key is used: checked by script; `separation_margin` is used by the scorer sanity test.
  - **Contracts.** `profile_at(..., sens=...)` now fills `FeatureProfile.sensitivity`, so the contract carries w, s and τ per state, as in the brief.
  - **README:** purpose and non-diagnostic statement, setup, data format, commands, outputs, configs, tests, results in brief, limitations, open decisions, structure.
  - **Housekeeping:** the duplicate brief in the repo root was removed (identical to `docs/PROJECT_BRIEF.md`), and the first commit was made. Health data and outputs are git-ignored and not in the commit.
- **Decision (2026-11-04, group): `alerts.suppress_tagged_days` turned on.** Days tagged with a known confounder now neither count towards persistence nor fire an alert, in addition to the brief's lower baseline weight.
  - Effect in the Phase 5 evaluation (mean over personas): tagged exam weeks with an alert 20% → 0%, tagged travel weeks 90% → 20%. Untagged weeks and false alerts on unmodified data are unchanged.
  - Accepted trade-off: a real episode during a tagged week is hidden.
  - The evaluation still reports both variants: `blended` = suppression off, `blended + suppress tagged` = on.
- **Experiment (2026-11-11): delayed baseline (`baseline.delay_days`), kept at 0 (off).**
  - Idea: a day joins the sensor baseline only `delay_days` days later, so an ongoing change is scored against the baseline from before it instead of being learned as normal.
  - Built as a config switch in `baseline_history`; 0 is exactly the previous behaviour. Tests: the delayed baseline ignores the last `delay_days` days, and 0 uses every earlier day.
  - Evaluated with delays of 0, 7 and 14 days (blended, sensitivity on, same seeded episodes). The calibrated threshold stays 0.2 for all three.

    | delay | detection overall | start day 3 | day 14 | day ~65–70 | false alerts / 30 d (worst persona) |
    | --- | --- | --- | --- | --- | --- |
    | 0 | 0.32 | 0.07 | 0.40 | 0.50 | 0.87 |
    | 7 | 0.32 | 0.17 | 0.30 | 0.50 | 0.73 |
    | 14 | 0.28 | 0.17 | 0.13 | 0.53 | 0.87 |

  - **No overall gain, so the default stays 0.** The robust median barely moves during a 5–21-day episode, and alerts fire after a median of 5 days, before the episode could be absorbed. So absorption is not what limits detection. The delay mainly keeps the baseline young (wide self-report spread) for longer, which costs detection at day 14 (activity_sensitive mania-like 0.40 → 0.13). Sensor-only drops from 0.53 to 0.39 / 0.28 because its warm-up starts later.
  - This corrects finding 2 of Phase 5: early misses come mainly from the wide early spread, not from the episode entering the baseline. The switch stays for longer episodes or a faster-adapting baseline (e.g. a rolling window), where absorption would matter more.
- **Decision (2026-11-11): watch wear out of the score (`deviation.adherence_in_score: false`), threshold re-calibrated to 0.15.**
  - Why: on the real data, watch wear was the top reason in 13 of 27 alerts ("you've worn your watch less"). That is mostly charging or forgetting, and less wear already shows as fewer steps. `watch_wear_hours` and `watch_worn_at_night` are still computed, stored and given a baseline and z, but add nothing to D and never appear in a message. On = brief behaviour.
  - The calibration rule (lowest threshold with ≤ 1 false alert / 30 observed days for every persona) now gives **0.15** instead of 0.2, with sleep_sensitive binding at 0.93.
  - Effect (blended, sensitivity on, same seeded episodes):

    | setting | detection | day 3 | day 14 | day ~65–70 | alerts on real data |
    | --- | --- | --- | --- | --- | --- |
    | wear in, 0.2 (before) | 0.32 | 0.07 | 0.40 | 0.50 | 27 |
    | wear out, 0.2 | 0.32 | 0.17 | 0.30 | 0.50 | 11 |
    | **wear out, 0.15 (new)** | **0.46** | 0.27 | 0.53 | 0.57 | 18 |

  - Trade-offs: wrong-state alerts during episodes rise from 6% to 13% of trials. activity_sensitive's depression-like detection is 0.13 (was 0.20); its "I don't put my watch on when I'm down" answer no longer counts. None of the 18 alerts names watch wear. 2 days (sleep_sensitive) still get both a mania-like and a depression-like alert: open issue.
  - The "device use" questions still feed w for watch wear, which only matters when the switch is on.

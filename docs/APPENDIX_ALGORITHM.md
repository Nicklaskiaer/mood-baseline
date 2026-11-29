# Appendix: The personal-baseline deviation algorithm

This appendix documents the algorithm behind the Mood Baseline prototype and the evidence for
its design:

- A.1 gives an overview.
- A.2 describes the algorithm step by step, with pseudocode and its parameters.
- A.3 describes how it was evaluated.
- A.4 gives the evaluation results.
- A.5 tests individual design choices.
- A.6 lists the limitations.
- A.7 shows how to reproduce every number.

The system is **not a diagnostic tool**. It describes sustained changes from a person's own
baseline and never names a mood state to the user. None of the numbers below are clinical
performance. They come from one person's real wearable data, combined with synthetic onboarding
answers and injected (simulated) episodes. They show that the method separates clearly normal
data from clearly deviating data. They do not show how well it would work for patients.

All numbers were regenerated on 2026-11-29 from the code and configuration in this repository
(`config/pipeline.yaml`, seed 42).

---

## A.1 Overview

The algorithm learns one person's **personal baseline** for a set of daily behaviour features
(sleep, activity, phone mobility). It then flags **sustained** deviations from that baseline in
the direction the person expects for a high (mania-like) or low (depression-like) period. Its
central design problem is the **cold start**: on the day a person signs up there is no sensor
history, so every decision on day 0 rests on an onboarding questionnaire alone. Sensor data then
takes over gradually.

```
 wearable + phone ──► daily features x_{f,t} + validity flags
                                │
 onboarding answers ──► scoring ──► priors (SR_f, SR_σ,f), sensitivities (w_f, s_f) per state
  (structured + free text,         (free text via a local zero-shot NLI model)
   local NLI model)                 │
                                    ▼
                    baseline  μ_f, σ_eff,f    self-report blended with sensor data via λ_f
                                    │         (separate weekday and weekend baselines)
                                    ▼
                    deviation z_{f,t}, tolerance bands τ_f, daily scores D_t^M and D_t^D
                                    │
                                    ▼
                    alert rule  EWMA + "k of the last n days" + cooldown
                                    │
                                    ▼
                    message (no state names) ──► user feedback ──► confirmed episodes update w_f
```

Two states are scored in parallel, S ∈ {M, D} (mania-like, depression-like). There are 11
daily features. Nine of them enter the score:

| Group | Feature | Unit |
| --- | --- | --- |
| Sleep (watch) | `sleep_duration`, `sleep_onset`, `wake_time`, `night_awakenings`, `sleep_variability` (7-day SD of onset) | h, min, min, count, min |
| Activity (watch) | `steps`, `activity_timing` (step-weighted mean hour), `activity_variability` (7-day SD of steps) | steps, h, steps |
| Mobility (phone) | `distance` | km |
| Adherence (watch) | `watch_wear_hours`, `watch_worn_at_night` | computed, but **not scored** (A.5.4) |

### Notation

| Symbol | Meaning |
| --- | --- |
| $x_{f,t}$ | value of feature $f$ on day $t$ (missing if the day is not valid for $f$'s group) |
| $SR_f$, $SR_{\sigma,f}$ | self-reported typical value and spread (or population fallback) |
| $\bar x_f$, $s_f$ | robust sensor location (weighted median) and spread (1.4826 × weighted MAD) |
| $v_d$, $n_\text{eff}$ | weight of day $d$ in the baseline, and $n_\text{eff} = \sum_{d<t} v_d$ |
| $k_f$ | how many days of data the self-report is worth |
| $\lambda_f$ | self-report share of the baseline |
| $w_f^S$, $s_f^S$, $\tau_f^S$ | sensitivity weight, expected direction (±1) and tolerance band of $f$ for state $S$ |
| $D_t^S$ | daily deviation score for state $S$ |

---

## A.2 The algorithm

### A.2.1 Daily features and validity

Raw records (heart rate, steps, sleep stages, phone distance) are turned into one row per day.
Each feature group carries a validity flag. A day only counts for a feature when its group is
valid:

- **Wear** is detected from heart-rate samples. Samples ≤ 10 min apart count as continuous
  wear.
- **Activity day**: at least 10 h of wear and at least one watch step record.
- **Valid night**: at least 4 h of wear between 22:00 and 10:00 and one sleep session of at
  least 3 h. Sleep segments less than 90 min apart are merged into one session. A night belongs
  to the day it ends on.
- **Phone distance**: only valid if the phone logged at least 100 steps that day.
- **Weekend**: Saturdays and Sundays are `weekend` days; for sleep, the nights ending on them.
  Weekdays and weekends get separate baselines.

Missing data is never filled in. A missing feature adds nothing to the score that day.

### A.2.2 Onboarding: priors and sensitivities

The questionnaire has 25 items. Each item has one role: (A) baseline prior, (B) sensitivity,
(C) data quality and context, (D) population prior or (E) notification preferences. Items are
structured (S), structured with a free-text follow-up (S+F), conversational (C), or
conversational with a follow-up (C+F).

**Structured answers** map directly to values through `config/questions.yaml`. For example,
"typical bedtime 01:00" gives $SR_\text{onset} = 420$ min after 18:00. Their confidence $c$ is 1,
or 0 for "not sure".

**Free-text answers** are scored locally with a multilingual zero-shot NLI model
(`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`; Danish and English). No answer leaves the machine.
For each feature there is an "up" and a "down" hypothesis sentence (`config/hypotheses.yaml`).
With $p_\uparrow$ and $p_\downarrow$ the highest entailment probabilities over the answer's
sentences:

$$a = \max(p_\uparrow, p_\downarrow), \qquad s = \begin{cases}-1 & p_\downarrow > p_\uparrow\\ +1 & \text{otherwise}\end{cases}, \qquad c = |p_\uparrow - p_\downarrow|$$

**Sensitivity per feature and state.** This is a reliability- and confidence-weighted mean over
the questions $q$ that inform the feature:

$$w_f^S = \frac{\sum_q r_q\, c_q\, a_q}{\sum_q r_q\, c_q}$$

- $r_q$ is the item reliability by type: S 1.0, S+F 0.9, C+F 0.8, C 0.7.
- $c_q$ is the answer's *overall* confidence. With the per-feature $c$, a clear answer that never
  mentions a feature would fall back to the population value. With the overall confidence, the
  silence counts as evidence that the feature is not sensitive.
- If $\sum_q r_q c_q < 0.3$, the population fallback $w$ (by diagnosis) is used instead.
- The direction $s_f^S$ comes from the answers when $|\overline{p_\uparrow - p_\downarrow}| \ge
  0.2$, and from the population prior otherwise.
- Features the person says change *first* get $w \leftarrow \min(1,\ 1.5\,w)$.

**Tolerance band.** Sensitive features get a narrow band and insensitive features a wide one:

$$\tau_f^S = \tau_\max - (\tau_\max - \tau_\min)\, w_f^S, \qquad \tau_\min = 1.5,\ \tau_\max = 3.0$$

Table A.1 shows what onboarding produced for the three synthetic personas (selected features;
all features: `docs/appendix/results/sensitivities.csv`). `vague` falls back to population
values for every feature.

**Table A.1** Sensitivities $w$ (direction $s$) after onboarding.

| Feature | activity_sensitive M | activity_sensitive D | sleep_sensitive M | sleep_sensitive D | vague M | vague D |
| --- | --- | --- | --- | --- | --- | --- |
| sleep_duration | 0.06 (−) | 0.18 (+) | **1.00 (−)** | **1.00 (+)** | 0.60 (−) | 0.50 (+) |
| sleep_onset | 0.00 (+) | 0.01 (+) | **1.00 (+)** | **1.00 (+)** | 0.50 (+) | 0.30 (+) |
| wake_time | 0.01 (−) | 0.01 (+) | 0.19 (−) | **1.00 (+)** | 0.30 (−) | 0.50 (+) |
| steps | **1.00 (+)** | **1.00 (−)** | 0.44 (+) | 0.88 (−) | 0.50 (+) | 0.60 (−) |
| distance | **1.00 (+)** | **1.00 (−)** | 0.34 (−) | 0.66 (−) | 0.40 (+) | 0.50 (−) |

### A.2.3 Baseline: self-report blended with sensor data

For every feature and day type (weekday/weekend) the baseline is a blend of the self-report part
and a robust sensor part. Only days **before** $t$ are used (no look-ahead):

$$\lambda_f = \begin{cases} 1 & n_\text{eff} = 0\\ \max\!\left(\lambda_\min,\ \dfrac{k_f}{k_f + n_\text{eff}}\right) & \text{otherwise}\end{cases}, \qquad k_f = k_{\text{base},f}\cdot r_q \cdot c_q$$

$$\mu_f = \lambda_f\, SR_f + (1-\lambda_f)\, \bar x_f, \qquad \sigma_f^2 = \lambda_f\, SR_{\sigma,f}^2 + (1-\lambda_f)\, s_f^2$$

$$\sigma_{\text{eff},f}^2 = \sigma_f^2\left(1 + \frac{1}{k_f + n_\text{eff}}\right)$$

- $\bar x_f$ is the weighted median of the valid past days. $s_f = 1.4826\cdot$ weighted MAD, or
  the weighted SD when the MAD is 0. Until 5 valid days exist, $s_f$ is replaced by
  $SR_{\sigma,f}$.
- $k_{\text{base}}$: onset and wake 10, duration 7, sleep variability 5, all others 3.
  Population fallbacks use $r = 0.5$, so the sensor takes over twice as fast. Low expected
  watch wear multiplies $k$ by 1.5 ("sometimes") or 2 ("never").
- **Day weights** $v_d = \text{valid}_d \cdot \text{state}_d \cdot \text{context}_d$:
  - $\text{state}_d = 0.2$ in the first 14 days if mood at onboarding is not stable, and on
    confirmed-episode days.
  - $\text{context}_d = 0.3$ on days tagged as a known confounder (exam, travel, illness) and
    0.5 for 28 days after a recent treatment change.
  - The factors multiply.
- **Weekend baseline**: $SR_f^\text{weekend} = SR_f + \text{gap}_f$. The gap is
  $\text{gap}_f = (p_\uparrow - p_\downarrow)\cdot \text{max gap}_f$ from the weekday/weekend
  answer, so an answer that is ambiguous about the direction gives no gap.
- **Substances** widen $SR_\sigma$ by ×1.25 for each relevant substance, capped at ×1.5.
- $\lambda_\min = 0.1$ keeps the person's own account in the model, so that the baseline cannot
  slowly drift into a long low-grade episode and learn it as normal.
- The $1/(k+n_\text{eff})$ term widens the band while the mean itself is uncertain. Without it,
  day-0 z-scores are overconfident.

On day 0, $\mu_f = SR_f$ and $\sigma_f = SR_{\sigma,f}$ exactly: the profile is pure
self-report. Table A.2 shows how quickly the sensor takes over.

**Table A.2** Self-report share $\lambda$ after $n$ valid days (no down-weighted days, so
$n_\text{eff} = n$).

| Feature / source | $k$ | n=0 | 1 | 3 | 7 | 14 | 30 | 60 | 120 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| onset / wake (structured answer) | 10 | 1.00 | 0.91 | 0.77 | 0.59 | 0.42 | 0.25 | 0.14 | 0.10 |
| sleep duration (structured answer) | 7 | 1.00 | 0.88 | 0.70 | 0.50 | 0.33 | 0.19 | 0.10 | 0.10 |
| steps (S+F answer, $c$ = 1) | 2.7 | 1.00 | 0.73 | 0.47 | 0.28 | 0.16 | 0.10 | 0.10 | 0.10 |
| population fallback | 1.5 | 1.00 | 0.60 | 0.33 | 0.18 | 0.10 | 0.10 | 0.10 | 0.10 |

Weekend baselines see about 2/7 of the valid days, so they move along this table about 3.5 times
more slowly.

![Weekday sleep-duration baseline and tolerance band for sleep_sensitive](appendix/figures/paper_band_sleep_sensitive.png)

**Figure A.1** Weekday sleep-duration baseline μ (black) for `sleep_sensitive`, with the
mania-like (below) and depression-like (above) band edges $\mu \mp \tau\,\sigma_\text{eff}$.
Shaded: one injected episode of each kind. The baseline starts at the reported 6.0 h and moves
towards the measured ~5.6 h.

### A.2.4 Deviation score

$$z_{f,t} = \frac{x_{f,t} - \mu_f}{\sigma_{\text{eff},f}} \qquad \text{(against the weekday or weekend baseline of day } t)$$

$$D_t^S = \frac{\sum_{f} w_f^S \cdot \min\!\big(\text{cap},\ \max(0,\ s_f^S z_{f,t} - \tau_f^S)\big)}{\sum_{f} w_f^S}, \qquad \text{cap} = 4$$

- Only deviations **outside the band and in the expected direction** add to the score. A
  deviation in the other direction adds nothing.
- The denominator runs over **all enabled scored features**. A feature missing that day adds 0
  to the numerator. Leaving missing features out of the denominator inflated $D$ whenever few
  features were observed. In sensor-only mode, one feature over its band then gave $D = 0.49$
  instead of 0.17.
- **Enough data today**: $D_t^S$ is computed only if the observed features carry at least 30 %
  of the state's total weight $w$. Only sleep, activity and phone features count towards this
  share.
- The cap of 4 per feature means one data glitch cannot dominate the score.

### A.2.5 Alert rule

Each state's raw score is smoothed with an EWMA over observed days. Missing days are skipped and
not carried forward, and the smoothing restarts after a gap of $n$ or more days. The window
comes from the onboarding answer to "how quickly do changes develop":

| Onset speed | EWMA α | Persistence ($k$ of $n$) | Cooldown |
| --- | --- | --- | --- |
| fast (hours/days) | 0.5 | 2 of the last 3 days | 7 days |
| slow (weeks; default when unanswered) | 0.25 | 4 of the last 7 days | 14 days |

An alert for state $S$ fires on day $t$ when all of these hold:

1. $D_t^S$ was observed and the smoothed score is at or above the threshold θ = 0.15
   (calibrated, A.4.1).
2. The **raw** $D^S$ was at or above θ on at least $k$ of the last $n$ days, today included.
   Persistence is checked on the raw score because one extreme day stays above threshold for
   several smoothed days.
3. No alert for $S$ fired within the cooldown.
4. The day is not tagged as a known confounder (`suppress_tagged_days`, a group decision).
5. No alert of the other state fired in the last $n-1$ days, the window its message describes.
   If both states qualify on the same day, only the one with the higher smoothed score fires
   (`one_message_per_window`).

Each alert records the top three features by mean contribution over the window, with their z,
direction and difference from μ. These become a plain-language message in the person's preferred
tone. A forbidden-word check keeps state names out of every message.

### A.2.6 Feedback

If the person confirms an alert, it becomes an episode. From the confirmation date onwards:

- Its days get weight 0.2 in the baseline.
- The sensitivities are updated, with $\hat w_f$ the feature's mean directional deviation over
  the confirmed episodes, normalised so that the strongest feature gets 1 (k_w = 2):

$$w_f(m) = \frac{k_w\, w_f^{SR} + m\, \hat w_f}{k_w + m}$$

Ordinary days never change $w$. Earlier days are not re-scored.

### A.2.7 Pseudocode

```text
Algorithm 1  Daily replay for one person (no look-ahead)
Input : onboarding answers A, daily features x[t, f] with validity flags, config
Output: daily scores D[t, S] and alerts

 1  priors SR, SR_σ, k     ← MapStructured(A) ∪ NLIScore(free text)    ▷ population fallback if c < 0.2
 2  w, s, τ per (S, f)      ← Sensitivities(A)                          ▷ population fallback if Σ r·c < 0.3
 3  for each day t after onboarding:
 4      for each feature f, day type dt = type(t):
 5          P ← {(x[d,f], v_d) : d < t, type(d) = dt, v_d > 0}           ▷ days before t only
 6          n_eff ← Σ v_d over P;   x̄, s ← WeightedMedian(P), 1.4826·WeightedMAD(P)
 7          λ ← 1 if n_eff = 0 else max(λ_min, k / (k + n_eff))
 8          μ ← λ·SR + (1−λ)·x̄;   σ²_eff ← (λ·SR_σ² + (1−λ)·s²)·(1 + 1/(k + n_eff))
 9          z[t,f] ← (x[t,f] − μ) / σ_eff                                ▷ missing if day invalid
10      for S in {mania-like, depression-like}:
11          if observed share of w^S ≥ 0.3:
12              D[t,S] ← Σ_f w_f · min(4, max(0, s_f·z[t,f] − τ_f)) / Σ_f w_f
13          D̃[t,S] ← EWMA(D[·,S], α)                                     ▷ restarts after n missing days
14      candidates ← {S : D̃[t,S] ≥ θ  ∧  #{u ∈ (t−n, t] : D[u,S] ≥ θ} ≥ k
15                        ∧ t not tagged ∧ no S-alert within cooldown
16                        ∧ no other-state alert within the last n−1 days}
17      if candidates ≠ ∅: fire alert for argmax_S D̃[t,S]; message from top-3 contributing features
18      if user confirms an alert: mark its days as an episode (v_d = 0.2), update w via w(m)
```

The implementation is in `src/pipeline/baseline.py` (steps 4–8), `deviation.py` (steps 2, 9
and 10–12), `alerts.py` (steps 13–17) and `replay.py` (step 18). A LaTeX version of this
appendix is in `docs/appendix/appendix_algorithm.tex` (standalone: `appendix_standalone.tex`).

### A.2.8 Parameters and why they were chosen

All values are in `config/pipeline.yaml`. They are validated at load time, so an unknown key or
an invalid value fails loudly.

| Parameter | Value | Reason |
| --- | --- | --- |
| $r_q$ by item type | S 1.0, S+F 0.9, C+F 0.8, C 0.7 | Structured answers are the least ambiguous. Free text passes through an imperfect NLI step. |
| $k_\text{base}$ | onset/wake 10, duration 7, sleep var. 5, other 3 | Values from the project brief. Features without a question fall back to population priors and deserve the least trust. |
| $\lambda_\min$ | 0.1 | Anchors the baseline against slow drift into a long episode. λ_min = 0 is available as an ablation. |
| $\sigma_\text{eff}$ uncertainty term | on | Without it, day-0 z-scores are overconfident. |
| $\tau_\min$ / $\tau_\max$ | 1.5 / 3.0 SD | 1.5 SD is unusual but common; 3 SD is rare under normal data. |
| First-signs boost | ×1.5, w ≤ 1 | Value from the brief. The cap keeps w a valid weight. |
| Robust location and spread | median, 1.4826·MAD | Tolerant of sensor glitches (A.5.1). |
| Minimum days for the sensor spread | 5 | An SD from 1–4 days is unreliable and collapses the band. |
| Excess cap | 4 | One glitch cannot dominate $D$. |
| Enough-data share | 30 % of w | Avoids a score from one or two features. |
| EWMA α fast / slow | 0.5 / 0.25 | Spans of about 3 and 7 days, matching the persistence windows. |
| Persistence fast / slow | 2 of 3 / 4 of 7 | Values from the brief. A single outlier day cannot fire an alert (A.5.2). |
| Cooldown fast / slow | 7 / 14 days | One message per episode. |
| Threshold θ | 0.15 | Calibrated on unmodified data, before any episode was scored (A.4.1). |
| Day weights | episode 0.2, confounder 0.3, treatment 0.5 | Down-weighted rather than zero, so a long reported episode does not freeze learning completely. |
| $k_w$ | 2 | Two confirmed episodes count as much as the self-report. |

---

## A.3 Evaluation method

**Data.** A flattened Apple Health export from one person, with a Zepp watch and an iPhone. It
covers 839 days after the chosen onboarding date (2023-03-26 to 2025-07-11). Wear is
irregular: 310 nights are valid for sleep and 478 days for activity. The first ~110 days are
well covered, and much of the rest is sparse. Days before the onboarding date are discarded, so
"no history at day 0" holds.

**Personas.** Three synthetic onboarding profiles are run on the same sensor data:

| Persona | Answers | Onset speed |
| --- | --- | --- |
| `sleep_sensitive` | Sleep drops sharply in high periods and rises in low periods. Confident, specific answers. | fast |
| `activity_sensitive` | Activity and going out change most; sleep stays stable. | slow |
| `vague` | "Not sure" or very short answers, some in Danish, several skipped. Falls back to population priors. | slow (default) |

**Injected episodes.** Episodes are injected on valid days only, with a linear ramp-in. The
rolling features are recomputed afterwards.

| Event | Changes | Duration |
| --- | --- | --- |
| mania-like | sleep −2 h, onset +90 min, wake −30 min, steps and distance ×1.4 | 5–10 days, 2-day ramp |
| depression-like | sleep +1.5 h, wake +90 min, steps and distance ×0.5 | 10–21 days, 3-day ramp |
| travel (confounder) | onset and wake +2 h, activity timing +2 h, steps ×1.3, distance ×3 | 7 days |
| exam (confounder) | sleep −1.5 h, onset +60 min, wake −30 min, steps and distance ×0.7 | 7 days |

- Episodes start on day 3, 14 or 60 after onboarding, with ±2 days of jitter.
- If less than 60 % of an event's days have sleep and activity data, the start moves forward
  (by at most 30 days) until it reaches that share. Without this, every day-60 event fell into
  a watch sync gap. Day-60 events actually start on day 63–71.
- Each cell has 30 seeded repeats.
- **A detection** is an alert of the matching state between the episode start and 7 days after
  its end.
- **The delay** is the number of days from the episode start to the first matching alert.

**Settings compared.**

- Baseline: blended, self-report only (`sr_only`, λ = 1) or sensor only (`sensor_only`, λ = 0,
  no baseline before 7 valid days).
- Sensitivity on (personalised $w$) or off (every $w$ = 0.5).
- Blended with alerts suppressed on tagged days.

All settings use the same seeded events. Every setting is also replayed on the unmodified data,
so alerts that would have fired anyway can be told apart from alerts caused by the injection.

**Statistics.**

- Detection rates are given with a 95 % Wilson interval.
- Settings are compared with blended on the same events, with an exact two-sided McNemar test on
  the discordant pairs.
- The repeats of one cell share the same person's data around the same start day, so they are
  not independent samples. The intervals describe the spread over seeded durations and start
  jitter, not over people.

---

## A.4 Results

### A.4.1 Threshold calibration

The threshold was chosen on **unmodified** data, before any episode was scored. It is the lowest
value on the grid with at most 1 false alert per 30 observed days for every persona (blended,
sensitivity on). `python -m pipeline evaluate` refuses to run if the configured threshold
disagrees with this rule.

**Table A.3** False alerts per 30 observed days on unmodified data.

| θ | activity_sensitive | sleep_sensitive | vague |
| --- | --- | --- | --- |
| 0.05 | 0.22 | 1.87 | 0.31 |
| 0.10 | 0.14 | 1.33 | 0.12 |
| **0.15** | **0.11** | **0.80** | **0.06** |
| 0.20 | 0.04 | 0.60 | 0.00 |
| 0.30 | 0.04 | 0.27 | 0.00 |
| 0.50 | 0.00 | 0.00 | 0.00 |

`sleep_sensitive` is the binding persona: its sleep is weighted fully and the person's real sleep
varies a lot. Over the 839 days, the calibrated rule gives 3, 12 and 1 alerts for the three
personas. Because the data has no labels, every one of them counts as a false alert here.

**Stability.** The same rule was applied to only the first 120 days (where every episode is
injected) or only the rest:

| Calibrated on | Threshold chosen | Worst false alerts / 30 d, same part | Worst false alerts / 30 d, other part |
| --- | --- | --- | --- |
| all days | 0.15 | 0.80 | – |
| first 120 days | 0.20 | 0.92 | 0.51 |
| later days | 0.15 | 0.68 | 1.22 |

The choice moves by one grid step depending on the data. A threshold chosen on the later part
slightly exceeds the target on the early part (1.22). The threshold is calibrated on the same
data it is evaluated on, which is a limitation (A.6).

### A.4.2 Detection (blended baseline, sensitivity on)

Pooled over 540 trials (3 personas × 2 episode types × 3 start days × 30 repeats):

- Overall detection is **0.44**: 0.51 (0.45–0.57) for mania-like and 0.37 (0.31–0.43) for
  depression-like episodes.
- The median delay is **5 days** from the episode start.
- Detection grows with time since onboarding: **0.27** (0.21–0.34) for episodes starting on day
  3, **0.48** (0.41–0.56) on day 14 and **0.57** (0.49–0.64) on day ~65.

**Table A.4** Detection rate (95 % CI) and median delay per persona and cell.

| Persona | Episode | Day 3 | Day 14 | Day ~65 | Median delay (days) |
| --- | --- | --- | --- | --- | --- |
| sleep_sensitive | mania-like | 1.00 (0.89–1.00) | 0.70 (0.52–0.83) | 0.67 (0.49–0.81) | 4 / 3 / 2 |
| sleep_sensitive | depression-like | 0.57 (0.39–0.73) | 0.50 (0.33–0.67) | 1.00 (0.89–1.00) | 2 / 3 / 5.5 |
| activity_sensitive | mania-like | 0.00 (0.00–0.11) | 1.00 (0.89–1.00) | 0.40 (0.25–0.58) | – / 6 / 0 |
| activity_sensitive | depression-like | 0.00 (0.00–0.11) | 0.33 (0.19–0.51) | 0.00 (0.00–0.11) | – / 7 / – |
| vague | mania-like | 0.07 (0.02–0.21) | 0.37 (0.22–0.54) | 0.40 (0.25–0.58) | 12 / 8 / 6 |
| vague | depression-like | 0.00 (0.00–0.11) | 0.00 (0.00–0.11) | 0.93 (0.79–0.98) | – / – / 8 |

**Detections not explained by background alerts.** Some detections coincide with an alert that
also fires on the unmodified data in the same window, so the injection did not cause them. Table
A.5 separates these. The share is a conservative lower bound: an injected change can also
strengthen an alert that was going to fire anyway.

**Table A.5** Detection rate, all settings, pooled over personas, episode types and start days
(540 trials each).

| Setting | Detection | Detected, but an alert also fires without injection | Detection caused by the injection |
| --- | --- | --- | --- |
| **blended** | **0.44** | 0.10 | **0.34** |
| blended (sensitivity off) | 0.43 | 0.05 | 0.37 |
| sr_only | 0.31 | 0.02 | 0.29 |
| sr_only (sensitivity off) | 0.33 | 0.05 | 0.28 |
| sensor_only | 0.50 | 0.18 | 0.31 |
| sensor_only (sensitivity off) | 0.57 | 0.32 | 0.25 |

The raw detection rates favour sensor-only. But 37 % of sensor-only's detections are background
alerts, which fire whether or not an episode is present; with sensitivity off the share is
56 %. For blended it is 24 %. Counting only the detections caused by the injection,
**blending beats either pure source**. For example, `activity_sensitive` mania-like at day
~65 scores 0.40, and all of it is background.

![Detection by baseline type and episode start](appendix/figures/paper_ablation.png)

**Figure A.2** Detection rate (95 % CI) by baseline type, persona, episode type and start day.

![Daily scores and alerts for sleep_sensitive](appendix/figures/paper_scores_sleep_sensitive.png)

**Figure A.3** Daily mania-like and depression-like scores for `sleep_sensitive` in one trial.
Grey dots are the raw scores, the line is the smoothed score and triangles are alerts. Shaded:
one injected episode of each kind.

### A.4.3 Ablations: why blend, and why personalise

**Table A.6** Each setting compared with blended on the same 540 seeded events. Columns 4 and 5
count the trials where only one of the two detected the episode.

| Setting | Blended rate | Setting rate | Only blended detects | Only setting detects | McNemar p |
| --- | --- | --- | --- | --- | --- |
| sr_only | 0.44 | 0.31 | 87 | 17 | < 0.001 |
| sensor_only | 0.44 | 0.50 | 43 | 73 | 0.007 |
| blended (sensitivity off) | 0.44 | 0.43 | 80 | 72 | 0.57 |
| sr_only (sensitivity off) | 0.44 | 0.33 | 133 | 74 | < 0.001 |
| sensor_only (sensitivity off) | 0.44 | 0.57 | 63 | 134 | < 0.001 |

**Table A.7** False alerts per 30 observed days on unmodified data.

| Setting | activity_sensitive | sleep_sensitive | vague |
| --- | --- | --- | --- |
| **blended** | **0.11** | **0.80** | **0.06** |
| sr_only | 0.32 | 1.20 | 0.37 |
| sensor_only | 0.11 | 1.17 | 0.13 |
| blended (sensitivity off) | 0.19 | 0.37 | 0.12 |
| sr_only (sensitivity off) | 1.11 | 1.05 | 0.49 |
| sensor_only (sensitivity off) | 0.13 | 0.57 | 0.19 |

The threshold was calibrated for blended only. Every other setting therefore runs at a different
operating point, and Section A.4.4 compares them across all thresholds. Four findings:

- **Self-report only** is strong in the first days but never adapts to the real person. It
  detects significantly less overall (0.31 against 0.44, p < 0.001) and has the most false
  alerts (up to 1.20 / 30 d).
- **Sensor only** has no baseline before 7 valid days and detects poorly on day 3 (0.16 against
  0.27). Its raw detection lead later on is mostly background alerts (Table A.5). It also has
  more false alerts than blended for `sleep_sensitive` (1.17 against 0.80).
- **Blending** has no more false alerts than either pure source for any persona. Among the
  three baseline types, it has the most detections caused by the injection (0.34, against
  0.29 and 0.31). This supports the core idea: self-report anchors the early days, and sensor
  data takes over later.
- **Personalisation helps only when the episode matches the answers.** Overall, sensitivity on
  and off are not significantly different (p = 0.57). Sensitivity off also has fewer false
  alerts for `sleep_sensitive` (0.37 against 0.80). Personalisation wins where the answers
  describe the injected change: `sleep_sensitive` depression-like, 0.69 on against 0.33 off.
  It loses where they do not: `activity_sensitive` said its sleep does not change, so its sleep
  weight is ~0 and the depression-like episode (mostly a sleep change) is missed (0.11 on
  against 0.33 off). With real patients, whose answers describe their own episodes, the
  matching case is the intended one. Here the personas' answers do not describe the person
  whose data is used.

### A.4.4 Operating curve

Every trial was re-scored at each threshold on the calibration grid, so detection can be read
against false alerts at any threshold, not only at 0.15.

![Operating curve](appendix/figures/paper_operating_curve.png)

**Figure A.4** Detection against false alerts per 30 observed days as the threshold moves. The
ring marks θ = 0.15.

**Table A.8** Blended baseline, sensitivity on.

| θ | activity_sensitive: detection | false / 30 d | sleep_sensitive: detection | false / 30 d | vague: detection | false / 30 d |
| --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.37 | 0.22 | 0.83 | 1.87 | 0.66 | 0.31 |
| 0.10 | 0.32 | 0.14 | 0.77 | 1.33 | 0.51 | 0.12 |
| **0.15** | **0.29** | **0.11** | **0.74** | **0.80** | **0.29** | **0.06** |
| 0.20 | 0.23 | 0.04 | 0.53 | 0.60 | 0.22 | 0.00 |
| 0.30 | 0.19 | 0.04 | 0.36 | 0.27 | 0.16 | 0.00 |
| 0.50 | 0.12 | 0.00 | 0.21 | 0.00 | 0.00 | 0.00 |

Self-report only is dominated: it gets lower detection at every false-alert rate. For
`sleep_sensitive` and `activity_sensitive`, blended with sensitivity off reaches a similar or
better curve than blended with sensitivity on. This repeats the personalisation finding of
A.4.3.

### A.4.5 Dose-response

The injected changes were multiplied by 0.5–2. An additive change is multiplied by the scale;
a factor $f$ becomes $1 + \text{scale}\cdot(f-1)$.

**Table A.9** Detection rate, blended, pooled over start days (90 trials per cell; 95 %
intervals in `dose_response.csv`).

| Persona | Episode | ×0.5 | ×0.75 | ×1 | ×1.5 | ×2 |
| --- | --- | --- | --- | --- | --- | --- |
| sleep_sensitive | mania-like | 0.29 | 0.61 | 0.79 | 0.98 | 1.00 |
| sleep_sensitive | depression-like | 0.33 | 0.47 | 0.69 | 0.94 | 1.00 |
| activity_sensitive | mania-like | 0.36 | 0.44 | 0.47 | 0.70 | 0.80 |
| activity_sensitive | depression-like | 0.00 | 0.00 | 0.11 | 0.57 | 0.94 |
| vague | mania-like | 0.01 | 0.04 | 0.28 | 0.72 | 0.81 |
| vague | depression-like | 0.31 | 0.31 | 0.31 | 0.61 | 0.76 |

Detection rises with the size of the change in every cell, which shows that the score responds
to the injected change and not to chance. Some parts of the curves stay flat at small scales,
for example `vague` depression-like at 0.31 and `activity_sensitive` mania-like day ~65 at 0.40
(Figure A.5). These flat parts are background alerts, not the injection. At the brief's
magnitudes (×1), the step changes are small compared with this person's day-to-day step
variability (SD ≈ 40 % of the mean). Activity-only detection is therefore weak until the changes
are larger.

![Dose-response](appendix/figures/paper_dose_response.png)

**Figure A.5** Detection by size of the injected change, per start day. The dashed line marks the
brief's magnitudes.

### A.4.6 Confounder weeks

A travel or exam week was injected, tagged by the user or not. The table shows the share of
trials with any alert in the week plus 7 days (60 trials per cell).

| Persona | Travel, untagged | Travel, tagged + suppression | Exam, untagged | Exam, tagged + suppression |
| --- | --- | --- | --- | --- |
| activity_sensitive | 0.80 | 0.40 | 0.28 | 0.00 |
| sleep_sensitive | 0.90 | 0.00 | 0.50 | 0.00 |
| vague | 0.90 | 0.00 | 0.00 | 0.00 |

Travel weeks look mania-like (later rhythm, more movement) and usually alert. Exam weeks alert
less often. Tagging alone lowers the baseline weight of those days but leaves the deviation
visible (brief behaviour). Suppressing alerts on tagged days removes almost all confounder
alerts, and it does not change the false-alert rate on unmodified data (Table A.7). The accepted
trade-off is that a real episode during a tagged week is hidden as well.

---

## A.5 Evidence for individual design choices

These experiments isolate single design decisions. A.5.1–A.5.3 come from
`docs/appendix/appendix_benchmarks.py`. A.5.4 and A.5.5 were recorded in `PLAN.md` when the
decisions were made. They used the settings of that time (5 repeats per cell, and partly an
older threshold), so compare their rows with each other, not with Section A.4.

### A.5.1 Robust baseline (median/MAD rather than mean/SD)

Wearables produce gross glitches: a watch that logs a 30-minute "night", or a step counter that
double-counts. To test the effect, a share of the person's real weekday values was replaced by
values 6 SD from the mean (500 random draws per cell). The table shows how far each estimator
moves, in units of the clean SD.

**Table A.10** Shift in location (in clean SDs) and spread (ratio to clean) for `sleep_duration`
(227 weekday nights). `sleep_onset` and `steps` behave almost identically
(`results/robust_estimator.csv`).

| Contaminated days | Median shift | Mean shift | MAD spread ratio | SD spread ratio |
| --- | --- | --- | --- | --- |
| 2 % | 0.02 | 0.13 | 1.05 | 1.32 |
| 5 % | 0.04 | 0.29 | 1.11 | 1.62 |
| 10 % | 0.10 | 0.61 | 1.26 | 2.04 |
| 20 % | 0.25 | 1.19 | 1.53 | 2.55 |

With 5 % glitch days the mean moves 7 times further than the median, and the SD grows 62 %
against 11 % for the MAD. A wider SD widens every band and hides real episodes. The robust
estimators keep the baseline and the band close to the clean values.

### A.5.2 Persistence on the raw score: a single outlier day does not fire

On 20 random well-covered days (day ≥ 30), **one day** was given the mania-like change at ×1, ×2
and ×4 the episode size (no ramp). This gives 60 trials per variant and size across the three
personas. A trial counts as an alert if a new alert, absent on the unmodified data, fires within
7 days. The variants are:

- **full rule**: the rule in A.2.5.
- **no persistence**: $k = 1$ of $n = 1$, EWMA kept.
- **raw threshold**: no EWMA and no persistence.

**Table A.11** Share of single-day spikes that cause a new alert (95 % CI).

| Variant | ×1 | ×2 | ×4 |
| --- | --- | --- | --- |
| **full rule** | **0.10** (0.05–0.20) | **0.13** (0.07–0.24) | **0.15** (0.08–0.26) |
| no persistence | 0.12 (0.06–0.22) | 0.35 (0.24–0.48) | 0.70 (0.57–0.80) |
| raw threshold | 0.12 (0.06–0.22) | 0.48 (0.36–0.61) | 0.65 (0.52–0.76) |

Without persistence, the number of false alerts grows with the size of the spike: one extreme
day is enough. With the full rule it stays flat at 10–15 % whatever the size. Every remaining
case was checked. Each of these spikes landed within $n$ days of days whose unmodified
mania-like score was already above threshold on at least $k-1$ days, so the spike completed an
almost-met window. No spike on an otherwise quiet stretch fired an alert. The unit test
`test_alerts.py::test_single_outlier_never_fires` checks the same property.

### A.5.3 Runtime

A full replay of 839 days for one persona takes about **0.4 s** (median of 5 runs; ≈ 0.5 ms
per day), measured on an Apple Silicon Mac. It covers the baseline history for 11 features × 2
day types, the daily scores and the alert rule. Scoring the free-text answers with the NLI
model happens once, at onboarding, and is not part of this time. The full evaluation
(onboarding, calibration, 7 settings, episodes, confounders, operating curve and
dose-response) takes 3 min 17 s in parallel processes.

**Table A.12** NLI scorer separation. For each feature, hand-written answers that clearly
describe a change ("high") were compared with answers about *neighbouring* features ("low"),
which tests for leakage. Mean score $a$, mania hypothesis set and weekend set (the depression
set uses the same sentences). Required margin: 0.3.

| Feature | High answers: mean a | Low answers: mean a | Margin | Direction correct |
| --- | --- | --- | --- | --- |
| sleep_duration | 0.52 | 0.09 | 0.43 | 3/3 |
| sleep_onset | 0.99 | 0.00 | 0.99 | 3/3 |
| wake_time | 0.96 | 0.02 | 0.94 | 2/2 |
| night_awakenings | 0.96 | 0.01 | 0.95 | 2/2 |
| sleep_variability | 0.67 | 0.00 | 0.67 | 2/2 |
| steps | 0.96 | 0.09 | 0.87 | 2/2 |
| activity_timing | 0.82 | 0.02 | 0.80 | 2/2 |
| activity_variability | 0.97 | 0.04 | 0.92 | 2/2 |
| distance | 0.71 | 0.22 | 0.49 | 2/2 |
| weekend: onset / wake / duration / steps | 0.99 / 0.93 / 1.00 / 1.00 | 0.00 | ≥ 0.93 | all |

Every feature separates by more than the 0.3 margin, with the correct direction, including the
Danish examples. The weakest margins are `sleep_duration` (0.43) and `distance` (0.49). Their
high answers score lower than for the other features, and for `distance` the low answers score
higher (0.22). Earlier hypothesis
wordings that named the state ("when my mood is high …") confused high and low periods, so every
sensitivity question is now asked per state and no hypothesis names the state.

### A.5.4 Watch wear out of the score

With watch wear in the score (the brief's behaviour), it was the top reason in 13 of 27 alerts
on the real data ("you've worn your watch less"). That is mostly charging or forgetting, and
less wear already shows up as fewer steps. Taking it out made more room for real signals:

| Setting | Detection | Day 3 | Day 14 | Day ~65 | Alerts on real data |
| --- | --- | --- | --- | --- | --- |
| wear in, θ = 0.2 | 0.32 | 0.07 | 0.40 | 0.50 | 27 |
| wear out, θ = 0.2 | 0.32 | 0.17 | 0.30 | 0.50 | 11 |
| **wear out, θ = 0.15 (re-calibrated, current)** | **0.46** | 0.27 | 0.53 | 0.57 | 18 |

The cost: wrong-state alerts during episodes rose from 6 % to 13 % of trials. The later
one-message-per-window rule (A.2.5) addresses this.

### A.5.5 Delayed baseline (tested, rejected)

The idea was that a day joins the sensor baseline only `delay_days` later. An ongoing change is
then scored against the baseline from before it, instead of being learned as normal.

| Delay | Detection | Day 3 | Day 14 | Day ~65 | Worst false alerts / 30 d |
| --- | --- | --- | --- | --- | --- |
| **0 (current)** | **0.32** | 0.07 | 0.40 | 0.50 | 0.87 |
| 7 days | 0.32 | 0.17 | 0.30 | 0.50 | 0.73 |
| 14 days | 0.28 | 0.17 | 0.13 | 0.53 | 0.87 |

There was no overall gain. The weighted median barely moves during a 5–21-day episode, and
alerts fire after a median of 5 days, before the episode could be absorbed. A delay mainly keeps
the wide early self-report spread for longer, which costs detection at day 14. Early misses
therefore come from the **wide early spread**, not from the episode leaking into the baseline.

### A.5.6 Unit tests

The repository has 159 automated tests (`pytest`). 16 of them use the real NLI model, and 4 use
the real data file. On 2026-11-29, **all 159 passed** (about 1 min). The tests check, among
other things:

- λ = 1 at $n_\text{eff} = 0$, λ = 0.5 at $n_\text{eff} = k$, and λ is never below λ_min.
- The day-0 profile equals the onboarding values exactly.
- Days with too little wear do not change the baseline.
- **No look-ahead**: changing day $t$'s data does not change day $t$'s profile.
- A deviation in the unexpected direction adds nothing to $D$.
- A single outlier day never fires an alert; a sustained episode does.
- The cooldown blocks a second alert.
- The episode update $w(m)$ behaves as specified on synthetic confirmed episodes.
- High and low example answers separate for every feature (Table A.12).
- No message contains a forbidden word (manic, mania, depressed, depression, bipolar, episode).

---

## A.6 Limitations

- **One person, synthetic personas.** All sensor data comes from one person. The personas'
  answers do not describe that person, which drives several findings: biased self-reports hide
  episodes in the same direction, and personalisation is penalised when the answers do not match
  the injected change.
- **Generic injected episodes.** The episodes use the brief's fixed magnitudes. They are not
  shaped by each persona's own answers, and they are not real episodes.
- **Calibration on the evaluation data.** The threshold is chosen on the same unmodified data the
  false-alert rates are measured on. The stability check (A.4.1) shows it moves by one grid step
  on part of the data.
- **Correlated repeats.** The 30 repeats per cell share the same underlying days. The confidence
  intervals understate the uncertainty about other people.
- **Hand-set population priors.** The fallbacks for the `vague` persona are placeholders, partly
  checked against literature (`docs/LITERATURE_PRIORS.md`).
- **No forgetting by default.** The sensor part uses every past valid day (`window_days: 0`), so
  a lasting change of habits is absorbed slowly. A rolling window is implemented but has not been
  evaluated.
- **Missing versus zero.** A night where the watch was worn but recorded no sleep is treated as
  missing, not as "no sleep".

---

## A.7 Reproducing the numbers

```bash
uv sync                                        # or: uv pip install -e . pytest
python -m pipeline download-model              # once: the ~1 GB NLI model (only network step)
python -m pipeline evaluate                    # A.4: outputs/metrics/summary.md + *.csv, figures (~3 min)
python docs/appendix/appendix_benchmarks.py    # A.2 tables, A.5.1–A.5.3 → docs/appendix/results/ (~1 min)
pytest                                         # A.5.6 (~1 min; pytest -m "not nli" skips the model)
```

The raw health export (`data/raw/health_data.csv`) is special-category data under GDPR Art. 9
and is not in the repository. Every run is seeded (`simulation.seed: 42`). Re-running
`evaluate` on 2026-11-29 reproduced the previous `summary.md` byte for byte.

| Section | Source file |
| --- | --- |
| A.4.1–A.4.6 | `outputs/metrics/summary.md`, `calibration*.csv`, `episodes*.csv`, `paired_vs_blended.csv`, `false_alarms.csv`, `operating_curve.csv`, `dose_response.csv`, `confounders_summary.csv` |
| Table A.5 | `outputs/metrics/episodes.csv`: `detected` and `matching_alert_without_injection`, scale 1 |
| Tables A.1, A.2, A.10–A.12 | `docs/appendix/results/*.csv` |
| A.5.4, A.5.5 | `PLAN.md`, phase log entries of 2026-11-11 |
| Figures | `docs/appendix/figures/` (copied from `outputs/figures/paper_*.png`) |

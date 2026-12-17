# Appendix: The personal-baseline deviation algorithm

*LaTeX version: [appendix/appendix_algorithm.tex](appendix/appendix_algorithm.tex), the same
content.*

The algorithm learns one person's baseline for nine daily features: sleep duration, bedtime,
wake time, awakenings, sleep regularity, steps, activity timing and variability, and phone
distance. It flags sustained deviations in the direction the person expects for a high
(mania-like, $M$) or low (depression-like, $D$) period.

On day 0 there is no sensor history, so the baseline starts from the onboarding questionnaire.
The sensor data takes over as valid days accumulate.

Free-text answers are scored locally with a zero-shot NLI model: $a = \max(p_\uparrow,
p_\downarrow)$, and the direction comes from the larger of the two. A feature's sensitivity is
$w_f^S = \sum_q r_q c_q a_q / \sum_q r_q c_q$ over the questions about it, where $r_q$ is the
item reliability and $c_q$ the answer confidence. Missing or vague answers fall back to
population defaults.

**Algorithm 1.** Daily replay for one person. Each day uses only earlier days.

```text
Input: answers → SR_f, SR_σ,f, k_f; sensitivities w_f^S, directions s_f^S, bands τ_f^S = 3 − 1.5·w_f^S
for each day t:
    for each feature f (baseline of t's day type: weekday or weekend):
        n  ← Σ_{d<t} v_d                      ▷ v_d: valid-day weight, lower on tagged or episode days
        x̄, s ← weighted median and 1.4826·weighted MAD of the valid days d < t
        λ  ← 1 if n = 0, else max(0.1, k_f / (k_f + n))
        μ  ← λ·SR_f + (1 − λ)·x̄
        σ² ← (λ·SR_σ,f² + (1 − λ)·s²) · (1 + 1/(k_f + n))
        z_t,f ← (x_t,f − μ) / σ               ▷ missing if day t is not valid
    for S in {M, D}:
        D_t^S ← Σ_f w_f^S · min(4, max(0, s_f^S·z_t,f − τ_f^S)) / Σ_f w_f^S
        D̃_t^S ← EWMA of D^S
        if D̃_t^S ≥ θ and D^S ≥ θ on k of the last n days:
            alert, unless in the cooldown or on a tagged day
    if the user confirms an alert:
        its days get v_d = 0.2;  w_f ← (2·w_f + m·ŵ_f) / (2 + m) over m episodes
```

**Parameters.**

- **$k_f$:** 10 for bedtime and wake time, 7 for duration, 5 for sleep regularity and 3 for the
  others, multiplied by $r_q c_q$. Population fallbacks use $r = 0.5$.
- **Item reliability $r_q$:** structured 1.0, structured with text 0.9, conversational with a
  follow-up 0.8, conversational 0.7.
- **Alert rule, fast / slow onset:** EWMA $\alpha$ 0.5 / 0.25, 2 of 3 / 4 of 7 days, cooldown 7 / 14
  days. Only one message covers a window of days.
- **Threshold $\theta = 0.15$:** the lowest value that gives at most 1 false alert per 30 days for
  every persona on unmodified data. It was chosen before any episode was scored.

**Evaluation.** One person's Apple Health data (839 days) was replayed with three synthetic
onboarding personas: sleep-sensitive, activity-sensitive and vague. Two kinds of episode were
injected:

- **Mania-like:** sleep −2 h, bedtime +90 min, steps ×1.4, lasting 5–10 days.
- **Depression-like:** sleep +1.5 h, wake time +90 min, steps ×0.5, lasting 10–21 days.

Each started on day 3, 14 or ~65, with 30 seeded repeats per combination: 540 trials per
setting. An episode counts as detected if a matching alert fires between its start and 7 days
after its end. Every setting was also replayed without the injection, so alerts that would have
fired anyway can be separated out. Table 2 tests two design choices directly: robust statistics
against sensor glitches, and the persistence rule against single extreme days.

**Table 1.** Baseline variants on the same 540 episodes. "Caused" excludes detections where the
same alert also fires without the injection. False alerts are for the worst persona on
unmodified data. $p$ is the exact McNemar test against blended.

| Setting | Detection | Caused by injection | False alerts / 30 days | $p$ |
| --- | --- | --- | --- | --- |
| **Blended (proposed)** | **0.44** | **0.34** | **0.80** | – |
| Blended, sensitivity off ($w = 0.5$) | 0.43 | 0.37 | 0.37 | 0.57 |
| Self-report only ($\lambda = 1$) | 0.31 | 0.29 | 1.20 | < 0.001 |
| Sensor only ($\lambda = 0$) | 0.50 | 0.31 | 1.17 | 0.007 |

**Table 2.** Tests of individual design choices (real data, seeded).

| Choice | Test | With | Without |
| --- | --- | --- | --- |
| Median / MAD (vs. mean / SD) | 5 % glitch days: location shift, in SDs | 0.04 | 0.29 |
| | 5 % glitch days: spread inflation | ×1.11 | ×1.62 |
| Persistence, $k$ of $n$ days | one-day spike (×4): share that alerts | 0.15 | 0.70 |

**Findings.**

- **Detection grows with time since onboarding:** 0.27, 0.48 and 0.57 for episodes starting on
  day 3, 14 and ~65. The median delay is 5 days. Early misses come from the wide self-report
  spread, not from episodes leaking into the baseline: delaying the baseline by 7 days did not
  help.
- **Blending works** (Table 1). Of the three baseline types, it has the most detections caused
  by the injection, and fewer false alerts than either pure source. Sensor only looks better on
  raw detection, but 37 % of its hits also fire without an episode.
- **Personalisation helps only when the answers match the episode.** It gives 0.69 vs. 0.33 for
  the sleep-sensitive persona's depression-like episodes, but 0.11 vs. 0.33 for the
  activity-sensitive persona, who said their sleep does not change. Overall the difference is
  not significant.
- **The score tracks the size of the change.** Detection rises in every cell as the injected
  change is scaled from ×0.5 to ×2, for example from 0.29 to 1.00 for sleep-sensitive mania-like
  episodes.
- **Travel weeks look like a high period.** Untagged travel weeks alert in 80–90 % of trials, and
  suppressing alerts on tagged days removes most of them.

**Limitations.** All sensor data comes from one person, and the personas' answers do not
describe that person. The injected episodes are generic. The threshold is calibrated on the same
data it is evaluated on, and the repeats share the same underlying days. So the results say
nothing about other people, and nothing here is clinical performance. The system is not
diagnostic.

**Reproduction.** Run `python -m pipeline evaluate` (seed 42, about 3 min) and
`python docs/appendix/appendix_benchmarks.py`. All 159 unit tests pass, including the tests for
no look-ahead, for λ being 1, 0.5 and its floor at the right points, and for "a single outlier
day never fires".

# Literature check: status

Short overview of `docs/LITERATURE_PRIORS.md` (sources, numbers and grades are there).
Updated 2026-11-18.

## Applied

Only the weekend gaps were changed in `config/population_priors.yaml`. They are the only values with
device-measured support (grade B), and the old values contradicted each other.

| Feature | Old | New | Source |
|---|---|---|---|
| sleep_onset weekend_gap | +45 min | +25 min | Willoughby 2023 (Oura): +15 to +35 min |
| wake_time weekend_gap | +60 min | +45 min | Willoughby 2023: +30 to +60; Kelly 2022 (UKB): +33 |
| sleep_duration weekend_gap | +0.5 h | +0.35 h | 45 - 25 min; inside Willoughby 2023 and Ong 2019 |

Effect on the evaluation: none. The population gap is used only when the weekend question is skipped,
and all three personas answer it. The calibrated threshold (0.15) still holds.

## Confirmed, kept as is

- sleep_duration mean 7.0 h and sd 1.0 h
- wake_time mean 07:15
- steps mean 7,000
- Depression: lower activity (strong), less mobility (moderate to strong)
- Mania: shorter sleep (moderate)
- bipolar_2 milder mania (direction only; the 0.7 size is an assumption)

## Open: for the group to decide

These conflict with the literature, but the evidence is too weak or indirect to choose a new number.

| Item | Now | Issue | Evidence |
|---|---|---|---|
| Mania steps | w 0.5, s +1 | Meta-analyses find *lower* mean activity; mania shows up as variability, not level | inconsistent |
| Depression sleep_duration | w 0.5, s +1 | No objective difference in actigraphy | inconsistent |
| Depression night_awakenings | w 0.3 | Best-supported depression sleep effect (WASO); w may be too low | moderate |
| Depression activity_variability | s -1 | One small study found it *higher* | weak, opposite sign |
| Mania sleep_onset | s +1 | Review says "advanced" (earlier) sleep in mania | weak, sign unsupported |
| activity_timing mean | 14.5 h | UKB activity midpoint is 13.7 h | weak |
| night_awakenings | count | Wearables report minutes (WASO); no normative count exists | unit mismatch |
| watch_wear_hours mean | 16 h | No source; already out of the score (`adherence_in_score: false`) | none |

Changing any w or s changes the scores, so the threshold must be re-calibrated (`python -m pipeline evaluate`).

## No source found (hand-set assumptions)

Within-person SD of steps; `activity_variability`, `distance`, `sleep_variability` and `watch_worn_at_night`
values; all numeric weights w; the size of the `sensitivity_by_type` multipliers.

## Caveats

- Most clinical evidence is from abstracts and compares groups (patients vs controls), not changes within one person.
- Three sources are preprints (Willoughby 2023, Messman 2021, Hurwitz 2026).

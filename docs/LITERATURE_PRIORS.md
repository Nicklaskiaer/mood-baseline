# Literature check of `config/population_priors.yaml`

Status: proposal for group review. Nothing in `config/` has been changed. Written 2026-11-16.
Scope: not a systematic review (see Limitations). Every number below was read in a source during this session. The source is marked **FT** (full text read via Scite), **AB** (abstract only, via Scite or PubMed record) or **PP** (preprint, not peer reviewed). "Derived" means I computed it from a quoted number and show the arithmetic. DOIs were checked with Scite `verify_papers`: all cited DOIs resolved and none carries a retraction or editorial notice.

This is group-level research context for tuning a monitoring prototype. It is not a diagnostic claim and none of the values below says anything about an individual.

## 1. Summary

**What the literature supports**

- Device-measured weekday sleep duration for working-age adults sits around 6.7 to 7.3 h depending on device and population (Oura mean age 44: women 425 min, men 399.5 min; UK Biobank accelerometer mean 7.30 h at age 44 to 79). The current 7.0 h mean is inside that range. Keep.
- The weekday-to-weekend shift in sleep timing is smaller than the file assumes for onset and about right for wake: Oura onset +15 to +35 min, wake +30 to +60 min; UK Biobank wake +33 min overall, +60 min in 40 to 49 year olds, +17 min in 60 to 69 year olds.
- The within-person night-to-night SD of sleep duration is about 0.9 to 1.4 h (UK Biobank 0.93 h; pooled healthy sleepers 67 to 86 min). The current sd of 1.0 h is in line.
- Daily steps: device-measured central values from 5,100 to 8,900 steps/day across cohorts, so the 7,000 mean is inside the range. Weekdays have more steps than weekends in the two studies read, but their abstracts give no size.
- Direction of change, depression: lower daytime activity is the most consistent finding (case-control standardised mean differences of about 0.8 and 1.3 in magnitude in two meta-analyses), followed by reduced mobility and longer wake after sleep onset. Lower watch wear is also reported with depressive symptoms (All of Us Fitbit preprint).
- Direction of change, mania: shorter sleep is the best-supported sleep signature. Activity is the weak point: the 2017 systematic review concludes mania is better characterised by variability and predictability of activity than by its mean level.

**Where current values are clearly off or internally inconsistent**

1. `sleep_onset` weekend gap 45 min versus `wake_time` weekend gap 60 min implies only 15 min more sleep, yet `sleep_duration` weekend gap is 30 min. The three entries disagree with each other. Wearable data give onset +15 to +35 and wake +30 to +60 min, which imply about +5 to +25 min of sleep.
2. `night_awakenings` (a count) has no usable literature value. Wearables report WASO in minutes (Oura country means 39 to 48 min) or episode counts that are not comparable. The unit mismatch cannot be resolved from the literature.
3. Mania `steps` w = 0.5 (tied second-highest of 11) is not matched by the actigraphy evidence. Meta-analyses find lower mean activity in bipolar disorder across states, and the review that does report higher activity in mania is narrative. Evidence grade: inconsistent.
4. Depression `sleep_duration` w = 0.5 and s = +1: the objective evidence is mixed. A 14-day actigraphy study found no objective sleep difference in current depression or anxiety; self-report showed both shorter and longer sleep. Grade: inconsistent.
5. Depression `activity_variability` s = -1: the one actigraphy study that measured variability found it higher in bipolar depression (minute-level SD over 24 h). Metrics differ from the pipeline's 7-day SD of daily steps, so this is a flag, not a refutation.
6. Mania `sleep_onset` s = +1: a 2026 systematic review summarises mania/hypomania as "shorter/advanced sleep". "Advanced" points the other way from "later bedtime". Not enough to flip the sign, but the sign is not supported.

**Unsupported (kept as hand-set assumptions):** within-person SD of daily steps, `activity_variability` mean, `distance` mean and sd, `activity_timing` weekend gap, `sleep_variability` mean and sd (7-day SD of onset), `watch_wear_hours` and `watch_worn_at_night` mean and sd, all numeric weights w, and the `sensitivity_by_type` multipliers (direction supported, size not).

**Important caveat on every SD.** The pipeline `sd` is a within-person day-to-day spread. Most cohort papers report between-person SD. Where only a between-person SD exists I say so and do not propose it as a replacement.

## 2. Table 1: baseline values per feature

Current values are copied from `config/population_priors.yaml`. Grades: **A** device-measured, large sample, same quantity as the pipeline; **B** device-measured but a different metric, population or kind of SD; **C** abstract-level, qualitative, small or unrepresentative; **D** no verified source found.

Common source context (cite keys in References): UKB = UK Biobank, wrist Axivity AX3, 7 days, ages 43 to 79, volunteers who are healthier and higher socio-economic position than the UK population (Jones et al., 2019, FT).

| Feature | Current (mean / sd / weekend_gap / by_age) | Literature value(s), with population, device, n | Kind of SD | Proposed | Grade | Key |
|---|---|---|---|---|---|---|
| sleep_duration (h) | 7.0 / 1.0 / +0.5 / young 7.5, older 6.8 | UKB accelerometer, n=85,502: mean 7.30, between-person SD 0.86 (Table 1, FT). A second UKB paper, n=82,995, same cohort, different GGIR processing: 17.3% <5 h, 26.0% 5-6 h, 33.5% 6-7 h, 18.7% 7-8 h, 4.6% >8 h, i.e. 76.8% below 7 h (FT). The two UKB papers disagree; I could not resolve why. Oura ring, n=226,187, mean age 44.4, weekday country-adjusted means: women 425 min, men 399.5 min (PP, FT). Derived overall: 0.5986 x 399.5 + 0.4014 x 425 = 409.7 min = 6.83 h (uses the stated 59.86% male share; approximate). Fitbit, n=23,680 aged 15-80 (Australia, NZ, Singapore, Hong Kong, South Korea), weekdays: at least 7 h in 61-66% (Oceania) and 27-34% (East Asia); weekday minimum at age 46-55 (FT). | mean: between-person | keep 7.0 | B | Jones 2019; Zhu 2019; Willoughby 2023 (PP); Ong 2019 |
| sleep_duration by_age | young 7.5, older 6.8 | Duration falls with age (Jonasdottir 2020, 11.14 million nights, 69,650 adults 19-67 y, 47 countries, wearables; AB). Fitbit weekday curve is quadratic with a minimum at 46-55 y, i.e. the middle band is not higher than the older band on weekdays (Ong 2019, FT). No numbers for 16-29 y in any source read. | - | keep; note middle-vs-older ordering is not supported on weekdays | C | Jonasdottir 2020; Ong 2019 |
| sleep_duration sd | 1.0 | Within-person SD over nights: UKB mean 0.93 h (between-person SD of that SD 0.57 h), n=85,068 (Jones, FT). Pooled 8 datasets of healthy sleepers, n=2,404: intraindividual SD 67.04 to 85.80 min (diary, actigraphy, EEG) (PP, AB). | within-person | keep 1.0 (range 0.9-1.4 h) | A/B | Jones 2019; Messman 2021 (PP) |
| sleep_duration weekend_gap | +0.5 h (30 min) | Oura: +5 to +25 min (PP, FT). Fitbit: +8 to +54 min, exception South Korean users aged 66-80 (FT). Weekday-to-weekend sleep extension larger when weekday sleep is shorter (Oura, B = -0.158 per minute of weekday TST, PP). UKB paper 1 found no significant weekday/weekend duration difference (FT). | difference of means | 0.35 h (derived, see 2a) | B | Willoughby 2023; Ong 2019; Zhu 2019 |
| sleep_onset (min after 18:00) | 330 (23:30) / 60 / +45 / young 360, older 300 | No source read reports a mean bedtime clock time. UKB sleep midpoint mean 26.99 h from previous midnight = 02:59, between-person SD 0.91 h (Jones, FT). Derived: with mean duration 7.30 h, onset is at or before 02:59 - 3.65 h = 23:20 (the sleep window is at least as long as summed sleep, so onset is earlier). Consistent with 23:30 weekday. Direction by age: onset and offset advance with age (Jonasdottir 2020, AB; Kelly 2022, FT). Weekend: Oura onset +15 to +35 min (PP). | mean: between-person | keep mean; weekend_gap 25 (midpoint of 15-35) | B/C | Jones 2019; Kelly 2022; Willoughby 2023 |
| wake_time (min after 00:00) | 435 (07:15) / 60 / +60 / young 465, older 405 | UKB actigraphic sleep offset, n=79,161, mean age 56.55: weekday 07:03 (between-person SD 1:03), weekend 07:36; mean weekday/weekend difference 0:34 h (Kelly 2022, FT). By age 40-49 / 50-59 / 60-69: +1:00 / +0:37 / +0:17 h (actual difference, FT). Oura weekend wake +30 to +60 min (PP). | between-person | mean keep; weekend_gap 45 (see 2a) | A | Kelly 2022; Willoughby 2023 |
| night_awakenings (count) | 1.5 / 1.5 / 0 / older 2.5 | Unit mismatch. Oura WASO, weekday country range 39.1-48.0 min (PP, FT). UKB "number of sleep episodes" mean 17.25 (SD 3.59), not a count of awakenings (Jones, FT). Awakenings increase with age and are more prevalent in women (Jonasdottir 2020, AB); WASO increases with age (Ohayon 2004 meta-analysis of PSG and actigraphy in healthy people, AB). Actigraphy awakening counts depend on the wake-threshold setting, and I found no normative count. | - | no change; no verified count; direction of by_age supported | D (value), C (age direction) | Willoughby 2023; Jones 2019; Jonasdottir 2020; Ohayon 2004 |
| sleep_variability (min; 7-day SD of onset) | 45 / 20 / 0 | No verified number for within-person SD of sleep onset. Onset variability is higher than wake variability, and onset and duration variability are nearly constant across adult age and higher on weekends (Willoughby 2023, PP, FT; Jonasdottir 2020, AB). The pipeline `sd` here is the spread of a rolling SD, a second-order quantity no source reports. | within-person (1st order) | no change | D | Willoughby 2023; Jonasdottir 2020 |
| steps (/day) | 7000 / 3000 / -500 / older 6000 | All of Us, Fitbit, n=6,042 (73% female, median age 56.7): median 7,731 (IQR 5,867-9,827) (AB). Derived between-person SD: (9,827 - 5,867) / 1.349 = 2,935 (assumes near-normal, but step counts are right-skewed, so rough). HCHS/SOL, Actical accelerometer, n=12,528, US Hispanic/Latino 18-74 y: median 6,770 (AB). America On the Move, pedometer, 2003, 1,136 adults: mean 5,117 (self-selected sample; AB). Sumter County SC pedometer, n=209, mean age about 48: 5,931 +/- 3,664 (AB). Australian workers, pedometer, n=185: 8,873 +/- 2,757 (AB). Pooled 15 cohorts, n=47,471: quartile medians 3,553 / 5,801 / 7,842 / 10,901 (AB). Younger age is associated with more steps (Bassett 2010, AB). | between-person for all SDs above | keep mean 7000; keep sd 3000 unchanged (no within-person source; the between-person SDs 2,757 to 3,664 are similar, which is not evidence about the within-person SD) | B | Master 2022; Moore 2023; Bassett 2010; Tudor-Locke 2004; Miller 2004; Paluch 2022 |
| steps weekend_gap | -500 | Weekday steps are higher than weekend steps (Tudor-Locke 2004; Miller 2004; both AB, no magnitude in the abstracts). | - | keep, direction only | C | Tudor-Locke 2004; Miller 2004 |
| steps by_age | older 6000 | Direction only (Bassett 2010, AB; Martin 2014 NHANES accelerometer n=5,788: nonsedentary activity falls with age in men, light activity roughly constant in women, AB). No age-band step medians in any abstract read. | - | keep | C | Bassett 2010; Martin 2014 |
| activity_timing (step-weighted hour) | 14.5 / 1.5 / +1.0 | UKB midpoint of most active 10 h (M10): mean 13.70 h (13:42), between-person SD 1.21 h, n=85,723 (Jones, FT). M10 midpoint is not the same as the step-weighted mean hour, but both locate the centre of daytime activity. Suggests 14.5 may be about 0.8 h late; UKB age (44-79) is older than the 16-49 bands. No weekend value found. | between-person | no change; flag | C (mean), D (gap, sd) | Jones 2019 |
| activity_variability (7-day SD of steps) | 2500 / 1200 / 0 | No verified source. | - | no change | D | - |
| distance (km/day) | 4.0 / 2.5 / 0 | No verified source for walking distance from a watch. GPS studies read give entropy, not km. | - | no change | D | - |
| watch_wear_hours | 16 / 5 / 0 | All of Us Fitbit, n=11,901 (PP): wear hours defined as hours with non-zero steps. At the common 10 h/day compliance threshold, 20.9% of data days were excluded in controls and 74.4% in people with major depressive disorder (AB). No mean hours found in the parts I read. A 16 h mean is therefore not supported and may depend on how the pipeline defines "worn". | - | no change; flag | C (direction), D (value) | Hurwitz 2026 (PP) |
| watch_worn_at_night | 0.7 / 0.45 / 0 | No verified source. | - | no change | D | - |

### 2a. Derivation of the proposed weekend gaps

- Onset gap: Oura range +15 to +35 min, midpoint 25 min.
- Wake gap: Oura range +30 to +60 min, midpoint 45 min. UKB overall mean is 33 min (age 40 to 79) and 60 min only in the 40 to 49 band, so 60 is the top of the evidence, not the centre.
- Duration gap: wake gap minus onset gap = 45 - 25 = 20 min = 0.33 h; rounded to 0.35. Oura reports +5 to +25 min directly, Fitbit +8 to +54 min, so 0.35 h (21 min) is inside both ranges.
- These midpoints are my choices, not values any study reports. The gaps matter only for the day-0 weekend baseline, but the alert threshold was calibrated against the current values, so any change needs re-calibration.

## 3. Table 2: direction and strength of change per feature and state

Current w and s from the file. Strength grades are ordinal: **strong** (several independent meta-analyses or large studies agree), **moderate** (one meta-analysis or several consistent primary studies), **weak** (single small study or narrative review), **inconsistent** (studies disagree), **none** (no verified evidence).

**Mapping to numeric w is a judgement call.** Literature gives standardised mean differences between patients and controls, mostly between-person and mostly in euthymic or mixed samples. It does not give how large a within-person z-score shift is during an episode, which is what w multiplies. I do not propose numeric w values. I propose only the ordering, and the group should decide how to turn it into numbers.

Reading the evidence base: nearly all quantitative sources are case-control comparisons of bipolar or depressed groups versus healthy controls. Episode-level (mania versus euthymia within person) evidence is sparse and mostly small. Knapen 2025 (13 patients enrolled, 8 analysed, 180 days of actigraphy) found sleep changes in the two weeks before mood episodes in 2 of 3 people with mania and 4 of 5 with depression, but at no higher rate than in stable phases, and with different features in different people (AB).

| Feature | State | Current w, s | What studies found | Proposed direction and ordinal strength | Key |
|---|---|---|---|---|---|
| sleep_duration | mania | 0.6, -1 | Impaired or reduced sleep induces and predicts manic episodes (narrative review, AB). Mania/hypomania "shorter/advanced sleep" (systematic review of 57 passive-sensing studies, AB). Individual prodromal change heterogeneous (Knapen 2025, AB). | decrease; moderate (best sleep signal for mania, but narrative sources and individual heterogeneity) | Plante 2008; Kutcher 2026; Knapen 2025 |
| sleep_duration | depression | 0.5, +1 | Actigraphy in current depression/anxiety (n=359, 14 days): no objective sleep difference; self-report both shorter and longer (Difrancesco 2019, AB). Meta-analysis: total sleep time longer in euthymic/remitted patients than controls, SMD -0.33 (95% CI -0.55 to -0.11); the abstract does not state TST for depressive patients (Tazawa 2019, AB). Rohani 2018 names sleep duration as a consistently correlated feature but its abstract gives no direction. | inconsistent; keep s = +1 only as an assumption | Difrancesco 2019; Tazawa 2019; Rohani 2018 |
| sleep_onset | mania | 0.5, +1 | "Shorter/advanced sleep" in mania/hypomania (Kutcher 2026, AB). No verified quantified onset result for mania. | direction unclear; none to weak. The sign +1 is not supported | Kutcher 2026 |
| sleep_onset | depression | 0.3, +1 | Depression linked to "later/variable sleep" and lower daytime light (Kutcher 2026, AB). Bipolar cases are more evening-type than controls: ES 0.33 (95% CI 0.12-0.54), self/observer ratings, 30 studies, 2,840 cases (Meyrel 2021, AB). | later; weak to moderate | Kutcher 2026; Meyrel 2021 |
| wake_time | mania | 0.3, -1 | Advanced sleep in mania (Kutcher 2026, AB). | earlier; weak | Kutcher 2026 |
| wake_time | depression | 0.5, +1 | "Later" sleep in depression (Kutcher 2026, AB). Nothing else verified for wake time specifically. | later; weak | Kutcher 2026 |
| night_awakenings | mania | 0.2, +1 | No verified evidence for mania. | none | - |
| night_awakenings | depression | 0.3, +1 | Wake after sleep onset longer in depression than controls: SMD -0.729 (95% CI -1.20 to -0.25), 38 studies, n=3,758 (sign as reported; longer WASO) (Tazawa 2019, AB). | more; moderate. Among sleep features this is the best-supported depression effect, so w = 0.3 may be low relative to sleep_duration | Tazawa 2019 |
| sleep_variability | mania | 0.4, +1 | Variability of sleep-wake variables most consistently impaired in interepisode bipolar disorder, 21 studies (Ng 2015, AB). Variability and activity parameters improve classification of euthymic bipolar cases (n=61 vs 61, AUC 0.86 combined model) (Krane-Gartiser 2019, AB). Both are between-group, mostly euthymic, not mania-specific. | higher in bipolar disorder in general; state-specific strength unknown. weak (for mania specifically) | Ng 2015; Krane-Gartiser 2019 |
| sleep_variability | depression | 0.3, +1 | "Later/variable sleep" in depression (Kutcher 2026, AB). Same caveats as above. | higher; weak to moderate | Kutcher 2026; Ng 2015 |
| steps / motor activity | mania | 0.5, +1 | Systematic review of 56 studies: most robust finding is lower mean activity in euthymia and depression; mania is better characterised by "robustness, variability, predictability, or complexity" than mean level (Scott 2017, AB). Meta-analysis of 13 studies (n=821): decreased activity mean in bipolar patients, which "might be generalized" to manic, depressed and euthymic phases (De Crescenzo 2017, AB). Narrative synthesis: mania/hypomania with "higher and more variable activity" (Kutcher 2026, AB). Self-rated activity correlates positively with YMRS (Faurholt-Jepsen 2015, AB). | inconsistent for mean level; higher/variable in the narrative review only | Scott 2017; De Crescenzo 2017; Kutcher 2026; Faurholt-Jepsen 2015 |
| steps / motor activity | depression | 0.6, -1 | Depressive patients less active than controls, SMD 1.27 (95% CI 0.97-1.57) (Tazawa 2019, AB). Daytime activity lower, SMD -0.76 (95% CI -1.05 to -0.47), 16 studies, 412 patients (Burton 2013, AB). Mean activity lower in bipolar depression (Scott 2017, AB; Krane-Gartiser 2014, AB, 12 inpatients vs 28 controls). Current depression/anxiety: gross motor activity 23.83 vs 27.4 mg (Difrancesco 2019, AB). Counter-evidence exists in individual samples (see Burton and Difrancesco contrasting-citation notes in Scite). | decrease; strong | Tazawa 2019; Burton 2013; Scott 2017; Difrancesco 2019 |
| activity_timing | mania | 0.3, +1 | No verified state-specific timing result. Lower relative amplitude of the rest-activity rhythm is associated with lifetime bipolar disorder (OR 1.11 per quintile, 95% CI 1.03-1.20) and MDD (OR 1.06, 1.04-1.08), n=91,105 UKB, cross-sectional (Lyall 2018, FT). Mania symptoms predicted lower circadian amplitude and rhythmicity in 146 young people (Robillard 2016, AB). Amplitude, not phase. | none for phase; amplitude is weak to moderate | Lyall 2018; Robillard 2016 |
| activity_timing | depression | 0.2, +1 | As above. Bipolar cases more evening-type (Meyrel 2021, AB). | none for phase | Meyrel 2021 |
| activity_variability | mania | 0.3, +1 | Variability of activity characterises mania (Scott 2017, AB; Kutcher 2026, AB). In mania, lower first-lag autocorrelation and higher high-frequency variance than controls (Krane-Gartiser 2014, AB, 18 inpatients). | higher; weak to moderate (metrics are minute-level, not 7-day SD of daily steps) | Scott 2017; Kutcher 2026; Krane-Gartiser 2014 |
| activity_variability | depression | 0.2, -1 | Bipolar depression: higher SD and RMSSD over 24 h than controls (Krane-Gartiser 2014, AB, n=12). Opposite sign to the file. | inconsistent; sign s = -1 not supported by the one study read | Krane-Gartiser 2014 |
| distance / mobility | mania | 0.4, +1 | No verified direct evidence. Patients in an affective state (manic or depressive) had lower location entropy than euthymia in one study (Faurholt-Jepsen 2021, AB, 46 BD, 31 HC); the abstract does not separate mania. | none to weak. Geolocation entropy, not km | Faurholt-Jepsen 2021 |
| distance / mobility | depression | 0.5, -1 | Bipolar depressed participants less mobile than euthymic (Faurholt-Jepsen 2021, AB); lower location entropy in BD than HC, B = -0.14 (95% CI -0.24 to -0.034), AUC 0.83. Geolocation features detect depression in BD: accuracy 0.849 (22 BD, 14 HC, 3 months) (Palmius 2017, AB). Home stay consistently correlates with depressive symptoms in 46 studies (Rohani 2018, AB). Reduced mobility in depression (Kutcher 2026, AB). | decrease; moderate to strong (small samples; phone GPS, not watch distance) | Faurholt-Jepsen 2021; Palmius 2017; Rohani 2018; Kutcher 2026 |
| watch_wear_hours / worn_at_night | mania | 0.2, -1 | No verified evidence. | none | - |
| watch_wear_hours / worn_at_night | depression | 0.3, -1 / 0.2, -1 | Lower wear time with depressive, anxiety and anhedonia symptoms; reduction larger after clinical diagnosis (All of Us Fitbit, n=11,901, PP, AB). Night wear: no evidence. Wear time itself is therefore informative about state, but it also reduces valid days. | decrease; weak (single preprint) | Hurwitz 2026 (PP) |

Device or smartphone use (calls, texts, keystrokes) is not a feature in this file. For reference only: call and message counts correlated positively with manic ratings (Faurholt-Jepsen 2015, AB) and Kutcher 2026 reports increased communication in mania.

Overall ordinal ranking I would defend from the evidence read:
- Depression: activity level (strong) > mobility (moderate to strong) > wake after sleep onset (moderate) > later or variable sleep timing (weak to moderate) > wear time (weak) > sleep duration and activity variability (inconsistent).
- Mania: shorter sleep (moderate) > activity variability (weak to moderate) > earlier/advanced wake (weak) > mean steps (inconsistent) > onset, mobility, awakenings, timing (none or weak).

## 4. `sensitivity_by_type`

| Entry | Current | Evidence | Verdict |
|---|---|---|---|
| bipolar_1 mania and depression | 1.0 / 1.0 | Reference group. | no change |
| bipolar_2 mania | 0.7 | BD-II patients had lower intensity of manic symptoms than BD-I in daily smartphone self-ratings over 9 months (n=53 BD-I, 31 BD-II, 15,975 observations) (Faurholt-Jepsen 2019, AB). In an actigraphy study of euthymic cases, a BD-II diagnosis was associated with higher risk of cases being misclassified as controls, which suggests a weaker actigraphic signature (Krane-Gartiser 2019, AB). No study read measures sensor-level activity or sleep change in hypomania against mania. | direction (milder) supported on self-rated symptoms; the size 0.7 is a hand-set assumption (grade C) |
| bipolar_2 depression | 1.0 | BD-II did not have lower mean mood or higher depressive symptom intensity than BD-I, but more mood instability during depression, B = 0.27 (95% CI 0.007-0.53) (Faurholt-Jepsen 2019, AB). | 1.0 is consistent; grade C |
| depression (unipolar), mania | 0.3 | No source read addresses mania-like sensor deviations in unipolar depression. A mania-like deviation in someone without bipolar disorder would be unexpected by definition, so a low multiplier is a modelling choice rather than an empirical estimate. | no evidence (grade D); keep as assumption |
| depression (unipolar), depression | 1.0 | Meta-analytic activity and WASO findings in depression pool unipolar and bipolar samples (Tazawa 2019; Burton 2013, which includes depression within bipolar disorder), so equal weighting is not contradicted, but unipolar-specific signatures are not separated in the abstracts. | consistent, not verified |

## 5. Proposed YAML (not applied)

Only values with some support are changed. Everything else stays as in the current file. Comments give citation keys from the References.

```yaml
# PROPOSAL, not applied. Changes limited to weekday->weekend gaps.
features:
  sleep_duration:  {weekend_gap: 0.35}   # derived: 45 min wake gap - 25 min onset gap = 20 min; inside Willoughby 2023 (+5..25 min) and Ong 2019 (+8..54 min)
  sleep_onset:     {weekend_gap: 25}     # midpoint of Willoughby 2023 range +15..+35 min (Oura, n=226,187)
  wake_time:       {weekend_gap: 45}     # midpoint of Willoughby 2023 range +30..+60 min; Kelly 2022 UKB mean +33 min, +60 min at 40-49 y
  # kept, with literature in range: sleep_duration mean 7.0 and sd 1.0 (Jones 2019; Messman 2021 PP), wake_time mean 435 (Kelly 2022),
  #   steps mean 7000 (Master 2022; Moore 2023)
  # flagged, not changed: night_awakenings (unit mismatch, Willoughby 2023 WASO), activity_timing mean 14.5 (Jones 2019 M10 13.7 h),
  #   watch_wear_hours mean 16 (Hurwitz 2026 PP), by_age ordering for sleep_duration (Ong 2019)
# sensitivity (w, s): no numeric change proposed. Ordinal evidence in Table 2. Candidates for the group to discuss:
#   depression night_awakenings w up relative to sleep_duration (Tazawa 2019); mania steps and depression sleep_duration w down (Scott 2017; Difrancesco 2019)
# sensitivity_by_type: unchanged (direction for bipolar_2 mania supported by Faurholt-Jepsen 2019; size unsupported)
```

## 6. Limitations

- Not a systematic review. Searches ran on 2026-11-16 through the Scite index (`verify_papers`, `read_fulltext`, `search_literature`, `check_claim`) and PubMed E-utilities (title and abstract records). Terms covered: actigraphy or wearable or accelerometer with sleep, steps, weekday and weekend, night-to-night variability, wear time; bipolar or depression with actigraphy, smartphone, GPS, mania, hypomania, bipolar II. A starting list of leads from an earlier, interrupted session was used only as a list of DOIs; nothing in it was trusted before re-reading.
- Most clinical sources were read at abstract level only. Full text was not accessible through Scite for De Crescenzo 2017, Tazawa 2019, Ng 2015, Scott 2017, Faurholt-Jepsen 2021, Kutcher 2026 and others, so effect sizes are quoted from abstracts and I could not check sub-analyses, state definitions or how each meta-analysis separated mania from depression.
- Figures and supplementary tables were not readable. Age-banded sleep timing (Ong 2019; Jonasdottir 2020) and country-level variability (Willoughby 2023) are only in figures, so no age-band numbers are given for 16 to 29 year olds.
- Population bias: UK Biobank and All of Us participants are older, healthier and wealthier than the general population (stated in Jones 2019 and Master 2022); Oura and Fitbit users are self-selected and sex-imbalanced. No source covers people with bipolar disorder using a consumer smartwatch at baseline.
- Between-person versus within-person: almost all clinical effect sizes compare groups. They are not a measure of within-person change, which is what the z-scores use.
- Two UKB papers disagree on sleep duration (mean 7.30 h versus 76.8% under 7 h); I report both and cannot explain it from the text read.
- Preprints (not peer reviewed): Willoughby 2023, Messman 2021, Hurwitz 2026. Treat their numbers as provisional. Kutcher 2026 is a peer-reviewed systematic review but only its abstract was read.
- The journal for Master 2022 comes out as "News Nature" in the Scite metadata; the DOI prefix (s41591) is Nature Medicine and the reference below uses that. Check against the publisher page before submission.
- Not found at all: a normative count of night awakenings, within-person SD of daily steps, within-person SD of sleep onset in minutes, walking distance, device-measured weekend step gap sizes, and any sensor-level comparison of hypomania versus mania.

## 7. References

Bassett, D. R., Wyatt, H. R., Thompson, H., Peters, J. C., & Hill, J. O. (2010). Pedometer-measured physical activity and health behaviors in U.S. adults. *Medicine & Science in Sports & Exercise, 42*(10), 1819-1825. https://doi.org/10.1249/mss.0b013e3181dc2e54

Burton, C., McKinstry, B., Szentagotai Tatar, A., Serrano-Blanco, A., Pagliari, C., & Wolters, M. (2013). Activity monitoring in patients with depression: A systematic review. *Journal of Affective Disorders, 145*(1), 21-28. https://doi.org/10.1016/j.jad.2012.07.001

De Crescenzo, F., Economou, A., Sharpley, A. L., Gormez, A., & Quested, D. J. (2017). Actigraphic features of bipolar disorder: A systematic review and meta-analysis. *Sleep Medicine Reviews, 33*, 58-69. https://doi.org/10.1016/j.smrv.2016.05.003

Difrancesco, S., Lamers, F., Riese, H., Merikangas, K. R., Beekman, A. T. F., van Hemert, A. M., Schoevers, R. A., & Penninx, B. W. J. H. (2019). Sleep, circadian rhythm, and physical activity patterns in depressive and anxiety disorders: A 2-week ambulatory assessment study. *Depression and Anxiety, 36*(10), 975-986. https://doi.org/10.1002/da.22949

Faurholt-Jepsen, M., Busk, J., Vinberg, M., Christensen, E. M., Thorarinsdottir, H., Frost, M., Bardram, J. E., & Kessing, L. V. (2021). Daily mobility patterns in patients with bipolar disorder and healthy individuals. *Journal of Affective Disorders, 278*, 413-422. https://doi.org/10.1016/j.jad.2020.09.087

Faurholt-Jepsen, M., Frost, M., Busk, J., Christensen, E. M., Bardram, J. E., Vinberg, M., & Kessing, L. V. (2019). Differences in mood instability in patients with bipolar disorder type I and II: A smartphone-based study. *International Journal of Bipolar Disorders, 7*(1). https://doi.org/10.1186/s40345-019-0141-4

Faurholt-Jepsen, M., Vinberg, M., Frost, M., Christensen, E. M., Bardram, J. E., & Kessing, L. V. (2015). Smartphone data as an electronic biomarker of illness activity in bipolar disorder. *Bipolar Disorders, 17*(7), 715-728. https://doi.org/10.1111/bdi.12332

Hurwitz, E. G., Connelly, E., Sklerov, M., Master, H., Hochheiser, H., Butzin-Dozier, Z., Dunn, J., & Haendel, M. A. (2026). *Population differences in wearable device wear time: Rescuing data to address biases and advance health equity* [Preprint]. https://doi.org/10.64898/2026.03.06.26347799

Jonasdottir, S. S., Minor, K., & Lehmann, S. (2020). Gender differences in nighttime sleep patterns and variability across the adult lifespan: A global-scale wearables study. *Sleep, 44*(2). https://doi.org/10.1093/sleep/zsaa169

Jones, S. E., van Hees, V. T., Mazzotti, D. R., Marques-Vidal, P., Sabia, S., van der Spek, A., ... Wood, A. R. (2019). Genetic studies of accelerometer-based sleep measures yield new insights into human sleep behaviour. *Nature Communications, 10*(1). https://doi.org/10.1038/s41467-019-09576-1

Kelly, R. M., McDermott, J. H., & Coogan, A. N. (2022). Differences in sleep offset timing between weekdays and weekends in 79,161 adult participants in the UK Biobank. *Clocks & Sleep, 4*(4), 658-674. https://doi.org/10.3390/clockssleep4040050

Knapen, S. E., Snippe, E., Smit, A. C., Schoevers, R. A., & Riemersma-van der Lek, R. F. (2025). Sleep disturbances in the prodromal phase of mood episodes in patients with bipolar disorder: A replicated single-case design. *Journal for Person-Oriented Research, 11*(3), 142-168. https://doi.org/10.17505/jpor.2025.28202

Krane-Gartiser, K., Henriksen, T. E. G., Morken, G., Vaaler, A., & Fasmer, O. B. (2014). Actigraphic assessment of motor activity in acutely admitted inpatients with bipolar disorder. *PLOS ONE, 9*(2), e89574. https://doi.org/10.1371/journal.pone.0089574

Krane-Gartiser, K., Scott, J., Nevoret, C., Benard, V., Benizri, C., Brochard, H., ... Etain, B. (2019). Which actigraphic variables optimally characterize the sleep-wake cycle of individuals with bipolar disorders? *Acta Psychiatrica Scandinavica, 139*(3), 269-279. https://doi.org/10.1111/acps.13003

Kutcher, T. P., Chakraborty, I., Kostick, K. M., Sano, A., Moukaddam, N. J., Herron, J. A., Goodman, W. K., Sheth, S. A., Sabharwal, A., & Provenza, N. R. (2026). Digital markers for passive remote monitoring of bipolar disorder: Systematic review. *JMIR Mental Health, 13*, e94819. https://doi.org/10.2196/94819

Lyall, L. M., Wyse, C. A., Graham, N., Ferguson, A., Lyall, D. M., Cullen, B., ... Smith, D. J. (2018). Association of disrupted circadian rhythmicity with mood disorders, subjective wellbeing, and cognitive function: A cross-sectional study of 91,105 participants from the UK Biobank. *The Lancet Psychiatry, 5*(6), 507-514. https://doi.org/10.1016/s2215-0366(18)30139-1

Martin, K. R., Koster, A., Murphy, R. A., Van Domelen, D. R., Hung, M., Brychta, R. J., Chen, K. Y., & Harris, T. B. (2014). Changes in daily activity patterns with age in U.S. men and women: National Health and Nutrition Examination Survey 2003-04 and 2005-06. *Journal of the American Geriatrics Society, 62*(7), 1263-1271. https://doi.org/10.1111/jgs.12893

Master, H., Annis, J., Huang, S., Beckman, J. A., Ratsimbazafy, F., Marginean, K., ... Brittain, E. L. (2022). Association of step counts over time with the risk of chronic disease in the All of Us Research Program. *Nature Medicine, 28*(11), 2301-2308. https://doi.org/10.1038/s41591-022-02012-w

Messman, B., Wiley, J. F., Yap, Y., Tung, N. Y. C., Almeida, I. M., Dietch, J. R., Taylor, D. J., & Slavish, D. C. (2021). *How much does sleep vary from night-to-night? A quantitative summary of intraindividual variability in sleep by age, gender, and racial/ethnic identity across eight-pooled datasets* [Preprint]. https://doi.org/10.31234/osf.io/yjpqx

Meyrel, M., Scott, J., & Etain, B. (2021). Chronotypes and circadian rest-activity rhythms in bipolar disorders: A meta-analysis of self- and observer rating scales. *Bipolar Disorders, 24*(3), 286-297. https://doi.org/10.1111/bdi.13122

Miller, R., & Brown, W. (2004). Steps and sitting in a working population. *International Journal of Behavioral Medicine, 11*(4), 219-224. https://doi.org/10.1207/s15327558ijbm1104_5

Moore, C. C., Cuthbertson, C. C., Sotres-Alvarez, D., Castaneda, S. F., Cordero, C., Daviglus, M. L., Mossavar-Rahmani, Y., Perreira, K. M., & Evenson, K. R. (2023). Step-based metrics and translations of physical activity guidelines among adults in the HCHS/SOL. *Medicine & Science in Sports & Exercise, 55*(8), 1423-1433. https://doi.org/10.1249/mss.0000000000003177

Ng, T. H., Chung, K.-F., Ho, F. Y.-Y., Yeung, W.-F., Yung, K.-P., & Lam, T.-H. (2015). Sleep-wake disturbance in interepisode bipolar disorder and high-risk individuals: A systematic review and meta-analysis. *Sleep Medicine Reviews, 20*, 46-58. https://doi.org/10.1016/j.smrv.2014.06.006

Ohayon, M. M., Carskadon, M. A., Guilleminault, C., & Vitiello, M. V. (2004). Meta-analysis of quantitative sleep parameters from childhood to old age in healthy individuals: Developing normative sleep values across the human lifespan. *Sleep, 27*(7), 1255-1273. https://doi.org/10.1093/sleep/27.7.1255

Ong, J. L., Tandi, J., Patanaik, A., Lo, J. C. Y., & Chee, M. W. L. (2019). Large-scale data from wearables reveal regional disparities in sleep patterns that persist across age and sex. *Scientific Reports, 9*(1). https://doi.org/10.1038/s41598-019-40156-x

Paluch, A. E., Bajpai, S., Bassett, D. R., Carnethon, M. R., Ekelund, U., Evenson, K. R., ... Fulton, J. E. (2022). Daily steps and all-cause mortality: A meta-analysis of 15 international cohorts. *The Lancet Public Health, 7*(3), e219-e228. https://doi.org/10.1016/s2468-2667(21)00302-9

Palmius, N., Tsanas, A., Saunders, K. E. A., Bilderbeck, A. C., Geddes, J. R., Goodwin, G. M., & De Vos, M. (2017). Detecting bipolar depression from geographic location data. *IEEE Transactions on Biomedical Engineering, 64*(8), 1761-1771. https://doi.org/10.1109/tbme.2016.2611862

Plante, D. T., & Winkelman, J. W. (2008). Sleep disturbance in bipolar disorder: Therapeutic implications. *American Journal of Psychiatry, 165*(7), 830-843. https://doi.org/10.1176/appi.ajp.2008.08010077

Robillard, R., Oxley, C., Hermens, D. F., White, D., Wallis, R., Naismith, S. L., ... Hickie, I. B. (2016). The relative contributions of psychiatric symptoms and psychotropic medications on the sleep-wake profile of young persons with anxiety, depression and bipolar disorders. *Psychiatry Research, 243*, 403-406. https://doi.org/10.1016/j.psychres.2016.06.025

Rohani, D. A., Faurholt-Jepsen, M., Kessing, L. V., & Bardram, J. E. (2018). Correlations between objective behavioral features collected from mobile and wearable devices and depressive mood symptoms in patients with affective disorders: Systematic review. *JMIR mHealth and uHealth, 6*(8), e165. https://doi.org/10.2196/mhealth.9691

Scott, J., Murray, G., Henry, C., Morken, G., Scott, E., Angst, J., Merikangas, K. R., & Hickie, I. B. (2017). Activation in bipolar disorders: A systematic review. *JAMA Psychiatry, 74*(2), 189. https://doi.org/10.1001/jamapsychiatry.2016.3459

Tazawa, Y., Wada, M., Mitsukura, Y., Takamiya, A., Kitazawa, M., Yoshimura, M., Mimura, M., & Kishimoto, T. (2019). Actigraphy for evaluation of mood disorders: A systematic review and meta-analysis. *Journal of Affective Disorders, 253*, 257-269. https://doi.org/10.1016/j.jad.2019.04.087

Tudor-Locke, C. E., Ham, S. A., Macera, C. A., Ainsworth, B. E., Kirtland, K. A., Reis, J. P., & Kimsey, C. D. (2004). Descriptive epidemiology of pedometer-determined physical activity. *Medicine & Science in Sports & Exercise, 36*(9), 1567-1573. https://doi.org/10.1249/01.mss.0000139806.53824.2e

Willoughby, A. R., Alikhani, I., Karsikas, M., Chua, X. Y., & Chee, M. W. L. (2023). *Country differences in nocturnal sleep variability: Observations from a large-scale, long-term sleep wearable study* [Preprint]. https://doi.org/10.31234/osf.io/8ahsu

Zhu, G., Catt, M., Cassidy, S., Birch-Machin, M. A., Trenell, M. I., Hiden, H., Woodman, S., & Anderson, K. N. (2019). Objective sleep assessment in >80,000 UK mid-life adults: Associations with sociodemographic characteristics, physical activity and caffeine. *PLOS ONE, 14*(12), e0226220. https://doi.org/10.1371/journal.pone.0226220

Citation keys in the tables use first author and year, for example "Jones 2019", "Tazawa 2019". Reference entries were formatted from Scite metadata and lightly normalised by me (author initials, diacritics, "..." for long author lists). Check them against the publisher records before submission.

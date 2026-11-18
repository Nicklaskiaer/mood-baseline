# Checklist: updating the onboarding questions

Use this when `config/questions.yaml` is changed to match the agreed onboarding questions.
Tick each box, or mark it "n/a" if the change doesn't touch it.

## 1. Before you start

- [ ] Keep the agreed question list (wording, answer options, what each answer should do) next to you.
- [ ] For every question, decide its `type` (S, S+F, C, C+F), `role` (A to E) and `answer` kind. The header of `questions.yaml` explains them.
- [ ] Note which questions are **renamed, removed or new**. Renaming or removing an `id` is what breaks other files (section 3).

## 2. `config/questions.yaml`

- [ ] Every question has a unique `id` in `snake_case`.
- [ ] Structured answers (`number`, `time`, `choice`, `multi_choice`): each answer or option lists the `effects` (feature, `mean`/`sd`, value) or `settings` it should produce.
- [ ] Number questions have a `range`. Time questions have a `time_ref` (`sleep_onset` counts from 18:00, `wake_time` from 00:00).
- [ ] Every choice question has a "Not sure" option with `confidence: 0`, so an unsure answer falls back to the population value.
- [ ] Effect values are in the feature's unit: hours for sleep duration, minutes for times, steps per day, km per day.
- [ ] Free-text questions (C, C+F) have all three of `hypothesis_sets`, `target_features` and `scores_as`, or none of them (stored text only).
- [ ] Any `settings` name and value used exists in `OnboardingSettings` (`src/pipeline/contracts.py`). To add a new setting, add it there too, and to `SHOWN_SETTINGS` in `dashboard.py` if it should be shown.

## 3. Files that depend on question ids

If you **rename or remove** one of these ids, update the file next to it:

| Question id | Used in | What happens |
|---|---|---|
| `early_signs_mania`, `early_signs_depression`, `first_signs` | `src/pipeline/dashboard.py` (`QUOTED_ANSWERS`) | Answer is quoted on the dashboard |
| `helpers` | `src/pipeline/notify.py` (`onb.texts.get("helpers")`) | Answer is quoted as the suggestion in alert messages |
| `weekday_weekend` | `config/pipeline.yaml` `onboarding.weekend_max_gap` | The free-text answer sets the weekend gap. If removed, `population_priors.yaml` gaps are used |
| `age`, `bipolar_type` | `baseline.py`, `deviation.py` via settings | Population mean by age, sensitivity by diagnosis |
| `wears_watch_daily`, `carries_phone` | `baseline.py` via settings, `pipeline.yaml` (`wear_k_multiplier`) | How much the self-report is trusted |
| `onset_speed`, `communication_style`, `show_data`, `follow_up` | `alerts.py`, `notify.py`, `app/engine.py`, `app/static/app.js`, dashboard | Alert timing and message style |
| `confounders`, `treatment` | `onboarding.py` (text only), settings | Context and day weights |
| Every id | `data/personas/*.json` (all 3 personas) | Each persona must answer with valid ids and option keys |
| Most ids | `tests/test_onboarding.py`, `test_baseline.py`, `test_deviation.py`, `test_alerts.py`, `test_notify.py` | Tests build answers by id |

To find every use of an id: `grep -rnw --exclude-dir=outputs <id> .`

## 4. Free-text scoring (`config/hypotheses.yaml`)

- [ ] Every `hypothesis_sets` entry exists in `hypotheses.yaml` (`mania`, `depression`, `weekend`, `first_signs`).
- [ ] Every `target_features` entry has a sentence in each of those sets.
- [ ] If the new wording asks about something different, check that the hypothesis sentences still match what people will write.
- [ ] Try one or two realistic answers with `python -m pipeline onboard --persona <name>` and look at the scores in `outputs/onboarding/<name>.json`.

## 5. Personas (`data/personas/`)

- [ ] All three personas (`sleep_sensitive`, `activity_sensitive`, `vague`) answer the new questions.
- [ ] Removed ids and option keys are taken out of the persona files.
- [ ] The personas still differ the way they are meant to: one sleep-sensitive, one activity-sensitive, one vague ("not sure" or "I don't know" answers).

## 6. Check

- [ ] Quick validation (bank, hypotheses and personas):

  ```bash
  python -c "
  from pipeline.questions import load_bank, load_hypotheses, check_bank_against_hypotheses
  from pipeline.onboarding import load_persona, validate_persona
  b = load_bank(); check_bank_against_hypotheses(b, load_hypotheses())
  for p in ('sleep_sensitive', 'activity_sensitive', 'vague'): validate_persona(load_persona(p), b)
  print('questions OK')"
  ```

- [ ] `pytest` passes. Fix tests that use removed ids, but don't change what they check.
- [ ] `python -m pipeline run --persona sleep_sensitive` runs end to end. Do the same for the other two personas.
- [ ] The web app (`app/`) shows the new questions and accepts an answer to each.

## 7. If an answer changes the scores

This applies to any change to `effects`, sensitivity questions, `reliability` or `weekend_max_gap`.

- [ ] Run `python -m pipeline evaluate` again. The alert threshold (now 0.15 in `pipeline.yaml`) was calibrated on the current answers.
- [ ] If calibration picks a different threshold, update `alerts.threshold` and the numbers in `README.md`.
- [ ] Record the change and the new threshold in `PLAN.md` (phase log).

## 8. Documentation

- [ ] `README.md` (configuration table) still describes `questions.yaml` correctly.
- [ ] If a question now covers something from `docs/LITERATURE_STATUS.md` (for example night awakenings in minutes), update that file.
- [ ] Commit `questions.yaml`, `hypotheses.yaml`, the personas and the tests together.

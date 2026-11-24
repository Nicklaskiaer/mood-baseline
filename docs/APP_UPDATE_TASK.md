# App update: task brief

Fill this in, then give it to Claude with: *"Do the task in docs/APP_UPDATE_TASK.md"*.

How to fill it in:
- Write in the **✏️** fields. Leave a field empty or write "no change" if it doesn't apply.
- Delete any example text in *italics* once you've answered.
- Section 1 describes the app as it is today and is for reference only.

---

## 0. Summary

**✏️ What should the update achieve, in 1–3 sentences?**

> The update should achieve a new look for the app, that aligns with the look created in the linked figma prototype. But use this as a starting point, and go with a mix of the current app, and the prototype where things misalign. Mostly a UI update, but also some features changes

**✏️ Who is the update for?** (e.g. user testing, exam demo, the professional, the group)

> The update is for the exam demo, and should still include the emulator part 

---

## 1. The app today (reference)

Run it with `python -m app.server` and open http://127.0.0.1:8765.

| Part | File | What it does |
|---|---|---|
| Front end | `app/static/index.html`, `app.js`, `style.css` | Vanilla JS. Phone frame on the left, emulator panel on the right. Renders only; every number comes from `/api`. |
| Back end | `app/server.py` | Small HTTP server serving the static files and the API below. |
| Engine | `app/engine.py` | Runs the pipeline on the real Apple Health data and moves the simulated clock. Saves the session to disk. |
| Pipeline | `src/pipeline/*`, `config/*.yaml` | Onboarding, baseline, scoring, alerts and messages (shared with the CLI). |

**Screens on the phone**

| # | Screen | Function in `app.js` | Shows |
|---|---|---|---|
| S1 | Welcome | `renderOnboarding` (stage `welcome`) | Logo, three bullets, "Get started" |
| S2 | Questions | `renderOnboarding` (stage `q`) | One question per page from `config/questions.yaml` |
| S3 | Summary | `renderSummary` | "Here is what we understood": your usual, what we watch for, how we tell you |
| S4 | Today tab | `todayView` | Day status, metric cards (in/outside usual), baseline bar (answers vs. data) |
| S5 | Trends tab | `trendsView` | Feature chips, line chart for one feature, overall score chart |
| S6 | Alerts tab | `alertsView` | List of notifications with reply status |
| S7 | Alert detail | `alertDetail` | Message, "See the data behind this", Yes / Not really, "Not a diagnosis" note |
| S8 | Profile tab | `profileView` | Baseline today, what we watch for, notification settings, "Redo onboarding" |
| S9 | Lock screen | `renderLock` | Notification banner "A change from your usual" + opening line |

**Emulator panel (right side, not part of the phone)**: simulated clock; "Fill in" with an example persona; Next day / +3 / +7 days / Skip to next notification; event log; reset.

**API**

| Endpoint | Method | Engine method |
|---|---|---|
| `/api/state` | GET | `state()` |
| `/api/questions` | GET | `questions()`, `personas()` |
| `/api/onboard` | POST `{answers}` | `onboard()` |
| `/api/advance` | POST `{mode, n}` | `advance()` (`days` or `next_alert`) |
| `/api/mark` | POST `{alert_id, what}` | `mark()` (`read` / `seen`) |
| `/api/feedback` | POST `{alert_id, confirmed}` | `feedback()` |
| `/api/reset` | POST | `reset()` |

---

## 2. Design input

**✏️ Where does the new look come from?**

- [x] Written description only (section 3)

**✏️ Visual rules** (colours, fonts, icons, light/dark mode, phone size)

> 

---

## 3. Screen-by-screen changes

Copy the block below for every screen that changes. Delete screens that don't change.

### ✏️ Screen: S1 - welcome screen

- **Change type:** restyle / change content
- **What should the user see?**
the logo of "Ally" 
“Welcome to Ally”
"It starts from what you tell us and gradually learns from your watch and phone data.

Answers are scored on this device. Nothing is sent any where.

This information is only based on your provided data.

The information you receive is not based on any live healthcare professional interpretations."

---

### ✏️ Screen: S2 - questions and onboarding

- **Change type:** restyle / change content
- **What should the user see?**
Change “Can you describe a typical start” to “Can you describe how the changes typically start?”
Change “Direct and to the point” to “Direct - no sugar coating it”, or something like that. Because “to the point” and “as short as possible” is pretty similar

---


### ✏️ Screen: S3 - summary

- **Change type:** restyle / change content
- **What should the user see?**
in "waht we understood" subheading: Either remove “watch” and just write “data” or write “watch and phone data”

---

### ✏️ Screen: S4 - home/today tab

- **Change type:** restyle / change content
- **What should the user see?**
Change home screen from data-heavy to simple (to not trigger those that do not want to see the data all of the time)
Make it so this entire frame is the first frame under  “My data”, “Overview”

---

### ✏️ Screen: S5 - trends tab

- **Change type:** restyle / change content
- **What should the user see?**
Add an undertab called “Overview” or “Overall” or similar. This should be the frame above.
Change headline to “My Data”

---

### ✏️ Screen: S7 - alert
no changes
---

### ✏️ Screen: S8 - alert details

- **Change type:** restyle / change content
- **What should the user see?**
Reason for change:
The interview with Morten
Det må godt føles som om at man “snakker” med sin app fremfor at det bliver kort og kommanderende, men det giver mening at brugeren selv vælger.

man vil gerne mødes med omsorg når man er depressiv “hey, går det ikke lidt stærk?” vs. “jeg bliver lidt bekymret for din stabilitet i øjeblikket”. 
“Kan du mærke det går lidt stærkt?”

Change “See the data behind this” to just a textfield which says:

(Appen regirere at det er et dyk useren har og derfor siger den): 

“Vi bliver bekymret for din stabilitet i øjeblikket. (taget direkte som quote fra Morten) +

(Personlig feedback som man har skrevet i onboardingen, såsom): 

“You have mentioned that it sometimes helps to pull the breaks on as much as possible and priorities sleep. If possible, we would recommend you to prioritise that for the next couple of days.“

Eller noget lign.



---


### ✏️ Screen: S9 - profile

- **Change type:** restyle / change content
- **What should the user see?**
under "notifications" the "ask if matches" is an option, this should actually always be turned on instead. Alsways ask. 

---

### ✏️ Navbar

- **Change type:** restyle / change content
- **What should the user see?**
Add a notes tab, where the user can write notes on a given day, especially usefull if a notification came that day, and the user can see a calender view of thier time. "My Notes" *show as calender* - *show as list*

---

## 7. Instructions for Claude

When doing this task:

1. Read this whole file, then `app/static/app.js`, `app/engine.py` and `app/server.py`. If a Figma link is given, read the frames before writing code.
2. If a ✏️ field that blocks the work is empty or unclear, ask before starting. If not, use the defaults in section 5.
3. Make a short plan (screens, functions, API or engine changes) and show it before large changes.
4. Keep the split: the front end only renders; numbers and decisions come from the engine/pipeline. New data goes into `Engine.state()` (or a new endpoint), not into hard-coded JS.
5. Message wording belongs in `config/messages.yaml`. Question changes follow `docs/QUESTION_UPDATE_CHECKLIST.md`.
6. Afterwards, run `python -m pytest` and report any failures. Start the app and walk through the scenario in section 6. If a browser preview isn't possible, say so.
7. Report back screen by screen and per F-number: done / partly / not done. Don't commit until asked.

---

## 8. Result log (Claude fills this in)

| Item | Status | Notes |
|---|---|---|
| Visual restyle (Figma) | not done | No Figma link in the brief and section 2 is empty, so the current look is kept. New parts (segmented control, calendar, care card) use the existing tokens. |
| S1 Welcome | done | "Welcome to Ally", new logo mark (two circles), the four lines from the brief. App renamed Ally (title, manifest, lock-screen banner). |
| S2 Questions | done | `onset_speed` follow-up and `communication_style` "direct" label changed in `questions.yaml`. Wording only, ids unchanged, so no re-calibration needed. |
| S3 Summary | done | "watch and phone data". "Ask if it matches" row removed. |
| S4 Home | done | New simple Home tab: status in words only, unread message, note for today, "See my data". The old Today screen is now My Data › Overview. |
| S5 My Data | done | Tab renamed "My Data", with Overview / Trends sub-tabs. |
| S7 Alert detail | done | "See the data behind this" replaced by a care card: a line that depends on the kind of change plus advice that quotes the user's `helpers` answer (`care` in `messages.yaml`, checked against the forbidden words). Charts are still shown if the user chose "show numbers". Added "Write a note about this day". English wording, so check it against Morten's Danish. |
| S9 Profile | done | The follow-up question is always on: the app hides the `follow_up` question and sends "yes". The pipeline/CLI and personas are unchanged. |
| Navbar / Notes | done | New Notes tab: calendar (note and message markers, only days that have passed) and list view, editor per day. Stored in the session through `POST /api/note`. |
| Tests | 158 passed, 1 failed | `test_run_alerts_switch` was already failing before this change (see commit a4fee90). New test for `care_text`. |
| Browser walk-through | partly | Chrome extension not connected. Checked through the API (onboard, next alert, care text, notes save/delete/validation) and by rendering every view in Node with live state. |

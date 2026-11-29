# Notification messages: overview for professional review

**Project:** Mood Baseline, a prototype that compares a person's smartwatch data with their own usual pattern and sends a message when their routine changes.
**Status:** research prototype. No messages are sent to real users.
**Date:** 2026-11-18

**What we would like from you:** read the examples (sections 3 to 5), then give your view on the open questions in section 7. Each question lists the options we see. Free comments are just as welcome.

---

## 1. When a message is sent

- The watch measures sleep (bedtime, wake time, duration, night awakenings, regularity) and activity (steps, distance, time of day, day-to-day variation).
- Each day, every measure is compared with **the person's own usual level**. That usual level comes from their onboarding answers at first and from their own data over time. It is never compared with other people.
- Behind the scenes, the system looks for two patterns: one resembling a "high" period (e.g. less sleep, later bedtime, more activity) and one resembling a "low" period (e.g. more sleep, later waking, less activity). **The message never names either pattern.** It only describes the change in routine.
- A message is sent when the change has lasted long enough. The person sets this during onboarding with the question "How quickly do changes in your mood normally develop?":

| Answer | Message after | At most one message every |
|---|---|---|
| "Over hours or a few days" | a change on 2 of the last 3 days | 7 days |
| "Over weeks" or not answered | a change on 4 of the last 7 days | 14 days |

- One message covers one stretch of days. If both patterns show up at the same time, only the stronger one produces a message.
- Days marked as affected by something other than mood (exams, travel, illness, etc.) do not trigger messages.

## 2. How a message is built

Every message has the same four parts. The person chooses the style during onboarding.

| Part | Content | Set by onboarding question |
|---|---|---|
| **1. Opening** | Says the routine has changed over the last 3 or 7 days | "How would you like us to tell you about changes?" (direct / gentle / as short as possible) |
| **2. Changes** | Up to 3 bullet points, the largest changes first. Each says how often it happened ("on 2 of the last 3 nights"). With numbers or without. | "Do you want to see the numbers behind a message?" (yes / no) |
| **3. Suggestion** | The person's own answer, quoted as they wrote it. If they gave none, a general suggestion to talk to someone they trust (left out entirely in the shortest style). | "Who or what normally helps you when things start to change?" (free text) |
| **4. Question** | Asks whether the change matches how they feel | "Should we ask whether a detected change matches how you feel?" (yes / no) |

### The three styles

| Part | Direct | Gentle (default) | As short as possible |
|---|---|---|---|
| Opening | Your routine has changed over the last {3/7} days: | Hi, we've noticed a few changes in your routine over the last {3/7} days and wanted to check in. | Changes in the last {3/7} days: |
| Suggestion (own words) | You told us this usually helps: "…" | You mentioned that this often helps: "…" Maybe it's worth a thought? | What helps you: "…" |
| Suggestion (none given) | It might help to talk to someone you trust. | If it feels right, it could help to talk to someone you trust. | *(nothing)* |
| Question | Does this match how you've been feeling? | How does this fit with how you've been feeling lately? | Does this match how you feel? |

## 3. One alert in every style

The same alert (later bedtime and shorter sleep on 2 of the last 3 nights), written six ways. The helper text is a test answer.

**Gentle, without numbers**
> Hi, we've noticed a few changes in your routine over the last 3 days and wanted to check in.
> - You've gone to sleep later than usual, on 2 of the last 3 nights.
> - You've slept less than usual, on 2 of the last 3 nights.
>
> You mentioned that this often helps: "Talking to my sister and going for a run." Maybe it's worth a thought?
> How does this fit with how you've been feeling lately?

**Gentle, with numbers**
> Hi, we've noticed a few changes in your routine over the last 3 days and wanted to check in.
> - You've gone to sleep about 3 hours later than usual (around 04:05 vs. your usual 01:00), on 2 of the last 3 nights.
> - You've slept about 2 hours less than usual (3.4 h vs. your usual 5.6 h), on 2 of the last 3 nights.
>
> You mentioned that this often helps: "Talking to my sister and going for a run." Maybe it's worth a thought?
> How does this fit with how you've been feeling lately?

**Direct, without numbers**
> Your routine has changed over the last 3 days:
> - You've gone to sleep later than usual, on 2 of the last 3 nights.
> - You've slept less than usual, on 2 of the last 3 nights.
>
> You told us this usually helps: "Talking to my sister and going for a run."
> Does this match how you've been feeling?

**Direct, with numbers, no helper answer given**
> Your routine has changed over the last 3 days:
> - You've gone to sleep about 3 hours later than usual (around 04:05 vs. your usual 01:00), on 2 of the last 3 nights.
> - You've slept about 2 hours less than usual (3.4 h vs. your usual 5.6 h), on 2 of the last 3 nights.
>
> It might help to talk to someone you trust.
> Does this match how you've been feeling?

**Short, without numbers**
> Changes in the last 3 days:
> - You've gone to sleep later than usual, on 2 of the last 3 nights.
> - You've slept less than usual, on 2 of the last 3 nights.
>
> What helps you: "Talking to my sister and going for a run."
> Does this match how you feel?

**Short, no helper answer given**
> Changes in the last 3 days:
> - You've gone to sleep later than usual, on 2 of the last 3 nights.
> - You've slept less than usual, on 2 of the last 3 nights.
>
> Does this match how you feel?

## 4. Real examples from the prototype

These were produced by the prototype from about two years of real watch data, combined with three test onboarding profiles. The "pattern detected" line is internal only and is **not** shown to the user.

**Example A: gentle, without numbers** (pattern detected: high-like)
> Hi, we've noticed a few changes in your routine over the last 7 days and wanted to check in.
> - You've been moving around more than usual, on 3 of the last 7 days.
> - You've been out and about more than usual, on 5 of the last 7 days.
>
> You mentioned that this often helps: "My partner, and a walk in the forest." Maybe it's worth a thought?
> How does this fit with how you've been feeling lately?

**Example B: direct, with numbers, large changes** (pattern detected: low-like)
> Your routine has changed over the last 3 days:
> - You've gone to sleep about 4 hours later than usual (around 05:10 vs. your usual 01:15), on 2 of the last 3 nights.
> - You've woken up about 4.5 hours later than usual (around 11:25 vs. your usual 07:00), on 2 of the last 3 mornings.
> - You've walked about 5,200 fewer steps a day than usual (2,700 vs. your usual 7,900), on 2 of the last 3 days.
>
> You told us this usually helps: "Talking to my sister and going for a run."
> Does this match how you've been feeling?

**Example C: each change happened on only one day** (pattern detected: high-like)
> Your routine has changed over the last 3 days:
> - You've walked about 8,000 more steps a day than usual (16,100 vs. your usual 8,100), on 1 of the last 3 days.
> - You've slept about 2 hours less than usual (3.6 h vs. your usual 5.7 h), on 1 of the last 3 nights.
> - You've woken up about 2.5 hours earlier than usual (around 04:40 vs. your usual 06:55), on 1 of the last 3 mornings.
>
> You told us this usually helps: "Talking to my sister and going for a run."
> Does this match how you've been feeling?

**Example D: short style, no helper answer, no question** (pattern detected: high-like)
> Changes in the last 7 days:
> - Your bedtime has varied more than usual, on 6 of the last 7 nights.
> - You've gone to sleep later than usual, on 1 of the last 7 nights.
> - You've slept less than usual, on 1 of the last 7 nights.

**How often:** over roughly two years of data, the three test profiles received 16 messages in total (12, 3 and 1). The system is tuned to give at most about one unwarranted message per month.

## 5. Phrases for each measure

The plain version is shown below. The "with numbers" version adds the amount and the usual level, as in the examples above.

| Measure | When higher than usual | When lower than usual |
|---|---|---|
| Sleep duration | you've slept more than usual | you've slept less than usual |
| Bedtime | you've gone to sleep later than usual | you've gone to sleep earlier than usual |
| Wake time | you've woken up later than usual | you've woken up earlier than usual |
| Night awakenings | you've woken up more often during the night | you've woken up less often during the night |
| Bedtime regularity | your bedtime has varied more than usual | your bedtime has been more regular than usual |
| Steps | you've been moving around more than usual | you've been moving around less than usual |
| Time of activity | you've been active later in the day than usual | you've been active earlier in the day than usual |
| Day-to-day activity | your activity has changed more from day to day than usual | your activity has been more even from day to day than usual |
| Distance | you've been out and about more than usual | you've been out and about less than usual |

Watch wear (how much the watch is worn) is measured but currently **never mentioned** in messages. In earlier tests, about half of all messages were about wearing the watch less.

## 6. What the person sees in the app

1. **Lock-screen notification:** "Mood Baseline · A change from your usual", followed by the opening line (e.g. "Your routine has changed over the last 3 days.").
2. **Message screen:** the full message. Below it is a button, "See the data behind this", that shows a chart for each measure, and the note *"Not a diagnosis. This describes a change from your own usual."*
3. **Reply** (only if the person chose to be asked): two buttons, **Yes** and **Not really**.
   - **Yes** → "Thanks. We'll give these signals more weight for you from now on." The system treats the period as a confirmed change and becomes more sensitive to these measures for this person.
   - **Not really** → "Thanks. We won't change what we watch for."

### Wording rules we already follow

- The message never names a state, diagnosis or illness. Each message is checked automatically and is blocked if it contains any of these words: *mania, manic, hypomania, hypomanic, depression, depressed, depressive, bipolar, episode, diagnosis, diagnose, disorder, relapse, symptom, illness, unwell*.
- Changes are always described relative to the person's own usual, never relative to a norm ("healthy", "too little").
- Suggestions use the person's own words wherever possible.

## 7. Open questions for you

1. **Naming the pattern.** The message describes changes only and never says whether they look like a high or a low period. Is that right?
   - a) Keep it neutral (current)
   - b) Give a hint without clinical words (e.g. "your energy may be higher than usual")
   - c) Let the person choose during onboarding

2. **Numbers.** Exact figures such as "about 4.5 hours later (around 11:25)" or "3.4 h of sleep". Are they helpful, or can they cause worry or a feeling of being watched?
   - a) Keep it as the person's choice (current)
   - b) Round more coarsely ("a lot later", "several hours")
   - c) Show the numbers only behind the "See the data" button

3. **Changes seen on a single day** (example C: "on 1 of the last 3 nights"). Should these lines be in the message?
   - a) Keep them (current)
   - b) Only list changes seen on at least 2 days
   - c) Keep them but phrase them more softly ("once in the last 3 nights")

4. **Messages with no support** (example D: short style, no helper answer, no question). The message ends with a bare list. Should every message include at least one supportive line?

5. **Safety and escalation.** Messages contain no crisis information and no route to a clinician or contact person.
   - a) Add a standard line to every message (e.g. a contact person or helpline)
   - b) Add it only for larger or repeated changes
   - c) Leave it out of messages and keep it in the app's settings or help page
   - Also: should a named contact person or clinician be informed, if the person agrees during onboarding?

6. **What a "Yes" reply means.** We currently treat "Yes, this matches how I feel" as confirming that a mood change happened, and the system becomes more sensitive for that person. Is that a fair reading of the answer?
   - a) Keep two answers (current)
   - b) Add more answers, e.g. "Yes, but I'm fine", "Not sure", "No, there's another reason (travel, illness …)"
   - c) Ask a short follow-up after "Yes" (e.g. how they are feeling, on a scale)

7. **Reply texts.** Is "We'll give these signals more weight for you from now on" understandable and appropriate, or too technical?

8. **Lock-screen privacy.** The notification shows "A change from your usual" and the opening line on the lock screen, where others can see it.
   - a) Keep it (current)
   - b) Show only a neutral text ("You have a new message") until the phone is unlocked
   - c) Let the person choose

9. **Frequency and timing.** At most one message every 7 or 14 days, depending on the onboarding answer. Is that too frequent or not frequent enough? What time of day should a message arrive (e.g. not at night or early morning)?

10. **Phrasing of single measures.** Do any phrases in section 5 sound judging, unclear or intrusive? Candidates: "you've been out and about less than usual", "your activity has changed more from day to day than usual", "your bedtime has varied more than usual".

11. **Return to normal.** Nothing is sent when the routine goes back to the person's usual. Should there be a follow-up message (e.g. "Your routine looks like your usual again")?

12. **Tone of the styles.** Do the three styles in section 2 work as intended? Is "Maybe it's worth a thought?" in the gentle style appropriate?

---

### For the project team: where to change things

- Message text, styles, phrases and blocked words: `config/messages.yaml`
- How a message is put together (order, at most 3 changes, number formatting): `src/pipeline/notify.py`
- When a message is sent (days, cooldown, threshold): `alerts` in `config/pipeline.yaml`
- Onboarding questions that set the style: `communication_style`, `show_data`, `follow_up`, `helpers` and `onset_speed` in `config/questions.yaml`
- Reply buttons, reply texts, lock-screen text and the "Not a diagnosis" note: `app/static/app.js`

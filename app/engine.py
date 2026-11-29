"""App backend: the pipeline behind a phone app, one simulated user.

The app replays the dataset one day at a time, like the pipeline does. The whole replay is computed
once after onboarding (each day only uses days before it, so there is no look-ahead) and the app just
moves a "today" pointer along it. Feedback on a notification feeds back through the same
`confirmed_episodes` hook as in the CLI, and the replay is recomputed for the days after it.
"""

from __future__ import annotations

import json
import math
import sys
import threading
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from pipeline.baseline import baseline_history, combine, load_population_priors  # noqa: E402
from pipeline.config import DEFAULT_CONFIG, load_config  # noqa: E402
from pipeline.contracts import STATES, Answer, OnboardingProfile, Persona  # noqa: E402
from pipeline.features import load_features  # noqa: E402
from pipeline.notify import (build_alerts, care_text, confirmed_episodes, load_messages,  # noqa: E402
                             read_alerts, record_feedback, write_alerts)
from pipeline.onboarding import PERSONA_DIR, answer_problems, build_profile, load_persona  # noqa: E402
from pipeline.questions import load_bank, load_hypotheses  # noqa: E402
from pipeline.replay import replay  # noqa: E402
from pipeline.scoring import NLIScorer, _load_model  # noqa: E402

APP_DIR = ROOT / "outputs" / "app"
NAME = "app"

LABELS = {
    "sleep_duration": "Sleep length", "sleep_onset": "Bedtime", "wake_time": "Wake-up time",
    "night_awakenings": "Night awakenings", "sleep_variability": "Bedtime regularity",
    "steps": "Steps", "activity_timing": "Active time of day", "activity_variability": "Activity swings",
    "distance": "Distance", "watch_wear_hours": "Watch wear", "watch_worn_at_night": "Watch at night",
}
KINDS = {"sleep_duration": "hours", "sleep_onset": "clock_after_18", "wake_time": "clock_after_00",
         "night_awakenings": "count", "sleep_variability": "minutes", "steps": "steps",
         "activity_timing": "hour", "activity_variability": "steps", "distance": "km",
         "watch_wear_hours": "hours", "watch_worn_at_night": "share"}
TODAY_FEATURES = ["sleep_duration", "sleep_onset", "wake_time", "steps", "distance", "night_awakenings"]
TREND_FEATURES = ["sleep_duration", "sleep_onset", "wake_time", "steps", "distance"]
SECTIONS = {"A": "Your usual routine", "B": "Early signs", "C": "Context", "D": "About you",
            "E": "How we tell you"}
MAX_POINTS = 120              # longer windows are averaged into bins so a phone-width chart stays readable
ALERT_HOURS = "20:00"
ALWAYS_ASK = "follow_up"      # the app always asks whether a change matches; the question is not shown
NOTE_MAX = 2000


def _num(v) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)


class Shared:
    """What every session reads: config, question bank, the replayed data and the NLI model."""

    def __init__(self) -> None:
        self.cfg = load_config(DEFAULT_CONFIG)
        self.bank = load_bank()
        self.pop = load_population_priors()
        self.msgs = load_messages()
        self.df = load_features(self.cfg.resolve(self.cfg.data.features_path))
        self.score_lock = threading.Lock()     # the scorer is not thread-safe; only scoring waits on it
        self._scorer: NLIScorer | None = None
        self.ready = False                     # model loaded: onboarding is quick from now on

    def scorer(self) -> NLIScorer:
        if self._scorer is None:
            self._scorer = NLIScorer(self.bank, load_hypotheses(), self.cfg.scoring)
        return self._scorer

    def warm_up(self) -> None:
        """Load the local NLI model in the background so the first onboarding is quick."""
        with self.score_lock:
            c = self.cfg.scoring
            _load_model(c.model, c.device, c.local_files_only)   # cached: the scorer reuses it
        self.ready = True


class Engine:
    """One person's session, saved in its own folder (APP_DIR locally, one folder per visitor when hosted)."""

    def __init__(self, shared: Shared | None = None, folder: Path = APP_DIR) -> None:
        self.shared = shared = shared or Shared()
        self.cfg, self.bank, self.pop, self.msgs, self.df = shared.cfg, shared.bank, shared.pop, shared.msgs, shared.df
        self.dir = folder
        self.lock = threading.RLock()
        self.session: dict | None = None
        self.onb: OnboardingProfile | None = None
        self.res = None
        self.alerts: list = []
        self._load()

    # ------------------------------------------------------------ persistence
    @property
    def _session_path(self) -> Path:
        return self.dir / "session.json"

    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self._session_path.write_text(json.dumps(self.session, indent=1), encoding="utf-8")

    def _load(self) -> None:
        if not self._session_path.exists():
            return
        self.session = json.loads(self._session_path.read_text(encoding="utf-8"))
        self.session.setdefault("notes", {})
        self.onb = OnboardingProfile.model_validate(self.session["onb"])
        self._replay()

    def warm_up(self) -> None:
        self.shared.warm_up()

    # ------------------------------------------------------------ onboarding
    def questions(self) -> list[dict]:
        out = []
        for q in self.bank.questions:
            if q.id == ALWAYS_ASK:
                continue
            out.append({
                "id": q.id, "wording": q.wording, "followup": q.followup, "type": q.type, "role": q.role,
                "section": SECTIONS[q.role], "answer": q.answer, "range": list(q.range) if q.range else None,
                "options": [{"id": k, "label": o.label} for k, o in q.options.items()],
            })
        return out

    def personas(self) -> dict:
        out = {}
        for p in sorted(PERSONA_DIR.glob("*.json")):
            persona = load_persona(p.stem)
            out[persona.name] = {"description": persona.description,
                                 "answers": [{k: v for k, v in a.model_dump().items() if v is not None}
                                             for a in persona.answers]}
        return out

    def onboard(self, raw: list[dict]) -> dict:
        answers, problems = [], []
        raw = [r for r in raw if r.get("question_id") != ALWAYS_ASK]
        if ALWAYS_ASK in self.bank:
            raw.append({"question_id": ALWAYS_ASK, "value": "yes"})
        for r in raw:
            qid = r.get("question_id")
            if qid not in self.bank:
                continue
            q = self.bank[qid]
            value, text = r.get("value"), (r.get("text") or "").strip() or None
            if value in ("", [], None) and not text:
                continue                      # skipped: the baseline falls back to population priors
            if q.answer == "text":
                value, text = None, text or (value if isinstance(value, str) else None)
            elif q.type == "S":
                text = None
            elif q.answer == "number" and isinstance(value, str):
                value = float(value)
            a = Answer(question_id=qid, type=q.type, value=value, text=text)
            problems += answer_problems(a, self.bank)
            answers.append(a)
        if problems:
            raise ValueError("; ".join(problems))
        persona = Persona(name=NAME, description="Answered in the app", answers=answers)
        with self.shared.score_lock:        # other sessions keep working while this one is scored
            onb = build_profile(persona, self.bank, self.shared.scorer(), self.cfg.onboarding)
        self.shared.ready = True
        with self.lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            for f in (self.dir / "feedback.jsonl", self.dir / "alerts.jsonl"):
                f.unlink(missing_ok=True)
            self.onb = onb
            self.session = {"onb": json.loads(onb.model_dump_json()), "day": -1, "feedback": [],
                            "seen": [], "read": [], "notes": {}}
            self._replay()
            self._save()
        return self.state()

    def reset(self) -> dict:
        with self.lock:
            self.session = self.onb = self.res = None
            self.alerts = []
            self._session_path.unlink(missing_ok=True)
        return self.state()

    # ------------------------------------------------------------ replay
    def _replay(self) -> None:
        fb_path, alerts_path = self.dir / "feedback.jsonl", self.dir / "alerts.jsonl"
        episodes = confirmed_episodes(read_alerts(alerts_path), fb_path, NAME)
        self.res = replay(self.df, self.onb, self.bank, self.cfg, self.pop, episodes=episodes)
        self.alerts = build_alerts(NAME, self.res.events, self.onb, self.msgs)
        write_alerts(self.alerts, alerts_path, NAME)

    # ------------------------------------------------------------ simulated clock
    def _date(self, day: int) -> date:
        return self.df.index[day].date()

    def advance(self, mode: str, n: int = 1) -> dict:
        with self.lock:
            if not self.session:
                raise ValueError("onboarding not done")
            day, last = self.session["day"], len(self.df) - 1
            if mode == "next_alert":
                later = [a.date for a in self.alerts if a.date > (self._date(day) if day >= 0 else date.min)]
                target = self.df.index.get_loc(pd.Timestamp(later[0])) if later else last
            else:
                target = day + n
            self.session["day"] = max(-1, min(int(target), last))
            self._save()
        return self.state()

    def mark(self, alert_id: str, what: str) -> dict:
        with self.lock:
            key = {"seen": "seen", "read": "read"}[what]
            if alert_id not in self.session[key]:
                self.session[key].append(alert_id)
                self._save()
        return self.state()

    def feedback(self, alert_id: str, confirmed: bool) -> dict:
        with self.lock:
            alert = next((a for a in self.alerts if a.id == alert_id), None)
            if alert is None:
                raise ValueError("unknown alert")
            today = self._date(self.session["day"])
            record_feedback(self.dir / "feedback.jsonl", alert_id, confirmed, today)
            self.session["feedback"] = [f for f in self.session["feedback"] if f["alert_id"] != alert_id]
            self.session["feedback"].append({"alert_id": alert_id, "confirmed": confirmed,
                                             "replied_on": today.isoformat()})
            self._replay()            # days after today now use the confirmed episode
            self._save()
        return self.state()

    def note(self, day: str, text: str) -> dict:
        """Save the note for one day (empty text deletes it). Only days up to today can have notes."""
        with self.lock:
            if not self.session:
                raise ValueError("onboarding not done")
            d = date.fromisoformat(day)
            if self.session["day"] < 0 or not self._date(0) <= d <= self._date(self.session["day"]):
                raise ValueError("notes can only be written for days that have passed")
            text = (text or "").strip()[:NOTE_MAX]
            if text:
                self.session["notes"][d.isoformat()] = text
            else:
                self.session["notes"].pop(d.isoformat(), None)
            self._save()
        return self.state()

    # ------------------------------------------------------------ state for the app
    def _fb(self, alert_id: str) -> str | None:
        for f in self.session["feedback"]:
            if f["alert_id"] == alert_id:
                return "yes" if f["confirmed"] else "no"
        return None

    def _tau(self, feature: str) -> float:
        return min(self.res.sensitivities[st][feature].tau for st in STATES)

    @staticmethod
    def _point(rows: pd.DataFrame, feature: str, tau: float) -> dict:
        """One chart point: a single day, or the average of a bin of days (`out` if any day in it was)."""
        mean = lambda col: _num(rows[col].mean())  # noqa: E731 (NaN-skipping; an all-NaN bin is None)
        mu, sd = mean(f"mu_{feature}"), mean(f"sd_{feature}")
        out = rows[f"exceed_mania_{feature}"].astype(bool) | rows[f"exceed_depression_{feature}"].astype(bool)
        return {"date": rows.index[0].date().isoformat(), "x": mean(f"x_{feature}"), "mu": mu,
                "lo": None if mu is None or sd is None else mu - tau * sd,
                "hi": None if mu is None or sd is None else mu + tau * sd,
                "out": bool(out.any())}

    def _series(self, feature: str, end: int, days: int, tau: float | None = None) -> dict:
        rows = self.res.scored.iloc[max(0, end - days + 1):end + 1]
        tau = self._tau(feature) if tau is None else tau
        pts = [self._point(rows.iloc[i:i + 1], feature, tau) for i in range(len(rows))]
        return {"feature": feature, "label": LABELS[feature], "kind": KINDS[feature], "points": pts}

    def history(self, end: str | None = None, days: int | None = None) -> dict:
        """The My data charts for one window: `days` days ending on `end` (default today; no days = all).

        The window never runs past today or before the first day; the earliest window is kept full length.
        Long windows are averaged into equal bins aligned to the window's last day.
        """
        with self.lock:
            if not self.session or self.session["day"] < 0:
                raise ValueError("no data yet")
            today = self.session["day"]
            hi = today
            if end:
                hi = int(self.df.index.searchsorted(pd.Timestamp(date.fromisoformat(end)), side="right")) - 1
                hi = max(0, min(hi, today))
            span = today + 1 if not days else max(1, int(days))
            lo = max(0, hi - span + 1)
            if lo == 0:
                hi = min(today, span - 1)
            rows = self.res.scored.iloc[lo:hi + 1]
            step = max(1, math.ceil(len(rows) / MAX_POINTS))
            cuts = list(range(len(rows), 0, -step))[::-1]
            bins = [rows.iloc[max(0, c - step):c] for c in cuts]
            first, last = rows.index[0].date(), rows.index[-1].date()
            alert_days = sorted(a.date.isoformat() for a in self.alerts if first <= a.date <= last)
            trends = []
            for f in TREND_FEATURES:
                tau = self._tau(f)
                x = rows[f"x_{f}"]
                out = rows[f"exceed_mania_{f}"].astype(bool) | rows[f"exceed_depression_{f}"].astype(bool)
                trends.append({"feature": f, "label": LABELS[f], "kind": KINDS[f],
                               "points": [self._point(b, f, tau) for b in bins],
                               "summary": {"avg": _num(x.mean()), "usual": _num(rows[f"mu_{f}"].mean()),
                                           "days_out": int((out & x.notna()).sum()),
                                           "days_data": int(x.notna().sum()), "days": len(rows)}})
            d = rows[["D_mania_smooth", "D_depression_smooth"]].max(axis=1)
            score = []
            for b in bins:
                b0, b1 = b.index[0].date().isoformat(), b.index[-1].date().isoformat()
                score.append({"date": b0, "d": _num(d.loc[b.index].max()),
                              "alert": any(b0 <= a <= b1 for a in alert_days)})
            return {"start": first.isoformat(), "end": last.isoformat(), "days": len(rows), "bin_days": step,
                    "has_prev": lo > 0, "has_next": hi < today, "trends": trends,
                    "score": {"threshold": self.cfg.alerts.threshold, "points": score, "alerts": alert_days}}

    def _alert_json(self, a) -> dict:
        state = "mania" if a.pattern == "mania_like" else "depression"
        end = self.df.index.get_loc(pd.Timestamp(a.date))
        s = self.onb.settings
        feats = []
        for c in a.top_features:
            tau = self.res.sensitivities[state][c.feature].tau
            feats.append({"feature": c.feature, "label": LABELS[c.feature], "kind": KINDS[c.feature],
                          "direction": c.direction, "days_exceeding": c.days_exceeding,
                          "window_days": c.window_days, "usual": c.mu, "typical_now": c.mu + c.diff,
                          "series": self._series(c.feature, end, 21, tau)})
        lines = a.message.split("\n")
        return {"id": a.id, "date": a.date.isoformat(), "time": ALERT_HOURS, "lines": lines,
                "headline": lines[0], "features": feats, "feedback": self._fb(a.id),
                "show_data": bool(s.show_data), "follow_up": bool(s.follow_up),
                "care": care_text(a.pattern, self.onb, self.msgs),
                "question": self.msgs.tones[s.communication_style or self.msgs.default_tone].question}

    def _profile(self, day: int) -> dict:
        c = self.res.combined
        at = self._date(max(day, 0))
        dtype = self.df.iloc[max(day, 0)]["day_type"]
        rows = c[(c["date"] == pd.Timestamp(at)) & (c["day_type"] == dtype)].set_index("feature")
        feats, lams = [], []
        for f in TODAY_FEATURES:
            if f not in rows.index:
                continue
            r = rows.loc[f]
            feats.append({"feature": f, "label": LABELS[f], "kind": KINDS[f], "mu": _num(r["mu"]),
                          "sigma": _num(r["sigma_eff"]), "lam": _num(r["lam"]),
                          "n_eff": _num(r["n_eff"]), "source": r["source_mean"]})
            lams.append(_num(r["lam"]))
        lams = [x for x in lams if x is not None]
        watch = {}
        for st in STATES:
            top = sorted(((v.w, f, v.s) for f, v in self.res.sensitivities[st].items() if v.w > 0.05),
                         reverse=True)[:3]
            watch[st] = [{"feature": f, "label": LABELS[f], "direction": s, "w": round(w, 2)}
                         for w, f, s in top]
        s = self.onb.settings
        return {"features": feats, "lam": sum(lams) / len(lams) if lams else 1.0, "watch": watch,
                "n_eff": max((f["n_eff"] or 0 for f in feats), default=0),
                "settings": {"tone": s.communication_style, "show_data": s.show_data,
                             "follow_up": s.follow_up, "onset": s.onset_speed}}

    def state(self) -> dict:
        return {**self._state(), "ready": self.shared.ready}

    def _state(self) -> dict:
        with self.lock:
            if not self.session:
                return {"phase": "onboarding"}
            day, n = self.session["day"], len(self.df)
            today = self._date(day) if day >= 0 else None
            visible = [a for a in self.alerts if today and a.date <= today]
            alerts = [self._alert_json(a) for a in visible]
            for a in alerts:
                a["unseen"] = a["id"] not in self.session["seen"]
                a["unread"] = a["id"] not in self.session["read"]
            out = {"phase": "live", "day": day, "n_days": n, "date": today.isoformat() if today else None,
                   "first_date": self._date(0).isoformat(), "profile": self._profile(day),
                   "alerts": list(reversed(alerts)), "next_alert": None,
                   "notes": dict(sorted(self.session["notes"].items(), reverse=True))}
            later = [a for a in self.alerts if today is None or a.date > today]
            if later:
                out["next_alert"] = {"days": (later[0].date - (today or self._date(0))).days}
            if day >= 0:
                r = self.res.scored.iloc[day]
                cards = []
                for f in TODAY_FEATURES:
                    x, mu = _num(r[f"x_{f}"]), _num(r[f"mu_{f}"])
                    cards.append({"feature": f, "label": LABELS[f], "kind": KINDS[f], "x": x, "mu": mu,
                                  "z": _num(r[f"z_{f}"]),
                                  "out": bool(r[f"exceed_mania_{f}"] or r[f"exceed_depression_{f}"])})
                out["cards"] = cards
                out["synced"] = {"wear_hours": _num(self.df.iloc[day]["wear_hours"]),
                                 "sleep_ok": bool(self.df.iloc[day]["valid_sleep"])}
        return out

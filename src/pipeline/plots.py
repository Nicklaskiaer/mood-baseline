"""Figures: feature overview, baseline and lambda, deviation scores, and the paper figures."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402,F401  (PercentFormatter)
import pandas as pd  # noqa: E402

from .contracts import FEATURE_GROUPS, GROUPS  # noqa: E402

# Reference palette (dataviz skill, light mode).
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e6e5e1"
SERIES_1 = "#2a78d6"
MUTED = "#c9c8c2"

LABELS = {
    "sleep_duration": "Sleep duration (h)",
    "sleep_onset": "Sleep onset (min after 18:00)",
    "wake_time": "Wake time (min after 00:00)",
    "night_awakenings": "Night awakenings (count)",
    "sleep_variability": "Sleep variability (7-day SD of onset, min)",
    "steps": "Steps per day (watch)",
    "activity_timing": "Activity timing (step-weighted hour)",
    "activity_variability": "Activity variability (7-day SD of steps)",
    "distance": "Distance (km/day, phone)",
    "watch_wear_hours": "Watch wear (h/day)",
    "watch_worn_at_night": "Worn at night (0/1)",
}


def _style(ax: plt.Axes) -> None:
    ax.set_facecolor(SURFACE)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=7, length=0)


def plot_feature_overview(df: pd.DataFrame, path: Path) -> Path:
    """One panel per feature (valid days in blue, values on invalid days in gray) + validity strip."""
    feats = [f for f in LABELS if f in df.columns and f != "watch_worn_at_night"]
    n = len(feats) + 1
    fig, axes = plt.subplots(n, 1, figsize=(11, 1.35 * n + 0.6), sharex=True, facecolor=SURFACE)
    x = df.index

    for ax, f in zip(axes, feats):
        valid = df[f"valid_{FEATURE_GROUPS[f]}"].astype(bool)
        y = df[f]
        ax.scatter(x[~valid], y[~valid], s=4, color=MUTED, linewidths=0)
        ax.scatter(x[valid], y[valid], s=5, color=SERIES_1, linewidths=0)
        ax.set_title(LABELS[f], loc="left", fontsize=8, color=TEXT, pad=2)
        _style(ax)

    ax = axes[-1]
    for i, g in enumerate(GROUPS):
        v = df[f"valid_{g}"].astype(bool)
        ax.scatter(x[v], [i] * int(v.sum()), marker="|", s=40, color=SERIES_1, linewidths=0.8)
    ax.set_yticks(range(len(GROUPS)), GROUPS)
    ax.set_ylim(-0.7, len(GROUPS) - 0.3)
    ax.set_title("Valid days per feature group", loc="left", fontsize=8, color=TEXT, pad=2)
    _style(ax)
    ax.grid(False)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    fig.suptitle(
        f"Daily features {x.min():%Y-%m-%d} to {x.max():%Y-%m-%d}  ·  blue = valid day, gray = invalid day",
        x=0.01, ha="left", fontsize=9, color=TEXT_2,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.985), h_pad=0.6)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


# ---------------------------------------------------------------- baseline

CATEGORICAL = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]   # validated slots 1-4 (light)


def plot_lambda(combined: pd.DataFrame, persona: str, path: Path, features: list[str],
                lambda_min: float, max_days: int = 120) -> Path:
    """Self-report share lambda over time, weekday and weekend side by side."""
    h = combined.copy()
    h["day"] = (h["date"] - h["date"].min()).dt.days
    h = h[h["day"] <= max_days]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True, facecolor=SURFACE)
    for ax, day_type in zip(axes, ("weekday", "weekend")):
        ends = []
        for color, f in zip(CATEGORICAL, features):
            d = h[(h["feature"] == f) & (h["day_type"] == day_type)]
            k = d["k"].iloc[0]
            src = d["source_mean"].iloc[0]
            ax.plot(d["day"], d["lam"], color=color, linewidth=2, label=f"{f} (k={k:.1f}, {src})")
            ends.append([d["lam"].iloc[-1], f, d["day"].iloc[-1]])
        # Direct labels at line ends, nudged apart where lines converge.
        ends.sort()
        ends[0][0] = max(ends[0][0], lambda_min + 0.035)   # keep clear of the lambda_min line
        for i in range(1, len(ends)):
            ends[i][0] = max(ends[i][0], ends[i - 1][0] + 0.045)
        for y, f, x in ends:
            ax.annotate(f, (x, y), xytext=(4, 0), textcoords="offset points", fontsize=7, color=TEXT_2,
                        va="center")
        ax.axhline(lambda_min, color=TEXT_2, linewidth=0.8, linestyle=(0, (3, 3)))
        ax.text(1, lambda_min + 0.015, f"λ_min = {lambda_min}", fontsize=7, color=TEXT_2)
        ax.set_title(f"{day_type.capitalize()} baseline", loc="left", fontsize=9, color=TEXT)
        ax.set_xlabel("Days since onboarding", fontsize=8, color=TEXT_2)
        ax.set_xlim(0, max_days * 1.18)
        ax.set_ylim(0, 1.03)
        _style(ax)
    axes[0].set_ylabel("Self-report share λ", fontsize=8, color=TEXT_2)
    axes[0].legend(fontsize=7, frameon=False, loc="upper right")
    fig.suptitle(f"How fast sensor data takes over from self-report · persona: {persona}",
                 x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


def plot_baseline_example(df: pd.DataFrame, combined: pd.DataFrame, feature: str, day_type: str,
                          persona: str, path: Path, max_days: int = 150) -> Path:
    """Observed valid days with the blended baseline mu and mu +/- 2 sigma_eff."""
    h = combined[(combined["feature"] == feature) & (combined["day_type"] == day_type)].set_index("date")
    end = h.index.min() + pd.Timedelta(days=max_days)
    h = h[h.index <= end]
    obs = df[(df.index <= end) & (df["day_type"] == day_type) & df[f"valid_{FEATURE_GROUPS[feature]}"]][feature]

    fig, ax = plt.subplots(figsize=(11, 3.6), facecolor=SURFACE)
    ax.fill_between(h.index, h["mu"] - 2 * h["sigma_eff"], h["mu"] + 2 * h["sigma_eff"],
                    color="#e3e2dc", linewidth=0, label="μ ± 2σ_eff", step="post")
    ax.step(h.index, h["sr"], where="post", color=TEXT_2, linewidth=1, linestyle=(0, (3, 3)),
            label="Self-report value")
    ax.step(h.index, h["mu"], where="post", color=TEXT, linewidth=2, label="Blended baseline μ")
    ax.scatter(obs.index, obs, s=14, color=SERIES_1, zorder=3, linewidths=0, label=f"Valid {day_type} days")
    ax.set_title(f"{LABELS.get(feature, feature)} · {day_type} baseline · persona: {persona}",
                 loc="left", fontsize=10, color=TEXT)
    ax.legend(fontsize=7, frameon=False, loc="upper right", ncol=4)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b %Y"))
    _style(ax)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


# ---------------------------------------------------------------- scores and alerts

STATE_LABEL = {"mania": "Mania-like score D^M", "depression": "Depression-like score D^D"}


def plot_scores(scored: pd.DataFrame, persona: str, threshold: float, path: Path,
                episodes: list[tuple[str, pd.Timestamp, pd.Timestamp]] = ()) -> Path:
    """Raw and smoothed D per state, threshold, alerts; optional shaded episodes (state, start, end)."""
    fig, axes = plt.subplots(2, 1, figsize=(11, 5.2), sharex=True, sharey=True, facecolor=SURFACE)
    for ax, state in zip(axes, ("mania", "depression")):
        for st, start, end in episodes:
            if st == state:
                ax.axvspan(start, end + pd.Timedelta(days=1), color="#ece9df", linewidth=0)
        ax.scatter(scored.index, scored[f"D_{state}"], s=4, color=MUTED, linewidths=0, label="Daily score (raw)")
        ax.plot(scored.index, scored[f"D_{state}_smooth"], color=SERIES_1, linewidth=1.2, label="Smoothed")
        ax.axhline(threshold, color=TEXT_2, linewidth=0.8, linestyle=(0, (3, 3)))
        ax.text(scored.index[0], threshold, f" threshold {threshold}", fontsize=7, color=TEXT_2, va="bottom")
        al = scored.index[scored[f"alert_{state}"]]
        ax.scatter(al, scored.loc[al, f"D_{state}_smooth"], marker="v", s=40, color=TEXT, zorder=3,
                   label=f"Alert ({len(al)})")
        ax.set_title(STATE_LABEL[state], loc="left", fontsize=9, color=TEXT)
        ax.legend(fontsize=7, frameon=False, loc="upper right", ncol=3)
        _style(ax)
    span_days = (scored.index.max() - scored.index.min()).days
    if span_days <= 200:
        axes[-1].xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    else:
        axes[-1].xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.suptitle(f"Deviation scores · persona: {persona}", x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


# ---------------------------------------------------------------- paper figures (evaluation)

def plot_band(scored: pd.DataFrame, sens: dict, feature: str, persona: str, path: Path,
              episodes: list[tuple[str, pd.Timestamp, pd.Timestamp]] = ()) -> Path:
    """One feature: observed values, baseline mu and each state's tolerance edge mu + s*tau*sigma_eff."""
    fig, ax = plt.subplots(figsize=(11, 3.8), facecolor=SURFACE)
    for st, start, end in episodes:
        ax.axvspan(start, end + pd.Timedelta(days=1), color="#ece9df", linewidth=0)
        ax.text(start, 1.0, f" injected {st}-like", transform=ax.get_xaxis_transform(), fontsize=7,
                color=TEXT_2, va="top")
    # Weekday days only: weekday and weekend baselines alternate otherwise and the edges jump.
    scored = scored[scored.index.dayofweek < 5]
    mu, sd = scored[f"mu_{feature}"], scored[f"sd_{feature}"]
    for color, state in zip(CATEGORICAL[1:3], ("mania", "depression")):
        sv = sens[state][feature]
        edge = mu + sv.s * sv.tau * sd
        ax.plot(scored.index, edge, color=color, linewidth=1.5,
                label=f"{state}-like edge (w={sv.w:.2f}, τ={sv.tau:.2f}, {'below' if sv.s < 0 else 'above'})")
    ax.plot(scored.index, mu, color=TEXT, linewidth=2, label="Baseline μ")
    ax.scatter(scored.index, scored[f"x_{feature}"], s=14, color=SERIES_1, zorder=3, linewidths=0,
               label="Valid weekdays")
    ax.set_title(f"{LABELS.get(feature, feature)} · weekday baseline and tolerance band · persona: {persona}",
                 loc="left", fontsize=10, color=TEXT)
    ax.legend(fontsize=7, frameon=False, loc="upper left", bbox_to_anchor=(0, -0.12), ncol=4)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    _style(ax)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


def plot_ablation(summary: pd.DataFrame, settings: list[str], path: Path) -> Path:
    """Detection rate by episode start day: rows = episode type, columns = persona, lines = setting."""
    personas = list(dict.fromkeys(summary["persona"]))
    kinds = list(dict.fromkeys(summary["kind"]))
    start_days = sorted(summary["start_day"].unique())
    fig, axes = plt.subplots(len(kinds), len(personas), figsize=(11, 5.2), sharex=True, sharey=True,
                             facecolor=SURFACE, squeeze=False)
    for i, kind in enumerate(kinds):
        for j, persona in enumerate(personas):
            ax = axes[i][j]
            for k, (color, marker, setting) in enumerate(zip(CATEGORICAL, "osD^", settings)):
                d = summary[(summary["persona"] == persona) & (summary["kind"] == kind)
                            & (summary["setting"] == setting)].sort_values("start_day")
                dodge = (k - (len(settings) - 1) / 2) * 0.07       # equal values must not hide each other
                pos = [start_days.index(x) + dodge for x in d["start_day"]]
                ax.plot(pos, d["detection_rate"], color=color, linewidth=1.5, marker=marker, markersize=5,
                        label=setting)
                if "det_lo" in d:       # Wilson interval
                    ax.vlines(pos, d["det_lo"], d["det_hi"], color=color, linewidth=0.8, alpha=0.6)
            means = (summary.groupby(["start_day", "kind"])["actual_start_day"].mean()
                     if "actual_start_day" in summary else pd.Series(dtype=float))

            def tick(x):
                m = means.get(x, pd.Series(dtype=float)) if len(means) else pd.Series(dtype=float)
                if len(m) == 0 or abs(m.mean() - x) < 3:
                    return str(x)
                lo, hi = round(m.min()), round(m.max())
                return f"{x} (→{lo})" if lo == hi else f"{x} (→{lo}–{hi})"

            ticks = [tick(x) for x in start_days]
            ax.set_xticks(range(len(start_days)), ticks)
            ax.set_title(f"{persona} · {kind}-like episode", loc="left", fontsize=8, color=TEXT)
            ax.set_ylim(-0.05, 1.05)
            _style(ax)
            if j == 0:
                ax.set_ylabel("Detection rate", fontsize=8, color=TEXT_2)
            if i == len(kinds) - 1:
                ax.set_xlabel("Episode starts on day (→ moved past a data gap)", fontsize=8, color=TEXT_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, fontsize=7, frameon=False, loc="lower center", ncol=len(settings))
    fig.suptitle("Detection rate by baseline type and episode start", x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


def plot_operating_curve(curve: pd.DataFrame, settings: list[str], threshold: float, path: Path) -> Path:
    """Detection rate against false alerts per 30 observed days as the alert threshold moves.
    One panel per persona, one line per setting; the marked point is the calibrated threshold."""
    personas = list(dict.fromkeys(curve["persona"]))
    fig, axes = plt.subplots(1, len(personas), figsize=(11, 3.6), sharey=True,
                             facecolor=SURFACE, squeeze=False)
    for ax, persona in zip(axes[0], personas):
        for color, marker, setting in zip(CATEGORICAL, "osD^", settings):
            d = curve[(curve["persona"] == persona) & (curve["setting"] == setting)].sort_values("threshold")
            ax.plot(d["false_alerts_per30"], d["detection_rate"], color=color, linewidth=1.5, marker=marker,
                    markersize=3, label=setting)
            at = d[d["threshold"] == threshold]
            ax.scatter(at["false_alerts_per30"], at["detection_rate"], s=70, facecolors="none", edgecolors=color,
                       linewidths=1.5, zorder=3)
        ax.set_title(persona, loc="left", fontsize=8, color=TEXT)
        ax.set_ylim(-0.05, 1.05)
        ax.set_xlabel("False alerts per 30 observed days (unmodified data)", fontsize=8, color=TEXT_2)
        _style(ax)
    axes[0][0].set_ylabel("Detection rate (all injected episodes)", fontsize=8, color=TEXT_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, fontsize=7, frameon=False, loc="lower center", ncol=len(settings))
    fig.suptitle(f"Detection against false alerts across alert thresholds (ring = calibrated threshold {threshold})",
                 x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


REPORT_SETTINGS = [("blended", "Blended (proposed)"), ("sr_only", "Self-report only"), ("sensor_only", "Sensor only")]


def plot_report_summary(episodes: pd.DataFrame, false_alarms: pd.DataFrame, path: Path,
                        ci_level: float = 0.95) -> Path:
    """The one results figure for the report body.

    (a) Share of injected episodes detected by an alert the episode caused (an alert that also fires
    on the unmodified data in the same window does not count), by start day, per baseline version,
    with Wilson intervals. (b) False alerts per 30 observed days on unmodified data, worst persona.
    Also saved as PDF next to the PNG, for LaTeX."""
    from .evaluate import wilson

    ep = episodes[(episodes["scale"] == 1.0) if "scale" in episodes else slice(None)].copy()
    ep["caused"] = ep["detected"].astype(bool) & ~ep["matching_alert_without_injection"].astype(bool)
    start_days = sorted(ep["start_day"].unique())
    # Events are moved past data gaps: label the actual start range (per episode type) where it moved.
    actual = ep.groupby(["start_day", "kind"])["actual_start_day"].mean()
    ticks = []
    for d in start_days:
        lo, hi = round(actual[d].min()), round(actual[d].max())
        ticks.append(f"Day {d}" if hi - d < 3 else f"Day {lo}" if lo == hi else f"Day {lo}–{hi}")

    fig, (ax, bx) = plt.subplots(1, 2, figsize=(7.4, 3.0), facecolor=SURFACE,
                                 gridspec_kw={"width_ratios": [2.1, 1]})
    for k, ((setting, label), color, marker) in enumerate(zip(REPORT_SETTINGS, CATEGORICAL, "osD")):
        d = ep[ep["setting"] == setting].groupby("start_day")["caused"].agg(["sum", "count"]).reindex(start_days)
        rate = d["sum"] / d["count"]
        ci = [wilson(int(s), int(n), ci_level) for s, n in zip(d["sum"], d["count"])]
        x = [i + (k - 1) * 0.06 for i in range(len(start_days))]   # dodge equal values
        ax.vlines(x, [c[0] for c in ci], [c[1] for c in ci], color=color, linewidth=1, alpha=0.5)
        ax.plot(x, rate, color=color, linewidth=2, marker=marker, markersize=6, label=label,
                markeredgecolor=SURFACE, markeredgewidth=1)
    ax.set_xticks(range(len(start_days)), ticks)
    ax.set_xlim(-0.3, len(start_days) - 0.7)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_ylabel("Episodes detected", fontsize=8.5, color=TEXT_2)
    ax.set_xlabel("Episode starts (days after onboarding)", fontsize=8.5, color=TEXT_2)
    ax.set_title("(a) Episodes detected, caused by the episode", loc="left", fontsize=9.5, color=TEXT)
    _style(ax)
    ax.tick_params(labelsize=8)
    ax.legend(fontsize=8, frameon=False, loc="upper left")

    fa = false_alarms[~false_alarms["suppress_tagged"].astype(bool)] if "suppress_tagged" in false_alarms else false_alarms
    worst = [fa[fa["setting"] == s]["per30_observed"].max() for s, _ in REPORT_SETTINGS]
    y = list(range(len(REPORT_SETTINGS)))[::-1]
    bx.barh(y, worst, color=CATEGORICAL[:len(REPORT_SETTINGS)], height=0.55)
    for yi, v in zip(y, worst):
        bx.text(v + 0.04, yi, f"{v:.2f}", va="center", fontsize=8, color=TEXT)
    bx.axvline(1.0, color=TEXT_2, linewidth=0.8, linestyle=(0, (3, 3)))
    bx.text(1.0, len(REPORT_SETTINGS) - 0.45, "target ≤ 1", fontsize=7.5, color=TEXT_2, ha="center")
    bx.set_yticks(y, [lbl for _, lbl in REPORT_SETTINGS])
    bx.set_xlim(0, max(1.5, max(worst) * 1.25))
    bx.set_ylim(-0.6, len(REPORT_SETTINGS) - 0.2)
    bx.set_xlabel("Per 30 days, worst persona", fontsize=8.5, color=TEXT_2)
    bx.set_title("(b) False alerts", loc="left", fontsize=9.5, color=TEXT)
    _style(bx)
    bx.grid(axis="y", visible=False)
    bx.grid(axis="x", color=GRID, linewidth=0.6)
    bx.tick_params(labelsize=8)

    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200, facecolor=SURFACE)
    fig.savefig(path.with_suffix(".pdf"), facecolor=SURFACE)
    plt.close(fig)
    return path


def plot_dose_response(dose: pd.DataFrame, path: Path) -> Path:
    """Detection rate against the scale of the injected change: rows = episode type, columns =
    persona, lines = episode start day, bars = Wilson interval."""
    personas = list(dict.fromkeys(dose["persona"]))
    kinds = list(dict.fromkeys(dose["kind"]))
    start_days = sorted(dose["start_day"].unique())
    fig, axes = plt.subplots(len(kinds), len(personas), figsize=(11, 5.2), sharex=True, sharey=True,
                             facecolor=SURFACE, squeeze=False)
    for i, kind in enumerate(kinds):
        for j, persona in enumerate(personas):
            ax = axes[i][j]
            for k, (color, marker, day) in enumerate(zip(CATEGORICAL, "osD^", start_days)):
                d = dose[(dose["persona"] == persona) & (dose["kind"] == kind)
                         & (dose["start_day"] == day)].sort_values("scale")
                x = d["scale"] + (k - (len(start_days) - 1) / 2) * 0.03   # dodge equal values
                ax.plot(x, d["detection_rate"], color=color, linewidth=1.5, marker=marker, markersize=5,
                        label=f"starts day {day}")
                ax.vlines(x, d["det_lo"], d["det_hi"], color=color, linewidth=0.8, alpha=0.6)
            ax.axvline(1.0, color=TEXT_2, linewidth=0.8, linestyle=(0, (3, 3)))
            ax.set_title(f"{persona} · {kind}-like episode", loc="left", fontsize=8, color=TEXT)
            ax.set_ylim(-0.05, 1.05)
            ax.set_xticks(sorted(dose["scale"].unique()))
            _style(ax)
            if j == 0:
                ax.set_ylabel("Detection rate", fontsize=8, color=TEXT_2)
            if i == len(kinds) - 1:
                ax.set_xlabel("Size of the injected change (1 = brief)", fontsize=8, color=TEXT_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, fontsize=7, frameon=False, loc="lower center", ncol=len(start_days))
    fig.suptitle("Detection rate by size of the injected change (blended baseline)", x=0.01, ha="left",
                 fontsize=10, color=TEXT)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path

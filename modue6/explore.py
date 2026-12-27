"""PulsePlan: a weekly workout planner built with Streamlit.

Run it with:  python -m streamlit run explore.py

Widgets (all 9 types): text_input, number_input, selectbox, date_input and
    slider in get_profile(); selectbox, radio, multiselect and checkbox in
    get_workouts(); text_area in show_schedule_tab().
Conditional content:   show_targets(), plus the strength options that only
    appear when their checkbox is ticked.
Calculations:          calories_burned(), heart_rate_zone(), build_week().
Display elements:      write, info, success, warning, metric, code, progress.
Custom control:        hold_slider(), a slider that updates while it is held.
"""

import base64
import html
import logging
import math
import re
from datetime import date, timedelta
from typing import Any, TypedDict

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
EFFORTS = ["Easy", "Steady", "Hard"]

# A MET says how hard an activity is compared with sitting still (1 MET).
# Every value comes from the 2024 Compendium of Physical Activities.
# Format: activity -> effort -> (MET, what that effort looks like)
CARDIO: dict[str, dict[str, tuple[float, str]]] = {
    "Walking": {
        "Easy": (3.0, "2.5 mph"),
        "Steady": (4.8, "3.5 to 3.9 mph"),
        "Hard": (7.0, "4.5 to 4.9 mph"),
    },
    "Running": {
        "Easy": (8.5, "12 min per mile"),
        "Steady": (9.3, "10 min per mile"),
        "Hard": (11.8, "8 min per mile"),
    },
    "Cycling": {
        "Easy": (6.8, "10 to 12 mph"),
        "Steady": (8.0, "12 to 14 mph"),
        "Hard": (10.0, "14 to 16 mph"),
    },
    "Swimming": {
        "Easy": (5.8, "Slow crawl"),
        "Steady": (8.0, "Medium crawl"),
        "Hard": (10.5, "Fast crawl"),
    },
    "Rowing machine": {
        "Easy": (5.0, "Under 100 watts"),
        "Steady": (7.5, "100 to 149 watts"),
        "Hard": (11.0, "150 to 199 watts"),
    },
}

STRENGTH = {
    "Body-weight exercises": 3.0,
    "Weights, 8 to 15 reps": 3.5,
    "Squats and deadlifts": 5.0,
    "Circuit training": 5.8,
    "Power lifting": 6.0,
}


class Extra(TypedDict):
    """A warm-up or cool-down."""

    minutes: int
    met: float


class Profile(TypedDict):
    """What the user enters in the sidebar."""

    name: str
    age: int
    weight_kg: float
    goal: str
    start: date
    weeks: int


class Workouts(TypedDict):
    """What the user chooses in the workout builder."""

    activity: str
    effort: str
    cardio_met: float
    cardio_minutes: int
    cardio_days: list[str]
    strength_style: str
    strength_met: float
    strength_minutes: int
    strength_days: list[str]
    extras: list[Extra]


Palette = dict[str, str]

WARM_UP: Extra = {"minutes": 5, "met": 3.0}  # easy walking
COOL_DOWN: Extra = {"minutes": 5, "met": 2.3}  # gentle stretching

# Weekly targets for each goal: (cardio minutes, strength days).
# 150 minutes and 2 days is the CDC minimum for adults.
GOALS = {
    "General health": (150, 2),
    "Build endurance": (300, 2),
    "Build strength": (150, 3),
}

VIGOROUS_MET = 6.0  # the CDC counts 6 METs and up as vigorous
KG_PER_LB = 0.453592
EXTRAS = "Warm-up and cool-down"
PARTS = ["Cardio", "Strength", EXTRAS]

# One color per part, used everywhere it appears. Checked for color blindness.
PALETTES: dict[str, Palette] = {
    "light": {
        "cardio": "#0a8159",
        "strength": "#6a4ce2",
        "extra": "#f2a600",
        "on_block": "#ffffff",
        "panel": "#ffffff",
        "text": "#100f1a",
    },
    "dark": {
        "cardio": "#19a876",
        "strength": "#9887ef",
        "extra": "#d28e05",
        "on_block": "#0f0e17",
        "panel": "#1a1926",
        "text": "#ede9e9",
    },
}


# ---------------------------------------------------------------------------
# Calculations (no Streamlit in here, so they are easy to test)
# ---------------------------------------------------------------------------


def calories_burned(met: float, weight_kg: float, minutes: int) -> int:
    """Estimate calories with the standard MET formula, to the nearest calorie."""
    return round(met * 3.5 * weight_kg / 200 * minutes)


def heart_rate_zone(age: int, vigorous: bool) -> tuple[int, int]:
    """Return the CDC target heart rate range (low, high) in beats per minute."""
    max_rate = 220 - age
    low, high = (0.77, 0.93) if vigorous else (0.64, 0.76)
    return round(max_rate * low), round(max_rate * high)


def plan_day(day: str, workouts: Workouts, weight_kg: float) -> dict[str, Any]:
    """Return the workout, minutes and calories for one weekday."""
    cardio_min = workouts["cardio_minutes"] if day in workouts["cardio_days"] else 0
    strength_min = workouts["strength_minutes"] if day in workouts["strength_days"] else 0

    # The warm-up and cool-down happen once on every training day.
    extras = workouts["extras"] if cardio_min or strength_min else []
    extra_min = sum(extra["minutes"] for extra in extras)
    extra_cal = sum(calories_burned(extra["met"], weight_kg, extra["minutes"]) for extra in extras)

    cardio_cal = calories_burned(workouts["cardio_met"], weight_kg, cardio_min)
    strength_cal = calories_burned(workouts["strength_met"], weight_kg, strength_min)

    names = []
    if cardio_min:
        names.append(f"{workouts['activity']} ({workouts['effort'].lower()})")
    if strength_min:
        names.append(workouts["strength_style"])

    return {
        "Day": day,
        "Workout": " + ".join(names) or "Rest",
        "Cardio": cardio_cal,
        "Strength": strength_cal,
        EXTRAS: extra_cal,
        "Cardio minutes": cardio_min,
        "Strength minutes": strength_min,
        "Extra minutes": extra_min,
        "Minutes": cardio_min + strength_min + extra_min,
        "Calories": cardio_cal + strength_cal + extra_cal,
    }


def build_week(workouts: Workouts, weight_kg: float) -> pd.DataFrame:
    """Return a table with one row per weekday."""
    return pd.DataFrame([plan_day(day, workouts, weight_kg) for day in DAYS])


def build_schedule(week: pd.DataFrame, start: date, weeks: int) -> pd.DataFrame:
    """Turn the weekly pattern into a dated list of every workout in the plan."""
    pattern = {day["Day"]: day for day in week.to_dict("records")}
    rows = []
    for offset in range(weeks * 7):
        current = start + timedelta(days=offset)
        day = pattern[DAYS[current.weekday()]]
        if day["Minutes"] > 0:
            rows.append(
                {
                    "Week": offset // 7 + 1,
                    "Date": current,
                    "Workout": day["Workout"],
                    "Minutes": day["Minutes"],
                    "Calories": day["Calories"],
                }
            )
    return pd.DataFrame(rows)


def has_back_to_back_days(days: list[str]) -> bool:
    """True if any two chosen days are neighbors (Sunday and Monday count)."""
    chosen = {DAYS.index(day) for day in days}
    return any((index + 1) % 7 in chosen for index in chosen)


def plural(count: int, word: str) -> str:
    """Return text such as '1 day' or '3 days'."""
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def format_time(minutes: int) -> str:
    """Return minutes as text such as '45 min' or '2 h 30 min'."""
    hours, rest = divmod(minutes, 60)
    if hours == 0:
        return f"{rest} min"
    return f"{hours:,} h {rest} min" if rest else f"{hours:,} h"


def escape_markdown(text: str) -> str:
    """Show typed text exactly as written instead of as Markdown formatting."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", text)


def plan_as_text(profile: Profile, schedule: pd.DataFrame, notes: str) -> str:
    """Create the plain-text version of the plan for the download button."""
    lines = [
        f"Workout plan for {profile['name'] or 'me'}",
        f"Goal: {profile['goal']}",
        f"Starts: {profile['start']:%A, %B %d, %Y}",
        f"Length: {plural(profile['weeks'], 'week')}",
        "",
    ]
    for row in schedule.itertuples():
        lines.append(
            f"[ ] {row.Date:%a %b %d}  {row.Workout}, {row.Minutes} min, "
            f"about {row.Calories} calories"
        )
    if notes:
        lines += ["", "Notes:", notes]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Look and feel
# ---------------------------------------------------------------------------

# Black rubber gym flooring with colored flecks, drawn by the browser's own
# noise generator so that no image file is needed.
FLOOR = (
    "data:image/svg+xml;base64,"
    + base64.b64encode(
        b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400">'
        b'<filter id="grey" x="0" y="0" width="1" height="1" color-interpolation-filters="sRGB">'
        b'<feTurbulence type="fractalNoise" baseFrequency=".26" numOctaves="2" seed="4" '
        b'stitchTiles="stitch"/><feColorMatrix values="'
        b'0 0 0 0 .58  0 0 0 0 .58  0 0 0 0 .64  14 0 0 0 -10"/></filter>'
        b'<filter id="indigo" x="0" y="0" width="1" height="1" color-interpolation-filters="sRGB">'
        b'<feTurbulence type="fractalNoise" baseFrequency=".2" numOctaves="2" seed="11" '
        b'stitchTiles="stitch"/><feColorMatrix values="'
        b'0 0 0 0 .47  0 0 0 0 .40  0 0 0 0 .95  14 0 0 0 -10.1"/></filter>'
        b'<rect width="400" height="400" filter="url(#grey)" opacity=".34"/>'
        b'<rect width="400" height="400" filter="url(#indigo)" opacity=".62"/></svg>'
    ).decode()
)

PAGE_CSS = """
.stApp { background:
    radial-gradient(60rem 26rem at 72% -6rem, rgb(255 255 255 / .17), transparent 70%),
    radial-gradient(40rem 20rem at 20% -6rem, rgb(255 255 255 / .10), transparent 70%),
    linear-gradient(rgb(0 0 0 / .55) 1px, transparent 1px) 0 0 / 400px 400px,
    linear-gradient(90deg, rgb(0 0 0 / .55) 1px, transparent 1px) 0 0 / 400px 400px,
    url("FLOOR_IMAGE") 0 0 / 400px 400px, #15151b; }
[data-testid="stHeader"] { background: rgb(14 14 18 / .94); backdrop-filter: blur(6px); }
[data-testid="stHeader"] button, [data-testid="stHeader"] button * { color: #f3f2fa; }
.st-key-hero h1, .st-key-hero p, .st-key-footer p { color: #f3f2fa;
    text-shadow: 0 0 5px #15151b, 0 0 5px #15151b; }
[data-testid="stCaptionContainer"] { opacity: .8; }
.st-key-hero [data-testid="stCaptionContainer"],
.st-key-footer [data-testid="stCaptionContainer"] { opacity: .9; }
.st-key-hero .stDownloadButton p { text-shadow: none; }
.st-key-hero .stDownloadButton button:disabled,
.st-key-hero .stDownloadButton button:disabled * { color: #a9a6bd; border-color: #5f5c75; }
.st-key-footer hr { border-color: rgb(255 255 255 / .25); }

.barbell { display: flex; align-items: center; height: 150px; }
.steel { background: linear-gradient(#fafcfc, #b9c1c4 30%, #7c868a 62%, #4b5357); }
.shaft { flex: 1; height: 13px;
    -webkit-mask-image: linear-gradient(90deg, transparent, #000 40%);
    mask-image: linear-gradient(90deg, transparent, #000 40%); }
.collar { width: 13px; height: 46px; border-radius: 3px; }
.sleeve { width: 4.5rem; height: 25px; border-radius: 0 5px 5px 0; }
.plate { width: var(--w); height: 146px; margin-right: 2px; border-radius: 6px;
    transition: width 180ms linear; box-shadow: inset 3px 0 2px -1px rgb(255 255 255 / .35),
        inset -4px 0 3px -1px rgb(0 0 0 / .45), 0 10px 14px rgb(0 0 0 / .45);
    background: linear-gradient(rgb(255 255 255 / .38), transparent 18%, transparent 66%,
        rgb(0 0 0 / .5)), var(--c); }

[data-testid="stMainBlockContainer"] { max-width: 1240px; padding: 4.75rem 2rem 3rem; }
[data-testid="stStatusWidget"], [data-testid="stAppDeployButton"] { display: none; }
[data-testid="stSidebarHeader"] { height: 2.5rem; padding-bottom: 0; }

.st-key-week, .st-key-builder, .st-key-targets, .st-key-details { background: var(--panel); }
.st-key-builder hr { margin: .5rem 0; }
.st-key-builder [data-tag] { background: var(--cardio); color: var(--on-block); }
.st-key-strength_inputs [data-tag] { background: var(--strength); }
[role="tab"][aria-selected], [role="tab"][aria-selected] p { color: var(--text); }
[role="tab"][aria-selected="true"] p { font-weight: 700; }

[data-testid="stProgressBarTrack"] {
    background: color-mix(in srgb, currentColor 13%, transparent); }
.st-key-cardio_bar [data-testid="stProgressBarTrack"] > div { background: var(--cardio); }
.st-key-strength_bar [data-testid="stProgressBarTrack"] > div { background: var(--strength); }
[data-testid="stProgressBarTrack"] > div { transition: transform 180ms linear; }
.st-key-metrics { padding-top: 1rem;
    border-top: 1px solid color-mix(in srgb, currentColor 14%, transparent); }

.brand { display: flex; align-items: center; gap: .6rem; font-size: 1.35rem; font-weight: 700; }
.brand img { width: 1.9rem; height: 1.6rem; }

.legend { display: flex; flex-wrap: wrap; gap: .25rem 1.25rem; font-size: .875rem; }
.legend span::before { content: ""; display: inline-block; width: .7rem; height: .7rem;
    margin-right: .4rem; border-radius: 2px; background: var(--c); }

.board { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); margin-top: .75rem; }
.day { padding: 0 .4rem; text-align: center; font-variant-numeric: tabular-nums; }
.day + .day { border-left: 1px solid color-mix(in srgb, currentColor 12%, transparent); }
.day-name { font-weight: 600; font-size: .95rem; }
.lane { height: 150px; margin: .4rem 0; display: flex; flex-direction: column;
    justify-content: flex-end; gap: 2px; }
.block { display: flex; align-items: center; justify-content: center; overflow: hidden;
    border-radius: 3px; background: var(--c); color: var(--on-block); font-size: .8125rem;
    font-weight: 600; line-height: 1.1; }
.rest { margin: auto; font-size: .875rem; opacity: .8; }
.day-total { font-size: .875rem; }

/* Each section adapts to its own width, so phones, tablets and half-screen windows all work. */
.st-key-hero, .st-key-plan, .st-key-week { container-type: inline-size; }
@container (max-width: 680px) {
    [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex: 1 1 100%;
        min-width: 100%; }
    .barbell { height: 104px; }
    .plate { height: 100px; }
    .st-key-metrics [data-testid="stHorizontalBlock"] { display: grid;
        grid-template-columns: 1fr 1fr; }
    .st-key-metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        width: 100%; min-width: 0; }
    [data-testid="stMetricLabel"] p { white-space: normal; }
    .day { padding: 0 .2rem; }
    .block { font-size: .7rem; }
}
@container (max-width: 420px) {
    [data-testid="stMetricValue"] { font-size: 1.45rem; }
    .day-name, .day-total, .rest { font-size: .75rem; }
    .block { font-size: 0; }
}
@media (max-width: 700px) {
    [data-testid="stMainBlockContainer"] { padding: 4.5rem 1rem 3rem; }
}
@media (prefers-reduced-motion: reduce) {
    .plate, [data-testid="stProgressBarTrack"] > div { transition: none; }
}
"""

# Five bars, like a small version of the training week.
LOGO = (
    "data:image/svg+xml;base64,"
    + base64.b64encode(
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 38 32" fill="none" stroke-width="5" '
        b'stroke-linecap="round"><path stroke="#7164e0" d="M3 29V17M19 29V3M35 29V13"/>'
        b'<path stroke="#f2a600" d="M11 29V22M27 29V20"/></svg>'
    ).decode()
)

# st.slider only reports its value when the mouse is released. This control
# reports it several times a second, so the results move while it is held.
# The minus and plus buttons repeat for as long as they are pressed.
SLIDER_HTML = """
<div class="top"><label for="range"></label><output for="range"></output></div>
<div class="row">
  <button type="button" data-step="-1">&minus;</button>
  <input id="range" type="range">
  <button type="button" data-step="1">+</button>
</div>
"""

SLIDER_CSS = """
.top { display: flex; justify-content: space-between; align-items: baseline;
    font-family: var(--st-font); font-size: .875rem; color: var(--st-text-color); }
output { font-size: 1.15rem; font-weight: 600; font-variant-numeric: tabular-nums; }
.row { display: flex; align-items: center; gap: .6rem; }
button { flex: none; width: 2.25rem; height: 2.25rem; padding: 0; font: 600 1.15rem var(--st-font);
    color: var(--st-text-color); background: transparent; border: 1px solid var(--st-border-color);
    border-radius: var(--st-base-radius); cursor: pointer; touch-action: manipulation;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
button:hover { border-color: var(--c); }
button:active { background: color-mix(in srgb, var(--c) 18%, transparent); }
button:disabled { opacity: .4; cursor: default; }
button:focus-visible, input:focus-visible { outline: 2px solid var(--c); outline-offset: 2px; }
input { appearance: none; -webkit-appearance: none; flex: 1; min-width: 0; height: 2.25rem;
    margin: 0; background: transparent; border-radius: 4px; cursor: grab; touch-action: pan-y; }
input:active { cursor: grabbing; }
input::-webkit-slider-runnable-track { height: 8px; border-radius: 4px;
    background: linear-gradient(var(--c), var(--c)) 0 0 / var(--fill) 100% no-repeat,
        color-mix(in srgb, var(--st-text-color) 14%, transparent); }
input::-moz-range-track { height: 8px; border-radius: 4px;
    background: color-mix(in srgb, var(--st-text-color) 14%, transparent); }
input::-moz-range-progress { height: 8px; border-radius: 4px; background: var(--c); }
input::-webkit-slider-thumb { -webkit-appearance: none; width: 22px; height: 22px;
    margin-top: -7px; border: 3px solid var(--c); border-radius: 50%; background: #fff; }
input::-moz-range-thumb { width: 16px; height: 16px; border: 3px solid var(--c);
    border-radius: 50%; background: #fff; }
input:active::-webkit-slider-thumb {
    box-shadow: 0 0 0 7px color-mix(in srgb, var(--c) 22%, transparent); }
"""

SLIDER_JS = """
const FIRST_REPEAT = 350, REPEAT = 60, SEND_EVERY = 80, LONGEST_WAIT = 170;
const sliders = new WeakMap();

// True while Streamlit is still drawing the previous update.
const isDrawing = () =>
  document.querySelector('[data-testid="stApp"]')?.dataset.testScriptState === "running";

// Call tell(theme) whenever the page switches between light and dark.
function watchTheme(element, tell) {
  const app = document.querySelector(".stApp");
  if (!app) return;
  const read = () => getComputedStyle(app).colorScheme;
  let theme = read();
  const observer = new MutationObserver(() => {
    if (!element.isConnected) return observer.disconnect();
    if (read() !== theme) tell((theme = read()));
  });
  observer.observe(app, { attributes: true, attributeFilter: ["class"] });
}

// Run step() once, then keep running it until the press ends.
function pressAndHold(step) {
  step();
  let timer = setTimeout(function again() {
    step();
    timer = setTimeout(again, REPEAT);
  }, FIRST_REPEAT);
  const ends = ["pointerup", "pointercancel", "blur"];
  const stop = (event) => {
    if (event.type === "blur" && event.target !== window) return; // only a text box lost focus
    clearTimeout(timer);
    ends.forEach((name) => window.removeEventListener(name, stop, true));
  };
  ends.forEach((name) => window.addEventListener(name, stop, true));
}

// Give the plus and minus buttons on number boxes the same behavior. Each step
// is sent as an arrow key press, which number boxes already understand.
if (!window.pulsePlanHold) {
  window.pulsePlanHold = true;
  const findButton = (event) => event.target.closest?.('[data-testid^="stNumberInputStep"]');
  window.addEventListener("pointerdown", (event) => {
    const button = findButton(event);
    if (!button || event.button !== 0) return;
    event.stopPropagation();
    event.preventDefault();
    const input = button.closest('[data-testid="stNumberInput"]').querySelector("input");
    const key = button.dataset.testid.endsWith("Up") ? "ArrowUp" : "ArrowDown";
    pressAndHold(() => input.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })));
  }, true);
  window.addEventListener("click", (event) => {
    if (findButton(event) && event.detail > 0) event.stopPropagation(); // already handled
  }, true);
}

export default function ({ parentElement, data, setStateValue }) {
  const range = parentElement.querySelector("input");
  let slider = sliders.get(parentElement);
  if (slider) {
    slider.send = setStateValue;
    return;
  }

  const [minus, plus] = parentElement.querySelectorAll("button");
  const output = parentElement.querySelector("output");
  const row = parentElement.querySelector(".row");
  slider = {
    send: setStateValue,
    style: (name, value) => row.style.setProperty(name, value),
    sentAt: 0,
    timer: null,
  };
  sliders.set(parentElement, slider);

  parentElement.querySelector("label").textContent = data.label;
  minus.setAttribute("aria-label", "Less: " + data.label);
  plus.setAttribute("aria-label", "More: " + data.label);
  range.min = data.low;
  range.max = data.high;
  range.value = data.value;

  const paint = () => {
    const value = Number(range.value);
    const part = (value - data.low) / (data.high - data.low);
    slider.style("--fill", `calc((100% - 22px) * ${part} + 11px)`);
    output.textContent = value + " min";
    range.setAttribute("aria-valuetext", value + " minutes");
    minus.disabled = value <= data.low;
    plus.disabled = value >= data.high;
  };
  const report = () => {
    if (slider.timer) return;
    const sendWhenReady = () => {
      const waited = performance.now() - slider.sentAt;
      if (waited < SEND_EVERY || (isDrawing() && waited < LONGEST_WAIT)) {
        slider.timer = setTimeout(sendWhenReady, 15);
        return;
      }
      slider.timer = null;
      slider.sentAt = performance.now();
      slider.send("value", Number(range.value));
    };
    sendWhenReady();
  };
  const change = () => { paint(); report(); };

  slider.style("--c", `var(--${data.part})`);
  paint();
  watchTheme(row, (theme) => slider.send("theme", theme));
  range.addEventListener("input", change);
  for (const button of [minus, plus]) {
    const step = () => {
      range.value = Number(range.value) + Number(button.dataset.step);
      change();
    };
    button.addEventListener("pointerdown", (event) => {
      if (event.button === 0) pressAndHold(step);
    });
    button.addEventListener("click", (event) => { if (event.detail === 0) step(); }); // keyboard
    button.addEventListener("contextmenu", (event) => event.preventDefault());
  }
}
"""

# The live control needs Streamlit 1.52 or newer. On older versions,
# hold_slider() uses the standard slider instead.
IS_MODERN = tuple(int(part) for part in st.__version__.split(".")[:2]) >= (1, 52)


def make_slider() -> Any:
    """Register the live control, or return None if Streamlit is too old for it."""
    if not IS_MODERN:
        return None
    from streamlit.components.v2 import component

    return component("hold_slider", html=SLIDER_HTML, css=SLIDER_CSS, js=SLIDER_JS)


SLIDER = make_slider()


def hold_slider(label: str, low: int, high: int, start: int, part: str, key: str) -> int:
    """Show a minutes slider that updates while it is held, and return its value."""
    if SLIDER is None:
        return st.slider(label, low, high, start, key=key)
    value = st.session_state.get(key, {}).get("value", start)
    result = SLIDER(
        key=key,
        data={"label": label, "low": low, "high": high, "value": value, "part": part},
        default={"value": start, "theme": None},
        on_value_change=lambda: None,
        on_theme_change=lambda: None,  # reruns the app so the charts change color too
    )
    return max(low, min(high, int(result.value)))


def current_palette() -> Palette:
    """Return the colors that match the light or dark theme in use."""
    return PALETTES["dark" if st.context.theme.type == "dark" else "light"]


def apply_style(palette: Palette) -> None:
    """Add the page styles and make the palette available to them.

    light-dark() lets the browser swap the colors the moment the theme changes.
    Browsers without it use the palette for the current theme.
    """
    current = live = ""
    for name, value in palette.items():
        variable = f"--{name.replace('_', '-')}"
        current += f"{variable}: {value};"
        live += f"{variable}: light-dark({PALETTES['light'][name]}, {PALETTES['dark'][name]});"
    page_css = f":root {{ {current} }}"
    page_css += f"@supports (color: light-dark(#fff, #000)) {{ :root {{ {live} }} }}"
    page_css += PAGE_CSS.replace("FLOOR_IMAGE", FLOOR)

    # The start date calendar does not pick up the sidebar's text color by itself.
    mode = "dark" if palette is PALETTES["dark"] else "light"
    sidebar_text = st.get_option(f"theme.{mode}.sidebar.textColor") if IS_MODERN else None
    if sidebar_text:
        page_css += f'[data-testid="stDateInputCalendar"] {{ color: {sidebar_text}; }}'
    st.html(f"<style>{page_css}</style>")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def get_profile() -> Profile:
    """Show the sidebar and return what the user entered."""
    with st.sidebar:
        st.html(f'<div class="brand"><img alt="" src="{LOGO}">PulsePlan</div>')
        st.header("About you")
        name = st.text_input("First name", placeholder="Optional", max_chars=30).strip()
        age = st.number_input(
            "Age", min_value=18, max_value=100, value=25, help="The formulas here are for adults."
        )
        weight_lb = st.number_input("Weight (lb)", min_value=70, max_value=600, value=160)
        weight_kg = weight_lb * KG_PER_LB
        st.caption(f"That is {weight_kg:.1f} kg.")

        st.header("Your plan")
        goal = st.selectbox("Goal", list(GOALS))
        cardio_target, strength_target = GOALS[goal]
        st.caption(
            f"Weekly target: {cardio_target} minutes of cardio and {strength_target} strength days."
        )
        start = st.date_input("Start date", value=date.today(), format="MM/DD/YYYY")
        weeks = st.slider("Length in weeks", min_value=1, max_value=12, value=4)

    return {
        "name": name,
        "age": age,
        "weight_kg": weight_kg,
        "goal": goal,
        "start": start,
        "weeks": weeks,
    }


def get_workouts() -> Workouts:
    """Show the workout builder and return the chosen workouts."""
    with st.container(border=True, key="builder"):
        st.header("Build your week")

        st.subheader("Cardio")
        activity = st.selectbox("Activity", list(CARDIO))
        effort = st.radio(
            "Effort",
            EFFORTS,
            index=1,
            horizontal=True,
            captions=[CARDIO[activity][level][1] for level in EFFORTS],
        )
        cardio_minutes = hold_slider("Minutes per session", 10, 120, 30, "cardio", "cardio_minutes")
        cardio_days = st.multiselect("Cardio days", DAYS, default=["Monday", "Wednesday", "Friday"])

        st.divider()
        with st.container(key="strength_inputs"):
            st.subheader("Strength")
            include_strength = st.checkbox("Include strength training", value=True)
            if include_strength:
                strength_style = st.selectbox("Style", list(STRENGTH), index=1)
                strength_minutes = hold_slider(
                    "Minutes per strength session", 10, 90, 30, "strength", "lift_minutes"
                )
                strength_days = st.multiselect(
                    "Strength days", DAYS, default=["Tuesday", "Thursday"]
                )
            else:
                strength_style, strength_minutes, strength_days = "Weights, 8 to 15 reps", 0, []
                st.write("Tick the box to add strength sessions to your week.")

        st.divider()
        st.subheader(EXTRAS)
        extras = []
        if st.checkbox("5-minute warm-up walk", value=True):
            extras.append(WARM_UP)
        if st.checkbox("5-minute cool-down stretch", value=True):
            extras.append(COOL_DOWN)

    return {
        "activity": activity,
        "effort": effort,
        "cardio_met": CARDIO[activity][effort][0],
        "cardio_minutes": cardio_minutes,
        "cardio_days": cardio_days,
        "strength_style": strength_style,
        "strength_met": STRENGTH[strength_style],
        "strength_minutes": strength_minutes,
        "strength_days": strength_days,
        "extras": extras,
    }


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


def show_barbell(week: pd.DataFrame) -> None:
    """Load a barbell with one plate per workout. Longer workouts get thicker plates."""
    colors = PALETTES["dark"]  # the floor is dark in both themes
    plates = [
        (day["Day"], part.lower(), day[f"{part} minutes"])
        for day in week.to_dict("records")
        for part in ("Cardio", "Strength")
        if day[f"{part} minutes"]
    ]
    total = sum(12 + minutes * 0.3 for *_, minutes in plates)
    fit = min(1, 290 / total) if plates else 1  # shrink plates to fit the bar
    drawn = "".join(
        f'<div class="plate" title="{day}: {part}, {minutes} min" '
        f'style="--c: {colors[part]}; --w: {(12 + minutes * 0.3) * fit:.1f}px"></div>'
        for day, part, minutes in plates
    )
    st.html(
        '<div class="barbell"><div class="shaft steel"></div><div class="collar steel"></div>'
        f'{drawn}<div class="sleeve steel"></div></div>'
    )
    st.caption(
        f"{plural(len(plates), 'plate')} on the bar, one per workout. "
        "Longer workouts load thicker plates."
        if plates
        else "The bar is empty. Every workout you add loads a plate."
    )


def show_board(workouts: Workouts, week: pd.DataFrame) -> None:
    """Draw the week as seven columns, with taller blocks for longer sessions."""
    scale = 150 / max(90, week["Minutes"].max())  # pixels per minute
    parts = [
        ("extra", "", "Extra minutes"),
        ("strength", "Strength", "Strength minutes"),
        ("cardio", workouts["activity"], "Cardio minutes"),
    ]
    rest = '<div class="rest">Rest</div>'
    columns = ""
    for day in week.to_dict("records"):
        blocks = ""
        for color, label, column in parts:
            minutes = day[column]
            if minutes:
                text = html.escape(label) if minutes * scale >= 18 else ""
                blocks += (
                    f'<div class="block" style="--c: var(--{color}); '
                    f'height: {minutes * scale:.1f}px">{text}</div>'
                )
        columns += (
            f'<div class="day"><div class="day-name">{day["Day"][:3]}</div>'
            f'<div class="lane">{blocks or rest}</div>'
            f'<div class="day-total">{format_time(day["Minutes"]) if blocks else "&nbsp;"}</div>'
            "</div>"
        )
    colors = {"cardio": "Cardio", "strength": "Strength", "extra": EXTRAS}
    legend = "".join(
        f'<span style="--c: var(--{color})">{part}</span>' for color, part in colors.items()
    )
    st.html(f'<div class="legend">{legend}</div><div class="board">{columns}</div>')


def show_metrics(profile: Profile, workouts: Workouts, week: pd.DataFrame) -> None:
    """Show the four headline numbers."""
    training_days = int((week["Minutes"] > 0).sum())
    vigorous = workouts["cardio_met"] >= VIGOROUS_MET
    low, high = heart_rate_zone(profile["age"], vigorous)

    calories, time, days, heart = st.columns(4)
    calories.metric(
        "Calories per week",
        f"{int(week['Calories'].sum()):,}",
        help="An estimate. Real numbers vary from person to person.",
    )
    time.metric("Time per week", format_time(int(week["Minutes"].sum())))
    days.metric("Training days", f"{training_days} of 7")
    heart.metric(
        "Cardio heart rate (bpm)",
        f"{low} to {high}" if workouts["cardio_days"] else "No cardio",
        help="Beats per minute: the CDC target range for your age at this effort.",
    )


def show_targets(profile: Profile, workouts: Workouts, week: pd.DataFrame) -> None:
    """Compare the week with the goal and respond to what the user picked."""
    cardio_target, strength_target = GOALS[profile["goal"]]
    strength_days = len(workouts["strength_days"])

    # The CDC counts one vigorous minute as two moderate minutes.
    credit = 2 if workouts["cardio_met"] >= VIGOROUS_MET else 1
    cardio_done = workouts["cardio_minutes"] * len(workouts["cardio_days"]) * credit

    with st.container(key="cardio_bar"):
        st.progress(
            min(cardio_done / cardio_target, 1.0),
            text=f"**Cardio:** {cardio_done} of {cardio_target} minutes",
        )
    if credit == 2 and cardio_done:
        st.caption("This effort is vigorous, so each minute counts twice.")
    with st.container(key="strength_bar"):
        st.progress(
            min(strength_days / strength_target, 1.0),
            text=f"**Strength:** {strength_days} of {strength_target} days",
        )

    cardio_met_goal = cardio_done >= cardio_target
    strength_met_goal = strength_days >= strength_target
    goal = profile["goal"].lower()
    more_days = plural(strength_target - strength_days, "more strength day")
    more_minutes = plural(math.ceil((cardio_target - cardio_done) / credit), "more minute")

    if week["Minutes"].sum() == 0:
        st.info("Your week is empty. Pick at least one cardio or strength day to begin.")
        return

    if cardio_met_goal and strength_met_goal:
        st.success(f"This week meets both targets for your goal: {goal}.")
    elif strength_met_goal:
        st.warning(
            f"Strength is on target. Add {more_minutes} of "
            f"{workouts['activity'].lower()} a week to reach your cardio target."
        )
    elif cardio_met_goal:
        st.warning(f"Cardio is on target. Add {more_days} to reach your goal.")
    else:
        st.warning(
            f"To reach your targets, add {more_minutes} of "
            f"{workouts['activity'].lower()} and {more_days} a week."
        )

    if (week["Minutes"] > 0).all():
        st.warning("You have no rest day. Leave at least one day free to recover.")
    if has_back_to_back_days(workouts["strength_days"]):
        st.info("Some strength days are back to back. Work different muscles on those days.")


def show_calories_tab(week: pd.DataFrame, palette: Palette) -> None:
    """Chart the calories for each day of the week."""
    st.subheader("Calories by day")
    if week["Calories"].sum() == 0:
        st.info("Add a workout to see your chart.")
        return

    data = week.drop(columns="Calories").melt(
        id_vars=["Day", "Workout"],
        value_vars=PARTS,
        var_name="Part",
        value_name="Calories",
    )
    data["Order"] = data["Part"].map(PARTS.index)
    colors = [palette["cardio"], palette["strength"], palette["extra"]]
    st.vega_lite_chart(
        {
            "description": "Calories burned on each day, split by type of workout.",
            "datasets": {"week": data},
            "data": {"name": "week"},
            "background": "transparent",
            "height": 280,
            "mark": {"type": "bar", "size": 32},
            "encoding": {
                "x": {
                    "field": "Day",
                    "type": "nominal",
                    "sort": DAYS,
                    "title": None,
                    "axis": {"labelAngle": 0, "labelExpr": "slice(datum.label, 0, 3)"},
                },
                "y": {"field": "Calories", "type": "quantitative"},
                "color": {
                    "field": "Part",
                    "type": "nominal",
                    "scale": {"domain": PARTS, "range": colors},
                    "legend": {"title": None, "orient": "top"},
                },
                "order": {"field": "Order", "type": "ordinal"},
                "tooltip": [{"field": name} for name in ("Day", "Workout", "Part", "Calories")],
            },
        },
    )
    with st.expander("See the numbers"):
        st.dataframe(week[["Day", *PARTS, "Calories"]], hide_index=True)


def show_schedule_tab(profile: Profile, schedule: pd.DataFrame) -> str:
    """List every workout with its date, and return the user's notes."""
    st.subheader("Every workout, with dates")
    if schedule.empty:
        st.info("Add a workout to see your schedule.")
    else:
        st.write(
            f"**{plural(len(schedule), 'workout')}** over {plural(profile['weeks'], 'week')}: "
            f"{format_time(int(schedule['Minutes'].sum()))} of training and about "
            f"{int(schedule['Calories'].sum()):,} calories."
        )
        st.dataframe(
            schedule,
            hide_index=True,
            height=300,
            column_config={"Date": st.column_config.DateColumn(format="ddd, MMM D")},
        )

    notes = st.text_area(
        "Notes to self",
        placeholder="Gym opens at 6. Bring a water bottle.",
        max_chars=500,
        help="Your notes are added to the end of the downloaded plan.",
    ).strip()
    if re.search(r"\b(pain|painful|hurts?|hurting|injur(y|ies|ed))\b", notes, re.IGNORECASE):
        st.warning("You mentioned pain or an injury. Check with a doctor before you start.")
    return notes


def show_compare_tab(profile: Profile, workouts: Workouts, palette: Palette) -> None:
    """Compare all the activities at the chosen effort and length."""
    minutes, effort = workouts["cardio_minutes"], workouts["effort"]
    st.subheader(f"Calories in {minutes} minutes at {effort.lower()} effort")

    data = pd.DataFrame(
        [
            {
                "Activity": activity,
                "Pace": levels[effort][1],
                "Calories": calories_burned(levels[effort][0], profile["weight_kg"], minutes),
                "Chosen": activity == workouts["activity"],
            }
            for activity, levels in CARDIO.items()
        ]
    )
    ranked = data.sort_values("Calories", ascending=False)
    ranking = ranked["Activity"].tolist()
    faded = {"condition": {"test": "datum.Chosen", "value": 1}, "value": 0.35}
    st.vega_lite_chart(
        {
            "description": f"Activities ranked by calories burned, led by {ranking[0]}.",
            "datasets": {"activities": data},
            "data": {"name": "activities"},
            "background": "transparent",
            "height": 240,
            "encoding": {
                "x": {"field": "Calories", "type": "quantitative", "axis": None},
                "y": {"field": "Activity", "type": "nominal", "sort": ranking, "title": None},
                "tooltip": [{"field": name} for name in ("Activity", "Pace", "Calories")],
            },
            "layer": [
                {
                    "mark": {
                        "type": "bar",
                        "size": 24,
                        "cornerRadiusEnd": 4,
                        "color": palette["cardio"],
                    },
                    "encoding": {"opacity": faded},
                },
                {
                    "mark": {
                        "type": "text",
                        "align": "left",
                        "dx": 6,
                        "fontSize": 13,
                        "color": palette["text"],
                    },
                    "encoding": {"text": {"field": "Calories"}},
                },
            ],
        },
    )

    best = ranked.iloc[0]
    chosen = data[data["Chosen"]].iloc[0]
    if best["Activity"] == chosen["Activity"]:
        st.write(f"{chosen['Activity']} burns the most of these five at this effort.")
    else:
        st.write(
            f"{best['Activity']} burns the most: {best['Calories'] - chosen['Calories']} calories "
            f"more than {chosen['Activity'].lower()} in the same time."
        )


def show_math_tab(profile: Profile, workouts: Workouts) -> None:
    """Work through the formulas using the user's own numbers."""
    met, minutes = workouts["cardio_met"], workouts["cardio_minutes"]
    weight_kg, age = profile["weight_kg"], profile["age"]
    calories = calories_burned(met, weight_kg, minutes)

    st.subheader("How the numbers are calculated")
    st.write(
        "A MET measures how hard an activity is. Sitting still is 1 MET, and "
        f"{workouts['activity'].lower()} at {workouts['effort'].lower()} effort is {met} METs."
    )
    st.code(
        "calories = MET x 3.5 x weight in kg / 200 x minutes\n"
        f"         = {met} x 3.5 x {weight_kg:.1f} / 200 x {minutes}\n"
        f"         = {calories} calories per cardio session\n\n"
        "maximum heart rate = 220 - age\n"
        f"                   = 220 - {age}\n"
        f"                   = {220 - age} beats per minute",
        language=None,
    )
    st.write(
        "Your target heart rate is 64% to 76% of the maximum for moderate cardio, "
        "and 77% to 93% for vigorous cardio (6 METs or more)."
    )
    st.write(
        "**Sources:** "
        "[2024 Compendium of Physical Activities](https://pacompendium.com/) for MET values, "
        "[CDC activity guidelines for adults]"
        "(https://www.cdc.gov/physical-activity-basics/guidelines/adults.html) for weekly targets, "
        "[CDC intensity guide](https://www.cdc.gov/physical-activity-basics/measuring/index.html) "
        "for moderate and vigorous effort. The 300-minute endurance target and the 3-day "
        "strength target are this planner's own step up from the CDC minimum."
    )


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


@st.cache_resource(show_spinner=False)
def hide_closed_tab_messages() -> None:
    """Keep the terminal clean on Windows.

    Python logs a harmless connection error whenever a browser tab is closed.
    This skips only those messages. cache_resource makes it run just once.
    """

    def keep(record: logging.LogRecord) -> bool:
        return not (record.exc_info and isinstance(record.exc_info[1], ConnectionError))

    logging.getLogger("asyncio").addFilter(keep)


def main() -> None:
    """Lay out the page from top to bottom."""
    st.set_page_config(page_title="PulsePlan", page_icon=":material/monitor_heart:", layout="wide")
    hide_closed_tab_messages()

    palette = current_palette()
    apply_style(palette)

    profile = get_profile()
    name = escape_markdown(profile["name"])

    with st.container(key="hero"):
        heading, barbell = st.columns([1, 1], gap="medium", vertical_alignment="center")
    with heading:
        st.title(f"{name}'s training week" if name else "Your training week")
        st.write(
            f"{profile['goal']} plan: {plural(profile['weeks'], 'week')} "
            f"from {profile['start']:%A, %B} {profile['start'].day}."
        )

    # The board sits above the builder on the page, but needs the builder's
    # values, so its place is saved here and filled in further down.
    board = st.container(border=True, key="week")
    with st.container(key="plan"):
        builder, results = st.columns([1, 1.25], gap="medium")

    with builder:
        workouts = get_workouts()
    week = build_week(workouts, profile["weight_kg"])
    schedule = build_schedule(week, profile["start"], profile["weeks"])

    with barbell:
        show_barbell(week)
    with board:
        show_board(workouts, week)
        with st.container(key="metrics"):
            show_metrics(profile, workouts, week)

    with results:
        with st.container(border=True, key="targets"):
            st.header("Weekly targets")
            show_targets(profile, workouts, week)

        with st.container(border=True, key="details"):
            schedule_tab, calories_tab, compare_tab, math_tab = st.tabs(
                ["Schedule", "Calories", "Compare activities", "The math"]
            )
            with schedule_tab:
                notes = show_schedule_tab(profile, schedule)
            with calories_tab:
                show_calories_tab(week, palette)
            with compare_tab:
                show_compare_tab(profile, workouts, palette)
            with math_tab:
                show_math_tab(profile, workouts)

    def build_file() -> str:
        return plan_as_text(profile, schedule, notes)

    with heading:
        st.download_button(
            "Download plan",
            data=build_file if IS_MODERN else build_file(),  # modern: built on click
            file_name="workout_plan.txt",
            mime="text/plain",
            icon=":material/download:",
            type="primary",
            disabled=schedule.empty,
        )

    with st.container(key="footer"):
        st.divider()
        st.caption(
            "Estimates for healthy adults, not medical advice. "
            "Talk to a doctor before you start a new exercise program."
        )


if __name__ == "__main__":
    main()

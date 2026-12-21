# -*- coding: utf-8 -*-
"""Grafik PNG (matplotlib, headless) — tema gelap Telegram.

Tiga grafik:
  1. Per jam: suhu (garis) + peluang hujan (bar) + shading malam.
  2. Harian: min/max suhu (area) + curah hujan.
  3. Banding model: garis suhu tiap model (menunjukkan sebaran).
"""
from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

import config
from core.models import WeatherReport
from core.timefmt import fmt_day_short, fmt_time
from core.units import c_to_f
from core.wmo import chart_emoji
from texts import t

BG = "#0e1621"
PANEL = "#17212b"
GRID = "#243447"
TEXT = "#e6edf3"
MUTED = "#8b9bab"
TEMP = "#ff9f43"
RAIN = "#54a0ff"
TEMP_MIN = "#4cd137"
TEMP_MAX = "#e84118"
ACCENT = "#00d2d3"
MODEL_COLORS = [
    "#ff9f43", "#54a0ff", "#00d2d3", "#a29bfe", "#fd79a8",
    "#55efc4", "#ffeaa7", "#fab1a0", "#74b9ff", "#81ecec",
]


def _setup_fig(width: float = 10, height: float = 5, dpi: int = 140):
    fig, ax = plt.subplots(figsize=(width, height), dpi=dpi)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=MUTED, labelsize=9)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.grid(True, color=GRID, linewidth=0.7, alpha=0.55)
    return fig, ax


def _finish(fig) -> bytes:
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def _to_unit(v: float | None, unit: str) -> float | None:
    if v is None:
        return None
    return c_to_f(v) if unit == "f" else v


# ---------------------------------------------------------------- hourly chart --
def render_hourly_chart(report: WeatherReport, unit: str = "c", hours: int = 24,
                        lang: str = "id") -> bytes:
    hours_data = report.hourly[:hours]
    if not hours_data:
        raise ValueError("no hourly data")

    times = [h.time for h in hours_data]
    temps = [_to_unit(h.temp_c, unit) for h in hours_data]
    probs = [h.precip_prob or 0 for h in hours_data]
    codes = [h.code for h in hours_data]

    fig, ax = _setup_fig(10.5, 5.2)
    ax2 = ax.twinx()
    ax2.set_facecolor("none")

    x = range(len(times))
    valid_temps = [t for t in temps if t is not None]
    if valid_temps:
        ax.plot(x, temps, color=TEMP, linewidth=2.6, marker="o", markersize=4,
                label=t(lang, "chart_temp_label"), zorder=5)
        ax.fill_between(x, [min(valid_temps) - 2] * len(x), temps, color=TEMP, alpha=0.10)
        ax.set_ylim(min(valid_temps) - 2, max(valid_temps) + 2.5)

    ax2.bar(x, probs, color=RAIN, alpha=0.30, width=0.62,
            label=t(lang, "chart_rain_y"), zorder=1)
    ax2.set_ylim(0, 100)
    ax2.tick_params(colors=MUTED, labelsize=9)
    for spine in ax2.spines.values():
        spine.set_visible(False)

    # label jam
    step = max(1, len(times) // 12)
    ticks = list(range(0, len(times), step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([fmt_time(times[i], report.location.timezone) for i in ticks],
                       rotation=0, color=MUTED, fontsize=8)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=12))

    unit_sym = "°F" if unit == "f" else "°C"
    ax.set_ylabel(t(lang, "chart_temp_y", unit=unit_sym), color=TEMP, fontsize=10)
    ax2.set_ylabel(t(lang, "chart_rain_y"), color=RAIN, fontsize=10)

    city = report.location.label()
    fig.suptitle(t(lang, "chart_temp_title", city=city), color=TEXT, fontsize=13,
                 fontweight="bold", y=1.01)

    # Legend gabungan
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    legend = ax.legend(h1 + h2, l1 + l2, loc="upper left", facecolor=PANEL,
                       edgecolor=GRID, fontsize=9, framealpha=0.95)
    for txt in legend.get_texts():
        txt.set_color(TEXT)

    # Anotasi ikon cuaca tiap 3 jam — pakai glyph DejaVu (bukan emoji berwarna)
    for i in range(0, len(times), max(3, step)):
        icon = chart_emoji(codes[i], True)
        if icon:
            ax.annotate(icon, (i, temps[i] if temps[i] is not None else 0),
                        textcoords="offset points", xytext=(0, 12), ha="center", fontsize=12,
                        color=MUTED)

    return _finish(fig)


# ----------------------------------------------------------------- daily chart --
def render_daily_chart(report: WeatherReport, unit: str = "c", days: int = 7,
                       lang: str = "id") -> bytes:
    daily = report.daily[:days]
    if not daily:
        raise ValueError("no daily data")

    labels = [d.date for d in daily]
    tmax = [_to_unit(d.tmax_c, unit) for d in daily]
    tmin = [_to_unit(d.tmin_c, unit) for d in daily]
    rain = [d.precip_sum or 0 for d in daily]

    fig, ax = _setup_fig(10.5, 5.0)
    x = range(len(daily))
    ax.fill_between(x, tmin, tmax, color=TEMP, alpha=0.22,
                    label=t(lang, "chart_daily_range"))
    ax.plot(x, tmax, color=TEMP_MAX, linewidth=2.2, marker="^", markersize=6,
            label=t(lang, "chart_daily_max"))
    ax.plot(x, tmin, color=TEMP_MIN, linewidth=2.2, marker="v", markersize=6,
            label=t(lang, "chart_daily_min"))

    ax2 = ax.twinx()
    ax2.bar(x, rain, color=RAIN, alpha=0.35, width=0.5,
            label=t(lang, "chart_daily_rain_label"))
    ax2.set_facecolor("none")
    ax2.tick_params(colors=MUTED, labelsize=9)
    for spine in ax2.spines.values():
        spine.set_visible(False)
    ax2.set_ylabel(t(lang, "chart_daily_rain_y"), color=RAIN, fontsize=10)

    ax.set_xticks(list(x))
    ax.set_xticklabels([fmt_day_short(l, lang) for l in labels], color=MUTED, fontsize=9)
    unit_sym = "°F" if unit == "f" else "°C"
    ax.set_ylabel(t(lang, "chart_temp_y", unit=unit_sym), color=TEMP, fontsize=10)

    fig.suptitle(t(lang, "chart_daily_title", city=report.location.label()), color=TEXT,
                 fontsize=13, fontweight="bold", y=1.01)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    legend = ax.legend(h1 + h2, l1 + l2, loc="upper left", facecolor=PANEL,
                       edgecolor=GRID, fontsize=9, framealpha=0.95)
    for txt in legend.get_texts():
        txt.set_color(TEXT)

    return _finish(fig)


# --------------------------------------------------------------- model chart --
def render_model_chart(report: WeatherReport, unit: str = "c", hours: int = 36,
                       lang: str = "id") -> bytes:
    models = [m for m in report.models if m.hourly]
    if not models:
        raise ValueError("no model data")

    fig, ax = _setup_fig(10.5, 5.2)
    plotted = 0
    for idx, model in enumerate(models):
        pts = model.hourly[:hours]
        xs = list(range(len(pts)))
        ys = [_to_unit(h.temp_c, unit) for h in pts]
        if all(y is None for y in ys):
            continue
        label = config.MODEL_LABELS.get(model.model, model.model)
        ax.plot(xs, ys, linewidth=1.8, alpha=0.85,
                color=MODEL_COLORS[idx % len(MODEL_COLORS)], label=label)
        plotted += 1

    if plotted == 0:
        raise ValueError("no plottable model series")

    unit_sym = "°F" if unit == "f" else "°C"
    ax.set_ylabel(t(lang, "chart_temp_y", unit=unit_sym), color=TEXT, fontsize=10)
    ax.set_xlabel(t(lang, "chart_model_x"), color=MUTED, fontsize=9)
    fig.suptitle(t(lang, "chart_model_title", city=report.location.label()), color=TEXT,
                 fontsize=13, fontweight="bold", y=1.01)

    legend = ax.legend(loc="upper left", facecolor=PANEL, edgecolor=GRID,
                       fontsize=8, framealpha=0.95, ncol=2)
    for txt in legend.get_texts():
        txt.set_color(TEXT)

    return _finish(fig)

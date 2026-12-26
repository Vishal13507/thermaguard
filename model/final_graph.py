"""The one graph of the final comparison: figures/final_comparison.png."""
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import final_compare as fc
import final_tune as ft

INK, SOFT, GRID, BASE, BLUE, GREY, BLUE_LIGHT, GREY_LIGHT = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0", "#85898f", "#a9cdf4", "#d3d5d8"


def draw(false):
    """false: {errors: {method: (safe bursts shut down % with the old tuning, with the new one)}}. Full errors."""
    with open(fc.RESULTS / "growing_table.csv") as f:
        rows = {q[1]: q[3:] for q in csv.reader(f) if q[0] == "full" and q[2] == "GROWING FAULTS MISSED"}
    missed = {m: tuple(float(rows[k][i].rstrip("%")) for k in ("without", "with")) for i, m in enumerate(ft.METHODS)}
    order = ["tg", "both", "delayed", "fixed", "alarm"]
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 13, "text.color": INK, "axes.edgecolor": BASE, "xtick.color": SOFT})
    fig, axes = plt.subplots(2, 1, figsize=(6.6, 9.8), dpi=170, sharex=True)
    for ax, d, title in ((axes[0], missed, "Suddenly growing faults missed"), (axes[1], false["full"], "Safe bursts shut down for nothing")):
        for y, m in enumerate(order[::-1]):
            me = m == "tg"
            for v, dy, color in ((d[m][0], .19, BLUE_LIGHT if me else GREY_LIGHT), (d[m][1], -.19, BLUE if me else GREY)):
                ax.barh(y + dy, v, height=.33, color=color, zorder=2)
                ax.text(v + 1.5, y + dy, "0%" if v < .005 else f"{v:.2f}%" if v < .1 else f"{v:.1f}%", va="center_baseline", zorder=3, bbox=dict(fc="white", ec="none", pad=.8),
                        fontweight="bold" if me and dy < 0 else "normal", fontsize=12)
        ax.set_yticks(range(5), [ft.NAMES[m] for m in order[::-1]])
        for lab, m in zip(ax.get_yticklabels(), order[::-1]):
            lab.set_color(INK); lab.set_fontweight("bold" if m == "tg" else "normal")
        ax.set_title(title, loc="left", fontsize=15, fontweight="bold", pad=8)
        ax.set_xlim(0, 112); ax.set_xticks([0, 25, 50, 75, 100], ["0", "25", "50", "75", "100%"])
        ax.grid(axis="x", color=GRID, lw=.8, zorder=0); ax.tick_params(length=0)
        for s in ("top", "right", "bottom"): ax.spines[s].set_visible(False)
    fig.text(.02, .984, "Five ways to protect a MOSFET", fontsize=18, fontweight="bold", va="top")
    fig.text(.02, .952, "2,000 new simulated boards that differ from the design.\nWarm and cold starts, air 0 to 40 °C. Shorter bars are better.", fontsize=12, color=SOFT, va="top", linespacing=1.4)
    fig.legend(handles=[Patch(color=GREY_LIGHT, label="Tuned without sudden jumps"), Patch(color=GREY, label="Tuned with sudden jumps (now)")],
               loc="upper left", bbox_to_anchor=(.005, .905), ncols=2, frameon=False, fontsize=11.5, handlelength=1.1, handleheight=1.0, columnspacing=1.4)
    fig.subplots_adjust(left=.29, right=.97, top=.835, bottom=.04, hspace=.2)
    fig.savefig(fc.fb.cf.ROOT / "figures/final_comparison.png"); plt.close(fig)

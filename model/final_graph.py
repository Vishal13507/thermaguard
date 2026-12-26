"""The one graph of the final comparison: figures/final_comparison.png."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import final_compare as fc
import final_tune as ft

INK, SOFT, GRID, BASE, BLUE, GREY = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0", "#a9adb3"


def draw(g):
    """g: {errors: {method: (faults missed %, safe bursts shut down %)}}. Full errors, two bars per method."""
    d = g["full"]
    order = sorted(ft.METHODS, key=lambda m: (d[m][0] > 0.1, d[m][1]))
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 13, "text.color": INK, "axes.edgecolor": BASE, "xtick.color": SOFT})
    fig, axes = plt.subplots(2, 1, figsize=(6.4, 8.6), dpi=170, sharex=True)
    for ax, k, title in ((axes[0], 0, "Real faults missed"), (axes[1], 1, "Safe bursts shut down for nothing")):
        for y, m in enumerate(order[::-1]):
            v = d[m][k]; me = m == "tg"
            ax.barh(y, v, height=0.56, color=BLUE if me else GREY, zorder=2)
            ax.text(v + 1.5, y, "0%" if v < 0.005 else f"{v:.1f}%", va="center_baseline", zorder=3, bbox=dict(fc="white", ec="none", pad=1.5), ha="left", fontweight="bold" if me else "normal", fontsize=14)
        ax.set_yticks(range(5), [ft.NAMES[m] for m in order[::-1]])
        for lab, m in zip(ax.get_yticklabels(), order[::-1]):
            lab.set_color(INK); lab.set_fontweight("bold" if m == "tg" else "normal")
        ax.set_title(title, loc="left", fontsize=15, fontweight="bold", pad=8)
        ax.set_xlim(0, 106); ax.set_xticks([0, 25, 50, 75, 100], ["0", "25", "50", "75", "100%"])
        ax.grid(axis="x", color=GRID, lw=0.8, zorder=0); ax.tick_params(length=0)
        for s in ("top", "right", "bottom"): ax.spines[s].set_visible(False)
    fig.text(0.02, 0.978, "Five ways to protect a MOSFET", fontsize=18, fontweight="bold", va="top")
    fig.text(0.02, 0.942, "2,000 new simulated boards that differ from the design.\nWarm and cold starts, air 0 to 40 °C. Shorter bars are better.", fontsize=12, color=SOFT, va="top", linespacing=1.4)
    fig.subplots_adjust(left=0.30, right=0.97, top=0.835, bottom=0.045, hspace=0.26)
    fig.savefig(fc.fb.cf.ROOT / "figures/final_comparison.png"); plt.close(fig)

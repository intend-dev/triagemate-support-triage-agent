#!/usr/bin/env python3
"""Draw figures/figure-1-architecture.png: the TriageMate staged loop.

Run from anywhere: ``python build/architecture_figure.py``. The picture shows
the persona, memory and guard panels on the left, the staged flow in the
centre and the exits on the right. It needs matplotlib only.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent.parent / "figures" / "figure-1-architecture.png"

WIDTH, HEIGHT = 1300, 1100
NEUTRAL, BLUE, PINK, GREEN = "#f7f4ee", "#e3eaf6", "#f9e6e3", "#e4f0e6"
INK = "#1b1b1b"

CENTER_X, CENTER_W = 440, 420
RIGHT_X, RIGHT_W = 970, 290
LEFT_X, LEFT_W = 40, 360


def box(ax, x, y, w, h, text, color, size=13, bold=False):
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0,rounding_size=8",
        facecolor=color, edgecolor=INK, linewidth=1.6))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size,
            color=INK, linespacing=1.45, fontweight="bold" if bold else "normal")


def arrow(ax, start, end, label=None, label_at=None, rotation=0, rad=0.0):
    ax.annotate("", xy=end, xytext=start, arrowprops=dict(
        arrowstyle="-|>", color=INK, linewidth=1.5, shrinkA=0, shrinkB=0,
        connectionstyle=f"arc3,rad={rad}"))
    if label:
        ax.text(*label_at, label, ha="center", va="center", fontsize=11.5,
                color=INK, rotation=rotation,
                bbox=dict(facecolor="white", edgecolor="none", pad=1.5))


def line(ax, *points):
    xs, ys = zip(*points)
    ax.plot(xs, ys, color=INK, linewidth=1.5, solid_capstyle="butt")


def main() -> None:
    fig = plt.figure(figsize=(WIDTH / 100, HEIGHT / 100), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, WIDTH)
    ax.set_ylim(HEIGHT, 0)  # y grows downward
    ax.axis("off")

    # centre flow: (key, label, height, colour)
    flow = [
        ("request", "Request", 60, NEUTRAL),
        ("screen", "Input screen\n(code)", 80, PINK),
        ("hyp", "Hypothesis (model)\ncategory, priority,\nroute, confidence", 95, NEUTRAL),
        ("tools", "Dispatched tools (code)\nlookup_policy(category)\nsearch_knowledge_base\nstatus and prior tickets\nwhen an ACC- id is present", 150, BLUE),
        ("toolscreen", "Tool-result screen\n(code)", 70, PINK),
        ("crit", "Critique (model)\npasses or says what to change", 80, NEUTRAL),
        ("review", "Code review\n(code)", 70, NEUTRAL),
        ("gate", "Human gate\n(code)", 70, PINK),
    ]
    gap = 38
    y = 30
    pos: dict[str, tuple[float, float]] = {}
    for key, label, h, color in flow:
        if key == "gate":
            y += 45  # room for the "under 0.6" arrow into Human review
        box(ax, CENTER_X, y, CENTER_W, h, label, color, bold=key in ("hyp", "crit"))
        pos[key] = (y, h)
        y += h + gap
    cx = CENTER_X + CENTER_W / 2

    for (a, _, ha, _), (b, _, _, _) in zip(flow, flow[1:]):
        arrow(ax, (cx, pos[a][0] + pos[a][1]), (cx, pos[b][0]))

    def mid(key):
        return pos[key][0] + pos[key][1] / 2

    right = CENTER_X + CENTER_W
    # exits on the right
    sy, sh = pos["screen"]
    box(ax, RIGHT_X, sy, RIGHT_W, sh, "Screened stop\nno model call", PINK)
    arrow(ax, (right, mid("screen")), (RIGHT_X, mid("screen")), "flagged",
          ((right + RIGHT_X) / 2, mid("screen") - 18))

    ty, th = pos["toolscreen"]
    box(ax, RIGHT_X, ty, RIGHT_W, th, "Screened stop\nflagged tool result", PINK)
    arrow(ax, (right, mid("toolscreen")), (RIGHT_X, mid("toolscreen")), "flagged",
          ((right + RIGHT_X) / 2 - 22, mid("toolscreen") - 16))

    # both model calls can hit these stops; the shipped settings never reach them
    limit_text = "Limit stop\nstep limit or budget cap\nnot reached with the\nshipped settings"
    limit_h = 104
    for key in ("hyp", "crit"):
        box(ax, RIGHT_X, mid(key) - limit_h / 2, RIGHT_W, limit_h, limit_text, PINK, size=12)
        arrow(ax, (right, mid(key)), (RIGHT_X, mid(key)))

    # the stop before an irreversible tool; none of the four shipped tools is one
    approval_text = "Approval stop\nirreversible tool\nnot used by the four\nshipped tools"
    box(ax, RIGHT_X, mid("tools") - limit_h / 2, RIGHT_W, limit_h, approval_text, PINK, size=12)
    arrow(ax, (right, mid("tools")), (RIGHT_X, mid("tools")))

    ry, rh = pos["review"]
    box(ax, RIGHT_X, ry, RIGHT_W, rh, "Human review", PINK)
    # one revision: Code review sends the hypothesis back through the left gutter
    loop_x = (LEFT_X + LEFT_W - 60 + CENTER_X) / 2
    line(ax, (CENTER_X, mid("review")), (loop_x, mid("review")), (loop_x, mid("hyp")))
    arrow(ax, (loop_x, mid("hyp")), (CENTER_X, mid("hyp")))
    ax.text(loop_x, (mid("hyp") + mid("review")) / 2,
            "fail once, or hypothesis not readable: revise and ask again", ha="center", va="center",
            fontsize=11.5, color=INK, rotation=90,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.5))
    arrow(ax, (right, mid("review")), (RIGHT_X, mid("review")), "second fail",
          ((right + RIGHT_X) / 2, mid("review") - 16))

    gy, gh = pos["gate"]
    box(ax, RIGHT_X, gy, RIGHT_W, gh, "Route decision\nDecision JSON", GREEN)
    start, end = (right, gy + 10), (RIGHT_X + 40, ry + rh)
    arrow(ax, start, end, "under 0.6",
          ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2), rotation=0)
    arrow(ax, (right, mid("gate")), (RIGHT_X, mid("gate")), "stands",
          ((right + RIGHT_X) / 2, mid("gate") - 16))

    # left panels
    panels = [
        (40, 190, "Persona\n\nTriageMate\ninstructions.md\n\ngoal, labels,\nboundaries", GREEN),
        (260, 260, "Memory\n\nthis run:\nmessage history\n\nacross runs:\nprior_tickets\nthree ids, or empty", BLUE),
        (560, 330, "Safeguards\n\ninput screen\ntool-result screen\nbudget cap\nirreversible-tool stop\nconfidence floor 0.6", PINK),
    ]
    for top, h, text, color in panels:
        box(ax, LEFT_X, top, LEFT_W - 60, h, text, color, size=12.5)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=100)
    plt.close(fig)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()

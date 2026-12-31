# SPDX-License-Identifier: AGPL-3.0-only
"""Draw the study's two charts as plain SVG, in a light and a dark version."""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from pathlib import Path

WIDTH = 760
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
THEMES = {
    "light": {
        "surface": "#ffffff",
        "ink": "#191919",
        "muted": "#666666",
        "grid": "#e4e4e4",
        "band": "#efefef",
        "same": "#257de0",
        "different": "#f47230",
    },
    "dark": {
        "surface": "#191919",
        "ink": "#efefef",
        "muted": "#9c9c9c",
        "grid": "#333333",
        "band": "#2b2b2b",
        "same": "#338ced",
        "different": "#e76624",
    },
}
CONDITION_NAMES = {
    "clean": "Clean audiobook",
    "opus24": "Voice chat, 24 kbit/s",
    "opus12": "Voice chat, 12 kbit/s",
    "noise15": "24 kbit/s + some noise",
    "noise5": "12 kbit/s + loud noise",
}


class Canvas:
    def __init__(self, height: int, theme: dict[str, str], title: str):
        self.theme = theme
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" '
            f'width="{WIDTH}" height="{height}" role="img" font-family="{FONT}">',
            f"<title>{escape(title)}</title>",
            f'<rect width="{WIDTH}" height="{height}" rx="8" fill="{theme["surface"]}"/>',
        ]

    def text(self, x, y, text, size=13, color="ink", anchor="start", weight=400):
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" fill="{self.theme[color]}">{escape(text)}</text>'
        )

    def line(self, x1, y1, x2, y2, color, width=1.0, extra=""):
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{self.theme[color]}" stroke-width="{width}" {extra}/>'
        )

    def rect(self, x, y, width, height, color, radius=0.0):
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" '
            f'rx="{radius}" fill="{self.theme[color]}"/>'
        )

    def dot(self, x, y, color):
        self.parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{self.theme[color]}" '
            f'stroke="{self.theme["surface"]}" stroke-width="2"/>'
        )

    def key(self, x, y, color, label):
        self.dot(x, y - 4, color)
        self.text(x + 11, y, label, 12, "muted")

    def svg(self) -> str:
        return "\n".join([*self.parts, "</svg>"]) + "\n"


def scores_chart(results: dict, theme: dict[str, str]) -> str:
    """Where scores fall, per condition and speech length, against the limits."""
    left, right, low, high = 210, WIDTH - 24, -0.2, 1.0
    row, panel_gap = 24, 58
    rows = results["test_by_condition"]
    lengths = sorted({r["seconds"] for r in rows})
    panel = row * len(CONDITION_NAMES)
    height = 98 + len(lengths) * (panel + panel_gap) + 14
    title = "More speech separates the two kinds of pairs"
    canvas = Canvas(height, theme, title)

    def x(score: float) -> float:
        return left + (score - low) / (high - low) * (right - left)

    canvas.text(24, 32, title, 17, weight=600)
    canvas.text(
        24,
        52,
        "Similarity score of two recordings, same-sex pairs. Dot: median. "
        "Line: middle 90% of pairs.",
        12,
        "muted",
    )
    canvas.key(30, 76, "different", "Two different people")
    canvas.key(190, 76, "same", "Same person, two recordings")
    canvas.rect(380, 66, 14, 12, "band")
    canvas.text(400, 76, "Unclear zone", 12, "muted")
    top = 98
    for seconds in lengths:
        limits = results["limits"][str(seconds)]
        canvas.text(24, top + 14, f"{seconds} s of speech each", 13, weight=600)
        area = top + 24
        start, end = x(limits["different_below"]), x(limits["same_from"])
        canvas.rect(start, area, max(end - start, 2), panel, "band")
        for tick in (-0.2, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0):
            canvas.line(x(tick), area, x(tick), area + panel, "grid")
            canvas.text(
                x(tick), area + panel + 15, f"{tick:.1f}", 11, "muted", "middle"
            )
        by_name = {r["condition"]: r for r in rows if r["seconds"] == seconds}
        for i, (name, label) in enumerate(CONDITION_NAMES.items()):
            y = area + row * i + row / 2
            canvas.text(left - 14, y + 4, label, 12, "muted", "end")
            for kind, shift in (("different", -4), ("same", 4)):
                p5, _, median, _, p95 = by_name[name]["scores"][kind]
                canvas.line(
                    x(p5),
                    y + shift,
                    x(p95),
                    y + shift,
                    kind,
                    2,
                    'stroke-linecap="round"',
                )
                canvas.dot(x(median), y + shift, kind)
        top += panel + panel_gap
    return canvas.svg()


def errors_chart(results: dict, theme: dict[str, str]) -> str:
    """What the recommended limits answer, by speech length."""
    groups = (
        ("Two different people", "different", (("said_same", "Wrong “same”"),)),
        ("Same person", "same", (("said_different", "Wrong “different”"),)),
    )
    left, bar_right = 210, WIDTH - 170
    lengths = sorted(results["test"], key=int)
    title = "How often the answer is wrong or unclear"
    canvas = Canvas(96 + 2 * (30 + 58 * len(lengths)) + 12, theme, title)
    canvas.text(24, 32, title, 17, weight=600)
    canvas.text(
        24,
        52,
        "Share of same-sex pairs, voice-chat quality, speakers never used to set the "
        "limits. Thin line: 95% interval.",
        12,
        "muted",
    )
    top = 78
    biggest = max(
        results["test"][s]["same_sex"][f"{truth}_{answer}"]["ci95"][1]
        for s in lengths
        for truth in ("same", "different")
        for answer in (
            "said_unclear",
            "said_same" if truth == "different" else "said_different",
        )
    )

    def width(share: float) -> float:
        return share / biggest * (bar_right - left)

    for heading, truth, wrong in groups:
        canvas.text(24, top + 14, heading, 13, weight=600)
        top += 30
        for seconds in lengths:
            values = results["test"][seconds]["same_sex"]
            canvas.text(24, top + 26, f"{seconds} s each", 12, "ink")
            answers = (
                (wrong[0][0], wrong[0][1], truth),
                ("said_unclear", "Unclear", "muted"),
            )
            for i, (answer, label, color) in enumerate(answers):
                y = top + 6 + i * 22
                value = values[f"{truth}_{answer}"]
                canvas.text(left - 10, y + 11, label, 12, "muted", "end")
                canvas.rect(left, y, max(width(value["value"]), 1), 14, color, 3)
                a, b = (left + width(edge) for edge in value["ci95"])
                canvas.line(a, y + 7, b, y + 7, "ink")
                canvas.text(max(b, left) + 8, y + 11, f"{value['value']:.1%}", 12)
            top += 58
    return canvas.svg()


def write_all(results: dict, folder: Path) -> None:
    drawings: dict[str, Callable] = {"scores": scores_chart, "errors": errors_chart}
    for name, draw in drawings.items():
        for mode, theme in THEMES.items():
            path = folder / f"{name}-{mode}.svg"
            path.write_text(draw(results, theme), encoding="utf-8")

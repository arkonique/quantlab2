"""Render manual figures from verified, retained strategy-testing runs.

Run build_examples.py first. Requires Pillow and NumPy; reads the isolated
example store in read-only mode and never calls a data provider or native core.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONT_HOME = Path("C:/Windows/Fonts")
BG = "#f7f5f0"
INK = "#202938"
MUTED = "#536071"
GRID = "#dbe0e5"
ORANGE = "#cf5b16"
TEAL = "#087c83"
PURPLE = "#7560a4"
WHITE = "#ffffff"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Evidence:
    def __init__(self, home):
        self.home = home
        self.evidence = read_json(home / "execution-evidence.json")
        self.provenance = read_json(Path(__file__).with_name("data_provenance.json"))
        self.db = sqlite3.connect((home / "runner/registry.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
        self.workflows = []
        self.graphs = []
        for item in self.evidence["examples"]:
            assert item["status"] == "completed" and item["reproduction_matches"]
            export = read_json(Path(__file__).with_name(item["file"]))
            assert sha(export["graph"]) == export["graph_hash"] == item["graph_hash"]
            row = self.db.execute("SELECT receipt FROM workflows WHERE id=?", (item["workflow_id"],)).fetchone()
            workflow = json.loads(row[0])
            assert workflow["status"] == "completed"
            assert sha({k: v for k, v in workflow.items() if k != "receipt_hash"}) == workflow["receipt_hash"]
            self.graphs.append(export["graph"])
            self.workflows.append(workflow)

    def result(self, example, step_id):
        step = next(step for step in self.workflows[example]["steps"] if step["step_id"] == step_id)
        assert step["status"] == "completed"
        blob_hash = step["output"]["blob_hash"]
        payload = (self.home / "runner/blobs" / (blob_hash + ".json")).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == blob_hash
        return json.loads(payload)


def font(size, *, bold=False, serif=False):
    name = "georgia.ttf" if serif else "segoeuib.ttf" if bold else "segoeui.ttf"
    return ImageFont.truetype(str(FONT_HOME / name), size)


def text(draw, xy, value, size=25, fill=INK, bold=False, serif=False, anchor=None):
    draw.text(xy, value, font=font(size, bold=bold, serif=serif), fill=fill, anchor=anchor)


def dashed(draw, points, fill=MUTED, width=2, dash=9):
    (x0, y0), (x1, y1) = points
    distance = ((x1-x0)**2 + (y1-y0)**2)**.5
    for begin in np.arange(0, distance, dash*2):
        end = min(distance, begin+dash)
        draw.line([(x0+(x1-x0)*begin/distance, y0+(y1-y0)*begin/distance),
                   (x0+(x1-x0)*end/distance, y0+(y1-y0)*end/distance)], fill=fill, width=width)


def arrow(draw, points, color=MUTED, width=4):
    draw.line(points, fill=color, width=width, joint="curve")
    x, y = points[-1]
    px, py = points[-2]
    length = ((x-px)**2 + (y-py)**2)**.5
    ux, uy = (x-px)/length, (y-py)/length
    draw.polygon([(x, y), (x-14*ux+7*uy, y-14*uy-7*ux), (x-14*ux-7*uy, y-14*uy+7*ux)], fill=color)


def box(draw, bounds, title, lines, accent=ORANGE):
    x0, y0, x1, y1 = bounds
    draw.rounded_rectangle(bounds, radius=16, fill=WHITE, outline=GRID, width=2)
    draw.line([(x0+16, y0+2), (x1-16, y0+2)], fill=accent, width=6)
    text(draw, (x0+20, y0+19), title, 28, bold=True)
    for index, line in enumerate(lines):
        text(draw, (x0+20, y0+59+index*35), line, 28, fill=MUTED)


def workflow_figure(evidence, output):
    comparison = evidence.result(0, "comparison")
    permutation = evidence.result(0, "permutation")
    family = evidence.result(0, "family")
    bootstrap = evidence.result(0, "bootstrap_stationary")
    gate = evidence.result(0, "evidence_gate")
    assert gate["last_value"] is False
    expected_edges = {
        ("qqq", "comparison"), ("shy", "comparison"), ("qqq", "permutation"), ("shy", "permutation"),
        ("comparison", "family"), ("permutation", "family"), ("family", "corrected_gate"),
        ("excess", "bootstrap_stationary"), ("bootstrap_stationary", "interval_gate"),
        ("corrected_gate", "evidence_gate"), ("interval_gate", "evidence_gate"),
    }
    actual_edges = {(edge["from"]["node"], edge["to"]["node"]) for edge in evidence.graphs[0]["edges"]}
    assert expected_edges <= actual_edges
    image = Image.new("RGB", (1800, 1080), BG)
    draw = ImageDraw.Draw(image)
    text(draw, (60, 40), "Mean-return evidence", 50, serif=True)
    text(draw, (62, 108), "WORKFLOW SCHEMATIC  ·  selected paths from the saved 19-node graph; not an app screenshot", 28, fill=MUTED)
    text(draw, (62, 150), "QQQ vs SHY  ·  2024-01-02–2024-12-31  ·  252 paired sessions  ·  1,999 draws  ·  seed 42", 28)
    for x, heading in [(60, "DATED INPUTS"), (440, "NATIVE TESTS"), (850, "VISIBLE FAMILY"), (1210, "FOLLOW-UP QUESTIONS")]:
        text(draw, (x, 218), heading, 28, bold=True, fill=MUTED)
    # These wires are checked against the actual exported graph above.
    arrow(draw, [(320, 320), (375, 320), (375, 330), (440, 330)], TEAL)
    arrow(draw, [(320, 510), (350, 510), (350, 360), (440, 360)], TEAL)
    arrow(draw, [(320, 345), (395, 345), (395, 500), (440, 500)], TEAL)
    arrow(draw, [(320, 535), (440, 535)], TEAL)
    arrow(draw, [(740, 330), (790, 330), (790, 420), (850, 420)], PURPLE)
    arrow(draw, [(740, 520), (810, 520), (810, 455), (850, 455)], PURPLE)
    arrow(draw, [(1140, 430), (1210, 430)], PURPLE)
    arrow(draw, [(320, 770), (440, 770)], TEAL)
    arrow(draw, [(830, 770), (1030, 770)], PURPLE)
    arrow(draw, [(1500, 430), (1570, 430), (1570, 660), (1600, 660)], ORANGE)
    arrow(draw, [(1430, 770), (1530, 770), (1530, 725), (1600, 725)], ORANGE)
    box(draw, (60, 270, 320, 400), "QQQ returns", ["Daily adj. return", "Paired dates"], TEAL)
    box(draw, (60, 460, 320, 590), "SHY returns", ["Daily adj. return", "Paired benchmark"], TEAL)
    box(draw, (440, 270, 740, 400), "Paired comparison", ["Stationary; L = 10", f"Approx. p = {comparison['p_value']:.4f}"], PURPLE)
    box(draw, (440, 460, 740, 590), "Paired permutation", ["Sign-flip null", f"MC p = {permutation['p_value']:.4f}"], PURPLE)
    adjusted = family["adjusted_p_values"]
    box(draw, (850, 350, 1140, 525), "Holm correction", ["Two supplied tests", f"{adjusted[0]:.3f} / {adjusted[1]:.3f}", "Incomplete family"], PURPLE)
    box(draw, (1210, 350, 1500, 525), "Scalar p gate", [f"{adjusted[0]:.3f} <= 0.05?", "FALSE", "Threshold not met"], ORANGE)
    box(draw, (60, 710, 320, 885), "QQQ − SHY", ["Excess returns", f"Mean: {100*bootstrap['estimate']:.5f}%", "per session"], TEAL)
    box(draw, (440, 710, 830, 885), "Stationary mean bootstrap", ["L = 10; 95% mean interval", f"[{100*bootstrap['ci_lower']:.5f}%, {100*bootstrap['ci_upper']:.5f}%]", "Daily-mean percentiles"], PURPLE)
    box(draw, (1030, 710, 1430, 885), "Scalar: lower mean bound", [f"{100*bootstrap['ci_lower']:.5f}% > 0?", "FALSE", "Interval includes zero"], ORANGE)
    box(draw, (1600, 605, 1750, 770), "AND", ["FALSE"], ORANGE)
    text(draw, (62, 909), "Completed successfully. FALSE means the two evidence criteria were not met.", 30, bold=True)
    text(draw, (62, 963), "Retrospective; costs unknown. Holm covers these two tests, not omitted trials or prior selection.", 28, fill=MUTED)
    text(draw, (62, 1007), "Source: retained Tiingo adjClose. Native C++ transforms and resampling; outputs verified and replayed.", 28, fill=MUTED)
    image.save(output)


def axes(draw, bounds, xlim, ylim, xticks, yticks, xlabel, ylabel):
    x0, y0, x1, y1 = bounds
    def point(x, y):
        return (x0+(x-xlim[0])/(xlim[1]-xlim[0])*(x1-x0), y1-(y-ylim[0])/(ylim[1]-ylim[0])*(y1-y0))
    for value, label in yticks:
        y = point(xlim[0], value)[1]
        draw.line([(x0, y), (x1, y)], fill=GRID, width=1)
        text(draw, (x0-16, y), label, 28, fill=MUTED, anchor="rm")
    for value, label in xticks:
        x = point(value, ylim[0])[0]
        text(draw, (x, y1+19), label, 28, fill=MUTED, anchor="mt")
    draw.line([(x0, y0), (x0, y1), (x1, y1)], fill=MUTED, width=2)
    text(draw, ((x0+x1)/2, y1+62), xlabel, 28, anchor="mt")
    text(draw, (x0, y0-41), ylabel, 28, fill=MUTED)
    return point


def distributions_figure(evidence, output):
    bootstrap = evidence.result(0, "bootstrap_stationary")
    qqq, shy = (evidence.result(1, name+"_paths") for name in ("qqq", "shy"))
    draws = np.asarray(bootstrap["replicates"]["values"])*100
    assert len(draws) == bootstrap["n_resamples"]
    for result in (qqq, shy):
        assert len(result["terminal_wealths"]["values"]) == result["n_paths"]
        breached = sum(row["drawdown_breached"] for row in result["sample_rows"]["rows"])
        assert breached / result["n_paths"] == result["drawdown_probability"]
    image = Image.new("RGB", (1800, 1100), BG)
    draw = ImageDraw.Draw(image)
    text(draw, (60, 38), "Inspect the distributions, then ask the next question", 47, serif=True)
    text(draw, (62, 105), "Retained native outputs  ·  Tiingo adjusted-return proxies  ·  stationary blocks, L = 10  ·  seed 42", 28, fill=MUTED)
    text(draw, (60, 164), "A  ·  Bootstrap of the excess mean", 31, bold=True)
    text(draw, (60, 211), "2024: 252 sessions; 1,999 resampled means", 28, fill=MUTED)
    counts, edges = np.histogram(draws, bins=36, range=(-.15, .30))
    assert sum(counts) == len(draws)
    ymax = int(np.ceil(max(counts)/50)*50)
    p = axes(draw, (120, 305, 810, 580), (-.15, .30), (0, ymax),
             [(v, f"{v:.2f}") for v in (-.15, 0, .15, .30)],
             [(v, str(v)) for v in range(0, ymax+1, 50)],
             "QQQ − SHY mean return (% per session)", "Bootstrap draws (count)")
    for low, high, count in zip(edges[:-1], edges[1:], counts):
        left, top = p(low, count)
        right, bottom = p(high, 0)
        draw.rectangle((left+1, top, right-1, bottom), fill="#d1e5e3")
    for value, color in [(0, MUTED), (bootstrap["estimate"]*100, ORANGE), (bootstrap["ci_lower"]*100, TEAL), (bootstrap["ci_upper"]*100, TEAL)]:
        x = p(value, 0)[0]
        dashed(draw, [(x, 305), (x, 580)], color, 3)
    text(draw, (100, 697), f"Observed mean {100*bootstrap['estimate']:.5f}%", 28, bold=True, fill=ORANGE)
    text(draw, (100, 740), f"95% mean interval [{100*bootstrap['ci_lower']:.5f}%, {100*bootstrap['ci_upper']:.5f}%]", 28, fill=TEAL)
    text(draw, (950, 164), "B  ·  Terminal-wealth distributions", 31, bold=True)
    text(draw, (950, 211), "2022–2024: 753 returns; 1,999 × 252-session paths", 28, fill=MUTED)
    p2 = axes(draw, (1020, 305, 1720, 580), (.25, 2.25), (0, 1),
              [(v, f"{v:.2f}×") for v in (.25, .75, 1.25, 1.75, 2.25)],
              [(v, f"{v:.0%}") for v in (0, .25, .5, .75, 1)],
              "Terminal wealth / initial wealth", "Share of paths at or below wealth")
    for result, color in ((qqq, ORANGE), (shy, TEAL)):
        values = np.sort(np.asarray(result["terminal_wealths"]["values"]))
        points = [p2(values[0], 0)]
        for index, value in enumerate(values):
            points.extend([p2(value, index/len(values)), p2(value, (index+1)/len(values))])
        draw.line(points, fill=color, width=4)
    dashed(draw, [p2(1, 0), p2(1, 1)], MUTED, 2)
    text(draw, (1000, 697), f"QQQ median {qqq['estimate']:.5f}×", 28, bold=True, fill=ORANGE)
    text(draw, (1390, 697), f"SHY median {shy['estimate']:.5f}×", 28, bold=True, fill=TEAL)
    text(draw, (1000, 740), "Empirical scenarios; no CI on the population mean.", 28, fill=MUTED)
    draw.line([(60, 798), (1740, 798)], fill=GRID, width=2)
    text(draw, (60, 821), "C  ·  20% drawdown risk: QQQ > SHY AND QQQ > 10% is TRUE", 32, bold=True)
    bar_left, bar_right = 220, 1260
    for result, symbol, color, y in ((qqq, "QQQ", ORANGE, 886), (shy, "SHY", TEAL, 954)):
        probability = result["drawdown_probability"]
        count = sum(row["drawdown_breached"] for row in result["sample_rows"]["rows"])
        text(draw, (60, y+18), symbol, 27, bold=True, fill=color, anchor="lm")
        draw.rounded_rectangle((bar_left, y, bar_right, y+36), radius=8, fill="#e3e6e7")
        if probability:
            draw.rounded_rectangle((bar_left, y, bar_left+(bar_right-bar_left)*probability, y+36), radius=8, fill=color)
        text(draw, (1300, y+18), f"{count:,} / {result['n_paths']:,}  =  {probability:.2%}", 28, bold=True, fill=color, anchor="lm")
    text(draw, (60, 1025), "Source: Tiingo adjClose; return windows above. Initial wealth = 1. Costs and point-in-time corrections unknown.", 28, fill=MUTED)
    text(draw, (60, 1063), "Conditional historical resampling, not forecasts. Zero observed SHY events does not establish zero risk.", 28, fill=MUTED)
    image.save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=ROOT / "build/strategy-testing-examples")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/manuals/images")
    args = parser.parse_args()
    evidence = Evidence(args.home)
    args.output.mkdir(parents=True, exist_ok=True)
    workflow_figure(evidence, args.output / "strategy-testing-canvas.png")
    distributions_figure(evidence, args.output / "strategy-testing-distributions.png")
    for name in ("strategy-testing-canvas.png", "strategy-testing-distributions.png"):
        target = args.output / name
        with Image.open(target) as image:
            print(f"{target.relative_to(ROOT)}: {image.width}x{image.height}, sha256={hashlib.sha256(target.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()

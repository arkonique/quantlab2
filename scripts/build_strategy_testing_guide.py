"""Build the strategy-testing addendum without changing existing manuals."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import build_manual_pdfs as manual

SOURCE = ROOT / "docs/STRATEGY_TESTING.md"
IMAGES = ROOT / "docs/manuals/images"
FIGURES = (
    ("strategy-testing-canvas.png", "Schematic of the actual retained-price example graph, including its False evidence gate. This is a workflow diagram, not a browser screenshot."),
    ("strategy-testing-distributions.png", "Actual retained-price example: resampled mean excess returns and conditional path outcomes."),
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/manuals/pdf/STRATEGY_TESTING_GUIDE.pdf")
    parser.add_argument("--proof", type=Path, default=ROOT / "build/strategy-testing-guide-validation.json")
    parser.add_argument("--date", default=date.today().isoformat())
    args = parser.parse_args(argv)
    date.fromisoformat(args.date)
    output = args.output.resolve()
    preserved = {path.name: sha(path) for path in (ROOT / "docs/manuals/pdf").glob("*.pdf")
                 if path.resolve() != output}
    if output.name in preserved:
        raise ValueError("The addendum must not replace another manual")
    for filename, _ in FIGURES:
        if not (IMAGES / filename).is_file():
            raise ValueError("Generate the actual example workflow diagram and result distributions before building the guide")
    manual.fonts()
    sheet = manual.styles()
    for style in sheet.values():
        style.allowWidows = 0
        style.allowOrphans = 0
    story = [manual.NextPageTemplate("manual"), manual.Spacer(1, 1), manual.PageBreak(),
             manual.Paragraph("Strategy Testing and Robustness", sheet["h1"]), manual.SectionRule(), manual.Spacer(1, 8)]
    body, references = SOURCE.read_text(encoding="utf-8").split("\n## 8. Method references\n", 1)
    story += manual.markdown_story(body, SOURCE, sheet, IMAGES)
    for index, (filename, caption) in enumerate(FIGURES, 1):
        story += [manual.PageBreak(), manual.heading("Worked example: " + ("canvas" if index == 1 else "distributions"),
                  2, "strategy-figure-" + str(index), sheet["h2"]), manual.SectionRule(), manual.Spacer(1, 8)]
        story += manual.screenshot(IMAGES / filename, caption, sheet)
    story += manual.markdown_story("## 8. Method references\n" + references, SOURCE, sheet, IMAGES)
    output.parent.mkdir(parents=True, exist_ok=True)
    document = manual.ManualDocument(output, "Strategy Testing Guide", args.date,
                                    subtitle="Strategy Testing Guide", metadata_line=args.date)
    document.multiBuild(story)
    pages = manual.PdfReader(output).pages
    extracted = "\n".join(page.extract_text() or "" for page in pages)
    required = ("Moving Block Bootstrap", "Stationary Bootstrap", "Scalar Comparison", "first-passage",
                "Simulation", "Reproduce and retain")
    # The source may use lower-case simulation in prose.
    if any(term.lower() not in extracted.lower() for term in required) or "\ufffd" in extracted:
        raise ValueError("The guide has missing sections or replacement glyphs")
    for filename, expected in preserved.items():
        if sha(ROOT / "docs/manuals/pdf" / filename) != expected:
            raise RuntimeError("An existing manual changed during the addendum build")
    proof = {"schema": "quantlab2.strategy-testing-guide-validation.v1", "build_date": args.date,
             "status": "structure_checked_visual_review_pending", "pages": len(pages),
             "output": {"path": output.relative_to(ROOT).as_posix(), "sha256": sha(output)},
             "source_sha256": sha(SOURCE), "generator_sha256": sha(Path(__file__)),
             "images": {name: sha(IMAGES / name) for name, _ in FIGURES},
             "preserved_existing_manual_sha256": preserved, "visual_review": "pending"}
    args.proof.parent.mkdir(parents=True, exist_ok=True)
    args.proof.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pages": len(pages), "output": proof["output"], "existing_manuals_preserved": len(preserved)}))


if __name__ == "__main__":
    main()

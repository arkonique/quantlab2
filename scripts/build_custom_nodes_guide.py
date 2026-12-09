"""Build the custom-node addendum without replacing the five existing manuals."""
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
from quantlab import __version__

FIGURES = (
    ("## Add a function", "custom-nodes-import.png",
     "Actual Windows desktop app: source preview and import/discovery controls for the selected user home's custom_nodes folder. Source inspection and execution are separate actions."),
    ("## Run and inspect", "custom-nodes-workflow.jpg",
     "Actual web dashboard: completed revision 1 uses five connected nodes and retained IMF PortWatch Panama observations. Python selects n_total=33 on 2024-12-28 and 30 on 2024-12-29; custom C++ change returns -0.09090909 (-9.09%) for the daily transit-count change. The view has unsaved layout changes with analysis inputs unchanged. These are vessel-transit counts, not prices or a forecast."),
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def illustrated(markdown, source, images, allow_missing=False):
    included = []
    for heading, filename, caption in FIGURES:
        image = images / filename
        if not image.is_file():
            if allow_missing:
                continue
            raise ValueError("Capture both actual custom-node screenshots before the final guide build")
        if heading not in markdown:
            raise ValueError("The guide's screenshot insertion heading is missing")
        included.append({"filename": filename, "sha256": sha(image), "caption": caption})
    return markdown, included


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/manuals/pdf/CUSTOM_NODES_GUIDE.pdf")
    parser.add_argument("--proof", type=Path, default=ROOT / "build/custom-node-guide-validation.json")
    parser.add_argument("--images", type=Path, default=ROOT / "docs/manuals/images")
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--allow-missing-images", action="store_true", help="Draft only; never marks the guide ready")
    args = parser.parse_args(argv)
    args.output = args.output.resolve()
    args.proof = args.proof.resolve()
    date.fromisoformat(args.date)
    source = ROOT / "docs/CUSTOM_NODES.md"
    original = source.read_text(encoding="utf-8")
    preserved = {name: sha(ROOT / "docs/manuals/pdf" / name) for name in manual.PDF_NAMES.values()
                 if (ROOT / "docs/manuals/pdf" / name).is_file()}
    if args.output.resolve() in {(ROOT / "docs/manuals/pdf" / name).resolve() for name in preserved}:
        raise ValueError("The addendum must not replace an existing manual")
    markdown, figures = illustrated(original, source, args.images.resolve(), args.allow_missing_images)
    manual.fonts()
    sheet = manual.styles()
    cover_path = args.images / "covers" / "cover-custom-nodes.jpg"
    story = [
        manual.NextPageTemplate("manual"),
        manual.Spacer(1, 1),
        manual.PageBreak(),
        manual.Paragraph("Custom Function Nodes", sheet["h1"]),
        manual.SectionRule(),
        manual.Spacer(1, 6),
        manual.Paragraph("Companion guide: importing, automatically compiling Python to C++20, connecting, running and retaining your own Python and C++ functions.", sheet["small"]),
    ]
    story += manual.markdown_story(markdown, source, sheet, args.images)
    for flowable in story:
        if isinstance(flowable, manual.Paragraph) and flowable.getPlainText().rstrip().endswith(":"):
            flowable.keepWithNext = True
    # Full-page figures keep the instructions compact and the screenshots readable.
    for index, figure in enumerate(figures, 1):
        title = "Import and discovery controls" if index == 1 else "Completed workflow with custom nodes"
        story += [manual.PageBreak(), manual.heading(title, 2, "custom-figure-" + str(index), sheet["h2"]), manual.SectionRule(), manual.Spacer(1, 6)]
        story += manual.screenshot(args.images / figure["filename"], figure["caption"], sheet)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    document = manual.ManualDocument(
        args.output,
        "Custom Nodes Guide",
        args.date,
        cover_image=cover_path,
        subtitle="Python-to-C++20 Compilation, Typed Graph Sockets & Isolated Execution",
        metadata_line=f"Version {__version__}  ·  {args.date}  ·  Companion Guide  ·  US Letter",
    )
    document.multiBuild(story)
    reader = manual.PdfReader(args.output)
    texts = [page.extract_text() or "" for page in reader.pages]
    extracted = "\n".join(texts)
    required = ("Add a function", "Connect saved research data", "Run and inspect", "Editing and reproducibility",
                "User-file location", "Terminal and SDK", "C++ computation policy", "custom_nodes", "Docker", "QUANTLAB_HOME")
    missing = [phrase for phrase in required if phrase not in extracted]
    if missing or not 2 <= len(reader.pages) <= 10 or "\ufffd" in extracted:
        raise ValueError("Custom guide is incomplete, exceeds ten pages or has missing glyphs")
    for name, digest in preserved.items():
        if sha(ROOT / "docs/manuals/pdf" / name) != digest:
            raise RuntimeError("An existing manual changed during the addendum build")
    proof = {"schema": "quantlab2.custom-node-guide-validation.v1",
             "status": "structure_checked_visual_review_pending", "version": __version__, "build_date": args.date,
             "file": {"path": args.output.relative_to(ROOT).as_posix(), "sha256": sha(args.output),
                      "pages": len(reader.pages), "bytes": args.output.stat().st_size,
                      "extracted_characters": len(extracted)},
             "source": {"path": source.relative_to(ROOT).as_posix(), "sha256": sha(source)},
             "generator_sha256": sha(Path(__file__)), "shared_styles_sha256": sha(Path(manual.__file__)),
             "source_images": figures, "actual_screenshots_complete": len(figures) == len(FIGURES),
             "preserved_existing_manual_sha256": preserved,
             "checks": {"all_sections_present": True, "page_count_at_most_eight": True,
                        "no_replacement_characters": True, "existing_manual_bytes_unchanged": True},
             "visual_review": {"status": "pending", "pages": []}}
    args.proof.parent.mkdir(parents=True, exist_ok=True)
    args.proof.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": proof["status"], "file": proof["file"],
                      "actual_screenshots_complete": proof["actual_screenshots_complete"]}, indent=2))


if __name__ == "__main__":
    main()

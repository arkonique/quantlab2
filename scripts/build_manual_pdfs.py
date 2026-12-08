"""Build the five illustrated manuals; PDF libraries are build-time dependencies."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import html
import json
from pathlib import Path
import re
import sys
import tempfile
import textwrap

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, Image, KeepTogether,
                               LongTable, PageBreak, PageTemplate, Paragraph,
                               Preformatted, Spacer, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab import __version__
from quantlab.service import Service

ORANGE = colors.HexColor("#ED6500")
INK = colors.HexColor("#151515")
MUTED = colors.HexColor("#606060")
PALE = colors.HexColor("#F6F3EE")
PAGE_W, PAGE_H = landscape(A4)
WIDTH = PAGE_W - 88
PDF_NAMES = {"USER_MANUAL.md": "USER_MANUAL.pdf", "RESEARCH_MANUAL.md": "RESEARCH_MANUAL.pdf",
             "REFERENCE_MANUAL.md": "REFERENCE_MANUAL.pdf", "LIMITATIONS.md": "LIMITATIONS.pdf",
             "TUTORIAL_WORKBOOK.md": "TUTORIAL_WORKBOOK.pdf"}


def fonts():
    folder = Path("C:/Windows/Fonts")
    for name, filename in (("Body", "segoeui.ttf"), ("Body-Bold", "segoeuib.ttf"),
                           ("Body-Italic", "segoeuii.ttf"), ("Display", "georgia.ttf"),
                           ("Display-Bold", "georgiab.ttf"), ("Mono", "consola.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(folder / filename)))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic", boldItalic="Body-Bold")
    pdfmetrics.registerFontFamily("Display", normal="Display", bold="Display-Bold", italic="Display", boldItalic="Display-Bold")


def plain(value):
    return str(value).translate(str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-",
                                              "\u2013": "-", "\u2014": "-", "\u2212": "-",
                                              "\u00a0": " ", "\u2192": "->", "\u2190": "<-", "\u2194": "<->"}))


def inline(text, source):
    result = html.escape(plain(text))

    def link(match):
        label, target = match.groups()
        target = html.unescape(target)
        if not re.match(r"https?://", target):
            path = (source.parent / target.split("#", 1)[0]).resolve()
            if path.name in PDF_NAMES:
                target = PDF_NAMES[path.name]
            elif path.is_relative_to(ROOT):
                target = "https://github.com/arkonique/quantlab2/blob/main/" + path.relative_to(ROOT).as_posix()
            else:
                return label
        return '<link href="' + html.escape(target, quote=True) + '" color="#A64600">' + label + '</link>'

    result = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, result)
    result = re.sub(r"`([^`]+)`", r'<font name="Mono" size="8.8">\1</font>', result)
    result = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", result)
    result = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", result)
    return result


def styles():
    return {
        "body": ParagraphStyle("Body", fontName="Body", fontSize=10.2, leading=14.5,
                               textColor=INK, spaceAfter=7, splitLongWords=True),
        "small": ParagraphStyle("Small", fontName="Body", fontSize=8.6, leading=11.5,
                                textColor=MUTED, spaceAfter=7),
        "h1": ParagraphStyle("H1", fontName="Display-Bold", fontSize=24, leading=29,
                             textColor=INK, spaceBefore=14, spaceAfter=13, keepWithNext=True),
        "h2": ParagraphStyle("H2", fontName="Display-Bold", fontSize=17, leading=22,
                             textColor=INK, spaceBefore=15, spaceAfter=9, keepWithNext=True),
        "h3": ParagraphStyle("H3", fontName="Display-Bold", fontSize=12.7, leading=17,
                             textColor=INK, spaceBefore=11, spaceAfter=7, keepWithNext=True),
        "code": ParagraphStyle("Code", fontName="Mono", fontSize=8, leading=10.6,
                               textColor=INK, spaceBefore=5, spaceAfter=10),
        "cell": ParagraphStyle("Cell", fontName="Body", fontSize=8.4, leading=11.5, textColor=INK),
        "cellhead": ParagraphStyle("CellHead", fontName="Body-Bold", fontSize=8.5, leading=11.5, textColor=INK),
        "caption": ParagraphStyle("Caption", fontName="Body", fontSize=8.3, leading=11,
                                  textColor=MUTED, alignment=TA_CENTER, spaceAfter=12),
        "cover": ParagraphStyle("Cover", fontName="Display-Bold", fontSize=34, leading=42, textColor=INK, spaceAfter=16),
    }


class CodeBlock(Preformatted):
    def wrap(self, available_width, available_height):
        _, height = super().wrap(available_width - 18, available_height)
        self.width = available_width - 10
        return self.width, height

    def draw(self):
        self.canv.saveState()
        self.canv.setFillColor(PALE)
        self.canv.rect(-7, -3, self.width + 7, self.height + 6, fill=1, stroke=0)
        self.canv.setStrokeColor(ORANGE)
        self.canv.setLineWidth(2.4)
        self.canv.line(-7, -3, -7, self.height + 3)
        self.canv.restoreState()
        super().draw()


class Workflow(Flowable):
    def __init__(self):
        super().__init__()
        self.width, self.height = WIDTH, 96

    def draw(self):
        labels = [("Source", "Record origin"), ("Clock", "Know it first"), ("Hypothesis", "Fix the rule"),
                  ("Validate", "Hold out / replay"), ("Paper", "Review outcomes")]
        width, gap = (self.width - 4 * 15) / 5, 15
        canvas = self.canv
        for index, (title, subtitle) in enumerate(labels):
            x = index * (width + gap)
            canvas.setFillColor(PALE)
            canvas.setStrokeColor(INK)
            canvas.setLineWidth(1.1)
            canvas.roundRect(x, 16, width, 64, 9, fill=1, stroke=1)
            canvas.setStrokeColor(ORANGE)
            canvas.setLineWidth(3)
            canvas.line(x + 11, 17, x + width - 11, 17)
            canvas.setFillColor(INK)
            canvas.setFont("Display-Bold", 12)
            canvas.drawCentredString(x + width / 2, 55, title)
            canvas.setFont("Body", 8.4)
            canvas.drawCentredString(x + width / 2, 35, subtitle)
            if index < 4:
                canvas.setLineWidth(1)
                canvas.line(x + width + 3, 48, x + width + 12, 48)
                canvas.line(x + width + 9, 51, x + width + 12, 48)
                canvas.line(x + width + 9, 45, x + width + 12, 48)


class PortChart(Flowable):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows
        self.width, self.height = WIDTH, 185

    def draw(self):
        canvas = self.canv
        left, bottom, chart_w, chart_h = 45, 34, self.width - 65, 132
        maximum = max([row["value"] for row in self.rows] + [1])
        canvas.setFont("Body", 8.5)
        for index in range(5):
            y = bottom + chart_h * index / 4
            canvas.setStrokeColor(colors.HexColor("#DDDDDD"))
            canvas.line(left, y, left + chart_w, y)
            canvas.setFillColor(MUTED)
            canvas.drawRightString(left - 8, y - 3, str(round(maximum * index / 4, 1)))
        step = chart_w / len(self.rows)
        for index, row in enumerate(self.rows):
            x = left + step * index
            height = chart_h * row["value"] / maximum
            canvas.setFillColor(ORANGE)
            canvas.rect(x + step * .24, bottom, step * .52, height, fill=1, stroke=0)
            canvas.setFillColor(INK)
            canvas.drawCentredString(x + step / 2, bottom + height + 5, str(row["value"]))
            canvas.drawCentredString(x + step / 2, bottom - 17, row["date"][5:])
        canvas.setFillColor(MUTED)
        canvas.setFont("Body", 8)
        canvas.drawString(left, 4, "Observed UTC date; source release time remains unknown")


class ManualDocument(BaseDocTemplate):
    def __init__(self, path, title, build_date):
        self.label, self.build_date = title, build_date
        super().__init__(str(path), pagesize=(PAGE_W, PAGE_H), leftMargin=44, rightMargin=44,
                         topMargin=49, bottomMargin=39, title="QuantLab2 - " + title, author="QuantLab2")
        frame = Frame(44, 39, WIDTH, PAGE_H - 88, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id="manual", frames=[frame], onPage=self.page_frame)])

    def page_frame(self, canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(ORANGE)
        canvas.setLineWidth(2.7)
        canvas.line(44, PAGE_H - 29, PAGE_W - 44, PAGE_H - 29)
        canvas.setFillColor(INK)
        canvas.setFont("Body-Bold", 8)
        canvas.drawString(44, PAGE_H - 21, "QUANTLAB2")
        canvas.setFillColor(MUTED)
        canvas.setFont("Body", 8)
        canvas.drawRightString(PAGE_W - 44, PAGE_H - 21, plain(self.label))
        canvas.drawString(44, 20, "Version " + __version__ + "  |  " + self.build_date)
        canvas.drawRightString(PAGE_W - 44, 20, str(doc.page))
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if hasattr(flowable, "heading_key"):
            self.canv.bookmarkPage(flowable.heading_key)
            self.canv.addOutlineEntry(flowable.getPlainText(), flowable.heading_key, flowable.outline_level, False)
            if flowable.outline_level < (1 if self.label == "Method and source reference" else 2):
                self.notify("TOCEntry", (flowable.outline_level, flowable.getPlainText(), self.page, flowable.heading_key))


def heading(text, level, key, style):
    paragraph = Paragraph(html.escape(plain(text)), style)
    paragraph.heading_key = key
    paragraph.outline_level = min(level - 2, 2)
    return paragraph


def table(lines, source, sheet):
    cells = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    cells = [row for row in cells if not all(re.fullmatch(r":?-+:?", cell.replace(" ", "")) for cell in row)]
    count = len(cells[0])
    widths = {2: [.27, .73], 3: [.24, .48, .28], 4: [.19, .27, .27, .27]}.get(count, [1 / count] * count)
    data = []
    for index, row in enumerate(cells):
        row = row[:count - 1] + [" | ".join(row[count - 1:])] if len(row) > count else row + [""] * (count - len(row))
        data.append([Paragraph(inline(cell, source), sheet["cellhead" if index == 0 else "cell"]) for cell in row])
    result = LongTable(data, colWidths=[WIDTH * value for value in widths], repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                                ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                                ("LINEABOVE", (0, 0), (-1, 0), 2, ORANGE),
                                ("LINEBELOW", (0, 0), (-1, 0), 1, INK),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
                                ("LINEBELOW", (0, -1), (-1, -1), .5, colors.HexColor("#BBBBBB"))]))
    return result


def screenshot(path, caption, sheet):
    image = Image(str(path))
    factor = min(WIDTH / image.imageWidth, 368 / image.imageHeight)
    image.drawWidth, image.drawHeight = image.imageWidth * factor, image.imageHeight * factor
    image.hAlign = "CENTER"
    image.keepWithNext = True
    return [image, Paragraph(caption, sheet["caption"]), Spacer(1, 6)]


def markdown_story(markdown, source, sheet, images):
    lines = markdown.splitlines()
    result, index, number = [], 0, 0
    picture_rules = [("First-run source wizard", "setup-ibkr-off.jpg"),
                     ("Workspace and navigation", "workspace-current.png"),
                     ("Research projects: preparation, code and saved-data tests", "research-project.png"),
                     ("One project from frozen inputs", "research-project.png"),
                     ("Optional custom code with selected inputs", "research-code.png"),
                     ("Optional custom code with selected inputs", "research-code-inputs.png"),
                     ("Charts, maps and imagery", "explorer-globe.png"),
                     ("Run, inspect and reproduce", "models.jpg"),
                     ("Complete method contracts", "models.jpg"),
                     ("Options", "options-result.jpg"),
                     ("Obtain actual free port activity", "shipping-source.jpg")]
    used = set()
    while index < len(lines):
        line = lines[index].strip()
        if not line or line.startswith("<!--"):
            index += 1
            continue
        picture = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", line)
        if picture:
            caption, target = picture.groups()
            image_path = (source.parent / target).resolve()
            if not image_path.is_relative_to(images.resolve()) or not image_path.is_file():
                raise ValueError("Manual screenshot must be an existing file in the manual image directory")
            result += screenshot(image_path, html.escape(caption), sheet)
            used.add(image_path.name)
            index += 1
            continue
        if line.startswith("```"):
            index += 1
            code = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                raw = plain(lines[index]).expandtabs(4)
                indent = " " * min(len(raw) - len(raw.lstrip()), 12)
                code.extend(textwrap.wrap(raw, 140, subsequent_indent=indent + "    ",
                                          replace_whitespace=False, drop_whitespace=False) or [""])
                index += 1
            result.append(CodeBlock("\n".join(code), sheet["code"]))
            index += 1
            continue
        if line.startswith("|"):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                rows.append(lines[index])
                index += 1
            result.extend([table(rows, source, sheet), Spacer(1, 9)])
            continue
        match = re.match(r"(#{1,6})\s+(.+)", line)
        if match:
            level, text = len(match[1]), match[2]
            if level == 1:
                index += 1
                continue
            number += 1
            result.append(heading(text, min(level, 4), source.stem + "-" + str(number), sheet["h2" if level == 2 else "h3"]))
            for phrase, filename in picture_rules:
                path = images / filename
                if phrase.lower() in text.lower() and filename not in used and path.is_file():
                    result += screenshot(path, "Actual QuantLab2 screen with synthetic/example data. Capture counts are illustrative; the live registry appendix is authoritative.", sheet)
                    used.add(filename)
            index += 1
            continue
        if re.match(r"^(?:[-*]|\d+\.)\s+", line):
            prefix, text = re.match(r"^([-*]|\d+\.)\s+(.+)", line).groups()
            index += 1
            while index < len(lines) and lines[index].startswith("  ") and lines[index].strip() and not lines[index].strip().startswith(("```", "|")):
                text += " " + lines[index].strip()
                index += 1
            result.append(Paragraph(("• " if prefix in {"-", "*"} else prefix + " ") + inline(text, source), sheet["body"]))
            continue
        paragraph = [line]
        index += 1
        while index < len(lines) and lines[index].strip() and not re.match(r"^(?:#|```|\||[-*]\s|\d+\.\s|<!--)", lines[index].strip()):
            paragraph.append(lines[index].strip())
            index += 1
        result.append(Paragraph(inline(" ".join(paragraph), source), sheet["body"]))
    return result


def tour_appendix(tour):
    lines = ["## Complete offline tour", "", "Each step is guided inspection. It never fetches data, runs a model or places an order by itself.", ""]
    for chapter in tour["chapters"]:
        lines += ["### " + chapter["title"], ""]
        for index, step in enumerate(chapter["steps"], 1):
            lines += ["**" + str(index) + ". " + step["title"] + "**", ""]
            if step.get("route"):
                lines += ["View: `" + step["route"] + "`.", ""]
            body = step["body"]
            if step["id"].startswith("command-") and "\n\n" in body:
                text, command = body.split("\n\n", 1)
                lines += [text, "", "```text", command, "```", ""]
            else:
                lines += [body, ""]
    return "\n".join(lines)


def refresh_counts(markdown, coverage, estimate):
    result = markdown
    for number, key, nouns in ((263, "steps", ["steps", "-step"]), (98, "sources", ["catalog entries", "source entries"]),
                               (63, "commands", ["terminal commands"])):
        for noun in nouns:
            result = result.replace(str(number) + ("" if noun.startswith("-") else " ") + noun,
                                    str(coverage[key]) + ("" if noun.startswith("-") else " ") + noun)
    result = result.replace("all 98 are connected feeds", "all " + str(coverage["sources"]) + " are connected feeds")
    result = re.sub(r"58\s+methods and 98 catalog entries", "58 methods and " + str(coverage["sources"]) + " catalog entries", result)
    result = re.sub(r"120[-\u2013\u2014]160", str(estimate["min"]) + "-" + str(estimate["max"]), result)
    return result


def build(path, title, markdown, source, sheet, args, coverage, extra=None):
    story = [Spacer(1, 37), Paragraph("QUANTLAB2", sheet["small"]), Paragraph(title, sheet["cover"]),
             Paragraph("Desktop, browser and terminal research workstation", sheet["body"]),
             Spacer(1, 12), Workflow(), Spacer(1, 11),
             Paragraph(f"Version {__version__} | {args.date} | {coverage['methods']} methods | {coverage['sources']} source entries", sheet["small"]),
             Paragraph("Orange headings and figures mark workflow steps. Screenshots use isolated research state; simulated examples and retained public data are identified in their captions. A catalog entry does not establish live provider access.", sheet["small"]),
             PageBreak(), Paragraph("Contents", sheet["h1"]),
             Paragraph("The PDF bookmarks include individual method, source and command entries where present.", sheet["small"])]
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("TOC0", fontName="Body-Bold", fontSize=10, leading=14, spaceBefore=7),
                       ParagraphStyle("TOC1", fontName="Body", fontSize=8.7, leading=12, leftIndent=14, spaceBefore=2)]
    story += [toc, PageBreak()]
    story += screenshot(args.images / "workflow-overview.png", "Actual native Windows node workflow. The earnings, news and NDVI-like inputs in this example are explicitly simulated.", sheet)
    story += markdown_story(refresh_counts(markdown, coverage, args.estimate), source, sheet, args.images)
    if extra:
        story += extra
    document = ManualDocument(path, title, args.date)
    document.multiBuild(story)
    reader = PdfReader(path)
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    return {"filename": path.name, "pages": len(reader.pages), "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "extracted_characters": len(extracted),
            "source_markdown_sha256": hashlib.sha256(markdown.encode()).hexdigest()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/manuals/pdf")
    parser.add_argument("--images", type=Path, default=ROOT / "docs/manuals/images")
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--proof", type=Path, default=ROOT / "build/manual-pdf-validation.json")
    args = parser.parse_args(argv)
    date.fromisoformat(args.date)
    fonts()
    sheet = styles()
    args.output.mkdir(parents=True, exist_ok=True)
    required = ["workspace.jpg", "setup-ibkr-off.jpg", "models.jpg", "options-result.jpg", "shipping-source.jpg",
                "workspace-current.png", "research-project.png", "research-code.png", "research-code-inputs.png", "explorer-globe.png",
                "workflow-overview.png", "workflow-native-mapping.png", "workflow-text-review.png", "workflow-raster-join.png", "workflow-failure.png"]
    if not all((args.images / name).is_file() for name in required):
        raise RuntimeError("Capture all required credential-free application screenshots before building final manuals")
    with tempfile.TemporaryDirectory(prefix="quantlab-manuals-") as temporary:
        service = Service(temporary)
        tour = service.learning()
        coverage = tour["coverage"]
        args.estimate = tour["estimated_minutes"]
        records = []
        for identifier, filename, title in (("user", "USER_MANUAL", "User manual"),
                                             ("research", "RESEARCH_MANUAL", "Research manual"),
                                             ("reference", "REFERENCE_MANUAL", "Method and source reference"),
                                             ("limitations", "LIMITATIONS", "Scope and limitations")):
            markdown = service.learning_manual(identifier)["markdown"]
            if identifier == "reference":
                markdown += "\n\n" + tour_appendix(tour)
            source = ROOT / "docs/manuals" / (filename + ".md")
            records.append(build(args.output / (filename + ".pdf"), title, markdown, source, sheet, args, coverage))
        workbook = ROOT / "docs/manuals/TUTORIAL_WORKBOOK.md"
        markdown = workbook.read_text(encoding="utf-8") + "\n\n" + (ROOT / "examples/shipping/README.md").read_text(encoding="utf-8")
        extra = []
        shipping_proof = ROOT / "build/shipping-live-validation.json"
        if shipping_proof.is_file():
            proof = json.loads(shipping_proof.read_text(encoding="utf-8"))
            rows = proof.get("records", [])
            if len(rows) == 8 and all(row.get("metric") == "portcalls_cargo" for row in rows):
                extra = [Paragraph("Actual bounded Vancouver query", sheet["h2"]), PortChart(rows),
                         Paragraph("Source: International Monetary Fund, PortWatch. Eight cargo-call observations, 2026-11-20 through 2026-11-27. Retrieved " + html.escape(proof["fetched_at"]) + ". These are current historical values, not historical publication vintages.", sheet["caption"])]
        records.append(build(args.output / "TUTORIAL_WORKBOOK.pdf", "Tutorial workbook", markdown, workbook, sheet, args, coverage, extra))
    for item in records:
        if item["pages"] < 2 or item["extracted_characters"] < 1000:
            raise RuntimeError("A generated manual is unexpectedly incomplete")
    proof = {"status": "text_and_structure_checked_visual_review_pending", "version": __version__,
             "build_date": args.date, "coverage": coverage, "estimated_minutes": args.estimate, "actual_app_screenshots": required,
             "reference_includes_current_registry_and_full_offline_tour": True,
             "runtime_pdf_dependency_added": False, "files": records}
    args.proof.parent.mkdir(parents=True, exist_ok=True)
    args.proof.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": proof["status"], "coverage": coverage, "files": records}, indent=2))


if __name__ == "__main__":
    main()

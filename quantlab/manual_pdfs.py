"""Bundled illustrated manuals; PDF generation is a release-build step."""
from pathlib import Path

from .store import ROOT


DOCUMENTS = {
    "user": ("User manual", "USER_MANUAL.pdf"),
    "research": ("Research manual", "RESEARCH_MANUAL.pdf"),
    "reference": ("Reference manual", "REFERENCE_MANUAL.pdf"),
    "limitations": ("Scope and limitations", "LIMITATIONS.pdf"),
    "tutorials": ("Tutorial workbook", "TUTORIAL_WORKBOOK.pdf"),
    "case_studies": ("Case studies", "CASE_STUDIES.pdf"),
    "custom_nodes": ("Custom nodes and user files", "CUSTOM_NODES_GUIDE.pdf"),
    "strategy_testing": ("Strategy testing and robustness", "STRATEGY_TESTING_GUIDE.pdf"),
}


def _path(filename):
    folder = (ROOT / "docs/manuals/pdf").resolve()
    path = (folder / filename).resolve()
    if not path.is_relative_to(folder):
        raise ValueError("Invalid manual path")
    return path


def inventory():
    result = []
    for identifier, (title, filename) in DOCUMENTS.items():
        path = _path(filename)
        result.append({"id": identifier, "title": title, "filename": filename,
                       "available": path.is_file(), "url": "/api/manual-pdfs/" + identifier})
    return result


def read(identifier):
    if identifier not in DOCUMENTS:
        raise KeyError("PDF manual not found")
    _, filename = DOCUMENTS[identifier]
    path = _path(filename)
    if not path.is_file():
        raise KeyError("PDF manual is unavailable; repair the application installation")
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("PDF manual exceeds its bundled size limit")
    data = path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("Bundled manual is not a valid PDF")
    return filename, data

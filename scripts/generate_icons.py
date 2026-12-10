"""Restore and upscale the original QuantLab2 Q2 squircle icon into crisp high-DPI assets."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import struct
import subprocess
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
MASTER_SRC = Path(r"C:\Users\arkonique\.gemini\antigravity-cli\brain\16dc4c6a-1693-4857-9b76-831c72ace562\quantlab2_app_icon_large_1796843577672.jpg")
REPO_MASTER = ROOT / "desktop" / "quantlab2-master.png"


def load_master_rgba() -> Image.Image:
    if MASTER_SRC.is_file():
        src = Image.open(MASTER_SRC).convert("RGBA")
        # Tightly crop the squircle out of the dark outer margin so the icon fills the full badge
        w, h = src.size
        margin = int(round(w * 0.095))
        cropped = src.crop((margin, margin, w - margin, h - margin))
        base = cropped.resize((1024, 1024), Image.Resampling.LANCZOS)
        # Apply a 4x supersampled smooth rounded-square alpha mask for crisp transparent corners
        mask_hi = Image.new("L", (2048, 2048), 0)
        ImageDraw.Draw(mask_hi).rounded_rectangle([8, 8, 2040, 2040], radius=450, fill=255)
        mask = mask_hi.resize((1024, 1024), Image.Resampling.LANCZOS)
        base.putalpha(mask)
        base = base.filter(ImageFilter.UnsharpMask(radius=1.1, percent=110, threshold=2))
        base.save(REPO_MASTER, format="PNG", optimize=True)
        return base
    if REPO_MASTER.is_file():
        return Image.open(REPO_MASTER).convert("RGBA")
    raise FileNotFoundError("Original icon master not found")


def render_size(master: Image.Image, size: int) -> Image.Image:
    img = master.resize((size, size), Image.Resampling.LANCZOS)
    if size <= 48:
        img = img.filter(ImageFilter.UnsharpMask(radius=0.6, percent=95, threshold=2))
    return img


def write_png_ico(master: Image.Image, path: Path, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    """Write a lossless multi-resolution PNG-backed Windows .ico."""
    frames = []
    for sz in sizes:
        buf = BytesIO()
        render_size(master, sz).save(buf, format="PNG", optimize=True)
        frames.append((sz, buf.getvalue()))
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries, blobs = [], []
    for sz, png in frames:
        dim = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset))
        blobs.append(png)
        offset += len(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main() -> None:
    # Restore original SVG icon from 0d16360
    old_svg = subprocess.check_output(["git", "show", "0d16360:desktop/icon.svg"], cwd=ROOT, text=True)
    (ROOT / "desktop" / "icon.svg").write_text(old_svg, encoding="utf-8")
    (ROOT / "web" / "favicon.svg").write_text(old_svg, encoding="utf-8")

    master = load_master_rgba()
    write_png_ico(master, ROOT / "desktop" / "quantlab2.ico")
    write_png_ico(master, ROOT / "web" / "favicon.ico", sizes=(16, 24, 32, 48, 64))
    render_size(master, 512).save(ROOT / "desktop" / "quantlab2-512.png", format="PNG", optimize=True)
    print("Restored and upscaled original Q2 icon into high-DPI PNG-backed ICOs and PNGs.")


if __name__ == "__main__":
    main()

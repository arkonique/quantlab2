"""Generate razor-sharp high-DPI QuantLab2 v2 icons (SVG + multi-size PNG-backed ICO)."""
from __future__ import annotations

from pathlib import Path
import struct
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1228"/>
      <stop offset="55%" stop-color="#070b18"/>
      <stop offset="100%" stop-color="#111936"/>
    </linearGradient>
    <linearGradient id="edge" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#22d3ee"/>
      <stop offset="50%" stop-color="#6366f1"/>
      <stop offset="100%" stop-color="#a855f7"/>
    </linearGradient>
    <linearGradient id="accent" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#67e8f9"/>
      <stop offset="100%" stop-color="#818cf8"/>
    </linearGradient>
  </defs>
  <!-- Sharp-chamfered architectural obsidian plate -->
  <polygon points="72,20 440,20 492,72 492,440 440,492 72,492 20,440 20,72"
           fill="url(#bg)" stroke="url(#edge)" stroke-width="14"/>
  <!-- Crisp internal angular facets -->
  <polygon points="72,20 440,20 296,176 20,176 20,72" fill="#1e293b" opacity="0.28"/>
  <polygon points="492,260 492,440 440,492 276,492 372,260" fill="#4f46e5" opacity="0.16"/>
  <polyline points="24,180 180,24" fill="none" stroke="#22d3ee" stroke-width="4" opacity="0.35"/>
  <polyline points="332,488 488,332" fill="none" stroke="#a855f7" stroke-width="4" opacity="0.4"/>
  <!-- Sharp geometric Q mark (octagonal ring + diagonal slash) -->
  <polygon points="140,124 252,124 294,166 294,308 252,350 140,350 98,308 98,166"
           fill="none" stroke="#f8fafc" stroke-width="34" stroke-linejoin="miter"/>
  <polygon points="214,274 248,274 316,386 276,386" fill="#22d3ee"/>
  <!-- Crisp geometric 2 glyph -->
  <polyline points="326,170 356,140 416,140 438,162 438,214 330,322 330,348 444,348"
            fill="none" stroke="url(#accent)" stroke-width="32" stroke-linecap="square" stroke-linejoin="miter"/>
</svg>
"""


def render_icon(size: int) -> Image.Image:
    # 4x supersampled crisp geometric polygon rendering -> Lanczos downsample
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    sc = s / 512.0

    def pt(x, y):
        return (x * sc, y * sc)

    # Base chamfered plate
    outer = [pt(72, 18), pt(440, 18), pt(494, 72), pt(494, 440),
             pt(440, 494), pt(72, 494), pt(18, 440), pt(18, 72)]
    draw.polygon(outer, fill=(9, 14, 30, 255))

    # Subtle faceted architectural panels
    draw.polygon([pt(72, 24), pt(440, 24), pt(300, 184), pt(24, 184), pt(24, 72)], fill=(23, 35, 68, 120))
    draw.polygon([pt(488, 256), pt(488, 440), pt(440, 488), pt(274, 488), pt(374, 256)], fill=(67, 56, 202, 75))

    # Crisp diagonal accent lines
    w_line = max(2, int(round(5 * sc)))
    draw.line([pt(28, 184), pt(184, 28)], fill=(34, 211, 238, 110), width=w_line)
    draw.line([pt(328, 484), pt(484, 328)], fill=(168, 85, 247, 130), width=w_line)

    # Sharp gradient-style border (two-tone crisp chamfer frame)
    bw = max(3, int(round(16 * sc)))
    draw.line(outer[:5], fill=(34, 211, 238, 255), width=bw, joint="curve")
    draw.line(outer[4:] + [outer[0]], fill=(99, 102, 241, 255), width=bw, joint="curve")
    # Crisp miter corners
    for i in range(len(outer)):
        p1, p2 = outer[i], outer[(i + 1) % len(outer)]
        col = (34, 211, 238, 255) if i in (0, 1, 7) else ((124, 58, 237, 255) if i in (3, 4) else (99, 102, 241, 255))
        draw.line([p1, p2], fill=col, width=bw)

    # Geometric Q (sharp octagonal frame + cyan tail)
    q_outer = [pt(138, 114), pt(256, 114), pt(304, 162), pt(304, 314),
               pt(256, 362), pt(138, 362), pt(90, 314), pt(90, 162)]
    q_inner = [pt(158, 152), pt(236, 152), pt(266, 182), pt(266, 294),
               pt(236, 324), pt(158, 324), pt(128, 294), pt(128, 182)]
    draw.polygon(q_outer, fill=(248, 250, 252, 255))
    draw.polygon(q_inner, fill=(11, 18, 38, 255))
    draw.polygon([pt(210, 266), pt(250, 266), pt(322, 396), pt(276, 396)], fill=(34, 211, 238, 255))

    # Crisp geometric 2 (bold chamfered strokes)
    sw = max(4, int(round(34 * sc)))
    two_pts = [pt(324, 174), pt(354, 138), pt(418, 138), pt(442, 162),
               pt(442, 218), pt(332, 326), pt(332, 352), pt(448, 352)]
    for i in range(len(two_pts) - 1):
        draw.line([two_pts[i], two_pts[i + 1]], fill=(103, 232, 249, 255), width=sw)
        r = sw / 2.0
        cx, cy = two_pts[i]
        draw.rectangle([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72], fill=(103, 232, 249, 255))

    return img.resize((size, size), Image.Resampling.LANCZOS)


def write_png_ico(path: Path, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    """Write a true multi-resolution PNG-encoded Windows .ico (zero BMP quantization blur)."""
    frames = []
    for sz in sizes:
        buf = BytesIO()
        render_icon(sz).save(buf, format="PNG", optimize=True)
        frames.append((sz, buf.getvalue()))
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    blobs = []
    for sz, png in frames:
        dim = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset))
        blobs.append(png)
        offset += len(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main() -> None:
    (ROOT / "desktop" / "icon.svg").write_text(SVG, encoding="utf-8")
    (ROOT / "web" / "favicon.svg").write_text(SVG, encoding="utf-8")
    write_png_ico(ROOT / "desktop" / "quantlab2.ico")
    write_png_ico(ROOT / "web" / "favicon.ico", sizes=(16, 32, 48, 64))
    render_icon(512).save(ROOT / "desktop" / "quantlab2-512.png", format="PNG", optimize=True)
    print("Generated crisp high-DPI QuantLab2 v2 icons (SVG, PNG 512px, multi-size PNG ICO).")


if __name__ == "__main__":
    main()

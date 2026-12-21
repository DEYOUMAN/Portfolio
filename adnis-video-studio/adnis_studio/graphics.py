"""Branded text cards (for scenes with weak stock matches) and YouTube thumbnails."""
from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

FONT_DIRS = [
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/TTF"),
    Path("/Library/Fonts"),
    Path("C:/Windows/Fonts"),
]


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    candidates = [name, "DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"]
    for cand in candidates:
        p = Path(cand)
        if p.is_file():
            return ImageFont.truetype(str(p), size)
        for d in FONT_DIRS:
            if (d / cand).is_file():
                return ImageFont.truetype(str(d / cand), size)
    return ImageFont.load_default(size=size)


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _wrap_to_fit(draw: ImageDraw.ImageDraw, text: str, fname: str, max_w: int, max_h: int,
                 start: int, min_size: int = 14) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    size = start
    while size >= min_size:
        f = font(fname, size)
        avg = max(1, int(draw.textlength("abcdefghij", font=f) / 10))
        width_chars = max(8, max_w // avg)
        lines = textwrap.wrap(text, width=width_chars) or [""]
        line_h = int(size * 1.2)
        widest = max(draw.textlength(l, font=f) for l in lines)
        if widest <= max_w and line_h * len(lines) <= max_h:
            return f, lines
        size = int(size * 0.9)
    f = font(fname, min_size)
    return f, textwrap.wrap(text, width=40)[:6]


def text_card(path: Path, text: str, brand: dict, size: tuple[int, int], subtitle: str = "") -> Path:
    """Simple branded card: brand background, accent bar, centered text."""
    w, h = size
    img = Image.new("RGB", (w, h), hex_rgb(brand["primary"]))
    d = ImageDraw.Draw(img)
    # subtle diagonal accent shapes
    acc = hex_rgb(brand["accent"])
    d.polygon([(int(w * 0.78), 0), (w, 0), (w, int(h * 0.35))], fill=acc)
    d.rectangle([int(w * 0.08), int(h * 0.30), int(w * 0.08) + max(4, w // 160), int(h * 0.70)], fill=acc)
    f, lines = _wrap_to_fit(d, text, brand.get("font", ""), int(w * 0.74), int(h * 0.45), start=max(16, h // 11))
    line_h = int(f.size * 1.2)
    y = (h - line_h * len(lines)) // 2 - (h // 30 if subtitle else 0)
    x = int(w * 0.12)
    for line in lines:
        d.text((x, y), line, font=f, fill=hex_rgb(brand["text"]))
        y += line_h
    if subtitle:
        fs = font(brand.get("font", ""), max(10, h // 30))
        d.text((x, y + h // 40), subtitle, font=fs, fill=acc)
    fb = font(brand.get("font", ""), max(10, h // 36))
    d.text((int(w * 0.04), int(h * 0.92)), brand["name"], font=fb, fill=hex_rgb(brand["text"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, quality=92)
    return path


def thumbnail(path: Path, title: str, brand: dict, background: Path | None = None,
              size: tuple[int, int] = (1280, 720)) -> Path:
    """YouTube thumbnail 1280x720 (<2 MB JPEG): darkened background + big bold title."""
    w, h = size
    if background and Path(background).is_file():
        try:
            bg = Image.open(background).convert("RGB")
            scale = max(w / bg.width, h / bg.height)
            bg = bg.resize((int(bg.width * scale) + 1, int(bg.height * scale) + 1))
            left, top = (bg.width - w) // 2, (bg.height - h) // 2
            bg = bg.crop((left, top, left + w, top + h)).filter(ImageFilter.GaussianBlur(2))
            img = ImageEnhance.Brightness(bg).enhance(0.45)
        except OSError:
            img = Image.new("RGB", (w, h), hex_rgb(brand["primary"]))
    else:
        img = Image.new("RGB", (w, h), hex_rgb(brand["primary"]))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, int(w * 0.62), h], fill=hex_rgb(brand["primary"]) + (215,))
    acc = hex_rgb(brand["accent"])
    d.rectangle([0, h - 18, w, h], fill=acc)
    f, lines = _wrap_to_fit(d, title.upper(), brand.get("font", ""), int(w * 0.55), int(h * 0.62), start=96, min_size=36)
    line_h = int(f.size * 1.12)
    y = (h - line_h * len(lines)) // 2
    for i, line in enumerate(lines):
        d.text((40, y), line, font=f, fill=acc if i == 0 else hex_rgb(brand["text"]),
               stroke_width=2, stroke_fill=(0, 0, 0))
        y += line_h
    fb = font(brand.get("font", ""), 34)
    d.text((40, 30), brand["name"], font=fb, fill=hex_rgb(brand["text"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "JPEG", quality=88)
    return path

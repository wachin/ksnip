"""Render the "hard to read" text image used to test OCR accuracy.

Run from the repository root with Pillow installed::

    python samples/ocr-text/make_difficult_text.py            # Spanish sample
    python samples/ocr-text/make_difficult_text.py --english  # English sample

The image is deliberately hostile: small grey text on a light grey background, a
slight rotation, Gaussian blur and film grain. ``texto_dificil.txt`` (or
``texto_dificil_en.txt``) holds the exact text, so the OCR output can be compared
with it line by line.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent

LINES_ES = (
    "Texto pequeño y gris para poner a prueba el OCR.",
    "La ñ, la ü y las tildes: á é í ó ú, ¿verdad?",
    "Números confusos: 0/O, 1/l/I, 5/S, 2/Z, 8/B.",
    "Importe total: 1.234,56 € — descuento del 15 %.",
    "Referencia: A-1O5/B2-Z8 (parece 105/82).",
)
LINES_EN = (
    "Small grey text to put the OCR to the test.",
    "The letters that usually fail: 0/O, 1/l/I, 5/S, 2/Z, 8/B.",
    "Amounts and symbols: 1,234.56 GBP, 15 % off, 20 °C ± 0.1.",
    "Reference A-1O5/B2-Z8 (looks like 105/82).",
    "A short last line with a password-like string: x7-K9_q2.",
)

FONT_CANDIDATES = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)

BACKGROUND = (222, 222, 224)
TEXT_COLOR = (122, 122, 126)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--english", action="store_true", help="write the English sample")
    arguments = parser.parse_args(argv)
    lines = LINES_EN if arguments.english else LINES_ES
    suffix = "_en" if arguments.english else ""
    target = HERE / f"texto_dificil{suffix}.png"
    ground_truth = HERE / f"texto_dificil{suffix}.txt"

    width, height = 900, 420
    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    font = _font(15)
    margin_x, margin_y, line_height = 40, 40, 38
    for index, line in enumerate(lines):
        draw.text((margin_x, margin_y + index * line_height), line, fill=TEXT_COLOR, font=font)

    # A faint second pass and a slightly darker "halo" to simulate a low-quality
    # screenshot: the OCR models handle a clean render only too easily.
    draw.text((margin_x + 1, margin_y + 1), lines[0], fill=(138, 138, 142), font=font)

    image = image.rotate(1.2, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=BACKGROUND)
    image = image.filter(ImageFilter.GaussianBlur(0.7))
    noise = Image.effect_noise((width, height), 18).convert("L")
    image = Image.blend(image, Image.merge("RGB", (noise, noise, noise)), 0.06)

    image.save(target, "PNG")
    ground_truth.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {target} ({target.stat().st_size} bytes)")
    print(f"wrote {ground_truth} ({ground_truth.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

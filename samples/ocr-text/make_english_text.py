"""Render an English text image to check that OCR is not tied to the UI language.

The default recognition family is "latin", which covers English and Spanish (and the
other Latin-script languages), so an English image must be recognised without
touching any setting. The bottom block is deliberately hard, like the Spanish sample.

Run from the repository root with Pillow installed::

    python samples/ocr-text/make_english_text.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
TARGET = HERE / "texto_ingles.png"
GROUND_TRUTH = HERE / "texto_ingles.txt"

FONT_CANDIDATES = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
BOLD_CANDIDATES = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)

TITLE = "Quarterly sales report"
PARAGRAPHS = (
    "Sales in the first quarter grew 12 % compared with last year. The commercial "
    "team closed 248 deals in the three regions where the company operates, and the "
    "average invoice per customer rose to EUR 1,634.20.",
    "The coastal region performed best, with an 18 % increase. In the highlands the "
    "growth was more modest, 7 %, although the number of new customers increased "
    "considerably during February and March.",
    "For the second quarter we expect to keep the trend and open two additional "
    "markets. The goal is to reach 300 contracts and to reduce the average response "
    "time to quotation requests.",
)
HARD_LINES = (
    "Appendix with hard-to-read text (small, light grey):",
    "Keys: 0/O, 1/l/I, 5/S, 2/Z, 8/B - amount 1,234.56 GBP, discount 15 %.",
    "Reference A-1O5/B2-Z8; phone +44 20 7946 0958; code N-42.",
)


def _load(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> int:
    width, height = 1200, 900
    image = Image.new("RGB", (width, height), (252, 252, 252))
    draw = ImageDraw.Draw(image)

    title_font = _load(BOLD_CANDIDATES, 26)
    body_font = _load(FONT_CANDIDATES, 18)
    small_font = _load(FONT_CANDIDATES, 11)

    draw.text((60, 50), TITLE, fill=(20, 20, 24), font=title_font)

    y = 110
    for paragraph in PARAGRAPHS:
        words = paragraph.split()
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if draw.textlength(candidate, font=body_font) > width - 120:
                draw.text((60, y), line, fill=(26, 26, 30), font=body_font)
                y += 30
                line = word
            else:
                line = candidate
        if line:
            draw.text((60, y), line, fill=(26, 26, 30), font=body_font)
            y += 30
        y += 22

    box_top = y + 20
    draw.rectangle((60, box_top, width - 60, box_top + 96), fill=(236, 236, 238))
    draw.line((60, box_top, width - 60, box_top), fill=(200, 200, 204), width=1)
    small_y = box_top + 14
    for index, line in enumerate(HARD_LINES):
        colour = (128, 128, 132) if index else (96, 96, 100)
        draw.text((80, small_y), line, fill=colour, font=small_font)
        small_y += 26

    image.save(TARGET, "PNG")
    text = "\n".join([TITLE, *PARAGRAPHS, *HARD_LINES]) + "\n"
    GROUND_TRUTH.write_text(text, encoding="utf-8")
    print(f"wrote {TARGET} ({TARGET.stat().st_size} bytes)")
    print(f"wrote {GROUND_TRUTH} ({GROUND_TRUTH.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

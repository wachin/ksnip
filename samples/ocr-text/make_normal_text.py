"""Render a normal document-like text image for the plain OCR option.

It is the counterpart of ``texto_dificil.png``: most of the page is easy, ordinary
text (what a screenshot of a document or a web page looks like), and the bottom block
is deliberately hard (tiny, low contrast, confusable characters). Use it with
**Options → OCR Text Recognition** (the plain text path), not with the tables one.

Run from the repository root with Pillow installed::

    python samples/ocr-text/make_normal_text.py

It writes ``texto_normal.png`` and ``texto_normal.txt`` next to this file.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
TARGET = HERE / "texto_normal.png"
GROUND_TRUTH = HERE / "texto_normal.txt"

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

TITLE = "Informe de ventas — primer trimestre"
PARAGRAPHS = (
    "Las ventas del primer trimestre crecieron un 12 % respecto al año anterior. "
    "El equipo comercial cerró 248 operaciones en las tres regiones donde opera la "
    "empresa y la facturación media por cliente subió hasta 1.634,20 €.",
    "La región con mejor comportamiento fue la costa, con un incremento del 18 %. "
    "En la sierra el crecimiento fue más moderado, un 7 %, aunque el número de "
    "clientes nuevos aumentó considerablemente durante los meses de febrero y marzo.",
    "Para el segundo trimestre se prevé mantener la tendencia y abrir dos mercados "
    "adicionales. El objetivo es alcanzar los 300 contratos y reducir el tiempo medio "
    "de respuesta a las solicitudes de presupuesto.",
)
HARD_LINES = (
    "Anexo con texto difícil de reconocer (letra pequeña y gris claro):",
    "Claves: 0/O, 1/l/I, 5/S, 2/Z, 8/B — importe 1.234,56 €, descuento 15 %.",
    "Referencia A-1O5/B2-Z8; teléfono +593 9 8765 4321; código Ñ-42.",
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

    # The hard block: a light box with small grey text, like a footnote in a scan.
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

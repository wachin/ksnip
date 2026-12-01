"""Draw the Spanish test image used by the RapidOCR experiment (Pillow, no Qt)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LINES = (
    "Hola, esto es una prueba de OCR en español.",
    "Números: 12345, fecha 2026-12-01, símbolos: @#%&.",
    "Ñandú, pingüino, camión, acción, corazón, ¿qué tal?",
)


def main() -> int:
    target = Path("test_es.png")
    image = Image.new("RGB", (1000, 260), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    for index, line in enumerate(LINES):
        draw.text((24, 24 + index * 70), line, fill="black", font=font)
    image.save(target)
    print(f"wrote {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

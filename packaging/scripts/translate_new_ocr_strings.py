"""Add the new OCR/diagnostics strings to every .ts and translate them.

It only touches the strings added by the OCR menu/diagnostics work (the rest of the
missing entries stay as they are), uses MyMemory for the translations with a JSON
cache, and compiles every .qm afterwards. Spanish is written by hand because it is
the reference language of this project.

Run from the repository root:

    python packaging/scripts/translate_new_ocr_strings.py            # translate + compile
    python packaging/scripts/translate_new_ocr_strings.py --dry-run  # only report
"""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TRANSLATIONS = REPO_ROOT / "ksnip_py" / "translations"
CACHE = REPO_ROOT / "build" / "i18n-ocr-cache.json"

PYLUPDATE = Path(sys.executable).parent / "Scripts" / "pylupdate6.exe"
LRELEASE = Path(sys.executable).parent / "Lib" / "site-packages" / "PySide6" / "lrelease.exe"

#: Language file code -> MyMemory language pair. Missing languages fall back to
#: English (unfinished), which is what Qt shows until a translator reviews them.
LANGUAGE_PAIRS = {
    "ar": "ar-SA", "bg": "bg-BG", "bn_BD": "bn-BD", "ca": "ca-ES",
    "cs": "cs-CZ", "da": "da-DK", "de": "de-DE", "el": "el-GR",
    "es": "es-ES", "et": "et-EE", "eu": "eu-ES", "fa": "fa-IR",
    "fi": "fi-FI", "fr": "fr-FR", "fr_CA": "fr-CA", "gl": "gl-ES",
    "he": "he-IL", "hr": "hr-HR", "hu": "hu-HU", "id": "id-ID",
    "it": "it-IT", "ja": "ja-JP", "ka": "ka-GE", "ko": "ko-KR",
    "nl": "nl-NL", "no": "no-NO", "pl": "pl-PL", "pt": "pt-PT",
    "pt_BR": "pt-BR", "ro": "ro-RO", "ru": "ru-RU", "si": "si-LK",
    "sl": "sl-SI", "sq": "sq-AL", "sv": "sv-SE", "ta": "ta-IN",
    "tr": "tr-TR", "uk": "uk-UA", "zh_CN": "zh-CN", "zh_Hant": "zh-TW",
    "ckb": None,  # MyMemory has no Sorani pair
}

SPANISH = {
    "Text OCR (small model, 1-4 s, accuracy 0.99, weaker on symbols) ⬅":
        "Texto OCR (modelo pequeño, 1-4 s, precisión 0,99, peor en símbolos) ⬅",
    "Text OCR (large model)": "Texto OCR (modelo grande)",
    "Tables + Markdown (large model)": "Tablas + Markdown (modelo grande)",
    "Text OCR (large model, 33-105 s, accuracy 0.99-1.0)":
        "Texto OCR (modelo grande, 33-105 s, precisión 0,99-1,0)",
    "Tables + Markdown (small model, 3-5 s, accuracy 0.99, weaker on symbols) ⬅":
        "Tablas + Markdown (modelo pequeño, 3-5 s, precisión 0,99, peor en símbolos) ⬅",
    "Tables + Markdown (large model, 66-80 s, accuracy 1.0)":
        "Tablas + Markdown (modelo grande, 66-80 s, precisión 1,0)",
    "Diagnostics": "Diagnóstico",
    "Start logging to file…": "Iniciar registro en archivo…",
    "Stop logging": "Detener el registro",
    "Open log folder": "Abrir la carpeta del registro",
    "Record what the application does, for diagnosing OCR problems":
        "Registrar lo que hace la aplicación, para diagnosticar problemas de OCR",
    "Save diagnostic log": "Guardar el registro de diagnóstico",
    "Log files (*.log);;All files (*)":
        "Archivos de registro (*.log);;Todos los archivos (*)",
    "Logging to %1": "Registrando en %1",
    "Logging stopped": "Registro detenido",
    "An OCR task is already running; wait for it to finish.":
        "Ya hay una tarea de OCR en curso; espera a que termine.",
    "Pre-load the OCR engine at start-up (faster first OCR)":
        "Precargar el motor OCR al iniciar (primer OCR más rápido)",
    "Loads the integrated RapidOCR engine in the background a few seconds after the window opens. Disable it to save memory.":
        "Carga el motor RapidOCR integrado en segundo plano unos segundos después de abrir la ventana. Desactívalo para ahorrar memoria.",
    "Speed profile": "Perfil de velocidad",
    "Fast (small images, lower accuracy)": "Rápido (imágenes pequeñas, menor precisión)",
    "Balanced (recommended)": "Equilibrado (recomendado)",
    "Accurate (slowest)": "Preciso (el más lento)",
    "RapidOCR detection resolution: lower is faster but can miss small text":
        "Resolución de detección de RapidOCR: más baja es más rápido, pero puede perder texto pequeño",
    "Fastest: integrated RapidOCR with the small PP-OCRv6 models (about 1-4 s per capture, accuracy 0.99 on ordinary text). Rare symbols, Cyrillic, Arabic or Chinese can come out worse than with the large model.":
        "El más rápido: RapidOCR integrado con los modelos pequeños PP-OCRv6 (unos 1-4 s por captura, precisión 0,99 en texto normal). Los símbolos raros, el cirílico, el árabe o el chino pueden salir peor que con el modelo grande.",
    "Most precise: integrated RapidOCR with the large PP-OCRv6 models (about 33-105 s per capture). It reads rare symbols, diacritics and non-Latin scripts noticeably better.":
        "El más preciso: RapidOCR integrado con los modelos grandes PP-OCRv6 (unos 33-105 s por captura). Lee claramente mejor los símbolos raros, las tildes y las escrituras no latinas.",
    "Fastest table reading: small PP-OCRv6 models with the SLANet+ table model (about 3-5 s, accuracy 0.99 on the clean samples). Tables full of rare symbols or non-Latin text degrade more than with the large model.":
        "Lectura de tablas más rápida: modelos pequeños PP-OCRv6 con el modelo de tablas SLANet+ (unos 3-5 s, precisión 0,99 en las muestras limpias). Las tablas llenas de símbolos raros o texto no latino se degradan más que con el modelo grande.",
    "Most precise table reading: large PP-OCRv6 models with the SLANet+ table model (about 66-80 s). It keeps the rare glyphs and the diacritics that the small model loses.":
        "Lectura de tablas más precisa: modelos grandes PP-OCRv6 con el modelo de tablas SLANet+ (unos 66-80 s). Conserva los glifos raros y las tildes que pierde el modelo pequeño.",
}

CONTEXT_HINTS = {
    "Diagnostics": "MainWindow",
    "Start logging to file…": "MainWindow",
    "Stop logging": "MainWindow",
    "Open log folder": "MainWindow",
    "Save diagnostic log": "MainWindow",
    "Log files (*.log);;All files (*)": "MainWindow",
    "Logging to %1": "MainWindow",
    "Logging stopped": "MainWindow",
    "An OCR task is already running; wait for it to finish.": "MainWindow",
    "Speed profile": "SettingsDialog",
    "Fast (small images, lower accuracy)": "SettingsDialog",
    "Balanced (recommended)": "SettingsDialog",
    "Accurate (slowest)": "SettingsDialog",
}


def wanted(source: str) -> bool:
    return (
        source.startswith(("Text OCR (small model", "Text OCR (large model",
                           "Tables + Markdown (small model", "Tables + Markdown (large model",
                           "Fastest: integrated RapidOCR", "Most precise: integrated RapidOCR",
                           "Fastest table reading", "Most precise table reading"))
        or source in SPANISH
    )


def message_blocks(ts_text: str) -> dict[str, dict[str, str]]:
    """Return {context: {source: message-block}} for the wanted strings."""

    found: dict[str, dict[str, str]] = {}
    for context_match in re.finditer(
        r"<context>\s*<name>([^<]+)</name>(.*?)</context>", ts_text, re.S
    ):
        context = context_match.group(1).strip()
        body = context_match.group(2)
        for block in re.finditer(r"<message>.*?</message>", body, re.S):
            text = block.group(0)
            source_match = re.search(r"<source>(.*?)</source>", text, re.S)
            if not source_match:
                continue
            source = html.unescape(source_match.group(1))
            if wanted(source):
                clean = re.sub(r"\s*<location[^>]*/>", "", text)
                found.setdefault(context, {})[source] = clean
    return found


def translate(text: str, pair: str, cache: dict) -> str | None:
    if pair is None:
        return None
    key = f"{pair}|{text}"
    if key in cache:
        return cache[key] or None
    from deep_translator import MyMemoryTranslator

    for attempt in range(3):
        try:
            value = MyMemoryTranslator(source="en-US", target=pair).translate(text)
            if not value or "MYMEMORY WARNING" in value.upper():
                cache[key] = ""
                return None
            cache[key] = value
            return value
        except Exception:  # noqa: BLE001 - network/quota; fall back to English
            time.sleep(1 + attempt)
    cache[key] = ""
    return None


def fill_unfinished(ts_text: str, source: str, translation: str) -> tuple[str, int]:
    """Give a translation to a message that exists but is still unfinished."""

    escaped = html.escape(source, quote=False)
    changed = 0
    for block in re.findall(r"<message>.*?</message>", ts_text, re.S):
        if f"<source>{escaped}</source>" not in block:
            continue
        if 'type="unfinished"' not in block and "<translation />" not in block:
            continue
        new_block = re.sub(
            r"<translation[^>]*/>|<translation[^>]*>.*?</translation>",
            f"<translation>{html.escape(translation, quote=False)}</translation>",
            block,
            count=1,
            flags=re.S,
        )
        ts_text = ts_text.replace(block, new_block)
        changed += 1
    return ts_text, changed


def report(ts_path: Path, template: dict) -> tuple[int, int, int]:
    """Return (missing, unfinished, translated) for the wanted strings."""

    text = ts_path.read_text(encoding="utf-8")
    blocks = re.findall(r"<message>.*?</message>", text, re.S)
    missing = unfinished = ready = 0
    for context, items in template.items():
        for source in items:
            escaped = html.escape(source, quote=False)
            found = [block for block in blocks if f"<source>{escaped}</source>" in block]
            if not found:
                missing += 1
            elif 'type="unfinished"' in found[0]:
                unfinished += 1
            else:
                ready += 1
    return missing, unfinished, ready


def insert(ts_text: str, context: str, source: str, block: str, translation: str | None) -> str:
    if f"<source>{html.escape(source, quote=False)}</source>" in ts_text:
        return ts_text
    if translation:
        block = re.sub(
            r"<translation[^>]*>.*?</translation>|<translation[^>]*/>",
            f"<translation>{html.escape(translation, quote=False)}</translation>",
            block,
            count=1,
            flags=re.S,
        )
    else:
        block = re.sub(
            r"<translation[^>]*>.*?</translation>|<translation[^>]*/>",
            '<translation type="unfinished" />',
            block,
            count=1,
            flags=re.S,
        )
    closing = f"</context>"
    marker = re.compile(
        r"(<context>\s*<name>" + re.escape(context) + r"</name>.*?)(\s*</context>)", re.S
    )
    match = marker.search(ts_text)
    if not match:
        return ts_text
    return ts_text[: match.end(1)] + "\n" + block + ts_text[match.end(1) :]


def build_template() -> dict[str, dict[str, str]]:
    """Let pylupdate6 add every current string to a throwaway copy and keep ours."""

    import shutil
    import tempfile

    folder = Path(tempfile.mkdtemp())
    copy = folder / "template.ts"
    shutil.copy(TRANSLATIONS / "ksnip_py_es.ts", copy)
    subprocess.run(
        [str(PYLUPDATE), str(REPO_ROOT / "ksnip_py"), "-ts", str(copy)],
        check=True,
        capture_output=True,
        text=True,
    )
    return message_blocks(copy.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only", default="", help="comma separated language codes")
    parser.add_argument(
        "--report",
        action="store_true",
        help="only report the state of the wanted strings per language",
    )
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument(
        "--no-compile", action="store_true", help="translate only, do not run lrelease"
    )
    parser.add_argument(
        "--max-length",
        type=int,
        default=0,
        help="only translate sources up to this length (long tooltips stay English)",
    )
    parser.add_argument("--delay", type=float, default=0.0, help="seconds between requests")
    arguments = parser.parse_args(argv)

    cache_path = arguments.cache
    cache: dict = (
        json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    )
    only = {code.strip() for code in arguments.only.split(",") if code.strip()}

    if arguments.report:
        template = build_template()
        for ts_path in sorted(TRANSLATIONS.glob("*.ts")):
            code = ts_path.stem.replace("ksnip_py_", "")
            if arguments.only and code not in {
                part.strip() for part in arguments.only.split(",") if part.strip()
            }:
                continue
            missing, unfinished, ready = report(ts_path, template)
            print(f"{code:<10} listas={ready:<3} sin traducir={unfinished:<3} faltan={missing}")
        return 0

    template = build_template()
    if not template:
        print("No reference messages found", file=sys.stderr)
        return 1
    total = sum(len(blocks) for blocks in template.values())
    print(f"{total} strings to translate in {len(list(TRANSLATIONS.glob('*.ts')))} files")

    for ts_path in sorted(TRANSLATIONS.glob("*.ts")):
        code = ts_path.stem.replace("ksnip_py_", "")
        if only and code not in only:
            continue
        pair = LANGUAGE_PAIRS.get(code, LANGUAGE_PAIRS["ckb"])
        text = ts_path.read_text(encoding="utf-8")
        added = 0
        for context, blocks in template.items():
            for source, block in sorted(blocks.items(), key=lambda item: len(item[0])):
                if f"<source>{html.escape(source, quote=False)}</source>" in text:
                    continue
                if arguments.dry_run:
                    added += 1
                    continue
                if code == "es":
                    translation = SPANISH.get(source)
                elif arguments.max_length and len(source) > arguments.max_length:
                    translation = None
                else:
                    translation = translate(source, pair, cache)
                    if arguments.delay:
                        time.sleep(arguments.delay)
                updated = insert(text, context, source, block, translation)
                if updated != text:
                    text = updated
                    added += 1
                else:
                    text, fixed = fill_unfinished(text, source, translation)
                    added += fixed
        if not arguments.dry_run and added:
            ts_path.write_text(text, encoding="utf-8", newline="\n")
        print(f"{ts_path.name:<24} +{added}")
        if not arguments.dry_run:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    if arguments.dry_run or arguments.no_compile:
        return 0

    print("Compiling the .qm files...")
    for ts_path in sorted(TRANSLATIONS.glob("*.ts")):
        qm = ts_path.with_suffix(".qm")
        result = subprocess.run(
            [str(LRELEASE), str(ts_path), "-qm", str(qm)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            print(f"lrelease failed for {ts_path.name}: {result.stderr.strip()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

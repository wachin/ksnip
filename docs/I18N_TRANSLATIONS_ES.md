# Traducciones pendientes con MyMemory (guía para retomar cada día)

Fecha de esta guía: 2026-12-04. Estado: las **8 cadenas visibles** de las nuevas
opciones OCR/Diagnóstico ya están en los 41 idiomas; quedan las **cadenas largas de
ayuda y de ajustes** (tooltips y el combo de perfil) de la mayoría de idiomas.

## Estado actual

Ejecuta siempre esto para ver dónde estamos:

```powershell
python packaging/scripts/translate_new_ocr_strings.py --report
```

Salida por idioma: `listas` (traducidas), `sin traducir` (el bloque existe pero está
vacío) y `faltan` (la cadena no está en el archivo). Resumen del 2026-12-04:

| Estado | Idiomas |
| --- | --- |
| Completos (35/35) | `ar`, `bg`, `ca`, `cs`, `da`, `de`, `el`, `es`, `fr`, `it`, `nl`, `pl`, `pt`, `pt_BR` |
| Casi (18/35) | `et` |
| Visibles sí, faltan 23 | `fi`, `fr_CA`, `gl`, `he`, `hr`, `hu`, `id`, `ja`, `ka`, `ko`, `no`, `ro`, `ru`, `si`, `sl`, `sq`, `sv`, `ta`, `tr`, `uk`, `zh_CN`, `zh_Hant` |
| Visibles sí, 23 sin traducir | `bn_BD`, `ckb`, `eu`, `fa` |

Trabajo restante: unas 23 cadenas por idioma en 27 idiomas (≈ 600 cadenas). No hay
prisa: el plan de abajo las reparte en varios días.

## Herramientas

- `python -m pip install deep-translator` (ya instalado en este equipo).
- `pylupdate6` de PyQt6 para extraer cadenas (el `pyside6-lupdate` de PySide6 está
  roto en esta instalación: falla con `__file__`).
- `lrelease` de PySide6 para compilar los `.qm`; el script lo hace solo.
- El script `packaging/scripts/translate_new_ocr_strings.py` orquesta todo.

## Comandos útiles

```powershell
# Ver el estado
python packaging/scripts/translate_new_ocr_strings.py --report

# Traducir un lote de idiomas y compilar los .qm
python packaging/scripts/translate_new_ocr_strings.py --only "fr,it,pt,pt_BR" --delay 2

# Traducir solo las cadenas cortas (si la cuota está justa)
python packaging/scripts/translate_new_ocr_strings.py --only "fr,it" --max-length 110 --delay 2

# Traducir sin compilar (y compilar después una sola vez)
python packaging/scripts/translate_new_ocr_strings.py --only "fr,it" --delay 2 --no-compile

# Solo contar lo que haría, sin tocar nada
python packaging/scripts/translate_new_ocr_strings.py --dry-run
```

- El script **rellena** los bloques que existen pero están sin traducir, así que se
  puede relanzar sin miedo: no duplica nada.
- El caché vive en `build/i18n-ocr-cache.json` (ignorado por git). Si vas a limpiar
  `build/`, cópialo antes a un sitio fijo y pásalo con
  `--cache "$env:USERPROFILE\ksnip-i18n-cache.json"` (usa el mismo `--cache` en todas
  las ejecuciones).
- Al terminar, compila los `.qm` (lo hace el script salvo con `--no-compile`).

## Cuota de MyMemory y qué hacer cuando falla

- MyMemory gratuito permite del orden de **5.000 palabras al día por IP** y unas
  **500 por petición**; las cadenas largas consumen más. Por eso conviene un lote de
  **5–6 idiomas al día**, no más.
- Si aparece `TooManyRequests` o una traducción que empieza por
  `MYMEMORY WARNING`, la cuota del día está agotada: **para**, no insistas (gastarías
  peticiones en vano). Vuelve al día siguiente; el caché conserva lo hecho.
- Google Translate (la otra opción de `deep-translator`) está bloqueado/limitado para
  esta IP; no pierdas tiempo con él.
- Con `--delay 2` se evita saturar; si hay errores sueltos, sube a `--delay 4`.

## Plan de 6 días (5–6 idiomas por día)

Marca la casilla cuando termines el día y anota la fecha real.

- [x] **Día 1 — 2026-12-05**: `fr`, `it`, `pt`, `pt_BR`, `nl`, `pl` completados.
  (Se corrigieron a mano `nl` «windsnelheidsprofiel» → «Snelheidsprofiel» y
  `pt_BR` «mecanismo de OCR» → «motor de OCR».)
  ```powershell
  python packaging/scripts/translate_new_ocr_strings.py --only "fr,it,pt,pt_BR,nl,pl" --delay 2
  ```
- [ ] **Día 2** — eslavas y nórdicas:
  ```powershell
  python packaging/scripts/translate_new_ocr_strings.py --only "ru,uk,ro,hu,sv,no" --delay 2
  ```
- [ ] **Día 3** — resto de Europa:
  ```powershell
  python packaging/scripts/translate_new_ocr_strings.py --only "fi,tr,id,he,hr,gl" --delay 2
  ```
- [ ] **Día 4** — Asia oriental y Balcanes:
  ```powershell
  python packaging/scripts/translate_new_ocr_strings.py --only "ja,ko,zh_CN,zh_Hant,sq,sl" --delay 2
  ```
- [ ] **Día 5** — las que quedan:
  ```powershell
  python packaging/scripts/translate_new_ocr_strings.py --only "fa,bn_BD,eu,et,ckb,si" --delay 2
  ```
- [ ] **Día 6** — cierre:
  ```powershell
  python packaging/scripts/translate_new_ocr_strings.py --only "ta,ka" --delay 2
  python packaging/scripts/translate_new_ocr_strings.py --report
  ```

Cuando `--report` muestre `listas=35 sin traducir=0 faltan=0` en todos, has terminado.

## Comprobar el resultado

```powershell
# La app con un idioma concreto (los .qm deben estar compilados)
ksnip-pyqt6 --language de

# Pruebas del proyecto
$env:QT_QPA_PLATFORM = "offscreen"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
python -m pytest tests_py/test_i18n.py -q
```

Abre ksnip en ese idioma y mira **Opciones → Diagnóstico** y **Configuración → OCR**:
las cadenas nuevas deben aparecer en el idioma elegido. Si alguna sigue en inglés, es
que falta su traducción (vuelve a lanzar el lote de ese idioma).

## Revisión por hablantes nativos

Las traducciones automáticas y las escritas a mano para salir del paso **deben
revisarse**. Si detectas una mala traducción, edita el `.ts` correspondiente
(`ksnip_py/translations/ksnip_py_<idioma>.ts`), busca el `<source>` y corrige el
`<translation>`, y después compila:

```powershell
python packaging/scripts/translate_new_ocr_strings.py --only <idioma> --dry-run   # ver estado
& "$env:LOCALAPPDATA\Programs\Python\Python311\Lib\site-packages\PySide6\lrelease.exe" `
    "ksnip_py/translations/ksnip_py_<idioma>.ts" -qm "ksnip_py/translations/ksnip_py_<idioma>.qm"
```

El script nunca sobrescribe una traducción ya presente, así que tus correcciones se
respetan en las siguientes ejecuciones.

## Notas

- `pylupdate6` se usa solo para generar la plantilla de mensajes; el script selecciona
  únicamente las cadenas de esta tanda (OCR, Diagnóstico y ajustes de velocidad), no
  toca el resto de la interfaz.
- Los textos de ayuda largos de los idiomas hechos a mano siguen en inglés (Qt cae al
  original); al pasar cada lote se traducen también.
- Si mañana la cuota sigue agotada, espera 24 h; no hay prisa y el trabajo no se
  pierde gracias al caché.

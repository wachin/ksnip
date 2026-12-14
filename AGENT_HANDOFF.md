# Handoff: trabajo hecho en Windows (2026-11-27/28) → continuar en Linux

> **Actualizado:** 2026-11-28. Desde la primera versión de este documento se
> añadieron el botón **Open folder** del Gestor de modelos, la sección de OCR en
> Windows del README, el arreglo de los atajos duplicados en el tema sistema, el
> arreglo del tinte que aplanaba los iconos de menú, el arreglo de la
> herramienta de texto en Windows, los iconos `open`,
> `includeCursor`, `pyqt6_linguistic_tools` y los `wayland` rediseñados, y el
> arreglo del tamaño maximizado al restaurar desde la bandeja en Windows.
> Secciones nuevas o reescritas: 2.4 (final), 2.6, 2.7, **2.8 (nueva)**, **2.9
> (nueva)**, 3 (reglas 6-10), 5 (tareas 7-8), 6, 7, 9 y 10.

Este documento resume **todo** lo que se cambió en esta máquina Windows y lo que
un agente (DeepSeek Harness) necesita saber para continuar el desarrollo en
Linux sin repetir el diagnóstico. Está escrito para leerse de principio a fin
una vez, y luego consultar secciones sueltas.

| Dato | Valor |
| --- | --- |
| Repositorio | `wachin/ksnip` (fork ksnip C++ → Python/PyQt6) |
| Rama | `master` |
| Último commit de código | ver `git log -1` (herramienta de texto, 2.ª iteración) |
| Versión del paquete | `ksnip-pyqt6 0.4.0` |
| Submódulo | `libs/pyqt6-linguistic-tools` en `b513634` = **v1.1.0** |
| Otros repos tocados | `wachin/pyqt6-linguistic-tools` (créditos, About, icono, PEP 639) |

## 1. Dejar el repo listo en Linux

```bash
git clone https://github.com/wachin/ksnip.git
cd ksnip

# Obligatorio: el submódulo trae dos motores anidados.
git submodule update --init --recursive

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e .               # aplicación y PyQt6
python -m pip install pytest             # el CI usa `python -m pytest tests_py`
# Solo para trabajar en OCR (PaddlePaddle, ~2 GB de ruedas):
# python -m pip install -e ".[ocr]"

python -m ksnip_py --smoke-test          # debe salir con código 0
python -m pytest tests_py -q             # ver la sección 8 sobre fallos esperados
```

Comprobaciones rápidas:

```bash
python -c "import ksnip_py.linguistics as l; print(l.toolkit_supported_platform())"   # False en Linux
python -c "import ksnip_py.spellcheck as s; print(s.shared_spell_checker().backend_name())"
# -> "hunspell" si el paquete hunspell y sus diccionarios están instalados, "none" si no
```

## 2. Qué se hizo, por área

### 2.1 Gestor de modelos OCR (`ksnip_py/download_manager.py`)

El diagnóstico de partida: en Windows el modelo "PaddleOCR Structure
(PP-StructureV3)" decía "Falló la instalación" sin ningún motivo, y la tarjeta
anunciaba 300 MB cuando la descarga real es ~1,8 GB.

Cambios:

- `_run_pip()` ejecuta pip capturando salida con `encoding="utf-8"`,
  `errors="replace"`, guarda el final de la salida y la escribe en el log.
- `_fail()` registra el motivo real; la tarjeta muestra
  `✗ Falló la instalación: <motivo>` y aparece un botón **Mostrar log**
  (`_on_show_log_clicked`) que abre
  `<appdata>/ksnip-pyqt6/logs/model-manager.log`
  (en Windows `%LOCALAPPDATA%\ksnip-pyqt6\logs\model-manager.log`).
- `DownloadWorker` ya no emite el texto del error como si fuera el id del modelo
  (`finished.emit(False, self._model.id)`), y comparte `self._errors` con la
  tarjeta.
- `_structure_kwargs()` usa **los mismos modelos que
  `OcrBackend._recognize_with_pp_structure`** (`PP-DocLayout_plus-L`,
  `PP-OCRv5_mobile_det/rec`, `SLANeXt_wired`, `SLANet_plus`,
  `RT-DETR-L_*_table_cell_det`), para no cachear dos juegos distintos.
- Tamaños corregidos: estructura ~1800 MB, fórmulas ~700 MB.
- Cada tarjeta instalada muestra un botón **Open folder** junto a *Reinstall*
  (`ModelCard.folder_btn`) que abre la carpeta en el gestor de archivos:
  los tres modelos OCR abren el caché de Paddle
  (`~/.paddlex/official_models`, o `~/.paddleocr` si solo existe el legado) y la
  tarjeta del script externo abre la carpeta del script configurado. La ruta se
  resuelve al pulsar (`ModelInfo.folder`), porque aparece tras instalar.
- La tarjeta de diccionarios Hunspell **se eliminó** del Gestor de modelos
  (ver 2.2).

Documentación: `docs/WINDOWS_OCR_SETUP.md` §9 (tamaños reales, que la barra no
se mueve durante la descarga, que el caché se reutiliza, y dónde está el log).

### 2.2 Corrección ortográfica (`ksnip_py/linguistics.py`, `spellcheck.py`)

Antes: `HunspellSpellChecker` invocaba el **programa** `hunspell`; en Windows no
existe, así que la corrección nunca funcionó allí.

Ahora hay dos backends y el puente decide:

- `ksnip_py/linguistics.py` (nuevo, ~300 líneas): localiza el submódulo
  `libs/pyqt6-linguistic-tools`, lo pone en `sys.path` con su bootstrap,
  crea un `LinguisticService` compartido (`create_service(namespace="ksnip-pyqt6")`),
  resuelve el locale del diccionario y expone `toolkit_available()`,
  `toolkit_error()`, `dictionary_storage_directory()`,
  `resolve_spellcheck_locale()`, `preferred_languages()`, `spelling_summary()`
  e `install_toolkit_translations()`.
- **Regla de plataforma, deliberada**: `TOOLKIT_PLATFORMS = ("win32",)`. El
  toolkit se usa **solo en Windows**; en Linux y macOS se ignora aunque el
  submódulo esté presente, y se usa `hunspell` del sistema. La comprobación
  ocurre **antes de importar** nada del toolkit.
- `ksnip_py/spellcheck.py`: `HunspellSpellChecker` pasó a `SpellChecker`, con
  selección de backend en `refresh()`:
  1. si el toolkit está disponible y hay diccionario con ortografía → `toolkit`;
  2. si no, `hunspell` del sistema;
  3. si no, `none` (silencioso: nunca marca palabras como mal escritas).
  Se conserva toda la interfaz de UI: `SpellResult`, el esquema de colores, el
  subrayado con contraste calculado y el menú contextual con hasta 8
  sugerencias.
- Nuevos helpers de módulo: `shared_spell_checker()` (singleton) y
  `reset_spell_checking()` (reconstruye el servicio y repinta los editores
  abiertos).
- Resolución de locale (`linguistics.resolve_spellcheck_locale`): coincidencia
  exacta (`es_EC`), luego otra variante del mismo idioma (`es_ES`), luego
  cualquier locale **con ortografía**. Un bundle solo-tesauro nunca tapa a uno
  de ortografía. `QLocale.system().name()` es la primera fuente del locale, y
  `locale.getdefaultlocale()` solo se usa como último recurso (está obsoleto).
- UI: `Opciones → Dictionary Download Manager…` (nuevo `dictionaries_action` en
  `main_window.py`) abre el `DictionaryDownloadManagerDialog` del toolkit con el
  catálogo de 57 idiomas. Al cerrar el diálogo se llama a
  `reset_spell_checking()`, así el diccionario recién instalado funciona sin
  reiniciar. La acción se deshabilita fuera de Windows con un tooltip que lo
  explica.
- `app.py` instala las traducciones propias del toolkit en el arranque
  (`install_toolkit_translations(app, configured_language)`).

Documentación: `docs/SPELLCHECK.md` (backends, ubicaciones, selección de idioma,
límites, notas para empaquetadores).

### 2.3 Submódulo `libs/pyqt6-linguistic-tools`

Se añadió como submódulo (con `spylls` y `pythes` anidados) y se subió a
**v1.1.0**. En ese repositorio se hizo:

- `about.py`: fuente única de créditos (nombre, correo, web, licencia, resumen y
  descripción) + `about_text_plain()` / `about_text_html()`.
- Botón **About…** en `DictionaryManagerDialog` (`_about_message_box()` y
  `show_about()`), con icono propio.
- Icono del proyecto: `icons/app.svg` + `icons/app-256.png`;
  `qt/icons.py` (`application_icon()`, `application_pixmap()`) lo carga desde
  los **bytes del paquete** (no por ruta) y arma pixmaps de 16 a 256 px.
  El diálogo hace `setWindowIcon(...)`, que es lo que evita que el About herede
  el icono de ksnip.
- `docs/assets/app.ico` multiescala (16, 24, 32, 48, 64, 128, 256) para
  instaladores; `tools/render-app-icon.py` regenera PNG e ICO desde el SVG.
- `pyproject.toml`: autor y mantenedor, `license = "GPL-3.0-only"`,
  `project.license-files`, `setuptools>=77` (PEP 639, sin avisos), URLs.
- Tests: `tests/test_about.py`, `tests/test_icons.py`, y el botón About en
  `tests/test_dictionary_manager.py`.

### 2.4 Menús: atajos duplicados (`ksnip_py/menu_style.py`)

Síntoma reportado: en tema **sistema** (estilo nativo de Windows) los atajos
salían dos veces, desfasados y solapados, y solo con acciones habilitadas.

Causa: `SolidMenu.paintEvent` repintaba **siempre** el atajo de los ítems
habilitados; el estilo nativo no está envuelto por `SolidDisabledMenuStyle` (que
es quien quita la etiqueta del búfer), así que el estilo nativo ya lo había
dibujado.

Arreglo:

- `enabled_shortcut_color(style)` devuelve color solo si el estilo es
  `SolidDisabledMenuStyle` **y** tiene `enabled_color`; en cualquier otro caso
  `SolidMenu` no repinta nada.
- El estilo registra los ítems cuyo búfer no pudo recolorear
  (`_native_shortcut_rects`, `begin_menu_paint()`, `drew_native_shortcut()`),
  para que la ruta de repliegue tampoco duplique.

Pruebas: `tests_py/test_disabled_menu_style.py` (10 en total, 6 nuevas) verifican
la decisión, que con estilo nativo `SolidMenu` renderiza idéntico a un `QMenu`,
que el estilo envuelto sí pinta el atajo, que el repliegue no duplica, y que un
icono de color no se aplana dentro de un menú teñido.

**Segundo arreglo (iconos en menús).** El estilo envuelto tiñe los ítems
habilitados de un solo color, y eso incluía el **icono**: todo icono de menú se
veía como una silueta. Con los monocolor no se notaba; con la carpeta ámbar, el
logo, el cursor o el icono del toolkit se veía una mancha negra. Ahora el estilo
deja que el estilo base dibuje los ítems habilitados **que llevan icono** (el
icono conserva su color) y registra ese rectángulo para que `SolidMenu` no
repinte un segundo atajo. Los ítems sin icono mantienen el tinte del texto y el
atajo repintado.

### 2.5 Licencia

- `LICENSE.txt` se eliminó; queda solo `LICENSE` (GPL-3.0).
- Referencias actualizadas: `pyproject.toml` (`license-files = ["LICENSE"]`),
  `.github/workflows/build.yml` (`Copy-Item "LICENSE"`) y `README.md`
  (badge y sección License).

### 2.6 Documentación y muestras

- `docs/SPELLCHECK.md` (nuevo).
- `docs/WINDOWS_OCR_SETUP.md` §9 (nuevo).
- `docs/ocr-samples/`: `tabla-ejemplo-ocr.xlsx` (28×8, acentos y símbolos),
  `README.md` con el procedimiento y la precisión medida, la captura de
  LibreOffice, `RESULTADO OCR.md` y las notas del usuario.
- `tools/make_ocr_table_sample.py`: regenera el libro con openpyxl (ojo: openpyxl
  no calcula fórmulas; hay que abrir y guardar una vez en LibreOffice).
- `README.md` (commit `4b7f86d9`): sección **OCR on Windows (works from source)**
  con los pasos del Model Manager, backends, caché y tabla de versiones
  verificadas; corrección ortográfica con el Dictionary Download Manager; tabla
  del Model Manager con los tamaños reales y sin la fila de Hunspell; Python 3.11
  o 3.12 (no 3.13); nota de que el build empaquetado no trae OCR ni ortografía;
  layout del proyecto, tabla de documentación y aviso de los fallos de test
  conocidos en Windows.
- `docs/WINDOWS_OCR_SETUP.md`: acepta 3.11 o 3.12, comandos de venv corregidos,
  espacio en disco ~5 GB y aviso que redirige al Model Manager si se trabaja
  desde fuentes.
- `CHANGELOG.md`: sección **Unreleased** con todo lo anterior.

### 2.7 Iconos de acción (`ksnip_py/icons/`, `menu_style.py`)

Contexto: los iconos son SVG por tema en `icons/light` (glifos `#4d4d4d`) e
`icons/dark` (glifos `#e6e6e6`), cargados con `_load_icon(nombre)`, que además
registra el nombre para recargarlos al cambiar de tema.

- **Abrir** usaba el icono estándar de Qt (`SP_DialogOpenButton`) teñido de un
  color, así que en el tema claro salía como una mancha negra. Ahora hay
  `open.svg` en ambos temas (página con esquina doblada, sol y montaña) y la
  acción usa `_themed_icon("document-open", "open")`.
- **Incluir el ratón en el cursor** no tenía icono: se añadió `includeCursor.svg`
  (marco de captura con el puntero dentro) en ambos temas.
- **Dictionary Download Manager…** usa `pyqt6_linguistic_tools.svg`, basado en el
  icono del toolkit y redibujado con el estilo del juego (burbuja monocroma con
  el subrayado rojo), en versión clara y oscura.
- **Esquema de ortografía ("Scheme colors")**: la fila cuya columna *fill* está más
  cerca del fondo del cuadro aporta el color de subrayado; si ese color no llega a
  3:1 de contraste con el fondo **y** con el texto, se sustituye por otro visible.
  Por eso una caja roja con texto blanco subraya en negro (5,3:1 sobre el rojo) y no
  con el blanco de la fila "Red". Al guardar la configuración el esquema se
  re-resuelve y se repinta en los editores abiertos (`refresh_spellcheck_surface`).
- **`_icon_tint_colors()`** devuelve `None` como color habilitado: los iconos
  habilitados conservan sus colores y solo el estado deshabilitado se tiñe. Antes
  el tema claro convertía en silueta los iconos de sistema (Imprimir, Vista
  previa, Salir).
- `icons/*/wayland.svg`: el usuario los redibujó fusionando disco y W en **un
  solo path** por tema. No hay que volver a tocarlos.
- `tools/render_icon_sheets.py` dibuja una hoja por tema con todos los SVG al
  tamaño de la barra, para revisar iconos nuevos o editados.
- `tests_py/test_app_icons.py` comprueba que ambos temas tienen **el mismo juego
  de nombres**, que cada SVG dibuja algo y que los iconos habilitados no se
  tiñen; `test_disabled_menu_style.py` añade la prueba de píxeles del icono de
  color dentro de un menú.

### 2.8 Ventana, bandeja y geometría (`ksnip_py/main_window.py`)

Síntoma en Windows: tras minimizar o cerrar a la bandeja, al restaurar desde el
icono la ventana volvía **maximizada pero en un recuadro pequeño**, y la opción
**Recordar tamaño y posición de la ventana de captura** no se guardaba. En Linux
no se reproducía.

Tres causas y sus arreglos:

- `show_from_tray()` llamaba `showNormal()` siempre, y en Windows ocultar la
  ventana pierde el estado maximizado, así que volvía al tamaño normal. Ahora
  `hide_to_tray()` guarda `_tray_restore_state` (maximizado/pantalla completa) y
  `show_from_tray()` reaplica `showMaximized()` / `showFullScreen()` /
  `showNormal()` según ese estado.
- `changeEvent()` ocultaba a la bandeja **durante** el minimizado nativo; Windows
  volvía a mapear la ventana. Ahora el ocultado se difiere un turno del bucle de
  eventos (`_hide_to_tray_when_settled`) y solo actúa si sigue minimizada.
- Cerrar o minimizar a la bandeja sale por `closeEvent()` sin llegar a
  `_save_ui_settings()`, así que `window/capture_geometry` nunca se escribía.
  `hide_to_tray()` llama ahora a `_persist_capture_geometry()` antes de `hide()`.

Pruebas (`tests_py/test_capture_geometry.py`, 10 en total): usan un `QSettings`
INI temporal inyectado en la ventana (sin él, Qt da `AccessError` y descarta las
escrituras, que es por lo que estas pruebas fallaban en Windows), cubren la
restauración del maximizado, la ventana normal, el envío a la bandeja al
minimizar y el guardado de la geometría al ocultar.

### 2.9 Herramienta de texto (`ksnip_py/canvas.py`)

Síntoma en Windows: la herramienta **Texto (T)** "no hacía nada". Al arrastrar
sobre la imagen aparecía el editor un instante y desaparecía sin dejar texto.

Causa: `InlineTextEditor.focusOutEvent()` aceptaba la edición ante cualquier
pérdida de foco. En Windows, justo después del clic que crea el editor, la ventana
se reactiva y el foco vuelve al **botón de la barra**, así que llegaba un
`focusOut` con `ActiveWindowFocusReason`; aceptar un texto nuevo y vacío lo
elimina (`_finish_inline_text_edit`, rama `is_new` + texto vacío → `del`).

Arreglo: si el motivo es `ActiveWindowFocusReason` y el editor está vacío, se
ignora la pérdida de foco y se vuelve a pedir el foco en el siguiente turno
(`QTimer.singleShot(0, self.setFocus)`). Los demás motivos no cambian: clic en
otro widget (`MouseFocusReason`) cierra y acepta, y un popup (menú de ortografía)
no cierra.

Uso verificado: arrastrar crea el texto; doble clic con la herramienta de
selección sobre un texto lo abre con todo seleccionado; el texto aparece en la
imagen compuesta.

**Segunda iteración: semántica de Illustrator.** `Esc` **termina la edición y
conserva el texto** (antes cancelaba, y ahí se perdía lo escrito); cancelar
requiere `Shift+Esc`. Con la herramienta Texto, hacer clic sobre un texto
existente **lo edita** (antes lo agarraba por el modo ilustrador). Además, al
cerrar la aplicación se confirman las ediciones abiertas
(`_commit_inline_text_edits`) antes de preguntar por cambios sin guardar.

**Rendimiento en Windows.** Teclear costaba ~171 ms por carácter: cada palabra
calculaba sus **sugerencias** con Spylls (~1,6 s por palabra, medido con
cProfile) aunque el resaltador solo necesite "correcta sí/no". Ahora
`SpellChecker.suggestions()` es aparte y perezoso (solo el menú contextual lo
pide, con su propia caché) y `_toolkit_result()` no sugiere nada. La carga del
diccionario (~2 s la primera vez) se lanza en segundo plano 1,5 s después de
mostrar la ventana (`prewarm_spell_checking`, una sola vez por proceso, con un
`RLock` que evita cargarlo dos veces si se teclea entretanto). Medido con
eventos directos: 171 ms → **0,9 ms por carácter** (un `QPlainTextEdit` normal
cuesta 0,18 ms).

**Tercera iteración: caja roja por defecto y el crash del cursor.** El recuadro
de texto se creaba con borde y sin relleno, así que el texto blanco se perdía
sobre la captura. Ahora `_default_fill_mode_for_tool(TEXT)` es
`BORDER_AND_FILL`, `_default_color_for_tool(TEXT)` es rojo y el color del texto
sigue en blanco: caja roja con letras blancas. Los usuarios existentes tenían
guardado `editor/tool_fill_mode/text = border_and_no_fill`, así que
`migrate_text_box_fill()` lo sustituye **una sola vez** (y solo si es el valor
viejo por defecto; una elección propia se respeta).

Y el crash que apareció al redimensionar: `_update_cursor_for_point()` usaba
`Qt.CursorStyle.SizeHorCursor`, que **no existe** en PyQt6 (es `Qt.CursorShape`).
Al pasar el puntero por los tiradores izquierdo/derecho de un texto, la excepción
en el slot hacía abortar la aplicación. Corregido, y un barrido AST de todos los
`Qt.<atributo>`, `QStyle.<atributo>`, etc. del paquete confirma que no queda
ninguno inválido.

Pruebas: `tests_py/test_text_editor.py` (15) cubren los cuatro motivos de foco,
la creación por arrastre y por clic, `Esc` que conserva el texto, `Shift+Esc`
que cancela, el clic que edita un texto existente, el fin de edición, el cursor
sobre los tiradores, los valores por defecto y la migración de la caja; las de
`Esc`, clic y cursor **fallan** con el código anterior. `tests_py/test_linguistics.py`
añade que revisar una palabra no pide sugerencias y que estas se cachean.

### 2.10 Orden de apilado (`canvas.py`, iconos `arrange*`)

Modelo: `self._items` es una lista y **el índice mayor se dibuja encima**; no hay
campo `z_order`. Todas las anotaciones (flechas, formas, texto, números, stickers,
imágenes pegadas) comparten esa lista.

Operaciones:

- `bring_selected_item_forward()` / `send_selected_item_backward()`: mueven el
  bloque seleccionado un paso. Para subir se procesa de arriba abajo y para bajar
  de abajo arriba, así los elementos no se pisan entre sí.
- `bring_selected_item_to_front()` / `send_selected_item_to_back()`: ya existían.
- `place_selected_items_in_front_of(i)` / `place_selected_items_behind(i)`:
  reconstruyen la lista alrededor del elemento de referencia.
- `reverse_selected_items()`: invierte el orden relativo; requiere 2 o más.
- Modo de referencia: `begin_order_reference("front"|"behind")` pone el cursor en
  cruz y espera un clic; `_handle_order_reference_press()` coloca la selección y
  emite `order_reference_finished`; `Esc` o un clic derecho llaman a
  `cancel_order_reference()`.

Interfaz: acciones con atajos `Ctrl+Shift+Up` (al frente), `Ctrl+Up` (adelante),
`Ctrl+Down` (atrás) y `Ctrl+Shift+Down` (al fondo), en
`Editar → Elementos de anotación` y en el submenú **Order** del clic derecho.
Los estados habilitados se calculan en `_update_actions()` con los `can_*`.

Además hay un **botón Arrange** al final de la barra principal
(`main_toolbar`, siempre visible; la de propiedades se oculta cuando no hay
herramienta de anotación). `_make_arrange_button()` monta un `QToolButton` con
`InstantPopup` y el icono compuesto `arrange.svg` (tres cuadrados apilados,
24 px de diseño pero viewBox 32 como los del autor). Nota: los
`menu-organize*.svg` de Colibre son **capturas de pantalla**, no iconos; por eso
el compuesto se dibujó aparte.

Ese menú usa `LARGE_ICON_MENU_STYLE` + `apply_large_icon_menu_style()`
(`menu_style.py`): una hoja de estilos que fija `QMenu::icon` a **32×32 px** y da
padding a `QMenu::item` (filas de ~48 px, el doble que las ~24 normales). La caja
del icono es cuadrada por construcción, así que ningún estilo puede estirar el
pixmap al alto de la fila.

Primero se probó un `QProxyStyle` que devolvía 32 px en `PM_SmallIconSize` y
crecía `CT_MenuItem`. Funcionaba aquí, pero en el equipo del autor los iconos
salían ~3,5× y deformados: con la fila más alta, algunos estilos nativos piden el
pixmap con la altura de la fila y estiran el SVG. La hoja de estilos lo impide.

Atajos: LibreOffice usa `Shift+Ctrl++`, `Ctrl++`, `Ctrl+-` y `Shift+Ctrl+-`, pero
en ksnip `Ctrl++`/`Ctrl+-` son Zoom in/out, así que se usaron las flechas (el
conflicto con los atajos del editor de texto es el mismo que ya existe con el
zoom).

Iconos: siete por tema en `icons/{light,dark}/arrange{ToFront,Forward,Backward,
ToBack,InFrontOf,Behind,Reverse}.svg`. Se **redibujaron** con el lenguaje de
Colibre (cuadrado sólido = el objeto; flecha con una o dos puntas = un paso o
hasta el extremo; sólido delante / contorno detrás para "in front of"/"behind";
dos flechas en ciclo para "reverse") sin copiar ningún SVG de LibreOffice, para no
depender de su licencia. Validados a 16, 24 y 32 px en ambos temas.

Pruebas: `tests_py/test_z_order.py` (18) cubren pasos, bloques, extremos,
"in front of"/"behind", reverse, undo, sucio, el modo de referencia con clic y
`Esc`, los atajos y que las siete acciones tienen icono.

### 2.11 Barra principal y barra de propiedades

Selección múltiple: `Ctrl`+clic y `Shift`+clic añaden o quitan un elemento
(`mousePressEvent`, rama de `Tool.SELECT`). `Reverse Order` exige dos o más.


La barra de propiedades **se construye una sola vez**
(`_build_property_toolbar_actions()`): cada grupo y su separador se añaden a la
`QToolBar` al crearse y `_render_property_toolbar()` solo cambia su visibilidad
(acción + `widget.setVisible()`). Antes se hacía `clear()` + `addWidget()` en cada
cambio de herramienta, lo que hacía parpadear la barra y dejaba "sombras" de los
menús; además así el cambio de herramienta es instantáneo.

La **barra de propiedades** (la de debajo) usa `_PROPERTY_ICON_SIZE = 22` y
`_PROPERTY_CONTROL_HEIGHT = 28`; con eso mide 38 px de alto, igual que la barra
principal. Las etiquetas de esa barra se crean con `_property_icon_label()` (pixmap
de 22 px) y los controles con esas constantes; los botones con icono
(`fill_mode_button`, `sticker_picker_button`, `shadow_state_button`,
`bold`/`italic`/`underline`) fijan su `iconSize` a la constante. El *swatch* de
color de `_sync_property_color_buttons()` también usa la constante en su
stylesheet (antes 22 px fijos), si no el cuadro se quedaba pequeño. Con la
herramienta Texto la barra necesita ~750 px: si la ventana es más estrecha, Qt
añade el botón de desbordamiento (») como siempre.

`_build_toolbar()` crea la barra con `ToolButtonTextBesideIcon`, pero **Guardar,
Copiar, Deshacer y Rehacer** se dibujan solo con icono: `_make_actions_icon_only()`
cambia el estilo de esos cuatro botones (no el de la barra) para no perder el
texto de «New», «Crop» y «Cut». Los tooltips los rellena
`_refresh_shortcut_tooltips()` con el texto y el atajo, así que un botón sin
etiqueta sigue explicándose al pasar el ratón.

### 2.12 Color de las figuras y rendimiento del lienzo

- El color de un Rectángulo o Elipse es `item.color` (el `fill_color` existe pero
  no se pinta: `_brush_for_item()` usa `item.color`). Al dibujar, la figura queda
  seleccionada; `_apply_selected_color()` aplicaba el color solo con la
  herramienta Selección, así que cambiar de color "no hacía nada". Ahora aplica
  también si `selection_matches_tool()` (la selección es del tipo de la
  herramienta activa).
- Paleta (`color_picker.py`): los 8 colores sólidos y los 4 translúcidos (alfa 100)
  son el diseño heredado de ksnip/KColorPicker y las pruebas lo fijan. Lo que
  estaba mal era el dibujo: el damero se pintaba como 2×2 cuadrantes gigantes y
  parecía un color roto. Ahora es un damero fino (celdas de ~1/4 del ancho) y el
  botón de color personalizado usa un icono de cuatro cuadrantes en vez de "…"
  (que según la fuente salía como un cuadro vacío).
- Rendimiento: `_refresh()` reescalaba **toda** la imagen en cada movimiento del
  ratón. Ahora `_display_cache_pixmap` guarda el fondo ya escalado (clave: cacheKey
  de la imagen, efecto y zoom) y cada repintado solo lo copia y dibuja los
  elementos: 4,9 ms → 1,7 ms por cuadro en 1366×705. Se probó además agrupar los
  repintados con un `QTimer(0)`, pero rompía la prueba de "sin estelas" de la
  rotación (el pixmap mostrado quedaba un turno por detrás), así que se descartó.
- **Arrastrar era lentísimo (303 ms por paso) aunque el repintado costara 2 ms**:
  `_mark_dirty()` emite `changed` y `changed` está conectado a `_update_actions`,
  `_sync_tab_title` y `_sync_item_controls`, que reconstruyen media interfaz. Ahora
  `_mark_dirty(notify=False)` se usa durante el arrastre y `_notify_drag_finished()`
  emite `changed` una sola vez al soltar (rama de SELECT y de herramientas de
  dibujo). Medido: 303 ms → 2,5 ms por paso.
- `_draw_item_preview()` no clona el elemento cuando el zoom es 100 %: con 30
  elementos, un repintado baja de 9,0 a 5,5 ms. A otros zooms el clon sigue
  haciendo falta (es lo que escala las coordenadas).

### 2.13 Selección múltiple y redimensionado en grupo

Con dos o más elementos seleccionados se dibuja **una caja** con ocho tiradores
(`selection_bounds()`, `_group_handle_points()`, `_draw_group_selection()`), y
arrastrar un tirador reescala todo el grupo (`_begin_group_resize()`,
`_drag_group_resize()`, `_finish_group_resize()`). Cada elemento conserva su marco
discontinuo, como en Inkscape; LibreOffice solo dibuja la caja.

Decisiones:

- La caja sale de la **geometría real** de los elementos (`_item_geometry_rect()`),
  no de `bounds()`: `bounds()` añade el margen del trazo, y al anclar la escala en
  esa caja el lado opuesto se desplazaba unos píxeles al crecer.
- El **grosor del trazo no se escala** (es estilo); `arrow_head_size` y
  `font_point_size` sí crecen con el promedio de `sx`/`sy`. Los números con
  `fixed_size` mantienen su insignia.
- `Shift` al arrastrar una esquina conserva la proporción; sin `Shift` el
  redimensionado es libre. Es compatible con `Shift`+clic de la selección porque
  la selección se decide al pulsar y la restricción al mover.
- El undo se arma con `_arm_drag_undo()` en la pulsación y se confirma con
  `_commit_drag_undo()` en el primer movimiento: un solo paso deshace el gesto.
- `Shift`/`Ctrl`+clic añaden a la selección **también con las herramientas de
  dibujo** (rama de `_illustrator_grab`): antes solo funcionaba con la flecha y la
  caja no llegaba a aparecer mientras se dibujaba. Los tiradores del grupo se
  comprueban antes de la rama de herramienta, así que también se puede
  redimensionar sin cambiar a la flecha.
- `_update_actions()` avisa en la barra de estado con «N elements selected» cuando
  cambia el número de seleccionados, para saber que la selección múltiple está
  activa.

### 2.14 Modo de relleno (desplegable)

El botón de relleno de la barra de propiedades abre un menú (`fill_mode_menu`) en
vez de ir rotando: acciones marcables con los iconos `fillType_borderAndFill`,
`fillType_borderAndNoFill` y `fillType_noBorderAndNoFill` (están en
`icons/kimageannotator/<variante>/` y `_load_icon()` ya los busca ahí).
`_update_fill_mode_popup()` pone el menú (`InstantPopup`) en **cualquier herramienta
con más de un modo** (Texto y Número: 3; Rectángulo, Elipse y Texto con flecha: 2);
las tres acciones existen siempre y se ocultan las que la herramienta no usa, así
que un solo menú sirve para todas. `_cycle_fill_mode()` queda para herramientas de
un solo modo y sale si hay menú. `_choose_fill_mode()` cambia el índice del
`QComboBox` oculto, que dispara `_apply_fill_mode()`: aplica al elemento
seleccionado si la selección es del tipo de la herramienta activa (antes solo con
la flecha) y guarda el predeterminado.

El menú usa `apply_large_icon_menu_style(menu, padding=4)`: solo baja el
relleno vertical (filas de 48 → 40 px), los iconos siguen a 32 px y la fuente no
cambia. Si se quiere aún más junto, bajar `padding` a 2 deja filas de 36 px. El
**menú de Arrange** usa el mismo `padding=4` en `_make_arrange_button()` para que
los dos desplegables tengan el mismo ritmo.

**Un `QMenu` con hoja de estilo no pinta su columna de check** (`QMenu::indicator`
con `image:` no dibuja nada aunque se le dé `subcontrol-position`), así que el modo
activo lleva una **insignia de check dibujada sobre el icono**
(`_fill_mode_action_icon()`): círculo azul #1c7ed6 con el check blanco, en un pixmap
2× para que no se vea borroso en pantallas HiDPI. El icono del botón sigue siendo el
del modo (`_sync_fill_mode_button()`); al cambiar de tema se rehacen las insignias.

### 2.15 Sesión de mejoras: color, rendimiento, selección, barras y relleno

Resumen de lo hecho después de §2.14, con los commits que lo contienen.

| Tema | Qué se arregló | Commit |
| --- | --- | --- |
| Color de figuras | Cambiar el color con Rectángulo/Elipse activa ahora repinta la figura recién dibujada (antes solo se aplicaba con la flecha) | `d37bd908` |
| Paleta de colores | Los 4 translúcidos se pintaban como un damero 2×2 (parecían colores rotos): ahora es un damero fino. El botón de color personalizado ya no muestra "…" sino un swatch de cuatro cuadrantes | `d37bd908` |
| Repintado | `_display_cache_pixmap` guarda el fondo escalado (imagen + efecto + zoom): 4,9 → 1,7 ms por cuadro en 1366×705 | `d37bd908` |
| Arrastre | `_mark_dirty(notify=False)` durante el gesto y un solo `changed` al soltar: **303 → 2,5–4,5 ms por paso** | `a7caba3c` |
| Repintado con muchos elementos | A 100 % de zoom no se clona cada elemento: con 30 anotaciones, 9,0 → 5,5 ms | `0fd736b5` |
| Selección múltiple | Caja única con 8 tiradores, cada elemento conserva su marco (estilo Inkscape), `Shift` en esquina mantiene proporción, un solo `Ctrl+Z` | `8e1a8f3c` |
| `Shift`+clic | También con las herramientas de dibujo (antes solo con la flecha, así que la caja no llegaba a aparecer mientras se dibujaba); los tiradores del grupo funcionan con cualquier herramienta | `267b16be` |
| Barra de propiedades | Iconos de 22 px y controles de 28 px (`_PROPERTY_ICON_SIZE`, `_PROPERTY_CONTROL_HEIGHT`): 38 px de alto, igual que la principal | `eebbaf78` |
| Modo de relleno | Desplegable con los iconos `fillType_*` y marca de check dibujada sobre el icono activo | `d862abca` |
| Interlineado de menús | Filas de 40 px (`padding=4`) en el menú de relleno y en el de Arrange, sin tocar iconos (32 px) ni fuente | `f27e772c`, `5ea33f08` |
| Relleno en más herramientas | Rectángulo, Elipse, Número y Texto con flecha usan el mismo desplegable (2 o 3 opciones según la herramienta) | `e4f8bd8b` |

Detalles que conviene recordar:

- El color de una figura es `item.color`; el relleno se pinta con él y `fill_color`
  no se usa al dibujar.
- Un `QMenu` con hoja de estilo **no pinta la columna de check**; la marca del modo
  activo va dibujada sobre el icono (ver §2.14).
- La caja de selección múltiple se calcula sobre la geometría real
  (`_item_geometry_rect()`), no sobre `bounds()`, para que el lado opuesto no derive
  al escalar.
- El grosor del trazo no se escala al redimensionar un grupo; el texto y las
  cabezas de flecha sí.

### 2.18 Release workflow (single flat SHA256SUMS.txt) — 2026-12-01

- `.github/workflows/build.yml` builds the `.deb`, the AppImage, the macOS ZIP, the
  Windows portable ZIP (Nuitka) and the Windows installer (NSIS), and now has a
  `release` job (`needs:` all five) that runs on a `v*` tag or on a manual run whose
  `tag` input is set (empty input = build only).
- The release job downloads every artifact with `actions/download-artifact@v4`
  (`path: artifacts`, `merge-multiple: true`), writes
  `sha256sum -- * | tee SHA256SUMS.txt` with `working-directory: artifacts` and
  publishes `files: artifacts/*` with `softprops/action-gh-release@v2`.
- **Never** write or upload a `SHA256SUMS.txt` from a build job: flattening would
  overwrite the copies and each one would describe only one platform.
- The executable names are distinct on purpose, so flattening cannot overwrite:
  `ksnip-pyqt6_<version>_all.deb`, `ksnip-pyqt6-<v>-x86_64.AppImage`,
  `ksnip-pyqt6-<v>-macOS-<arch>.zip`, `ksnip-pyqt6-<v>-Windows-x64-portable.zip`,
  `ksnip-pyqt6-<v>-Windows-x64-setup.exe`. A test asserts these patterns.
- `tests_py/test_ci_release.py` (8 tests) checks the workflow strings, the flat
  download, the job `needs`, the tag-only condition, the manual tag input, the
  distinct names, and runs the real `sha256sum -- * | tee SHA256SUMS.txt` pipeline in
  a temporary folder (finds Git's `sha256sum`/`bash` on Windows), verifying that the
  names are bare and that `sha256sum -c` passes.
- Background: `8vo/checksums-github-actions/entrada.md` (VectorCraft / repo2txt
  pattern). Manual run example: *Actions → Build packages → Run workflow* with
  `tag: v0.3.0` publishes that release.
- **VirusTotal**: the report of a build goes in the **release notes**, never in the
  workflow (the hash changes with every build). `v0.3.0` includes the report of the
  installer (`bd2032f4…`, 0/67) and the published file was checked to have that exact
  hash. If the workflow runs again for the same tag it rewrites the notes, so the
  VirusTotal section has to be added again.
- **Published `v0.3.0`** (2026-12-01), tag commit `0f05f67d`: release with the `.deb`
  (+ `.buildinfo`/`.changes`), the AppImage, the macOS ZIP, the Windows portable ZIP,
  the Windows installer and `SHA256SUMS.txt` with bare names (`sha256sum -c` works).
- **Trap**: the first `v0.3.0` attempt failed at the Windows job because
  `packaging/scripts/build-windows-portable.ps1` copied `LICENSE.txt` after the
  licence was renamed to `LICENSE`. The script now picks the first licence it finds
  among `LICENSE`, `LICENSE.txt`, `LICENSE.md` and `COPYING`, and
  `test_ci_release.py` reads every root file the packaging scripts reference and
  fails if one is missing. The tag was moved to the fix commit and re-pushed
  (`git push --force origin v0.3.0`) because no release had been published yet.

## 2.21 Linux OCR speed experiment (RapidOCR via the plugin) — 2026-12-14

Rama: `experiment/linux-ocr-speed` en `ksnip` y en `ksnip-pyqt6-ocr` (sin fusionar).

- **Add-on `ksnip-pyqt6-ocr` 0.2.0** (rama `experiment/linux-ocr-speed`): nuevo
  motor RapidOCR instalado con `pip install --target` en
  `${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-deps` (sin venv; el
  Python del sistema no se toca). Launcher `ksnip-ocr-rapid` con `PYTHONPATH` y
  `KSNIP_OCR_MODELS`; runner `rapidocr_runner.py` que usa
  `ksnip_py.ocr_rapidocr` (lee `ocr/rapidocr_language` y `ocr/rapidocr_speed`
  de la configuración). El Model Manager añade botones **Install RapidOCR**,
  **Download OCR models** (modelos fijados por URL+SHA-256, incluido SLANet+),
  **Use RapidOCR** y **Remove RapidOCR**; los modelos van a
  `.../ksnip-pyqt6/ocr-models`. `configure_script` prefiere RapidOCR; se
  mantiene PaddleOCR con su venv. Entry point nuevo `ocr`; se fija el pin
  `ksnip-pyqt6>=0.5.0,<0.6`.
- **Core**: el Model Manager ya no ofrece tarjetas Paddle ni ejecuta `pip` (las
  tarjetas RapidOCR de estado y el script externo se mantienen; en un `.deb`
  RapidOCR no es importable y no hay descargas). Backend por defecto `script`
  si PaddleOCR no es importable; las entradas Paddle de Ajustes solo aparecen si
  PaddleOCR ya es importable; los mensajes ya no dicen «pip install». La acción
  **OCR Text Recognition (tables + Markdown)** está disponible cuando el plugin
  configuró `ocr/structure_script_path` y se delega el modo Markdown/HTML al
  Script. `configure_script_table` no existe: el backend `paddleocr_structure`
  con `structure_script_path` llama al runner en modo Markdown.
- **Documentación**: `docs/PYPI_PACKAGES_IN_DEBIAN.md` y `..._ES.md` (guía para
  el blog en español), README y `docs/OCR_PLUGIN_ARCHITECTURE.md` actualizados.
- **Pendiente para publicar**: subir ambos repos, versión del core (0.5.1/0.6.0)
  y del add-on (0.2.0), `.deb` del add-on, medir tiempos en Debian 13
  (`samples/ocr-text`, `samples/ocr-tables`), traducir las cadenas nuevas del
  add-on a los 41 idiomas, y fusionar las ramas.
- Pruebas locales: `tests_py` 524 pasan (18 fallos preexistentes de Windows),
  `ksnip-pyqt6-ocr/tests` 19 pasan.

## 2.20 Optional Windows OCR build (RapidOCR) — 2026-12-04

- The Windows executables have no Python/pip, so PaddleOCR cannot be installed there.
  A second, optional variant ships **RapidOCR** (ONNX Runtime) with pinned models:
  PP-OCRv6 Medium detector and recogniser (Latin scripts, Chinese, Japanese) plus
  PP-OCRv5 recognition models for Korean, Cyrillic, Arabic, Devanagari, Greek, Thai
  and Slavic. `ksnip_py/ocr_rapidocr.py` holds the manifest (URL + SHA-256) and the
  engines; `packaging/scripts/fetch_ocr_models.py` downloads and verifies them. The
  rapidocr wheel also bundles the **PP-OCRv6 small** detector and recogniser
  (29.7 MB, ~25 MB compressed); the build now keeps them (`-NoSmallModels` drops
  them) because they power the default profiles.
- Table recognition uses **RapidTable** (SLANet+) with the OCR boxes of the shared
  engine (`use_ocr=False` + `ocr_results`, no second RapidOCR instance);
  `ksnip_py/table_markdown.py` converts the HTML to GitHub-flavoured Markdown,
  materialising colspan/rowspan slots and dropping the empty rows the model wraps
  around a table.
- Artifacts: `...-Windows-x64-OCR-portable.zip` (321.4 MB) and
  `...-Windows-x64-OCR-setup.exe` (321.7 MB) with the small models included; the
  size target is **350 MB** (it was 300 MB). The plain build keeps hiding the model
  manager and the PaddleOCR backends. The NSIS installer takes `APP_SUFFIX` so both
  installers live side by side. The OCR Nuitka job takes ~30-40 min in CI; the build
  smoke test fails if the engine, the models or the table model are missing
  (`--smoke-test` prints `OCR engine …; OCR available: …; tables: …`).
- Menu: in the OCR build *Options* shows four entries with the measured values,
  the small ones marked with an arrow as the recommendation: *Text OCR (small model,
  1-4 s, accuracy 0.99, weaker on symbols)*, *Text OCR (large model, 33-105 s,
  accuracy 0.99-1.0)*, *Tables + Markdown (small model, 3-5 s, accuracy 0.99, weaker
  on symbols)* and *Tables + Markdown (large model, 66-80 s, accuracy 1.0)*. The
  actions pass `rapidocr_models` through `OcrOptions`; without the integrated engine
  (Linux, plain Windows build) the classic entries stay and the large ones are hidden.
- Profiles: `balanced` (default, 1280 px) and `fast` (960 px) use the small models;
  `accurate` (736 px, `min`) keeps Medium. The pre-warm builds the engine three
  seconds after start-up (`ocr/prewarm`).
- **Accuracy caveat**: on ordinary Latin text and clean tables the small models lose
  at most one point, but on symbol-heavy content they are clearly worse. On the
  symbols sample the large model produced 516 characters and the small one 481,
  losing the ñ, the ü, several diacritics and the spaces inside the cells (the
  cell-by-cell table is in `docs/ocr-performance-windows.md`).
- Samples: `samples/ocr-tables/` (clean + symbols spreadsheets, Spanish and English,
  `.xlsx`, generator scripts and expected Markdown) and `samples/ocr-text/` (normal,
  hard-to-read and English pages with their ground truth). Rendered with LibreOffice's
  native PNG export (96 DPI, upscaled ×2): a PDF at 220 DPI made the table model
  merge rows/columns.
- Speed work: the stage breakdown showed recognition as 67-78 % of the time and the
  CPU at 37-48 %; ONNX threads help at most 20 % (not enabled). Small models are
  93-96 % faster. `tests_py/test_ocr_performance.py` (`KSNIP_OCR_PERF=1`) and
  `packaging/scripts/measure_ocr.py` (stages, profiles, models, threads) write the
  numbers to `build/`; `--ocr-self-test`, `--ocr-self-test-table`,
  `--ocr-self-test-profile` and `--ocr-self-test-models` do the same against a
  packaged build. All of it is in `docs/ocr-performance-windows.md`.

## 2.19 Windows build ships the linguistic toolkit — 2026-12-01

- The 0.3.0 Windows portable ZIP and installer lacked `pyqt6-linguistic-tools`
  because the app only looked for the submodule under `libs/`, which a packaged
  build does not contain. `Options > Dictionary Download Manager…` stayed disabled.
- `ksnip_py/linguistics.py` now tries `import pyqt6_linguistic_tools` first and only
  falls back to `libs/pyqt6-linguistic-tools` (plus its bootstrap) in a checkout, so
  the same code works installed or vendored.
- `packaging/scripts/build-windows-portable.ps1` installs the submodule with
  `python -m pip install --no-deps --force-reinstall` and passes
  `--include-package=pyqt6_linguistic_tools`, `--include-package=spylls`,
  `--include-package=pythes` and `--include-package-data=pyqt6_linguistic_tools`
  (the last one ships `data/dictionaries.json`, the icons and the `.qm` files: the
  toolkit reads them through `importlib.resources`). The job also checks out the
  submodules recursively.
- `--smoke-test` prints `linguistic toolkit available (ok); dictionary manager
  enabled: True`, and the build **fails** when that line is missing, so a release
  cannot ship without the manager again.
- Published `v0.3.1` (tag `5d4eef47`). Verified by downloading the published
  portable ZIP and running `ksnip-pyqt6.exe --smoke-test`: the toolkit imports and
  the action is enabled.
- Local trap: this machine's `pytest-qt` fails at startup with
  `DLL load failed while importing QtCore` (PyQt6 6.9.0 with PyQt6-Qt6 6.9.2); run
  the suite with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` here. CI does not install
  `pytest-qt`, so it is unaffected.

## 2.17 Mirroring (Flip) — 2026-12-01

- `AnnotationCanvas.mirror_selected_items("horizontal" | "vertical")` flips the
  selection about the centre of the union of `_mirror_bounds()` (the callout tail is
  part of the bounds, so the shape flips in place). It mirrors `start`, `end`,
  `points`, the `tail`, the raster of image items (`QImage.mirrored`) and adjusts the
  rotation. One undo snapshot, `_mark_dirty()` once.
- `MainWindow.mirror_selected_items()` mirrors the selection and falls back to
  `canvas.flip_image()` when nothing is selected, with a status message.
- Actions `mirror_horizontal_action` / `mirror_vertical_action`
  (`mirrorHorizontal` / `mirrorVertical` icons in `icons/{light,dark}`), icon-only at
  the end of the main toolbar and in the Edit menu; the crop action is icon-only too
  now (`_make_actions_icon_only`), its tooltip keeps the name.
- The icons are **the user's own monochrome design** (`mirroring_monocromo/`,
  GPL-3.0-or-later, Copyright (C) 2026 Washington (wachin)), copied as
  `mirrorHorizontal.svg` (`mirror.svg`) and `mirrorVertical.svg`
  (`mirrorvert.svg`). Only the `viewBox` was re-framed
  (`2.2 4.65 27.5 27.5` / `4.65 2.2 27.5 27.5`) so the art is centred and fills the
  same space as the neighbouring icons; the paths are untouched. Never copy the
  LibreOffice SVGs (MPL-2.0).
- New strings translated in `ksnip_py_es.ts/.qm`: Voltear horizontalmente / Voltear
  verticalmente / Anotaciones seleccionadas volteadas.
- Tests: `tests_py/test_mirror.py` (arrows, pens, callout tails, image pixels, group
  mirror, toolbar buttons, icon-only crop, selection vs image).

## 2.16 Callouts (bocadillos)

La herramienta **Callout** (`Tool.CALLOUT`, atajo `Q`) vive en la barra izquierda
como un grupo con desplegable, igual que Arrange: el botón principal muestra la
variante activa y el menú ofrece las tres formas.

- Solo tres estilos: `rectangular`, `round` y `cloud` (`CALLOUT_STYLES`). Los
  `line-callout-1/2/3` de LibreOffice se descartaron porque en una herramienta de
  capturas no aportan frente a la cola triangular.
- Iconos en `icons/kimageannotator/{light,dark}/`: `calloutshapes` (maestro, el
  del README de LibreOffice), `calloutRectangular`, `calloutRound` y
  `calloutCloud`, dibujados desde cero (misma geometría que el lienzo, sin copiar
  el SVG de Colibre).
- El elemento guarda `callout_style` y `tail` (punta de la cola) en `OverlayItem`;
  el bocadillo son `start`/`end` y se dibuja con `_draw_callout()` (rect, rect
  redondeado o nube de círculos unidos). `_handle_points()` añade un tirador
  `tail`; `_resize_item()` mueve la punta con él.
- El texto se edita en línea (`_is_text_like()` incluye `CALLOUT`), pero
  `_finish_inline_text_edit()` **no** agranda el bocadillo al escribir (solo
  aplica a `TEXT`). Cancelar o dejar vacío un callout nuevo conserva la forma.
- Elegir una variante en el desplegable aplica también al callout seleccionado
  (`apply_callout_style_to_selected_item()`, con undo) y se persiste en
  `editor/callout_style`.
- Se serializa en los proyectos `.ksnip` (`callout_style`, `tail`) y se exporta a
  SVG (`project_io.export_svg()`, con el polígono de la cola).
- **Aspecto por defecto de cómic**: borde negro, relleno blanco y texto negro.
  `_draw_callout()` rellena con `item.fill_color` (si existe) y dibuja el borde con
  `item.color`, así el botón "Stroke color" cambia solo el contorno; el relleno
  blanco se fija en `_build_drag_item()`. `_default_color_for_tool(CALLOUT)` y
  `_stored_text_color_for_tool(CALLOUT)` devuelven negro.
- **La cola se ancla dentro del bocadillo**: `callout_tail_polygon()` mueve la base
  `inset` px hacia el centro (12 % del lado menor). Sin eso, la nube dejaba la cola
  flotando porque su contorno se hunde entre los bultos.
- **Módulo reutilizable `ksnip_py/callout.py`**: `CalloutStyle`, `CalloutBubble`
  (rect + tail + estilo) con `bubble_path()`, `tail_polygon()`, `fit_text()`,
  `required_size()`, `hit_test()` y `paint()`, más `paint_callout()` para el caso
  suelto. Solo depende de PyQt6: no importa nada de ksnip, así que se puede copiar a
  otro proyecto. El canvas solo envuelve: `OverlayItem.callout_bubble()` construye
  el objeto y `_draw_callout()` delega en `paint()`.
- **La punta acompaña al crecimiento**: `_keep_callout_tail_outside(item, previous)`
  se llama tras cada reajuste (`_fit_callout_to_text`) y cada crecimiento del editor
  (`_grow_callout_for_editor`). Conserva la dirección centro→punta y el hueco que
  había entre la punta y el borde, así que cuando el globo crece hacia abajo la punta
  baja con él y nunca queda dentro de la forma.
- **El tope del crecimiento es el ancho dibujado, guardado en el elemento**:
  `OverlayItem.callout_base_width` (0 en proyectos viejos, con reserva al tamaño de
  la edición). `_fit_callout_to_text()` calcula `max_width = 1.6 × callout_base_width`,
  así que **reabrir el editor no agranda nada**; además `_start_inline_text_edit()`
  ya **no reajusta** el callout al abrir (el texto ya cabe), y solo se ajusta cuando
  el usuario cambia el texto. `callout_base_width` se guarda en el proyecto y en
  `clone()`.
- **El crecimiento tiene tope y proporción**: `_fit_callout_to_text()` limita el
  ancho a **1,6 × el ancho dibujado** (`cap_reference`), sin suelos absolutos: un
  globo pequeño ya no salta a 240 px. En la nube, `required_size()` impone
  `alto >= 0,5 × ancho` (`CALLOUT_CLOUD_MIN_ASPECT`) para que no se aplaste y pierda
  los bultos. Al terminar la edición se vuelve a ajustar con el tamaño actual como
  suelo y el dibujado como referencia del tope, así que **el tamaño no cambia al
  pulsar Esc**.
- **El editor no se desplaza al crecer**: la causa real era que la caja medía el
  texto con el ancho del bocadillo, pero el `QPlainTextEdit` tiene relleno interno:
  al envolver una palabra más, la caja quedaba una línea corta y Qt desplazaba el
  principio. Ahora el editor no lleva relleno (`padding: 0`), `_callout_editor_rect()`
  mide con `inner.width() - 4`, `_grow_callout_for_editor()` agranda el bocadillo si
  el documento sigue desbordando (según el máximo real de la barra) y
  `_keep_editor_at_the_top()` deja la barra en 0, con un `QTimer.singleShot(0, ...)`
  que la vuelve a poner en 0 después del reajuste de Qt (era 1 px). Si de verdad no
  cabe, `ensureCursorVisible()`.
- **Comprobarlo con tecleo real**: `QTest.keyClicks` (solo ASCII: falla con acentos)
  y leer `verticalScrollBar().value()` tras cada carácter; con `setPlainText` no se
  reproduce el desplazamiento que hace Qt al seguir al cursor.
- **Esc vuelve a Selección aunque no se haya tocado el texto**:
  `_finish_callout_edit_and_select()` comprobaba el valor que devuelve
  `_finish_inline_text_edit()`, que es `False` cuando el texto no cambió (cierra el
  editor y sale antes). Resultado: el editor se cerraba pero la herramienta seguía
  en Callout y al pulsar el globo volvía a abrirse. Ahora basta con que hubiera un
  editor abierto (`had_editor`) para emitir `select_tool_requested`.
- **Esc funciona aunque el editor pierda el foco**: además de la señal `escaped`
  del editor, `AnnotationCanvas.keyPressEvent()` y `MainWindow.keyPressEvent()`
  llaman a `finish_inline_text_edit()` cuando hay un editor abierto, y
  `_start_inline_text_edit()` vuelve a darle el foco con
  `QTimer.singleShot(0, editor.setFocus)` tras `activateWindow()` (el caso del menú
  contextual). Si no, `Esc` se perdía y había que pulsar la herramienta Selección.
- **Esc sale del callout y vuelve a Selección**: `InlineTextEditor.escaped` se emite
  antes de `accepted`; `_finish_callout_edit_and_select()` cierra la edición y, si el
  elemento era un callout, emite `select_tool_requested` para poder moverlo.
  `Shift+Esc` sigue cancelando.
- **Menú contextual con "Editar texto"**: `contextMenuEvent()` selecciona el
  elemento y delega en `_build_item_context_menu(item)` (separable para las
  pruebas). El "Editar texto" aparece para **cualquier elemento de texto**, incluido
  el callout, y la edición se lanza con `QTimer.singleShot(0, ...)` para que el menú
  se cierre antes de abrir el editor (si no, el editor nace sin foco).
- **El punto de soltada es la punta de la cola**:
  `_callout_geometry_from_drag(start, end)` reparte el arrastre entre bocadillo y
  cola. El último tramo (26 % de la diagonal, acotado a 28–130 px y como máximo la
  mitad del arrastre) es la cola; el bocadillo se ancla en la esquina de pulsación y
  la punta queda exactamente en el punto donde se suelta el ratón. Si el arrastre es
  muy pequeño (< 40×30 el bocadillo) se mantiene el rectángulo completo y la cola
  cae hacia abajo desde el centro. La vista previa usa la misma función, así que lo
  que se ve al arrastrar es lo que queda.
- **La nube es un globo de pensamiento**: `CalloutBubble.bubble_path()` une 9
  círculos de radio variado alrededor del rectángulo (bordes redondeados de verdad)
  y `tail_circles()` devuelve las tres burbujitas que van del borde al tip, cada vez
  más pequeñas (radios 1.0 / 0.7 / 0.46 del máximo, acotados a la longitud de la
  cola). `paint()` dibuja las burbujitas antes de la nube para que se fundan con el
  borde; la vista previa y el export SVG las dibujan también (círculos, no polígono).
- **Área de texto por forma**: `CalloutBubble.text_margins()` añade margen extra en
  la nube (16 % del ancho, 18 % del alto) y en el redondeado (según el radio), y
  `inner_rect()`, `required_size()` y `fit_text()` usan esa misma área: el texto se
  queda dentro de la forma, se envuelve con el ancho real disponible y el bocadillo
  crece en alto cuando no entra. El editor en línea usa los mismos márgenes
  (`_callout_editor_rect()`).
- **El icono `calloutCloud.svg`** se redibujó con la nube de bultos y las tres
  burbujitas, para que la barra muestre la misma forma que se dibuja.
- **Vista previa al arrastrar**: `_refresh()` dibuja la silueta del callout
  (contorno del bocadillo según el estilo + los dos lados de la cola, sin la base)
  con el mismo bolígrafo que el resto de herramientas. Hay que incluir
  `Tool.CALLOUT` en la **lista externa** del bloque de vista previa; si solo se
  añade al `elif` interno no se dibuja nada.
- **El tirador de la cola se agarra con la herramienta Callout activa**: la punta
  es un vértice del polígono de la cola y `_find_item_at()` no la ve, así que la
  pulsación comprueba los tiradores del elemento seleccionado **antes** de abrir el
  editor de texto; si no, se empezaba a dibujar otro callout.
- **El bocadillo crece al escribir**: `_autosize_inline_text_item()` llama a
  `_fit_callout_to_text()`, que usa `fit_text(minimum=<rect dibujado>)`: crece en
  ancho hasta 520 px y luego en alto, y **nunca** se hace menor que lo dibujado.
- **El editor es transparente y centrado**: `_sync_callout_editor_style()` deja el
  `QPlainTextEdit` y su viewport con `background: transparent`, alinea el texto al
  centro con `document().defaultTextOption()` (QPlainTextEdit no tiene
  `setAlignment`) y `_callout_editor_rect()` centra la caja de edición en el
  bocadillo.
- **No reestilizar el editor en cada repintado**: hacerlo vuelve a lanzar el
  resaltado ortográfico, que emite `textChanged` y reentra en
  `_autosize_inline_text_item()` (bucle infinito que terminaba en `RecursionError`).
  `_sync_inline_text_editor_style()` compara una firma del estilo y solo aplica
  cuando cambia.
- **Traducciones**: las cadenas nuevas están en `ksnip_py/translations/ksnip_py_es.ts`
  y el `.qm` se regeneró con `lrelease` (Qt6). En español: "Globo de texto", "Globo
  rectangular", "Globo redondeado", "Globo de nube".

## 3. Decisiones que no se deben revertir

1. **Toolkit solo en Windows.** No "arreglar" Linux habilitando el toolkit: la
   decisión es explícita y evita un segundo almacén de diccionarios junto al del
   sistema. Si algún día se quiere cambiar, hay que actualizar
   `TOOLKIT_PLATFORMS`, `docs/SPELLCHECK.md` y las pruebas.
2. **La `.deb` no debe incluir `libs/` ni ejecutar pip.** El corte por
   plataforma ocurre antes de importar, así que el paquete funciona sin el
   submódulo usando hunspell.
3. **No volver a poner la tarjeta Hunspell en el Gestor de modelos**; los
   diccionarios se gestionan en el diálogo del toolkit (solo Windows).
4. **No quitar la condición de `SolidMenu`**; sin ella vuelven los atajos
   duplicados en el tema sistema.
5. **`LICENSE` es el único archivo de licencia.**
6. **No reintroducir el tinte del ítem completo en menús.** Si se tiñen ítems con
   icono, los iconos de color (carpeta, logo, cursor, toolkit) vuelven a verse
   como siluetas negras. El estilo debe dejar esos ítems al estilo base.
7. **Los dos temas deben tener el mismo juego de iconos**, con el mismo nombre de
   archivo; `tests_py/test_app_icons.py` lo verifica. Un icono nuevo va en
   `light/` **y** `dark/`.
8. **No tocar `icons/*/wayland.svg`**: el diseño actual (un solo path por tema)
   es deliberado del autor.
9. **Restaurar desde la bandeja respeta el estado guardado.** No volver a llamar
   `showNormal()` sin condición en `show_from_tray()`: en Windows pierde el
   maximizado. El estado se captura en `hide_to_tray()`.
10. **Todo lo que abre a la bandeja debe persistir antes de `hide()`.** Cerrar y
    minimizar a la bandeja no pasan por `closeEvent()`, así que
    `_save_ui_settings()` no se ejecuta; `hide_to_tray()` guarda la geometría.
11. **No quitar la excepción de `ActiveWindowFocusReason`** en
    `InlineTextEditor.focusOutEvent()`: sin ella el editor de texto se cierra solo
    en Windows y la herramienta parece rota.
12. **`Esc` confirma, no cancela** (semántica de Illustrator). No volver a
    conectar `Esc` a `canceled`/`_emit_canceled`: se pierde lo escrito. Cancelar
    es `Shift+Esc`.
13. **Las sugerencias ortográficas no se calculan al resaltar.** `_toolkit_result`
    solo comprueba; `SpellChecker.suggestions()` es lo único que las pide.
14. **El texto se crea con caja roja y letras blancas.** No volver a poner
    `BORDER_AND_NO_FILL` como valor por defecto de `Tool.TEXT`: el texto blanco
    se pierde sobre la captura.
15. **Verificar los nombres de enum de Qt antes de usarlos.** `Qt.CursorStyle`
    no existe (es `Qt.CursorShape`) y el error solo aparece al pasar el ratón,
    dentro de un slot, donde PyQt6 aborta el proceso.
16. **El orden de apilado es la posición en `_items`.** No añadir un campo
    `z_order`: duplicaría la fuente de verdad.
17. **Los atajos de Arrange no pueden ser `Ctrl++`/`Ctrl+-`**: ahí viven Zoom
    in/out. Si se cambian, comprobar antes el resto de atajos.
18. **Los iconos `arrange*` son propios**, inspirados en Colibre pero redibujados:
    no sustituirlos por los SVG originales de LibreOffice (licencia MPL-2.0).

## 4. Comportamiento esperado por plataforma

| | Windows | Linux |
| --- | --- | --- |
| Backend de ortografía | toolkit (Spylls) + diccionarios descargados | `hunspell` del sistema, siempre |
| `Opciones → Dictionary Download Manager…` | habilitado | **deshabilitado** (tooltip explica) |
| Diccionarios | `%LOCALAPPDATA%\ksnip-pyqt6\dictionaries\{managed,user,personal}` | `/usr/share/hunspell` (paquetes) |
| Temas | `system` usa el estilo nativo | `system` puede usar qt6ct/Kvantum |
| Modelos OCR | `%USERPROFILE%\.paddlex\official_models` | `~/.paddlex/official_models` |

## 5. Pendientes y tareas para Linux

1. **Traducciones** (lo más importante). Hay cadenas nuevas sin traducir:
   - `main_window.py`: `Dictionary Download Manager…`, los dos tooltips de esa
     acción, los mensajes del gestor y el estado `Dictionaries updated`.
   - `download_manager.py`: `Show log`, `Full log`, `Installation log`,
     `Unknown error`, `Open folder`, su tooltip, `Open model folder` /
     `The folder does not exist yet: %1`, los mensajes de `_fail()` y los de
     `_install_paddle_structure()`.
   - toolkit: `About…`, `Show the project credits and license`,
     `About PyQt6 Linguistic Tools`.
   Procedimiento: `python3 tools/update_pyqt_translations.py` en ksnip y
   `pylupdate6` + `lrelease` según `docs/translations.md` del toolkit. En Windows
   no hay `lrelease`, por eso quedó pendiente.
2. **Empaquetado Debian**: confirmar que `libs/` queda fuera del source package y
   que `dpkg-buildpackage` funciona; probar que sin el submódulo aparece
   `hunspell` como backend.
3. **Créditos visibles en Linux**: el diálogo del toolkit (y con él su About)
   está deshabilitado en Linux, así que los créditos solo se ven en el README y
   el LICENSE. Si se quieren en la app, hace falta otro punto de entrada
   (por ejemplo `Ayuda → Acerca de` con el texto de `about_text_html()`).
4. **macOS**: cae en el fallback `hunspell`, que allí no viene garantizado. Si se
   quiere soportar, es otro caso de `TOOLKIT_PLATFORMS`.
5. **Opcional**: exponer palabras personales/ignoradas del toolkit en el editor,
   menú de tesauro, y hacer traducible el contenido del About.
6. **Empaquetar el toolkit en el build de Windows (Nuitka)**: hoy
   `packaging/scripts/build-windows-portable.ps1` no incluye `libs/`, así que el
   `.exe` instalado no tiene corrección ortográfica ni gestor de diccionarios
   (solo el checkout de fuentes). Añadir `libs/pyqt6-linguistic-tools` con
   `--include-data-dir` (y comprobar que `linguistics.repository_root()` lo
   encuentra en el standalone) cerraría ese hueco. Está anotado como *known gap*
   en el README.
7. **Iconos pendientes**: `Usar puntero de flecha` (en el mismo submenú de
   captura) sigue sin icono; encajaría `captureCursor`. Además quedan iconos con
   varios elementos sin fusionar (ver la auditoría de la sesión:
   `copy`, `crop`, `delete`, `redo`, `undo`, `lastRect`, `fullScreen`, `saveAs`,
   `model_manager`, `currentScreen`, `drawRect`, `open`, `panels`,
   `uploadCloud`, `windowUnderCursor`, `activeWindow`, `clock`). Fusionar los que
   son solo rellenos es trivial; los que tienen trazos requieren
   *Trazo a trazado* primero.
8. **Colores de iconos inconsistentes en el tema claro**: `model_manager` usa
   `#000000` y `panels`/`settings`/`uploadCloud` usan `#2f2f2f`, mientras el
   resto usa `#4d4d4d`. Unificarlos es cosmético y de bajo riesgo.

## 6. Verificación hecha en Windows (evidencia)

- **OCR de tablas**: con la misma captura y los modelos mobile, 52/60 celdas de
  texto equivalentes y 60/60 numéricas; con una imagen de 2.463 px de ancho,
  55/60 y 60/60; ampliando la captura ×2 empeora (48/60); los modelos *server*
  empeoran (44/60, quitan tildes, descolocan filas y tardan ~15 min). Detalle en
  `docs/ocr-samples/README.md`.
- **Ortografía**: `backend=toolkit`, `locale=es_ES`, `hoola → ('hola','hollara')`,
  `canssion → ('cansancio', …)`, y el tesauro (`feliz → bendito, dichoso, …`).
  Se instaló el bundle `dict-es`: 22 variantes `es_*` (es_AR … es_VE, incluida
  es_EC) + `th_es_v2`.
- **Menús**: capturas antes/después con el estilo nativo, y verificación de que
  las pruebas nuevas fallan con el comportamiento anterior.
- **Iconos**: capturas de `Archivo`, `Archivo → Nueva captura` y `Opciones` en
  ambos temas; el icono del toolkit y el del cursor conservan su color dentro del
  menú, y los atajos siguen apareciendo una sola vez. Se comprobó que la prueba
  del icono de color **falla** con el código anterior.
- **Ventana y bandeja**: flujo real en Windows (ventana maximizada 1366×705 →
  minimizar a la bandeja → restaurar) comprobado antes y después del arreglo:
  antes la ventana no se ocultaba y volvía a 716×467; ahora se oculta y vuelve
  maximizada a 1366×705, y la geometría queda en `window/capture_geometry`.
  También se verificó que las pruebas nuevas **fallan** con el código anterior.
- **Texto**: en Windows, arrastrar con la herramienta Texto abre el editor y
  guarda el texto; el doble clic (selección) y el clic con la T sobre un texto lo
  editan con todo seleccionado; `Esc` conserva, `Shift+Esc` cancela; el texto
  aparece en la imagen compuesta (3.513 píxeles oscuros en la zona).
- **Rendimiento del texto**: 171 ms/carácter antes del arreglo de sugerencias,
  **0,9 ms** después (eventos directos, sin el coste de `QTest`); la carga del
  diccionario (~2 s) ocurre en segundo plano tras el arranque. `QPlainTextEdit`
  normal: 0,18 ms/carácter.
- **Caja de texto**: con los valores nuevos, la imagen compuesta da 26.843
  píxeles rojos en el recuadro y 861 casi blancos (el texto), y el cursor sobre
  los tiradores laterales responde `SizeHorCursor` sin excepción.
- **Orden de apilado**: en la app real, "Bring Forward" sobre el primer elemento
  lo intercambia con el segundo; "Bring To Front", "Send Backward" y "Reverse"
  (con dos seleccionados) dejan el orden esperado; el submenú muestra las siete
  entradas con icono y atajo, y las imposibles salen deshabilitadas.
- **Suites**: `pytest tests_py` → **372 passed** y 18 fallos preexistentes de
  plataforma Windows (ver sección 8). Toolkit: 325 passed y 2 fallos
  preexistentes (`test_owned_bundle_removal_refuses_symbolic_links`,
  `test_thesaurus_validator_checks_count_offsets_and_lookup`).
- **Arrastre y repintado** (sesión §2.15): medidas con la app real en 1366×705;
  303 ms por paso antes del arreglo de `changed`, 2,5–4,5 ms después; 9,0 → 5,5 ms
  por cuadro con 30 anotaciones; el smoke test sigue saliendo con código 0.
- **Paddle en Python 3.11**: `docs/WINDOWS_OCR_SETUP.md` pide Python 3.12, pero
  en esta máquina `paddlepaddle==3.3.1` + `paddleocr==3.7.0` funcionan con
  **3.11.9**. No es un error de la documentación (3.12 es lo probado), pero no
  hay que "arreglar" un entorno 3.11 que ya funciona.

## 7. Historial de commits

`ksnip` (`master`), del más antiguo al más nuevo:

```text
5fec1987  fix(model-manager): report real failures and fix download sizes
97d48237  feat(spellcheck): use pyqt6-linguistic-tools and add its dictionary manager
04a1c000  docs: add a sample workbook for table OCR
dca50b0f  chore(license): add the GPL-3.0 text at the repository root
771b485d  docs: create the virtual environment with the default Python
56208b27  feat(spellcheck): use the bundled toolkit on Windows only
7a5930c7  chore(deps): update pyqt6-linguistic-tools to 1eb17df
b9b06d5d  chore(license): keep only LICENSE and update its references
06b7ed04  chore(deps): update pyqt6-linguistic-tools to be2aea9
c5a45d11  chore(deps): update pyqt6-linguistic-tools to v1.1.0
1afed43c  fix(menus): stop drawing menu shortcuts twice under the system theme
45f7dc9f  docs: add a handoff note for continuing development on Linux
898f345a  feat(model-manager): let each installed model card open its model folder
4b7f86d9  docs: document Windows OCR and spell checking in the README
326e9d2a  fix(icons): give Open its own icon and stop flattening enabled icons
5f14cd4b  feat(icons): add the cursor and dictionary icons, keep menu icons coloured
79d63ae6  chore(icons): finalise the Wayland and linguistic toolkit icons
b3e9305f  fix(window): restore a maximized window from the tray and persist geometry
02dfb6f0  fix(canvas): keep the inline text editor open on Windows
0520b35d  feat(text): follow Illustrator for confirming and editing text
980001ab  fix(text): fill new text boxes and fix the resize crash
cca90b7b  fix(spellcheck): apply Scheme colors changes to open editors
3dafe76e  feat(annotations): add the full stacking order with new arrange icons
fe291891  docs: list the stacking order commit in the handoff
4dda4e98  style(icons): redraw the arrange icons to show the stacking order directly
7e626107  feat(toolbar): add an Arrange drop-down button
5b72f6ab  feat(toolbar): enlarge the Arrange drop-down rows and icons
0fe2edc7  fix(menu): keep the Arrange icons square instead of stretching them
0633daa1  docs: add a reusable brief for AI agents
143af818  docs(agent): add a generic recipe for bigger icons and more spacing
e84dfc31  feat(toolbar): show Save, Copy, Undo and Redo as icons only
50786007  docs: remove the agent brief now that it lives outside the repository
f0a84d89  feat(canvas): let Shift extend the multiple selection
d37bd908  fix(shapes): apply the colour to the shape being drawn and speed up repaints
8e1a8f3c  feat(canvas): resize a multiple selection as one group
267b16be  fix(canvas): let Shift+click select with a drawing tool
a7caba3c  perf(canvas): notify the UI once per drag instead of on every mouse move
0fd736b5  perf(canvas): draw items directly at 100% zoom
eebbaf78  style(toolbar): match the properties bar icon size to the main toolbar
d862abca  feat(text): pick the text fill mode from a drop-down
f27e772c  style(text): tighten the rows of the fill mode menu
5ea33f08  style(arrange): use the same tight rows as the Text fill mode menu
e4f8bd8b  feat(properties): fill mode drop-down for the shapes and the numbers
90cd2305  docs(handoff): the fill mode drop-down now covers the shapes and numbers
```

Los commits posteriores a `45f7dc9f` (el handoff original) no están descritos en
detalle allí: leer esta actualización y `CHANGELOG.md`.

`pyqt6-linguistic-tools` (`main`): `6ca510d` (LICENSE) → `1eb17df` (créditos y
About) → `be2aea9` (icono y PEP 639) → `b513634` (release 1.1.0, tag `v1.1.0`).

## 8. Fallos de tests esperados

`python -m pytest tests_py -q` en Windows da **18 `failed` preexistentes**; con
`python -m unittest discover -s tests_py` son **15 `FAIL` + 3 `ERROR`** (mismo
conjunto, distinto formato). Reparto: `test_color_picker` (10 fallos + 1 error),
`test_capture_cursor` (3), `test_file_dialogs` (1), `test_i18n` (1) y
`test_ocr_structure` (2 errores). Son de plataforma (QSettings, geometría,
rutas con `\`, traducción de diálogos nativos), **no** regresiones de este
trabajo. En Linux algunos deberían pasar; compara contra esta lista antes de
culpar a un cambio nuevo.

`test_capture_geometry` **sí pasa** desde `b3e9305f`: sus dos fallos venían de
crear `QSettings` sin nombre de organización, que Qt deja en `AccessError` y
descarta en silencio. Las pruebas usan ahora un INI temporal.

Ojo: `python -m unittest discover -s tests_py` **no** recoge los archivos de
estilo pytest (por ejemplo `test_disabled_menu_style.py` o
`test_app_icons.py`), así que da 269 tests. El CI usa `pytest`, que sí los
recoge.

## 9. Trampas conocidas

- El toolkit se importa por `sys.path` desde `libs/`. En Windows, si falta
  `git submodule update --init --recursive`,
  `linguistics.toolkit_available()` devuelve `False` y la ortografía cae a
  `hunspell`/`none`. En Linux devuelve `False` **a propósito**, aunque el
  submódulo esté completo.
- `QIcon` carga `app-256.png`, no el SVG, para no depender del plugin de
  imágenes SVG de Qt.
- `SpellChecker` cachea resultados por palabra; tras instalar un diccionario hay
  que llamar a `reset_spell_checking()`.
- El locale de ortografía debe ser regional (`es_EC`), no `es`: el bundle
  genérico `es` es solo de tesauro.
- En Windows de esta máquina ksnip está instalado con `pip install -e .` en el
  Python **del sistema** (3.11.9), no en `C:\D\ksnip-Dev\ksnip\.venv`, que está
  vacío. En Linux usa un venv de verdad.
- **Iconos en menús**: el tinte del ítem habilitado aplana cualquier icono; por
  eso el estilo deja esos ítems al estilo base. Si un icono "desaparece" o se ve
  como una mancha en un menú, revisa primero `SolidDisabledMenuStyle`, no el SVG.
- **`_load_icon(nombre)`** busca `icons/<nombre>.svg|png`, luego
  `icons/light|dark/…` según el tema y al final `kimageannotator/…`. Si un icono
  nuevo no aparece, comprueba que existe **en los dos** directorios de tema.
- **Los SVG con gradiente** deben usar un `id` único en su archivo; Qt resuelve
  `url(#id)` por documento y un id repetido entre iconos puede dar relleno negro.
- Los iconos de sistema (`_standard_icon`, `_system_icon`) conservan su color
  desde `1afed43c`/`326e9d2a`: solo se tiñe el estado deshabilitado.
- **`QSettings` sin nombre de organización** devuelve `Status.AccessError` y
  **descarta todas las escrituras**; `setValue()` seguido de `value()` da
  `None`. El código real funciona porque `app.py` fija organización y aplicación
  antes de crear la ventana; en pruebas hay que inyectar un `QSettings` con
  archivo propio (INI temporal).
- **Bandeja y estado maximizado**: ocultar la ventana pierde el maximizado en
  Windows. Cualquier restauración desde la bandeja debe reaplicar el estado
  guardado en `_tray_restore_state`, no `showNormal()`.
- **Ocultar durante el minimizado nativo** deja la ventana mapeada otra vez; el
  ocultado tiene que ir diferido un turno (`_hide_to_tray_when_settled`).
- **Foco del editor de texto en Windows**: al mostrarlo, la ventana se reactiva y
  el foco vuelve al botón de la barra. Un `focusOut` acepta la edición, y aceptar
  un texto nuevo vacío lo borra; por eso el editor ignora ese motivo mientras
  está vacío.
- **Sugerencias de Spylls**: `service.suggestions()` cuesta ~0,4-1,6 s por
  palabra. Nunca llamarlo desde el resaltador ni desde `check_words`.
- **El subrayado del esquema se resuelve una vez**: si cambia el esquema hay que
  llamar a `refresh_spellcheck()` (o a `refresh_spellcheck_surface()`), que
  vuelve a resolver el color con `_resolve_underline_color`.
- **Menú de orden**: los `QAction` nuevos se habilitan en `_update_actions()`, que
  corre con la señal `changed` del canvas. Si se cambia la selección por código,
  hay que llamar a `_update_actions()` o la acción sigue deshabilitada.
- **Modo de referencia**: `begin_order_reference()` exige una selección; si el
  usuario pulsa `Esc`, clic derecho o elige otro elemento, el modo se cancela y se
  emite `order_reference_finished`.
- **`QProxyStyle(base)` toma propiedad de `base`**: pasarle `QApplication.style()`
  hace que el proxy borre el estilo de la aplicación al destruirse y el proceso
  muere (pasó al probar el menú grande). Si alguna vez se usa un proxy, debe ser
  `QProxyStyle()` sin argumentos.
- **Agrandar iconos de menú cambiando solo `PM_SmallIconSize` no es seguro**: con
  filas altas, algunos estilos nativos (Windows) piden el pixmap con la altura de
  la fila y deforman el SVG. Para iconos grandes, fijar `QMenu::icon` con hoja de
  estilos.
- **Atributos de enum de Qt**: un nombre inventado (`Qt.CursorStyle`) no falla
  hasta que se ejecuta esa rama, y como ocurre dentro de un slot, PyQt6 aborta.
  Antes de añadir uno nuevo, comprobarlo con `hasattr(Qt, "Nombre")` o con el
  barrido AST que se usó aquí.
- **Precarga del diccionario**: `SpellChecker` tiene un `RLock`; la precarga corre
  en un hilo y, si se teclea mientras tanto, la consulta espera esa misma carga en
  vez de repetirla. No lanzar la precarga desde `set_tool`: competía con el tecleo
  por el GIL y lo hacía más lento (287 ms/carácter medidos).

- **Los callouts no agrandan el bocadillo al escribir**: `_finish_inline_text_edit()`
  solo aplica el tamaño natural a `Tool.TEXT`; si se extiende a los callouts, el
  recuadro dibujado por el usuario se deforma.
- **No reconstruir la barra de propiedades con `clear()`** en cada cambio de
  herramienta: produce parpadeo y restos de los menús. Añadir los grupos una vez y
  alternar su visibilidad.
- **El editor en línea ignora `QApplication.activePopupWidget()`**: solo debe
  ignorarlo si el popup pertenece a su propia ventana
  (`_active_popup_from_own_window()`); si no, un menú abierto en otra ventana deja
  el editor sin cerrar.
- **Un `QMenu` con hoja de estilo no dibuja su columna de check**: ni
  `QMenu::indicator { image: ... }` ni `subcontrol-position` lo arreglan (probado).
  Para marcar la opción activa hay que dibujar la insignia sobre el icono
  (`_fill_mode_action_icon()`).
- **`changed` no se emite por cada movimiento del ratón**: `_mark_dirty(notify=False)`
  durante el arrastre y `_notify_drag_finished()` al soltar. Emitirlo en cada paso
  dispara `_update_actions()` + `_sync_item_controls()` y cuesta ~300 ms por paso.
- **La caja de la selección múltiple usa la geometría real**, no `bounds()`, que
  añade el margen del trazo; con `bounds()` el lado opuesto se desplaza al escalar.

## 10. Mapa de archivos nuevos

```text
AGENT_HANDOFF.md                 este documento (excluido del sdist en MANIFEST.in)
tests_py/test_shape_color.py     color de figuras y paleta (nuevo)
tests_py/test_group_resize.py    caja y redimensionado del grupo (nuevo)
tests_py/test_fill_mode_menu.py  desplegable de modo de relleno (nuevo)
tests_py/test_callout_module.py  pruebas del módulo reutilizable (nuevo)
ksnip_py/callout.py              geometría, ajuste y pintado del bocadillo (reutilizable)
ksnip_py/linguistics.py          puente al toolkit (nuevo)
ksnip_py/spellcheck.py           backend doble (modificado)
ksnip_py/menu_style.py           gate de atajos, iconos y repliegue (modificado)
ksnip_py/download_manager.py     errores reales, tamaños, modelos, Open folder (modificado)
ksnip_py/main_window.py          acciones e iconos nuevos (modificado)
ksnip_py/app.py                  traducciones del toolkit (modificado)
ksnip_py/icons/light/open.svg    icono Abrir (nuevo)
ksnip_py/icons/dark/open.svg     icono Abrir (nuevo)
ksnip_py/icons/light/includeCursor.svg    icono Incluir el ratón (nuevo)
ksnip_py/icons/dark/includeCursor.svg     icono Incluir el ratón (nuevo)
ksnip_py/icons/light/pyqt6_linguistic_tools.svg   icono del gestor de diccionarios (nuevo)
ksnip_py/icons/dark/pyqt6_linguistic_tools.svg    ídem (nuevo)
ksnip_py/icons/light/wayland.svg  rediseñado por el autor (un solo path)
ksnip_py/icons/dark/wayland.svg   rediseñado por el autor (un solo path)
tests_py/test_linguistics.py     pruebas del puente (nuevo)
tests_py/test_app_icons.py       pruebas de iconos (nuevo)
tests_py/test_model_manager_folders.py  pruebas del botón Open folder (nuevo)
tests_py/test_capture_geometry.py  geometría, bandeja y maximizado (reescrito)
tests_py/test_text_editor.py     foco del editor y creación de texto (nuevo)
tests_py/test_z_order.py         orden de apilado y atajos (nuevo)
ksnip_py/canvas.py               guarda de foco, texto y orden de apilado (modificado)
ksnip_py/icons/*/arrange*.svg    siete iconos de orden por tema (nuevos)
tools/make_ocr_table_sample.py   generador del libro (nuevo)
tools/render_icon_sheets.py      hojas de contactos de iconos (nuevo)
docs/SPELLCHECK.md               documentación de ortografía (nuevo)
docs/ocr-samples/                libro de ejemplo + captura + resultados (nuevo)
libs/pyqt6-linguistic-tools/     submódulo v1.1.0 (nuevo)
```

---

Si algo de este documento no coincide con el código, **manda el código**: las
pruebas y el `CHANGELOG.md` son la referencia; este texto es el contexto de por
qué se hizo así.
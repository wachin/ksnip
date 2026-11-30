# Plantilla de tarea para un agente de IA (ksnip_py)

Este archivo es una **plantilla reutilizable**. Sirve para pedirle a un agente de
IA que añada acciones nuevas a la interfaz de `ksnip_py` (botones de barra,
entradas de menú, menús desplegables, atajos e iconos) sin tener que explicarle
otra vez cómo está montado el proyecto.

**Cómo se usa**

1. Copia este archivo o edita la **Parte 1** con las acciones y los iconos que
   quieras esta vez.
2. Pega el archivo completo (o el mensaje de la Parte 4) al agente.
3. El agente sigue la **Parte 2** y verifica con la **Parte 3**.

---

## PARTE 1 — Ficha de la tarea (esto es lo que tú editas)

### Contexto de la entrega

| Campo | Valor |
| --- | --- |
| Versión de ksnip_py | `0.2.2` (o la que corresponda) |
| Sistema donde se prueba | Windows 10/11 con Python 3.11 |
| Tema | claro y oscuro (los dos obligatorios) |
| Rama | `master` |

### Dónde va lo nuevo

Marca lo que aplique y escribe el texto visible en **inglés** (el código guarda
los textos fuente en inglés; la traducción va aparte):

- [ ] Botón en la **barra principal** (`main_toolbar`, siempre visible).
- [ ] Botón en la **barra de propiedades** (`properties_toolbar`, contextual).
- [ ] Menú desplegable con varias acciones (como el botón **Arrange**).
- [ ] Entrada en `Editar → Elementos de anotación`.
- [ ] Entrada en el **menú contextual** del clic derecho.
- [ ] Atajo de teclado.
- [ ] Otra ubicación: ...

### Acciones que hay que añadir

Una fila por acción. El "id" es el nombre del icono y del método (camelCase).

| id / icono | Texto visible (inglés) | Atajo | Comportamiento | Cuándo está habilitada |
| --- | --- | --- | --- | --- |
| `miAccion` | `My Action` | `Ctrl+Alt+M` | Qué hace exactamente sobre `canvas._items` | Con un elemento seleccionado |
| `miAccion2` | `My Other Action` | — | ... | Con dos o más seleccionados |

### Ejemplo ya implementado (para copiar el formato)

El botón **Arrange** de la barra principal es el modelo a seguir:

| id / icono | Texto | Atajo | Comportamiento |
| --- | --- | --- | --- |
| `arrangeToFront` | `Bring To Front` | `Ctrl+Shift+Up` | Mueve la selección al final de `_items` |
| `arrangeForward` | `Bring Forward` | `Ctrl+Up` | Mueve la selección un paso arriba |
| `arrangeBackward` | `Send Backward` | `Ctrl+Down` | Un paso abajo |
| `arrangeToBack` | `Send To Back` | `Ctrl+Shift+Down` | Al principio de `_items` |
| `arrangeInFrontOf` | `In Front of Object...` | — | Modo cursor en cruz: el siguiente clic elige la referencia |
| `arrangeBehind` | `Behind Object...` | — | Igual, por detrás |
| `arrangeReverse` | `Reverse Order` | — | Invierte el orden relativo; requiere 2+ |

### Requisitos de los iconos

- [ ] Mismo **nombre de archivo** en `ksnip_py/icons/light/` y `ksnip_py/icons/dark/`.
- [ ] Glifo `#4d4d4d` en claro y `#e6e6e6` en oscuro (salvo iconos de marca).
- [ ] `viewBox` de 24×24 o 32×32, con `<title>` descriptivo.
- [ ] Legibles a 16 px (tamaño de menú) y a 24–32 px (barra/herramienta).
- [ ] Dibujados desde cero o inspirados sin copiar archivos de terceros.

---

## PARTE 2 — Instrucciones para el agente

Eres un agente trabajando en el repositorio `ksnip` (ksnip_py, PyQt6). Debes
implementar la ficha de la Parte 1 sin romper nada de lo existente.

### Paso 0 — Leer antes de tocar

- `ksnip_py/main_window.py`: `_build_toolbar()`, `_load_icon()`, `_themed_icon()`,
  `_make_action_button()`, `_make_tool_group_widget()`, `_make_arrange_button()`,
  `_update_actions()`, `annotation_edit_menu`, `_shortcut_defaults()`,
  `_shortcut_actions()`, `_apply_settings_data()`.
- `ksnip_py/canvas.py`: `AnnotationCanvas`, la lista `_items` (el índice mayor se
  dibuja encima), `_push_undo_state()`, `_mark_dirty()`, `_refresh()`,
  `_select_single_item()`, `contextMenuEvent()`, `mousePressEvent()`,
  `keyPressEvent()`, y los `can_*` de cada acción.
- `ksnip_py/menu_style.py`: `SolidDisabledMenuStyle`, `SolidMenu`,
  `LARGE_ICON_MENU_STYLE`, `apply_large_icon_menu_style()`.
- `ksnip_py/icons/{light,dark}/`: el juego existente; mira 3–4 iconos para
  respetar el trazo y los colores.
- `tests_py/test_z_order.py` y `tests_py/test_app_icons.py`: el estilo de pruebas
  y las invariantes de iconos.
- `CHANGELOG.md`, `README.md` (sección *Keyboard shortcuts*) y `AGENT_HANDOFF.md`.

### Paso 1 — Iconos

1. Crea el SVG en `light/` y `dark/` con el mismo nombre camelCase.
2. Valida que se ven con:

   ```powershell
   python tools/render_icon_sheets.py --output C:\temp --size 32
   ```

   o renderiza a 16, 24 y 32 px sobre `#f7f8fa` y `#2f2f2f` con un script de PyQt6
   y **mira la imagen** antes de seguir.
3. Si el icono es para un menú desplegable con iconos grandes, el tamaño real lo
   fija `LARGE_ICON_MENU_STYLE`; diseña pensando en 32 px.

### Paso 2 — Lógica en el lienzo

1. Añade el método en `AnnotationCanvas` que hace el trabajo, sin tocar la UI.
2. Si modifica el documento: `_push_undo_state()` al principio, `_mark_dirty()`,
   `_refresh()` al final, y devolver `bool`.
3. Si depende de la selección, añade también `can_<accion>()`.

### Paso 3 — Acciones y ubicación

1. Crea las `QAction` junto a las existentes (bloque de `bring_to_front_action`),
   con `self._load_icon("<id>")`, `setShortcut(...)` y `triggered.connect(...)`.
2. Añádelas al menú y/o barra que pida la ficha:
   - menú: `annotation_edit_menu.addAction(...)`;
   - barra: `toolbar.addAction(...)` o `toolbar.addWidget(...)`;
   - menú desplegable: un método `_make_<nombre>_button()` que devuelve un
     `QToolButton` con `setPopupMode(InstantPopup)` y su `QMenu`; si lleva iconos
     grandes, `apply_large_icon_menu_style(menu)`;
   - clic derecho: en `AnnotationCanvas.contextMenuEvent()`, dentro del submenú
     que corresponda.
3. Actualiza `_update_actions()` con `action.setEnabled(canvas.can_<accion>())`.
4. Si el atajo debe ser configurable, añádelo a `_shortcut_defaults()` y
   `_shortcut_actions()` (y a la tabla de `README.md`).
5. Comprueba que el atajo **no choca**: `Ctrl++` y `Ctrl+-` son Zoom in/out.

### Paso 4 — Pruebas

1. Crea o amplía un archivo en `tests_py/` (estilo `unittest`, sin red).
2. Cubre: la operación, los límites, la selección múltiple, el `undo`, la marca de
   sucio y los estados habilitados.
3. **Verifica que la prueba falla con el código anterior** (guarda el cambio con
   `git stash push -- <archivo>`, corre el test, `git stash pop`).
4. Ejecuta la suite completa:

   ```powershell
   python -m pytest tests_py -q
   ```

   En Windows hay **18 fallos preexistentes de plataforma** (color picker,
   capture cursor, file dialogs, i18n y ocr_structure). Compara con esa base; no
   son regresiones.

### Paso 5 — Documentación y entrega

1. `CHANGELOG.md`: una entrada en **Unreleased**.
2. `README.md`: la tabla de atajos o la sección de la función.
3. `AGENT_HANDOFF.md`: qué se hizo, decisiones, trampas y el commit.
4. Commit en inglés con convención (`feat(...)`, `fix(...)`), y `git push`.

---

## PARTE 3 — Lista de comprobación final

- [ ] Icono en `light/` y `dark/` con el mismo nombre; ambos se renderizan.
- [ ] Acción visible donde pedía la ficha y con su texto en inglés.
- [ ] Atajo definido y sin conflicto (y documentado en el README).
- [ ] `_update_actions()` habilita/deshabilita según la selección.
- [ ] `undo` revierte el cambio y el documento se marca sucio.
- [ ] Pruebas nuevas que fallan antes del cambio y pasan después.
- [ ] `pytest tests_py -q` sin regresiones (misma lista de fallos preexistentes).
- [ ] `python -m ksnip_py --smoke-test` termina con código 0.
- [ ] CHANGELOG, README y AGENT_HANDOFF actualizados.
- [ ] Commit y push hechos.

---

## PARTE 4 — Mensaje listo para pegar

> Trabaja en el repositorio `ksnip` (ksnip_py, PyQt6). Lee
> `AGENT_TASK_TEMPLATE.md` de la raíz y ejecuta la **Parte 2** con la ficha de la
> **Parte 1** tal como está editada en este archivo.
>
> Resumen: añade las acciones, iconos (claro y oscuro) y ubicaciones que pide la
> ficha de la Parte 1. Sigue el modelo del botón **Arrange** y de sus siete
> acciones. Antes de terminar, cumple la **Parte 3** completa y actualiza
> `CHANGELOG.md`, `README.md` y `AGENT_HANDOFF.md`. Haz commit y push.

---

## Apéndice — Trampas ya conocidas (no repetirlas)

1. **`QProxyStyle(base)` toma propiedad de `base`.** Pasarle
   `QApplication.style()` hace que el proxy borre el estilo de la aplicación al
   destruirse y el proceso muere. Si hace falta un proxy, usar `QProxyStyle()` sin
   argumentos.
2. **No agrandar iconos de menú solo con `PM_SmallIconSize`.** Con filas altas,
   algunos estilos nativos de Windows piden el mapa de bits con la altura de la
   fila y el SVG sale estirado. Para iconos grandes, fijar `QMenu::icon` con una
   hoja de estilos (`LARGE_ICON_MENU_STYLE`).
3. **Los dos temas deben tener el mismo juego de nombres.** `test_app_icons.py` lo
   comprueba; un icono nuevo va en `light/` **y** `dark/`.
4. **`_update_actions()` corre con la señal `changed` del lienzo.** Si cambias la
   selección por código y luego disparas una acción, llama antes a
   `_update_actions()` o la acción seguirá deshabilitada.
5. **`Qt.CursorStyle` no existe** (es `Qt.CursorShape`); un nombre inválido dentro
   de un slot aborta el proceso. Verifica con `hasattr(Qt, "Nombre")`.
6. **`SolidDisabledMenuStyle`** tiñe los ítems deshabilitados y deja que el estilo
   base dibuje los habilitados **con icono** (para no aplanarlos). No reintroducir
   el tinte en ítems con icono.
7. **Iconos de terceros**: los de LibreOffice/Colibre son MPL-2.0. Se pueden
   tomar como referencia, pero se redibujan; no se copian al repositorio.
8. **El editor de texto** confirma con `Esc` (y `Ctrl+Enter`); cancelar es
   `Shift+Esc`. No volver a conectar `Esc` a cancelar.
9. **Errores en slots**: cualquier excepción no controlada en un slot hace que
   PyQt6 aborte. Cualquier ruta nueva que toque el ratón debe probarse a mano.
10. **Bandeja**: cerrar o minimizar a la bandeja no pasa por `closeEvent()`;
    `hide_to_tray()` es quien persiste la geometría.

## Apéndice — Dónde está cada cosa

| Pieza | Archivo |
| --- | --- |
| Acciones y menús | `ksnip_py/main_window.py` |
| Barra principal y de propiedades | `_build_toolbar()` en `main_window.py` |
| Botón desplegable de ejemplo | `_make_arrange_button()` |
| Lógica del lienzo | `ksnip_py/canvas.py` |
| Estilo de menús y menú grande | `ksnip_py/menu_style.py` |
| Iconos | `ksnip_py/icons/{light,dark}/` |
| Pruebas | `tests_py/` |
| Hojas de contactos de iconos | `tools/render_icon_sheets.py` |
| Handoff | `AGENT_HANDOFF.md` |
| Cambios | `CHANGELOG.md` |

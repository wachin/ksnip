# Publicar una aplicación PyQt6 como `.deb` cuando necesita un paquete de Python que solo existe en PyPI

> Guía práctica para desarrolladores: qué significa «externally-managed-environment»,
> por qué `pip install -e` no sirve, cómo `pip install --target` permite que un
> programa instalado con un `.deb` use un paquete de PyPI sin tocar el Python del
> sistema, cómo ofrecer eso desde una ventana del menú y por qué un paquete
> destinado a packages.debian.org debe separar la ventana de instalación en otro
> paquete.

## La situación

Tienes una aplicación en Python + PyQt6, la empaquetas como `.deb` y los usuarios
la instalan con `apt` o `dpkg`. Luego necesitas algo que Debian no empaqueta — o
que no tiene sentido empaquetar, como:

- una librería de IA/OCR que cambia cada pocas semanas y solo está en PyPI;
- ONNX Runtime y varios motores de OCR;
- pesos de modelos de cientos de megas, con su propia licencia;
- un componente que publica versión cada mes.

Ese código no puede ir dentro del `.deb` sin romper las reglas de Debian (no se
pueden llevar copias empaquetadas de librerías, las dependencias deben venir del
archivo y un paquete de `main` debe ser autocontenido). Por tanto, quieres que
la aplicación lo instale **después** de instalar el `.deb`, desde un menú y bajo
demanda.

La idea ingenua es ejecutar `pip install` desde la aplicación. En un Debian
moderno eso falla de inmediato:

```console
$ /usr/bin/python3 -m pip install rapidocr
error: externally-managed-environment

× This environment is externally managed
╰─> To install Python packages system-wide, try apt install python3-xyz, ...
    you may be able to use pipx ...
```

Eso es **PEP 668**. Debian marca su Python del sistema con un archivo
`EXTERNALLY-MANAGED` para que `pip` no pise nunca archivos que gestiona `apt`.
El error es intencional y protege al sistema de ser roto por un segundo gestor
de paquetes.

## Tres cosas que NO funcionan

### 1. `pip install -e` no salta la restricción

Se suele decir que `-e` (instalación editable) es un truco porque «después de
instalar con `-e` ya no hace falta activar el entorno virtual». Las dos mitades
de esa frase engañan:

- `pip install -e` en el Python del sistema **también está bloqueado** por PEP
  668. `-e` solo significa «instala este proyecto desde su carpeta fuente en
  modo editable»; no es un permiso para modificar el intérprete gestionado.
- Lo de «no hace falta activar el entorno» solo pasa **dentro de un entorno
  virtual**. `pip install -e .` en un venv crea un lanzador en `venv/bin/` cuyo
  *shebang* apunta al Python del venv. Ejecutar ese lanzador usa el venv sin
  activar nada; pero `/usr/bin/tu-aplicacion`, el que instaló el `.deb`, sigue
  usando `/usr/bin/python3` y no ve nada de lo que hay dentro del venv.

Activar el entorno es solo una comodidad de `PATH`. Lo que importa es **qué
intérprete ejecuta el programa**. Una aplicación instalada con `.deb` corre con
el intérprete del sistema, así que un entorno virtual le es invisible salvo que
se lance con el Python del venv o se añada esa carpeta a `sys.path`.

### 2. `pip install --user` también está bloqueado

PEP 668 rechaza igualmente las instalaciones con `--user` en el Python del
sistema, salvo que se pase `--break-system-packages`. El consejo de Debian es
usar `apt`, `pipx` o un venv, no modificar el intérprete del sistema.

### 3. `--break-system-packages` no es una opción para un paquete

Existe como válvula de escape para usuarios tercos. Puede pisar archivos que
gestiona `apt` (por ejemplo un NumPy del sistema) y ningún revisor de Debian
aceptará un paquete que lo pida. Nunca lo uses desde tu aplicación ni se lo
recomiendes a los usuarios.

## Lo que dice `pip`: los casos que sí se saltan

En el propio código de `pip` (`pip/_internal/commands/install.py`) la
comprobación de PEP 668 se salta únicamente cuando el destino no es «el entorno
actual»; es decir, cuando se pasa `--root`, `--target` o `--prefix`:

```python
installing_into_current_environment = (
    not (options.dry_run and options.json_report_file)
    and options.root_path is None
    and options.target_dir is None
    and options.prefix_path is None
)
if installing_into_current_environment and not options.override_externally_managed:
    check_externally_managed()
```

El útil aquí es `--target`.

## La forma limpia: `pip install --target`

```bash
/usr/bin/python3 -m pip install \
    --target "$HOME/.local/share/miapp/ocr-deps" \
    rapidocr onnxruntime
```

Qué hace:

- escribe los *wheels* y sus dependencias en una **carpeta normal** del usuario;
- **no** toca `/usr/lib/python3/dist-packages`;
- **no** necesita root, ni venv, ni activar nada;
- **no dispara el error de PEP 668**: el destino no es el entorno del sistema,
  así que `pip` no considera que esté modificando el intérprete gestionado;
- se desinstala o actualiza fácil: se borra la carpeta o se repite con
  `--upgrade`.

La pega: el intérprete del sistema no conoce esa carpeta. El programa tiene que
ponerla en la ruta de importación. Hay dos formas habituales:

**A. Un lanzador que fija `PYTHONPATH` (recomendado para un paquete Debian).**
La aplicación ejecuta el lanzador; el lanzador llama al Python del sistema con
la carpeta en `PYTHONPATH`:

```sh
#!/bin/sh
export PYTHONPATH="$HOME/.local/share/miapp/ocr-deps${PYTHONPATH:+:$PYTHONPATH}"
export MYAPP_MODELS="$HOME/.local/share/miapp/models"
exec /usr/bin/python3 "$HOME/.local/share/miapp/rapidocr_runner.py" "$@"
```

El *runner* imprime en stdout el texto reconocido (o el Markdown). La
aplicación principal solo necesita una función genérica de **ejecutar un script
y leer su stdout**, que puede ofrecer sin importar nada de PyPI. Así una
aplicación que corre con el intérprete del sistema puede usar un motor de PyPI
sin crear un entorno virtual y sin modificar el Python de Debian.

**B. Añadir la carpeta a `sys.path` dentro del proceso.**
La aplicación antepone la carpeta a `sys.path` e importa el paquete
directamente. Es más rápido (el motor queda cargado en el proceso), pero el
paquete principal pasa a cargar módulos instalados fuera de `apt`. Algunos
revisores lo aceptan si es opcional; la ruta del lanzador/Script es más fácil de
defender.

## La ventana de instalación

La instalación debe ser una **acción explícita del usuario**, nunca algo que
ocurre en silencio al arrancar:

1. Añade una entrada en el menú, por ejemplo **Opciones → Model Manager…**.
2. En esa ventana muestra las carpetas de destino y su tamaño, y un botón como
   **Instalar motor OCR**.
3. Al pulsarlo, ejecuta `pip install --target <carpeta del usuario>` en un hilo
   aparte y muestra la salida en la ventana.
4. Guarda los paquetes en una carpeta del usuario (por ejemplo
   `${XDG_DATA_HOME:-$HOME/.local/share}/miapp/...`), nunca en `/usr`.
5. Ofrece un botón para quitar o actualizar y otro para abrir la carpeta.
6. No descargues nada al construir el paquete ni al instalarlo: el archivo de
   Debian se construye sin red y el usuario espera que `apt install` no baje
   código de PyPI.

Una implementación pequeña y honesta usa el mismo `sys.executable -m pip` para
la instalación con `--target` y escribe un lanzador para la aplicación:

```python
import subprocess, sys
from pathlib import Path

deps = Path.home() / ".local/share/miapp/ocr-deps"
subprocess.run(
    [sys.executable, "-m", "pip", "install",
     "--disable-pip-version-check", "--no-input", "--upgrade",
     "--target", str(deps), "rapidocr", "onnxruntime"],
    check=True,
)
```

`sys.executable` es el mismo intérprete que ejecuta la aplicación (normalmente
`/usr/bin/python3`); `--target` deja su `site-packages` intacto.

## Los modelos de IA grandes van aparte

Los pesos de un modelo son datos, no paquetes de Python. Normalmente:

- pesan cientos de megas (demasiado para un `.deb` y para los espejos);
- tienen su propia licencia y procedencia, que hay que revisar;
- se descargan de un servidor externo que necesita red;
- cambian con independencia de la aplicación.

Descárgalos desde la misma ventana, solo cuando el usuario lo pida, a una
carpeta del usuario, y verifica cada archivo con un SHA-256 fijado. Así la
instalación inicial es pequeña, la decisión de licencia queda explícita y el
usuario puede borrar los modelos para recuperar espacio.

```
~/.local/share/miapp/ocr-models/
    PP-OCRv6_det_medium.onnx
    PP-OCRv6_rec_medium.onnx
    RapidTable_slanet_plus.onnx
```

Fijar la URL y la suma de comprobación también hace la descarga reproducible:
siempre obtienes la versión del modelo con la que se probó tu código.

## Si quieres que tu paquete lo acepten en Debian (packages.debian.org)

Entonces hay que separar las dos cosas:

1. **El paquete principal (`main`)** contiene la aplicación, el menú, el
   ejecutor genérico de scripts y el descubrimiento de plugins. **No** contiene
   llamadas a `pip`, **no** crea entornos virtuales, **no** descarga modelos y
   no depende de los paquetes que solo están en PyPI. Sigue siendo autocontenido,
   se construye sin red y todas sus dependencias son paquetes de Debian.
2. **Un segundo paquete, distribuido fuera del archivo de Debian** (releases de
   GitHub, tu propio repositorio, un PPA, etc.) aporta la ventana del Model
   Manager con las acciones de `pip install --target` y de descarga de modelos,
   y configura el paquete principal para que use su lanzador.

¿Por qué el segundo paquete no puede estar en el archivo de Debian? La Política
de Debian, sección 2.2.1, exige que los paquetes de `main` no necesiten
software que esté fuera de `main`; la Política de Python de Debian espera que
las aplicaciones usen el Python del sistema y módulos empaquetados por Debian.
Un paquete que en tiempo de ejecución descarga e instala código ejecutable desde
PyPI se salta `apt`/`dpkg` y no cumple el requisito de autocontención de `main`.
(Por eso los consejos de `pipx` y de los entornos virtuales van dirigidos a
usuarios que instalan aplicaciones, no a paquetes que se instalan sus propias
dependencias en tiempo de ejecución.)

La separación deja el paquete principal apto para `main` y, a la vez, ofrece la
comodidad de «instalar el OCR desde el menú» a quien instala la versión de
GitHub. Los dos paquetes son independientes: el principal sigue siendo
totalmente usable sin el complemento.

Si el paquete va para `contrib` o para un archivo privado, la misma separación
sigue ayudando: el principal no lleva el instalador y el complemento se puede
publicar por separado.

### Cómo encuentra el paquete principal al complemento

Basta con un contrato de plugin sencillo. El complemento expone un *entry
point* y el principal lo descubre:

```toml
# en el pyproject.toml del complemento
[project.entry-points."miapp.plugins"]
ocr = "miapp_ocr.plugin:OcrPlugin"
```

El principal importa el plugin de forma perezosa, y el plugin configura un
ajuste genérico (por ejemplo `ocr/backend = script`, `ocr/script_path =
<lanzador>`) cuando el usuario instala o elige un motor. Si el complemento no
está, el principal arranca igual y el backend genérico de scripts sigue
disponible.

## El patrón en una imagen

```text
+---------------------------+      acción del menú      +------------------------------+
|  miapp (.deb en main)     | ------------------------> |  miapp-ocr (.deb aparte)     |
|  sin pip, sin venv        |                           |  ventana Model Manager       |
|  backend Script genérico  | <------------------------ |  pip install --target        |
+---------------------------+  configura la ruta        |  descarga modelos (SHA-256)  |
          |                                             +------------------------------+
          | ejecuta el lanzador (subproceso)
          v
  /usr/bin/python3  +  PYTHONPATH=~/.local/share/miapp/ocr-deps
  el runner lee MYAPP_MODELS=~/.local/share/miapp/ocr-models
```

## Ejemplo real: ksnip-pyqt6

La herramienta de capturas ksnip-pyqt6 sigue exactamente este diseño:

- `ksnip-pyqt6` es el paquete autocontenido para Debian `main`. Su Model Manager
  (cuando no hay complemento) solo informa de qué motores OCR hay presentes o
  cómo configurar un script externo.
- `ksnip-pyqt6-ocr` es un paquete aparte (releases de GitHub). Su Model Manager
  ofrece **RapidOCR** (se instala con
  `pip install --target ~/.local/share/ksnip-pyqt6/ocr-deps`) y **PaddleOCR**
  (un entorno virtual privado).
- Los modelos (detectores/reconocedores PP-OCRv6 y el modelo de tablas SLANet+)
  se descargan a `~/.local/share/ksnip-pyqt6/ocr-models` solo cuando el usuario
  pulsa **Descargar modelos OCR**, con verificación SHA-256.
- El complemento escribe un lanzador que exporta `PYTHONPATH` y
  `KSNIP_OCR_MODELS`, y apunta el backend Script del principal a ese lanzador.
  El paquete principal nunca ejecuta `pip`, nunca importa el motor directamente
  y nunca toca el Python del sistema.

## Lista de comprobación para desarrolladores

- [ ] El `.deb` principal no tiene llamadas a `pip`, ni creación de venv, ni
      descargas.
- [ ] El `.deb` principal funciona sin el complemento.
- [ ] La instalación solo se dispara desde una acción del menú/ventana.
- [ ] `pip install --target` escribe en una carpeta del usuario, no en `/usr`.
- [ ] Los modelos van aparte, fijados por URL + SHA-256, y se descargan bajo
      demanda.
- [ ] El lanzador de la aplicación pone la carpeta de dependencias en
      `PYTHONPATH` (o en `sys.path`) y la de modelos en una variable de entorno.
- [ ] Quitar el complemento (o borrar sus carpetas) no rompe la aplicación
      principal.
- [ ] La documentación explica que `sudo pip`, `--break-system-packages`,
      `pip install -e` en el Python del sistema y `--user` no están soportados.
- [ ] Las pruebas cubren el caso sin complemento y el caso sin modelos.

## Preguntas frecuentes

**¿Puedo usar un entorno virtual dentro del complemento?**
Sí. Un venv privado más un lanzador es igual de limpio y es lo que hace el motor
PaddleOCR. `--target` es más sencillo cuando solo necesitas una carpeta de
paquetes y un `PYTHONPATH`: no copia el intérprete, no hay activación ni
`pyvenv.cfg`.

**¿`pip install --target` choca con la versión de Python de Debian?**
Instala *wheels* resueltos para el Python del sistema (por ejemplo CPython 3.13
en Debian 13). Los *wheels* tienen que tener una compilación compatible; pip
elige los correctos según el intérprete con el que se ejecuta.

**¿Por qué no meter los *wheels* dentro del `.deb`?**
Sería llevar copias de librerías que gestiona Debian, violar las reglas del
archivo y multiplicar el tamaño del paquete. La carpeta del usuario además hace
que la actualización y el borrado sean independientes de `dpkg`.

**¿Y las compilaciones congeladas (PyInstaller/Nuitka)?**
No hay Python del sistema donde instalar. Las compilaciones congeladas o llevan
el motor y los modelos dentro (la compilación OCR de Windows lo hace) o usan un
script externo. La ventana del menú solo tiene sentido cuando la aplicación
corre sobre el Python del sistema.

**El complemento no está en Debian: ¿eso es un problema?**
Para tu paquete principal, no: `main` no puede depender de él y no lo hace.
Quien quiera la comodidad instala el complemento desde su propia página de
releases; quien no, se queda con el paquete principal y un script externo.

# Instalador y actualizaciones de ConXml

## Entrega al usuario

Para una instalación nueva, descarga el Setup desde las [publicaciones de ConXml](https://github.com/Slush-04/ConXml/releases/latest). En [v0.3.0](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0) se distribuyen el instalador y el ZIP para Windows x64 con sus archivos `.sha256` y `.sig.json`. La rama `main` incorpora [cambios posteriores](cambios.md) que requieren una nueva compilación para llegar a los equipos instalados.

El archivo `ConXml-Setup-X.Y.Z-windows-x64.exe` incluye la interfaz gráfica, la CLI, Python, dependencias y recursos. Instala por usuario en `%LOCALAPPDATA%\Programs\ConXml`, crea accesos directos y ofrece **Abrir ConXml** al finalizar. La versión instalada aparece en el título de **Ayuda** y en `conxml-cli.exe --version`.

### Carpeta de datos

En una instalación nueva, la interfaz permite elegir la carpeta de clientes, catálogo, XML y respaldos. La ubicación se guarda en `%LOCALAPPDATA%\ConXml\ubicacion-datos.json`. Si la carpeta deja de estar disponible, conecta la unidad o recupera la carpeta antes de abrir ConXml otra vez. Para ver la ubicación activa usa **Configuración → Almacenamiento → Abrir datos locales**.

Se conserva el expediente anterior si ya existe en `%LOCALAPPDATA%\ConXml\data`. Si falta y existe una carpeta `data` junto al ejecutable, el programa intenta migrar esa copia. Conserva los originales mientras revisas las rutas de XML externos. La variable `CONXML_DATA_DIR` tiene prioridad sobre la carpeta recordada.

Antes de migrar, cierra otras instancias de ConXml. Para llevar datos de una instalación portátil a otra ubicación, consulta [PDF y respaldos](pdf-y-respaldos.md#respaldos).

## Publicación desde el Administrador

1. Solicita **Windows build** en `main` con la versión estable `X.Y.Z`. Aunque las fuentes indiquen `0.2.32`, el flujo sincroniza la versión solicitada en la copia temporal de `src/conxml/__init__.py`, `pyproject.toml` y `conxml.spec`. Sus componentes numéricos deben estar entre 0 y 65535, sin ceros iniciales.
2. Identifica la ejecución exitosa, la edición y el commit. La compilación deja los paquetes en `ConXml-Windows-dist` y sus metadatos en `ConXml-Build-Manifest`. El editor puede [firmar desde el manifiesto o con los archivos descargados](firma-actualizaciones.md#firmar-y-publicar-una-versión).
3. Solicita **Windows publish** con el mismo número de versión, ID de compilación, título, notas y firmas. El flujo verifica los binarios, crea o reanuda el borrador correspondiente y publica la versión. El [contrato del Administrador](flujo-administrador.md) detalla las entradas y permisos.

## Aviso y aplicación

En Windows x64, ConXml comprueba las publicaciones al abrir la ventana principal y cada seis horas. Cuando encuentra una versión estable superior con paquete compatible y firma válida, aparece **Actualizar** al pie de la barra lateral. Con la barra contraída verás una flecha animada. Pasa el cursor sobre ella para identificar la versión disponible.

1. Pulsa **Actualizar** y revisa la versión, tamaño y mejoras. Al aceptar, se muestra el progreso de descarga. El programa da prioridad al ZIP de actualización directa y admite el Setup interactivo como alternativa.
2. La descarga se guarda en `%LOCALAPPDATA%\ConXml\updates` por defecto. ConXml comprueba tamaño y SHA-256 antes de renombrar el archivo temporal. Una descarga incompleta se descarta.
3. En **Instalar actualización**, confirma la instalación. ConXml guarda la sesión y crea un respaldo. Si faltan XML en sus rutas originales, informa del número de archivos ausentes y solicita confirmación antes de continuar.

Para el paquete ZIP, genera `actualizar.ps1`, espera su confirmación de arranque
y cierra ConXml. El helper respalda los ejecutables, los reemplaza, inicia la nueva
instancia y busca su ventana tanto en el proceso lanzado como en sus descendientes
con la misma ruta de ejecutable (PyInstaller onefile).

El relanzamiento usa `PYINSTALLER_RESET_ENVIRONMENT=1` para no reutilizar los
recursos temporales de la instancia anterior, conforme a la
[documentación de PyInstaller](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#using-sys-executable-to-spawn-subprocesses-that-outlive-the-application-process).
Los respaldos de binarios quedan en `updates/backup/attempt-*`, separados por intento.
Si falla la copia o el arranque, el helper detiene los procesos que lanzó, espera
su salida y restaura con reintentos y comprobación SHA-256. Sólo relanza después
de restaurar todos los archivos afectados; si falla, conserva el respaldo y lo
informa sin afirmar que se recuperó la versión anterior.

Los registros están en `%LOCALAPPDATA%\ConXml\logs` por defecto. `actualizacion.log` guarda
las etapas y `actualizacion-launcher.log` captura también los errores tempranos de
PowerShell. Si no puede crear la ventana de progreso, continúa escribiendo el log.
Si el helper no confirma su arranque en 15 segundos, la aplicación permanece abierta.
`SystemExit(0)` y `SystemExit(None)` se propagan sin diálogo de fallo de arranque.

El Setup interactivo sigue disponible para instalación inicial y recuperación.
Si la versión instalada genera un `actualizar.ps1` defectuoso, cierra ConXml e
instala el Setup corregido sobre la misma carpeta. Así conservas los datos sin
desinstalar la aplicación. Descarta el script defectuoso. El ZIP nuevo depende
del script que genera la versión instalada para aplicar la actualización.

La API y todas las redirecciones usan HTTPS y orígenes GitHub permitidos; el
instalador debe pertenecer a la versión y repositorio fijados. La firma Ed25519
independiente autentica sus metadatos y SHA-256 con la clave pública incorporada.
Un cambio de archivo y digest en GitHub no basta para superar esa comprobación.
Esta entrega no incluye Authenticode; Windows puede mostrar el editor como
desconocido. La firma reconocida por Windows es una opción distinta que requiere
certificado o servicio de firma.

## Compilar localmente en Windows

Instala Python 3.13 **x64** e Inno Setup **6.3 o posterior** en el equipo de build.
Esta compilación genera archivos para pruebas locales. La publicación se hace por separado.
En PowerShell desde la raíz, sustituye la versión ilustrativa por la que quieras compilar. El script de versión modifica la copia de trabajo local.

```powershell
# Para un build manual nuevo (elige una versión superior a la distribuida):
py -3.13 scripts/release_version.py 0.3.1
.\scripts\build_installer.ps1
# Si ISCC está en otra ubicación:
.\scripts\build_installer.ps1 -ISCC 'C:\ruta\ISCC.exe'
```

Obtendrás `dist\installer\ConXml-Setup-0.3.1-windows-x64.exe`, `dist\ConXml-0.3.1-windows-x64.zip` y los dos archivos `.sha256`.
El script crea `.venv` si falta, instala dependencias, comprueba versiones y ejecuta
las pruebas, PyInstaller e Inno Setup. Los rangos de dependencias en
`pyproject.toml` permiten que dos compilaciones del mismo código usen versiones
distintas. Firma los archivos de la ejecución que vayas a publicar.

## Prueba reproducible en Mac

Usa datos de prueba independientes. Abre una terminal en la raíz del proyecto e inicia la demostración.

```bash
.venv/bin/python scripts/demo_updates.py --mode update
```

En otra terminal, abre la aplicación desde la misma carpeta.

```bash
CONXML_UPDATE_DEMO_URL=http://127.0.0.1:8765/latest \
CONXML_DATA_DIR=/tmp/conxml-demo PYTHONPATH=src \
.venv/bin/python -m conxml.ui_main
```

Crea un cliente de prueba y entra al programa. Pulsa **Actualizar** cuando aparezca la flecha y acepta
la descarga. ConXml comprueba el archivo ficticio y muestra su ruta.
**La demostración nunca ejecuta el archivo descargado.**
El binario empaquetado ignora completamente `CONXML_UPDATE_DEMO_URL`.
Detén el servidor y reinícialo con `--mode corrupt`, `truncated`, `offline`,
`current`, `missing`, `draft` o `incompatible`. Reinicia la aplicación para
consultar de nuevo. En `corrupt` y `truncated` la descarga se debe rechazar.
En los demás escenarios se oculta la actualización o se informa del fallo de conexión. Los datos de clientes de prueba
siguen en `/tmp/conxml-demo`. El error de consulta conserva un aviso previamente
obtenido, pero su descarga todavía debe pasar todas las validaciones.

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/release_version.py --check
```

Las pruebas HTTP abren solo loopback (127.0.0.1), sin servicios externos.

## Validación de cada candidata en Windows

1. Instalar desde cuenta estándar sin Python. Probar GUI, CLI, importación XML,
   exportes Excel/PDF, recursos e iconos; confirmar apertura al finalizar.
2. Crear cliente, XML y preferencias, cerrar con respaldo. Publicar un build nuevo;
   comprobar aviso, descarga, respaldo previo e instalación con otra GUI abierta.
3. Abrir la nueva versión y confirmar catálogo, XML, sesión, preferencias y respaldos.
   Probar también rutas XML externas y una instalación portable antigua.
4. Probar cancelar descarga/asistente, falta de red/espacio y archivo alterado.
   Desinstalar y verificar que el expediente sigue presente; reinstalar y recuperarlo.

La ejecución automática en Windows realiza comprobaciones de instalación y actualización mediante `scripts/test_installed_update.ps1`. Para el recorrido manual en el equipo de destino, consulta [Pruebas de distribución](../Tasks/Pruebas-distribucion.md).

## Antecedentes de validación

Estos resultados corresponden a ensayos anteriores. Para conocer los resultados de otra versión, consulta la ejecución que generó su instalador.

Validación local realizada: **160 pruebas pasaron**, con una prueba de integración
SAT excluida por la configuración del proyecto. Incluye servidor HTTP real en
loopback, aviso y descarga en la GUI Mac en un proceso aislado, descarga alterada
o incompleta, ausencia de red, versiones incompletas/incompatibles, conservación
de archivos y migración. En esa revisión se simularon el inicio del instalador y el orden de
respaldo y cierre. El procedimiento anterior explica cómo validarlos en Windows. Se verificaron sintaxis YAML, compilación de módulos
Python, sincronización de versiones y límite numérico del recurso Windows.

En aquella ejecución alojada de Windows se omitieron cinco comprobaciones de
geometría que requieren un escritorio físico mayor que el escritorio virtual del
runner. Se ejecutaron las pruebas de geometría independientes del monitor. Para
repetir las cinco comprobaciones omitidas usa Windows con una pantalla física.

## Archivos de implementación

- `src/conxml/updates.py`: consulta, compatibilidad, descarga, hashes y lanzamiento.
- `src/conxml/ui/actualizaciones.py` y `ui/app.py`: icono, hilo de consulta, confirmaciones,
  respaldo, inicialización y mutex de Windows.
- `src/conxml/config.py`: ubicación persistente, carpetas y copia de datos anteriores.
- `installer/conxml.iss`, `scripts/build_installer.ps1`, `scripts/build_exe.ps1`:
  asistente de instalación y compilación.
- `.github/workflows/windows-release.yml`: compilación, instalación de prueba y manifiesto.
- `.github/workflows/windows-publish.yml`: publicación explícita de un build aprobado.
- `scripts/release_version.py`, `src/conxml/__init__.py`, `pyproject.toml`,
  `conxml.spec`: versión consistente para código, paquete y bundle.
- `scripts/demo_updates.py`, `tests/test_updates.py`, `tests/test_config_installer.py`:
  demostración HTTP, interfaz, fallos, integridad y persistencia.
- `tests/test_ui_responsive.py`: expectativa de filtros de Bóveda actualizada a su
  comportamiento existente; verifica que la carpeta externa se lee completa.
- `README.md` y esta guía: entrega, activación, pruebas y límites.

## Regresión del actualizador (8 de octubre de 2026)

Ejecutar `python -m pytest tests/test_updates.py tests/test_startup.py tests/test_updater_recovery.py -q`.
La prueba del helper requiere `powershell.exe` o `pwsh` en PATH. Ejecuta PowerShell
con archivos reales y procesos simulados, comprueba también la sintaxis del script
completo y cubre ventana en el hijo, salida del lanzador, fallo de arranque, bloqueo
temporal/permanente, fallo de respaldo/copia y confirmación de arranque del helper.
Resultado local: 45 pruebas aprobadas usando PowerShell 7.4.6 en macOS. Esto no
sustituye una prueba con PowerShell 5.1 y el ejecutable PyInstaller real en Windows.
La corrección de código no compila ni publica una Release por sí sola.

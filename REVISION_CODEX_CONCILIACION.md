# Revisión local para Codex: Conciliación SAT vs ConXml

**Estado: implementado localmente por Slush, pendiente de revisión por Codex.** Rama `antigravity/installer-fix`, HEAD base `99a1470`; los cambios siguen sin commit. No publicar ni hacer push. Esta nota es para revisión local.

**Objetivo:** terminar [el trabajo de conciliación del chat compartido](https://chatgpt.com/s/cx_6b23510166308191b5d0328ab603b155): comparar por cliente, RFC, mes y dirección el inventario del SAT y el catálogo de ConXml; detectar faltantes, cancelaciones y diferencias; incorporar archivos ya descargados, guardar historial y exportar a Excel.

## Qué revisar

| Archivo | Aportación de esta sesión |
| --- | --- |
| `src/conxml/conciliacion.py` | Lectura acotada de TXT/ZIP locales (`leer_archivos`) y moneda esperada del SAT en el resultado de `comparar`. |
| `src/conxml/sat/conciliar.py` | `recuperar_local` incorpora solo XML vigentes faltantes o dañados del cliente y periodo activos. `_recuperar` valida UUID, RFC/dirección, fecha, importe, tipo y moneda cuando aplica. Prueba que un mismo UUID con contenidos distintos se rechace y no se sobrescriban originales ni se asocien XML a otro cliente. |
| `src/conxml/ui/pantalla_conciliacion.py` | `revisar` y `PantallaConciliacion` usan archivos locales y revalidan el cliente al mostrar resultados. Verifica historial, Excel y que **Ir a Descargas SAT** solo navegue. |
| `tests/test_conciliacion_sat.py`, `tests/test_ui_design.py`, `docs/uso.md` | Agregué el flujo sintético y los rechazos; corregí el fixture de tamaños para ignorar pantallas aún no creadas; documenté solo **Conciliación SAT con archivos locales**. |

**Ya existía antes de esta sesión:** Codex había dejado la pantalla, el comparador, el historial, Excel y sus enlaces parciales en menú y otras vistas, más cambios en catálogo, servicios y otras pruebas. Los cuatro archivos de conciliación ya aparecían como `??`; no son enteramente nuevos de Slush. No reviertas ni edites cambios ajenos a esta revisión.

**Límite:** la descarga sigue manual, fuera de esta pantalla. Usa **Comprobantes → Conciliación SAT → Importar metadatos** (TXT/ZIP), **Comparar local** y **Incorporar XML** (XML/ZIP ya descargados). Una fuente manual no confirma cobertura completa. No se probó conexión real, no se añadieron solicitudes desde esta pantalla y no se usaron e.firma, credenciales, expedientes ni documentos reales.

## Repetir las pruebas en la Mac

Resultados locales: **23 pruebas funcionales y 5 de interfaz** (incluidas 880×600, 900×650 y 1280×800). Datos ficticios, sin red; la interfaz requiere una sesión gráfica activa. Ejecuta desde la raíz del checkout con el entorno existente `.venv-mac`, sin instalar nada. El bloque usa archivos temporales, no permite leer datos privados del directorio del usuario ni escribir en el checkout, y comprueba el bloqueo IPv4/IPv6.

```bash
python3 -I -B - <<'PY'
import os, pathlib, subprocess, tempfile

repo, home = pathlib.Path.cwd().resolve(), pathlib.Path.home().resolve()
tests = repo / 'tests'
python = repo / '.venv-mac/bin/python'
assert (tests / 'test_conciliacion_sat.py').is_file() and python.is_file()
inner = '''
import errno, os, socket, sys
for family, address in [(socket.AF_INET, ('127.0.0.1', 0)),
                        (socket.AF_INET6, ('::1', 0, 0, 0))]:
    with socket.socket(family) as s:
        try:
            s.connect(address)
        except OSError as e:
            assert e.errno in (errno.EPERM, errno.EACCES), e
        else:
            raise AssertionError('La red no está aislada')
sys.path.insert(0, sys.argv[1])
import pytest
rc = pytest.main(sys.argv[2:])
sys.stdout.flush(); sys.stderr.flush(); os._exit(rc)
'''
for gui in (False, True):
    with tempfile.TemporaryDirectory(prefix='conxml-revision-', dir='/tmp') as d:
        t = pathlib.Path(d).resolve()
        for name in ('home', 'datos', 'temp'):
            (t / name).mkdir()
        gui_ipc = ('(allow network-bind (local unix-socket)) '
                   '(allow network-inbound (local unix-socket)) '
                   '(allow network-outbound (remote unix-socket)) ') if gui else ''
        inputs = ' '.join(f'(require-not (subpath "{repo / p}"))'
                          for p in ('src', 'tests', '.venv-mac'))
        rule = ('(version 1) (allow default) (deny network*) ' + gui_ipc +
                f'(deny file-write* (subpath "{home}")) '
                f'(deny file-read-data (require-all (subpath "{home}") {inputs}))')
        env = {'HOME': str(t/'home'), 'CONXML_DATA_DIR': str(t/'datos'),
               'TMPDIR': str(t/'temp'), 'PATH': '/usr/bin:/bin',
               'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
        suite = 'test_ui_design.py' if gui else 'test_descarga_masiva.py'
        pick = ('vista_sin_red or controles_no_desbordan or resumen_vacio'
                if gui else 'not vista_sin_red')
        subprocess.run(['/usr/bin/sandbox-exec', '-p', rule, str(python), '-I', '-B',
                        '-c', inner, str(repo/'src'), '-c', '/dev/null',
                        '--rootdir', str(tests), '--confcutdir', str(tests), '-q',
                        '-p', 'no:cacheprovider', '--basetemp', str(t/'fixtures'),
                        str(tests/'test_conciliacion_sat.py'), str(tests/suite), '-k', pick],
                       check=True, env=env, cwd=tests)
PY
```

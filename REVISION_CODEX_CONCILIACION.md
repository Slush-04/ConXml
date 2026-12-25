# Conciliación SAT y catálogo de ConXml

Abre **Comprobantes → Conciliación SAT** para comparar un mes de emisión por cliente, RFC y dirección. La [guía de uso](docs/uso.md#conciliación-sat) explica los botones. Esta referencia ayuda a interpretar los resultados y a decidir cuándo conviene actualizar los datos.

## Qué se compara

Cada dirección se revisa por separado. ConXml cruza los UUID de los metadatos con todos los registros del catálogo de ese cliente y periodo, independientemente de la selección visible en Bóveda. Comprueba que exista el XML y que coincida con el catálogo. También contrasta los RFC, tipo, fecha, total, moneda cuando se informa y estatus disponible.

**Más opciones → Importar metadatos** acepta TXT del SAT delimitado por `~` o sus ZIP. **Incorporar XML** permite usar archivos XML o ZIP ya descargados. En ambos casos elige una dirección. Si el conteo informado por el SAT difiere de los UUID leídos, se conserva el corte anterior.

## Cómo interpretar los indicadores

| Indicador | Qué incluye | Qué puede quedar pendiente |
| --- | --- | --- |
| UUID comunes | UUID presentes en ambos inventarios | Un XML puede faltar en disco, estar dañado o tener datos distintos. |
| Cobertura XML vigentes | Proporción de UUID vigentes del SAT con archivo disponible y coherente con el catálogo | Puede haber discrepancias de estatus o registros solo locales. |
| Conciliación | Proporción de registros sin acción pendiente en la unión de los dos inventarios por dirección | Incluye cancelados del SAT. Un porcentaje alto no acredita por sí solo un mes cerrado. |

Por ejemplo, si el SAT tiene diez vigentes y los diez XML están disponibles y son coherentes, la cobertura es 100 %. Si hay además un UUID local ausente de ese corte, queda una revisión y la conciliación es de diez sobre once. Un guion indica que falta una fuente seleccionada o que el porcentaje carece de denominador.

**Recuperar** reúne vigentes sin archivo utilizable. **Revisar** incluye diferencias que requieren contraste. **Sin validar** indica que falta la fuente para decidir. Cuando el SAT marca un comprobante como cancelado, la fila se consulta en **Cancelaciones** y se conserva el detalle sobre su archivo.

## Cierre de cada dirección

| Estado | Siguiente paso |
| --- | --- |
| Pendiente SAT | Revisa el folio o la reserva antes de solicitar otro. |
| Sin conciliar | Solicita metadatos o importa los que ya tienes. |
| Pendientes | Recupera o revisa los UUID señalados. |
| Cobertura sin confirmar | Obtén un corte del SAT con conteo comprobado después del final del mes. Una importación manual sirve para comparar y queda como fuente parcial. |
| En curso | Vuelve a consultar una vez cerrado el periodo. |
| Conciliado | El periodo pasado tiene un corte completo, sin diferencias ni solicitudes pendientes. Consulta el historial si necesitas comparar revisiones. |

**Resumen → Estado actual** calcula la situación con el catálogo disponible. **Historial** conserva los resultados registrados anteriormente. Para registrar otra revisión sin contactar al SAT, usa **Más opciones → Actualizar comparación local**.

## Cómo continuar un folio

1. En **Descargas SAT**, filtra por **Conciliación** y comprueba periodo, dirección y folio. Si sigue en proceso, usa **Consultar avance**. Si hay un ZIP local con incorporación pendiente, esta opción permite reintentar sin pedir otro paquete.
2. Ante **Envío por confirmar**, comprueba si se recibió la solicitud antes de liberar la reserva. Liberar permite volver a solicitar y no cancela un trámite remoto. Un rechazo de metadatos requiere revisión. La [división de periodos](docs/descarga_xml.md#si-el-sat-rechaza-el-periodo-con-5002) corresponde a descargas de XML.
3. Con **SAT 5008** se agotaron las descargas del folio. Revisa los XML que ya tengas o incorpóralos desde otra descarga. Al registrar una comparación con corte SAT completo, sin diferencias y con todos los objetivos verificados, ConXml archiva el error de ese folio.
4. Para un lote de XML recuperado del SAT, el programa comprueba que los objetivos sigan siendo recuperables. Puede conservar los válidos y señalar versiones contradictorias del mismo UUID. Revisa el detalle antes de reintentar.

## Revisión anual y reportes

El [Visor fiscal SAT](docs/uso.md#visor-fiscal-sat) utiliza XML y estatus locales para explicar las cantidades en MXN. Un REP emitido en enero puede aportar a diciembre del año anterior por su fecha de pago. Para localizarlo, revisa también el mes de emisión.

El Excel de conciliación separa dirección, importes, faltantes, dañados, diferencias, recuperaciones, cancelados e historial. La exportación desde **Pendientes** puede limitarse a los filtros activos. El [Excel de Pagos-PPD](docs/configuraciones/vistas-conciliacion-de-pagos.md) sirve para revisar aplicaciones y saldos de facturas.

## Referencias de desarrollo

- `src/conxml/conciliacion.py` compara fuentes, calcula cierres, registra historial y exporta.
- `src/conxml/sat/conciliar.py` reserva solicitudes y valida XML. `sat/metadatos.py` planifica meses y reanuda folios.
- `src/conxml/ui/seguimiento_metadatos.py` coordina el seguimiento. `src/conxml/visor_fiscal.py` calcula los importes y su desglose.
- Los casos de `tests/test_conciliacion_sat.py`, `tests/test_visor_fiscal.py` y `tests/test_solicitudes_rep.py` cubren vías de recuperación, aislamiento, periodos y cálculos. Véase el [plan de distribución](Tasks/Pruebas-distribucion.md).

## Antecedente de revisión local en macOS

El siguiente procedimiento corresponde a la revisión inicial con archivos locales. El alcance y los nombres de pruebas han cambiado desde entonces. En aquella revisión se ejecutaron **23 pruebas funcionales y 5 de interfaz** con datos ficticios y sin conexión. La interfaz requiere una sesión gráfica activa. Se usaron resoluciones de 880×600, 900×650 y 1280×800. Ejecuta desde la raíz del checkout con el entorno existente `.venv-mac`, sin instalar nada. El bloque usa archivos temporales, no permite leer datos privados del directorio del usuario ni escribir en el checkout, y comprueba el bloqueo IPv4/IPv6.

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

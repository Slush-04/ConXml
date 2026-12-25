# Pruebas previas a distribuir ConXml

La [versión v0.3.0 de Windows](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0) sirve como referencia para ensayar la actualización. Las fuentes declaran `0.2.32` incluso después de esa publicación. Identifica el paquete por versión compilada, commit, edición, plataforma y SHA-256. Consulta el [tablero de lanzamiento](Lanzamiento.md) y la [guía del piloto](Piloto.md).

## Regresión de los cambios en desarrollo

Estos escenarios quedan por documentar en la próxima candidata. Para los casos de red usa respuestas simuladas y datos sintéticos. Registra los ensayos con servicios reales por separado, indicando el entorno autorizado. Los archivos enlazados describen casos automatizados disponibles.

| Área | Escenario y resultado esperado | Referencia |
| --- | --- | --- |
| Descargas SAT | Simular una solicitud principal y una complementaria para REP. Si falla la segunda, conservar el primer folio y reintentar solo el intervalo pendiente. Ante un 5002, comprobar que los tramos cubren todo el intervalo sin duplicarse. | [REP](../tests/test_solicitudes_rep.py) · [Seguimiento](../tests/test_seguimiento_sat.py) |
| Conciliación mensual | Comparar ambas direcciones con XML faltantes, dañados y cancelados. Comprobar las acciones y el Excel filtrado. Una fuente manual deja la cobertura sin confirmar. Retomar un folio pendiente sin repetir el envío. | [Conciliación](../tests/test_conciliacion_sat.py) |
| Visor fiscal anual | Revisar importes en MXN, UUID únicos y exclusiones por concepto. Comprobar que el plan de metadatos separa direcciones, omite meses futuros y detiene nuevos envíos al cambiar de cliente. | [Visor fiscal](../tests/test_visor_fiscal.py) |
| Pagos-PPD | Aplicar un pago a varias facturas y filtrar por fecha de pago. Verificar las cinco hojas, la pestaña activa, el saldo de la última parcialidad y el resumen por cliente y moneda. | [Periodo](../tests/test_pagos_periodo.py) · [Excel](../tests/test_excel_pagos.py) |
| Nóminas | Comprobar días pagados, identificadores con ceros iniciales, neto y diferencia con el CFDI. Aplicar un filtro en Excel y contrastar subtotales y filas visibles. | [Nóminas](../tests/test_nomina.py) |
| Tablas | Usar más de 150 filas. Una columna con un cero o con datos solo en otra página sigue siendo visible. Verificar orden, selección y desplazamiento al cambiar de página o cliente. | [Consultas](../tests/test_visor_sql.py) · [Tabla](../tests/test_tabla_visor.py) · [Paginación](../tests/test_visor_paginado_ui.py) |
| PDF | Verificar el desglose de impuestos locales y los UUID únicos de cada ZIP. Ensayar en macOS los ajustes de página y ancho, el porcentaje de zoom y el cambio de página. | [PDF](../tests/test_pdf.py) · [Vista previa](../tests/test_ui_pdf_local.py) |
| Actualización | Confirmar que la barra lateral avisa de una versión compatible. Verificar notas, descarga, respaldo, reapertura y recuperación de una instalación fallida en el equipo de destino. | [Actualizador](../tests/test_updates.py) · [Instalador](../docs/instalador-actualizaciones.md) |

Anota por caso el resultado observado, las omisiones y los pasos para reproducir cualquier diferencia. Distingue los resultados en fuentes de los obtenidos con el paquete instalado.

## Evidencia de la sesión del 19 de diciembre de 2026

La decisión provisional de ese corte fue mantener el piloto local con datos ficticios. Los resultados, hallazgos y mediciones de esa sesión corresponden a las candidatas 0.2.32 identificadas en este registro.

- Regresión en entorno limpio actualizado en macOS, 669 aprobadas, 16 omitidas y dos integraciones externas excluidas en 471,53 segundos. El caso omitido de PyInstaller pasó en el entorno local. Quedan 15 casos del actualizador que requieren PowerShell o Windows y dos integraciones de Buzón y consulta SAT. El cierre de Tk no se repitió en la segunda ejecución completa.
- Se añadieron cuatro casos de integridad y concurrencia en [test_integridad_catalogo.py](../tests/test_integridad_catalogo.py) y cuatro casos de validación XML en [test_cfdi_seguridad.py](../tests/test_cfdi_seguridad.py).
- En el entorno local actualizado pasaron 109 casos seleccionados y las dos pruebas de distribución de ensayo. Los grupos se solapan con la regresión completa.
- **Cierre de Tk en macOS, corrección verificada en fuentes.** El informe de macOS del 19 de diciembre de 2026 a la 01:01:41 muestra SIGTRAP en el hilo 15, Thread-14 (work), al liberar una función y destruir el intérprete de Tk (Tkapp_Dealloc, Tcl_DeleteInterp, Tcl_AsyncDelete). El hilo principal procesaba eventos de geometría. Tanto actualizaciones como licencias usaban una función llamada work que retenía la vista. La traza no distingue cuál intervino.
- [Dos pruebas de cierre](../tests/test_ui_cierre_hilos.py) reprodujeron la liberación de la vista en el hilo secundario antes de la corrección. Ahora cada hilo conserva solo el servicio, la cola y los parámetros necesarios. Ambos casos pasan y los hilos llevan nombres distintos. Se completaron además 40 cierres de ventanas Tk reales con consultas simuladas pendientes, 20 por ruta. Se comprobó que la ventana se liberaba antes de desbloquear la consulta.

### Verificación empaquetada en macOS ARM64

ConXml 0.2.32 trial, Python 3.14.6 y PyInstaller 6.22.2. El ejecutable de la candidata local tiene SHA-256 `bc80661878d4b5ef603fc4ca86bb0e76374f2334ce29eaf33d9fa838f8d4fb63`. La verificación local con codesign pasó. No acredita notarización.

- Paquete estándar, tres procesos con perfiles temporales independientes y llavero nulo. Los tres alcanzaron el ciclo de eventos de Tk en la pantalla de activación. Se pidió la salida con NSRunningApplication. Los tres terminaron con código 0.
- Copia de diagnóstico con punto de entrada de pruebas. Los módulos empaquetados de licencias y actualizaciones coincidieron byte por byte con los originales. Tras corregir un método ausente en el simulador de avisos, se ejecutaron cuatro procesos de diez ciclos. Las 20 vistas de licencia y las 20 de actualización se liberaron en MainThread antes de permitir que terminara la consulta simulada. Los cuatro procesos terminaron con código 0.
- No se reprodujo el cierre inesperado. La verificación cubre las dos vistas de forma aislada. No se activó una licencia real ni se reprodujo una sesión completa con servicios externos.

## Hallazgos y correcciones

- **Pérdida de relaciones al limpiar el catálogo.** Un fallo simulado al borrar el comprobante dejaba el registro sin asociación y eliminaba dos pagos y cuatro documentos relacionados. La limpieza ahora usa la transacción del catálogo y respeta la cancelación del lote exterior. Se comprueba el estado desde una conexión nueva y también la limpieza correcta. La documentación de [sqlite3 sobre executescript](https://docs.python.org/3/library/sqlite3.html#sqlite3.Cursor.executescript) explica el tratamiento de transacciones pendientes.
- **Dependencias.** pip-audit 2.10.1 informó 66 avisos sobre 38 paquetes del entorno inicial. Los identificadores pueden solaparse. La cifra incluye herramientas de desarrollo y compilación y no demuestra 66 fallos explotables en ConXml. Los mínimos se ajustaron según los avisos de la [API de PyPI](https://docs.pypi.org/api/json/). [Pillow 13](https://pypi.org/project/pillow/13.0.0/) requiere Python 3.11 o posterior. Tras actualizar los cinco paquetes en .venv-mac, la revisión de los mismos 38 paquetes devolvió cero avisos conocidos. El entorno limpio de pruebas pasó la auditoría de 34 paquetes tras actualizar también pip.
- **XML.** Se conservan los límites de lxml y el bloqueo de resolución de entidades y red. Los lectores de CFDI, nómina y pagos comparten ahora la misma política y rechazan documentos con DOCTYPE. La comprobación se hace después del análisis sintáctico. Queda pendiente medir consumo máximo y acordar límites de tamaño para XML y paquetes comprimidos. Referencia de [OWASP sobre procesamiento de XML](https://cheatsheetseries.owasp.org/cheatsheets/XML_External_Entity_Prevention_Cheat_Sheet.html).

| Paquete | Versión inicial | Mínimo corregido | Uso |
|---|---|---|---|
| Pillow | 12.3.0 | 13.0.0 | Imágenes |
| certifi | 2026.7.22 | 2026.10.18 | Certificados de confianza |
| urllib3 | 2.7.0 | 2.8.0 | Transporte HTTP |
| pypdf | 6.19.0 | 6.21.4 | Pruebas |
| setuptools | 84.0.0 | 84.1.0 | Compilación |

## Pruebas para cada candidata

Los criterios adaptan el [marco SSDF del NIST](https://csrc.nist.gov/pubs/sp/800/218/final) al manejo de información fiscal. Los umbrales de rendimiento son propuestas internas.

| Área | Criterio de aceptación | Evidencia o prueba pendiente |
|---|---|---|
| Dependencias y distribución | Resolver avisos aplicables y conservar inventario por plataforma. Verificar firma, edición, versión y procedencia del instalador y la actualización. | Repetir auditoría en el entorno de empaquetado y comprobar el binario final en equipo limpio. |
| Datos fiscales | Sin secretos en trazas, diagnóstico ni respaldos. Impedir mezcla de RFC y accesos entre clientes. | Casos locales de aislamiento, diagnóstico y respaldo. Verificar llavero y permisos del sistema en un perfil nuevo. Proteger los ZIP fiscales sin cifrar. |
| SQLite | Cero relaciones huérfanas, duplicados o cambios parciales tras cancelación. Los lectores solo ven datos confirmados. | Nuevas pruebas de lector, segundo escritor, fallo de borrado y cancelación. Se verifican relaciones con JOIN porque [integrity_check](https://www.sqlite.org/pragma.html#pragma_integrity_check) por sí solo no las garantiza. |
| Recuperación | Restaurar copia en otro perfil y cotejar UUID, pagos, importes y archivos. | Ensayar migración desde versión anterior, disco lleno y cierre abrupto en una copia desechable. |
| Exactitud fiscal | Coincidencia de totales, impuestos, periodos y redondeos en visor, Excel y PDF. | Mantener ejemplos de ingreso, egreso, REP, nómina y cancelados. Validar con revisión contable antes del piloto externo. |
| Rendimiento | Cero errores y cero escrituras en reimportación idéntica. Investigar aumentos de mediana superiores al 20 % bajo las mismas condiciones. | Medir también memoria, respuesta de la interfaz y lotes mixtos en Windows. |
| SAT y licencias | Recuperación tras desconexión, vigencia y revocación correctas, sin duplicar solicitudes. | Completar prueba autorizada con SAT, servicio y claves definitivas antes de ofrecer esas funciones. |

## Medición local

macOS ARM64, Python 3.14.6, SQLite 3.50.4. Tres catálogos temporales de 10.000 CFDI de ingreso cada uno, con UUID distintos. Medianas de tiempo transcurrido con [perf_counter](https://docs.python.org/3/library/time.html#time.perf_counter). Se excluyen generación de XML, selección de bóveda, red y dibujo de la interfaz. Hubo otras pruebas en paralelo.

| Operación | Mediana con dependencias actualizadas |
|---|---:|
| Importar 10.000 CFDI | 2,368 s |
| Reimportar sin escrituras | 2,239 s |
| Primera página con resumen | 32,95 ms |
| Última página reutilizando resumen | 33,26 ms |
| Primera página en catálogo de 50.000 registros, prueba independiente de cinco lecturas | 148,06 ms |

## Reproducción desde la raíz del proyecto

En un entorno virtual nuevo, usar un perfil de prueba sin datos reales. La configuración predeterminada de pytest excluye la integración real con el SAT.

```sh
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
python -m pip check
python -m pytest -q -ra
python scripts/benchmark_catalogo.py --cantidad 10000 --repeticiones 3
python Tasks/rendimiento.py
```

Para repetir la revisión de dependencias públicas en macOS, usar un auditor separado. El inventario debe incluir solo paquetes públicos con versiones exactas. Se excluye el proyecto editable local. [pip-audit](https://pypi.org/project/pip-audit/) consulta avisos publicados para esas versiones. Un resultado limpio no cubre el código propio, los componentes nativos incluidos ni avisos futuros.

```sh
directorio=$(mktemp -d)
python -m pip freeze --all --exclude-editable > "$directorio/paquetes.txt"
python -m venv "$directorio/auditor"
"$directorio/auditor/bin/python" -m pip install pip-audit
"$directorio/auditor/bin/pip-audit" --disable-pip --no-deps -r "$directorio/paquetes.txt"
```

## Antecedentes de la candidata 0.2.32 en macOS

### Piloto con licencia real en macOS

El servicio desplegado rechazó con HTTP 400 el formato con avisos. Con la misma identidad y licencia, la activación sin el campo opcional `controls` devolvió HTTP 200. La nueva candidata reintenta una vez ante `400 invalid_request`, conservando credenciales, telemetría y verificación de la firma. El servidor anterior no confirma avisos. Se ejecutaron 75 pruebas locales de licencias y avisos.

- Candidata de ensayo 0.2.32, SHA-256 del ejecutable gráfico `89e450d52f2bfbdabaa3748780c8115ce16c753420a0504f7b77cde169c9a962`. UpdateManager registró una licencia trial de un día y un equipo. El primer guardado desde Python falló en el llavero. La CLI empaquetada confirmó el permiso y lo reutilizó en procesos posteriores.
- La CLI importó ocho XML sintéticos y consultó el SAT público. Hubo ocho resultados «No Encontrado» y cero fallos. Se abrieron los dos Excel y SQLite devolvió «ok». El ejemplo de PDF se generó aparte desde fuentes. No se usó e.firma ni se enviaron expedientes reales.
- El servidor observó la interfaz activa. Al terminarla con NSRunningApplication el proceso salió con código 0 pero la sesión quedó marcada como interrumpida al siguiente arranque. Verificar esta vía de cierre y la persistencia del llavero entre ejecutables firmados antes de distribuir.

### Corrección del llavero en la interfaz de macOS

El estado activo en el servidor no garantiza que la ventana haya podido guardar el permiso. La captura de la edición anterior confirmó el fallo local. La candidata gráfica 35531b73 actualiza el registro de instalación con SecItemUpdate y solo crea uno nuevo si no se encontró. Conserva el registro existente si macOS rechaza la escritura. Pasaron 77 casos de licencias, avisos y llavero, incluida una prueba de escritura y lectura con un elemento temporal. En el perfil de ensayo se abrió la introducción tras validar la licencia sin introducir otro código.
La interfaz abrió el cliente de ensayo y se cerró con el botón rojo. El proceso terminó con código 0 y UpdateManager registró la sesión gráfica como cerrada, con 93 segundos de duración.

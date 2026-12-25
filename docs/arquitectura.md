# Arquitectura funcional

ConXml usa una interfaz de escritorio con CustomTkinter y una CLI que comparten el catálogo SQLite y los lectores de CFDI. Las rutas de código de esta guía parten de `src/conxml/`.

## De un XML al reporte

1. **Identidad.** El selector establece la clave del cliente. `pertenencia.py` vuelve a comprobar el RFC activo y determina si corresponde al emisor o al receptor. Las marcas de carpeta de `directorios.py` y `boveda.py` permiten detectar conflictos de propietario.
2. **Archivos.** La interfaz permite cargar una selección de Bóveda o copiar XML desde una carpeta externa. `sat/almacenamiento.py` organiza los paquetes de descarga y, si se eligió, conserva también el ZIP original. La importación por CLI puede mantener una referencia al archivo de origen.
3. **Catálogo.** `cfdi/` interpreta los XML. `catalog/importer.py` procesa lotes de hasta 250 archivos y `catalog/db.py` guarda los comprobantes y sus asociaciones. Un UUID puede pertenecer al catálogo de emisor y receptor. La selección visible de cada cliente se guarda aparte.
4. **Consulta.** `catalog/visor.py` usa `ConsultaVisor` y `LectorVisor` para filtrar, ordenar, paginar y resumir. En pagos, un rango de fecha de pago amplía la consulta al catálogo del cliente. Se aplica a movimientos y documentos relacionados, aunque el REP se haya emitido en otro periodo.
5. **Presentación.** `catalog/columnas_visor.py` y `catalog/filas_visor.py` definen los campos de pagos y nómina y calculan valores de los visores. `ui/tabla_visor.py` coordina la hoja de `tksheet`, la selección y la paginación. `ui/render_tabla.py` reutiliza celdas visibles al desplazar la tabla. `ui/columnas.py` combina las preferencias manuales con las columnas vacías de la consulta.
6. **Exportación.** `export/visor.py` recorre el resultado completo de pagos o nóminas sin limitarse a la página visible. `export/listado.py` genera el listado general. `export/pdf.py` lee el XML original y genera la representación individual o el lote. `diot.py` prepara un borrador independiente.

## Solicitudes y conciliación

| Componente | Responsabilidad |
| --- | --- |
| `sat/descarga_masiva.py`, `sat/solicitudes_rep.py` | Enviar solicitudes de CFDI, contrastar cobertura y planificar el periodo principal y el complemento de pagos posterior. |
| `sat/seguimiento.py`, `sat/archivo_solicitudes.py` | Verificar folios y paquetes, subdividir periodos ante 5002 y mantener la caché temporal de descargas. |
| `sat/periodicas.py`, `sat/autorizacion_periodica.py` | Coordinar horarios por cliente, bloqueo entre procesos y acceso autorizado al almacén del sistema. |
| `conciliacion.py` | Leer TXT o ZIP, comparar por cliente, RFC, mes y dirección, registrar cortes y exportar resultados. |
| `sat/conciliar.py`, `sat/metadatos.py` | Reservar envíos, validar la incorporación de XML, planificar el ejercicio y reanudar los folios de metadatos. |
| `ui/seguimiento_metadatos.py` | Mantener el seguimiento al navegar por el mismo cliente, coordinar avisos y detener el trabajo al cambiar de cliente. |
| `visor_fiscal.py`, `ui/visor_fiscal.py` | Leer XML y estatus locales, calcular cifras en MXN por mes y explicar importes y exclusiones. |

El catálogo conserva las solicitudes generales en `solicitudes_descarga` y sus relaciones en `sat_periodos_rep`, `sat_divisiones` y `sat_solicitudes_periodicas`. La conciliación usa tablas `cotejo_*` separadas. El estado actual puede recalcularse sin añadir otra entrada al historial. Consulta [los criterios de cierre](../REVISION_CODEX_CONCILIACION.md#cierre-de-cada-dirección) y [cuándo se requiere e.firma](automatizaciones-sat.md).

## Directorios y respaldos

`Config.base` determina la ubicación activa. `CONXML_DATA_DIR` tiene prioridad. En desarrollo se usa `data/` por defecto. En la aplicación empaquetada se recupera la [ubicación elegida al iniciar](pdf-y-respaldos.md#datos-y-sesión). Esta es una estructura típica con destinos predeterminados.

```text
<datos>/
├── catalogo.db
├── preferencias.json
├── configuraciones/
├── boveda/<Nombre_RFC>/<año>/Emitidas/<número>. <mes>/
├── boveda/<Nombre_RFC>/<año>/Recibidas/<número>. <mes>/
├── clientes/<Nombre_RFC>/
│   ├── Firmas/
│   ├── Servicios/
│   └── Conciliación SAT/<año>/<mes>/<dirección>/
├── e.firma/<identificador>/
└── respaldos/
```

La Bóveda y la copia opcional de paquetes pueden tener raíces externas. El par de e.firma administrado usa un identificador estable. `sat/boveda_firma.py` comprueba la propiedad de las carpetas antes de leerlo. `respaldos.py` copia SQLite, preferencias, archivos admitidos y XML referenciados que sigan disponibles. Consulta las [exclusiones y la recuperación](pdf-y-respaldos.md#respaldos).

## Servicios y distribución

- `servicios.py`, `sat/portal_documentos.py` y `sat/acceso_portal.py` coordinan el acceso y archivo de documentos por cliente. `expediente.py` clasifica documentos locales y `vencimientos.py` revisa certificados.
- `sat/buzon.py` mantiene la bitácora de revisiones por cliente y RFC. `sat/portal_buzon.py` y `sat/lector_buzon.py` apoyan la [consulta asistida](buzon-tributario.md).
- `licensing_client.py` gestiona permisos de las [ediciones protegidas](licencias-cloud.md). `updates.py` comprueba paquetes de Windows y `ui/actualizaciones.py` gestiona el aviso y las confirmaciones. El [flujo de publicación](flujo-administrador.md) tiene sus propios pasos de compilación y firma.

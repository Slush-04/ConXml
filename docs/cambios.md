# Cambios en desarrollo

La referencia de distribución es [v0.3.0 para Windows x64](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0). Esta guía cubre el trabajo posterior en el repositorio. Una instalación existente puede tener otros menús hasta que se publique e instale un paquete nuevo.

## Del catálogo al cierre mensual

1. **Bóveda por cliente.** Al cargar una carpeta externa se conservan los originales y se organizan copias de los XML válidos. El importador comprueba el RFC del cliente y la relación emisor/receptor. Un UUID compartido puede vincularse a dos clientes legítimos. [Cómo cargar una selección](configuraciones/boveda.md).
2. **Descargas SAT.** Al periodo principal se puede añadir una búsqueda de REP emitidos después del corte. El historial diferencia ambos envíos, evita repeticiones y permite seguir periodos divididos tras una respuesta 5002. [Ejemplo con dos meses](descarga_xml.md#solicitar-el-periodo-y-añadir-rep-posteriores).
3. **Conciliación SAT.** El resumen por mes y dirección separa faltantes, XML dañados, cancelados y diferencias. Permite recuperar XML vigentes seleccionados, reanudar folios y exportar pendientes filtrados. [Qué significa el cierre](../REVISION_CODEX_CONCILIACION.md).
4. **Visor fiscal SAT.** La consulta anual muestra importes locales en MXN por emisión o fecha de pago. El detalle explica los conceptos, los UUID que aportan y los que quedaron fuera. La solicitud anual de metadatos revisa las dos direcciones con una autorización. [Cómo leer los cálculos](uso.md#visor-fiscal-sat).
5. **Reporte DIOT.** El borrador utiliza XML recibidos y avisa de discrepancias o solicitudes pendientes del mes. Permite revisar cada proveedor, contrastar los totales y preparar el TXT. [Guía del reporte](diot.md).

## Consulta y exportación

- **Facturas XML 4.0**, **Pagos-PPD** y **Nóminas** comparten tablas paginadas y preferencias. Las columnas sin información se ocultan según la consulta completa. El valor cero cuenta como dato. [Columnas y desplazamiento](configuraciones/columnas-visibles-en-tablas.md).
- En pagos, el libro reúne cinco vistas y un resumen por cliente y moneda. En nóminas muestra percepciones, deducciones, otros pagos y diferencia contra el total del CFDI. [Visores y Excel](uso.md#visores-de-comprobantes).
- Los PDF desglosan impuestos locales cuando el XML los incluye. El visor nativo de macOS muestra el porcentaje de zoom y permite ajustar por página o ancho. [PDF y respaldos](pdf-y-respaldos.md).

## Operación del despacho

- [Servicios](uso.md#servicios-del-sat) reúne opinión 32-D y constancia por cliente, historial por trámite y control de certificados. El [Buzón Tributario](buzon-tributario.md) conserva revisiones manuales y ofrece consulta asistida experimental.
- La barra lateral se puede contraer. En Windows x64, **Actualizar** aparece cuando hay una versión compatible. La [publicación](flujo-administrador.md) se gestiona por separado de los cambios de código.
- La [web](../web/README.md) muestra una demostración con datos ficticios. Sus enlaces de descarga se configuran por plataforma.

## Alcance de la revisión

Los resultados de ensayos anteriores conservan su fecha y su plataforma. El [plan de pruebas](../Tasks/Pruebas-distribucion.md) identifica los recorridos que conviene repetir sobre la siguiente candidata.

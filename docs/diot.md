# Reporte DIOT

En **Comprobantes → Reporte DIOT**, selecciona ejercicio y mes de pago y pulsa **Generar desde XML**. El borrador mensual cubre desde 2025. Usa Agregar para capturar extranjeros (05) con identificación, nombre y país del catálogo SAT o el proveedor global (15, operación 87). Verifica la procedencia de la agrupación con tu contador. Antes de generarlo, registra el RFC del cliente, importa sus XML recibidos y actualiza los estados de cancelación. Los ajustes se pierden al regenerar, cambiar de cliente o cerrar ConXml.

## Antes de generar

Si [Conciliación SAT](uso.md#conciliación-sat) registra diferencias o solicitudes pendientes de **Recibidos** para el mes, ConXml muestra un aviso y permite decidir si continuar. Revisa los casos señalados y la fecha del corte. Para un pago de un mes anterior al de emisión del REP, busca el complemento en [Pagos-PPD](configuraciones/vistas-conciliacion-de-pagos.md) por fecha de pago. Si falta, usa la [descarga complementaria](descarga_xml.md#solicitar-el-periodo-y-añadir-rep-posteriores).

El [Visor fiscal SAT](uso.md#visor-fiscal-sat) ayuda a identificar qué UUID aportan a un importe y por qué se excluyeron otros. Sus filtros y reglas de inclusión difieren de los del borrador por proveedor. Antes de comparar, iguala el periodo, la dirección y el tipo de comprobante.

## Cómo conciliar el borrador

- ConXml consulta los XML del cliente que lo identifican como receptor. Excluye cancelados según el estado local. Confirma vigencia, fecha y monto con tus registros contables y bancarios.
- Para PUE propone el mes de emisión. Para pagos usa FechaPago y los impuestos de cada Pago 2.0 en MXN. No suma la factura PPD original. Si falta el complemento o no está indexado, el pago puede faltar. Si hay un REP no cancelado que referencia un PUE, se omite el PUE y se pide conciliar la operación, incluso si el pago es de otro mes. Una factura no localizada produce un aviso y se conserva el importe del REP. Una parcialidad duplicada o una factura cancelada o con otro emisor deja el REP completo pendiente de captura manual.
- Los traslados de IVA alimentan base al 16 %, exento y tasa cero. Los egresos se proponen en el mes de emisión como devoluciones al 16 % o reducciones a cero y exento. Revisa su aplicación efectiva. El IVA retenido se muestra por separado. La propuesta inicial resta del IVA trasladado al 16 % la retención del periodo y conserva el importe retenido en el campo 48. No se acreditan automáticamente las retenciones previas. Verifica el entero y el momento de acreditamiento conforme al [artículo 5, fracción IV de la Ley del IVA](https://www.diputados.gob.mx/LeyesBiblio/pdf/LIVA.pdf#page=10). Ajusta el acreditamiento según la proporción y los requisitos fiscales.
- Para conceptos PUE y egresos con ObjetoImp 01 se propone el importe menos el descuento en el campo 52. Comprueba si corresponde informarlo, moverlo al 53 o excluirlo. En los REP revisa manualmente los conceptos sin IVA de la factura relacionada.
- Antes de guardar un proveedor con avisos, revisa los UUID y confirma la conciliación. El sistema no consulta bancos ni acredita el entero de retenciones. Usa **Totales TXT** para comparar los montos del borrador con la suma por campo después del redondeo.
- Revisa los avisos por proveedor. Si la moneda, tasa o desglose no son compatibles, queda fuera del cálculo automático el XML completo. Captura los importes faltantes con soporte contable, incluidos frontera, importaciones y no objeto cuando correspondan.
- Abre **Revisar proveedor**. Elige la operación y confirma si diste efectos fiscales a los comprobantes. Si un RFC tiene varias operaciones, distribuye los importes entre registros con **Agregar**. No dupliques los totales. Eliminar solo quita el renglón del borrador.
- **Exportar TXT** requiere revisar cada registro. Se redondea cada campo acumulado a pesos enteros. El archivo usa UTF-8, 54 campos separados por barras verticales y un registro por línea sin encabezados.

## Presentación

En el [trámite DIOT del SAT](https://wwwmat.sat.gob.mx/declaracion/74295/presenta-tu-declaracion-informativa-de-operaciones-con-terceros-%28diot%29-) inicia sesión y configura ejercicio, periodicidad, periodo y tipo de declaración. Elige **Agregar desde archivo**, carga el TXT y corrige los errores de validación. Verifica la clasificación de todos los terceros. Compara los registros y totales con la contabilidad, revisa la vista previa, envía la declaración y conserva el acuse.

Consulta el [instructivo de carga masiva del SAT, sección 3](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461176417476&ssbinary=true) y la [guía de la declaración con pantallas del aplicativo](https://www.jpamexico.com/sites/default/files/doctos/Guia_de_la_Declaracion_Informativa_de_Operaciones_con_Terceros_2025.pdf).

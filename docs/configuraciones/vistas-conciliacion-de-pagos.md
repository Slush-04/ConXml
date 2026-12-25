# Vistas de Pagos-PPD

En **Comprobantes → Pagos-PPD** elige la pestaña según lo que quieras sumar. Para verificar si el SAT y el catálogo tienen los mismos UUID, abre [Conciliación SAT](../uso.md#conciliación-sat).

| Pestaña | Qué representa una fila | Qué revisar |
| --- | --- | --- |
| Conciliación | Una aplicación de un pago a un documento | UUID del REP y de la factura, estatus de ambos, parcialidad y diferencia de saldo |
| Facturas PPD | Un CFDI de ingreso o egreso con método PPD | Importe original, pagos aplicados, saldo pendiente y último saldo informado |
| Facturas P | Un CFDI de tipo P, también llamado REP | Número de movimientos y suma en MXN del periodo |
| Pagos | Un movimiento dentro del REP | Fecha, forma, moneda, monto completo y número de documentos |
| Doctos relacionados | Una aplicación a un documento | Serie, folio, saldos, equivalencia e impuestos del documento |

## Evitar contar dos veces un pago

Si un pago de $1,000 se aplica a dos facturas por $600 y $400, **Pagos** contiene un movimiento de $1,000 y **Conciliación** muestra dos aplicaciones. Suma una sola vista. En **Doctos relacionados**, la serie y el folio se toman de la factura cuando faltan en el documento relacionado.

## Elegir el periodo

Sin fechas se usa la selección de Bóveda. En **Buscar por → Fecha de pago**, escribe al menos un límite y aplica el filtro. Las cinco vistas, los totales de pagos y el Excel consultan `Pago:FechaPago` en todo el catálogo del cliente. Incluyen ambas direcciones y mantienen las fechas originales de emisión y timbrado. Al quitar las dos fechas se recupera la selección.

Un REP de diciembre con movimientos del 30 de noviembre y el 2 de diciembre aporta únicamente el primer movimiento al filtrar noviembre. La factura PPD asociada puede ser anterior. Si falta el REP, consulta [cómo encontrar emisiones posteriores](../descarga_xml.md#solicitar-el-periodo-y-añadir-rep-posteriores).

## Saldos e impuestos

- En **Conciliación** y **Doctos relacionados**, la diferencia es el saldo anterior menos el importe aplicado y el saldo insoluto. Los impuestos DR corresponden a la moneda del documento. Para pasar el importe aplicado a pesos se divide entre la equivalencia DR y se multiplica por el tipo de cambio del pago. Si falta un factor requerido, la conversión queda vacía.
- **Facturas PPD** muestra el total menos lo aplicado en la consulta. El último saldo XML corresponde a la parcialidad más alta. Ambos saldos pueden diferir si hay pagos fuera del rango.
- Sin aplicaciones, el estado de pago es **No pagada**. Con aplicaciones, un saldo final de hasta 0.01 se muestra como **Totalmente pagada**. Los demás saldos positivos mayores se muestran como **Parcialmente pagada**. El estado describe las aplicaciones disponibles para la consulta.

Las tarjetas superiores resumen la selección y el periodo de pago. Permanecen iguales al cambiar de pestaña o de página. Una búsqueda puntual por UUID puede mostrar menos filas que las incluidas en esas tarjetas.

## Libro de Excel

**Exportar Excel** incluye las cinco vistas y **Resumen**. Abre la pestaña actual con el orden elegido e incluye todas las páginas y columnas, también las ocultas. Los totales de detalle responden a los filtros de Excel. Las divisas se separan y **Todo en MXN**, cuando aparece, reúne únicamente columnas convertidas.

**Resumen** conserva los valores de la exportación, agrupados por cliente y moneda. Cuenta movimientos desde **Pagos** y facturas con saldo positivo una vez por UUID y moneda desde **Conciliación**, según la última parcialidad disponible. Si necesitas solo vigentes, comprueba el estado del REP y el de la factura.

## Código relacionado

`catalog/columnas_visor.py` define los campos, `catalog/filas_visor.py` prepara cada fila y `catalog/visor.py` aplica la consulta. `export/visor.py` usa esa misma definición para el libro. Cada pestaña conserva su [preferencia de columnas](columnas-visibles-en-tablas.md) con la clave `pagos_<vista>`.

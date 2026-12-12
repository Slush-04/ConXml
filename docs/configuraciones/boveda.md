# Bóveda de XML

La bóveda es el archivo organizado de documentos originales. No sustituye al
catálogo SQLite: copiar archivos no los hace aparecer en las tablas hasta usar
`Cargar selección`.

Al seleccionar un cliente, ConXml crea automáticamente esta estructura:

```text
boveda/<cliente>/
├── Emitidos/
│   └── <año>/<mes>/
└── Recibidos/
    └── <año>/<mes>/
```

En la pantalla **Bóveda** puedes pulsar **Examinar** para leer cualquier carpeta
con XML directamente. También puedes elegir `Emitidos` o `Recibidos`, año y mes
para filtrar los XML que ya existen dentro de la Bóveda. Una carpeta externa se
lee completa; los filtros de dirección y periodo corresponden a la Bóveda.

### Pagos de un mes emitidos en otro mes

En **Periodo por**, elige **Fecha de pago (REP)** y después año y mes. En este
modo, ConXml lee `Pago:FechaPago` en todos los XML del origen elegido, incluso
si están en la carpeta de emisión de otro mes o año. En una carpeta externa
también se aplica este filtro. Solo se seleccionan REP con pagos del periodo.

Por ejemplo, un REP emitido el 5 de diciembre con un pago del 30 de noviembre
aparece al elegir **Fecha de pago (REP) → noviembre**. Las columnas Año y Mes
de la Bóveda siguen indicando su carpeta original de emisión; el XML no se
mueve ni se modifica.

Al cargar la selección, las vistas de pagos, sus totales y el Excel incluyen
únicamente los pagos del periodo. Si un REP contiene pagos de noviembre y
diciembre, en el reporte de noviembre no se suman los pagos de diciembre.
El periodo también se conserva al volver a abrir ConXml.

Esto requiere que el XML ya esté descargado. Para recuperarlo, en Descarga SAT
activa **Buscar REP emitidos después del periodo** e indica **Emitidos hasta**.
Después de recuperar los paquetes, vuelve a Bóveda y carga el periodo por
Fecha de pago. Los XML fuera del rango de descarga o aún no emitidos no pueden
aparecer en la búsqueda local.

Al pulsar **Cargar selección**, todos los XML de la lista filtrada se distribuyen
según su tipo:

- **Comprobantes XML 4.0**: ingresos, egresos y traslados.
- **Conciliación de pagos**: complementos de pago (REP) y facturas PPD seleccionadas.
- **Recibos de nómina**: comprobantes de tipo nómina.

Las tablas, sus totales y los reportes Excel usan exclusivamente esa selección.
Cada nueva carga sustituye la selección visible del cliente; los comprobantes
anteriores permanecen en el catálogo, salvo que se haya activado la opción
**Sustituir el catálogo al leer nuevas carpetas** en Configuración. La selección
se conserva al cambiar de módulo, de cliente o al volver a abrir ConXml.
Los XML inválidos se reportan y los válidos continúan cargándose.

En cualquiera de los tres módulos, **Elegir XML en Bóveda** permite regresar a
los filtros. Antes de la primera carga desde la Bóveda, los visores están vacíos,
aunque existan comprobantes de cargas anteriores en el catálogo.

Las carpetas `Masivo` heredadas se migran automáticamente a la estructura por
año y mes.

La clasificación usa el RFC del cliente. Si el RFC emisor coincide con el RFC
del cliente, el archivo va a `Emitidos`; de lo contrario va a `Recibidos`.
Cuando un cliente heredado no tiene RFC, los archivos quedan en `Recibidos`
para que puedan revisarse y reclasificarse después.

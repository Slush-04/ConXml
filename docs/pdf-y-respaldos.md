# PDF y almacenamiento local

## Vista previa y exportación

En **Facturas XML 4.0**, **Nóminas** o **Pagos-PPD**, haz doble clic en una fila o elige **Abrir PDF** en el menú contextual. En la vista previa, **Guardar PDF** permite elegir el destino de la copia.

- **PDF selección (ZIP)** genera archivos para las filas seleccionadas. Usa Ctrl o Cmd para añadir filas y Mayús para seleccionar un intervalo.
- **PDF vista (ZIP)** recorre los resultados de la consulta filtrada, incluidas las demás páginas.
- En **Facturas PPD** se utiliza la factura. En las vistas con aplicaciones y movimientos se utiliza el REP. Varias filas del mismo UUID generan un solo PDF en el lote.

ConXml lee el XML original para representar los datos generales, emisor, receptor, conceptos, impuestos, relaciones, complementos y timbre. Si un archivo dejó de estar disponible, consulta [Conciliación SAT](uso.md#conciliación-sat) antes de repetir la exportación.

Los archivos del ZIP se nombran por UUID. Si algún XML falla, se conservan
los PDF válidos y se incluye `errores.json` con los detalles. Si ninguno se
puede generar, no se sobrescribe el archivo de destino.

## Datos y sesión

En una instalación nueva, ConXml pide una carpeta para los datos si no detecta una ubicación con información anterior. La elección se registra en `ubicacion-datos.json` fuera de esa carpeta. Si una unidad elegida no está disponible, vuelve a conectarla y abre la aplicación de nuevo.

**Configuración → Abrir datos locales** permite identificar la ubicación en uso. `CONXML_DATA_DIR` tiene prioridad. Las rutas de referencia para instalaciones anteriores son `%LOCALAPPDATA%\ConXml\data` en Windows y `~/Library/Application Support/ConXml/` en macOS. Desde las fuentes se usa `data/` del proyecto por defecto.

El catálogo conserva los clientes y sus comprobantes. La sesión recuerda cliente, pantalla y preferencias de consulta. [Cargar una selección en Bóveda](configuraciones/boveda.md) cambia los comprobantes visibles sin vaciar todo el catálogo.

## Respaldos

Abre **Configuración → Respaldos y sesión local** para guardar o recuperar los datos del equipo.

- **Crear respaldo** guarda un ZIP en la ubicación elegida.
- **Restaurar respaldo** comprueba formato, archivos, hashes y base de datos
  antes de recuperar la información. Las pantallas se vuelven a cargar con
  la sesión restaurada.
- **Abrir datos locales** abre la carpeta en Finder o el explorador del sistema.

El respaldo automático al cerrar está activado inicialmente. Se conservan los
últimos diez archivos `auto_*.zip` en `<datos>/respaldos`. Los respaldos manuales
se conservan hasta que los elimines. La aplicación espera a que termine el respaldo
antes de cerrar. Si falla, queda abierta para permitir revisar el error.

Cada respaldo contiene una copia consistente de SQLite, XML disponibles,
preferencias, configuración y archivos del directorio de datos. También
incorpora los XML externos referenciados por el catálogo y adapta sus rutas
al restaurarlos. Si un XML ya no existe, se registra en `manifest.json` y se
avisa al usuario. Conviene conservar los XML de origen o ingresarlos a la Bóveda.

El ZIP incluye información fiscal y un manifiesto de integridad. El archivo se guarda sin cifrado. Quedan fuera los respaldos anteriores, las cachés, las carpetas `e.firma` y `Firmas`, y los archivos `.cer`, `.key`, `.pem`, `.pfx` y `.p12`. El marcador `.conxml-cliente` sí se conserva. Mantén una copia independiente de los certificados y las llaves. En otro equipo debes volver a autorizar la [descarga periódica](configuraciones/descarga-sat-periodica.md).

Antes de sustituir datos durante una restauración, el directorio actual se
conserva junto al nuevo, con nombre `*_antes_restaurar_<fecha>`. El mensaje
de restauración muestra su ubicación. No se elimina automáticamente.

## Impuestos locales

Cuando existe el complemento de impuestos locales, el PDF detalla el concepto, el tipo, la tasa y el importe, con totales separados de traslados y retenciones. En **Facturas XML 4.0**, la columna **Impuestos locales** muestra la diferencia entre ambos totales. Si no existe el complemento, la columna queda vacía.

## Formato de factura (referencia SAT)

La vista previa y las descargas individuales o por lote utilizan el mismo diseño: datos del emisor y receptor en dos columnas, folio fiscal, certificados y fechas; tabla de conceptos; forma y método de pago; impuestos y total; complementos y certificación digital. Una factura sencilla cabe en una página y los documentos extensos se paginan sin recortar conceptos.

El QR se genera localmente con UUID, RFC del emisor, RFC del receptor, total y los últimos ocho caracteres del sello. Abre la consulta del SAT al escanearlo; generar el PDF no realiza esa consulta. Si faltan datos, el PDF indica que el QR no está disponible. La cadena original se reconstruye para timbres versión 1.1 completos; los sellos se toman del XML, sin validar firmas durante esta exportación.

Referencias consultadas:

- [SAT: ejemplo de representación gráfica CFDI 4.0, apéndice 4, página 38](https://www.sat.gob.mx/minisitio/Factura/documentos/Guia_llenadoCFDI_DPA.pdf).
- [SAT: Anexo 20, QR y secuencia del timbre fiscal digital 1.1](https://www.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461176340698&ssbinary=true).

### Diseño cercano al ejemplo visual del SAT

El PDF utiliza hoja vertical de 648 × 792 puntos, como las referencias del visualizador SAT, en blanco y negro. La cabecera organiza emisor y receptor a la izquierda, y folio fiscal, serie, certificado y emisión a la derecha. La tabla tiene una cabecera gris que se repite al cambiar de página: clave de producto, identificación, cantidad, clave de unidad, unidad, valor unitario, importe, descuento y objeto de impuesto. Cada concepto incluye su descripción e impuestos, con pedimento y cuenta predial debajo. Los totales quedan a la derecha y los sellos ocupan el ancho de la página, seguidos del QR y la certificación. Los sellos habituales se mantienen juntos. Las páginas siguientes repiten RFC emisor y folio fiscal; el pie muestra la leyenda de representación impresa y «Página N de M». Los valores de los conceptos conservan los decimales del XML y los totales se presentan como importes monetarios.

### Nitidez y zoom del visor

En macOS, la ventana nativa utiliza PDFKit. El visor alternativo utiliza PDFium. Ambos muestran el porcentaje de zoom y ofrecen **Ajustar página**, **Ajustar ancho**, **+** y **−**. La página completa es el ajuste inicial. El ajuste automático responde al cambio de tamaño de la ventana. Para volver a él después de ampliar manualmente, selecciona un modo de ajuste.

En el visor nativo, **Anterior** y **Siguiente** se habilitan según la página actual. Al guardar se copia el mismo PDF que se muestra. El zoom es una preferencia temporal de esa ventana.

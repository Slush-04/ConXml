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

**Configuración → Almacenamiento → Abrir datos locales** permite identificar la ubicación en uso. `CONXML_DATA_DIR` tiene prioridad. Las rutas de referencia para instalaciones anteriores son `%LOCALAPPDATA%\ConXml\data` en Windows y `~/Library/Application Support/ConXml/` en macOS. Desde las fuentes se usa `data/` del proyecto por defecto.

El catálogo conserva los clientes y sus comprobantes. La sesión recuerda cliente, pantalla y preferencias de consulta. [Cargar una selección en Bóveda](configuraciones/boveda.md) cambia los comprobantes visibles sin vaciar todo el catálogo.

## Respaldos

Abre **Configuración → Respaldos** para guardar o recuperar los datos del equipo.

Desde la beta 0.3.3, ConXml guarda archivos cifrados `.cxbackup`.

- **Crear respaldo** pide una contraseña de al menos 12 caracteres y su confirmación. Guárdala separada de la copia. ConXml no puede recuperarla. Crea una copia manual para cambiar de equipo y prueba su restauración antes de retirar el equipo original.
- **Respaldar al cerrar** conserva las diez últimas copias automáticas nuevas. También se crea una copia antes de actualizar. Necesitas el almacén de credenciales del perfil original para recuperar estas copias. Si se pierde esa clave, una nueva no abrirá los archivos anteriores.
- **Restaurar respaldo** acepta copias cifradas y ZIP anteriores de confianza. Verifica el contenido y la base antes de sustituir el expediente. Los ZIP antiguos permanecen sin cifrado, incluida la copia que hace la 0.3.2 al actualizarse. La nueva rotación no los elimina.

Se copian el catálogo SQLite, los XML disponibles que referencia, las preferencias, la configuración de columnas y los marcadores de Bóveda. Los XML externos se incorporan y se adaptan sus rutas al restaurar. Revisa cualquier aviso de XML faltantes. Conserva aparte los documentos originales, los archivos que no hayas importado y los certificados y llaves. En otro equipo vuelve a autorizar la [descarga periódica](configuraciones/descarga-sat-periodica.md).

La aplicación utiliza archivos temporales durante la copia y la restauración. Protege el disco, la carpeta de datos y los temporales. El cifrado del respaldo no cubre el catálogo abierto ni la carpeta de recuperación previa.

Antes de sustituir datos durante una restauración, el directorio actual se
conserva junto al nuevo, con nombre `*_antes_restaurar_<fecha>`. El mensaje
de restauración muestra su ubicación. No se elimina automáticamente.

### Proteger ZIP anteriores en la versión de desarrollo

En **Configuración → Respaldos → Proteger ZIP anteriores…** selecciona uno o varios respaldos ConXml de confianza. Escribe y confirma una contraseña de 12 caracteres como mínimo. Usa una ubicación privada con espacio para la copia y la restauración temporal.

ConXml conserva el contenido histórico completo, incluidos los archivos ajenos que pudieran haberse guardado antes. Crea un archivo `.cxbackup` junto a cada ZIP, compara el contenido recuperado y comprueba la restauración sin sustituir tu catálogo. Si ya existe una copia con ese nombre, la deja intacta. Los ZIP inválidos o que no se pudieron convertir se conservan.

La opción inicial es **No**. Si conservas el ZIP, seguirá legible sin contraseña. Selecciona **Sí** únicamente cuando hayas guardado la contraseña aparte y quieras retirar los originales verificados. ConXml comprueba de nuevo ambas copias antes de eliminar. Esto no elimina duplicados externos, versiones sincronizadas ni copias previas del sistema.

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

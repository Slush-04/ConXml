# Descarga SAT

## Flujo disponible

En **Comprobantes → Descargas SAT**, la aplicación toma el RFC del cliente
activo. El usuario elige **Emitidos** o **Recibidos**, el periodo, el tipo de
CFDI y los archivos `.cer` y `.key` de la e.firma vigente. La contraseña de la
llave se solicita al operar y se elimina del campo al iniciar la tarea.
Si pulsa **Guardar e.firma**, ConXml verifica el par y su RFC y copia ambos
archivos a una carpeta local separada para el cliente activo. **Quitar guardada**
retira el par administrado y cierra la sesión del cliente. Si conservas otro par en la carpeta **Firmas**, revísalo por separado.

El indicador verde **e.firma activa** debajo del cliente identifica una sesión
manual disponible en Descarga SAT. Durante esa sesión puedes solicitar, consultar
y bajar paquetes sin volver a escribir la contraseña. Solo se mantiene la firma
desbloqueada en memoria. Cada cliente tiene su propio plazo de 30 minutos sin
actividad en Descarga SAT. Cambiar de cliente conserva el plazo de cada uno.
Detener el seguimiento o cerrar ConXml también cierra la sesión correspondiente.
El seguimiento automático de folios pendientes continúa al vencer el plazo
manual y no lo renueva.

ConXml autentica con el SAT, envía la solicitud y conserva en SQLite su
identificador y estado. El SAT procesa la solicitud de forma asíncrona. Tras
aceptar una solicitud, ConXml activa el seguimiento de ese RFC: mientras la
aplicación siga abierta, consulta las solicitudes pendientes cada minuto y
descarga los paquetes cuando estén disponibles. También se puede consultar una
solicitud con **Consultar / descargar**.

Para reanudar el seguimiento de solicitudes anteriores después de abrir ConXml,
selecciona el cliente, indica sus archivos `.cer` y `.key`, escribe la
contraseña y pulsa **Activar seguimiento**. La contraseña se borra del campo;
la e.firma descifrada permanece solo en memoria hasta pulsar **Detener
seguimiento** o cerrar ConXml. Aunque los archivos estén guardados, el
seguimiento no se reactiva automáticamente al iniciar.

La recuperación aplica el modo y destino elegidos en Configuración. ConXml
registra cada paquete terminado en SQLite: si falla uno de varios paquetes,
en el siguiente intento continúa con los restantes. Una solicitud recuperada
ya no se vuelve a descargar.

## Solicitar el periodo y añadir REP posteriores

El SAT filtra por fecha de emisión. Para recuperar las facturas de noviembre y
buscar complementos de pago (REP) que se emitieron en diciembre, sigue estos pasos.

1. Elige **Emitidos** o **Recibidos** y el tipo **Todos**. Indica **01/11/2026**
   en **Desde** y **30/11/2026** en **Hasta**.
2. Activa **Añadir REP emitidos después del periodo** y elige, por ejemplo,
   **23/12/2026** en **Emitidos hasta**. El corte debe ser posterior a **Hasta**.
3. Pulsa **Solicitar al SAT** una vez. Repite con la otra dirección si la necesitas.

La casilla conserva el tipo elegido. La columna **Solicitud · tipo** del
historial distingue los folios nuevos. Si no hay cobertura previa, el ejemplo
genera dos solicitudes.

| Solicitud · tipo | Emisión | Qué incluye |
| --- | --- | --- |
| Principal · Todos | 01/11/2026 a 30/11/2026 | Todos los tipos de CFDI del periodo |
| Complementaria · Pago | 01/12/2026 a 23/12/2026 | Solo CFDI de pago (P) |

Cada folio se guarda al aceptarlo el SAT. Si falla el segundo envío, el primero
sigue en el historial. Al repetir la operación, ConXml revisa cada solicitud
por separado. Los folios anteriores a esta mejora muestran el tipo registrado.

### Cómo se evitan repeticiones

Antes del envío, ConXml busca los REP del cliente y dirección elegidos en la
bóveda, aunque no estén en la selección del visor. Compara los UUID y las
fechas de emisión con los metadatos completos de Conciliación SAT o con los
paquetes recuperados que aún conserva en la caché de 14 días. También toma
en cuenta los folios manuales en curso.

Si el rango de pagos ya está cubierto, se omite el envío. Si solo falta el
24 de diciembre, la complementaria pide únicamente ese día. Si faltan fechas
separadas, se pide desde la primera hasta la última para mantener una sola
complementaria. Un XML aislado no acredita que estén todos los REP del mes.
El SAT puede volver a incluir comprobantes conocidos en el intervalo solicitado.
ConXml evita duplicarlos en la bóveda por UUID.

### Consultar los pagos del periodo

La bóveda organiza los archivos por emisión. En **Pagos-PPD**,
selecciona **Buscar por → Fecha de pago** e indica **01/11/26** a **30/11/26**.
La consulta abarca el catálogo del cliente, incluidos los REP de diciembre con
pagos de noviembre. Si un REP tiene pagos en varios meses, el informe y Excel
solo consideran los pagos del rango elegido. La columna **Estado** indica el avance de la solicitud.
**Respuesta SAT** incluye el mensaje y, cuando hay REP, el resumen de pagos del periodo.

Para buscar emisiones posteriores al corte, vuelve a solicitar con una fecha
más reciente. Consulta los [parámetros de fecha del servicio del SAT](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461175195160&ssbinary=true).

## Historial y recuperación

En **Solicitudes de este cliente**, filtra por **Tipo** y selecciona una fila para leer el folio y la respuesta completa. **Consultar / descargar** comprueba el avance. **Bajar** permite guardar los paquetes disponibles o extraer los XML a una carpeta. La caché de estas descargas dura 14 días desde la creación de la solicitud. La limpieza conserva los XML de la Bóveda y las copias exportadas.

El filtro **Conciliación** reúne folios de metadatos y de recuperación de faltantes. Selecciona un trámite pendiente para revisarlo o reanudarlo. Los concluidos remiten al periodo de [Conciliación SAT](uso.md#conciliación-sat). No todos los registros del historial tienen un ZIP descargable.

### Si el SAT rechaza el periodo con 5002

Al verificar una descarga de XML sin recuperar, ConXml puede dividir el intervalo y solicitar tramos menores. La respuesta del folio original indica cuáles se enviaron, cuáles ya estaban registrados y cuáles esperan confirmación.

| Duración del intervalo rechazado | Acción automática |
| --- | --- |
| Más de 16 días | Solicitar dos partes consecutivas |
| De 8 a 16 días | Solicitar tramos de hasta siete días |
| Siete días o menos | Detener la división y dejar la respuesta para revisión |

Comprueba los folios nuevos antes de solicitar otra vez. Un tramo con envío por confirmar se reserva para evitar duplicarlo si se perdió la respuesta. Si la solicitud era periódica, los folios nuevos mantienen ese seguimiento. Para otros estados de conciliación, consulta [la guía de folios](../REVISION_CODEX_CONCILIACION.md#cómo-continuar-un-folio).

## Destino de los paquetes

En **Configuración → Destino de descargas SAT**, selecciona el modo, elige la carpeta y pulsa **Guardar destino y modo**. Ambos modos organizan los XML válidos y los importan al catálogo.

| Modo | Uso de la carpeta elegida |
| --- | --- |
| Organizar XML e importar al visor | Define la raíz de [Bóveda](configuraciones/boveda.md). Los XML se agrupan por cliente, año de emisión, dirección y mes. |
| Organizar XML y conservar ZIP | Guarda además el paquete original en `<carpeta>/<cliente>/<solicitud>/<paquete>.zip`. La raíz de Bóveda sigue siendo la configurada para los XML. |

Cada modo recuerda su ruta. El cambio se aplica a próximas recuperaciones y conserva los archivos anteriores en su ubicación. Para volver a verlos en Bóveda, selecciona la raíz anterior. El catálogo y el historial de solicitudes permanecen en la base de datos activa. El navegador controla las descargas que hagas directamente en él.

## Autorizaciones

**Guardar e.firma** conserva el par de archivos del cliente. La contraseña del formulario manual se usa para abrir la firma en memoria. Para trabajar con la interfaz cerrada, configura y autoriza por separado la [descarga periódica](configuraciones/descarga-sat-periodica.md). Esa autorización sí utiliza el almacén seguro del sistema.

Para ejecutar ConXml desde código fuente, consulta la [instalación de desarrollo](../README.md#desarrollo-local).

## Referencias del servicio

El SAT procesa los folios de forma asíncrona. Para revisar límites y respuestas del servicio, consulta sus documentos.

- [SAT: Consulta y recuperación de comprobantes](https://wwwmat.sat.gob.mx/cs/Satellite?c=ConsultaInfo&childpagename=SatTyR%2FConsultaInfo%2FSAT_LandingConsultaInformacion&cid=1462231542968&packedargs=d%3DTouch&pagename=TySWrapper)
- [SAT: direcciones vigentes de los servicios web](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461174995058&ssbinary=true)
- [SAT: documentación de solicitudes de descarga](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461175195160&ssbinary=true)
- [SAT: documentación de verificación de solicitudes](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461175779527&ssbinary=true)

## Flujos relacionados

Consulta [Automatizaciones SAT](automatizaciones-sat.md) para distinguir la sesión manual, la programación por cliente y el seguimiento de metadatos del visor fiscal.

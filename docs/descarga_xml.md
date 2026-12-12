# Descarga SAT

## Flujo disponible

En **Administración XML → Descarga SAT**, la aplicación toma el RFC del cliente
activo. El usuario elige **Emitidos** o **Recibidos**, el periodo, el tipo de
CFDI y los archivos `.cer` y `.key` de la e.firma vigente. La contraseña de la
llave se solicita al operar y se elimina del campo al iniciar la tarea.
Si pulsa **Guardar e.firma**, ConXml verifica el par y su RFC y copia ambos
archivos a una carpeta local separada para el cliente activo. Al volver a ese
cliente, los archivos aparecen seleccionados; siempre debe introducir la
contraseña para operar. **Quitar guardada** borra las dos copias locales.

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

## Elegir dónde y cómo guardar

### Recuperar pagos emitidos después del mes cobrado

La solicitud del SAT usa la fecha de **emisión** del CFDI, no `Pago:FechaPago`.
Para pagos de noviembre emitidos en diciembre:

1. Indica Desde **01/11/2026** y Hasta **30/11/2026**.
2. Activa **Buscar REP emitidos después del periodo**.
3. En **Emitidos hasta**, indica la fecha hasta la cual quieres revisar emisiones,
   por ejemplo **10/12/2026**. La opción solicita exclusivamente CFDI de tipo P.
4. Solicita y recupera los paquetes. El historial muestra el rango de emisión
   enviado al SAT: en este ejemplo, **01/11/2026 a 10/12/2026**.
5. En Bóveda elige **Periodo por → Fecha de pago (REP)**, año **2026**, mes
   **11-Nov**, y pulsa **Cargar selección**.

En Conciliación de pagos, el filtro **Fecha** también usa FechaPago en todas
las vistas y en el Excel. Las fechas de emisión y timbrado se conservan como
datos del XML. Un REP con pagos de varios meses solo aporta los pagos del
periodo elegido al reporte y sus totales.

La ampliación es una búsqueda hasta una fecha explícita, no una garantía de
que ya se hayan emitido todos los REP del mes. Si se emiten después, hay que
recuperar ese rango adicional y volver a cargar la selección.

Fuente: [SAT, parámetros FechaInicial y FechaFinal del servicio de solicitudes](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461175195160&ssbinary=true).

## Destino de los paquetes

En **Configuración y Ajustes → Destino de descargas SAT**:

1. Elegir **Organizar XML e importar al visor** o **Conservar ZIP sin extraer**.
2. Elegir una carpeta con **Elegir carpeta…** o escribir su ruta completa.
3. Pulsar **Guardar destino y modo**. La elección se conserva al reiniciar.

En modo organizado, la carpeta elegida se convierte en la raíz de Bóveda.
Los XML se guardan como `cliente/Emitidos|Recibidos/año/mes/archivo.xml`, usando
el RFC y la fecha del CFDI, y se importan al visor. El destino predeterminado
es la bóveda local existente.

En modo ZIP, los bytes recibidos se guardan intactos en
`carpeta/cliente/solicitud/paquete.zip`, sin extraer, clasificar ni importar XML.
Puedes mover y extraer los paquetes manualmente; después puedes copiar los XML
desde Bóveda. Este modo conserva la raíz de Bóveda configurada previamente.
Su carpeta predeterminada es `descargas_sat` dentro de los datos locales.

Cada modo conserva su propia carpeta. Cambiar el destino se aplica a próximas
recuperaciones: no migra ni borra los archivos anteriores. Al cambiar la raíz
de Bóveda, su vista muestra la nueva carpeta; para ver los archivos anteriores,
vuelve a elegir la raíz anterior o cópialos manualmente. El catálogo y el
historial de solicitudes SAT permanecen en la misma base de datos.

Las opciones afectan únicamente a los paquetes recuperados por ConXml. Si
descargas directamente en un navegador, el destino lo controla el navegador.

Los certificados y las llaves privadas solo se guardan localmente si se pulsa
**Guardar e.firma**; nunca se guardan en el catálogo ni en respaldos. Las
contraseñas y los tokens tampoco se guardan. El historial y el avance de paquetes sí persisten para poder
reactivar el seguimiento después de reiniciar ConXml. La conexión con el SAT requiere Internet
y que la e.firma corresponda al RFC del cliente.

Para instalar las dependencias de esta versión en el entorno local:

```sh
python -m pip install -e .
```

## Condiciones publicadas por el SAT

La consulta oficial indica hasta 200,000 registros de CFDI por solicitud en el
WebService, con un millón de registros de metadata. Las solicitudes se procesan
de forma asíncrona y sus paquetes pueden vencer. Antes de recuperar periodos
grandes, conviene dividir la búsqueda si el SAT responde que excede los límites.

- [SAT: Consulta y recuperación de comprobantes](https://wwwmat.sat.gob.mx/cs/Satellite?c=ConsultaInfo&childpagename=SatTyR%2FConsultaInfo%2FSAT_LandingConsultaInformacion&cid=1462231542968&packedargs=d%3DTouch&pagename=TySWrapper)
- [SAT: direcciones vigentes de los servicios web](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461174995058&ssbinary=true)
- [SAT: documentación de solicitudes de descarga](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461175195160&ssbinary=true)
- [SAT: documentación de verificación de solicitudes](https://wwwmat.sat.gob.mx/cs/Satellite?blobcol=urldata&blobkey=id&blobtable=MungoBlobs&blobwhere=1461175779527&ssbinary=true)

## Pendiente

La ejecución periódica mientras la aplicación está cerrada y el inicio
automático con el equipo son funciones separadas que aún no están implementadas.

La primera conexión con una e.firma real debe hacerse localmente, con archivos
del RFC autorizado; no se deben compartir e.firma, contraseña, token ni CFDI reales
por chat o en GitHub. La disponibilidad y el comportamiento final de la
integración deben confirmarse frente al SAT con una cuenta autorizada.

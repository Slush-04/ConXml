# Uso de ConXml

## Interfaz gráfica

Abre ConXml desde el acceso directo. Si trabajas desde el código fuente, usa `conxml-gui` o `python -m conxml.ui_main` con el entorno del proyecto activo.

1. En una instalación nueva, elige dónde guardar los datos cuando se solicite. Selecciona o crea el cliente y comprueba que tenga el RFC correspondiente a los XML.
2. Si ya tienes archivos, ve a **Comprobantes → Facturas XML 4.0 → Elegir XML en Bóveda**. Elige la dirección, el año y los meses, o pulsa **Examinar** para usar una carpeta externa. Revisa la lista y pulsa **Cargar selección**. [Cómo se guardan los XML](configuraciones/boveda.md).
3. Si necesitas obtenerlos, abre [Descargas SAT](descarga_xml.md). Para averiguar cuáles faltan, usa [Conciliación SAT](#conciliación-sat). La descarga de metadatos permite hacer el cotejo antes de recuperar los archivos.
4. Abre el visor correspondiente. Puedes filtrar y validar el estatus, exportar a Excel o hacer doble clic en una fila para ver el PDF. Para preparar un borrador de proveedores, consulta [Reporte DIOT](diot.md).
5. Usa **Sistema → Cambiar cliente** para pasar a otro RFC. En **Configuración** puedes [crear o restaurar un respaldo](pdf-y-respaldos.md#respaldos) y programar [descargas periódicas](configuraciones/descarga-sat-periodica.md).

Pulsa el botón de tres líneas para reducir la barra lateral. Pasa el cursor sobre cada icono para ver su nombre y pulsa el logo para recuperar el menú completo.

En Windows x64, ConXml busca actualizaciones al iniciar y cada seis horas. Si hay una versión compatible, aparece una flecha animada al pie de la barra lateral. Pulsa **Actualizar** o la flecha para ver la versión y confirmar la descarga. Puedes consultar la versión instalada en el título de **Ayuda**.

### Configuración

Abre **Sistema → Configuración**. Elige una sección en el menú lateral o, si la ventana es estrecha, en el selector superior.

| Grupo | Sección | Qué puedes hacer |
| --- | --- | --- |
| Este equipo | General | Activar el sonido de inicio y elegir si cada lectura sustituye la selección del cliente. |
| Este equipo | Almacenamiento | Consultar la ruta y los totales del catálogo o abrir la carpeta de datos locales. |
| Este equipo | [Respaldos](pdf-y-respaldos.md#respaldos) | Configurar las copias al cerrar, crear o restaurar un respaldo y proteger los ZIP anteriores. |
| Este equipo | [Descargas SAT](descarga_xml.md) | Elegir el modo y la carpeta de destino para todos los clientes. Pulsa **Guardar destino y modo** para aplicarlos. |
| Cliente activo | [Programación SAT](configuraciones/descarga-sat-periodica.md) | Autorizar o revocar la e.firma del cliente y guardar sus horarios y filtros. |

**Almacenamiento → Vaciar catálogo…** elimina los comprobantes, pagos y errores de lectura de **todos los clientes**. La aplicación pide confirmación antes de continuar.

### Crear un cliente con o sin e.firma

En **Seleccionar cliente → Nuevo cliente**, captura la clave, el nombre y el RFC. Puedes pulsar **Guardar cliente** directamente. La e.firma es opcional y el alta no pide contraseña.

Si quieres conservar una copia local, pulsa **Seleccionar .cer y .key** y elige ambos archivos juntos, en cualquier orden. Revisa los nombres antes de guardar. **Quitar** retira el archivo de la selección y conserva el original. Al guardar, ConXml comprueba el RFC y la vigencia del certificado, copia ambos archivos a **Firmas** y deja seleccionado al cliente. La llave se comprueba cuando uses la e.firma con tu contraseña.

Si falta un archivo o el certificado corresponde a otro RFC, puedes corregir la selección o guardar al cliente sin e.firma. Después podrás usar archivos externos en **Descargas SAT** o elegir **Guardar e.firma**.

### Reportar un problema o enviar una sugerencia

1. En **Ayuda → Reportar un problema**, elige el tipo y el módulo. Describe los pasos y qué salió mal. Evita pegar archivos, contraseñas o información de clientes.
2. Para quitar un nombre, importe u otro detalle, selecciona el texto y pulsa **Ocultar selección**. El formulario lo sustituye por `[oculto]`.
3. Pulsa **Revisar**. ConXml busca datos sensibles en tu equipo y sustituye las coincidencias por etiquetas resaltadas. Por ejemplo, si escribes «Falla al abrir XAXX010101000», la vista previa mostrará «Falla al abrir [RFC]». Hasta aquí no se transmite el reporte.
4. Comprueba el texto completo. **Editar** conserva las sustituciones y permite corregirlo. El formulario no recupera los valores ocultos. Si cierras antes de confirmar, se descarta el borrador.
5. **Enviar reporte** comparte con soporte la descripción visible, tipo, módulo, versión, sistema e identificadores de equipo y operación. No se adjuntan archivos ni registros. Guarda el folio. Si falta la confirmación, **Reintentar** usa el mismo texto y la misma operación.

La detección reconoce formatos habituales de RFC, CURP, UUID, correos, teléfonos mexicanos, números de cuenta, rutas, enlaces, credenciales y fragmentos de XML. Puede omitir datos en texto libre o marcar un dato técnico. Revisa especialmente nombres, importes, direcciones y contraseñas sin etiqueta.

El reporte permanece en la bandeja hasta que el administrador lo elimine manualmente. Resolverlo no lo borra. Para solicitar la eliminación, comunica a soporte únicamente el folio. Tras la baja queda un comprobante técnico de la operación sin el texto del mensaje.

### Visores de comprobantes

- **Facturas XML 4.0** muestra ingresos, egresos y traslados.
- **Pagos-PPD** permite [revisar pagos y aplicaciones por factura](configuraciones/vistas-conciliacion-de-pagos.md). Usa la pestaña Pagos para sumar cada movimiento una sola vez.
- **Nóminas** muestra empleado, periodo y días pagados. El neto calculado suma percepciones y otros pagos y resta las deducciones. La diferencia compara ese neto con el total del CFDI. El subsidio pagado forma parte de otros pagos. El causado se muestra por separado.

Al exportar **Pagos-PPD**, Excel abre la pestaña que estabas consultando. Incluye las cinco vistas y un resumen por cliente y moneda. **Nóminas** genera una hoja con el desglose de cada recibo. Se exportan todas las columnas del visor en su orden original, incluso las ocultas, y todas las páginas de resultados. El orden de filas elegido se aplica a la hoja activa.

Los totales de cada hoja responden a los filtros de Excel. Si hay varias monedas, la fila **Todo en MXN** reúne únicamente los importes convertidos. El **Resumen** conserva los resultados al momento de exportar. Cuenta cada factura pendiente una vez, usando el saldo de su última parcialidad en la consulta. Los totales incluyen los estados SAT presentes en la selección. Filtra por estado para revisar solo los vigentes.

Pulsa un encabezado para ordenar. En [Columnas visibles](configuraciones/columnas-visibles-en-tablas.md) puedes ocultar campos o mostrar también los que están vacíos en todas las páginas filtradas.

## Línea de comandos

Usa `conxml --version` para consultar la versión. Sustituye `CLIENTE_1` por la clave del cliente registrado en el catálogo. La CLI y la interfaz utilizan la misma [ubicación de datos](pdf-y-respaldos.md#datos-y-sesión) salvo que indiques otra base con `--db` en los comandos que lo admiten.

### Importar comprobantes

```bash
conxml import /ruta/a/carpeta/con/xmls CLIENTE_1
```

### Validar estatus ante el SAT

```bash
# Validar los comprobantes pendientes de un cliente
conxml estatus --cliente CLIENTE_1

# Volver a validar todos los comprobantes de este cliente
conxml estatus --cliente CLIENTE_1 --force
```

### Exportar a Excel

```bash
# Listado general de comprobantes
conxml export listado salida_listado.xlsx --cliente CLIENTE_1 --desde 2026-01-01 --hasta 2026-01-31

# Reporte de conciliación de pagos REP
conxml export pagos salida_pagos.xlsx --cliente CLIENTE_1
```

### Proceso semanal por cliente

La cola trabaja con una raíz de entrada que sigue el patrón `<cliente>/Emitidas/AAAA/MM/` o `<cliente>/Recibidas/AAAA/MM/`. Usa las claves del catálogo para nombrar las carpetas. Revisa la configuración generada antes de ejecutar las consultas de estatus.

```bash
conxml semana detect /ruta/a/entrada --config semana.json
conxml semana run --config semana.json --periodo 2026-11
```

El primer comando detecta las carpetas y escribe la configuración. El segundo importa, consulta estatus y exporta por cliente. Para pedir XML nuevos según un horario, usa [Descarga SAT periódica](configuraciones/descarga-sat-periodica.md).

### Licencia

`conxml licencia edicion` identifica el perfil de distribución y `conxml licencia estado` muestra su estado. Para activar una edición protegida, usa `conxml licencia activar` e introduce el código cuando la terminal lo solicite. Consulta [Licencias](licencias-cloud.md).

## Servicios del SAT

Selecciona un cliente con RFC y abre **Servicios** en el menú lateral. Las fichas de opinión y constancia trabajan con el cliente activo. **Certificados digitales** y [Buzón Tributario](buzon-tributario.md) muestran clientes del despacho. Antes de iniciar una consulta verifica el RFC de la fila.

### Carpeta de e.firma del cliente

En **Bóveda de XML → Carpeta e.firma** abre la carpeta local del cliente activo. Copia ahí exactamente un certificado de e.firma `.cer` y su llave `.key`. Puedes conservar los nombres originales. No guardes contraseñas ni sellos digitales en esta carpeta. Al volver a **Opinión 32-D** o **Constancia fiscal**, ConXml detecta el par. Si hay más de un archivo de cada tipo, deja solo el par que vayas a usar.

La carpeta **Firmas** está en el directorio local del cliente. Los archivos guardados con **Descargas SAT → Guardar e.firma** tienen prioridad.

### Descargas del cliente activo

En **Servicios → Opinión 32-D** o **Constancia fiscal**, comprueba el cliente, el RFC y la fecha del último archivo antes de pedir otro. **Abrir último** permite consultar el documento guardado sin conectarse al SAT.

- **Automática** usa la e.firma local. Ingresa la contraseña en ConXml por cada trámite, incluso para el mismo RFC. Cancelar el cuadro detiene la solicitud. ConXml no guarda la contraseña ni consulta el llavero.
- **Semiautomática** abre el navegador para que completes el acceso directamente en el SAT. ConXml intenta generar, validar y archivar el PDF. Es la opción inicial de la ficha cuando no hay un par de archivos de e.firma disponible.

Pulsa **Descargar PDF** para consultar únicamente el trámite y el cliente de la ficha. El historial incluye las versiones anteriores, el nombre de cada archivo y la ruta local. Pulsa la ruta subrayada o **Carpeta del trámite** para ver los documentos. **Carpeta del cliente** abre el directorio general del cliente activo. Cambia de cliente para consultar otro RFC.

ConXml usa el formulario oficial del SAT en un perfil temporal del navegador local. Durante el llenado desconecta ese perfil de la red. El código de la página tiene acceso al certificado, la llave cifrada y la contraseña para firmar en el equipo. Antes de pulsar Enviar se restablece la conexión con un filtro que comprueba el destino, los campos originales del formulario y la firma del desafío para el RFC seleccionado. Si la validación falla se bloquea el envío. El SAT recibe la prueba firmada, el RFC, la serie del certificado y los datos de sesión.

Para la Opinión 32-D, ConXml descarga las bibliotecas y estilos autorizados del portal por una conexión separada sin cookies ni parámetros de sesión. ConXml no guarda contraseñas, claves ni sesiones en la base de datos. Guarda la carpeta de datos en una unidad local sin sincronización en la nube si quieres evitar copias externas de archivos por otros programas.

La descarga requiere conexión al SAT. En la CSF, ConXml conserva el campo oculto jcaptcha si está vacío y no hay una verificación activa. Si se detecta una verificación antes de cargar la e.firma, el modo visible permite completar el acceso en Chrome durante cinco minutos. También se bloquea el envío si aparecen o faltan campos, o si cambian valores del formulario. El motivo se muestra por categoría, sin guardar campos ni valores. Al cerrar ConXml no se reanuda la solicitud.

### Navegador SAT y diagnóstico en vivo

En modo automático, ConXml abre el navegador con un perfil temporal y muestra una vista adicional en su propia ventana. Intervén únicamente si se solicita verificación. Solo la vista de ConXml oculta los campos. La página se actualiza por etapas y durante la espera. Puedes desplazarla con la rueda. Los campos de entrada quedan cubiertos en la vista y las imágenes permanecen en memoria. Puede aparecer información fiscal en el resto de la página. Cierra la ventana al terminar.

El panel derecho muestra la hora, las etapas y los estados HTTP, sin guardar las direcciones de sesión ni el contenido de los formularios. Un HTTP 200 de carga significa que se recibió una página. La descarga se confirma cuando aparece **Archivado** o **Ya archivado**. Un HTTP 500 durante el acceso deja el trámite para revisión y por sí solo no identifica la causa.

**Pausar** interrumpe la automatización en el próximo paso disponible. Una solicitud ya enviada puede completarse y la sesión del SAT puede vencer. **Detener** detiene la solicitud en curso. Para interactuar directamente con el formulario utiliza **Semiautomática** desde la pantalla individual.

### Acceso asistido para opinión 32-D y constancia fiscal

1. En **Opinión 32-D** o **Constancia fiscal**, verifica el RFC y elige **Semiautomática → Descargar PDF**. Se necesita Chrome, Edge o Chromium de Playwright. ConXml abre una sesión temporal separada de tu perfil habitual e intenta completar el RFC en la página oficial de acceso.
2. Inicia sesión directamente en el SAT. Introduce la contraseña y el CAPTCHA si se solicitan o selecciona e.firma y completa el acceso. En este modo ConXml no reutiliza la autorización de descarga de XML.
3. ConXml intenta pulsar el botón de generación cuando está disponible y recibir el PDF. Si el portal muestra otro control, puedes pulsar el botón de generación o descarga en la misma ventana. El programa espera hasta cinco minutos. Cierra las ventanas de la sesión temporal para cancelar.
4. Espera la confirmación de ConXml. Solo se archivan PDF de hasta 20 MiB con el trámite esperado y un RFC inequívoco en el texto de la primera página. El cliente se fija al comenzar la solicitud. No se guardan copias idénticas. El perfil temporal se elimina al finalizar normalmente.

El trámite es interactivo y depende de la disponibilidad y el diseño del portal. Si no se recupera el PDF, usa **Portal del SAT** y luego **Importar PDF**. La revisión del texto no acredita autenticidad ni determina el sentido de la opinión. Los escaneos sin texto requieren reconocimiento previo.

### Certificados digitales

Consulta el vencimiento de la e.firma guardada o importa certificados públicos en formato DER con extensión .cer. El cálculo usa la hora del equipo al entrar a la pantalla. Para consultar revocaciones o recuperar certificados usa **Recuperar en SAT**. Este módulo no requiere archivos .key ni contraseñas.

### Historial por trámite

Cada ficha de Servicios muestra los documentos del cliente seleccionado. ConXml conserva los archivos anteriores y evita copias idénticas. Los PDF de 32-D y de constancia se consultan por separado. Los demás documentos ya archivados se conservan en la carpeta del cliente.

Si utilizas `Entrada fiscal` en la carpeta de datos, coloca allí PDF y certificados públicos para clasificación local. ConXml revisa la carpeta periódicamente mientras está abierto. En **Servicios → Certificados digitales → Resultados** comprueba el cliente asignado, los duplicados y los pendientes. Conserva las llaves privadas fuera de esa carpeta.

### Vencimientos de e.firma y CSD

En **Servicios → Certificados digitales** se muestran todos los clientes activos. El monitor revisa el certificado público de la e.firma guardada y los certificados importados. Cada certificado se cuenta una sola vez por cliente. Los archivos importados aparecen como **Por identificar** hasta que selecciones la fila y pulses **Marcar e.firma** o **Marcar CSD**. La etiqueta se guarda localmente y no cambia el archivo. La fecha se vigila incluso sin etiqueta.

Elige **Avisar desde** para ajustar el plazo de todo el despacho a 90, 60, 30, 15, 7 o 1 día. El valor inicial es 30 días. El número del menú suma los certificados ya vencidos y los que vencen dentro del plazo. Usa el filtro **Alertas** para verlos y selecciona una fila **Revisar** para consultar el problema detectado. El monitor se actualiza al entrar y cada minuto con ConXml abierto. El aviso se limita al equipo. La consulta de revocaciones y la renovación se hacen por separado.

### Buzón Tributario

En **Servicios → Buzón Tributario**, selecciona el RFC y consulta por separado las notificaciones y los comunicados. Si verificaste ambos números, usa **Registrar revisión**. Si faltó una bandeja o falló el acceso, usa **Registrar fallo** para conservar la última revisión completa. **Consultar bandejas** revisa un cliente. **Consultar autorizados** procesa todas las fichas activas con e.firma autorizada. **Programar diario** configura la revisión local y **Alertas** muestra los aumentos detectados. Consulta el [procedimiento y sus límites](buzon-tributario.md).

## Conciliación SAT

En **Comprobantes → Conciliación SAT**, verifica el cliente activo, el año, el mes y la dirección. **Ambos** incluye emitidos y recibidos en solicitudes independientes. Abrir la pantalla o cambiar de periodo solo lee información local.

1. Consulta el estado de los metadatos de cada dirección. La fecha indica cuándo se guardaron en ConXml. Si hay una actualización pendiente, se sigue mostrando la información anterior. Una importación manual no confirma la cobertura completa. Los metadatos guardados permiten revisar el mes sin volver a solicitarlos.
2. Pulsa **Conciliar con SAT** para solicitar metadatos o **Actualizar metadatos** para obtener una nueva versión. Introduce la contraseña de la e.firma en la ventana local. ConXml importa los paquetes disponibles y compara los comprobantes. En **Ambos** se solicitan las dos direcciones. Elige una sola si solo necesitas actualizar esa parte.
3. ConXml verifica cada folio de metadatos al enviarlo y, si queda pendiente, aproximadamente cada minuto mientras sigas en el mismo cliente. Puedes cambiar de pantalla. La revisión espera si hay otra operación o un diálogo abierto. Al guardar los metadatos, un aviso en ConXml muestra el periodo, la dirección, los CFDI y las diferencias. La descarga de XML requiere una acción aparte.

   La e.firma desbloqueada se mantiene en memoria para el seguimiento durante un máximo de 30 minutos por sesión. ConXml descarta la contraseña después de abrir la firma. El seguimiento termina al completar el folio, cambiar de cliente o cerrar ConXml. También puedes elegir **Más opciones → Pausar seguimiento de metadatos** para pausar todos los folios del cliente.

   Si el SAT tarda más o fallan tres consultas consecutivas, pulsa **Consultar avance** e introduce de nuevo la contraseña para retomar el mismo folio. También puedes usar **Descargas SAT → Solicitudes de este cliente → Consultar / descargar**. Si el envío quedó sin folio, verifica primero si el SAT lo recibió. Solo libera la reserva después de revisar el envío. ConXml no reenvía solicitudes automáticamente.
4. En **Pendientes**, usa el filtro de acción para elegir **Recuperar**, **Revisar** o **Sin validar**. La columna **Detalle** explica el motivo. Pulsa **Recuperar XML** para solicitar los vigentes faltantes o dañados. Sin selección se consideran los recuperables de todas las páginas filtradas. **Validar estatus** consulta los comprobantes seleccionados con XML local.

   | Tarjeta | Qué muestra |
   |---|---|
   | Faltantes vigentes | El SAT los reporta vigentes y el XML falta en la bóveda. |
   | XML dañados | El archivo no se puede leer o difiere del catálogo. Solo se recuperan los vigentes. |
   | Cancelados | Los cancelados según el SAT se consultan en Cancelaciones. Se excluyen de Pendientes aunque falte el XML o haya discrepancias. |
   | Diferencias reales | UUID solo locales con metadatos disponibles, datos distintos o estatus diferentes. |

   Los cancelados se cuentan por separado y se excluyen del cálculo de cobertura de vigentes. Sin metadatos, el estado queda por validar. Pulsa la misma tarjeta otra vez para quitar el filtro. Los totales **UUID SAT** y **En catálogo** del encabezado también abren el detalle.
5. Pulsa una tarjeta para ver sus comprobantes. **Cobertura XML vigentes** muestra el porcentaje de CFDI vigentes del SAT con XML local disponible y consistente con el catálogo. Si no hay vigentes, aparece un guion. **Conciliación** mide los registros sin discrepancias respecto del conjunto de UUID del SAT y locales por dirección. Los cancelados del SAT cuentan como registros sin acción, incluso si tienen una observación en el detalle. Los porcentajes dependen de los metadatos guardados. Si falta una dirección seleccionada, se muestra un guion. El cierre del periodo se consulta por separado.
6. Haz doble clic para abrir el XML o usa el menú contextual para ver su ubicación. **Exportar** genera el periodo completo o los pendientes en Excel. Desde **Pendientes**, la exportación respeta los filtros y separa los casos en **Recuperar** y **Revisar**.
7. En **Más opciones** puedes repetir y registrar la comparación local, consultar los UUID comunes, abrir la carpeta de conciliación o ir a Descargas SAT. Para importar metadatos TXT/ZIP o incorporar XML/ZIP elige una sola dirección. Los XML se guardan en la Bóveda.

### Resumen e historial

En **Resumen → Estado actual**, **Ambos** muestra dos filas por mes. Los importes corresponden a ingresos vigentes y los conteos incluyen todos los tipos de CFDI. Las columnas vacías y las incidencias sin casos se ocultan. Haz doble clic en una fila para ver importes por moneda, faltantes y dañados, cancelados, diferencias y el listado completo.

Para recuperar casos concretos, abre **Faltantes y dañados**, marca las casillas **Elegir** y pulsa **Recuperar XML**. Confirma la cantidad y el periodo en la ventana de e.firma. ConXml solicita el paquete del periodo e incorpora únicamente los XML vigentes seleccionados. Si el SAT deja el folio en proceso, pulsa **Consultar avance** en la misma pestaña.

Usa **Comprobantes** para filtrar por tipo. **Historial** conserva las cifras de cada revisión registrada. Consulta [cómo interpretar los indicadores, el cierre y los folios](../REVISION_CODEX_CONCILIACION.md).

La llave privada y la contraseña permanecen en el equipo. La conciliación documental por sí sola no determina el cumplimiento fiscal.

## Visor fiscal SAT

En **Conciliación SAT → Visor fiscal SAT** elige ejercicio y dirección. El visor lee los XML y estatus locales del cliente. Pulsa **Consultar** para volver a leerlos después de importar o validar comprobantes. La tabla muestra los doce meses y el total anual en MXN. Elige **Pesos** para redondear las sumas o **Centavos** para revisar los importes.

- Para reproducir la consulta de ingresos recibidos, selecciona **Recibidas**, **Ingreso**, **PUE**, **Bancarizado**, **Gastos y adquisición**, régimen **Todos** y leyenda fiscal **No**. El grupo bancarizado incluye las formas 02, 03, 04, 05, 06, 28 y 29. El grupo de usos comprende G01 y G03. Puedes elegir una clave específica de los XML disponibles.
- El régimen corresponde al emisor en emitidas y al receptor en recibidas. El filtro de leyenda usa el complemento de leyendas fiscales. Al cambiar el tipo o dirección se restablecen sus criterios iniciales.
- Ingresos y egresos se agrupan por emisión. Los pagos se agrupan por fecha de pago. Cada documento relacionado aporta su importe pagado y sus impuestos, con la equivalencia y el tipo de cambio del pago. Para filtrar por uso hace falta la factura de origen. El conteo de comprobantes usa UUID únicos en cada periodo.
- Haz doble clic en una cifra para ver **Integran**, **Excluidas** o **Todas**. Cada exclusión tiene un motivo. Una factura que aporta al subtotal puede quedar fuera de una base de IVA específica. Busca por nombre, UUID, RFC o motivo. Abre el XML con doble clic. En pagos también puedes abrir la **Factura relacionada**.
- Solo los vigentes con datos suficientes aportan importes. Los cancelados se cuentan por separado. Un guion indica falta de información del mes. La columna de metadatos indica la fecha de guardado local del corte por emisión. Un pago puede constar en un XML emitido en otro mes. Revisa los meses parciales, XML ausentes y estatus sin validar antes de comparar con el portal.

### Rastrear una cifra

En el detalle de un mes o del total anual, pulsa **Cálculo**. Para ingresos y egresos, el desglose parte del subtotal, resta descuentos, suma impuestos trasladados y resta retenciones. Las bases con **↳** son informativas y no se vuelven a sumar. Si el resultado difiere del XML, la tabla muestra la diferencia y el total del XML usado en el visor.

Para pagos, el desglose agrupa lo aplicado por concepto, distingue los pagos sin base desglosada y muestra cualquier diferencia frente al importe pagado. Haz doble clic en un concepto para ver los CFDI que aportan a ese paso. Usa **Volver al año** para regresar a la tabla mensual.

### Completar el ejercicio

**Solicitar metadatos** revisa tanto emitidos como recibidos del ejercicio seleccionado, independientemente de la dirección que estés viendo. El botón muestra cuántos meses faltan o tienen seguimiento pendiente en cada dirección. La ventana de e.firma detalla los meses de cada grupo. Introduce la contraseña una sola vez. ConXml tramita ambas direcciones en paralelo y envía una solicitud por cada mes nuevo de cada dirección, sin filtros por tipo de CFDI, régimen o método de pago. La recuperación de XML sigue siendo manual.

El visor excluye meses futuros, cortes completos y archivos importados manualmente. Si falta el mes actual, solicita hasta hoy. Un corte parcial del SAT se vuelve a solicitar cuando el mes ya cerró. Los folios en proceso se retoman sin duplicar el envío. Los envíos inciertos, vencidos, rechazados o con un trámite de XML pendiente se revisan en **Descargas SAT**.

Puedes cambiar de pantalla y seguir trabajando con el mismo cliente. La columna **Metadatos** indica el avance. Al terminar ambas direcciones, ConXml muestra un solo aviso que separa los meses listos y los que requieren revisión por dirección. Si cierras la aplicación, cambias de cliente o pasan 30 minutos, usa **Retomar seguimiento** o **Solicitar metadatos** en el ejercicio para continuar. **Consultar** solo lee el catálogo local.

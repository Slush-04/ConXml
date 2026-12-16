# Uso de ConXml


## Interfaz gráfica

Inicia la aplicación de escritorio:

```bash
conxml-gui
```
*(o también mediante `python -m conxml.ui_main`)*

Desde la interfaz gráfica podrás:

- Seleccionar o crear clientes.
- Cargar carpetas enteras de archivos XML.
- Personalizar qué columnas ver en pantalla y ocultar las que no utilices.
- Consultar el estatus SAT masivo con barra de progreso.
- Generar y abrir directamente los reportes en Excel.
- Abrir una vista previa PDF con doble clic y guardar PDF individuales o lotes ZIP.
- Crear y restaurar respaldos locales desde Ajustes, incluyendo clientes, catálogo,
  XML, preferencias y sesión. Al cerrar se guarda un respaldo automático (últimos 10).
- Continuar con el último cliente, pantalla, filtros y carpetas de trabajo.

La lectura conserva el catálogo por defecto. Consulta
[PDF y respaldos locales](pdf-y-respaldos.md) para las opciones de exportación,
restauración y almacenamiento.

---

## Línea de comandos

El proyecto expone el comando `conxml`:

### Importar comprobantes

```bash
conxml import /ruta/a/carpeta/con/xmls CLIENTE_1
```

### Validar estatus ante el SAT

```bash
# Validar los comprobantes pendientes de un cliente
conxml estatus --cliente CLIENTE_1

# Forzar revalidación de todo el catálogo
conxml estatus --cliente CLIENTE_1 --force
```

### Exportar a Excel

```bash
# Listado general de comprobantes
conxml export listado salida_listado.xlsx --cliente CLIENTE_1 --desde 2026-01-01 --hasta 2026-01-31

# Reporte de conciliación de pagos REP
conxml export pagos salida_pagos.xlsx --cliente CLIENTE_1
```

### Proceso semanal automatizado

```bash
conxml semana
```

---


## Servicios del SAT

Selecciona un cliente con RFC y abre **Servicios** en el menú lateral.

### Carpeta de e.firma del cliente

En **Bóveda de XML → Carpeta e.firma** abre la carpeta local del cliente activo. Copia ahí exactamente un certificado de e.firma `.cer` y su llave `.key`. Puedes conservar los nombres originales. No guardes contraseñas ni sellos digitales en esta carpeta. Al volver a **Servicios → Cola de trámites**, ConXml detecta el par. Si hay más de un archivo de cada tipo, deja solo el par que vayas a usar.

La ubicación es `boveda/<cliente>/e.firma` dentro de los datos locales, aun si los XML se guardan en otra unidad. Los archivos guardados con **Descargas SAT → Guardar e.firma** tienen prioridad. **Quitar guardada** no borra los originales que colocaste en la bóveda. ConXml excluye toda la carpeta de e.firma de los respaldos ZIP.

### Cola de trámites con e.firma local

1. Abre **Servicios → Cola de trámites**. También puedes pulsar **Usar e.firma local** desde una opinión o constancia para preseleccionar ese documento.
2. Confirma que cada cliente tenga RFC y e.firma en su bóveda o guardada en **Descargas SAT**. La cola también admite un único par .cer y .key en la raíz de la bóveda del cliente si no hay archivos en su subcarpeta e.firma. La columna **Guardada** indica que existen los archivos, sin comprobar la contraseña ni su vigencia.
3. Si ConXml ya tiene autorización en el almacén seguro del sistema para ese cliente, la consulta al ejecutar el lote. Si solo guardaste archivos, selecciona una fila y usa **Desbloquear para el lote**. Repite para los clientes que necesites. El desbloqueo se conserva en memoria hasta terminar el lote, limpiar la selección o salir de la pantalla antes de empezar.
4. Selecciona las filas con Ctrl o ⌘ y clic, o usa **Seleccionar todos**. Marca **Opinión 32-D**, **Constancia fiscal** o ambas. Revisa la selección antes de pulsar **Ejecutar con e.firma**. Este botón autoriza las consultas seleccionadas en ese momento.
5. ConXml procesa un trámite a la vez, con una sesión temporal independiente en Chrome, Edge o Chromium. Si un trámite falla, continúa con el siguiente. Selecciona una fila para ver el motivo y vuelve a ejecutar solo los pendientes. **Detener** impide comenzar nuevos trámites. Una petición ya enviada al SAT puede terminar antes de que se cierre la sesión.

ConXml usa el formulario oficial del SAT en un perfil temporal del navegador local. Durante el llenado desconecta ese perfil de la red. El código de la página tiene acceso al certificado, la llave cifrada y la contraseña para firmar en el equipo. Antes de pulsar Enviar se restablece la conexión con un filtro que comprueba el destino, los campos originales del formulario y la firma del desafío para el RFC seleccionado. Si la validación falla se bloquea el envío. El SAT recibe la prueba firmada, el RFC, la serie del certificado y los datos de sesión.

Para la Opinión 32-D, ConXml descarga las bibliotecas y estilos autorizados del portal por una conexión separada sin cookies ni parámetros de sesión. La cola no guarda contraseñas, claves ni sesiones en la base de datos. Guarda la carpeta de datos en una unidad local sin sincronización en la nube si quieres evitar copias externas de archivos por otros programas.

La cola requiere conexión al SAT. Si cambia la pantalla de autenticación o el SAT pide intervención adicional, revisa el resultado y usa **Acceso asistido**. El lote no se reanuda al cerrar ConXml ni se firma fuera de los trámites seleccionados.

### Navegador SAT y diagnóstico en vivo

En **Servicios → Cola de trámites**, selecciona **Automático visible** antes de ejecutar el lote. ConXml abre el navegador con un perfil temporal y muestra una vista adicional en su propia ventana. Evita interactuar con el navegador durante el trámite para no duplicar envíos. Solo la vista de ConXml oculta los campos. La página se actualiza por etapas y durante la espera. Puedes desplazarla con la rueda. Los campos de entrada quedan cubiertos en la vista y las imágenes permanecen en memoria. Puede aparecer información fiscal en el resto de la página. Cierra la ventana al terminar.

El panel derecho muestra la hora, las etapas y los estados HTTP, sin guardar las direcciones de sesión ni el contenido de los formularios. Un HTTP 200 de carga significa que se recibió una página. La descarga se confirma cuando aparece **Archivado** o **Ya archivado**. Un HTTP 500 durante el acceso deja el trámite para revisión y por sí solo no identifica la causa. Si falla la autenticación, la cola omite los demás trámites de ese RFC durante el lote y continúa con los otros RFC.

**Pausar** interrumpe la automatización en el próximo paso disponible. Una solicitud ya enviada puede completarse y la sesión del SAT puede vencer. **Detener** cancela el resto del lote. Para interactuar directamente con el formulario utiliza **Acceso asistido** desde la pantalla individual.

### Acceso asistido para opinión 32-D y constancia fiscal

1. En **Opinión 32-D** o **Constancia fiscal**, verifica el RFC y pulsa **Acceso asistido**. Se necesita Chrome, Edge o Chromium de Playwright. ConXml abre una sesión temporal separada de tu perfil habitual e intenta completar el RFC en la página oficial de acceso.
2. Inicia sesión directamente en el SAT. Introduce la contraseña y el CAPTCHA si se solicitan o selecciona e.firma y completa el acceso. En este modo ConXml no reutiliza la autorización de descarga de XML.
3. ConXml intenta pulsar el botón de generación cuando está disponible y recibir el PDF. Si el portal muestra otro control, puedes pulsar el botón de generación o descarga en la misma ventana. El programa espera hasta cinco minutos. Cierra las ventanas de la sesión temporal para cancelar.
4. Espera la confirmación de ConXml. Solo se archivan PDF de hasta 20 MiB con el trámite esperado y un RFC inequívoco en el texto de la primera página. El cliente se fija al comenzar la solicitud. No se guardan copias idénticas. El perfil temporal se elimina al finalizar normalmente.

El trámite es interactivo y depende de la disponibilidad y el diseño del portal. Si no se recupera el PDF, usa **Abrir portal SAT** y luego **Importar PDF**. La revisión del texto no acredita autenticidad ni determina el sentido de la opinión. Los escaneos sin texto requieren reconocimiento previo.

### Certificados digitales

- **Certificados digitales**. Consulta el vencimiento de la e.firma guardada o importa certificados públicos en formato DER con extensión .cer. El cálculo usa la hora del equipo al entrar a la pantalla. Para consultar revocaciones o recuperar certificados usa **Abrir portal SAT**. Este módulo no requiere archivos .key ni contraseñas.

**Abrir carpeta** muestra las copias locales en `clientes/<clave>/servicios/<RFC>/<trámite>` dentro de la ubicación de datos. Se conservan las versiones distintas. Protege esa carpeta como el resto del expediente fiscal.

### Expediente fiscal automático

1. En **Servicios → Expediente fiscal**, pulsa **Entrada fiscal**. Se abre la carpeta del mismo nombre dentro de la ubicación de datos de ConXml. Coloca ahí los PDF y certificados públicos `.cer` de tus clientes, directamente en esa carpeta. Conserva las llaves privadas fuera de la entrada.
2. ConXml revisa la entrada al iniciar y cada minuto mientras está abierto. También puedes elegir **Procesar ahora** para reintentar los pendientes o **Importar archivos** para elegir un lote de otra ubicación. Las operaciones en curso pueden aplazar la revisión.
3. Consulta **Resultados** para ver la última clasificación de cada archivo en la sesión, incluidos duplicados y motivos de rechazo. El número junto a **Expediente fiscal** indica pendientes. Si faltaba un cliente, registra su RFC y vuelve a procesar la entrada.
4. Cada cliente ve su propio expediente. Busca por documento, periodo o nombre del archivo y abre la copia con doble clic. Para cambiar de expediente, cambia el cliente activo. El botón **Bóveda de XML** lleva a los comprobantes que ya administra ConXml.

El expediente admite constancias y cédulas fiscales, opiniones 32-D, declaraciones, acuses, líneas de captura, comprobantes de pago, notificaciones, devoluciones, retenciones y certificados públicos. La clasificación de PDF se basa en frases reconocibles y un único RFC en el texto de la primera página. Se requiere una sola coincidencia entre los clientes activos. Revisa los resultados, especialmente si aparecen varios trámites en un documento. Los escaneos sin texto necesitan reconocimiento de texto previo.

Las copias se organizan por RFC y categoría y, cuando se identifica el ejercicio y el periodo, por año y mes. La fecha de importación es independiente del periodo fiscal. ConXml conserva los originales y evita repetir copias idénticas. Al volver a iniciar puede identificar como duplicados los archivos ya procesados que continúen en la entrada. Los respaldos de ConXml excluyen los archivos `.cer` y las llaves privadas, por lo que debes conservar los certificados originales.

### Vencimientos de e.firma y CSD

En **Servicios → Vencimientos** se muestran todos los clientes activos. El monitor revisa el certificado público de la e.firma guardada y los certificados importados. Cada certificado se cuenta una sola vez por cliente. Los archivos importados aparecen como **Por identificar** hasta que selecciones la fila y pulses **Marcar e.firma** o **Marcar CSD**. La etiqueta se guarda localmente y no cambia el archivo. La fecha se vigila incluso sin etiqueta.

Elige **Avisar desde** para ajustar el plazo de todo el despacho a 90, 60, 30, 15, 7 o 1 día. El valor inicial es 30 días. El número del menú suma los certificados ya vencidos y los que vencen dentro del plazo. Usa el filtro **Alertas** para verlos y selecciona una fila **Revisar** para consultar el problema detectado. El monitor se actualiza al entrar y cada minuto con ConXml abierto. No envía mensajes externos, consulta revocaciones ni renueva certificados.

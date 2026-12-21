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

En modo automático, ConXml abre el navegador con un perfil temporal y muestra una vista adicional en su propia ventana. En modo automático, intervén únicamente si se solicita verificación. Solo la vista de ConXml oculta los campos. La página se actualiza por etapas y durante la espera. Puedes desplazarla con la rueda. Los campos de entrada quedan cubiertos en la vista y las imágenes permanecen en memoria. Puede aparecer información fiscal en el resto de la página. Cierra la ventana al terminar.

El panel derecho muestra la hora, las etapas y los estados HTTP, sin guardar las direcciones de sesión ni el contenido de los formularios. Un HTTP 200 de carga significa que se recibió una página. La descarga se confirma cuando aparece **Archivado** o **Ya archivado**. Un HTTP 500 durante el acceso deja el trámite para revisión y por sí solo no identifica la causa.

**Pausar** interrumpe la automatización en el próximo paso disponible. Una solicitud ya enviada puede completarse y la sesión del SAT puede vencer. **Detener** detiene la solicitud en curso. Para interactuar directamente con el formulario utiliza **Semiautomática** desde la pantalla individual.

### Acceso asistido para opinión 32-D y constancia fiscal

1. En **Opinión 32-D** o **Constancia fiscal**, verifica el RFC y elige **Semiautomática → Descargar PDF**. Se necesita Chrome, Edge o Chromium de Playwright. ConXml abre una sesión temporal separada de tu perfil habitual e intenta completar el RFC en la página oficial de acceso.
2. Inicia sesión directamente en el SAT. Introduce la contraseña y el CAPTCHA si se solicitan o selecciona e.firma y completa el acceso. En este modo ConXml no reutiliza la autorización de descarga de XML.
3. ConXml intenta pulsar el botón de generación cuando está disponible y recibir el PDF. Si el portal muestra otro control, puedes pulsar el botón de generación o descarga en la misma ventana. El programa espera hasta cinco minutos. Cierra las ventanas de la sesión temporal para cancelar.
4. Espera la confirmación de ConXml. Solo se archivan PDF de hasta 20 MiB con el trámite esperado y un RFC inequívoco en el texto de la primera página. El cliente se fija al comenzar la solicitud. No se guardan copias idénticas. El perfil temporal se elimina al finalizar normalmente.

El trámite es interactivo y depende de la disponibilidad y el diseño del portal. Si no se recupera el PDF, usa **Portal del SAT** y luego **Importar PDF**. La revisión del texto no acredita autenticidad ni determina el sentido de la opinión. Los escaneos sin texto requieren reconocimiento previo.

### Certificados digitales

- **Certificados digitales**. Consulta el vencimiento de la e.firma guardada o importa certificados públicos en formato DER con extensión .cer. El cálculo usa la hora del equipo al entrar a la pantalla. Para consultar revocaciones o recuperar certificados usa **Recuperar en SAT**. Este módulo no requiere archivos .key ni contraseñas.

### Historial por trámite

Cada ficha de Servicios muestra los documentos del cliente seleccionado. ConXml conserva los archivos anteriores y evita copias idénticas. Los PDF de 32-D y de constancia se consultan por separado. Los demás documentos ya archivados se conservan en la carpeta del cliente.

La clasificación local de archivos en Entrada fiscal sigue funcionando. Los resultados se consultan en **Vencimientos → Resultados**.

### Conciliación SAT

En **Comprobantes → Conciliación SAT**, verifica el cliente activo, el año, el mes y la dirección. **Ambos** incluye emitidos y recibidos en solicitudes independientes. Abrir la pantalla o cambiar de periodo solo lee información local.

1. Selecciona **Semiautomática** (predeterminada) o **Automática** y pulsa **Conciliar con SAT**. Introduce la contraseña en la ventana local. ConXml solicita los metadatos, descarga los paquetes disponibles, los importa y compara los comprobantes por UUID.
2. En modo automático, al recibir los metadatos ConXml también solicita los paquetes necesarios para incorporar los XML vigentes faltantes o dañados y vuelve a comparar. Utiliza el mismo desbloqueo durante la operación. En semiautomático revisa **Diferencias** y pulsa **Recuperar faltantes**. Si seleccionas comprobantes solo se incorporan los elegidos. Sin selección se consideran todos los recuperables del periodo, incluso los ocultos por filtros. La contraseña se vuelve a pedir para esta operación separada.
3. Si el SAT tarda, pulsa **Consultar avance** para retomar el folio con un nuevo desbloqueo. En **Descargas SAT → Solicitudes de este cliente** también puedes seleccionar la fila y pulsar **Consultar / descargar**. Allí se consulta ese folio sin iniciar solicitudes nuevas. Si está completado se abre el periodo local. Un envío incierto debe revisarse antes de liberar la reserva.
4. Pulsa los indicadores para ver el listado correspondiente. La coincidencia mide UUID comunes respecto al SAT y puede alcanzar el 100 % aunque haya archivos dañados o discrepancias. En **Diferencias** puedes validar el estado de las filas seleccionadas ante el SAT, abrir un XML o su ubicación y exportar las diferencias filtradas. **Exportar Excel** abarca el periodo completo con historial anual.
5. Usa **↻** para repetir y registrar la comparación local. En **Más opciones** puedes importar metadatos TXT/ZIP e incorporar XML/ZIP descargados previamente para una sola dirección. Una fuente manual no confirma cobertura completa. **Abrir carpeta** muestra los archivos de conciliación del periodo. Los XML se guardan en la Bóveda.

La llave privada y la contraseña permanecen en el equipo. El SAT recibe solicitudes firmadas con el certificado público. La conciliación documental no determina el cumplimiento fiscal.

### Vencimientos de e.firma y CSD

En **Servicios → Vencimientos** se muestran todos los clientes activos. El monitor revisa el certificado público de la e.firma guardada y los certificados importados. Cada certificado se cuenta una sola vez por cliente. Los archivos importados aparecen como **Por identificar** hasta que selecciones la fila y pulses **Marcar e.firma** o **Marcar CSD**. La etiqueta se guarda localmente y no cambia el archivo. La fecha se vigila incluso sin etiqueta.

Elige **Avisar desde** para ajustar el plazo de todo el despacho a 90, 60, 30, 15, 7 o 1 día. El valor inicial es 30 días. El número del menú suma los certificados ya vencidos y los que vencen dentro del plazo. Usa el filtro **Alertas** para verlos y selecciona una fila **Revisar** para consultar el problema detectado. El monitor se actualiza al entrar y cada minuto con ConXml abierto. No envía mensajes externos, consulta revocaciones ni renueva certificados.

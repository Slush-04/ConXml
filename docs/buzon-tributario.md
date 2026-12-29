# Buzón Tributario en ConXml

**Consulta individual, masiva y diaria.** El objetivo es localizar clientes con pendientes, registrar los intentos fallidos y distinguir una revisión completa de una cuenta que nadie ha revisado. El portal del SAT sigue siendo la fuente oficial. El registro local no acredita una notificación ni sustituye la consulta del portal.

[Checklist de pruebas y despliegue](buzon-checklist.md)

## Empezar en Servicios → Buzón Tributario

1. Revisa la columna **e.firma**. **SAT** indica autorización previa para tareas SAT. **Buzón** indica permiso específico para este módulo. El estado describe la configuración local. ConXml comprueba el llavero y la vigencia de la firma al ejecutar la consulta.
2. Si aparece **Sin autorizar**, selecciona la ficha y pulsa **Autorizar e.firma**. La firma debe estar en la bóveda y corresponder al RFC. La contraseña se conserva en el llavero de esta cuenta del equipo. Usarla una sola vez en **Consultar bandejas** no habilita lotes. **Excluir de lotes** desactiva la ficha en el Buzón sin cancelar la programación de XML.
3. Pulsa **Consultar autorizados** para iniciar el lote. La búsqueda y el filtro solo cambian lo que ves. Se incluyen todas las fichas activas, autorizadas y con RFC válido. Cada consulta usa su propio navegador temporal. El lote guarda cada intento automáticamente. **Detener lote** conserva los resultados ya registrados.
4. Usa **Programar diario** para elegir una hora local en formato de 24 horas. Se propone 08:00. El horario se activa al guardar y abarca también autorizaciones futuras. Pulsar el horario y aceptar con el campo vacío lo desactiva. Si la hora ya pasó al configurar, comienza mañana.
5. En **Alertas** puedes ver y reconocer avisos locales. Esta acción no cambia el estado de lectura en el SAT. El menú de Servicios muestra el número de alertas sin reconocer. Si el programa estaba cerrado, se muestran al entrar. El monitor de la interfaz comprueba los cambios aproximadamente cada minuto mientras está libre.

### Qué significan las cifras

- Los guiones significan que falta una lectura completa. Un cero requiere un dato comprobado. La primera lectura positiva genera una alerta inicial. Después se comparan por separado las notificaciones y los comunicados. Un cambio de 2 a 5 genera una alerta de +3. Una repetición de 5 no genera otra.
- El resumen global usa las últimas lecturas completas, que pueden ser de distintas fechas. Si llegó a verificarse el contador de notificaciones pero falló la segunda bandeja, **Parcial** indica el valor observado. La tabla conserva los dos conteos completos anteriores y se avisa de que falta verificar comunicados. Una lectura incompleta nunca equivale a cero.
- Filtra por alertas, pendientes, fallos, autorizaciones o falta de revisión. Selecciona una fila para ver la orientación correspondiente. **Historial** ofrece fechas, origen, avisos y motivos de fallo. Ante un error de llavero, revisa la sesión del equipo. Para renovar el permiso del Buzón, excluye la ficha y vuelve a autorizarla.
- No se descargan documentos ni se pulsan filas. El control detecta variaciones de cantidades. No identifica sustituciones con el mismo total, asuntos ni plazos. Los avisos permanecen en ConXml y no se envían por correo.

### Programación con la aplicación cerrada

El horario está desactivado inicialmente. ConXml reutiliza el ejecutor del usuario para las tareas SAT en macOS, Windows y Linux. Requiere el equipo encendido, la sesión iniciada, el llavero disponible, licencia activa y acceso al portal. Si el equipo se reactiva más tarde ese día, el ejecutor puede recuperar el turno. No acumula turnos de días anteriores. Desactivar el Buzón conserva el ejecutor compartido de XML.

Un bloqueo evita solapamientos entre consultas del Buzón. La reserva diaria por fecha local, cliente y RFC se realiza antes de entrar al SAT. Si falla la consulta o se interrumpe el proceso, el turno queda consumido. Para repetir la consulta ese día usa el botón manual. Las autorizaciones se comprueban por ficha. Desactivar la agenda detiene los siguientes clientes del lote programado.

## Registro manual

1. En **Servicios → Buzón Tributario**, busca por nombre o RFC. La tabla reúne a todos los clientes activos, incluso si tienes otro cliente seleccionado en ConXml. El resumen cuenta clientes de toda la lista, incluidos los ocultos por la búsqueda.
2. Selecciona una fila y pulsa **Abrir portal SAT**. Comprueba el RFC del diálogo. Se abre el sitio público en el navegador predeterminado. Elige **Iniciar sesión**. El navegador puede conservar otra sesión. Si el RFC del portal no coincide, sal de ella antes de continuar.
3. Consulta por separado los listados de notificaciones y comunicados. Evita abrir documentos, firmar o aceptar acuses para obtener un conteo. Si la consulta exige estas acciones, detente y avisa al responsable.
4. Con ambos conteos verificados, pulsa **Registrar revisión**. Captura primero las notificaciones pendientes y luego los comunicados pendientes. Confirma el RFC y los valores. Usa cero únicamente al verificar que no hay pendientes en esa categoría. Cancela si hay dudas.
5. Si el acceso falla o la lectura es parcial, usa **Registrar fallo**. Ante una discrepancia de RFC, no registres cantidades de otra sesión. Cierra la sesión del SAT antes de pasar al siguiente cliente.
6. Consulta **Historial** para ver los intentos en orden descendente. Si capturaste mal un dato, repite la revisión y registra el resultado corregido. La captura anterior permanece. **Actualizar lista local** vuelve a leer el catálogo sin consultar al SAT.

## Consulta asistida experimental

Selecciona un RFC y pulsa **Consultar bandejas**. Elige el modo de acceso en el diálogo del cliente.

- **Sí** usa la e.firma local. Si el llavero del equipo no tiene la contraseña, introdúcela en la ventana de ConXml. El programa la usa solo en esa consulta. Comprueba la ficha activa, la correspondencia de certificado y llave, el RFC y la vigencia. Admite un par anterior con propietario comprobado sin copiarlo ni migrarlo. Usa un perfil temporal en segundo plano y el formulario de inicio de sesión del SAT. Ante una verificación interactiva, detiene el acceso. Selecciona el modo manual para continuar en una sesión nueva.
- **No** abre un perfil temporal visible. Inicia sesión personalmente y entra en **Mis expedientes → Mis notificaciones**.
- **Cancelar** sale sin iniciar la consulta.

No abras las filas ni sus documentos. ConXml intenta comprobar el RFC y el indicador de pendientes dos veces. ConXml navega en la misma pestaña a la ruta fija del listado Mis comunicados. Si el SAT redirige la consulta, sigue la indicación de la barra inferior solo si la sesión sigue activa con el mismo titular.

La vista real de Mensajes de interés muestra «Mensajes no leídos», «No existe información» y «Mensajes leídos» cuando la primera sección está vacía. ConXml exige esas tres marcas consecutivas en el marco visible del SAT y dos lecturas estables. Valida el RFC en notificaciones y compara el nombre del titular en las dos páginas. El encabezado de comunicados observado carece de un RFC independiente. Si hay filas sin contador verificable, la revisión queda pendiente de comprobación manual. El caso con contador explícito y destinatario solo se ha probado con datos sintéticos.

El perfil temporal se cierra al terminar. La espera para las bandejas es de 45 segundos tras el acceso automático y cinco minutos en modo manual y el botón permite cancelar. Solo se registra una lectura completa si confirmas ambos números. El origen queda como Asistida. Los errores de lectura no sobrescriben revisiones previas.

El navegador requiere Chrome o Edge compatible con Playwright. ConXml no reutiliza las cookies del navegador habitual. La automatización no pulsa filas ni descarga archivos. La desactivación de descargas no protege frente a acciones manuales dentro del portal. No uses este piloto para abrir documentos.

## Interpretación y atención

| Situación | Qué muestra ConXml | Acción sugerida |
| --- | --- | --- |
| Sin revisión completa | Guiones en cantidades y fecha | Consultar ambos apartados |
| 0 y 0 | Último registro sin pendientes | Comprobar la fecha antes de confiar en él |
| Notificaciones pendientes | Fila roja | Avisar al responsable autorizado para valorar el acto |
| Solo comunicados pendientes | Fila ámbar | Revisar los mensajes de interés |
| Fallo después de una revisión | Conteos previos y fecha del intento fallido | Reintentar y escalar si persiste |
| Cliente sin RFC | Acciones deshabilitadas | Corregir la ficha del cliente |

Una fila puede contar como pendiente y fallida al mismo tiempo. La hora indica cuándo se guardó la captura. No representa el envío del aviso, la apertura de un documento ni el inicio de un plazo. Dos revisiones con el mismo total pueden corresponder a mensajes distintos. El despacho debe revisar también sus medios de contacto y determinar las fechas aplicables con el documento oficial. ConXml no calcula vencimientos ni envía avisos externos en esta entrega.

## Arquitectura y datos

- El menú en `ui/app.py` carga `ui/pantalla_buzon.py`. Se reutiliza PanelFiscal y la tabla con búsqueda y desplazamiento. Cada selección conserva clave, RFC y nombre. El navegador externo recibe únicamente la URL pública fija.
- `sat/portal_buzon.py` abre el navegador aislado, controla la sesión y dirige la consulta a las bandejas. `sat/lector_buzon.py` interpreta las señales visibles para identificar al titular y extraer los conteos.
- `sat/buzon.py` crea bajo demanda la tabla SQLite `buzon_revisiones` y un índice por cliente, RFC e identificador en el catálogo existente. Cada fila incluye id, cliente, RFC normalizado, fecha UTC, origen Manual, Asistida, Masiva o Diaria y dos enteros entre 0 y 999999 o dos valores nulos para un fallo. Se presenta la hora local del equipo.
- La escritura valida que el cliente siga activo y conserve su RFC dentro de una transacción con punto de recuperación. La consulta obtiene el intento más reciente y la última lectura completa por separado. Un cambio de RFC separa los registros históricos y no los traslada al nuevo RFC.
- `sat/lote_buzon.py` procesa una ficha por vez. `buzon_eventos` vincula diagnóstico, alerta y reconocimiento a la revisión. `buzon_diario` registra los turnos reservados.
- El catálogo no guarda contraseñas ni documentos del Buzón. La autorización específica usa un servicio separado del llavero. El perfil de consulta es temporal. El navegador externo administra su propia sesión. El catálogo contiene información fiscal identificable. Restringir el acceso al equipo y a las copias según las políticas del despacho. La bitácora carece de identidad individual de operador y de garantías contra cambios directos a SQLite.
- Antes de desplegar, respaldar y probar la restauración del catálogo en una copia. Para revertir la interfaz, volver a la compilación anterior y conservar la tabla adicional. No sobrescribir datos posteriores con una copia antigua. Validar compatibilidad de la versión anterior en un entorno de prueba.

## Qué se ha comprobado en el piloto

El botón **Consultar bandejas** del panel de desarrollo obtuvo cero notificaciones pendientes y cero comunicados sin leer en una sesión autorizada. El resultado coincidió con la consulta directa. Durante ese ensayo se rechazó guardar la lectura. El [registro del piloto](buzon-checklist.md) distingue las observaciones en Chrome de las pruebas con páginas simuladas.

Antes de ampliar el uso, falta comprobar el recorrido completo desde la aplicación instalada, guardar con confirmación y verificar el historial al reiniciar. También falta contrastar una cuenta autorizada con mensajes pendientes y comprobar cómo distingue el portal el total de la página visible.

La consulta puede iniciarse por cliente o en lote. Si la sesión cambia de titular, una bandeja no carga o el contador es ambiguo, vuelve a la revisión manual. La [programación de descargas de XML](configuraciones/descarga-sat-periodica.md) tiene su propio horario, independiente del Buzón.

## Fuentes y alcance

- [Buzón Tributario del SAT](https://www.sat.gob.mx/minisitio/BuzonTributario/index.html) y [preguntas sobre notificaciones](https://www.sat.gob.mx/minisitio/BuzonTributario/quienes_deben_habilitarlo.html).
- [Mensajes de interés](https://wwwmat.sat.gob.mx/consulta/63850/conoce-que-son-los-mensajes-de-interes-que-te-llegan-a-tu-buzon-tributario) y [artículo 17-K del CFF](https://wwwmat.sat.gob.mx/articulo/20961/articulo-17-k).

La verificación del enlace público solo comprueba el acceso al sitio y al inicio de sesión. La consulta asistida depende de las etiquetas visibles en el portal autenticado. No se ha validado una API de lectura.

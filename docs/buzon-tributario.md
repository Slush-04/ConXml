# Buzón Tributario en ConXml

**Seguimiento manual y piloto de consulta asistida.** El objetivo es localizar clientes con pendientes, registrar los intentos fallidos y distinguir una revisión completa de una cuenta que nadie ha revisado. El portal del SAT sigue siendo la fuente oficial. El registro local no acredita una notificación ni sustituye la consulta del portal.

[Checklist de pruebas y despliegue](buzon-checklist.md)

## Guía para quien revisa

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
- `sat/buzon.py` crea bajo demanda la tabla SQLite `buzon_revisiones` y un índice por cliente, RFC e identificador en el catálogo existente. Cada fila incluye id, cliente, RFC normalizado, fecha UTC, origen Manual y dos enteros entre 0 y 999999 o dos valores nulos para un fallo. Se presenta la hora local del equipo.
- La escritura valida que el cliente siga activo y conserve su RFC dentro de una transacción con punto de recuperación. La consulta obtiene el intento más reciente y la última lectura completa por separado. Un cambio de RFC separa los registros históricos y no los traslada al nuevo RFC.
- El módulo no guarda contraseñas ni documentos. El perfil de consulta es temporal. El navegador externo administra su propia sesión. El catálogo contiene información fiscal identificable. Restringir el acceso al equipo y a las copias según las políticas del despacho. La bitácora carece de identidad individual de operador y de garantías contra cambios directos a SQLite.
- Antes de desplegar, respaldar y probar la restauración del catálogo en una copia. Para revertir la interfaz, volver a la compilación anterior y conservar la tabla adicional. No sobrescribir datos posteriores con una copia antigua. Validar compatibilidad de la versión anterior en un entorno de prueba.

## Siguientes entregas y criterios de decisión

### 1. Piloto de lectura

Con un contribuyente autorizado, observar solo los listados visibles tras el inicio de sesión y completar la ficha del checklist. Distinguir totales históricos, no leídos y pendientes. Verificar qué ve una cuenta sin mensajes y cómo se presenta la paginación. Si el RFC, los dos valores o la naturaleza de los contadores son ambiguos, mantener el modo manual. No asumir que las rutas de acceso de Constancia o 32-D funcionan para el Buzón.

### 2. Consulta asistida

Construir un adaptador independiente para el navegador de ConXml. Validar origen HTTPS, ruta, sesión y RFC antes de leer. Limitarlo a las vistas de listado verificadas. Un resultado completo contendrá cliente, RFC, fecha, origen y ambos conteos. Antes de persistirlo, validar otra vez el RFC del catálogo. Separar los estados de sesión vencida, intervención requerida, portal desconocido y error temporal. Ningún error equivale a cero. Ante CAPTCHA, cambio de sitio o petición de firma, detener la operación y devolver el control al usuario.

Probar el lector con páginas sintéticas que reproduzcan únicamente las estructuras necesarias. Prohibir acciones sobre filas, enlaces a documentos, acuses, firmas y respuestas. Si hay folios estables visibles sin abrir, evaluar una tabla de comunicaciones con clave única por cliente, RFC, tipo y folio. Hasta entonces solo se pueden anunciar cambios de conteo.

### 3. Cola y programación

Reutilizar la cola de trámites únicamente después de comprobar aislamiento de sesiones. Procesar un RFC a la vez, bloquear ejecuciones simultáneas por cliente, permitir cancelar y destruir el contexto del navegador al finalizar. Limitar los reintentos a errores transitorios. Ante fallos de identidad o autenticación, detener ese cliente. Habilitar horarios solo por autorización explícita, con detalle de última ejecución, próxima revisión y estado de cada RFC. Si se necesita interacción en cada acceso, ofrecer recordatorios locales.

### 4. Gestión y correo opcional

Evaluar lectura de avisos mediante OAuth con permisos mínimos y consentimiento por cuenta. No seguir enlaces de correos. Si no se identifica un único contribuyente, enviar a revisión manual. Evitar duplicados por identificador de mensaje. Asignar responsables, evidencias y fechas confirmadas por el contador. Separar el estado interno de atención del estado oficial del SAT. Definir retención, permisos y exportación antes de almacenar asuntos o documentos.

## Fuentes y alcance

- [Buzón Tributario del SAT](https://www.sat.gob.mx/minisitio/BuzonTributario/index.html) y [preguntas sobre notificaciones](https://www.sat.gob.mx/minisitio/BuzonTributario/quienes_deben_habilitarlo.html).
- [Mensajes de interés](https://wwwmat.sat.gob.mx/consulta/63850/conoce-que-son-los-mensajes-de-interes-que-te-llegan-a-tu-buzon-tributario) y [artículo 17-K del CFF](https://wwwmat.sat.gob.mx/articulo/20961/articulo-17-k).

La verificación pública solo comprueba el acceso al sitio y el enlace a inicio de sesión. No se ha validado una API de lectura ni la interfaz autenticada.

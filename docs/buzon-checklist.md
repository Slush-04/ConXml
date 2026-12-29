# Buzón Tributario · Checklist de integración

[Guía de operación y diseño](buzon-tributario.md). Marcar cada punto únicamente con evidencia. Usar datos ficticios en el repositorio.

**Estado del piloto.** El panel de desarrollo ya consultó ambas bandejas vacías en una sesión real. Falta comprobar una cuenta con pendientes y el guardado desde el instalador. Los ensayos y sus límites se detallan [al final de esta lista](#prueba-del-botón-con-sesión-real-y-bandejas-sin-pendientes).

## Entrega inicial

- [x] Incorporar el módulo en Servicios con acceso a la página oficial sin parámetros de cliente.
- [x] Mostrar clientes activos, búsqueda, conteos, fecha de revisión y último intento.
- [x] Separar el historial por clave y RFC. Conservar los valores previos ante un fallo.
- [x] Confirmar antes de escribir. Cancelar la segunda captura sin insertar datos.
- [x] Probar valores inválidos, cambio de RFC, persistencia y ausencia de datos.
- [x] Probar la interfaz con catálogo temporal y navegador simulado.
- [x] Verificar el enlace público de inicio de sesión sin enviar credenciales.
- [ ] Verificar en Windows y macOS el menú normal y compacto, texto ampliado, teclado y desplazamiento horizontal.
- [ ] Probar actualización desde una copia de catálogo anterior, respaldo, restauración y reversión.

## Pruebas reproducibles

Ejecutar desde la raíz con el entorno de desarrollo activo. La prueba gráfica requiere pantalla. La segunda orden realiza una petición pública al SAT.

```sh
python -m pytest tests/test_lote_buzon.py tests/test_buzon.py tests/test_portal_buzon.py tests/test_lector_buzon.py tests/test_servicios.py tests/test_portal_documentos.py -q
python -m pytest tests/test_buzon.py -m integration -q
```

Si cambia el enlace oficial, comprobar manualmente el dominio de destino antes de actualizar la prueba. Una prueba omitida por falta de pantalla queda pendiente.

## Piloto autenticado · Responsable autorizado del despacho

- [ ] Registrar autorización, entorno, versión y alcance del piloto fuera del repositorio.
- [ ] Usar un perfil de navegador aislado y confirmar RFC visible tras iniciar sesión.
- [ ] Identificar las dos bandejas sin abrir mensajes, documentos ni acuses.
- [ ] Comprobar si existen conteos explícitos de pendientes, filtros, páginas y estados vacíos.
- [ ] Verificar que consultar el listado no cambie el estado de lectura ni produzca un acuse. Suspender ante duda.
- [ ] Registrar revisión manual y cotejar el historial con lo observado.
- [ ] Cerrar sesión y verificar ausencia de datos de la cuenta al volver al portal.
- [ ] Repetir en otro perfil autorizado antes de habilitar procesamiento multicliente.

### Ficha por escenario

| Campo | Evidencia sin datos fiscales |
| --- | --- |
| Fecha, plataforma, versión y responsable | Pendiente |
| Escenario | Vacío / con pendientes / parcial / sesión vencida |
| RFC coincide | Sí / no / no visible |
| Conteos verificables por categoría | Sí / no y significado de las etiquetas |
| Pasos de intervención | Inicio de sesión / verificación / otro |
| Cambio de estado o acuse | Ninguno confirmado / incierto / detectado |
| Decisión | Mantener manual / probar lector asistido |

No adjuntar HTML de sesiones reales, cookies, tokens, capturas identificables, llaves ni contraseñas. Para pruebas automáticas recrear las vistas con valores ficticios.

## Antes de automatizar · Desarrollo y pruebas

- [ ] Validar rutas y controles permitidos. Bloquear accesos a detalle, firma, aceptación y respuesta.
- [ ] Probar RFC distinto, cambio de cliente, múltiples páginas, sesión caducada, conteo ambiguo, CAPTCHA y caída de red.
- [x] Demostrar con datos simulados que los fallos nunca borran pendientes ni se registran como revisiones completas.
- [ ] Comparar los resultados del lector con revisión humana en todos los escenarios admitidos.
- [ ] Probar cancelación, aislamiento entre cuentas y limpieza de sesiones sin registrar secretos.
- [ ] Validar el permiso por cliente, límites de reintentos, pausa y desactivación del programador.
- [ ] Medir tiempo manual por RFC, intervenciones y discrepancias. No activar la cola con errores de identidad, falsos ceros o efectos sobre documentos.
- [ ] Obtener aceptación del despacho y publicar instrucciones de soporte y reversión.

## Piloto parcial de notificaciones en Chrome

- [x] Comprobar en una sesión abierta que la vista de notificaciones expone destinatario, contador de pendientes y total separado sin pulsar Ver.
- [x] Reproducir la lectura con etiquetas transcritas y verificar casos negativos con datos sintéticos mediante `python -m pytest tests/test_lector_buzon.py tests/test_buzon.py -q`.
- [ ] Verificar el significado de los indicadores de Mis comunicados cuando hay pendientes reales.
- [ ] Verificar en el paquete distribuido la conexión del lector con el navegador, el uso de HTTPS, el origen de la página, el marco y la carga completa. El lector aislado no comprueba por sí solo la vigencia de la sesión.
- [ ] Verificar que la navegación desde el inicio no altere estados. El piloto comenzó con la bandeja ya abierta y no escribió una revisión.

## Ensayo de las dos bandejas

- [x] Ejecutar `python -m pytest tests/test_portal_buzon.py tests/test_lector_buzon.py tests/test_buzon.py -q` en un perfil temporal con páginas simuladas.
- [x] Comprobar ausencia de peticiones de documentos en la simulación y rechazo de RFC ajeno.
- [x] Contrastar en Chrome la ruta, el marco, el nombre del titular y la señal de lista vacía de Mis comunicados sin abrir mensajes.
- [x] Probar el caso vacío en navegador aislado, titular distinto, marco oculto y señal ambigua.
- [ ] Contrastar en una sesión con mensajes sin leer cómo se distingue el total de la paginación. Mantener revisión manual si no hay conteo verificable.
- [ ] Validar de extremo a extremo desde ConXml con el operador presente antes de programar consultas.

## Prueba del botón con sesión real y bandejas sin pendientes

- [x] Ejecutar el botón Consultar bandejas del panel de desarrollo en un catálogo temporal con una sola ficha autorizada. La prueba invocó el botón por código, aceptó el diálogo inicial y rechazó guardar el resultado.
- [x] Obtener en la misma ejecución 0 notificaciones pendientes y 0 comunicados sin leer. Coinciden con las dos vistas observadas por separado. No se activaron enlaces de mensajes ni documentos.
- [ ] Probar navegación completa desde el menú del instalador, confirmación de guardado y persistencia tras reiniciar en un entorno de pruebas.
- [ ] Validar otra sesión autorizada con pendientes antes de considerar la ejecución por lotes.

## Acceso con e.firma de la bóveda

- [x] Verificar en sesión real el botón del panel de desarrollo con desbloqueo local de una sola vez, acceso automático y consulta de los dos listados vacíos. No se guardó la revisión ni se abrió ningún mensaje o documento.
- [x] Comprobar que el par anterior se utiliza sin migración y se rechaza si cambia el propietario.
- [ ] Validar en otro perfil la recuperación de una contraseña ya autorizada en el llavero del sistema.

## Revisión masiva y diaria

- [x] Probar el botón de lote con fichas sintéticas, un llavero simulado y un catálogo temporal.
- [x] Verificar exclusión, autorización específica, revocación, cancelación y continuidad ante errores.
- [x] Comprobar la comparación entre lecturas, primer positivo, avisos parciales y reconocimiento local.
- [x] Simular la ejecución programada, el bloqueo entre procesos, la reserva diaria y la desactivación.
- [x] Ensayar el filtro de navegación en páginas de prueba y el rechazo de destinos de detalle.
- [ ] Confirmar funcionamiento del horario instalado con el programa cerrado en cada plataforma distribuida.
- [ ] Contrastar en un piloto real autorizado la versión actual del filtro de navegación y el caso con comunicaciones pendientes.

# Guía de operación para un piloto privado

## Preparación

1. Registrar versión, commit, plataforma, edición esperada, huella SHA-256 del paquete, responsable y fecha de la prueba. Usar un perfil nuevo con XML sintéticos de dos clientes. Identificar si el paquete incluye los [cambios en desarrollo](../docs/cambios.md). No publicar los paquetes de ensayo.
2. En UpdateManager, crear una licencia por días con una etiqueta interna y el límite de equipos acordado. El código se muestra una vez. Entregarlo por el canal privado aprobado. Evitar capturarlo en registros, grabaciones o tickets.
3. Instalar en el primer equipo. Comprobar que se solicita activación y que el nombre de la edición coincide. Registrar solo el identificador interno del caso.
4. Confirmar el primer acceso en el panel, la vigencia y el número de equipos. Validar que un equipo adicional respeta el límite asignado usando cuentas de ensayo.

## Recorrido con datos de ensayo

| Paso | Acción | Comprobación |
| --- | --- | --- |
| 1. Bóveda | Cargar dos veces la misma carpeta y cambiar de cliente. | Los UUID no se duplican. Cada cliente conserva su selección y los XML que le corresponden. |
| 2. Facturas | Ordenar, filtrar y desplazarse por varias páginas. Ocultar una columna y volver a abrir el visor. | Las preferencias se conservan. El total incluye todas las páginas filtradas. |
| 3. Pagos-PPD | Elegir **Buscar por → Fecha de pago** y filtrar noviembre con un REP emitido en diciembre que incluya pagos de ambos meses. Abrir **Pagos**, luego **Conciliación** y exportar. | Solo entran pagos de noviembre. Un movimiento aplicado a dos facturas aparece una vez en Pagos y en dos filas de Conciliación. El libro conserva ambas vistas. |
| 4. Nóminas | Revisar un recibo y su fila en Excel. | El neto suma percepciones y otros pagos y resta deducciones. La diferencia muestra el neto menos el total del CFDI. |
| 5. Conciliación SAT | Elegir una dirección e importar metadatos sintéticos en **Más opciones**. Revisar **Pendientes**, **Cancelaciones** y el Excel filtrado. | Los cancelados se consultan por separado. El corte manual deja la cobertura sin confirmar. |
| 6. Visor fiscal SAT | Pulsar **Consultar** y abrir una cifra de un mes. Revisar **Integran**, **Excluidas** y **Cálculo**. | Se identifica la causa de cada exclusión. Las cifras corresponden a las fechas y filtros del ejercicio. |
| 7. PDF | Abrir una factura con impuestos locales y exportar una selección a ZIP. | El PDF conserva el desglose y cada UUID se incluye una sola vez. |

El recorrido anterior usa archivos locales. Para las solicitudes de REP y metadatos, separa los casos simulados de una consulta real autorizada. La [matriz de regresión](Pruebas-distribucion.md#regresión-de-los-cambios-en-desarrollo) detalla los escenarios. Si una función falta en el paquete ensayado, registra la versión y marca el paso como pendiente.

## Respaldo, acceso y recuperación

- Crear un respaldo antes de actualizar. Restaurarlo en un perfil aislado y comparar número de comprobantes, XML y preferencias. Los respaldos contienen información fiscal y deben almacenarse en una ubicación controlada.
- Probar renovación y reconexión. Confirmar recepción y visualización del aviso en el equipo de ensayo. Comprobar bloqueo y desbloqueo después de sincronizar. Reservar la revocación para el final.
- Una desconexión puede conservar el último permiso firmado hasta su vencimiento, con un máximo de 24 horas. No prometer suspensión instantánea sin conectividad.
- Ante equipo perdido, registrar el incidente y bloquear el dispositivo identificado en UpdateManager. Verificar por separado las plazas disponibles antes de ofrecer una transferencia. Bloquear un equipo no garantiza que se libere su plaza.
- Ante error de actualización, detener el despliegue, preservar los datos y recuperar la última versión aprobada con el procedimiento probado para la plataforma. No restaurar encima del único catálogo disponible.

## Registro por equipo

| Caso | Sistema y versión | Edición | Activación y renovación | Pasos 1 a 7 | Respaldo y actualización | Resultado |
|---|---|---|---|---|---|---|
| P01 | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Sin ejecutar |

Asocia cada fila a la ficha del paquete. Indica los pasos omitidos y anota las diferencias con el resultado esperado antes de cerrar el caso.

## Atención y cierre

Pedir versión, hora local, módulo, pasos para reproducir y mensaje depurado. Evitar códigos de activación, contraseñas, XML reales, archivos de e.firma y datos personales. Separar incidentes de acceso, pérdida de información y presentación. Suspender el piloto ante acceso indebido, pérdida de datos, alteración de totales o rechazo de una actualización válida. Documentar la corrección y repetir el caso antes de reanudar.

Para abrir el piloto quedan por asignar responsable de soporte, canal de contacto, condiciones comerciales, política de reemplazo y plazos de retención. No se ha enviado ninguna invitación.

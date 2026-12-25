# Automatizaciones SAT

Elige el flujo según lo que necesites obtener. Una solicitud de metadatos aporta un inventario de comprobantes. Para abrir un CFDI o generar su PDF necesitas el XML.

| Objetivo | Dónde iniciar | Qué continúa automáticamente | Cuándo intervenir |
| --- | --- | --- | --- |
| Descargar XML de un intervalo | [Descargas SAT](descarga_xml.md) | Con la aplicación abierta y el seguimiento activo se comprueban folios y se recuperan paquetes. | Reactiva el seguimiento después de cerrar ConXml. Para buscar REP posteriores, indica una fecha de corte adicional. |
| Obtener XML con horario | [Configuración → Descarga SAT periódica](configuraciones/descarga-sat-periodica.md) | El ejecutor del sistema solicita, revisa e importa por cliente, incluso con la interfaz cerrada. | Autoriza la firma del cliente en el equipo y revisa los envíos inciertos. |
| Comparar el mes contra el SAT | [Conciliación SAT](uso.md#conciliación-sat) | Después de solicitar metadatos se comprueban los folios y se compara el inventario con el catálogo. | Elige qué XML recuperar y revisa las diferencias. |
| Completar el año | [Visor fiscal SAT](uso.md#completar-el-ejercicio) | El plan retoma folios y solicita meses faltantes para emitidos y recibidos. | Revisa excepciones y fuentes manuales. La recuperación de XML se inicia por separado. |
| Procesar carpetas de varios clientes | [Comando semanal](uso.md#proceso-semanal-por-cliente) | Una ejecución encadena importación, estatus y exportación. | Prepara la configuración y ejecuta la cola para el periodo elegido. |
| Comprobar bandejas | [Buzón Tributario](buzon-tributario.md) | El piloto intenta leer los dos conteos en una sesión temporal. | Selecciona el RFC y confirma la lectura completa o registra el fallo. |

## Qué ocurre al cambiar de pantalla o cerrar

- En Descargas SAT, el acceso manual vence tras 30 minutos de inactividad por cliente. El seguimiento de folios, mientras siga activo, puede continuar después de que venza ese acceso. Se detiene al cerrar la aplicación.
- El seguimiento de metadatos permite navegar por otras pantallas del mismo cliente. Termina al completar el trabajo, agotar los 30 minutos de sesión, cambiar de cliente o cerrar ConXml. Tras tres errores consecutivos de consulta de un folio, usa **Consultar avance**. El plan anual ofrece **Retomar seguimiento**.
- La descarga periódica utiliza su propia autorización y horario. Para ejecutarse con la ventana cerrada necesita el equipo encendido, sesión de usuario iniciada y conexión. Sus frecuencias diaria, semanal y mensual cubren intervalos diferentes.
- La clasificación de **Entrada fiscal** y la revisión de certificados son tareas locales mientras ConXml está abierto. Consulta [Servicios del SAT](uso.md#servicios-del-sat).

## Antes de repetir una solicitud

Consulta **Descargas SAT → Solicitudes de este cliente**. Si hay un folio activo, revisa ese folio. Si quedó un envío incierto, confirma primero si se recibió. Un envío sin respuesta no demuestra que el SAT lo haya descartado. Consulta [historial y recuperación](descarga_xml.md#historial-y-recuperación) para interpretar tramos y paquetes.

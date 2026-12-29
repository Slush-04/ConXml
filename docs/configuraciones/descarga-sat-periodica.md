# Descarga SAT periódica

La programación y la autorización de la e.firma se administran por cliente en **Configuración → Programación SAT**. Verifica el nombre y el RFC del cliente activo antes de guardar.

1. Registra el RFC del cliente.
2. En esa sección de Configuración, pulsa **Autorizar e.firma…** y selecciona el certificado `.cer`, la llave `.key` y su contraseña. La contraseña se guarda en el almacén seguro del sistema, separado del catálogo y de las preferencias.
3. Elige las facturas emitidas, recibidas o ambas y el tipo de CFDI. ConXml usa la zona horaria del sistema.
4. Selecciona la frecuencia de envío y abre el selector de hora para elegir la hora y los minutos.
5. Elige cada cuántas horas revisar y el horario de inicio y fin. Activa la descarga y pulsa **Guardar programación**.

## Periodos de envío

| Frecuencia | Envío | XML solicitados |
| --- | --- | --- |
| Diario | Cada día | Desde las 00:00 hasta el momento del envío. Los XML posteriores quedan fuera y no se incluyen al día siguiente. |
| Semanal | Cada lunes | Semana anterior completa, de lunes a domingo. |
| Mensual | Día 2 de cada mes | Mes anterior completo, del primer al último día. |

Los planes anteriores conservan su activación, filtros, frecuencia diaria o semanal y hora de envío. Se aplican los nuevos periodos y se sustituye el horario anterior de revisión por una revisión cada hora de 08:00 a 17:00. El horario de envío inicial para clientes nuevos es el lunes a las 16:00.

## Revisión automática

El plan comprueba si ya existe una solicitud del mismo cliente, RFC, dirección, tipo y fechas. Si está en trámite, terminada, recuperada o ya se dividió tras un rechazo 5002, evita enviar el mismo intervalo otra vez. Cuando se eligen ambas direcciones se revisa cada una por separado.

Solo se consultan solicitudes periódicas pendientes del cliente. El intervalo de 1, 2 o 3 horas se cuenta desde el inicio del rango diario. Por ejemplo, cada 2 horas de 08:00 a 17:00 corresponde a las 08:00, 10:00, 12:00, 14:00 y 16:00. Si la solicitud se envía a las 17:30, se revisa desde las 08:00 del día siguiente.

Cuando el SAT entrega los paquetes, ConXml descarga y organiza los XML en la bóveda por cliente, dirección, año y mes y los importa al catálogo. Al terminar todas las solicitudes, la revisión queda inactiva hasta que haya otra pendiente. El seguimiento manual se mantiene separado. Los [tramos de una descarga rechazada con 5002](../descarga_xml.md#si-el-sat-rechaza-el-periodo-con-5002) heredan el seguimiento periódico. La búsqueda de REP posteriores al corte se configura desde [Descargas SAT](../descarga_xml.md#solicitar-el-periodo-y-añadir-rep-posteriores) en una operación manual.

## Con la aplicación cerrada

ConXml registra un ejecutor del usuario en el programador del sistema: `launchd` en macOS, Programador de tareas en Windows, y un temporizador de usuario de systemd en Linux. El ejecutor comprueba cada minuto si corresponde alguna tarea y termina después del trabajo. El equipo debe estar encendido, con la sesión del usuario iniciada y acceso a Internet. Al reanudar el equipo se recupera el último envío semanal o mensual pendiente. El envío diario solo se recupera el mismo día. Las revisiones esperan al siguiente turno programado.

La autorización usa Keychain en macOS, Credential Locker en Windows o Secret Service en Linux. No se usa un archivo de contraseñas en texto plano. En otro equipo, o si cambias la e.firma o el RFC, vuelve a autorizar. **Revocar autorización** retira la contraseña del almacén del sistema.

Cada horario queda registrado y un bloqueo entre procesos evita que la interfaz y el ejecutor envíen la misma tarea. Un envío con respuesta incierta no se reenvía automáticamente; revisa el historial y el estado de la última tarea en Configuración. Las tareas que no pudieron comenzar por falta de autorización vuelven a estar disponibles al autorizar la e.firma.

## Historial y columna Bajar

La tabla selecciona filas completas y reparte sus columnas en el ancho disponible. Junto a **Respuesta SAT**, el icono de **Bajar** permite guardar el ZIP de la solicitud o extraer sus XML en una carpeta. Si aún no se entregaron paquetes, primero consulta el estado.

Las solicitudes de descarga de XML y su caché de paquetes están disponibles **14 días desde la creación de la solicitud**. Al vencer, se elimina la fila del historial y la copia temporal usada para Bajar. Los XML organizados en la bóveda y las copias exportadas a una carpeta elegida por el usuario se conservan. La limpieza ocurre en el ejecutor y al abrir Descargas SAT.

Si el SAT entregó varios paquetes, Guardar ZIP crea un archivo que contiene esos paquetes originales. Extraer XML separa los archivos en carpetas por paquete para evitar colisiones de nombres.

## Referencias de integración

- [Almacenes seguros compatibles y API de keyring](https://keyring.readthedocs.io/en/latest/).
- [Agentes de usuario y ejecución periódica de launchd](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html).
- [Creación de tareas programadas en Windows](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/schtasks-create).

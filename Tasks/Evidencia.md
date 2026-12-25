# Evidencia de preparación comercial

Este registro conserva los resultados originales del primer corte. La [sesión del 19 de diciembre](Pruebas-distribucion.md#evidencia-de-la-sesión-del-19-de-diciembre-de-2026) tiene una muestra distinta y grupos que se solapan. Para evaluar los [cambios en desarrollo](../docs/cambios.md), utiliza la [matriz de regresión de la próxima candidata](Pruebas-distribucion.md#regresión-de-los-cambios-en-desarrollo) y registra sus resultados por separado.

Corte del 12 de diciembre de 2026. Fuentes locales de ConXml 0.2.32 y ConXml-UpdateManager-main. Equipo macOS ARM64, Python 3.14.6. Las muestras fiscales son de prueba y los contratos de red se ejercitaron con claves efímeras. La ejecución se dividió en grupos para aislar procesos y cachés.

| Grupo | Aprobadas | Evidencia |
|---|---:|---|
| ConXml, archivos a–t | 346 | Licencias trial y commercial, Bóveda, pagos, PDF, respaldos, diagnóstico, CLI y SAT simulado |
| ConXml, archivos u–z | 187 | Interfaz, paginación, consultas, verificación de firmas y actualización |
| ConXml, recuperación adicional | 14 | Al instalar PowerShell temporalmente se recuperaron 14 de los 15 casos omitidos. El grupo completo pasó 17 y omitió 1. Tres ya estaban contados. |
| UpdateManager | 99 | Incluye 11 subpruebas adicionales que no se suman |
| Worker y D1 local | 30 | Activación, límites concurrentes, renovación, mensajes, políticas y revocación |
| **Total único de las suites** | **676** | **547 de ConXml, 99 administrativas y 30 del servicio** |

## Verificaciones independientes

- El contrato JavaScript/Python verificó permiso, vencimiento, bloqueo y rechazo de revisión anterior.
- El recorrido CloudLicenses → Worker/D1 → LicenseClient pasó creación, activación, aviso recibido y mostrado, renovación repetida sin doble extensión, bloqueo, desbloqueo y revocación. Las peticiones se dirigieron a loopback en una base efímera.
- El administrador y ConXml coincidieron en sus claves públicas de actualización. ConXml aceptó las dos firmas de UpdateManager sobre artefactos sintéticos.
- La prueba de recuperación con PowerShell 7.6.0 se ejecutó sobre archivos locales y procesos simulados. El analizador de PowerShell aceptó el script de instalación modificado.
- En cinco lecturas de primera página sobre SQLite, la mediana fue de 211.33 ms para 50,000 comprobantes y de 0.45 ms para el otro cliente con uno. El conjunto de 1,201 documentos relacionados se leyó en una consulta. Una muestra en este equipo no establece un compromiso de rendimiento.
- El empaquetado de macOS comprobó las políticas embebidas en GUI y CLI. El ejecutable comercial indicó commercial al consultar su edición. La verificación local codesign no acredita notarización ni firma de editor comercial.

## Incidencias de la revisión

La primera ejecución administrativa usó un entorno sin cheroot. Al usar las dependencias del administrador pasó la suite. Se actualizaron expectativas antiguas de carpetas y conservación de ZIP. La prueba de pagos ahora aplica explícitamente el rango y comprueba la búsqueda con selección vacía. Una limpieza concurrente de caché de PyInstaller interrumpió una compilación. Se separaron las cachés del ensayo y del empaquetado antes de repetirlo.

La primera regresión de interfaz produjo 59 avisos de escalado del logotipo. Tras adaptar el logotipo al intérprete Tk y la escala de cada ventana, las siete pruebas seleccionadas de inicio, escalado y recuperación de sesión pasaron sin advertencias. Se repitieron compilación comercial de ensayo, comprobación de edición y codesign para GUI y CLI. Estas repeticiones no se suman al total.

## Límites

Queda sin ejecutar el caso test_frozen_windowed_launcher_starts_system_powershell, exclusivo de Windows. Se excluyó deliberadamente test_consulta_real_contra_sat porque utiliza catálogo local y SAT real. No se operó el servicio desplegado, no se generaron licencias reales y no se publicaron versiones. Las pruebas acreditan los casos cubiertos, sin constituir una certificación de seguridad ni una garantía contra todo uso indebido.

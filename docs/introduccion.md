# Introducción de primera apertura

Al estrenar un perfil, ConXml reproduce un video local antes de recuperar el último cliente o abrir el selector. Pulsa **Saltar** en la esquina inferior derecha para continuar de inmediato. Si dejas que termine o cierras el reproductor, el inicio también continúa.

La preferencia `introduccion_vista` se guarda en `preferencias.json` al salir
correctamente del reproductor, preservando las demás preferencias. Si falla
la reproducción, el inicio continúa y se vuelve a intentar en la siguiente apertura.
Puedes repetirla desde **Sistema → Ayuda → Ver introducción** sin cambiar esa preferencia.

La aplicación utiliza un MP4 propio. Los dos [videos del sitio web](../web/README.md#videos-del-proyecto) tienen sus propios archivos y portadas. Para actualizar la introducción de escritorio hay que incluir el nuevo MP4 en la compilación.

El video y los reproductores están incluidos en la distribución y no requieren
conexión. macOS utiliza AVKit y Windows utiliza WPF mediante PowerShell del sistema.
El reproductor se supervisa sin bloquear Tk y se cierra si se destruye la aplicación.

## Desarrollo y compilación

El proyecto editable `videos/conxml-introduccion` se conserva en el archivo externo
de desarrollo indicado en [Organización](orden-carpetas.md). El MP4 final pertenece
a `src/conxml/ui/assets/introduccion.mp4`. `conxml.spec` incluye ese archivo
y el script de Windows. En macOS compila el reproductor Swift con `swiftc`.
`./scripts/build_mac.sh` genera `dist/ConXml.app` con todos los recursos.

En desarrollo en macOS, el reproductor debe estar compilado en
`build/native/conxml-intro-player`. Si falta, el programa inicia normalmente.

## Verificación de la compilación anterior

Se verificaron en macOS el botón Saltar visible sobre el video, la salida del
reproductor, la continuación automática al finalizar en la aplicación compilada,
la persistencia de primera apertura y el segundo inicio sin video. Las pruebas
automatizadas cubren fallos de reproducción, preservación de preferencias,
limpieza al cerrar y repetición desde Ayuda. Windows requiere una prueba de
reproducción en un equipo Windows antes de distribuir esa plataforma.

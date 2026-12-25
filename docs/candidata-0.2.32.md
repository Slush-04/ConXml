# Candidata interna 0.2.32

Este registro conserva los resultados de la candidata interna de macOS. Para revisar el trabajo posterior a la [publicación v0.3.0 de Windows](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0), consulta los [cambios en desarrollo](cambios.md).

## Recursos y compilación

Se restauraron desde Git el logo PNG, el icono ICNS y el video de introducción.
El icono ICO también se comprobó. Los cuatro recursos mantienen sus SHA-256
originales y están incluidos en la aplicación compilada.

La versión coincide en el paquete Python, `pyproject.toml` y el bundle macOS.
Se compiló la edición `trial` con `config/licensing-trial.json`, incluida y
verificada dentro de ambos ejecutables. La clave pública de actualizaciones
también se verificó dentro de los archivos empaquetados.

Artefactos locales: `dist/candidates/0.2.32/`. La aplicación está en
`macos/ConXml.app` y la consola en `macos/conxml-cli`. Arquitectura: Apple Silicon
(`arm64`). La consola confirma `conxml 0.2.32` y edición `trial`.

## Cambios revisados

- Protección de extracción de ZIP y restauración de respaldos.
- Verificación Ed25519 de las actualizaciones y de los archivos que ejecuta
  el asistente de instalación.
- Cambios existentes de PDF, visor nativo, licencias y diagnóstico técnico,
  conservados en la candidata.
- Barras nativas en páginas desplazables para evitar ejecutar eventos idle
  desde el dibujado de una barra de CustomTkinter.
- Pruebas de distribución visual que procesan eventos normales de Tk antes
  de medir controles; se comprobó que usar únicamente eventos idle podía
  bloquear la ejecución en macOS/Tk 9.

## Evidencias

Validación por grupos: **416 pruebas aprobadas y 15 omitidas** de los 431 casos
seleccionados. La prueba de integración con servicios reales no se seleccionó.
Las omisiones corresponden a comprobaciones que requieren Windows/PowerShell.
Se conservan los intentos iniciales interrumpidos como diagnóstico; los casos
afectados se repitieron después de ajustar el procesamiento de eventos de Tk.
CustomTkinter todavía emite un aviso de imagen sin escalado HiDPI; no causó
fallos en estas pruebas.

Los informes XML y los logs de pruebas, el inventario de dependencias,
`recursos-verificados.json` y `verificacion-ejecutable.json` se conservan en
la carpeta de la candidata. El manifiesto y la instantánea privada del código
permiten identificar el contenido exacto sin depender de posteriores cambios
en la carpeta de trabajo.

## Antes de entregarla a usuarios

La compilación local lleva firma ad hoc; no está notarizada con Apple Developer.
Falta compilar y validar el instalador Windows en Windows, incluyendo instalación,
actualización, recuperación ante fallos y conservación de los datos del usuario.
También falta el recorrido manual con una licencia de prueba, los flujos principales
y la recogida de comentarios del grupo piloto.

Las pruebas automáticas usan datos temporales y casos sintéticos. Sus resultados
no certifican el funcionamiento actual del SAT ni sustituyen una prueba completa
en los equipos del grupo piloto.

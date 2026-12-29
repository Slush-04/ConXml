# Bienvenida de ConXml

En una instalación nueva, ConXml pide la licencia. Al activarla, muestra la
bienvenida una vez. Después podrás elegir dónde guardar los datos y crear
o seleccionar un cliente. Si la activación falla, puedes volver a intentarlo
sin que se reproduzca la animación.

Con una licencia vigente verás la bienvenida cada vez que abras ConXml.
Cambiar de cliente, volver a la ventana o revalidar la licencia durante la
misma sesión mantiene la sesión abierta sin repetir la bienvenida.

La animación dura al menos cuatro segundos. ConXml prepara el catálogo en
segundo plano. Si tarda más, el logotipo sigue iluminado y aparece un pequeño
indicador de carga. El sonido se reproduce una sola vez. La bienvenida se
desvanece en unos 360 ms cuando el selector está listo. El tiempo total desde
que abres el programa incluye también el arranque del ejecutable y, cuando
corresponda, la validación y la elección de carpeta.

Para silenciar la siguiente apertura, desactiva **Sistema → Configuración →
General → Sonido de inicio**. La animación sigue apareciendo. El video anterior permanece
disponible en **Sistema → Ayuda → Ver introducción**.

## Recursos y compilación

El prototipo editable se encuentra en
`Produccion/03_Guiones/ConXml_Inicio_F_4s.html`. Para actualizar el encuadre F
desde la carpeta del proyecto, ejecuta `python scripts/render_inicio.py` en el
entorno de desarrollo con Chrome y WebGL disponibles. El script captura la
escena a 50 cuadros por segundo y extrae la firma original.

ConXml usa tres archivos locales de `src/conxml/ui/assets`. El archivo
`inicio.webp` contiene la animación, `inicio_luz.webp` aporta el brillo durante
la espera e `inicio.wav` contiene el sonido. `conxml.spec` incluye los tres
recursos. La reproducción funciona sin navegador. Windows usa el audio del
sistema y macOS usa `afplay`. Si falla un recurso, el programa continúa.
Si falta el brillo de espera, se conserva el logotipo con el indicador. Si
se interrumpe la animación, ConXml continúa en cuanto estén listos los datos.

El ajuste `sonido_inicio` se guarda en `preferencias.json` y está activado por
defecto. La marca antigua `introduccion_vista` no controla la bienvenida.
El MP4 de Ayuda conserva los reproductores locales de Windows y macOS.

## Prueba local

`python -m pytest -q tests/test_inicio.py tests/test_ui_licencias.py` comprueba
el arranque con licencias simuladas y datos temporales. Para probar manualmente
el orden de activación usa una compilación de prueba o comercial. Al ejecutar
desde fuentes, la edición de desarrollo ya tiene acceso y va directamente a
la bienvenida.

En Windows, si al recrear varias ventanas de prueba en el mismo proceso
Tcl/Tk falla al cargar `init.tcl`, se puede ejecutar cada caso en su propio
proceso desde PowerShell.

```powershell
$casos = python -m pytest --collect-only -q tests/test_inicio.py tests/test_ui_licencias.py
if ($LASTEXITCODE) { throw "No se pudieron enumerar las pruebas" }
foreach ($caso in $casos) {
    if ($caso -match '^tests[/\\].+::test_') {
        python -m pytest -q -ra $caso
        if ($LASTEXITCODE) { throw "Error en $caso" }
    }
}
```

## Medición de apertura

Con el proyecto instalado en modo editable y PyInstaller disponible, ejecuta
`python scripts/benchmark_inicio.py --compilar --salida tiempos.json` desde la
raíz del proyecto. La prueba compila una copia temporal con una licencia simulada
y abre un proceso independiente en cada ensayo. Mide una primera activación,
tres reaperturas con 250 XML sintéticos y una carga con cinco segundos de
demora añadida. La medición termina cuando el selector está visible y disponible.

El sonido se silencia únicamente en los perfiles de prueba. Agrega `--sonido`
para reproducir la firma en el primer ensayo. Sin `--compilar`, se mide el
arranque desde Python. La aplicación de distribución conserva su propio punto
de entrada y validación de licencia.

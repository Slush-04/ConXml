# ConXml

Aplicación de escritorio para gestionar CFDI de varios clientes: lectura de XML
4.0, pagos y nómina, consulta y descarga SAT, catálogo SQLite, Excel, PDF y respaldos.

El código de la aplicación se mantiene privado por ahora. La distribución para
los usuarios se realiza mediante instaladores y paquetes firmados. El modelo de
cobro y cualquier futura liberación de módulos se definirán por separado.

## Organización

```text
src/conxml/           Aplicación, interfaz y lógica contable
  cfdi/              Modelos y lectores de XML
  catalog/           Catálogo e importación
  sat/               Servicios SAT y descargas
  export/            Reportes Excel y PDF
  ui/                Interfaz y recursos de la aplicación
tests/               Pruebas y archivos sintéticos
scripts/             Compilación, firma, publicación y pruebas de instalación
installer/           Instalador Windows
config/              Política pública de distribución
data/configuraciones/ Configuraciones predeterminadas sin datos fiscales
web/                 Página pública y sus recursos finales
docs/                Guías de uso, operación y desarrollo
.github/workflows/   Automatización de compilación y publicación
pyproject.toml       Dependencias y configuración del paquete
conxml.spec          Empaquetado de la aplicación
```

`data/`, `build/`, `dist/`, los entornos y los registros pueden existir localmente.
Los datos reales y los entregables generados no se versionan. Los proyectos de
video editables, tareas de agentes e investigaciones anteriores se trasladaron a
un [archivo externo recuperable](docs/orden-carpetas.md).

## Desarrollo local

Requiere Python 3.11 o posterior para usar Pillow 13. Desde una copia autorizada del repositorio:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
conxml-gui
```

En Windows, activa `.venv\Scripts\Activate.ps1` antes de instalar las dependencias.
También puedes iniciar con `python -m conxml.ui_main`. El lanzador local de macOS
`Abrir ConXml.command` utiliza `.venv-mac/`.

```sh
python -m pytest
```

Las pruebas SAT con servicios reales están excluidas por defecto. Las de interfaz
requieren una pantalla y algunas pruebas de instalación requieren Windows y
PowerShell; una ejecución sin ellos no verifica la instalación final.

## Compilar y distribuir

- Windows: `scripts/build_installer.ps1` produce el Setup y el ZIP actualizable.
- macOS: `scripts/build_mac.sh` produce `dist/ConXml.app` y la CLI.
- Las compilaciones incluyen solamente las claves públicas de verificación.
- Las firmas se generan localmente con `scripts/sign_updates.py`; la clave privada
  permanece en el llavero del editor.
- `scripts/package_web.py` genera `dist/conxml-web.zip` con los archivos públicos
  de la página, separados de Python, certificados y datos de clientes.

Antes de cambiar este repositorio a privado hay que migrar el canal público de
actualizaciones: el actualizador actual consulta las Releases de este mismo
repositorio. [Plan de distribución](docs/producto-y-distribucion.md).

## Documentación

- [Guías disponibles](docs/README.md).
- [Uso de la aplicación y CLI](docs/uso.md).
- [Arquitectura](docs/arquitectura.md).
- [Compilación y actualizaciones](docs/instalador-actualizaciones.md).
- [Firma de actualizaciones y respaldo de claves](docs/firma-actualizaciones.md).
- [Activación y licencias](docs/licencias-cloud.md).
- [Web y descargas](web/README.md).
- [Carpetas y archivo de desarrollo](docs/orden-carpetas.md).

## Datos y permisos de uso

Los XML, el catálogo y los respaldos permanecen en el equipo del usuario. Las
operaciones SAT y la activación de las ediciones de prueba requieren conexión.
Las credenciales utilizan el almacén seguro del sistema. Consulta el alcance del
servicio de licencias en su guía antes de distribuir una edición de prueba.

La aplicación no se distribuye bajo una licencia de código abierto. Mantener el
repositorio privado no cambia las licencias de las bibliotecas de terceros.

# ConXml

ConXml organiza los CFDI de varios clientes en un catálogo local. Permite descargar XML, comparar el catálogo con los metadatos del SAT, revisar pagos y nóminas y generar reportes de Excel, PDF y un borrador DIOT.

**Para empezar**, elige un cliente y comprueba su RFC. En **Comprobantes → Descargas SAT** solicita un periodo o abre **Facturas XML 4.0 → Elegir XML en Bóveda** para cargar archivos que ya tienes. Sigue la [guía de uso](docs/uso.md) o busca una tarea en el [índice de documentación](docs/README.md).

## Qué revisar según la tarea

| Necesitas | Dónde hacerlo |
| --- | --- |
| Detectar faltantes y recuperar XML vigentes | [Conciliación SAT](docs/uso.md#conciliación-sat) por mes y dirección |
| Revisar los importes de un ejercicio en MXN | [Visor fiscal SAT](docs/uso.md#visor-fiscal-sat) con detalle de cálculos y exclusiones |
| Encontrar un pago cuyo REP se emitió después del mes | [Descarga complementaria](docs/descarga_xml.md#solicitar-el-periodo-y-añadir-rep-posteriores) y [Pagos-PPD](docs/configuraciones/vistas-conciliacion-de-pagos.md) |
| Programar descargas de XML | [Configuración por cliente](docs/configuraciones/descarga-sat-periodica.md) |
| Consultar constancias, opinión 32-D o certificados | [Servicios del SAT](docs/uso.md#servicios-del-sat) |
| Registrar notificaciones y comunicados | [Buzón Tributario](docs/buzon-tributario.md) |
| Revisar proveedores y generar el TXT | [Reporte DIOT](docs/diot.md) |

## Código y versiones

Este repositorio es público. La rama `main` puede incluir funciones posteriores al último instalador. La [versión publicada v0.3.0](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0) incluye el instalador y el ZIP de Windows x64 con sus archivos de verificación. Consulta [la última publicación](https://github.com/Slush-04/ConXml/releases/latest) al elegir un paquete.

El árbol de desarrollo declara `0.2.32` en `pyproject.toml` y `src/conxml/__init__.py`. El flujo de Windows fija la versión solicitada en la copia de compilación. Para identificar una instalación, abre **Ayuda** o ejecuta `conxml --version`. Consulta los [cambios respecto a la versión distribuida](docs/cambios.md).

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
Tasks/               Plan del piloto, evidencia y procedimientos de revisión
.github/workflows/   Automatización de compilación y publicación
pyproject.toml       Dependencias y configuración del paquete
conxml.spec          Empaquetado de la aplicación
```

`data/`, `build/`, `dist/`, los entornos y los registros pueden existir localmente.
Los datos reales y los entregables generados no se versionan. Los proyectos de
video editables, tareas de agentes e investigaciones anteriores se trasladaron a
un [archivo externo recuperable](docs/orden-carpetas.md).

## Desarrollo local

ConXml requiere Python 3.11 o posterior. Ejecuta estos comandos en la raíz del repositorio en macOS o Linux.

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
PowerShell. Una ejecución sin ellos deja pendiente verificar la instalación final.

## Compilar y distribuir

- En Windows, `scripts/build_installer.ps1` produce el Setup y el ZIP actualizable.
- En macOS, `scripts/build_mac.sh` produce `dist/ConXml.app` y la CLI.
- Las compilaciones incluyen solamente las claves públicas de verificación.
- La [firma de los paquetes](docs/firma-actualizaciones.md) se realiza con la clave
  del editor en su llavero local. El flujo de publicación verifica ambos archivos.
- `scripts/package_web.py` genera `dist/conxml-web.zip` con los archivos públicos
  de la página, separados de Python, certificados y datos de clientes.

El actualizador consulta las publicaciones de este repositorio. Antes de cambiarlo a privado, sigue el [plan de distribución](docs/producto-y-distribucion.md) para trasladar el canal público de actualizaciones.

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

El catálogo y los respaldos se guardan en la ubicación de datos del equipo. Los servicios del SAT y la activación de las ediciones protegidas requieren conexión. El seguimiento manual usa credenciales en memoria. La [autorización periódica](docs/configuraciones/descarga-sat-periodica.md) utiliza el almacén seguro del sistema.

La aplicación no se distribuye bajo una licencia de código abierto. Las bibliotecas de terceros conservan sus propias licencias.

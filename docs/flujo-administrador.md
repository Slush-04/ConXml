# Integración con ConXml-UpdateManager

El Administrador inicia dos operaciones independientes en `Slush-04/ConXml`. **Windows build** genera los paquetes y el manifiesto de una ejecución. **Windows publish** publica los archivos de esa misma ejecución después de verificar las firmas del editor. Un cambio en `main` por sí solo no genera un instalador ni una publicación.

## Identificar la versión

La referencia publicada es [v0.3.0 para Windows x64](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0). Las fuentes declaran `0.2.32`. La compilación sincroniza la versión solicitada en su copia de trabajo sin crear un commit. Consulta [la publicación más reciente](https://github.com/Slush-04/ConXml/releases/latest) para elegir una versión superior y compara la revisión de origen con los [cambios en desarrollo](cambios.md).

## 1. Solicitar la compilación

Inicia [Windows build](../.github/workflows/windows-release.yml) en `main` con `version` en formato estable `X.Y.Z`. Los ejemplos de esta guía usan una versión ilustrativa. Sustituye la versión, el identificador y los datos de publicación por los de la ejecución elegida.

```http
POST /repos/Slush-04/ConXml/actions/workflows/windows-release.yml/dispatches

{"ref":"main","inputs":{"version":"0.3.1"}}
```

Espera a que `ConXml build X.Y.Z` termine con `completed/success`. Conserva la versión, el identificador de ejecución (`run_id`) y el commit compilado (`head_sha`). Comprueba la [edición de licencia](licencias-cloud.md#compilación-desde-main-en-github-actions) que declara la ejecución.

| Artefacto de Actions | Contenido y uso |
| --- | --- |
| `ConXml-Build-Manifest` | `ConXml-build-manifest.json` identifica los dos paquetes para la firma local a partir de sus metadatos. |
| `ConXml-Windows-dist` | ZIP en la raíz, instalador en `installer/` y sus dos archivos `.sha256`. Permite probar la instalación y firmar directamente los archivos. |
| `ConXml-update-diagnostics` | Registros de la prueba de actualización, cuando existen. Útiles para investigar una ejecución fallida. |

La compilación configura una retención de 30 días para el manifiesto y la distribución. La publicación necesita que la distribución siga disponible en Actions.

## 2. Obtener las firmas locales

El manifiesto de esquema 1 contiene `repository`, `version`, `run_id`, `head_sha` y `artifacts`. Cada entrada contiene `kind` (`zip` o `installer`), `name`, `size` y `sha256`. La compilación calcula el hash a partir del archivo y lo coteja con su `.sha256`.

- **Desde un administrador compatible con el manifiesto**, obtén el JSON de la ejecución elegida mediante la conexión autenticada a Actions. Comprueba repositorio, versión, ejecución, commit y ambos paquetes antes de firmar los metadatos en el equipo del editor. Esta ruta permite publicar sin descargar localmente los binarios.
- **Desde los paquetes descargados**, extrae `ConXml-Windows-dist` y sigue el [procedimiento manual de firma](firma-actualizaciones.md#firma-manual-con-los-archivos). Usa esta ruta para revisar los archivos locales o trabajar sin soporte de manifiesto.

Ambas rutas producen dos documentos de firma Ed25519. En `signatures_json` se envía el arreglo de documentos como texto. El manifiesto de compilación por sí solo no contiene las firmas. La clave privada permanece en el llavero del editor.

## 3. Publicar la ejecución elegida

Inicia [Windows publish](../.github/workflows/windows-publish.yml) con el identificador de la **compilación**. Las notas se muestran al usuario al descargar e instalar la actualización.

```http
POST /repos/Slush-04/ConXml/actions/workflows/windows-publish.yml/dispatches

{"ref":"main","inputs":{"version":"0.3.1","build_run_id":"123456789","release_title":"ConXml 0.3.1","release_notes":"<mejoras incluidas en esta compilación>","signatures_json":"<arreglo de firmas serializado como texto JSON>"}}
```

El publicador comprueba el nombre del flujo, el título con la versión, el evento `workflow_dispatch`, la rama `main` y el resultado de la ejecución. Descarga `ConXml-Windows-dist`, recalcula los SHA-256 y ejecuta `scripts/sign_updates.py verify` contra los archivos reales.

Crea un borrador de `vX.Y.Z` dirigido al commit compilado. Si ya existe un borrador de la misma versión y commit, actualiza sus firmas. Antes de publicar, compara los hashes del Setup, el ZIP y ambas firmas con los que reporta GitHub. Una discrepancia en esta etapa deja el borrador pendiente de revisión. El flujo rechaza una versión ya publicada y evita marcar como más reciente una versión inferior a la vigente.

## Acceso y compilaciones locales

El token del Administrador usa `Actions: Read and write` y `Contents: Read` en este repositorio. Se guarda en el almacén seguro del sistema. Actions utiliza su propio `GITHUB_TOKEN` con `actions: read` y `contents: write` para publicar.

Los scripts locales permiten preparar `ConXml.app` en macOS y los ejecutables, Setup y ZIP en Windows. Para publicar mediante Actions, elige una ejecución de Windows build en `main`. Consulta [Instalación y actualizaciones](instalador-actualizaciones.md).

# Organización del repositorio

La aplicación, las pruebas, la documentación y la web se versionan juntas. Los datos de cada instalación tienen una [estructura independiente](arquitectura.md#directorios-y-respaldos).

## Carpetas activas

| Ruta | Contenido |
| --- | --- |
| `src/conxml/` | Código y recursos que utiliza la aplicación. |
| `tests/` | Pruebas y muestras sintéticas; se conservan para mantenimiento. |
| `scripts/` | Compilación, versiones, firmas, pruebas de instalación, empaquetado web y mediciones del catálogo y la tabla. |
| `installer/` | Configuración del instalador Windows. |
| `config/` | Configuración pública de distribución; no claves privadas. |
| `data/configuraciones/` | Configuraciones predeterminadas versionadas. |
| `web/` | HTML, CSS, JavaScript y recursos finales de la página. |
| `docs/` | [Guías vigentes](README.md), [cambios en desarrollo](cambios.md) y antecedentes de distribución. |
| `Tasks/` | Plan de lanzamiento, piloto, evidencia fechada y utilidades de comprobación. |
| `REVISION_CODEX_CONCILIACION.md` | [Criterios de conciliación y seguimiento de folios](../REVISION_CODEX_CONCILIACION.md). |
| `.github/workflows/` | Compilación, publicación y alojamiento actual de la web. |

Los datos de trabajo, entornos, `build/`, `dist/` y registros permanecen en disco y
están ignorados por Git. En `data/` solo se admiten las configuraciones JSON
predeterminadas; el expediente fiscal completo queda fuera del control de versiones.

## Archivo externo recuperable

Carpeta hermana del proyecto:

```text
../ConXml-archivo-desarrollo-2026-10-18-001926/
```

Se trasladaron 19 elementos o grupos con 457 archivos, aproximadamente 20.9 MiB.
Cada archivo trasladado se verificó con SHA-256 después del movimiento. El registro
`movimientos.json` conserva rutas originales, destinos, tamaños y hashes.
El README anterior se copió como `README-proyecto-anterior.md` en ese mismo archivo.

Material apartado:

- `videos/`: proyectos editables, audios, capturas y renders de desarrollo.
- `coordination/`, `tools/` y `.ai-work/`: coordinación y resultados de agentes.
- Documentación histórica, ideas, investigaciones e informes anteriores.
- Scripts manuales de comprobación de datos y herramientas de agentes que no usa
  la compilación ni la aplicación.
- PDF generados en `output/` y metadatos del Finder de la raíz.

Los videos finales que sirve la página permanecen en `web/assets/videos/`.
Los recursos activos de la aplicación pertenecen a `src/conxml/ui/assets/`.
La antigua integración MCP de coordinación queda archivada: si se vuelve a
utilizar, hay que restaurarla antes de usar sus rutas anteriores.

Para restaurar un elemento, consulta su registro en `movimientos.json` y devuelve
el destino a la ruta original. Comprueba que no haya archivos nuevos antes de
sobrescribir. El archivo externo no se incluye en un clon de GitHub; conserva una
copia privada si quieres disponer de él en otro equipo.

El traslado original corresponde al 18 de octubre de 2026. Retirar archivos de la revisión actual conserva su historial en Git. El respaldo de la organización anterior del 12 de octubre se identificó como `../ConXml-respaldo-orden-2026-10-12/`.

# Columnas visibles en tablas

## 1. Elegir qué mostrar

En **Facturas XML 4.0**, **Nóminas** o cualquiera de las cinco vistas de **Pagos-PPD**, abre **Columnas visibles**, elige los campos y pulsa **Aplicar**. Deja al menos uno marcado. El cambio se guarda por vista y se aplica al volver a abrirla.

- **Ocultar columnas sin información** está activo por defecto. La consulta considera todas las páginas filtradas. El cero cuenta como dato. Si cambia el filtro, vuelven a mostrarse los campos con datos salvo los ocultos a mano.
- Desactiva esa opción para ver los campos marcados aunque estén vacíos. Si el filtro automático ocultara todos los campos marcados, la tabla conserva la selección manual.
- En facturas, **Impuestos locales** muestra los traslados locales menos las retenciones locales. Sin complemento, la celda queda vacía.
- Ocultar una columna cambia la pantalla. El Excel de Pagos-PPD y Nóminas incluye las columnas definidas para el reporte, en el orden del visor.

## 2. Dónde vive el código

| Archivo | Responsabilidad |
| --- | --- |
| `src/conxml/ui/columnas.py` | Componente reutilizable completo (sin depender de pantallas). |
| `src/conxml/ui/pantalla_admin.py` | Lo instancia para sus 3 modos y 5 vistas de pagos. |

El módulo `columnas.py` coordina la configuración y su aplicación a la tabla.

- `cargar_ocultas(clave, base=None)` y `guardar_ocultas(clave, ocultas, base=None, *, ocultar_vacias=True)` leen y escriben las preferencias en JSON. La lectura tolera archivos dañados.
- `GestorColumnas` asocia una `TablaVisor` con su clave de configuración y su definición de columnas. Sus métodos incluyen `aplicar()`, `abrir_dialogo(parent, al_aplicar)`, `ocultas()` y `actualizar_vacias(vacias)`. Este último recibe las claves vacías de la consulta completa.
- `DialogoColumnas`: `CTkToplevel` modal con checkbox por columna y botones
  Todas / Ninguna / Aplicar / Cancelar.

## 3. Formato de las preferencias

Cada vista guarda un archivo `<carpeta de datos>/configuraciones/columnas_<clave>.json`. El arreglo `ocultas` contiene las claves que el usuario ocultó. La lista calculada para un filtro no se guarda ahí.

```json
{
  "ocultas": ["curp", "puesto"],
  "ocultar_vacias": true
}
```

Claves en uso hoy:

| Clave | Tabla |
| --- | --- |
| `cfdi40` | Tabla de Facturas XML 4.0 |
| `nomina` | Tabla de Nóminas |
| `pagos_conciliacion` | Pagos-PPD, vista "Conciliación" |
| `pagos_facturas_ppd` | Pagos-PPD, vista "Facturas PPD" |
| `pagos_facturas_p` | Pagos-PPD, vista "Facturas P" |
| `pagos_pagos` | Pagos-PPD, vista "Pagos" |
| `pagos_doctos` | Pagos-PPD, vista "Doctos relacionados" |

Sin preferencias guardadas se muestran las columnas con datos. Para mostrar también las vacías, desactiva el filtro automático.

## 4. Cómo replicarlo en una tabla nueva (checklist)

Las pantallas que usan `conxml.ui.tabla_visor.TablaVisor` comparten las siguientes reglas.
El componente toma los colores y las fuentes de `theme.py`. Las filas miden
27 px y los encabezados 30 px. La navegación aparece al superar 150 filas.
Para cambiar estas medidas en toda la aplicación, edita las constantes de
`TablaVisor`. El gestor de columnas es opcional.

El visor centra los encabezados y todas las celdas, incluidos los importes.
Reparte el ancho sobrante entre las columnas visibles, respeta los
anchos ajustados a mano y limita la altura a las filas de la página actual.
Si los datos exceden el espacio disponible, aparecen barras de desplazamiento.
El trackpad permite moverse en ambos ejes a la vez. Con ratón, la rueda
desplaza la tabla verticalmente y Mayús + rueda la desplaza horizontalmente.
El visor agrupa los eventos pendientes y actualiza el encabezado junto con
las celdas. Las pantallas que lo usan heredan estos gestos automáticamente.
Para determinar los anchos iniciales según el texto, usa
`conxml.ui.tablas.ajustar_columnas(tabla)` después de cargar filas para medir
encabezados y contenido.

Inserta los importes como números. `TablaVisor` muestra `1000` como
`$1,000.00` en columnas como `monto`, `subtotal` y `total`. Para otras claves,
usa `tabla.column(clave, monetaria=True)`. Si una columna como `total` cuenta
registros, usa `monetaria=False`. El formato solo cambia la presentación.

1. **Define tus columnas** como lista de tuplas `(clave, encabezado, ancho)`:

   ```python
   _MIS_COLUMNAS = [
       ("uuid", "UUID", 240),
       ("total", "Total", 100),
   ]
   ```

2. **Crea la tabla con `TablaVisor`**. El componente aplica el tema, las alturas,
   la selección, las barras de desplazamiento y la paginación automáticamente.
   Para acciones sobre una sola fila, usa `seleccion_por_filas=True`.

   ```python
   from conxml.ui.tabla_visor import TablaVisor

   self._tabla = TablaVisor(marco, columns=[c[0] for c in _MIS_COLUMNAS])
   for clave, titulo, ancho in _MIS_COLUMNAS:
       self._tabla.heading(clave, text=titulo)
       self._tabla.column(clave, width=ancho)
   self._tabla.grid(row=0, column=0, sticky="nsew")
   ```

3. **Instancia un gestor por tabla** (después de configurar las columnas):

   ```python
   self._gestores: dict[str, GestorColumnas] = {}
   ...
   self._gestor().aplicar()  # aplica preferencias guardadas al arrancar
   ```

   Patrón recomendado (creación perezosa por clave, como en
   `PantallaAdministracion._gestor`):

   ```python
   from conxml.ui.columnas import GestorColumnas
   from conxml.ui.tablas import ajustar_columnas

   def _gestor(self) -> GestorColumnas:
       clave = "mi_tabla"
       gestor = self._gestores.get(clave)
       if gestor is None:
           gestor = GestorColumnas(self._tabla, clave, _MIS_COLUMNAS, "Mi tabla")
           self._gestores[clave] = gestor
       return gestor
   ```

4. **Agrega el botón** en la barra de herramientas de la tabla:

   ```python
   BotonSecundario(barra, "Columnas visibles", self._abrir_columnas).pack(side="right")

   def _abrir_columnas(self) -> None:
       self._gestor().abrir_dialogo(
           self, al_aplicar=lambda: ajustar_columnas(self._tabla)
       )
   ```

5. **Si la tabla cambia de conjunto de columnas en caliente** (p. ej. vistas),
   usa un gestor distinto por conjunto (clave diferente) y al cambiar:
   `_configurar_columnas(nuevas)` → `_gestor().aplicar()` → recargar filas.

6. **Tests**: la capa de persistencia se prueba en `tests/test_columnas.py`;
   agrega un caso si extiendes `columnas.py`.

## 5. Detalles técnicos importantes

- `displaycolumns` acepta una lista de claves visibles o `"#all"`.
  `GestorColumnas.aplicar()` hace fallback a `"#all"` si la lista queda vacía.
- `ajustar_columnas` mide solo las columnas visibles.
- Al cambiar las columnas, `TablaVisor.configure(columns=...)` muestra todas
  las columnas nuevas. Después aplica las preferencias de esa vista.
- `DialogoColumnas` usa `transient` + `grab_set` diferido (`after(60, ...)`)
  para funcionar bien sobre CustomTkinter.

## 6. Rendimiento del desplazamiento

Durante el desplazamiento, `RenderTabla` conserva el texto y los fondos de las
celdas que siguen visibles. Las filas y columnas entrantes se dibujan con
`tksheet`. Al cambiar de página, selección, tamaño o columnas, la hoja vuelve
a pintar la vista completa. Cada página mantiene su propia caché de hasta
2,048 importes formateados.

Para comprobar una actualización de `tksheet`, ejecuta desde la raíz del
proyecto con el entorno de Python activo y una pantalla disponible.

```sh
python -m pytest -q tests/test_tabla_visor.py tests/test_scroll.py
PYTHONPATH=src python scripts/benchmark_tabla.py
```

El ensayo usa datos sintéticos y mide 60 gestos por dirección. Compara las
medianas con la misma área visible y en el mismo equipo. El tiempo del ciclo
de Tk incluye el redibujado. La frecuencia del monitor y la latencia de un
trackpad físico quedan fuera de la medición.

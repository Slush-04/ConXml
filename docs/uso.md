# Uso de ConXml


## Interfaz gráfica

Inicia la aplicación de escritorio:

```bash
conxml-gui
```
*(o también mediante `python -m conxml.ui_main`)*

Desde la interfaz gráfica podrás:

- Seleccionar o crear clientes.
- Cargar carpetas enteras de archivos XML.
- Personalizar qué columnas ver en pantalla y ocultar las que no utilices.
- Consultar el estatus SAT masivo con barra de progreso.
- Generar y abrir directamente los reportes en Excel.
- Abrir una vista previa PDF con doble clic y guardar PDF individuales o lotes ZIP.
- Crear y restaurar respaldos locales desde Ajustes, incluyendo clientes, catálogo,
  XML, preferencias y sesión. Al cerrar se guarda un respaldo automático (últimos 10).
- Continuar con el último cliente, pantalla, filtros y carpetas de trabajo.

La lectura conserva el catálogo por defecto. Consulta
[PDF y respaldos locales](pdf-y-respaldos.md) para las opciones de exportación,
restauración y almacenamiento.

---

## Línea de comandos

El proyecto expone el comando `conxml`:

### Importar comprobantes

```bash
conxml import /ruta/a/carpeta/con/xmls CLIENTE_1
```

### Validar estatus ante el SAT

```bash
# Validar los comprobantes pendientes de un cliente
conxml estatus --cliente CLIENTE_1

# Forzar revalidación de todo el catálogo
conxml estatus --cliente CLIENTE_1 --force
```

### Exportar a Excel

```bash
# Listado general de comprobantes
conxml export listado salida_listado.xlsx --cliente CLIENTE_1 --desde 2026-01-01 --hasta 2026-01-31

# Reporte de conciliación de pagos REP
conxml export pagos salida_pagos.xlsx --cliente CLIENTE_1
```

### Proceso semanal automatizado

```bash
conxml semana
```

---


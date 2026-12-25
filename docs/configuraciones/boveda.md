# Bóveda de XML

Las descargas SAT guardan los XML por fecha de emisión y los incorporan al catálogo.
Si eliges conservar el ZIP, también se guarda una copia del paquete en la ruta configurada.

```text
Nombre_RFC/
└── 2026/
    ├── Emitidas/
    │   └── 1. Enero/
    └── Recibidas/
        └── 2. Febrero/
```

ConXml conserva la lectura de la estructura anterior por clave, dirección, año y mes.
Si falta el RFC usa la clave del cliente. Conserva el archivo oculto .conxml-cliente
para que la aplicación encuentre las carpetas aunque edites el nombre del cliente.

## Elegir los comprobantes

En **Facturas XML 4.0**, **Pagos-PPD** o **Nóminas**, pulsa **Elegir XML en Bóveda**. También puedes entrar desde **Descargas SAT → Bóveda**. Selecciona **Emitidos** o **Recibidos** y el año. En **Meses**, marca uno o varios meses
y pulsa **Aplicar** para ver sus XML juntos. Puedes combinar meses no consecutivos.
Pulsa **Todos** para quitar el filtro de mes. Para trabajar con otra carpeta,
pulsa **Examinar**. Se leen también sus subcarpetas y se mantienen los originales
en su ubicación. Cambia el origen para volver a la Bóveda.

**Cargar selección** procesa la lista completa y activa los comprobantes válidos
en Facturas XML 4.0, Pagos-PPD y Nóminas. Cada carga reemplaza la selección visible.
El catálogo conserva los comprobantes anteriores. Una selección sin XML válidos no sustituye la última selección válida.

Al cargar desde una carpeta externa, ConXml copia a la Bóveda los XML aceptados y mantiene los originales. Revisa los conteos de insertados, ya existentes, vinculados y errores. El RFC del cliente activo debe identificar de forma inequívoca al emisor o al receptor. Si un UUID ya existe con otros RFC, queda pendiente de revisión. Cuando los dos participantes están registrados como clientes, cada uno puede consultar el mismo UUID en su dirección.

Para comparar los archivos del periodo con los metadatos guardados abre [Conciliación SAT](../uso.md#conciliación-sat). El botón **Carpeta e.firma** abre la carpeta **Firmas** del cliente, separada de los XML.

## Buscar pagos fuera del mes de emisión

En **Pagos-PPD → Buscar por → Fecha de pago**, indica el inicio o fin
del periodo. Las vistas, los totales y el Excel consultan los pagos de todo el
catálogo del cliente, incluidos emitidos y recibidos. Al borrar ambas fechas
vuelves a la selección de Bóveda.

Un pago del 30 de noviembre registrado en un REP del 5 de diciembre aparece en
noviembre si el REP ya está en el catálogo. Para incluir XML de una carpeta externa
debes cargarlos primero. Si falta el REP, usa la opción [Añadir REP emitidos después del periodo](../descarga_xml.md#solicitar-el-periodo-y-añadir-rep-posteriores).

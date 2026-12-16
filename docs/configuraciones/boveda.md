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

Selecciona Emitidos o Recibidos y el año. En **Meses**, marca uno o varios meses
y pulsa **Aplicar** para ver sus XML juntos. Puedes combinar meses no consecutivos.
Pulsa **Todos** para quitar el filtro de mes. Para trabajar con otra carpeta,
pulsa **Examinar**. Se leen también sus subcarpetas y se mantienen los originales
en su ubicación. Cambia el origen para volver a la Bóveda.

**Cargar selección** procesa la lista completa y activa los comprobantes válidos
en XML 4.0, Conciliación de pagos y Nómina. Cada carga reemplaza la selección visible.
El catálogo conserva las cargas anteriores salvo que actives la opción de sustituirlo.

## Buscar pagos fuera del mes de emisión

En **Conciliación de pagos → Buscar por → Fecha de pago**, indica el inicio o fin
del periodo. Las vistas, los totales y el Excel consultan los pagos de todo el
catálogo del cliente, incluidos emitidos y recibidos. Al borrar ambas fechas
vuelves a la selección de Bóveda.

Un pago del 30 de noviembre registrado en un REP del 5 de diciembre aparece en
noviembre si el REP ya está en el catálogo. Para incluir XML de una carpeta externa
debes cargarlos primero. Si falta el REP, amplía la descarga SAT hasta su emisión.

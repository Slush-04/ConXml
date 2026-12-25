# ConXml · Preparación comercial

El repositorio es público y la [versión v0.3.0 para Windows x64](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0) ya está publicada. Las fuentes de desarrollo conservan la versión `0.2.32`. Para identificar una candidata usa el commit, la plataforma, la edición y el SHA-256 de cada paquete.

[Cambios posteriores a v0.3.0](../docs/cambios.md) · [Pruebas previas a distribuir](Pruebas-distribucion.md) · [Operaciones](Operaciones.md) · [Evidencia histórica](Evidencia.md) · [Guía del piloto](Piloto.md) · [Integración del administrador](../docs/flujo-administrador.md)

## Próxima candidata

- [ ] Identificar los paquetes que contienen los cambios de `main` y registrar sus datos de compilación y firma.
- [ ] Repetir los [casos de regresión](Pruebas-distribucion.md#regresión-de-los-cambios-en-desarrollo) por plataforma. Anotar los resultados, las omisiones y las incidencias en una ficha nueva.
- [ ] En Windows, comprobar la actualización desde v0.3.0 con un catálogo ficticio y cotejar los archivos, la selección y los totales tras el reinicio. Consultar la [guía del instalador](../docs/instalador-actualizaciones.md).
- [ ] Revisar los pendientes comerciales y técnicos del tablero con los responsables antes de ampliar el piloto.

## Tablero histórico de ocho fases

**Dictamen del 12 de diciembre de 2026 para la candidata comercial 0.2.32 en macOS ARM64.** Se limitó la distribución a ensayos locales con datos ficticios. La compilación probada usa una clave temporal y un dominio de ejemplo. No puede activar licencias de clientes. Los estados y las casillas de este tablero corresponden a ese corte. La [sesión del 19 de diciembre](Pruebas-distribucion.md#evidencia-de-la-sesión-del-19-de-diciembre-de-2026) recoge pruebas posteriores.

P0 bloquea la entrega pública. P1 debe resolverse antes de ampliar el piloto. Una prueba local aprobada no acredita el entorno de producción.

| Fase | Prioridad | Estado | Criterio de aceptación |
|---|---|---|---|
| 1. Licencias | P0 | Local aprobado | GUI, CLI y tareas exigen permiso válido. El perfil y las claves corresponden a la edición autorizada. |
| 2. UpdateManager | P0 | Integración local aprobada | Alta, equipos, renovación, avisos, bloqueo y revocación confirmados entre los tres componentes. |
| 3. Instalación y actualizaciones | P0 | Parcial | Paquetes de destino firmados, verificados e instalados. Actualización y recuperación preservan el catálogo. |
| 4. Datos fiscales | P0 | Parcial | Credenciales fuera de respaldos y registros. Restauración y almacén nativo validados por plataforma. |
| 5. Estabilidad | P1 | Regresión local aprobada | Resultados coherentes en tablas, pagos, PDF, Excel y SAT. Rendimiento aceptado en hardware de destino. |
| 6. Oferta comercial | P0 | Pendiente de decisiones | Vigencia, plazas, renovación, reposición y condiciones documentadas y aprobadas. |
| 7. Distribución | P0 | Pendiente de Windows | Instalación limpia, actualización, desconexión y recuperación en cada sistema ofrecido. |
| 8. Lanzamiento | P0 | Retenido | Piloto concluido, incidencias críticas cerradas, versión y publicación autorizadas. |

## Pendientes registrados en ese corte por fase y responsable

### 1 · Licencias

- [x] Separar fuentes, prueba y comercial. Rechazar compilaciones comerciales sin política válida. Verificar permisos firmados, vigencia, equipo, revisión y respuesta de red.
- [ ] Responsable de distribución · validar URL y claves públicas contra el firmante aprobado. Decidir si el piloto y la venta compartirán servicio. Ambos perfiles usan permisos temporales v1 y la etiqueta de edición por sí sola no distingue derechos de compra.
- [ ] Operación · aprobar la vigencia desconectada de hasta 24 horas. Un cambio remoto se aplica al sincronizar o al vencer el permiso.

### 2 · Administración

- [x] Integrar el cliente administrativo real con Worker/D1 y ConXml usando credenciales de ensayo. Comprobar cupos, renovación idempotente y confirmación de avisos.
- [ ] Operación · definir reposición por equipo perdido y probar reasignación de plaza en un entorno autorizado. Confirmar el historial de operaciones y la restauración de D1. El bloqueo por sí solo no acredita liberación de plaza.

### 3 · Distribución y actualizaciones

- [x] Verificar coincidencia de claves y firmas de ZIP e instalador. Ensayar recuperación en PowerShell y compilar GUI y CLI locales.
- [ ] Distribución · verificar los recursos recuperados del paquete local anterior. Usar una versión inédita y una política aprobada. Confirmar edición y procedencia antes de firmar cada actualización.
- [ ] Distribución · comprobar firma de editor Windows y, si se ofrece macOS, Developer ID y notarización. La firma local de ensayo no acredita identidad del editor. Definir el canal de actualización de cada edición.

### 4 · Datos fiscales

- [x] Ampliar exclusiones de respaldos, conservar el marcador de Bóveda y probar redacción de secretos en registros y excepciones.
- [ ] Operación · verificar permisos nativos y llavero en equipos limpios. Acordar ubicación protegida de respaldos, retención de datos técnicos, restauración y política de privacidad. Los ZIP fiscales no están cifrados.

### 5 · Funcionalidad

- [x] Ejercitar Bóveda, filtros de pago, cálculos, exportaciones, interfaz, SAT simulado y consulta de 50,000 comprobantes.
- [x] Verificar el escalado del logotipo al 100 %, 125 % y 150 %.
- [ ] Calidad · medir un flujo SAT autorizado de extremo a extremo antes de ofrecerlo. No se usó una e.firma real.

### 6 · Modelo comercial

- [x] Mantener duración configurable de 1 a 365 días y 1 a 10 equipos al crear una licencia. Renovación administrativa por días.
- [ ] Dirección · aprobar planes, precios, vigencias, cupos, cancelación y soporte. No se presupone facturación automática, licencia perpetua ni transferencia automática.

### 7 · Instalación

- [x] Revisar compilaciones locales y comprobaciones del instalador. Ejecutar recuperación simulada.
- [ ] Calidad · ejecutar instalador y actualizador nativos de Windows en perfil limpio, probar cambio de versión con datos ficticios y completar el caso exclusivo de Windows. Repetir activación, vencimiento y restauración por plataforma.

### 8 · Lanzamiento

- [x] Preparar guía operativa y registro de casos del piloto.
- [ ] Dirección · aprobar aviso de privacidad, condiciones, responsables y canal de soporte. Autorizar por separado el piloto y, tras revisar resultados, la publicación. No se publicó ni se modificó producción.

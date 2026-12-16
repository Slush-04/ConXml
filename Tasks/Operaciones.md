# Registro de cambios y pruebas reproducibles

## ConXml

- **Política de distribución** · conxml.spec, scripts/trial_distribution.py, distribucion.py y licensing_client.py exigen política para paquetes y validan el contenido de los archivos Python de GUI y CLI. El perfil commercial requiere su propio archivo público. El perfil trial conserva compatibilidad. La ejecución de desarrollo desde fuentes sigue destinada al equipo técnico. El logotipo de la barra lateral se escala por ventana para respetar la densidad y el intérprete Tk de cada sesión.
- **Control de acceso** · la interfaz usa LicenseClient.require y la CLI, tareas semanales y periódicas llaman a require_access. Comparten la validación de permiso firmado. Se cubrieron ambos perfiles en las pruebas de vencimiento, caché y denegación. El monitor directo retirado de la interfaz no participa en las decisiones de licencia.
- **Entrega** · el workflow Windows admite una edición especificada en el repositorio y comprueba la política antes de compilar. El script de instalación exige que el binario informe la edición esperada. El test de PyInstaller ahora limpia solo su caché temporal. La versión de trabajo sigue en 0.2.32. No está etiquetada como versión final.
- **Recursos** · se recuperaron el icono ICNS, el PNG y el video de introducción desde la aplicación local existente en dist/ConXml.app/Contents/Resources/assets porque faltaban en el árbol fuente. Confirmar su identidad antes de firmar una versión pública.
- **Datos** · respaldos conserva el marcador de la Bóveda, excluye formatos de claves y evita copiar referencias ajenas a XML como documentos. Los registros ocultan credenciales tras interpolar argumentos y formatear excepciones. Los respaldos siguen siendo ZIP con datos fiscales. El hash detecta corrupción y no sustituye cifrado.
- **Regresión** · las pruebas de almacenamiento, seguimiento y carpetas externas usan el flujo actual de Bóveda. Se comprueba un complemento de diciembre con pago de noviembre fuera de la selección inicial, incluidas las cinco vistas y Excel.
- **Medición** · rendimiento.py abre una base temporal con 50,000 registros sintéticos y mide cinco consultas de primera página por cliente. No mide tareas de red, renderizado ni tiempos del SAT.

## Administrador y servidor

- **Transporte** · licensing.py valida el esquema de respuesta y limita la duración acumulada de lectura a 20 segundos entre bloques, además del timeout de socket y el límite de tamaño. Se conserva la respuesta simple de confirmación de estado de la API v1.
- **Interfaz** · licensing_ui.py presenta permisos por días y explica la confirmación al sincronizar. No cambia la duración ni el cupo de las licencias existentes.
- **Contrato** · check-python-cloud.js y python-cloud-check.py incluyen el cliente administrativo en el recorrido real de pruebas. Las credenciales y las claves se crean para cada ejecución. El servicio permanece sin cambios de producción.
- **Actualizaciones** · contrato_actualizaciones.py compara claves públicas y comprueba que ConXml verifica los dos formatos de firma generados por UpdateManager con una clave efímera.

## Repetición en macOS

Usar una copia de trabajo con ambos proyectos vecinos, dependencias instaladas y datos de ensayo. Los comandos de Python suponen el entorno de ConXml activo. Usar el entorno del administrador para su propia suite, incluyendo cheroot.

```sh
python -m pytest -q -m 'not integration' tests/test_[a-t]*.py
python -m pytest -q -m 'not integration' tests/test_[u-z]*.py
python Tasks/rendimiento.py
python Tasks/contrato_actualizaciones.py
python scripts/release_version.py --check
node --test ../ConXml-UpdateManager-main/cloud/licensing/test/service.test.js
node ../ConXml-UpdateManager-main/cloud/licensing/scripts/check-python-contract.js src .venv-mac/bin/python
node ../ConXml-UpdateManager-main/cloud/licensing/scripts/check-python-cloud.js src .venv-mac/bin/python
```

Para las pruebas de recuperación usar pwsh en PATH. Para el instalador nativo se necesita Windows. No activar la marca integration de SAT durante la prueba local. Las pruebas de interfaz requieren escritorio disponible.

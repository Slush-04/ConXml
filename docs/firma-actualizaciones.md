# Firma de actualizaciones y recuperación de claves

ConXml exige una firma Ed25519 para el ZIP y el Setup de cada actualización de
producción. La firma vincula repositorio, versión, nombre, tipo, tamaño y SHA-256.
Cambiar el archivo y recalcular los hashes de GitHub no permite instalarlo.
La clave pública se incorpora al programa; no se descarga con la actualización.

La clave privada está en el llavero nativo del equipo del editor, servicio
`ConXml-Update-Signing-v1`, cuenta `release-ed25519`. No está en este repositorio,
en los binarios, en los datos fiscales ni en GitHub Secrets. El script de firma
usa explícitamente el llavero nativo; falla si no está disponible.

Esta firma no tiene costo ni cambia el editor que Windows muestra en el Setup.
No es Authenticode. Un atacante que controle la cuenta del usuario o modifique
el propio verificador local puede eludir controles; la protección parte de una
instalación inicial auténtica y del equipo de firma protegido.

## Preparación y respaldo

La configuración pública está en `src/conxml/update_trust.py`. PyInstaller comprueba que ambos ejecutables incorporen las claves públicas configuradas. La clave que firma actualizaciones es independiente de las claves del [servicio de licencias](licencias-cloud.md) y de la e.firma de los clientes.

Para recuperar la configuración pública desde el mismo llavero, sin rotar claves:

```bash
.venv-mac/bin/python scripts/sign_updates.py keygen
```

Guarda una copia cifrada de la clave fuera del repositorio y conserva su contraseña en tu gestor de contraseñas. El comando solicita dos veces una contraseña de al menos 12 caracteres, sin mostrarla, y rechaza un archivo de destino existente.

```bash
.venv-mac/bin/python scripts/sign_updates.py backup-key "$HOME/ConXml-update-signing-backup.pem"
```

Tras mover la copia a almacenamiento seguro, puedes restaurarla en otro equipo:

```bash
.venv-mac/bin/python scripts/sign_updates.py restore-key /ruta/privada/ConXml-update-signing-backup.pem
```

La restauración exige que la clave coincida con la pública del repositorio y no
sustituye otra clave del llavero. Perder el llavero y la copia impide firmar nuevas
versiones que acepten los clientes actuales. No generes una clave nueva para
resolver un error del llavero.

## Firmar y publicar una versión

El [flujo administrativo](flujo-administrador.md) admite dos formas de preparar las firmas. Un administrador compatible puede usar `ConXml-Build-Manifest` de la ejecución autenticada sin descargar los paquetes en el equipo del editor. El script de este repositorio trabaja directamente con los archivos descargados. En ambos casos **Windows publish** descarga los binarios de la ejecución y verifica las dos firmas antes de publicar.

El manifiesto identifica la ejecución y el commit. Cada firma cubre el esquema, repositorio, versión, tipo, nombre, tamaño, SHA-256 e identificador de clave del paquete. El título y las notas de publicación se envían por separado.

### Firma manual con los archivos

1. Descarga `ConXml-Windows-dist` de la ejecución aprobada y descomprímelo conservando `installer/`. Revisa el ZIP y el Setup del mismo build. En los ejemplos sustituye `0.3.1` por la versión compilada.
2. Comprueba que tengas `ConXml-0.3.1-windows-x64.zip` e `installer/ConXml-Setup-0.3.1-windows-x64.exe` en la carpeta. Desde la raíz del proyecto, firma los archivos en el equipo del editor.

   ```bash
   .venv-mac/bin/python scripts/sign_updates.py sign /ruta/build-aprobado --version 0.3.1
   ```

3. El resultado es `update-signatures.json` en la carpeta del build. Para verificarlo localmente y escribir un archivo `.sig.json` junto a cada paquete sin acceder al llavero, ejecuta lo siguiente.

   ```bash
   .venv-mac/bin/python scripts/sign_updates.py verify /ruta/build-aprobado --version 0.3.1 --signatures-file /ruta/build-aprobado/update-signatures.json
   ```

4. Inicia **Windows publish** con la versión, el identificador de compilación, título, notas y el contenido completo de `update-signatures.json` como `signatures_json`. Si se reconstruyeron los paquetes, vuelve a obtener el manifiesto o los archivos de esa ejecución antes de firmar.

## Comprobación en el cliente y transición

ConXml verifica la firma al consultar la versión y vuelve a verificarla al
descargar y preparar la instalación. Descarga y extracción conservan límites
de tamaño, destinos permitidos y comprobación SHA-256. El helper comprueba los
hashes fijados al preparar los binarios, antes de copiarlos y antes de ejecutarlos;
el Setup también se comprueba después de esperar el cierre de ConXml.

[La publicación v0.3.0](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0) incluye un `.sha256` y un `.sig.json` para cada paquete de Windows x64. El cliente con esta protección exige que la actualización sea posterior a la versión instalada y tenga una firma válida. Las instalaciones
antiguas continúan usando su verificador anterior hasta que reciban la primera
actualización con esta protección; instalar ese primer Setup desde un canal
controlado es la forma de establecer confianza inicial.

La demostración HTTP local conserva sus archivos ficticios sin firma únicamente
al ejecutar desde código fuente. Los ejecutables ignoran esa variable de entorno
y exigen la firma. Las pruebas usan claves efímeras, nunca el llavero del editor.

# Firma gratuita de actualizaciones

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

La clave ya quedó creada en este Mac. `src/conxml/update_trust.py` contiene su
parte pública y debe incluirse en el siguiente build. PyInstaller comprueba que
ambos ejecutables incorporen exactamente las claves públicas configuradas.

Para recuperar la configuración pública desde el mismo llavero, sin rotar claves:

```bash
.venv-mac/bin/python scripts/sign_updates.py keygen
```

Guarda una copia cifrada de la clave fuera del repositorio y conserva su
contraseña en tu gestor de contraseñas. El comando pregunta la contraseña de
forma oculta y no sobrescribe archivos existentes:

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

1. Compila con `windows-release.yml` después de incluir la clave pública y estos
   cambios. Descarga y descomprime **todo** el artefacto `ConXml-Windows-dist` en
   una carpeta local, preservando `installer/`. Prueba el Setup antes de firmar.
2. En este Mac, firma los dos archivos exactos que revisaste. Por ejemplo:

   ```bash
   .venv-mac/bin/python scripts/sign_updates.py sign /ruta/build-aprobado --version 0.3.0
   ```

   La carpeta debe contener `ConXml-0.3.0-windows-x64.zip` y
   `installer/ConXml-Setup-0.3.0-windows-x64.exe`. Se genera
   `update-signatures.json`, que contiene solamente firmas y metadatos públicos.
3. En GitHub Actions ejecuta `Windows publish` con la versión, el `build_run_id`,
   el título, las notas y el contenido completo de `update-signatures.json` en
   `signatures_json`. Puedes copiar ese JSON; no contiene la clave privada.
4. El workflow descarga el build elegido, verifica ambas firmas con la clave
   pública y compara los bytes de los artefactos antes de publicar. Sube un
   archivo `.sig.json` junto a cada ZIP y Setup y verifica también su digest.
   Si el build cambió o falta una firma, la publicación falla.

Para verificar localmente y generar esos mismos sidecars, sin acceder al llavero:

```bash
.venv-mac/bin/python scripts/sign_updates.py verify /ruta/build-aprobado --version 0.3.0 --signatures-file /ruta/build-aprobado/update-signatures.json
```

El árbol local de `ConXml-UpdateManager` ya descarga ambos artefactos, los firma
con la clave existente del llavero y envía `signatures_json`. Hay que integrar
ambos repositorios antes de publicar. La clave privada permanece en el llavero;
GitHub Actions solo recibe los documentos públicos de firma.

## Comprobación en el cliente y transición

ConXml verifica la firma al consultar la versión y vuelve a verificarla al
descargar y preparar la instalación. Descarga y extracción conservan límites
de tamaño, destinos permitidos y comprobación SHA-256. El helper comprueba los
hashes fijados al preparar los binarios, antes de copiarlos y antes de ejecutarlos;
el Setup también se comprueba después de esperar el cierre de ConXml.

Las versiones publicadas anteriormente no tienen estas firmas. Los clientes
nuevos las rechazan y exigen una versión posterior firmada. Las instalaciones
antiguas continúan usando su verificador anterior hasta que reciban la primera
actualización con esta protección; instalar ese primer Setup desde un canal
controlado es la forma de establecer confianza inicial.

La demostración HTTP local conserva sus archivos ficticios sin firma únicamente
al ejecutar desde código fuente. Los ejecutables ignoran esa variable de entorno
y exigen la firma. Las pruebas usan claves efímeras, nunca el llavero del editor.

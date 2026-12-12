# Producto privado y distribución pública

## Decisión actual

El 18 de octubre de 2026 se decidió mantener la aplicación privada por ahora y
decidir más adelante qué código liberar. No se ha elegido todavía una licencia
abierta ni se ha fijado el precio de una suscripción. Los $100 mensuales se
consideran una propuesta en pesos mexicanos, no un precio publicado.

La limpieza local prepara el repositorio de desarrollo. Todavía no cambia la
visibilidad de GitHub, no publica cambios y no modifica condiciones comerciales.

## Propiedad y opciones de cobro

Es posible vender software abierto, pero una licencia abierta también permite
modificarlo y redistribuirlo bajo sus condiciones. Separar código y ejecutable
no impide que terceros compilen una aplicación equivalente. La marca y el logo
pueden tratarse por separado del código.
[Explicación de Open Source Initiative](https://opensource.org/faq).

Para la etapa actual, la opción coherente con la decisión es distribuir ConXml
como aplicación privada. Antes de cobrar hay que definir qué recibe el usuario:
licencia, actualizaciones, soporte, límites de equipos y comportamiento al terminar
la suscripción. Las bibliotecas incluidas conservan sus propias licencias.

Una donación sería voluntaria y no daría acceso obligatorio al producto. Si después
se elige una suscripción de $100 MXN, ese pago financia el servicio contratado;
las aportaciones adicionales pueden apoyar el proyecto. No hay todavía enlaces
de cobro o donación configurados y no se muestran importes nuevos en la aplicación
ni en la web. El apartado de aportaciones requiere elegir proveedor y enlace de
pago del titular antes de activarlo.

Si más adelante se quiere compartir código, se puede separar un núcleo de lectura
y procesamiento CFDI en otro paquete y repositorio, con licencia explícita. La
interfaz, identidad visual, activación y distribución de ConXml pueden permanecer
privadas. Esa separación deberá realizarse realmente antes de ofrecerla.

## Alojamiento recomendado

La página existente de `web/` es estática. Recomiendo Cloudflare Pages para
publicarla desde el repositorio privado o con el ZIP público generado por
`scripts/package_web.py`. Puede empezar con un subdominio `pages.dev`; un dominio
propio es opcional y su registro tiene costo. La integración admite repositorios
privados y no publica el código Python del repositorio.
[Integración Git](https://developers.cloudflare.com/pages/configuration/git-integration/)
y [límites de Pages](https://developers.cloudflare.com/pages/platform/limits/).

GitHub Pages sigue configurado en este proyecto, pero no conviene asumir que
continuará igual al privatizarlo: GitHub Free despublica los sitios de esos
repositorios al pasar a privados. Además, GitHub Pages restringe sitios orientados
principalmente a comercio o SaaS.
[Cambio de visibilidad](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)
y [restricciones de Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits).

Los instaladores se alojan aparte de los archivos HTML. Cloudflare Pages limita
cada recurso a 25 MiB; no debe usarse para el ejecutable de ConXml. Hay dos opciones:

- Un repositorio público de distribución, por ejemplo `ConXml-Releases`, que
  contenga únicamente documentación de descarga, instaladores y firmas. Las
  Releases públicas permiten descargar sin exponer el código de la aplicación.
- Cloudflare R2 para los binarios y firmas, con un dominio de descargas. Tiene
  franquicia gratuita de almacenamiento y solicitudes y no cobra transferencia
  de salida; al superar sus límites puede haber cargos. El dominio `r2.dev` es
  para desarrollo; en producción se configura un dominio propio o un Worker.

[Límites de Pages](https://developers.cloudflare.com/pages/platform/limits/),
[precios de R2](https://developers.cloudflare.com/r2/pricing/)
y [acceso público en R2](https://developers.cloudflare.com/r2/buckets/public-buckets/).

El primer camino requiere menos cambios al actualizador actual. El segundo evita
depender de Releases públicas y necesita implementar un manifiesto de distribución
y los orígenes permitidos en el cliente. No se ha creado ninguno de esos destinos.

## Orden de la migración

1. Conservar el repositorio de código y revisar la limpieza preparada.
2. Elegir y preparar el destino público de instaladores y firmas.
3. Adaptar el publicador y el actualizador al nuevo destino. Mantener una ventana
   de transición en el canal actual para los clientes ya instalados.
4. Compilar, probar y firmar una versión que incorpore la clave pública y el nuevo
   canal. Los binarios locales anteriores no se convierten en firmados por cambiar
   el código fuente.
5. Publicar la web y colocar en `web/config.js` los enlaces HTTPS de los paquetes
   realmente verificados. Ahora esos enlaces están vacíos.
6. Comprobar descargas y actualizaciones sin iniciar sesión en GitHub; después,
   cambiar el repositorio de código a privado.

El actualizador y las firmas actuales identifican `Slush-04/ConXml`. Un repositorio
privado no sirve sus Releases a clientes anónimos. No se debe incluir un token
personal de GitHub en el ejecutable o en JavaScript para compensarlo.
[Autenticación de la API de Releases](https://docs.github.com/en/rest/releases/releases#get-the-latest-release).

El cambio de visibilidad no retira copias ya descargadas ni hace privados los
forks públicos existentes. No se ha reescrito ni eliminado el historial.
[Consecuencias de privatizar](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility).

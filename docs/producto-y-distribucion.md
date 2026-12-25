# Producto y distribución de ConXml

## Estado de la distribución

El repositorio [Slush-04/ConXml](https://github.com/Slush-04/ConXml) es público.
El actualizador consulta las [publicaciones de GitHub](https://github.com/Slush-04/ConXml/releases/latest)
de ese repositorio. Para una instalación nueva de Windows x64, descarga el
Setup de la publicación vigente. ConXml prefiere el ZIP cuando actualiza una
instalación existente.

| Referencia | Qué representa |
| --- | --- |
| [v0.3.0](https://github.com/Slush-04/ConXml/releases/tag/v0.3.0) | Publicación de Windows x64 con el Setup, el ZIP y los archivos `.sha256` y `.sig.json` de cada paquete. |
| `0.2.32` | Versión declarada en las fuentes. Al compilar en Actions se escribe la versión solicitada en la copia temporal del proyecto. |
| [Cambios de la rama principal](cambios.md) | Trabajo que puede ser posterior al instalador disponible. Para distribuirlo hay que compilar, firmar y publicar la revisión elegida. |

El [Administrador](flujo-administrador.md) permite iniciar la compilación y
la publicación por separado. La [edición del binario](licencias-cloud.md)
determina el requisito de activación. La visibilidad del repositorio y la
disponibilidad de las descargas se gestionan por separado de las licencias.

## Antecedentes y opciones comerciales

El 18 de octubre de 2026 se registró la intención de mantener la aplicación
privada y evaluar después qué código liberar. Esa decisión de producto sigue
documentada como antecedente. El repositorio de desarrollo continúa público.
La propuesta de **$100 MXN mensuales** quedó sin precio definitivo ni condiciones
de suscripción. La edición comercial usa el mismo protocolo de permisos temporales
que la de prueba.

Antes de ofrecer una suscripción, queda por definir su alcance, soporte,
actualizaciones, límites de equipos y comportamiento al terminar el periodo.
Las aportaciones voluntarias se contemplaron por separado. Para habilitarlas
se necesita un proveedor y un enlace del titular.

También se consideró publicar el núcleo de lectura y procesamiento de CFDI en un
paquete con licencia explícita y mantener por separado la interfaz, la identidad
visual, la activación y la distribución. Como referencia se conserva la
[guía de Open Source Initiative](https://opensource.org/faq).

## Sitio y descargas

El sitio de `web/` es estático. El proyecto tiene configurado GitHub Pages y
`scripts/package_web.py` permite preparar un ZIP del sitio. Al anunciar una
versión, revisa en [web/config.js](../web/config.js) la URL, versión, nombre
y tamaño de cada paquete. Cada plataforma tiene sus propios datos de descarga.
Comprueba el enlace de cada instalador publicado sin iniciar sesión.

## Opciones si se privatiza el código

El sitio se podría alojar en Cloudflare Pages. Antes de trasladarlo conviene
comprobar la [integración Git](https://developers.cloudflare.com/pages/configuration/git-integration/),
los [límites de Cloudflare Pages](https://developers.cloudflare.com/pages/platform/limits/),
las [condiciones de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)
y los [efectos de cambiar la visibilidad](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility).

Para conservar las descargas públicas se contemplaron dos opciones independientes
del alojamiento de la web.

- **Otro repositorio público de distribución** con publicaciones de GitHub para
  los paquetes, sus hashes y las firmas. Requiere cambiar el repositorio de
  publicación, consulta y verificación.
- **Cloudflare R2** con un dominio de descarga. Requiere definir cómo consultar
  la versión vigente y cómo validar en el cliente los orígenes, los paquetes y
  sus firmas. Revisa el [acceso público en R2](https://developers.cloudflare.com/r2/buckets/public-buckets/)
  y los [precios de R2](https://developers.cloudflare.com/r2/pricing/).

## Orden de una posible migración

1. Preparar un destino accesible para los paquetes, sus hashes y las firmas.
2. Adaptar el publicador y el cliente. Las [firmas actuales](firma-actualizaciones.md)
   incluyen `Slush-04/ConXml` y el actualizador valida las direcciones de descarga.
3. Compilar, probar, firmar y publicar en el canal actual una versión de transición
   que permita a las instalaciones existentes encontrar el canal nuevo.
4. Probar una actualización desde esa versión, la descarga directa del Setup y
   los enlaces de la web sin credenciales de GitHub. Mantener disponible el
   canal anterior durante la transición.
5. Evaluar el cambio de visibilidad del repositorio de código cuando se haya
   comprobado la transición. Una publicación privada requiere
   [autenticación en la API de GitHub](https://docs.github.com/en/rest/releases/releases#get-the-latest-release).
   Mantén los tokens personales fuera del ejecutable y de JavaScript.

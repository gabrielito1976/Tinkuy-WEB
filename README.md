# Tinkuy Web v1.0 - Gabriel Dellavitta 2026

Herramienta local para Windows que captura paginas web, con funciones similares a Magnet Web Page Saver.

## Uso rapido
1. Descomprimir la carpeta y hacer doble clic en `ejecutar.bat`.
2. La primera vez crea `.venv` e instala Playwright y Chromium (requiere internet). Exige **Python 3.9+ de 64 bits**; si no lo encuentra ofrece instalarlo con winget.
3. Menu:
   - **1. Iniciar sesion manualmente**: abre Chromium visible con un perfil dedicado (`perfil_chromium`). **No graba red ni pantalla** y la herramienta no ve ni guarda credenciales. Cierre la ventana al terminar.
   - **2. Captura asistida**: Chromium visible (con el perfil); usted navega hasta la pagina y presiona ENTER en la consola; se captura la pagina actual. Desde que abre se graba red (HAR) y pantalla: **no escriba contrasenas en esta fase** (use antes la opcion 1).
   - **3. Adquirir**: pide URL (o ruta de un .txt con una URL por linea, o varias pegadas), expediente, operador, cargo, lugar y si se usa la sesion del perfil. Captura cada URL por separado con Chromium sin ventana.
   - **4. Abrir carpeta de evidencias**.

Linea de comandos (opcional): `.venv\Scripts\python collector.py adquirir --url https://sitio --expediente X --operador Y --cargo Z --lugar W --sesion no --no-interactivo`
Tambien `--lista urls.txt`, `--scrolls N`, `--espera-scroll MS`, `--salida CARPETA`, `--formato-informe pdf|html|ambos`, `--formato-acta ...`, `--config otra.json`. Los datos pasados o ingresados al adquirir **prevalecen** sobre `config.json`.

## Sanitizacion de datos de sesion
- Menu 4 o `collector.py limpiar` (`--confirmar` para uso no interactivo, `--sin-sobrescribir` para omitir la sobrescritura previa).
- `--limpiar-perfil` en `adquirir`/`asistida` (o `"limpiar_perfil_al_terminar": true` en config.json) elimina el perfil al terminar la adquisicion y el acta lo deja asentado. En modo interactivo, si se uso sesion, se pregunta.
- Protecciones: rechaza borrar si Chromium esta usando el perfil, si la ruta es raiz/usuario/carpeta de la herramienta, o si la carpeta no parece un perfil de Chromium.
- Alcance y limites: solo el perfil dedicado de Tinkuy Web. El borrado es de mejor esfuerzo (sobrescribe con ceros y elimina); en SSD o con journaling no se garantiza la ausencia de restos: para garantia use BitLocker o borrado seguro del volumen. El `har_completo_RESERVADO.har` de cada adquisicion puede contener cookies y tokens: es evidencia (esta en el manifiesto) y NO se modifica; resguardelo.

## Que se guarda (por URL)
`captura_pantalla_completa.png`, `pagina.pdf`, `dom_renderizado.html`, `texto_visible.txt`, `grabacion_sesion.webm`, `har_completo_RESERVADO.har` (no exhibir), `har_sanitizado.har`, `recursos/` (imagenes, videos reensamblados, manifiestos de streaming + `recursos.json`), `datos_estructurados/` (JSON de la pagina e imagenes originales), `datos_tecnicos.json` (DNS, TLS, pasos), `registro_acciones.txt`, `visor_publicacion.html`.
En la raiz: `informe` y `acta` (HTML y/o PDF), `manifest.json`, `SHA256SUMS.txt`, `entorno.json`, `control_reloj.json`, `datos_adquisicion.json`, `registro_acciones.txt` y `registro_cierre.txt`. Con varias URLs hay una subcarpeta `url_NNN_host/` por cada una.

## Integridad (orden de cierre)
1. Se hashea cada archivo; se genera el informe. 2. Se **congela** `registro_acciones.txt`. 3. Se genera `manifest.json` (SHA-256 de todo salvo acta, SHA256SUMS y registro_cierre, que dependen del hash del manifiesto). 4. El **hash del manifiesto** se informa en el acta. 5. `SHA256SUMS.txt` cubre el paquete completo (verificable con `sha256sum -c` o PowerShell `Get-FileHash`).

## Reloj
Prueba `ntp_servidores` con 2 s de espera cada uno; si UDP 123 esta bloqueado usa la cabecera HTTP `Date` de una respuesta HTTPS (precision +/- 1 s, aclarada). Se informa **hora del servidor menos hora del equipo**.

## Videos
Se reensamblan las respuestas parciales (206/200) por URL. **Completo** = cubre de 0 a total-1. **Incompleto**: el archivo principal contiene solo el prefijo contiguo desde el byte 0 (nunca se rellenan huecos) y cada fragmento recibido se guarda aparte (`_partes/`) con su hash. HLS/DASH: se guarda el manifiesto, los segmentos no se unen. Los videos `blob:` (MSE) no son recuperables desde la red.

## Datos estructurados
Busca JSON en `<script>` (ld+json, `__NEXT_DATA__`, `window.X = {...}`) y en respuestas JSON de red. **Solo acepta** los que contienen la URL de la pagina (o su canonical/og:url) o su identificador, y toma las imagenes unicamente del nodo que la identifica, excluyendo claves tipo `related/recommended/similar`. Lo descartado queda listado con el motivo. Es un criterio heuristico: revise el indice en sitios nuevos.

## Personalizacion
`config.json` (organismo, dependencia, titulo, expediente, operador, cargo, lugar, logo, colores, fuente, introduccion, aclaraciones, pie, formatos, scrolls, esperas, topes, `har_sanitizado_cuerpos`). Si organismo y dependencia estan vacios no se escribe nada en el encabezado. Plantillas libres en `templates/` (`informe.html.j2`, `acta.html.j2`, `visor.html.j2`). El pie "Tinkuy WEB v1.0 - Gabriel Dellavitta 2026" va en cada hoja de los PDF (con "Pagina X de Y") y al final de los HTML.

### HAR sanitizado
Redacta cookies, cabeceras de autenticacion, parametros sensibles de URL y datos enviados por formularios. Por defecto (`"har_sanitizado_cuerpos": "omitir"`) **omite los cuerpos de respuesta** y deja su SHA-256, porque filtrar secretos dentro de HTML/JS por patrones no es confiable. `"filtrar"` conserva cuerpos de texto con redaccion heuristica (puede no cubrir todo formato de secreto).

## Limites eticos y tecnicos
No elude controles de acceso, captchas ni restricciones; no maneja ni almacena credenciales (el perfil de Chromium guarda sus cookies como cualquier navegador: protejalo). Service Workers se bloquean para registrar todo el trafico. No se modifica el User-Agent (en modo sin ventana Chromium se identifica como HeadlessChrome; algunos sitios lo rechazan: `user_agent` en config lo permite, pero queda documentado). Scroll: solo la ventana principal (no contenedores internos con scroll propio). Capturas de mas de ~16000 px de alto pueden quedar limitadas por Chromium.

## Pruebas (carpeta `pruebas/`)
`python pruebas/ejecutar_pruebas.py [grupo]` contra un servidor simulado en 127.0.0.1 (grupos: basicas, medios, estructurados, errores, perfil, asistida, plantillas, unidad). Requiere ffmpeg para generar videos de prueba. Ver el detalle de lo probado y lo no probado en el mensaje de entrega.

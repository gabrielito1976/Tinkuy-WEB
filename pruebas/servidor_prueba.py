# -*- coding: utf-8 -*-
"""
Servidor de pruebas de Tinkuy Web (solo 127.0.0.1). Simula:
  /lazy            carga diferida (IntersectionObserver + loading=lazy)
  /video           video WebM servido en fragmentos HTTP 206 (se reproduce completo)
  /video-parcial   video grande con preload=metadata (solo llegan fragmentos parciales)
  /pub/abc123      JSON embebido (ld+json, __NEXT_DATA__, asignacion JS) y JSON de red,
                   con contenido RELACIONADO de otra publicacion que no debe aceptarse
  /sin-imagenes    pagina de solo texto
  /form            cookies, Authorization, formulario con contrasena y token en la URL
  /set-cookie, /echo-cookie   para probar el perfil persistente
  /estatus/403     respuesta 403
Tambien un servidor NTP falso por UDP.
"""
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHUNK = 64 * 1024
SOLICITADAS = []  # rutas pedidas, para verificar la carga diferida


def png(r, g, b, w=160, h=100):
    fila = b"\x00" + bytes([r, g, b]) * w
    raw = fila * h

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def generar_videos():
    d = os.path.join(tempfile.gettempdir(), "tinkuy_pruebas_media")
    os.makedirs(d, exist_ok=True)
    corto, largo = os.path.join(d, "corto.webm"), os.path.join(d, "largo.webm")
    if not os.path.exists(corto):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15",
                        "-t", "3", "-c:v", "libvpx", "-b:v", "500k", "-f", "webm", corto], check=True)
    if not os.path.exists(largo):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25",
                        "-t", "30", "-c:v", "libvpx", "-b:v", "1500k", "-f", "webm", largo], check=True)
    return corto, largo


VIDEO_CORTO, VIDEO_LARGO = None, None


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _enviar(self, codigo, cuerpo, tipo="text/html; charset=utf-8", extra=None):
        if isinstance(cuerpo, str):
            cuerpo = cuerpo.encode("utf-8")
        try:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _media(self, ruta, chunk=CHUNK):
        total = os.path.getsize(ruta)
        rng = self.headers.get("Range")
        if not rng:
            with open(ruta, "rb") as f:
                return self._enviar(200, f.read(), "video/webm", {"Accept-Ranges": "bytes"})
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        a = int(m.group(1)) if m.group(1) else max(0, total - int(m.group(2)))
        b = int(m.group(2)) if (m.group(1) and m.group(2)) else total - 1
        b = min(b, a + chunk - 1, total - 1)  # el servidor entrega en fragmentos
        with open(ruta, "rb") as f:
            f.seek(a)
            datos = f.read(b - a + 1)
        self._enviar(206, datos, "video/webm", {"Accept-Ranges": "bytes",
                                                 "Content-Range": "bytes %d-%d/%d" % (a, b, total)})

    def do_GET(self):
        p = self.path.split("?")[0]
        SOLICITADAS.append(self.path)
        host = self.headers.get("Host", "127.0.0.1")
        base = "http://" + host
        if p == "/":
            return self._enviar(200, "<h1>Inicio</h1><p>Sitio de prueba Tinkuy</p>")
        if p == "/lazy":
            secciones = "".join(
                '<section style="height:520px;border-bottom:1px solid #ccc"><h2>Seccion %d</h2>'
                '<img class="d" data-src="/img/lazy_%d.png" width="160" height="100" alt="lazy %d">'
                '<img loading="lazy" src="/img/nativo_%d.png" width="160" height="100" alt="nativo %d"></section>' % (i, i, i, i, i)
                for i in range(1, 9))
            js = ("<script>const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){"
                  "e.target.src=e.target.dataset.src;io.unobserve(e.target)}}));"
                  "document.querySelectorAll('img.d').forEach(i=>io.observe(i));</script>")
            return self._enviar(200, "<html><head><title>Pagina con carga diferida</title></head><body>%s%s</body></html>" % (secciones, js))
        if p.startswith("/img/"):
            n = sum(ord(c) for c in p) % 200
            return self._enviar(200, png(n, 120, 255 - n), "image/png")
        if p == "/video":
            return self._enviar(200, '<html><head><title>Pagina con video</title></head><body><h1>Video</h1>'
                                '<video id="v" src="/media/corto.webm" autoplay muted playsinline width="320"></video></body></html>')
        if p == "/video-parcial":
            return self._enviar(200, '<html><head><title>Video parcial</title></head><body><h1>Video largo</h1>'
                                '<video src="/media/largo.webm" preload="metadata" muted width="320"></video></body></html>')
        if p == "/media/corto.webm":
            return self._media(VIDEO_CORTO, 6 * 1024)
        if p == "/media/largo.webm":
            return self._media(VIDEO_LARGO)
        if p == "/pub/abc123":
            ld = json.dumps({"@context": "https://schema.org", "@type": "Product", "name": "Publicacion ABC",
                             "url": base + "/pub/abc123",
                             "image": ["/img/orig_abc123_1.png", base + "/img/orig_abc123_2.png"]})
            ld_org = json.dumps({"@context": "https://schema.org", "@type": "Organization", "url": base + "/",
                                 "logo": "/img/logo_sitio.png"})
            nxt = json.dumps({"props": {"pub": {"slug": "abc123", "photos": [{"url": "/img/orig_abc123_3.png"}]},
                                        "related": [{"slug": "zzz999", "photos": [{"url": "/img/orig_zzz999_1.png"}]}]}})
            estado = json.dumps({"pub": {"slug": "abc123", "image": "/img/orig_abc123_5.png"}})
            html = ("<html><head><title>Publicacion abc123</title>"
                    '<link rel="canonical" href="%s/pub/abc123">'
                    '<script type="application/ld+json">%s</script>'
                    '<script type="application/ld+json">%s</script>'
                    '<script id="__NEXT_DATA__" type="application/json">%s</script>'
                    "<script>window.__STATE__ = %s;</script></head><body>"
                    "<h1>Publicacion abc123</h1><img src=\"/img/thumb_abc123_1.png\" width=\"80\" height=\"50\">"
                    "<div id=rel>Relacionadas: <img src=\"/img/thumb_zzz999_1.png\" width=\"80\" height=\"50\"></div>"
                    "<script>fetch('/api/pub/abc123').then(r=>r.json());fetch('/api/related').then(r=>r.json());</script>"
                    "</body></html>") % (base, ld, ld_org, nxt, estado)
            return self._enviar(200, html)
        if p == "/api/pub/abc123":
            return self._enviar(200, json.dumps({"id": "abc123", "images": ["/img/orig_abc123_4.png"],
                                                 "related": [{"id": "zzz999", "images": ["/img/orig_zzz999_2.png"]}]}),
                                "application/json")
        if p == "/api/related":
            return self._enviar(200, json.dumps({"items": [{"id": "zzz999", "images": ["/img/orig_zzz999_3.png"]}]}),
                                "application/json")
        if p == "/sin-imagenes":
            return self._enviar(200, "<html><head><title>Solo texto</title></head><body><h1>Sin imagenes</h1><p>Parrafo de prueba con acentos: camion, nino, accion.</p></body></html>")
        if p == "/form":
            html = ("<html><head><title>Formulario</title></head><body><h1>Form</h1>"
                    "<form onsubmit='return false'><input name=usuario value=bob><input type=password name=password value=SECRETPASS>"
                    "<input type=hidden name=csrf_token value=SECRETCSRF></form>"
                    "<script>fetch('/api/login',{method:'POST',headers:{'Authorization':'Bearer SECRETTOKEN999',"
                    "'Content-Type':'application/x-www-form-urlencoded'},body:'username=bob&password=SECRETPASS'}).then(r=>r.json());"
                    "fetch('/api/data?token=SECRETQUERY555&x=1');</script></body></html>")
            return self._enviar(200, html, extra={"Set-Cookie": "sessionid=SECRETCOOKIE123; Path=/"})
        if p == "/api/data":
            return self._enviar(200, json.dumps({"ok": True}), "application/json")
        if p == "/set-cookie":
            return self._enviar(200, "<h1>cookie puesta</h1>", extra={"Set-Cookie": "persistente=VALOR_PERSISTENTE; Path=/; Max-Age=86400"})
        if p == "/echo-cookie":
            return self._enviar(200, "<html><head><title>Eco</title></head><body><p id=c>COOKIE:%s</p></body></html>" % self.headers.get("Cookie", "(ninguna)"))
        if p == "/estatus/403":
            return self._enviar(403, "<html><head><title>Prohibido</title></head><body><h1>403 Acceso restringido</h1></body></html>")
        return self._enviar(404, "<h1>404</h1>")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        if self.path.startswith("/api/login"):
            return self._enviar(200, json.dumps({"ok": True, "access_token": "SECRETACCESS777"}), "application/json")
        return self._enviar(404, "{}", "application/json")


def iniciar_servidor(puerto=0):
    global VIDEO_CORTO, VIDEO_LARGO
    if VIDEO_CORTO is None:
        VIDEO_CORTO, VIDEO_LARGO = generar_videos()
    srv = ThreadingHTTPServer(("127.0.0.1", puerto), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def iniciar_ntp_falso(desfase=2.5, puerto=0):
    """Servidor NTP por UDP que responde con la hora local + desfase segundos."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", puerto))
    NTP = 2208988800

    def run():
        while True:
            try:
                _, a = s.recvfrom(512)
            except OSError:
                return
            t = time.time() + desfase + NTP
            ent, frac = int(t), int((t - int(t)) * 2 ** 32)
            pkt = struct.pack("!B B B b 11I", (0 << 6) | (4 << 3) | 4, 2, 6, -20, 0, 0, 0, 0, 0, 0, 0, ent, frac, ent, frac)
            s.sendto(pkt, a)
    threading.Thread(target=run, daemon=True).start()
    return s, s.getsockname()[1]


if __name__ == "__main__":
    srv, port = iniciar_servidor(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    print("Servidor de prueba en http://127.0.0.1:%d" % port)
    while True:
        time.sleep(1)

# -*- coding: utf-8 -*-
"""
Tinkuy Web v1.0 - Gabriel Dellavitta 2026.

Requiere Python 3.9+ de 64 bits. Playwright y Jinja2 se importan solo cuando
se necesitan (para que --verificar-python funcione con la libreria estandar).
"""
from __future__ import annotations

import argparse
import base64
import copy
import datetime as dt
import email.utils
import getpass
import hashlib
import html
import json
import os
import platform
import re
import shutil
import socket
import ssl
import struct
import sys
import threading
import time
import traceback
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.0"
NOMBRE = "Tinkuy Web"
PIE_DEFECTO = "Tinkuy WEB v1.0 - Gabriel Dellavitta 2026"
BASE_DIR = Path(__file__).resolve().parent
MB = 1024 * 1024

# ---------------------------------------------------------------------------
# 1. UTILIDADES Y CONFIGURACION
# ---------------------------------------------------------------------------

CONFIG_DEFECTO = {
    "organismo": "",
    "dependencia": "",
    "titulo_informe": "Informe de adquisicion de contenido web",
    "expediente": "",
    "descripcion": "",
    "solicitante": "",
    "etiqueta_expediente": "",
    "marco_acta": "",
    "rotulo_solicitante": "",
    "titulo_acta": "",
    "texto_apertura_acta": "",
    "texto_cierre_acta": "",
    "firmantes_acta": [],
    "operador": "",
    "cargo_operador": "",
    "lugar": "",
    "logo": "",
    "colores": {
        "primario": "#1f3a5f",
        "secundario": "#5b6b7d",
        "fondo": "#ffffff",
        "texto": "#1b1b1b",
        "acento": "#a93226",
    },
    "fuente": "Segoe UI, Arial, sans-serif",
    "texto_introduccion": (
        "El presente informe documenta la adquisicion de contenido web realizada con la "
        "herramienta Tinkuy Web. Cada archivo obtenido se identifica con su huella SHA-256 "
        "y se enumera en el manifiesto de la adquisicion."
    ),
    "aclaraciones": [],
    "pie_pagina": PIE_DEFECTO,
    "formato_informe": "ambos",
    "formato_acta": "ambos",
    "scrolls": 25,
    "espera_scroll_ms": 900,
    "espera_inicial_ms": 2500,
    "espera_final_ms": 1500,
    "timeout_navegacion_ms": 60000,
    "tope_recursos": 500,
    "tope_mb_por_recurso": 200,
    "tope_mb_total": 1000,
    "min_bytes_imagen": 0,
    "tope_imagenes_estructuradas": 200,
    "viewport": {"ancho": 1366, "alto": 768},
    "carpeta_salida": "evidencias",
    "carpeta_perfil": "perfil_chromium",
    "ntp_servidores": [
        "time.windows.com",
        "time.google.com",
        "time.cloudflare.com",
        "pool.ntp.org",
    ],
    "ntp_timeout_s": 2,
    "http_date_urls": [
        "https://www.google.com",
        "https://www.cloudflare.com",
        "https://www.microsoft.com",
    ],
    "ip_publica_urls": ["https://api.ipify.org", "https://ifconfig.me/ip"],
    "har_redactar_headers": [
        "cookie", "set-cookie", "authorization", "proxy-authorization",
        "x-csrf-token", "x-xsrf-token", "x-api-key", "x-auth-token", "x-access-token",
    ],
    "limpiar_perfil_al_terminar": False,
    "har_redactar_parametros": [
        "token", "key", "secret", "password", "passwd", "pwd", "sig", "signature",
        "auth", "session", "sid", "csrf", "xsrf", "jwt", "otp", "nonce",
    ],
}


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def iso_utc(t=None):
    t = t or utc_now()
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def iso_local(t=None):
    t = t or utc_now()
    loc = t.astimezone()
    off = loc.strftime("%z") or "+0000"
    off = off[:3] + ":" + off[3:]
    return "%s (UTC%s, %s)" % (loc.strftime("%Y-%m-%d %H:%M:%S"), off, loc.tzname() or "")


def sha256_bytes(datos):
    return hashlib.sha256(datos).hexdigest()


def sha256_archivo(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def slug(texto, largo=40):
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"[^A-Za-z0-9._-]+", "_", texto).strip("._-")
    return (texto[:largo] or "x")


def fmt_bytes(n):
    try:
        n = float(n)
    except Exception:
        return str(n)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024.0


def desc_error(e, largo=300):
    """'Tipo: primera linea del mensaje' (acotado): formato unico para logs y registros de pasos."""
    txt = (str(e).strip().splitlines() or [""])[0][:largo]
    return "%s: %s" % (type(e).__name__, txt) if txt else type(e).__name__


def ruta_cfg(cfg, clave):
    """Carpeta configurada: absoluta tal cual; relativa, junto a collector.py."""
    p = Path(cfg[clave])
    return p if p.is_absolute() else BASE_DIR / p


def escribir_json(ruta, obj, indent=2):
    Path(ruta).write_text(json.dumps(obj, ensure_ascii=False, indent=indent), encoding="utf-8")


def es_si(texto):
    return str(texto).strip().lower().startswith(("s", "y"))


def carpeta_de(carpeta, res):
    """Carpeta donde quedaron los archivos de una URL (la raiz si la adquisicion tiene una sola)."""
    return carpeta / res["carpeta_rel"] if res["carpeta_rel"] else carpeta


class ErrorConfig(Exception):
    """config.json ilegible: se aborta antes que generar documentos con datos equivocados."""


def _fusionar(base, extra):
    for k, v in extra.items():
        if str(k).startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _fusionar(base[k], v)
        else:
            base[k] = v


OBSOLETAS = {
    "materia": "ya no existe: el acta es neutra (ver etiqueta_expediente, marco_acta, firmantes_acta...)",
    "caratula": "ahora se llama 'descripcion'", "requirente": "ahora se llama 'solicitante'",
    "rotulo_requirente": "ahora se llama 'rotulo_solicitante'",
    "grabar_video": "la grabacion de la sesion es siempre obligatoria",
    "user_agent": "no se modifica el User-Agent (queda documentado el real)",
    "har_sanitizado_cuerpos": "el HAR sanitizado siempre omite los cuerpos de respuesta",
}


def cargar_config(ruta=None):
    """Devuelve (config, advertencias). config.json se fusiona sobre los valores por defecto.
    Un config.json ilegible aborta (ErrorConfig); claves obsoletas o desconocidas se advierten."""
    ruta = Path(ruta) if ruta else BASE_DIR / "config.json"
    cfg = copy.deepcopy(CONFIG_DEFECTO)
    adv = []
    if ruta.exists():
        try:
            usuario = json.loads(ruta.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            raise ErrorConfig("No se pudo leer %s: %s. Corrijalo (JSON valido, UTF-8)." % (ruta, e))
        for k in usuario:
            if str(k).startswith("_"):
                continue
            if k in OBSOLETAS:
                adv.append("config.json: la clave '%s' se ignora: %s." % (k, OBSOLETAS[k]))
            elif k not in CONFIG_DEFECTO:
                adv.append("config.json: clave desconocida '%s' (error de tipeo?); se ignora." % k)
        _fusionar(cfg, {k: v for k, v in usuario.items() if k in CONFIG_DEFECTO or str(k).startswith("_")})
    else:
        adv.append("No existe %s; se usan valores por defecto." % ruta)
    for k in ("formato_informe", "formato_acta"):
        if str(cfg.get(k, "")).lower() not in ("pdf", "html", "ambos"):
            adv.append("%s invalido (%r); se usa 'ambos'." % (k, cfg.get(k)))
            cfg[k] = "ambos"
        else:
            cfg[k] = str(cfg[k]).lower()
    return cfg, adv


def con_limite(func, segundos, *args):
    """Ejecuta func en un hilo y lanza TimeoutError si excede 'segundos'."""
    res = {}

    def _t():
        try:
            res["ok"] = func(*args)
        except BaseException as e:  # noqa
            res["err"] = e

    th = threading.Thread(target=_t, daemon=True)
    th.start()
    th.join(segundos)
    if th.is_alive():
        raise TimeoutError("tiempo de espera agotado (%s s)" % segundos)
    if "err" in res:
        raise res["err"]
    return res.get("ok")


# ---------------------------------------------------------------------------
# Registro cronologico: se vuelca a disco en CADA linea (flush + fsync)
# ---------------------------------------------------------------------------

class Registro:
    """Registro cronologico. Cada linea se vuelca a disco (flush + fsync). Si el disco falla no se
    oculta: se avisa una vez por pantalla y se cuenta en 'fallos' para informarlo al final."""

    def __init__(self, ruta):
        self.archivos = {}
        self.fallos = 0
        self.adjuntar(ruta)

    def adjuntar(self, ruta):
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self.archivos[str(ruta)] = open(ruta, "a", encoding="utf-8", newline="\n")

    def desadjuntar(self, ruta):
        f = self.archivos.pop(str(ruta), None)
        if f:
            try:
                f.close()
            except OSError:
                self.fallos += 1

    def _escribir(self, nivel, msg):
        linea = "%s [%s] %s" % (iso_utc(), nivel, msg)
        for ruta, f in list(self.archivos.items()):
            try:
                f.write(linea + "\n")
                f.flush()
                os.fsync(f.fileno())
            except OSError as e:
                self.fallos += 1
                if self.fallos == 1:
                    print("ADVERTENCIA: no se puede escribir en %s (%s). El registro puede estar incompleto." % (ruta, e),
                          file=sys.stderr)
        try:
            print(linea)
        except UnicodeError:
            print(linea.encode("ascii", "replace").decode("ascii"))

    def info(self, msg):
        self._escribir("INFO", msg)

    def aviso(self, msg):
        self._escribir("AVISO", msg)

    def error(self, msg):
        self._escribir("ERROR", msg)

    def cerrar(self):
        for r in list(self.archivos):
            self.desadjuntar(r)


# ---------------------------------------------------------------------------
# 2. CONTROL DE RELOJ Y ENTORNO
# ---------------------------------------------------------------------------

def _host_puerto(servidor, defecto=123):
    if servidor.count(":") == 1:
        h, p = servidor.rsplit(":", 1)
        if p.isdigit():
            return h, int(p)
    return servidor, defecto


def consulta_ntp(servidor, timeout=2.0):
    """Consulta NTP (UDP). Devuelve dict con offset (servidor - equipo) y retardo."""
    host, puerto = _host_puerto(servidor)
    NTP_EPOCH = 2208988800
    info = con_limite(lambda: socket.getaddrinfo(host, puerto, 0, socket.SOCK_DGRAM)[0], timeout)
    af, _, _, _, sa = info
    s = socket.socket(af, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        pkt = b"\x1b" + 47 * b"\x00"
        t0 = time.time()
        s.sendto(pkt, sa)
        datos, _ = s.recvfrom(512)
        t3 = time.time()
    finally:
        s.close()
    if len(datos) < 48:
        raise ValueError("respuesta NTP incompleta")
    modo = datos[0] & 0x7
    estrato = datos[1]
    if modo != 4 or estrato == 0:
        raise ValueError("respuesta NTP no valida (modo=%d, estrato=%d)" % (modo, estrato))
    u = struct.unpack("!12I", datos[:48])
    t1 = u[8] - NTP_EPOCH + u[9] / 2 ** 32
    t2 = u[10] - NTP_EPOCH + u[11] / 2 ** 32
    offset = ((t1 - t0) + (t2 - t3)) / 2.0
    retardo = (t3 - t0) - (t2 - t1)
    return {"offset": offset, "retardo": retardo, "estrato": estrato,
            "hora_servidor_epoch": t2, "hora_equipo_epoch": (t0 + t3) / 2.0}


def fecha_http(url, timeout=6.0):
    """Hora del servidor segun la cabecera HTTP Date (resolucion de 1 s)."""
    ultimo = None
    for metodo in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=metodo,
                                         headers={"User-Agent": "%s/%s" % (NOMBRE, VERSION)})
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=timeout) as r:
                t3 = time.time()
                fecha = r.headers.get("Date")
            if not fecha:
                raise ValueError("la respuesta no incluye cabecera Date")
            srv = email.utils.parsedate_to_datetime(fecha).timestamp()
            # La cabecera trunca a segundos: la hora real esta en [Date, Date+1)
            srv_estimado = srv + 0.5
            medio = (t0 + t3) / 2.0
            return {"offset": srv_estimado - medio, "retardo": t3 - t0, "fecha_cabecera": fecha,
                    "hora_servidor_epoch": srv_estimado, "hora_equipo_epoch": medio}
        except Exception as e:
            ultimo = e
    raise ultimo


def _probar_reloj(res, log, metodo, servidor, consulta, decimales, precision):
    """Una medicion: registra el intento (OK o FALLO) y, si anduvo, completa 'res'. Devuelve True si anduvo."""
    try:
        r = consulta()
    except Exception as e:
        res["intentos"].append({"servidor": servidor, "metodo": metodo, "resultado": "FALLO", "detalle": desc_error(e)})
        log.aviso("%s %s no respondio: %s" % (metodo, servidor, desc_error(e)))
        return False
    epoch = lambda k: iso_utc(dt.datetime.fromtimestamp(r[k], dt.timezone.utc))  # noqa: E731
    res.update({"metodo": metodo, "servidor": servidor, "diferencia_segundos": round(r["offset"], decimales),
                "precision": precision(r), "retardo_ms": round(r["retardo"] * 1000, 1),
                "hora_servidor_utc": epoch("hora_servidor_epoch"), "hora_equipo_utc": epoch("hora_equipo_epoch")})
    res.update({k: r[k] for k in ("estrato", "fecha_cabecera") if k in r})
    res["intentos"].append({"servidor": servidor, "metodo": metodo, "resultado": "OK"})
    log.info("Control de reloj OK por %s con %s: diferencia (servidor - equipo) = %+.*f s" %
             (metodo, servidor, decimales, r["offset"]))
    return True


def control_reloj(cfg, log):
    """Prueba servidores NTP; si UDP 123 esta bloqueado, usa la cabecera HTTP Date."""
    res = {"metodo": "NO_DISPONIBLE", "servidor": "", "diferencia_segundos": None,
           "precision": "", "intentos": [], "hora_equipo_utc": iso_utc(),
           "convencion": "diferencia = hora del servidor menos hora del equipo"}
    to = float(cfg["ntp_timeout_s"])
    log.info("Control de reloj: probando servidores NTP (espera %s s cada uno)" % to)
    for srv in cfg["ntp_servidores"]:
        if _probar_reloj(res, log, "NTP", srv, lambda srv=srv: consulta_ntp(srv, to), 3,
                         lambda r: "aprox. +/- %.3f s (retardo de red %.3f s)" % (r["retardo"] / 2.0, r["retardo"])):
            break
    if res["metodo"] == "NO_DISPONIBLE":
        log.info("NTP no disponible (UDP 123 posiblemente bloqueado); se usa cabecera HTTP Date")
        for url in cfg["http_date_urls"]:
            if _probar_reloj(res, log, "HTTP_DATE", url, lambda url=url: fecha_http(url), 1,
                             lambda r: "+/- 1 s (la cabecera HTTP Date tiene resolucion de 1 segundo)"):
                break
    d = res["diferencia_segundos"]
    if d is None:
        res["interpretacion"] = ("No se pudo verificar el reloj del equipo (sin acceso a NTP ni a servidores HTTPS). "
                                 "La hora informada es la del equipo y no fue contrastada.")
        log.error("Control de reloj: no se pudo contrastar la hora del equipo")
    else:
        if abs(d) < 1.0 and res["metodo"] == "HTTP_DATE":
            est = "dentro del margen de precision del metodo"
        elif d > 0:
            est = "el equipo esta ATRASADO %.3f s respecto del servidor" % d
        elif d < 0:
            est = "el equipo esta ADELANTADO %.3f s respecto del servidor" % abs(d)
        else:
            est = "sin diferencia apreciable"
        res["interpretacion"] = "Diferencia (hora del servidor menos hora del equipo) = %+.3f s: %s." % (d, est)
    return res


def obtener_ip_publica(cfg, log):
    for url in cfg.get("ip_publica_urls", []):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "%s/%s" % (NOMBRE, VERSION)})
            with urllib.request.urlopen(req, timeout=6) as r:
                txt = r.read(200).decode("ascii", "ignore").strip()
            if re.fullmatch(r"[0-9a-fA-F:.]{3,45}", txt):
                log.info("IP publica obtenida desde %s: %s" % (url, txt))
                return {"ip": txt, "fuente": url}
        except Exception as e:
            log.aviso("IP publica: %s fallo (%s: %s)" % (url, type(e).__name__, e))
    log.error("IP publica: no se pudo obtener")
    return {"ip": "no disponible", "fuente": ""}


def _version_paquete(nombre):
    try:
        from importlib.metadata import version
        return version(nombre)
    except Exception as e:
        return "no disponible (%s)" % type(e).__name__


def nombre_sistema():
    try:
        if os.name == "nt":
            build = sys.getwindowsversion().build
            base = "Windows 11" if build >= 22000 else "Windows %s" % platform.release()
            return "%s (%s)" % (base, platform.platform())
    except Exception:
        pass
    return platform.platform()


def recopilar_entorno(ip_publica, ua="", version_chromium=""):
    return {
        "herramienta": "%s v%s" % (NOMBRE, VERSION),
        "playwright": _version_paquete("playwright"),
        "jinja2": _version_paquete("jinja2"),
        "python": "%s (%d bits)" % (platform.python_version(), struct.calcsize("P") * 8),
        "sistema_operativo": nombre_sistema(),
        "equipo": socket.gethostname(),
        "usuario_sistema": _usuario(),
        "chromium": version_chromium,
        "user_agent": ua,
        "ip_publica": ip_publica.get("ip", ""),
        "ip_publica_fuente": ip_publica.get("fuente", ""),
        "zona_horaria_equipo": time.tzname[0] if time.tzname else "",
    }


def _usuario():
    try:
        return getpass.getuser()
    except Exception:
        return ""


def resolver_dns(host):
    t0 = time.time()
    try:
        info = con_limite(lambda: socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP), 8)
        ips = []
        for _, _, _, _, sa in info:
            if sa[0] not in ips:
                ips.append(sa[0])
        return {"host": host, "direcciones": ips, "ms": round((time.time() - t0) * 1000, 1), "error": ""}
    except Exception as e:
        return {"host": host, "direcciones": [], "ms": round((time.time() - t0) * 1000, 1),
                "error": "%s: %s" % (type(e).__name__, e)}


def _nombre_dn(tuplas):
    partes = []
    for rdn in tuplas or ():
        for k, v in rdn:
            partes.append("%s=%s" % (k, v))
    return ", ".join(partes)


def _fecha_cert(txt):
    try:
        return iso_utc(dt.datetime.fromtimestamp(ssl.cert_time_to_seconds(txt), dt.timezone.utc))
    except Exception:
        return str(txt)


def _handshake_tls(host, puerto, timeout, verificar):
    """Devuelve (der, cert_verificado_o_None, protocolo, cifrado). Con verificar=False no valida la cadena."""
    ctx = ssl.create_default_context()
    if not verificar:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, puerto), timeout=timeout) as s:
        with ctx.wrap_socket(s, server_hostname=host) as ss:
            return ss.getpeercert(True), (ss.getpeercert() if verificar else None), ss.version(), (ss.cipher() or [""])[0]


def _decodificar_cert(der):
    """Campos de un certificado NO verificado (la API publica solo los da si se verifico)."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as tf:
        tf.write(ssl.DER_cert_to_PEM_cert(der))
    try:
        return ssl._ssl._test_decode_cert(tf.name)  # API interna de CPython; si falta, se informa y se sigue
    finally:
        os.unlink(tf.name)


def info_tls(host, puerto=443, timeout=8):
    """Sujeto, emisor, vigencia y huella SHA-256 del certificado del servidor."""
    res = {"host": host, "puerto": puerto, "verificado": False, "error": ""}
    der = cert = None
    try:
        der, cert, res["protocolo"], res["cifrado"] = _handshake_tls(host, puerto, timeout, True)
        res["verificado"] = True
    except ssl.SSLCertVerificationError as e:
        res["error"] = "Certificado NO verificado por el sistema: %s" % e
        try:
            der, _, res["protocolo"], res["cifrado"] = _handshake_tls(host, puerto, timeout, False)
            cert = _decodificar_cert(der)
        except Exception as e2:
            res["error"] += " | no se pudo obtener o decodificar: %s" % desc_error(e2)
    except Exception as e:
        res["error"] = desc_error(e)
        return res
    if der is not None:
        h = hashlib.sha256(der).hexdigest().upper()
        res["huella_sha256"] = ":".join(h[i:i + 2] for i in range(0, len(h), 2))
    if cert:
        res.update({"sujeto": _nombre_dn(cert.get("subject")), "emisor": _nombre_dn(cert.get("issuer")),
                    "vigencia_desde": _fecha_cert(cert.get("notBefore", "")),
                    "vigencia_hasta": _fecha_cert(cert.get("notAfter", "")),
                    "san": [v for _, v in cert.get("subjectAltName", ())],
                    "numero_serie": cert.get("serialNumber", "")})
    return res


# ---------------------------------------------------------------------------
# 3. CAPTURA DE RED: imagenes, videos (fragmentos) y JSON
# ---------------------------------------------------------------------------

EXT_POR_TIPO = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "image/avif": ".avif", "image/svg+xml": ".svg", "image/bmp": ".bmp",
    "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico",
    "video/mp4": ".mp4", "video/webm": ".webm", "video/ogg": ".ogv", "video/quicktime": ".mov",
    "video/x-matroska": ".mkv", "video/mp2t": ".ts", "video/x-m4v": ".m4v",
    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/ogg": ".ogg", "audio/webm": ".weba",
    "audio/wav": ".wav",
}
EXT_IMG = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".bmp", ".svg"}
RE_RANGO = re.compile(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", re.I)


def _nombre_recurso(n, url, tipo_mime, defecto_ext=".bin"):
    ruta = urllib.parse.urlparse(url).path
    base = Path(urllib.parse.unquote(ruta)).stem or "recurso"
    ext = EXT_POR_TIPO.get(tipo_mime) or Path(ruta).suffix.lower()
    if not ext or len(ext) > 6:
        ext = defecto_ext
    return "%04d_%s%s" % (n, slug(base, 40), ext), ext


def _fusionar_rangos(rangos):
    res = []
    for a, b in sorted(rangos):
        if res and a <= res[-1][1] + 1:
            res[-1][1] = max(res[-1][1], b)
        else:
            res.append([a, b])
    return res


def reensamblar_media(partes, tope_bytes):
    """
    Reensambla respuestas parciales (HTTP 206) y completas (200) de un mismo recurso.
    NO inventa bytes: si faltan tramos, el archivo principal contiene solo el prefijo
    contiguo desde el byte 0 y los fragmentos se conservan por separado.
    """
    rangos, total = [], None
    for p in partes:
        if p["total"]:
            total = max(total or 0, p["total"])
    ultimo = max(p["fin"] for p in partes)
    largo = total if (total and total <= tope_bytes) else ultimo + 1
    buf = bytearray(largo)
    for p in partes:
        if p["fin"] + 1 > largo:
            continue
        buf[p["ini"]:p["fin"] + 1] = p["datos"]
        rangos.append((p["ini"], p["fin"]))
    fus = _fusionar_rangos(rangos)
    completo = bool(total) and fus == [[0, total - 1]]
    faltantes = []
    if total:
        pos = 0
        for a, b in fus:
            if a > pos:
                faltantes.append([pos, a - 1])
            pos = b + 1
        if pos < total:
            faltantes.append([pos, total - 1])
    prefijo = b""
    if fus and fus[0][0] == 0:
        prefijo = bytes(buf[:fus[0][1] + 1])
    return {"completo": completo, "datos": bytes(buf) if completo else prefijo,
            "total": total, "rangos_recibidos": fus, "rangos_faltantes": faltantes}


class CapturaRed:
    """Acumula en memoria las respuestas de interes (imagenes, media, JSON); se escriben al finalizar."""

    def __init__(self, cfg, log):
        self.cfg, self.log = cfg, log
        self.tope_rec = int(float(cfg["tope_mb_por_recurso"]) * MB)
        self.tope_total = int(float(cfg["tope_mb_total"]) * MB)
        self.posible_credencial = False
        self.advertido_tope = False
        self.reiniciar()

    def reiniciar(self):
        self.imgs, self.media, self.json_resp, self.omitidos = [], {}, [], []
        self.total_bytes = 0

    # -- eventos ----------------------------------------------------------
    def on_request(self, req):
        if self.posible_credencial or req.method not in ("POST", "PUT", "PATCH"):
            return
        try:
            enviado = req.post_data or ""
        except UnicodeDecodeError:
            return  # cuerpo binario: no es un formulario con contrasena
        if re.search(r"(pass(word|wd)?|pwd|contrase)", enviado, re.I):
            self.posible_credencial = True
            self.log.aviso("ADVERTENCIA: se detecto un envio de formulario con campo de contrasena (%s). "
                           "Tinkuy Web no lee ni guarda su valor, pero el HAR COMPLETO podria contenerlo: "
                           "se trata como RESERVADO." % req.url.split("?")[0])

    def on_response(self, resp):
        try:
            self._procesar(resp)
        except Exception as e:  # un recurso con problemas no debe frenar la captura: se registra
            self.log.aviso("Respuesta no procesada (%s): %s" % (str(resp.url)[:120], desc_error(e)))

    # -- clasificacion y lectura -------------------------------------------
    @staticmethod
    def _tipo(rtype, ctype):
        if rtype == "image" or ctype.startswith("image/"):
            return "imagen"
        if ctype.startswith(("video/", "audio/")) or rtype == "media":
            return "media"
        return "json" if "json" in ctype else None

    def _omitir(self, url, motivo):
        self.omitidos.append((url, motivo))
        self.log.aviso("Recurso omitido (%s): %s" % (motivo, url[:150]))

    def _leer_cuerpo(self, resp, tipo, h):
        """Cuerpo de la respuesta respetando los topes; None si se omite o no esta disponible."""
        url, cl = resp.url, h.get("content-length", "")
        if cl.isdigit() and int(cl) > self.tope_rec and resp.status != 206:
            return self._omitir(url, "excede tope por recurso (%s bytes)" % cl)
        if self.total_bytes >= self.tope_total:
            if not self.advertido_tope:
                self.advertido_tope = True
                self.log.aviso("Se alcanzo el tope total de recursos (%s MB); no se guardan mas." % self.cfg["tope_mb_total"])
            self.omitidos.append((url, "tope total alcanzado"))
            return None
        try:
            cuerpo = resp.body()
        except Exception as e:
            self.log.aviso("Cuerpo no disponible (%s): %s" % (url[:120], desc_error(e, 100)))
            if tipo == "media":
                self.media.setdefault(url, {"ctype": h.get("content-type", ""), "partes": [], "errores": 0})["errores"] += 1
            return None
        self.total_bytes += len(cuerpo)
        return cuerpo

    def _procesar(self, resp):
        url, status = resp.url, resp.status
        if url.startswith(("data:", "blob:")) or 300 <= status < 400 or status == 204:
            return
        h = {k.lower(): v for k, v in resp.headers.items()}
        ctype = h.get("content-type", "").split(";")[0].strip().lower()
        tipo = self._tipo(resp.request.resource_type, ctype)
        if not tipo:
            return
        cuerpo = self._leer_cuerpo(resp, tipo, h)
        if cuerpo is None:
            return
        meta = {"url": url, "status": status, "content_type": ctype, "hora_utc": iso_utc()}
        if tipo == "imagen":
            self._guardar_imagen(meta, cuerpo)
        elif tipo == "media":
            self._guardar_media(meta, cuerpo, h)
        elif len(cuerpo) <= 8 * MB:
            self.json_resp.append(dict(meta, datos=cuerpo))

    def _guardar_imagen(self, meta, cuerpo):
        if len(cuerpo) < int(self.cfg["min_bytes_imagen"]):
            return
        if len(self.imgs) + len(self.media) >= int(self.cfg["tope_recursos"]):
            return self._omitir(meta["url"], "tope de cantidad de recursos")
        huella = sha256_bytes(cuerpo)
        if not any(i["url"] == meta["url"] and i["sha256"] == huella for i in self.imgs):
            self.imgs.append(dict(meta, datos=cuerpo, sha256=huella))

    def _guardar_media(self, meta, cuerpo, h):
        m = self.media.setdefault(meta["url"], {"ctype": meta["content_type"], "partes": [], "errores": 0})
        cl = h.get("content-length", "")
        cr = RE_RANGO.search(h.get("content-range", ""))
        if meta["status"] == 206 and cr:
            ini, fin = int(cr.group(1)), int(cr.group(2))
            total = int(cr.group(3)) if cr.group(3).isdigit() else None
            if len(cuerpo) != fin - ini + 1:
                self.log.aviso("Fragmento con largo distinto al declarado en Content-Range (%s)" % meta["url"][:100])
                fin = ini + len(cuerpo) - 1
        else:
            ini, fin = 0, len(cuerpo) - 1
            total = int(cl) if cl.isdigit() else len(cuerpo)
        if cuerpo:
            m["partes"].append({"ini": ini, "fin": fin, "total": total, "datos": cuerpo,
                                "status": meta["status"], "hora_utc": meta["hora_utc"]})

    # -- escritura a disco ------------------------------------------------
    def guardar_recursos(self, carpeta):
        """Escribe imagenes y videos (reensamblados) y devuelve sus metadatos."""
        carpeta = Path(carpeta)
        imagenes = self._escribir_imagenes(carpeta)
        videos = self._escribir_videos(carpeta, len(imagenes))
        out = {"imagenes": imagenes, "videos": videos, "omitidos": list(self.omitidos)}
        (carpeta / "recursos").mkdir(exist_ok=True)
        escribir_json(carpeta / "recursos" / "recursos.json", out)
        return out

    def _escribir_imagenes(self, carpeta):
        out = []
        d = carpeta / "recursos" / "imagenes"
        for n, i in enumerate(self.imgs, 1):
            d.mkdir(parents=True, exist_ok=True)
            nombre, _ = _nombre_recurso(n, i["url"], i["content_type"], ".img")
            (d / nombre).write_bytes(i["datos"])
            out.append({"archivo": "recursos/imagenes/" + nombre, "url": i["url"], "status": i["status"],
                        "content_type": i["content_type"], "bytes": len(i["datos"]), "sha256": i["sha256"],
                        "hora_utc": i["hora_utc"]})
        return out

    def _escribir_videos(self, carpeta, n0):
        out = []
        d = carpeta / "recursos" / "videos"
        for n, (url, m) in enumerate(self.media.items(), n0 + 1):
            if not m["partes"]:
                out.append({"archivo": "", "url": url, "estado": "INCOMPLETO", "completo": False, "bytes": 0,
                            "sha256": "", "content_type": m["ctype"], "rangos_recibidos": [], "rangos_faltantes": [],
                            "total_declarado": None, "fragmentos": [],
                            "observacion": "No se pudo leer ningun fragmento (errores: %d)" % m["errores"]})
                continue
            d.mkdir(parents=True, exist_ok=True)
            r = reensamblar_media(m["partes"], self.tope_rec)
            nombre, ext = _nombre_recurso(n, url, m["ctype"], ".bin")
            if not r["completo"]:
                nombre = nombre[:-len(ext)] + "_INCOMPLETO" + ext
            archivo, frag, obs = "", [], []
            if r["datos"]:
                (d / nombre).write_bytes(r["datos"])
                archivo = "recursos/videos/" + nombre
            if not r["completo"]:
                frag = self._guardar_fragmentos(d / (nombre + "_partes"), m["partes"])
                obs.append("Faltan tramos del recurso: el archivo principal contiene solo el prefijo contiguo "
                           "recibido (si existe); los fragmentos recibidos se conservan en la carpeta _partes.")
                if not r["total"]:
                    obs.append("El servidor no informo el tamano total.")
            out.append({"archivo": archivo, "url": url, "content_type": m["ctype"], "completo": r["completo"],
                        "estado": "COMPLETO" if r["completo"] else "INCOMPLETO", "bytes": len(r["datos"]),
                        "sha256": sha256_bytes(r["datos"]) if r["datos"] else "", "total_declarado": r["total"],
                        "rangos_recibidos": r["rangos_recibidos"], "rangos_faltantes": r["rangos_faltantes"],
                        "n_respuestas": len(m["partes"]), "observacion": " ".join(obs), "fragmentos": frag})
        return out

    @staticmethod
    def _guardar_fragmentos(dp, partes):
        dp.mkdir(exist_ok=True)
        frag = []
        for k, p in enumerate(sorted(partes, key=lambda x: x["ini"])):
            fn = "parte_%03d_%d-%d.bin" % (k, p["ini"], p["fin"])
            (dp / fn).write_bytes(p["datos"])
            frag.append({"archivo": "recursos/videos/%s/%s" % (dp.name, fn), "ini": p["ini"], "fin": p["fin"],
                         "sha256": sha256_bytes(p["datos"])})
        return frag


# ---------------------------------------------------------------------------
# 4a. HAR SANITIZADO
# ---------------------------------------------------------------------------

REDACTADO = "[REDACTADO]"


def _coincide(nombre, patrones):
    n = str(nombre).lower()
    for p in patrones:
        p = p.lower()
        if len(p) <= 3:
            if re.search(r"(^|[^a-z0-9])%s($|[^a-z0-9])" % re.escape(p), n):
                return True
        elif p in n:
            return True
    return False


def _redactar_url(url, pats):
    try:
        u = urllib.parse.urlsplit(url)
        if not u.query:
            return url
        pares = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
        nuevos = [(k, REDACTADO if _coincide(k, pats) else v) for k, v in pares]
        return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path,
                                        "&".join("%s=%s" % (k, v) for k, v in nuevos), u.fragment))
    except Exception:
        return url


def sanitizar_har(origen, destino, cfg, log):
    """Genera una copia del HAR con cookies, tokens y datos de formularios redactados."""
    pats_h = list(cfg["har_redactar_headers"])
    pats_p = list(cfg["har_redactar_parametros"])
    har = json.loads(Path(origen).read_text(encoding="utf-8"))
    st = {"entradas": 0, "cabeceras": 0, "cookies": 0, "parametros_url": 0, "post": 0,
          "cuerpos_omitidos": 0}

    def cab(lista):
        for h in lista or []:
            if h["name"].lower() in pats_h or _coincide(h["name"], ["token", "secret", "api-key", "auth"]):
                if h.get("value") != REDACTADO:
                    h["value"] = REDACTADO
                    st["cabeceras"] += 1

    for e in har.get("log", {}).get("entries", []):
        st["entradas"] += 1
        rq, rs = e.get("request", {}), e.get("response", {})
        cab(rq.get("headers")); cab(rs.get("headers"))
        for c in (rq.get("cookies") or []) + (rs.get("cookies") or []):
            c["value"] = REDACTADO
            st["cookies"] += 1
        if rq.get("url"):
            nuevo = _redactar_url(rq["url"], pats_p)
            if nuevo != rq["url"]:
                st["parametros_url"] += 1
            rq["url"] = nuevo
        for q in rq.get("queryString") or []:
            if _coincide(q.get("name", ""), pats_p):
                q["value"] = REDACTADO
        if rs.get("redirectURL"):
            rs["redirectURL"] = _redactar_url(rs["redirectURL"], pats_p)
        if "postData" in rq:
            pdt = rq["postData"]
            st["post"] += 1
            if "text" in pdt:
                pdt["text"] = "%s (datos enviados omitidos; %d caracteres)" % (REDACTADO, len(pdt["text"]))
            for p in pdt.get("params") or []:
                p["value"] = REDACTADO
        cont = rs.get("content") or {}
        if "text" in cont:
            try:
                crudo = base64.b64decode(cont["text"]) if cont.get("encoding") == "base64" else cont["text"].encode("utf-8")
            except ValueError:
                crudo = b""
            cont.pop("text", None)
            cont.pop("encoding", None)
            cont["comment"] = ("Cuerpo omitido en la version sanitizada (%d bytes). SHA-256 del cuerpo original: %s. "
                               "El contenido de la pagina esta en el DOM, los recursos y los datos estructurados."
                               % (len(crudo), sha256_bytes(crudo)))
            st["cuerpos_omitidos"] += 1
    har.setdefault("log", {})["comment"] = (
        "Version SANITIZADA generada por %s v%s: cookies, tokens, parametros sensibles y datos de "
        "formularios redactados. El HAR completo es RESERVADO." % (NOMBRE, VERSION))
    escribir_json(destino, har, indent=1)
    log.info("HAR sanitizado: %s" % json.dumps(st))
    return st


# ---------------------------------------------------------------------------
# 4b. DATOS ESTRUCTURADOS (JSON embebido y respuestas de red)
# ---------------------------------------------------------------------------

JS_EXTRAER_SCRIPTS = """() => {
  const out = [];
  document.querySelectorAll('script').forEach((s, i) => {
    const t = (s.type || '').toLowerCase();
    const txt = s.textContent || '';
    if (t === 'application/ld+json' || t === 'application/json' || t === 'application/vnd.api+json'
        || s.id === '__NEXT_DATA__' || s.id === '__NUXT_DATA__') {
      out.push({indice: i, tipo: t || 'script', id: s.id || '', texto: txt});
    } else if (txt.length > 20 && /(window\\.|var |let |const )[A-Za-z_$][\\w$.]*\\s*=\\s*[\\[{]/.test(txt)) {
      out.push({indice: i, tipo: 'asignacion-js', id: s.id || '', texto: txt});
    }
  });
  const meta = {canonical: '', og_url: ''};
  const c = document.querySelector('link[rel="canonical"]'); if (c) meta.canonical = c.href;
  const o = document.querySelector('meta[property="og:url"]'); if (o) meta.og_url = o.content;
  return {scripts: out, meta: meta};
}"""

CLAVES_EXCLUIDAS = {"related", "relacionados", "relacionadas", "recommended", "recomendados", "similar",
                    "similares", "suggested", "suggestions", "sugeridos", "more", "mas", "next", "previous",
                    "sponsored", "ads", "otros", "otras", "related_posts", "relatedposts"}
CLAVES_IMAGEN = {"image", "images", "imagen", "imagenes", "contenturl", "thumbnail", "thumbnailurl",
                 "photo", "photos", "foto", "fotos", "picture", "pictures", "src", "original", "url_original"}
GENERICOS = {"index", "home", "inicio", "default", "main", "page", "api"}


def _norm_url(u):
    try:
        p = urllib.parse.urlsplit(u)
        return (p.netloc + p.path).lower().rstrip("/")
    except Exception:
        return ""


def identificadores_pagina(urls):
    """URLs normalizadas y 'slugs' (ultimo segmento / id en query) que identifican a la pagina pedida."""
    norm, slugs = set(), set()
    for u in urls:
        if not u:
            continue
        p = urllib.parse.urlsplit(u)
        norm.add(_norm_url(u))
        seg = [s for s in p.path.split("/") if s]
        if seg:
            ult = urllib.parse.unquote(seg[-1])
            if len(ult) >= 4 and ult.lower() not in GENERICOS:
                slugs.add(ult)
        for k, v in urllib.parse.parse_qsl(p.query):
            if k.lower() in ("id", "v", "p", "pid", "item", "post", "story", "video", "photo") and len(v) >= 3:
                slugs.add(v)
    return norm, slugs


def _valor_identifica(valor, norm, slugs):
    if not isinstance(valor, str) or len(valor) > 600:
        return False
    v = valor.strip()
    if v.startswith(("http://", "https://")) and _norm_url(v) in norm:
        return True
    if v.startswith("/"):
        ruta = v.split("?")[0].split("#")[0].rstrip("/").lower()
        if any(n.endswith(ruta) and "/" in n and n.split("/", 1)[1].rstrip("/") == ruta.lstrip("/")
               for n in norm if ruta):
            return True
        v = v.split("?")[0].rstrip("/").split("/")[-1]
    return v in slugs


def nodos_principales(doc, norm, slugs):
    """Diccionarios que contienen directamente un valor que identifica a la pagina pedida."""
    res = []

    def rec(x):
        if isinstance(x, dict):
            if any(_valor_identifica(v, norm, slugs) for v in x.values() if isinstance(v, str)):
                res.append(x)
                return  # no seguir bajando: el nodo principal ya incluye a sus hijos
            for v in x.values():
                rec(v)
        elif isinstance(x, list):
            for v in x:
                rec(v)

    rec(doc)
    return res


def imagenes_en_nodo(nodo, base_url):
    """URLs de imagen dentro del nodo, sin entrar en claves de contenido relacionado."""
    urls = []

    def agregar(v):
        if isinstance(v, str) and v.strip():
            u = urllib.parse.urljoin(base_url, v.strip())
            if u.startswith(("http://", "https://")) and u not in urls:
                urls.append(u)

    def rec(x, clave=""):
        if isinstance(x, dict):
            for k, v in x.items():
                if str(k).lower() in CLAVES_EXCLUIDAS:
                    continue
                rec(v, str(k).lower())
        elif isinstance(x, list):
            for v in x:
                rec(v, clave)
        elif isinstance(x, str):
            ext = Path(urllib.parse.urlsplit(x).path).suffix.lower()
            if ext in EXT_IMG or clave in CLAVES_IMAGEN:
                if re.match(r"^(https?:)?//|^/|^[\w.-]+/", x) and " " not in x.strip():
                    agregar(x)

    rec(nodo)
    return urls


def _json_desde_asignaciones(texto, limite=20):
    dec = json.JSONDecoder()
    res = []
    for m in re.finditer(r"([A-Za-z_$][\w$.]*)\s*=\s*([\[{])", texto):
        try:
            _, fin = dec.raw_decode(texto, m.start(2))
            res.append((m.group(1), texto[m.start(2):fin]))
        except Exception:
            continue
        if len(res) >= limite:
            break
    return res


def _candidatos_json(emb, red):
    """JSON a evaluar: los de los <script> de la pagina y las respuestas JSON de red."""
    cand = []
    for sc in emb.get("scripts", []):
        if sc["tipo"] == "asignacion-js":
            for nombre, frag in _json_desde_asignaciones(sc["texto"]):
                cand.append({"origen": "embebido:script#%d:%s" % (sc["indice"], nombre), "datos": frag.encode("utf-8")})
        else:
            cand.append({"origen": "embebido:script#%d%s" % (sc["indice"], (":" + sc["id"]) if sc["id"] else ""),
                         "datos": sc["texto"].strip().encode("utf-8")})
    cand += [{"origen": "red:" + j["url"], "datos": j["datos"]} for j in red.json_resp]
    return cand


def _descargar_imagen(contexto_http, url, cfg, destino, n):
    """Descarga una imagen original con la sesion del navegador. Devuelve su registro (con 'estado')."""
    reg = {"url": url, "archivo": "", "sha256": "", "bytes": 0}
    try:
        r = contexto_http.get(url, timeout=30000)
        if not r.ok:
            return dict(reg, estado="ERROR", detalle="HTTP %s" % r.status)
        ct = (r.headers.get("content-type", "") or "").split(";")[0].lower()
        cuerpo = r.body()
        if not ct.startswith("image/"):
            return dict(reg, estado="DESCARTADA", detalle="no es imagen (%s)" % ct)
        if len(cuerpo) > float(cfg["tope_mb_por_recurso"]) * MB:
            return dict(reg, estado="OMITIDA", detalle="excede tope por recurso")
        destino.mkdir(parents=True, exist_ok=True)
        fn, _ = _nombre_recurso(n, url, ct, ".img")
        (destino / fn).write_bytes(cuerpo)
        return dict(reg, estado="DESCARGADA", archivo="datos_estructurados/imagenes_originales/" + fn,
                    sha256=sha256_bytes(cuerpo), bytes=len(cuerpo), content_type=ct, hora_utc=iso_utc())
    except Exception as e:  # una imagen que no baja no debe frenar al resto
        return dict(reg, estado="ERROR", detalle=desc_error(e, 150))


def buscar_datos_estructurados(page, red, url_pedida, url_final, carpeta, cfg, log, contexto_http):
    """
    Busca JSON embebido y respuestas JSON de red; acepta SOLO los que corresponden a la
    pagina pedida (por URL/canonical/identificador) y descarga las imagenes originales listadas.
    """
    d = Path(carpeta) / "datos_estructurados"
    out = {"aceptados": [], "descartados": [], "imagenes": [], "criterio": ""}
    try:
        emb = page.evaluate(JS_EXTRAER_SCRIPTS)
    except PlaywrightError as e:
        log.error("No se pudieron leer los scripts de la pagina: %s" % desc_error(e))
        emb = {"scripts": [], "meta": {}}
    meta = emb.get("meta", {})
    norm, slugs = identificadores_pagina([url_pedida, url_final, meta.get("canonical", ""), meta.get("og_url", "")])
    out["criterio"] = ("Se acepta un JSON solo si contiene la URL de la pagina pedida (o su canonical/og:url) o su "
                       "identificador. URLs consideradas: %s. Identificadores: %s." %
                       (sorted(norm), sorted(slugs) or "ninguno"))
    log.info("Datos estructurados: " + out["criterio"])
    en_red = {i["url"] for i in red.imgs}
    n_img, tope_img = 0, int(cfg["tope_imagenes_estructuradas"])
    for c in _candidatos_json(emb, red):
        try:
            doc = json.loads(c["datos"].decode("utf-8", "replace"))
        except ValueError:
            out["descartados"].append({"origen": c["origen"], "motivo": "no es JSON valido"})
            continue
        nodos = nodos_principales(doc, norm, slugs)
        if not nodos:
            out["descartados"].append({"origen": c["origen"], "bytes": len(c["datos"]),
                                       "motivo": "no se identifica la pagina pedida (posible contenido relacionado u otra pagina)"})
            log.info("Datos estructurados DESCARTADO (no corresponde a la pagina): %s" % c["origen"][:140])
            continue
        d.mkdir(parents=True, exist_ok=True)
        nombre = "json_%s_%02d.json" % ("red" if c["origen"].startswith("red:") else "embebido", len(out["aceptados"]) + 1)
        (d / nombre).write_bytes(c["datos"])
        urls = []
        for nodo in nodos:
            urls += [u for u in imagenes_en_nodo(nodo, url_final) if u not in urls]
        out["aceptados"].append({"archivo": "datos_estructurados/" + nombre, "origen": c["origen"],
                                 "bytes": len(c["datos"]), "sha256": sha256_bytes(c["datos"]),
                                 "nodos_principales": len(nodos), "imagenes_listadas": len(urls)})
        log.info("Datos estructurados ACEPTADO: %s -> %s (%d imagenes listadas)" % (c["origen"][:100], nombre, len(urls)))
        for u in urls:
            if any(x["url"] == u for x in out["imagenes"]):
                continue
            if u in en_red:
                reg = {"url": u, "archivo": "", "sha256": "", "bytes": 0, "estado": "YA_CAPTURADA_EN_RED",
                       "detalle": "ya almacenada en recursos/imagenes"}
            elif n_img >= tope_img:
                reg = {"url": u, "estado": "OMITIDA", "detalle": "tope de imagenes estructuradas"}
            else:
                reg = _descargar_imagen(contexto_http, u, cfg, d / "imagenes_originales", n_img + 1)
                n_img += reg["estado"] == "DESCARGADA"
                if reg["estado"] == "ERROR":
                    log.aviso("Imagen original no descargada %s: %s" % (u[:120], reg["detalle"]))
            out["imagenes"].append(dict(reg, json_origen=nombre))
    if out["aceptados"] or out["descartados"]:
        d.mkdir(parents=True, exist_ok=True)
        escribir_json(d / "indice_datos_estructurados.json", out)
    log.info("Datos estructurados: %d aceptados, %d descartados, %d imagenes listadas (%d descargadas)" % (
        len(out["aceptados"]), len(out["descartados"]), len(out["imagenes"]), n_img))
    return out


# ---------------------------------------------------------------------------
# 5. CAPTURA DE UNA PAGINA (modo URL y modo asistido)
# ---------------------------------------------------------------------------

try:  # Playwright se importa aqui para poder capturar sus errores; --verificar-python no lo necesita
    from playwright.sync_api import Error as PlaywrightError
except ImportError:  # sin Playwright la herramienta no captura: main() lo informa
    class PlaywrightError(Exception):
        pass


def paso(res, log, nombre, func):
    """Ejecuta un paso; si falla lo registra (log y resultado) y continua con los demas."""
    t0 = time.time()
    try:
        r, ok_, det = func(), True, ""
    except Exception as e:
        r, ok_, det = None, False, desc_error(e)
        log.error("Paso '%s' fallo: %s" % (nombre, det))
        log.error("Detalle tecnico: " + " | ".join(traceback.format_exc().strip().splitlines()[-3:]))
    res["pasos"].append({"nombre": nombre, "ok": ok_, "detalle": det, "ms": int((time.time() - t0) * 1000)})
    return r


def nuevo_resultado(idx, url, carpeta_rel):
    return {"indice": idx, "url_solicitada": url, "url_final": "", "titulo": "", "estado": "",
            "http_status": None, "carpeta_rel": carpeta_rel, "inicio_utc": iso_utc(),
            "inicio_local": iso_local(), "fin_utc": "", "dns": {}, "tls": {}, "pasos": [],
            "scroll": {}, "archivos": [], "recursos": {"imagenes": [], "videos": [], "omitidos": []},
            "estructurados": {"aceptados": [], "descartados": [], "imagenes": [], "criterio": ""},
            "har": {}, "observaciones": [], "modo": "url", "user_agent": "", "pdf_origen": ""}


PDF_MARGEN = {"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"}


def _viewport(cfg):
    return {"width": int(cfg["viewport"]["ancho"]), "height": int(cfg["viewport"]["alto"])}


def imprimir_pdf(page, destino):
    page.pdf(path=str(destino), print_background=True, format="A4", margin=PDF_MARGEN)


def lanzar_contexto(pw, cfg, carpeta, usar_perfil, visible):
    """Chromium con HAR completo y grabacion de pantalla; con perfil persistente dedicado si se pide."""
    vp = _viewport(cfg)
    kw = dict(viewport=vp, service_workers="block", accept_downloads=False,
              record_har_path=str(Path(carpeta) / "har_completo_RESERVADO.har"), record_har_mode="full",
              record_har_content="embed", record_video_dir=str(Path(carpeta) / "_video_tmp"), record_video_size=vp)
    if usar_perfil:
        perfil = ruta_cfg(cfg, "carpeta_perfil")
        perfil.mkdir(parents=True, exist_ok=True)
        return pw.chromium.launch_persistent_context(str(perfil), headless=not visible, **kw), None
    browser = pw.chromium.launch(headless=not visible)
    return browser.new_context(**kw), browser


def auto_scroll(page, cfg, log):
    """Desplazamiento automatico para disparar la carga diferida."""
    maximo, espera = int(cfg["scrolls"]), int(cfg["espera_scroll_ms"])
    r = {"solicitados": maximo, "realizados": 0, "fin_alcanzado": False, "alto_final_px": 0, "espera_ms": espera}
    estable = 0
    ultimo_h = -1
    for i in range(maximo):
        info = page.evaluate("""() => {
            const el = document.scrollingElement || document.documentElement;
            window.scrollBy(0, Math.max(200, Math.floor(window.innerHeight * 0.85)));
            return {y: window.scrollY, h: el.scrollHeight, ih: window.innerHeight};
        }""")
        r["realizados"] = i + 1
        page.wait_for_timeout(espera)
        h = page.evaluate("(document.scrollingElement || document.documentElement).scrollHeight")
        r["alto_final_px"] = h
        if info["y"] + info["ih"] >= h - 2:
            estable = estable + 1 if h == ultimo_h else 0
            ultimo_h = h
            if estable >= 1:
                r["fin_alcanzado"] = True
                break
        else:
            ultimo_h = h
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    log.info("Scroll automatico: %d de %d desplazamientos, fin de pagina %s, alto %s px" % (
        r["realizados"], maximo, "alcanzado" if r["fin_alcanzado"] else "NO alcanzado (tope de scrolls)", r["alto_final_px"]))
    return r


def acciones_captura(page, ctx, red, cfg, log, carpeta, res, url_pedida, asistida):
    carpeta = Path(carpeta)
    res["user_agent"] = paso(res, log, "User-Agent", lambda: page.evaluate("navigator.userAgent")) or ""
    if not asistida:
        paso(res, log, "Espera de red inactiva", lambda: page.wait_for_load_state("networkidle", timeout=8000))
    page.wait_for_timeout(int(cfg["espera_inicial_ms"]))
    if cfg["scrolls"] > 0:
        res["scroll"] = paso(res, log, "Scroll automatico", lambda: auto_scroll(page, cfg, log)) or {}
        paso(res, log, "Espera de red inactiva (post-scroll)", lambda: page.wait_for_load_state("networkidle", timeout=6000))
    page.wait_for_timeout(int(cfg["espera_final_ms"]))
    res["url_final"] = page.url
    res["titulo"] = paso(res, log, "Titulo", lambda: page.title()) or ""
    log.info("Pagina: %s | titulo: %s" % (res["url_final"], res["titulo"]))

    def _png():
        h = page.evaluate("(document.scrollingElement || document.documentElement).scrollHeight")
        if h > 16000:
            log.aviso("La pagina mide %d px de alto; Chromium puede limitar la captura completa (~16384 px)." % h)
        page.screenshot(path=str(carpeta / "captura_pantalla_completa.png"), full_page=True)
        log.info("Captura de pantalla de pagina completa guardada (%d px de alto)" % h)
    paso(res, log, "Captura de pantalla (PNG)", _png)

    def _pdf():
        imprimir_pdf(page, carpeta / "pagina.pdf")
        log.info("PDF de la pagina guardado")
    paso(res, log, "PDF de la pagina", _pdf)

    def _dom():
        (carpeta / "dom_renderizado.html").write_text(page.content(), encoding="utf-8")
        log.info("DOM renderizado guardado")
    paso(res, log, "DOM renderizado (HTML)", _dom)

    def _txt():
        t = page.inner_text("body")
        (carpeta / "texto_visible.txt").write_text(t, encoding="utf-8")
        log.info("Texto visible guardado (%d caracteres)" % len(t))
    paso(res, log, "Texto visible", _txt)

    def _estr():
        return buscar_datos_estructurados(page, red, url_pedida, res["url_final"], carpeta, cfg, log, ctx.request)
    r = paso(res, log, "Datos estructurados", _estr)
    if r:
        res["estructurados"] = r

    def _rec():
        o = red.guardar_recursos(carpeta)
        vc = sum(1 for v in o["videos"] if v["completo"])
        log.info("Recursos: %d imagenes, %d videos (%d completos, %d incompletos)" % (
            len(o["imagenes"]), len(o["videos"]), vc, len(o["videos"]) - vc))
        for v in o["videos"]:
            log.info("  Video %s: %s (%s bytes de %s)" % (v["estado"], v["url"][:100], v["bytes"], v["total_declarado"]))
        return o
    r = paso(res, log, "Recursos de red (imagenes y videos)", _rec)
    if r:
        res["recursos"] = r


def cerrar_y_guardar(ctx, browser, videos, carpeta, cfg, log, res):
    """Cierra el contexto (finaliza HAR y video) y deja los archivos con su nombre definitivo."""
    carpeta = Path(carpeta)

    def _cerrar():
        ctx.close()
        if browser:
            browser.close()
    paso(res, log, "Cierre del navegador (HAR y video)", _cerrar)
    har = carpeta / "har_completo_RESERVADO.har"
    if har.exists():
        log.info("HAR completo guardado (RESERVADO): %s bytes" % har.stat().st_size)
        r = paso(res, log, "HAR sanitizado", lambda: sanitizar_har(har, carpeta / "har_sanitizado.har", cfg, log))
        if r:
            res["har"] = r
    else:
        log.error("No se genero el HAR completo")
        res["observaciones"].append("No se genero el HAR completo.")
    k = 0
    for v in videos:
        try:
            p = Path(v.path())
            if p.exists() and p.stat().st_size > 0:
                nombre = "grabacion_sesion.webm" if k == 0 else "grabacion_sesion_%d.webm" % (k + 1)
                shutil.copyfile(p, carpeta / nombre)
                k += 1
                log.info("Grabacion de la sesion guardada: %s" % nombre)
        except Exception as e:
            log.error("Grabacion de video no disponible: %s" % desc_error(e))
    shutil.rmtree(carpeta / "_video_tmp", ignore_errors=True)
    if k == 0:
        res["observaciones"].append("No se obtuvo la grabacion de pantalla de la sesion.")


def datos_red_previos(url, log, res):
    p = urllib.parse.urlsplit(url)
    host = p.hostname or ""
    puerto = p.port or (443 if p.scheme == "https" else 80)
    res["dns"] = resolver_dns(host)
    if res["dns"]["error"]:
        log.aviso("DNS de %s: %s" % (host, res["dns"]["error"]))
    else:
        log.info("DNS %s -> %s (%s ms)" % (host, ", ".join(res["dns"]["direcciones"]), res["dns"]["ms"]))
    if p.scheme == "https" and not res["dns"]["error"]:
        res["tls"] = info_tls(host, puerto)
        if res["tls"].get("huella_sha256"):
            log.info("TLS %s: sujeto=%s | emisor=%s | huella SHA-256=%s | verificado=%s" % (
                host, res["tls"].get("sujeto"), res["tls"].get("emisor"), res["tls"]["huella_sha256"],
                res["tls"]["verificado"]))
        else:
            log.aviso("TLS %s: %s" % (host, res["tls"].get("error")))
    else:
        res["tls"] = {"host": host, "nota": "No aplica (conexion no HTTPS o DNS fallido)"}


def finalizar_resultado(res, carpeta, log):
    fallidos = [p for p in res["pasos"] if not p["ok"]]
    res["estado"] = res["estado"] or ("PARCIAL" if fallidos else "COMPLETA")
    res["fin_utc"] = iso_utc()
    escribir_json(Path(carpeta) / "datos_tecnicos.json",
                  {k: res[k] for k in ("url_solicitada", "url_final", "titulo", "http_status", "estado", "modo",
                                       "inicio_utc", "fin_utc", "dns", "tls", "user_agent", "scroll", "pasos",
                                       "observaciones", "pdf_origen")})
    log.info("URL finalizada: estado %s (%d pasos OK, %d con error)" % (res["estado"], len(res["pasos"]) - len(fallidos), len(fallidos)))


def enganchar_pagina(pg, red, videos, log, reiniciar_en_navegacion=False, descartar_dialogos=False):
    """Conecta una pestana a la captura de red y a la lista de videos (comun a ambos modos)."""
    if pg.video:
        videos.append(pg.video)
    pg.on("response", red.on_response)

    def _al_pedir(r):
        red.on_request(r)
        if reiniciar_en_navegacion:
            try:  # en modo asistido solo interesa lo cargado por la pagina final
                if r.is_navigation_request() and r.frame == pg.main_frame and r.resource_type == "document":
                    red.reiniciar()
            except Exception as e:  # pestana en cierre: no es un error de la captura
                log.aviso("No se pudo evaluar una navegacion: %s" % desc_error(e, 100))
    pg.on("request", _al_pedir)
    if descartar_dialogos:
        pg.on("dialog", lambda d: (log.info("Cuadro de dialogo (%s) descartado: %s" % (d.type, d.message[:80])), d.dismiss()))


def sesion_captura(pw, cfg, log, carpeta, res, usar_perfil, visible, trabajo):
    """Ciclo comun a ambos modos: lanza Chromium, ejecuta trabajo(ctx, red, videos) y SIEMPRE cierra y guarda
    HAR y video, aunque el trabajo falle o lo interrumpan. Si Chromium no pudo iniciar, la URL queda FALLIDA."""
    ctx = browser = None
    videos = []
    try:
        ctx, browser = lanzar_contexto(pw, cfg, carpeta, usar_perfil, visible)
        log.info("Chromium iniciado (%s)%s; Service Workers bloqueados para registrar todo el trafico" % (
            "VISIBLE" if visible else "sin ventana", ", con perfil persistente dedicado" if usar_perfil else ""))
        trabajo(ctx, CapturaRed(cfg, log), videos)
    except KeyboardInterrupt:
        res["estado"] = "INTERRUMPIDA"
        log.error("Captura interrumpida por el operador")
    except Exception as e:
        log.error("Error inesperado en la captura: %s" % desc_error(e))
        log.error("Detalle tecnico: " + " | ".join(traceback.format_exc().strip().splitlines()[-4:]))
        if "playwright install" in str(e):
            log.error("Chromium no esta instalado: ejecute 'playwright install chromium' (ejecutar.bat lo hace la primera vez).")
        res["estado"] = res["estado"] or ("FALLIDA" if ctx is None else "PARCIAL")
        res["observaciones"].append("Error inesperado: %s" % desc_error(e))
    finally:
        if ctx:
            cerrar_y_guardar(ctx, browser, videos, carpeta, cfg, log, res)


class _Consola:
    """Registro minimo (solo pantalla) para operaciones que no son una adquisicion."""
    info = aviso = error = staticmethod(print)


CONSOLA = _Consola()


def navegar(page, url, cfg, log):
    """Carga la URL. Devuelve (respuesta, None) o (None, mensaje_de_error)."""
    log.info("Navegando a %s" % url)
    try:
        return page.goto(url, wait_until="load", timeout=int(cfg["timeout_navegacion_ms"])), None
    except Exception as e:
        return None, desc_error(e, 250)


def capturar_url(pw, cfg, log, url, carpeta, carpeta_rel, idx, usar_perfil):
    """Modo URL: captura una URL en Chromium sin ventana."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    res = nuevo_resultado(idx, url, carpeta_rel)
    log.info("=== URL %d: %s ===" % (idx, url))
    paso(res, log, "DNS y TLS previos", lambda: datos_red_previos(url, log, res))

    def trabajo(ctx, red, videos):
        ctx.on("page", lambda pg: enganchar_pagina(pg, red, videos, log, descartar_dialogos=True))
        page = ctx.new_page()
        resp, error = navegar(page, url, cfg, log)
        if error:
            log.error("Fallo la navegacion: %s" % error)
            res["estado"] = "FALLIDA"
            res["observaciones"].append("No se pudo cargar la pagina: %s" % error)
            res["pasos"].append({"nombre": "Navegacion", "ok": False, "detalle": error, "ms": 0})
            return
        res["http_status"] = resp.status if resp else None
        log.info("Respuesta HTTP %s" % res["http_status"])
        if res["http_status"] in (401, 403, 429):
            log.aviso("El sitio restringe el acceso (HTTP %s). Tinkuy Web no elude controles de acceso: "
                      "se documenta lo que el sitio devolvio." % res["http_status"])
            res["observaciones"].append("HTTP %s: acceso restringido por el sitio; no se eludio." % res["http_status"])
        acciones_captura(page, ctx, red, cfg, log, carpeta, res, url, asistida=False)

    sesion_captura(pw, cfg, log, carpeta, res, usar_perfil, False, trabajo)
    finalizar_resultado(res, carpeta, log)
    return res


def esperar_enter_operador(ctx, auto_segundos=None):
    """Espera ENTER del operador procesando eventos de Playwright (no bloquea el registro de red)."""
    if auto_segundos is not None:
        t_fin = time.time() + auto_segundos
        while time.time() < t_fin:
            ctx.pages[-1].wait_for_timeout(300)
        return True
    respuesta = []

    def _leer():
        try:
            input()
            respuesta.append(True)
        except EOFError:
            respuesta.append(False)  # sin consola nadie puede confirmar: no se captura a ciegas
    threading.Thread(target=_leer, daemon=True).start()
    while not respuesta:
        try:
            ctx.pages[-1].wait_for_timeout(300)
        except (IndexError, PlaywrightError):  # sin pestanas o navegador cerrado por el operador
            return False
    return respuesta[0]


def pdf_segunda_carga(pw, cfg, log, url, carpeta, res):
    """Si Chromium visible no puede imprimir a PDF: se recarga la URL con el mismo perfil, sin ventana."""
    ctx = pw.chromium.launch_persistent_context(
        str(ruta_cfg(cfg, "carpeta_perfil")), headless=True, service_workers="block", accept_downloads=False,
        viewport=_viewport(cfg))
    try:
        page = ctx.new_page()
        page.goto(url, wait_until="load", timeout=int(cfg["timeout_navegacion_ms"]))
        page.wait_for_timeout(int(cfg["espera_inicial_ms"]))
        if cfg["scrolls"] > 0:
            auto_scroll(page, cfg, log)
        imprimir_pdf(page, Path(carpeta) / "pagina.pdf")
    finally:
        ctx.close()
    res["pdf_origen"] = ("El PDF se genero con una SEGUNDA CARGA de la URL (Chromium visible no permite imprimir a PDF); "
                         "puede diferir de lo que vio el operador. La captura de pantalla, el DOM y el texto provienen de la sesion visible.")
    res["observaciones"].append(res["pdf_origen"])
    log.info("PDF generado por segunda carga de la URL en modo sin ventana")


def pagina_visible(ctx):
    """La pestana que esta viendo el operador; si ninguna responde, la ultima."""
    for pg in reversed(ctx.pages):
        try:
            if pg.evaluate("document.visibilityState") == "visible":
                return pg
        except PlaywrightError:
            continue  # pestana cerrandose
    return ctx.pages[-1]


AVISO_ASISTIDA = """
======================================================================
 CAPTURA ASISTIDA
 Navegue en la ventana de Chromium hasta la pagina que desea capturar.
 NO ingrese usuario ni contrasena en esta fase (use antes la opcion
 'Iniciar sesion manualmente'); si lo hace, quedaria en el HAR reservado.
 Cuando la pagina este lista, vuelva a esta consola y presione ENTER.
======================================================================"""


def captura_asistida(pw, cfg, log, carpeta, carpeta_rel, idx, url_inicial="", prueba_auto=None):
    """Modo asistido: Chromium visible con perfil dedicado; el operador navega y se captura la pagina actual."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    res = nuevo_resultado(idx, url_inicial or "(pagina actual del navegador)", carpeta_rel)
    res["modo"] = "asistida"
    visible = prueba_auto is None or os.environ.get("TINKUY_PRUEBA_VISIBLE") == "1"

    def trabajo(ctx, red, videos):
        ctx.on("page", lambda pg: enganchar_pagina(pg, red, videos, log, reiniciar_en_navegacion=True))
        page = ctx.new_page()
        if url_inicial:
            _, error = navegar(page, url_inicial, cfg, log)
            if error:
                log.aviso("No se pudo cargar la URL inicial: %s" % error)
        if visible:
            print(AVISO_ASISTIDA)
        log.info("Esperando que el operador deje lista la pagina y confirme la captura")
        if not esperar_enter_operador(ctx, prueba_auto):
            log.error("El navegador se cerro antes de confirmar la captura: no se capturo nada")
            res["estado"] = "FALLIDA"
            res["observaciones"].append("El operador cerro el navegador antes de capturar.")
            return
        actual = pagina_visible(ctx)
        res["url_solicitada"] = actual.url
        log.info("Operador confirma la captura. Pagina actual: %s" % actual.url)
        paso(res, log, "DNS y TLS previos", lambda: datos_red_previos(actual.url, log, res))
        acciones_captura(actual, ctx, red, cfg, log, carpeta, res, actual.url, asistida=True)

    sesion_captura(pw, cfg, log, carpeta, res, True, visible, trabajo)
    if res["url_final"].startswith(("http://", "https://")) and not (carpeta / "pagina.pdf").exists():
        paso(res, log, "PDF por segunda carga", lambda: pdf_segunda_carga(pw, cfg, log, res["url_final"], carpeta, res))
    finalizar_resultado(res, carpeta, log)
    return res


def sesion_manual(cfg, prueba_auto=None, url_inicial=""):
    """Opcion 'Iniciar sesion manualmente': Chromium visible con perfil dedicado, SIN grabar red ni pantalla."""
    from playwright.sync_api import sync_playwright
    perfil = ruta_cfg(cfg, "carpeta_perfil")
    perfil.mkdir(parents=True, exist_ok=True)
    print("\nSe abrira Chromium con el perfil dedicado de Tinkuy Web:\n  %s" % perfil)
    print("Inicie sesion manualmente en los sitios que necesite y navegue.")
    print("Tinkuy Web NO lee, NO maneja y NO almacena sus credenciales; en esta fase no se graba red ni pantalla.")
    print("Cuando termine, CIERRE la ventana de Chromium.\n")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(perfil), headless=prueba_auto is not None, no_viewport=prueba_auto is None,
            service_workers="block", accept_downloads=False)
        try:
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            if url_inicial:
                _, error = navegar(pg, url_inicial, cfg, CONSOLA)
                if error:
                    print("No se pudo abrir %s: %s" % (url_inicial, error))
            if prueba_auto is not None:
                pg.wait_for_timeout(int(prueba_auto * 1000))
            else:
                try:
                    ctx.wait_for_event("close", timeout=0)
                except PlaywrightError:
                    pass  # el operador cerro la ventana: es lo esperado
        finally:
            try:
                ctx.close()
            except PlaywrightError:
                pass  # ya estaba cerrado
    print("Perfil guardado. Ahora puede usar 'Adquirir' con sesion o 'Captura asistida'.")


# ---------------------------------------------------------------------------
# 6. DOCUMENTOS (informe, acta, visor), MANIFIESTO E INTEGRIDAD
# ---------------------------------------------------------------------------

TEMPLATES_DIR = BASE_DIR / "templates"

ARCHIVOS_URL = [
    ("captura", "Captura de pantalla de pagina completa (PNG)", "captura_pantalla_completa.png", False),
    ("pdf", "PDF de la pagina", "pagina.pdf", False),
    ("dom", "DOM renderizado (HTML)", "dom_renderizado.html", False),
    ("texto", "Texto visible", "texto_visible.txt", False),
    ("video", "Grabacion de pantalla de la sesion (webm)", "grabacion_sesion.webm", False),
    ("har_sanitizado", "HAR sanitizado (cookies, tokens y formularios redactados)", "har_sanitizado.har", False),
    ("har_completo", "HAR COMPLETO - RESERVADO (no exhibir; puede contener datos sensibles)", "har_completo_RESERVADO.har", True),
    ("datos_tecnicos", "Datos tecnicos de la URL (DNS, TLS, pasos)", "datos_tecnicos.json", False),
]


def ruta_en_raiz(res, rel):
    return (res["carpeta_rel"] + "/" + rel) if res["carpeta_rel"] else rel


def completar_archivos(res, carpeta_url):
    carpeta_url = Path(carpeta_url)
    res["archivos"] = []
    extra = sorted(p.name for p in carpeta_url.glob("grabacion_sesion_*.webm"))
    lista = list(ARCHIVOS_URL) + [("video_extra", "Grabacion de pantalla adicional (webm)", n, False) for n in extra]
    for clave, desc, nombre, reservado in lista:
        p = carpeta_url / nombre
        if p.exists():
            res["archivos"].append({"clave": clave, "descripcion": desc, "ruta_rel": nombre,
                                    "ruta_raiz": ruta_en_raiz(res, nombre), "bytes": p.stat().st_size,
                                    "sha256": sha256_archivo(p), "reservado": reservado})
    for grupo in ("imagenes", "videos"):
        for r in res["recursos"].get(grupo, []):
            r["ruta_raiz"] = ruta_en_raiz(res, r["archivo"]) if r.get("archivo") else ""
            for f in r.get("fragmentos", []):
                f["ruta_raiz"] = ruta_en_raiz(res, f["archivo"])
    for a in res["estructurados"].get("aceptados", []):
        a["ruta_raiz"] = ruta_en_raiz(res, a["archivo"])
    for i in res["estructurados"].get("imagenes", []):
        i["ruta_raiz"] = ruta_en_raiz(res, i["archivo"]) if i.get("archivo") else ""
    res["carpeta_url"] = str(carpeta_url)


def dimensiones_png(ruta):
    with open(ruta, "rb") as f:
        cab = f.read(24)
    if cab[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("no es PNG")
    return struct.unpack(">II", cab[16:24])


def tramos_captura(res, carpeta_url):
    """Divide la captura en tramos de aspecto fijo para que el PDF la reparta en hojas legibles."""
    p = Path(carpeta_url) / "captura_pantalla_completa.png"
    if not p.exists():
        return None
    try:
        w, h = dimensiones_png(p)
    except Exception:
        return None
    alto_tramo = max(int(w * 1.25), 400)
    tramos, y = [], 0
    while y < h:
        hh = min(alto_tramo, h - y)
        pos = 0 if h == hh else round(y * 100.0 / (h - hh), 4)
        tramos.append({"aspecto": "%d / %d" % (w, hh), "pos": pos, "y0": y, "y1": y + hh})
        y += hh
    return {"ancho": w, "alto": h, "tramos": tramos, "ruta": ruta_en_raiz(res, "captura_pantalla_completa.png")}


def logo_data_uri(cfg, log):
    ruta = (cfg.get("logo") or "").strip()
    if not ruta:
        return ""
    p = Path(ruta)
    if not p.is_absolute():
        p = BASE_DIR / p
    try:
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                ".svg": "image/svg+xml", ".webp": "image/webp"}.get(p.suffix.lower(), "image/png")
        return "data:%s;base64,%s" % (mime, base64.b64encode(p.read_bytes()).decode("ascii"))
    except Exception as e:
        log.aviso("No se pudo leer el logo %s: %s" % (p, e))
        return ""


def entorno_jinja():
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
    env.filters["bytes"] = fmt_bytes
    return env


def plantilla_pie(texto):
    t = html.escape(texto)
    return ('<div style="width:100%%;font-size:8px;font-family:Arial,sans-serif;color:#444;text-align:center;'
            'padding:0 10mm;">%s &nbsp;|&nbsp; P&aacute;gina <span class="pageNumber"></span> de '
            '<span class="totalPages"></span></div>' % t)


class _Seguro(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def contexto_acta(cfg, datos):
    """Rotulos y textos del acta. Redaccion NEUTRA por defecto; config.json puede pisar cada frase."""
    m = {"rotulo": (cfg.get("etiqueta_expediente") or "").strip() or "Referencia",
         "marco": (cfg.get("marco_acta") or "").strip() or "con referencia a",
         "rotulo_solicitante": (cfg.get("rotulo_solicitante") or "").strip() or "Solicitante",
         "titulo": (cfg.get("titulo_acta") or "").strip() or "Acta de adquisicion de contenido web",
         "cierre": (cfg.get("texto_cierre_acta") or "").strip() or
                   "No siendo para mas, se da por finalizada la adquisicion, que se firma al pie.",
         "firmantes": [x for x in (cfg.get("firmantes_acta") or []) if str(x).strip()] or
                      ["Conforme / responsable interviniente (si corresponde)"],
         "apertura": ""}
    plantilla = (cfg.get("texto_apertura_acta") or "").strip()
    if plantilla:
        vals = _Seguro(lugar=datos.get("lugar", ""), operador=datos.get("operador", ""), cargo=datos.get("cargo", ""),
                       expediente=datos.get("expediente", ""), referencia=datos.get("expediente", ""),
                       descripcion=datos.get("descripcion", ""), solicitante=datos.get("solicitante", ""),
                       rotulo=m["rotulo"], herramienta="%s v%s" % (NOMBRE, VERSION))
        try:
            m["apertura"] = plantilla.format_map(vals)
        except Exception:
            m["apertura"] = plantilla
    return m


def contexto_base(cfg, datos, adq, reloj, entorno, resultados, log):
    logo = logo_data_uri(cfg, log)
    return {"cfg": cfg, "datos": datos, "adq": adq, "reloj": reloj, "entorno": entorno, "urls": resultados,
            "colores": cfg["colores"], "fuente": cfg["fuente"], "pie": cfg.get("pie_pagina") or PIE_DEFECTO,
            "organismo": (cfg.get("organismo") or "").strip(), "dependencia": (cfg.get("dependencia") or "").strip(),
            "logo": logo, "titulo_informe": cfg.get("titulo_informe") or "",
            "introduccion": cfg.get("texto_introduccion") or "", "aclaraciones": cfg.get("aclaraciones") or [],
            "herramienta": "%s v%s" % (NOMBRE, VERSION), "m": contexto_acta(cfg, datos), "es_pdf": False, "manifest_hash": "",
            "manifest_bytes": 0, "manifest_n": 0,
            "encabezado": bool((cfg.get("organismo") or "").strip() or (cfg.get("dependencia") or "").strip() or logo)}


def renderizar(nombre_plantilla, ctx):
    return entorno_jinja().get_template(nombre_plantilla).render(**ctx)


def generar_documento(pw, log, plantilla, base, formato, carpeta, ctx):
    """Genera base.html y/o base.pdf segun 'formato'. El PDF lleva pie con 'Pagina X de Y' en cada hoja.
    Devuelve la lista de documentos que NO se pudieron generar (vacia si todo salio bien)."""
    carpeta = Path(carpeta)
    fallidos = []

    def intentar(extension, crear):
        try:
            crear()
            log.info("%s.%s generado" % (base, extension))
        except Exception as e:  # un documento fallido no debe impedir sellar la adquisicion
            fallidos.append("%s.%s" % (base, extension))
            log.error("No se pudo generar %s.%s (%s): %s" % (base, extension, plantilla, desc_error(e)))
            log.error("Detalle tecnico: " + " | ".join(traceback.format_exc().strip().splitlines()[-3:]))

    def crear_html():
        (carpeta / (base + ".html")).write_text(renderizar(plantilla, dict(ctx, es_pdf=False)), encoding="utf-8")

    def crear_pdf():
        tmp = carpeta / ("_tmp_%s_pdf.html" % base)
        tmp.write_text(renderizar(plantilla, dict(ctx, es_pdf=True)), encoding="utf-8")
        browser = pw.chromium.launch(headless=True)
        try:
            pg = browser.new_page()
            pg.goto(tmp.as_uri(), wait_until="load")
            pg.wait_for_timeout(500)
            pg.pdf(path=str(carpeta / (base + ".pdf")), print_background=True, format="A4",
                   display_header_footer=True, header_template="<div></div>",
                   footer_template=plantilla_pie(ctx["pie"]),
                   margin={"top": "14mm", "bottom": "18mm", "left": "12mm", "right": "12mm"})
        finally:
            browser.close()
            tmp.unlink(missing_ok=True)

    if formato in ("html", "ambos"):
        intentar("html", crear_html)
    if formato in ("pdf", "ambos"):
        intentar("pdf", crear_pdf)
    return fallidos


def generar_visor(log, res, ctx_base, carpeta_url):
    """visor_publicacion.html: presentacion derivada, offline, con hash de cada archivo."""
    carpeta_url = Path(carpeta_url)
    texto = ""
    tp = carpeta_url / "texto_visible.txt"
    if tp.exists():
        texto = tp.read_text(encoding="utf-8", errors="replace")
    limite = 200000
    truncado = len(texto) > limite
    arch = {a["clave"]: a for a in res["archivos"]}
    ctx = dict(ctx_base, u=res, arch=arch, texto=texto[:limite], texto_truncado=truncado,
               texto_total=len(texto), tramos=None)
    try:
        (carpeta_url / "visor_publicacion.html").write_text(renderizar("visor.html.j2", ctx), encoding="utf-8")
        log.info("visor_publicacion.html generado")
        return True
    except Exception as e:
        log.error("No se pudo generar el visor: %s: %s" % (type(e).__name__, e))
        return False


def generar_manifest(carpeta, excluir, adq):
    carpeta = Path(carpeta)
    archivos = []
    for p in sorted(carpeta.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(carpeta).as_posix()
        if rel in excluir:
            continue
        archivos.append({"ruta": rel, "bytes": p.stat().st_size, "sha256": sha256_archivo(p),
                         "reservado": rel.endswith("har_completo_RESERVADO.har")})
    man = {"herramienta": "%s v%s" % (NOMBRE, VERSION), "algoritmo": "SHA-256", "generado_utc": iso_utc(),
           "adquisicion": adq["id"], "expediente": adq.get("expediente", ""),
           "nota": ("Este manifiesto lista el hash SHA-256 de cada archivo de la adquisicion. Quedan fuera por "
                    "construccion (porque contienen o dependen del hash del manifiesto): %s. El hash de este "
                    "manifiesto se informa en el acta; SHA256SUMS.txt cubre el paquete completo." % ", ".join(sorted(excluir))),
           "cantidad_archivos": len(archivos), "archivos": archivos}
    ruta = carpeta / "manifest.json"
    ruta.write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta, len(archivos)


def generar_sha256sums(carpeta):
    carpeta = Path(carpeta)
    lineas = []
    for p in sorted(carpeta.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            lineas.append("%s *%s" % (sha256_archivo(p), p.relative_to(carpeta).as_posix()))
    (carpeta / "SHA256SUMS.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8", newline="\n")
    return len(lineas)


# ---------------------------------------------------------------------------
# ORQUESTACION DE UNA ADQUISICION
# ---------------------------------------------------------------------------

def _version_chromium(ua):
    m = re.search(r"Chrome/([\d.]+)", ua or "")
    return ("Chromium " + m.group(1)) if m else ""


def crear_carpeta_adquisicion(cfg, inicio, expediente):
    base = ruta_cfg(cfg, "carpeta_salida")
    nombre = "ADQ_%s" % inicio.strftime("%Y%m%dT%H%M%SZ")
    if expediente:
        nombre += "_" + slug(expediente, 30)
    carpeta = base / nombre
    k = 1
    while carpeta.exists():
        k += 1
        carpeta = base / ("%s_%d" % (nombre, k))
    carpeta.mkdir(parents=True)
    return carpeta


EXCLUIDOS_MANIFIESTO = {"manifest.json", "SHA256SUMS.txt", "registro_cierre.txt", "acta.html", "acta.pdf"}


def iniciar_adquisicion(cfg, datos, modo):
    """Crea la carpeta y el registro, controla el reloj y obtiene la IP publica."""
    inicio = utc_now()
    carpeta = crear_carpeta_adquisicion(cfg, inicio, datos.get("expediente", ""))
    log = Registro(carpeta / "registro_acciones.txt")
    log.info("%s v%s - inicio de adquisicion %s" % (NOMBRE, VERSION, carpeta.name))
    log.info("Modo: %s | Operador: %s | Cargo: %s | Lugar: %s | Referencia: %s | Descripcion: %s | Solicitante: %s | "
             "Sesion iniciada: %s" % (modo, datos["operador"], datos["cargo"], datos["lugar"], datos["expediente"],
                                      datos["descripcion"], datos["solicitante"],
                                      "SI (perfil dedicado)" if datos["sesion"] else "NO"))
    log.info("Python %s (%d bits), Playwright %s, %s" % (platform.python_version(), struct.calcsize("P") * 8,
                                                          _version_paquete("playwright"), nombre_sistema()))
    log.info("Configuracion: scrolls=%s, espera_scroll=%s ms, formato_informe=%s, formato_acta=%s" % (
        cfg["scrolls"], cfg["espera_scroll_ms"], cfg["formato_informe"], cfg["formato_acta"]))
    reloj = control_reloj(cfg, log)
    escribir_json(carpeta / "control_reloj.json", reloj)
    return carpeta, log, inicio, reloj, obtener_ip_publica(cfg, log)


def capturar_todo(pw, cfg, log, carpeta, urls, modo, usar_perfil, url_inicial, prueba_auto):
    """Captura cada URL por separado (con subcarpeta y registro propio si son varias) o la pagina asistida."""
    if modo == "asistida":
        return [captura_asistida(pw, cfg, log, carpeta, "", 1, url_inicial, prueba_auto)]
    multi = len(urls) > 1
    resultados = []
    for i, u in enumerate(urls, 1):
        rel = "url_%03d_%s" % (i, slug(urllib.parse.urlsplit(u).hostname or "sitio", 30)) if multi else ""
        destino = carpeta / rel if multi else carpeta
        if multi:
            destino.mkdir()
            log.adjuntar(destino / "registro_acciones.txt")
        try:
            res = capturar_url(pw, cfg, log, u, destino, rel, i, usar_perfil)
        except Exception as e:  # red de seguridad: una URL no puede tumbar a las demas
            log.error("Falla no controlada en la URL %s: %s" % (u, desc_error(e)))
            res = nuevo_resultado(i, u, rel)
            res["estado"] = "FALLIDA"
            res["observaciones"].append("Error no controlado: %s" % desc_error(e))
        finally:
            if multi:
                log.desadjuntar(destino / "registro_acciones.txt")
        resultados.append(res)
    return resultados


def limpiar_perfil_si_corresponde(cfg, log, pedido):
    if not pedido:
        return None
    try:
        return limpiar_perfil_chromium(cfg, log)
    except (ValueError, OSError) as e:
        log.error("No se pudo limpiar el perfil: %s" % desc_error(e))
        return None


def datos_de_adquisicion(cfg, datos, modo, carpeta, inicio, resultados, limpieza, ip):
    """Arma y guarda los datos de la adquisicion y del entorno. Devuelve (adq, entorno)."""
    fin = utc_now()
    ua = next((r["user_agent"] for r in resultados if r.get("user_agent")), "")
    entorno = recopilar_entorno(ip, ua, _version_chromium(ua))
    adq = {"id": carpeta.name, "inicio_utc": iso_utc(inicio), "inicio_local": iso_local(inicio),
           "fin_utc": iso_utc(fin), "fin_local": iso_local(fin), "modo": modo,
           "modo_texto": "Captura asistida (Chromium visible, el operador navega)" if modo == "asistida"
           else "Captura automatica por URL (Chromium sin ventana)",
           "sesion_iniciada": bool(datos["sesion"]), "expediente": datos["expediente"],
           "descripcion": datos["descripcion"], "solicitante": datos["solicitante"],
           "operador": datos["operador"], "cargo": datos["cargo"], "lugar": datos["lugar"],
           "n_urls": len(resultados), "carpeta": str(carpeta), "limpieza_perfil": limpieza}
    escribir_json(carpeta / "entorno.json", entorno)
    escribir_json(carpeta / "datos_adquisicion.json", dict(adq, configuracion={k: v for k, v in cfg.items() if k != "logo"}))
    return adq, entorno


def documentar(pw, cfg, log, carpeta, ctx, resultados):
    """Hashes de los archivos de cada URL, visores e informe. Devuelve los documentos que no se pudieron generar."""
    fallidos = []
    for res in resultados:
        completar_archivos(res, carpeta_de(carpeta, res))
        res["captura_tramos"] = tramos_captura(res, carpeta_de(carpeta, res))
    for res in resultados:
        if not generar_visor(log, res, ctx, carpeta_de(carpeta, res)):
            fallidos.append(ruta_en_raiz(res, "visor_publicacion.html"))
        res["visor_raiz"] = ruta_en_raiz(res, "visor_publicacion.html")
    return fallidos + generar_documento(pw, log, "informe.html.j2", "informe", cfg["formato_informe"], carpeta, ctx)


def sellar(pw, cfg, log, carpeta, ctx, adq):
    """Congela el registro, genera el manifiesto y el acta (que informa su hash). Devuelve (hash, actas_fallidas)."""
    log.info("Cierre del registro de acciones; se calcula el manifiesto (el resto de los pasos consta en registro_cierre.txt)")
    log.desadjuntar(carpeta / "registro_acciones.txt")
    log.adjuntar(carpeta / "registro_cierre.txt")
    ruta_m, n = generar_manifest(carpeta, EXCLUIDOS_MANIFIESTO, adq)
    mh = sha256_archivo(ruta_m)
    log.info("manifest.json generado: %d archivos, SHA-256 del manifiesto = %s" % (n, mh))
    ctx_acta = dict(ctx, manifest_hash=mh, manifest_bytes=ruta_m.stat().st_size, manifest_n=n)
    fallidos = generar_documento(pw, log, "acta.html.j2", "acta", cfg["formato_acta"], carpeta, ctx_acta)
    log.info("Se calculara SHA256SUMS.txt del paquete completo; no se registran mas acciones.")
    return mh, fallidos


def mostrar_resumen(inf):
    print("\n" + "=" * 70)
    print(" ADQUISICION FINALIZADA" if not (inf["error_fatal"] or inf["documentos_fallidos"]) else " ADQUISICION CON PROBLEMAS")
    print(" Carpeta : %s" % inf["carpeta"])
    print(" URLs    : %d  (%s)" % (len(inf["resultados"]), ", ".join("%s: %s" % (r["indice"], r["estado"]) for r in inf["resultados"])))
    print(" Hash del manifiesto (SHA-256): %s" % (inf["manifest_hash"] or "NO GENERADO"))
    print(" SHA256SUMS.txt: %d archivos" % inf["archivos_sha256sums"])
    if inf["error_fatal"]:
        print(" ERROR: %s (ver registro_cierre.txt / registro_acciones.txt). El paquete NO quedo sellado correctamente." % inf["error_fatal"])
    if inf["documentos_fallidos"]:
        print(" NO SE GENERARON: %s" % ", ".join(inf["documentos_fallidos"]))
    if inf["fallos_registro"]:
        print(" ADVERTENCIA: fallo la escritura del registro de acciones %d vez/veces: puede estar incompleto." % inf["fallos_registro"])
    print("=" * 70)


def codigo_salida(inf):
    """0 todo bien | 1 error o documentos/registro incompletos | 3 alguna URL no quedo COMPLETA."""
    if inf["error_fatal"] or inf["documentos_fallidos"] or inf["fallos_registro"]:
        return 1
    return 0 if all(r["estado"] == "COMPLETA" for r in inf["resultados"]) else 3


def ejecutar_adquisicion(cfg, urls, datos, modo="url", usar_perfil=False, url_inicial="", prueba_auto=None, limpiar_perfil=False):
    """Orquesta una adquisicion completa. Siempre intenta dejar hashes (SHA256SUMS.txt), aunque un paso falle."""
    from playwright.sync_api import sync_playwright
    carpeta, log, inicio, reloj, ip = iniciar_adquisicion(cfg, datos, modo)
    inf = {"carpeta": carpeta, "resultados": [], "manifest_hash": "", "documentos_fallidos": [],
           "error_fatal": "", "archivos_sha256sums": 0, "fallos_registro": 0}
    try:
        with sync_playwright() as pw:
            inf["resultados"] = capturar_todo(pw, cfg, log, carpeta, urls, modo, usar_perfil, url_inicial, prueba_auto)
            limpieza = limpiar_perfil_si_corresponde(cfg, log, limpiar_perfil)
            adq, entorno = datos_de_adquisicion(cfg, datos, modo, carpeta, inicio, inf["resultados"], limpieza, ip)
            ctx = contexto_base(cfg, datos, adq, reloj, entorno, inf["resultados"], log)
            inf["documentos_fallidos"] += documentar(pw, cfg, log, carpeta, ctx, inf["resultados"])
            inf["manifest_hash"], fallidos = sellar(pw, cfg, log, carpeta, ctx, adq)
            inf["documentos_fallidos"] += fallidos
    except Exception as e:  # cualquier falla se informa; no se pierde lo ya capturado
        inf["error_fatal"] = desc_error(e)
        log.error("La adquisicion no pudo completarse: %s" % inf["error_fatal"])
        log.error("Detalle tecnico: " + " | ".join(traceback.format_exc().strip().splitlines()[-4:]))
    finally:
        log.cerrar()
        inf["fallos_registro"] = log.fallos
    try:
        inf["archivos_sha256sums"] = generar_sha256sums(carpeta)
    except OSError as e:
        inf["error_fatal"] = inf["error_fatal"] or "no se pudo escribir SHA256SUMS.txt: %s" % e
    mostrar_resumen(inf)
    return inf


# ---------------------------------------------------------------------------
# LIMPIEZA DE DATOS DE SESION (perfil dedicado de Chromium)
# ---------------------------------------------------------------------------

def ruta_perfil(cfg):
    return ruta_cfg(cfg, "carpeta_perfil").resolve()


def validar_dir_perfil(p):
    """Evita borrar una carpeta equivocada si carpeta_perfil esta mal configurada."""
    p = Path(p).resolve()
    peligrosas = {Path(p.anchor).resolve(), Path.home().resolve(), BASE_DIR.resolve(), BASE_DIR.parent.resolve()}
    if p in peligrosas or len(p.parts) < 3:
        raise ValueError("Ruta no permitida para borrado: %s" % p)
    if p.exists():
        if not p.is_dir():
            raise ValueError("No es una carpeta: %s" % p)
        contenido = list(p.iterdir())
        if contenido and not ((p / "Local State").exists() or (p / "Default").exists() or (p / ".tinkuy_perfil").exists()):
            raise ValueError("La carpeta %s no parece un perfil de Chromium (no tiene 'Local State' ni 'Default'). "
                             "No se borra por seguridad; revise carpeta_perfil en config.json." % p)
    return p


def perfil_en_uso(p):
    """True si hay un Chromium usando el perfil (mejor esfuerzo, Windows y Linux/macOS)."""
    p = Path(p)
    lock = p / "SingletonLock"
    try:
        if os.path.lexists(str(lock)):
            destino = os.readlink(str(lock))
            pid = int(destino.rsplit("-", 1)[-1])
            try:
                os.kill(pid, 0)
                return True
            except OSError:
                return False
    except Exception:
        pass
    lf = p / "lockfile"
    if lf.exists():
        try:
            with open(lf, "ab"):
                pass
        except PermissionError:
            return True
        except Exception:
            pass
    return False


def estadisticas_dir(p):
    n, b = 0, 0
    for f in Path(p).rglob("*"):
        try:
            if f.is_file():
                n += 1
                b += f.stat().st_size
        except OSError:
            pass
    return n, b


def borrar_dir(p):
    """Sobrescribe con ceros cada archivo (mejor esfuerzo) y elimina la carpeta. Devuelve (borrados, errores)."""
    borrados, errores = 0, []
    for f in sorted(Path(p).rglob("*"), key=lambda x: len(x.parts), reverse=True):
        try:
            if f.is_symlink():
                f.unlink()
            elif f.is_file():
                try:
                    with open(f, "r+b") as fh:
                        resto = f.stat().st_size
                        while resto > 0:
                            k = min(resto, MB)
                            fh.write(b"\x00" * k)
                            resto -= k
                        fh.flush()
                        os.fsync(fh.fileno())
                except OSError:
                    pass  # si no se puede sobrescribir, igual se intenta eliminar
                f.unlink()
                borrados += 1
            elif f.is_dir():
                f.rmdir()
        except OSError as e:
            errores.append("%s: %s" % (f, e))
    try:
        Path(p).rmdir()
    except OSError as e:
        if Path(p).exists():
            errores.append("%s: %s" % (p, e))
    return borrados, errores


def limpiar_perfil_chromium(cfg, log=None):
    """Elimina el perfil dedicado (cookies, almacenamiento local, cache, historial, contrasenas guardadas)."""
    p = validar_dir_perfil(ruta_perfil(cfg))
    archivo_log = ruta_cfg(cfg, "carpeta_salida") / "registro_limpieza.txt"
    propio = log is None
    if propio:
        log = Registro(archivo_log)
    else:
        log.adjuntar(archivo_log)
    res = {"ruta": str(p), "existia": p.exists(), "archivos": 0, "bytes": 0, "borrados": 0, "errores": [],
           "hora_utc": iso_utc(), "estado": ""}
    try:
        log.info("LIMPIEZA de datos de sesion: perfil dedicado de Chromium en %s" % p)
        if not p.exists():
            res["estado"] = "NADA_QUE_BORRAR"
            log.info("El perfil no existe: no hay datos de sesion guardados por Tinkuy Web")
        elif perfil_en_uso(p):
            res["estado"] = "EN_USO"
            log.error("El perfil esta en uso por un Chromium abierto: cierre la ventana y repita. No se borro nada.")
        else:
            res["archivos"], res["bytes"] = estadisticas_dir(p)
            log.info("Se eliminaran %d archivos (%s) con sobrescritura previa" % (res["archivos"], fmt_bytes(res["bytes"])))
            res["borrados"], res["errores"] = borrar_dir(p)
            res["estado"] = "COMPLETA" if not res["errores"] and not p.exists() else "PARCIAL"
            for e in res["errores"][:10]:
                log.aviso("No se pudo borrar: " + e)
            log.info("Limpieza %s: %d archivos eliminados, %d errores" % (res["estado"], res["borrados"], len(res["errores"])))
            log.info("Nota: el borrado es de mejor esfuerzo; en discos SSD o con journaling no se puede garantizar que no queden "
                     "restos recuperables. Para garantia use cifrado de disco (p. ej. BitLocker) o borrado seguro del volumen.")
        return res
    finally:
        if propio:
            log.cerrar()
        else:
            log.desadjuntar(archivo_log)


def comando_limpiar(cfg, args, interactivo):
    p = ruta_perfil(cfg)
    try:
        validar_dir_perfil(p)
    except ValueError as e:
        print("ERROR:", e)
        return 2
    print("\nSe eliminaran los datos de sesion guardados por Chromium en el perfil dedicado de Tinkuy Web:")
    print("  %s" % p)
    print("Esto incluye cookies, sesiones iniciadas, almacenamiento local, cache, historial y datos guardados de formularios.")
    print("No toca otros navegadores ni las evidencias ya adquiridas (el HAR completo de cada adquisicion es evidencia y no se modifica).")
    if p.exists():
        n, b = estadisticas_dir(p)
        print("Contenido actual: %d archivos, %s" % (n, fmt_bytes(b)))
    else:
        print("El perfil no existe todavia: no hay nada que borrar.")
        return 0
    if args.confirmar:
        ok_ = True
    elif interactivo:
        ok_ = input("Escriba BORRAR para confirmar: ").strip() == "BORRAR"
    else:
        print("Modo no interactivo: agregue --confirmar para borrar.")
        return 2
    if not ok_:
        print("Cancelado. No se borro nada.")
        return 1
    res = limpiar_perfil_chromium(cfg)
    print("\nResultado: %s (%d archivos eliminados). Registro: evidencias\\registro_limpieza.txt" % (res["estado"], res["borrados"]))
    return 0 if res["estado"] in ("COMPLETA", "NADA_QUE_BORRAR") else 1


# ---------------------------------------------------------------------------
# 7. LINEA DE COMANDOS
# ---------------------------------------------------------------------------

def normalizar_url(u):
    u = u.strip().strip('"').strip("'")
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    p = urllib.parse.urlsplit(u)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError("URL no valida (solo http/https): %s" % u)
    return u


def leer_lista(ruta):
    txt = Path(ruta.strip().strip('"')).read_text(encoding="utf-8-sig", errors="replace")
    return [l.strip() for l in txt.splitlines() if l.strip() and not l.strip().startswith("#")]


def reunir_urls(args, interactivo, unica=False):
    crudas = list(args.url or [])
    for f in args.lista or []:
        crudas += leer_lista(f)
    if not crudas and interactivo:
        print("\nIngrese la URL a capturar (o la ruta de un archivo .txt con una URL por linea).")
        if not unica:
            print("Puede pegar varias URLs, una por linea. Linea vacia para terminar.")
        while True:
            v = input("URL> ").strip()
            if not v:
                if crudas:
                    break
                continue
            if v.lower().endswith(".txt") and Path(v.strip('"')).exists():
                crudas += leer_lista(v)
                break
            crudas.append(v)
            if unica:
                break
    urls = []
    for c in crudas:
        try:
            n = normalizar_url(c)
        except ValueError as e:
            print("AVISO: %s (se omite)" % e)
            continue
        if n and n not in urls:
            urls.append(n)
    return urls


def pedir(texto, defecto=""):
    suf = " [%s]" % defecto if defecto else ""
    v = input("%s%s: " % (texto, suf)).strip()
    return v or defecto


def resolver_datos(cfg, args, interactivo, sesion_defecto):
    """Argumentos > lo que se ingresa al adquirir > config.json."""
    datos = {}
    campos = [("expediente", "Referencia (expediente / caso / incidente)", "expediente"),
              ("descripcion", "Descripcion breve (opcional)", "descripcion"),
              ("solicitante", "Solicitante (opcional)", "solicitante"),
              ("operador", "Operador", "operador"),
              ("cargo", "Cargo del operador", "cargo_operador"), ("lugar", "Lugar de adquisicion", "lugar")]
    if interactivo and not all(getattr(args, c[0], None) is not None for c in campos):
        print("\nDatos de la adquisicion (ENTER conserva el valor de config.json entre corchetes):")
    for clave, etiqueta, ckey in campos:
        v = getattr(args, clave, None)
        if v is None:
            v = pedir(etiqueta, cfg.get(ckey, "")) if interactivo else cfg.get(ckey, "")
        datos[clave] = v
    s = getattr(args, "sesion", None)
    if s is None:
        if interactivo:
            s = "si" if es_si(pedir("Se utiliza una sesion iniciada previamente (login manual)? (s/n)",
                                    "s" if sesion_defecto else "n")) else "no"
        else:
            s = "si" if sesion_defecto else "no"
    datos["sesion"] = (s == "si")
    return datos


def _decidir_limpieza(cfg, args, interactivo, datos):
    if getattr(args, "limpiar_perfil", False) or cfg.get("limpiar_perfil_al_terminar"):
        return True
    if interactivo and datos.get("sesion"):
        return es_si(pedir("Eliminar los datos de sesion del perfil de Chromium al terminar? (s/n)", "n"))
    return False


def aplicar_overrides(cfg, args):
    if getattr(args, "scrolls", None) is not None:
        cfg["scrolls"] = args.scrolls
    if getattr(args, "espera_scroll", None) is not None:
        cfg["espera_scroll_ms"] = args.espera_scroll
    if getattr(args, "salida", None):
        cfg["carpeta_salida"] = args.salida
    if getattr(args, "formato_informe", None):
        cfg["formato_informe"] = args.formato_informe
    if getattr(args, "formato_acta", None):
        cfg["formato_acta"] = args.formato_acta


def construir_parser():
    ap = argparse.ArgumentParser(prog="collector.py", description="%s v%s - captura web pericial" % (NOMBRE, VERSION))
    ap.add_argument("--config", help="ruta de config.json (por defecto, junto a collector.py)")
    ap.add_argument("--verificar-python", action="store_true", help="sale con 0 si Python es 3.9+ de 64 bits")
    sub = ap.add_subparsers(dest="comando")

    def comunes(p):
        p.add_argument("--descripcion", help="descripcion breve del caso o actuacion")
        p.add_argument("--solicitante", help="quien solicita la adquisicion")
        p.add_argument("--expediente", "--referencia", dest="expediente", help="referencia: expediente, caso, incidente, ticket..."); p.add_argument("--operador"); p.add_argument("--cargo"); p.add_argument("--lugar")
        p.add_argument("--sesion", choices=["si", "no"], help="se uso una sesion iniciada manualmente")
        p.add_argument("--salida", help="carpeta de salida")
        p.add_argument("--scrolls", type=int); p.add_argument("--espera-scroll", type=int, dest="espera_scroll")
        p.add_argument("--formato-informe", choices=["pdf", "html", "ambos"], dest="formato_informe")
        p.add_argument("--formato-acta", choices=["pdf", "html", "ambos"], dest="formato_acta")
        p.add_argument("--no-interactivo", action="store_true", dest="no_interactivo")
        p.add_argument("--limpiar-perfil", action="store_true", dest="limpiar_perfil",
                       help="al terminar, eliminar los datos de sesion del perfil dedicado de Chromium")

    a = sub.add_parser("adquirir", help="captura una o varias URLs (Chromium sin ventana)")
    a.add_argument("--url", action="append"); a.add_argument("--lista", action="append", help="archivo .txt con URLs")
    comunes(a)
    s = sub.add_parser("asistida", help="Chromium visible: el operador navega y se captura la pagina actual")
    s.add_argument("--url", action="append", help="URL inicial opcional")
    s.add_argument("--prueba-auto", type=float, dest="prueba_auto", help=argparse.SUPPRESS)
    s.add_argument("--lista", action="append", help=argparse.SUPPRESS)
    comunes(s)
    lm = sub.add_parser("limpiar", help="elimina los datos de sesion guardados en el perfil dedicado de Chromium")
    lm.add_argument("--confirmar", action="store_true", help="no pedir confirmacion (uso no interactivo)")
    l = sub.add_parser("sesion", help="abre Chromium visible con el perfil dedicado para iniciar sesion a mano")
    l.add_argument("--url"); l.add_argument("--prueba-auto", type=float, dest="prueba_auto", help=argparse.SUPPRESS)
    return ap


def _ejecutar_comando(args, cfg):
    interactivo = sys.stdin is not None and sys.stdin.isatty() and not getattr(args, "no_interactivo", False)
    if args.comando == "limpiar":
        return comando_limpiar(cfg, args, interactivo)
    if args.comando == "sesion":
        sesion_manual(cfg, prueba_auto=args.prueba_auto, url_inicial=normalizar_url(args.url) if args.url else "")
        return 0
    asistida = args.comando == "asistida"
    urls = reunir_urls(args, interactivo and not asistida)
    if not urls and not asistida:
        print("No hay URLs validas para capturar.")
        return 2
    datos = resolver_datos(cfg, args, interactivo, sesion_defecto=asistida)
    inf = ejecutar_adquisicion(
        cfg, urls, datos, "asistida" if asistida else "url", usar_perfil=asistida or datos["sesion"],
        url_inicial=urls[0] if (asistida and urls) else "", prueba_auto=getattr(args, "prueba_auto", None),
        limpiar_perfil=_decidir_limpieza(cfg, args, interactivo, datos))
    return codigo_salida(inf)


def main(argv=None):
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass  # consola que no permite cambiar la codificacion: se sigue con la actual
    ap = construir_parser()
    args = ap.parse_args(argv)
    if args.verificar_python:
        return 0 if (sys.version_info >= (3, 9) and struct.calcsize("P") * 8 == 64) else 1
    if not args.comando:
        ap.print_help()
        return 2
    try:
        cfg, avisos = cargar_config(args.config)
        for m in avisos:
            print("AVISO:", m)
        aplicar_overrides(cfg, args)
        return _ejecutar_comando(args, cfg)
    except KeyboardInterrupt:
        print("\nInterrumpido por el operador.")
        return 130
    except ErrorConfig as e:
        print("ERROR de configuracion:", e)
        return 2
    except ImportError as e:
        print("ERROR: falta una dependencia (%s). Ejecute ejecutar.bat para instalarla." % e)
        return 1
    except Exception as e:  # ultima red: mensaje claro en vez de un traceback crudo
        print("ERROR inesperado: %s" % desc_error(e))
        print("Si hay una carpeta de adquisicion, revise su registro_acciones.txt / registro_cierre.txt.")
        return 1


if __name__ == "__main__":
    sys.exit(main())

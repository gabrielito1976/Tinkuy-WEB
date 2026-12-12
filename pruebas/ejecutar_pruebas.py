# -*- coding: utf-8 -*-
"""
Bateria de pruebas de Tinkuy Web contra paginas simuladas locales (127.0.0.1).
Uso:  python pruebas/ejecutar_pruebas.py [grupo ...]
Grupos: basicas, medios, estructurados, errores, perfil, asistida, plantillas, unidad
Sin argumentos ejecuta todos. Requiere: playwright instalado + chromium, ffmpeg (para generar videos de prueba).
"""
import builtins
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(AQUI))
import collector  # noqa: E402
import servidor_prueba as sp  # noqa: E402

TMP = Path(tempfile.gettempdir()) / "tinkuy_pruebas"
RESULTADOS = []
SRV, PORT = sp.iniciar_servidor()
NTP, NTP_PORT = sp.iniciar_ntp_falso(2.5)
BASE = "http://127.0.0.1:%d" % PORT


def ok(nombre, cond, detalle=""):
    RESULTADOS.append((nombre, bool(cond), detalle))
    print(("  [OK]   " if cond else "  [FALLA] ") + nombre + ((" -> " + str(detalle)) if (detalle and not cond) else ""))


def cfg_prueba(**over):
    c = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
    c.update({"ntp_servidores": ["127.0.0.1:1"], "http_date_urls": [BASE + "/"], "ip_publica_urls": [],
              "espera_inicial_ms": 800, "espera_final_ms": 500, "espera_scroll_ms": 300, "scrolls": 12,
              "carpeta_salida": str(TMP / "salida"), "carpeta_perfil": str(TMP / "perfil")})
    c.update(over)
    ruta = TMP / ("cfg_%d.json" % int(time.time() * 1000))
    ruta.write_text(json.dumps(c), encoding="utf-8")
    return ruta


def adquirir(urls, cfg=None, extra=None, comando="adquirir", datos=True):
    """Ejecuta collector.main y devuelve la carpeta generada."""
    antes = set((TMP / "salida").glob("ADQ_*")) if (TMP / "salida").exists() else set()
    args = ["--config", str(cfg or cfg_prueba()), comando, "--no-interactivo"]
    if datos:
        args += ["--expediente", "EXP-PRUEBA/2026", "--operador", "Operador Prueba", "--cargo", "Perito informatico forense",
                 "--lugar", "Santa Fe"]
    for u in urls:
        args += ["--url", u]
    args += extra or []
    rc = collector.main(args)
    nuevas = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)
    assert nuevas, "no se creo carpeta (rc=%s)" % rc
    return nuevas[-1]


def leer_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def pdf_texto(p):
    return subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True).stdout


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verificar_integridad(carpeta, etiqueta):
    man = leer_json(carpeta / "manifest.json")
    malos = [a["ruta"] for a in man["archivos"] if not (carpeta / a["ruta"]).exists() or sha(carpeta / a["ruta"]) != a["sha256"]]
    ok(etiqueta + ": manifest.json - todos los hashes coinciden (%d archivos)" % man["cantidad_archivos"], not malos, malos[:3])
    todos = {p.relative_to(carpeta).as_posix() for p in carpeta.rglob("*") if p.is_file()}
    faltan = todos - {a["ruta"] for a in man["archivos"]} - {"manifest.json", "SHA256SUMS.txt", "registro_cierre.txt", "acta.html", "acta.pdf"}
    ok(etiqueta + ": el manifiesto cubre todos los archivos (salvo los excluidos por construccion)", not faltan, sorted(faltan)[:3])
    sums = {}
    for l in (carpeta / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        h, r = l.split(" *", 1)
        sums[r] = h
    malos = [r for r, h in sums.items() if sha(carpeta / r) != h]
    ok(etiqueta + ": SHA256SUMS.txt valido (%d archivos) y cubre el paquete" % len(sums),
       not malos and set(sums) == todos - {"SHA256SUMS.txt"}, malos[:3])
    mh = sha(carpeta / "manifest.json")
    acta = (carpeta / "acta.html").read_text(encoding="utf-8") if (carpeta / "acta.html").exists() else ""
    ok(etiqueta + ": el hash del manifiesto figura en el acta", mh in acta)
    return man


def grupo_basicas():
    print("\n== BASICAS: carga diferida, archivos, integridad, reloj, pie ==")
    c = adquirir([BASE + "/lazy"])
    for f in ["captura_pantalla_completa.png", "pagina.pdf", "dom_renderizado.html", "texto_visible.txt", "grabacion_sesion.webm",
              "har_completo_RESERVADO.har", "har_sanitizado.har", "manifest.json", "SHA256SUMS.txt", "registro_acciones.txt",
              "informe.html", "informe.pdf", "acta.html", "acta.pdf", "visor_publicacion.html", "entorno.json", "control_reloj.json"]:
        ok("archivo presente: " + f, (c / f).exists() and (c / f).stat().st_size > 0)
    ok("la carpeta lleva fecha UTC en el nombre", c.name.startswith("ADQ_") and c.name[4:20].endswith("Z"), c.name)
    imgs = list((c / "recursos" / "imagenes").glob("*"))
    lazy = [i for i in imgs if "lazy_" in i.name]
    ok("carga diferida: se recuperaron las 8 imagenes cargadas por scroll (IntersectionObserver)", len(lazy) == 8, len(lazy))
    ok("carga diferida: 8 imagenes loading=lazy nativas", len([i for i in imgs if "nativo_" in i.name]) == 8)
    png = (c / "captura_pantalla_completa.png").read_bytes()
    ok("la captura es PNG de pagina completa (alto > 3000 px)", png[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[20:24], "big") > 3000)
    verificar_integridad(c, "basicas")
    r = leer_json(c / "control_reloj.json")
    ok("reloj: con NTP bloqueado usa la cabecera HTTP Date (+/- 1 s) y lo aclara",
       r["metodo"] == "HTTP_DATE" and "1 s" in r["precision"] and abs(r["diferencia_segundos"]) < 2.5, r)
    ok("reloj: informa 'hora del servidor menos hora del equipo'", "servidor menos hora del equipo" in r["convencion"])
    env = leer_json(c / "entorno.json")
    ok("entorno: version de Playwright por importlib.metadata", env["playwright"][0].isdigit(), env["playwright"])
    ok("entorno: Python 64 bits, SO, equipo y User-Agent", "64 bits" in env["python"] and env["sistema_operativo"] and env["equipo"] and "Chrome" in env["user_agent"])
    dt = leer_json(c / "datos_tecnicos.json")
    ok("DNS resuelto y registrado", dt["dns"]["direcciones"] == ["127.0.0.1"])
    ok("TLS: en HTTP se indica que no aplica", "No aplica" in dt["tls"].get("nota", ""))
    log = (c / "registro_acciones.txt").read_text(encoding="utf-8")
    ok("registro_acciones.txt con hora UTC en cada linea", all(l[:4].isdigit() and "Z [" in l[:30] for l in log.splitlines()))
    ok("registro cierre existe y el principal se congela antes del manifiesto", "Cierre del registro" in log and (c / "registro_cierre.txt").exists())
    inf = (c / "informe.html").read_text(encoding="utf-8")
    acta = (c / "acta.html").read_text(encoding="utf-8")
    pie = "Tinkuy WEB v1.0 - Gabriel Dellavitta 2026"
    ok("pie en los HTML: al final del documento", inf.rstrip().endswith("</html>") and inf.rfind(pie) > inf.rfind("Aclaraciones") and acta.rfind(pie) > acta.rfind("Aclaraciones"))
    for f in ("informe.pdf", "acta.pdf"):
        t = pdf_texto(c / f)
        paginas = int(subprocess.run(["pdfinfo", str(c / f)], capture_output=True, text=True).stdout.split("Pages:")[1].split()[0])
        ok("pie en %s: en cada hoja con 'Página X de Y' (%d hojas)" % (f, paginas), t.count(pie) == paginas and ("Página %d de %d" % (paginas, paginas)) in t, (t.count(pie), paginas))
    ok("acta: aclara contenido dinamico y limites (sin eludir controles)", "contenido web es dinamico" in acta and "no elude controles de acceso" in acta)
    ok("sin organismo/dependencia: no queda encabezado", "<header" not in inf and "<header" not in acta)
    vis = (c / "visor_publicacion.html").read_text(encoding="utf-8")
    ok("visor: aclara que es presentacion derivada y que la evidencia original esta en la carpeta",
       "Presentacion derivada" in vis and "evidencia original esta en los archivos de la carpeta" in vis)
    ok("visor: muestra el hash de la captura", sha(c / "captura_pantalla_completa.png") in vis)
    # sin scroll: las imagenes diferidas NO se cargan (demuestra que el scroll es el que las dispara)
    c0 = adquirir([BASE + "/lazy"], cfg_prueba(scrolls=0))
    l0 = [i for i in (c0 / "recursos" / "imagenes").glob("*") if "lazy_" in i.name]
    ok("scroll configurable: con scrolls=0 solo cargan las imagenes iniciales (%d < 8)" % len(l0), len(l0) < 8)
    # fsync por linea
    d = TMP / "fsync"; d.mkdir(parents=True, exist_ok=True)
    lg = collector.Registro(d / "r.txt"); lg.info("linea de prueba")
    ok("registro: la linea esta en disco sin cerrar el archivo", "linea de prueba" in (d / "r.txt").read_text(encoding="utf-8"))
    lg.cerrar()


def grupo_medios():
    print("\n== MEDIOS: video en fragmentos completo e incompleto ==")
    c = adquirir([BASE + "/video"])
    rec = leer_json(c / "recursos" / "recursos.json")
    v = rec["videos"]
    ok("video: se detecto 1 recurso de video", len(v) == 1, len(v))
    if v:
        v = v[0]
        ok("video completo: reensamblado desde %s respuestas parciales (206)" % v.get("n_respuestas"), v["completo"] and v["n_respuestas"] > 1, v)
        ok("video completo: igual byte a byte y por SHA-256 al original del servidor", v["sha256"] == sha(sp.VIDEO_CORTO) and (c / v["archivo"]).read_bytes() == Path(sp.VIDEO_CORTO).read_bytes())
        ok("video completo: estado COMPLETO y sin tramos faltantes", v["estado"] == "COMPLETO" and not v["rangos_faltantes"])
    inf = (c / "informe.html").read_text(encoding="utf-8")
    ok("informe marca el video como COMPLETO", "COMPLETO" in inf)
    verificar_integridad(c, "video")
    c2 = adquirir([BASE + "/video-parcial"])
    v = leer_json(c2 / "recursos" / "recursos.json")["videos"]
    ok("video parcial: detectado y marcado INCOMPLETO", len(v) == 1 and not v[0]["completo"] and v[0]["estado"] == "INCOMPLETO", v)
    if v:
        v = v[0]
        ok("video parcial: hay tramos faltantes informados", bool(v["rangos_faltantes"]) and v["total_declarado"] == Path(sp.VIDEO_LARGO).stat().st_size, v["rangos_faltantes"][:2])
        ok("video parcial: los fragmentos se conservan por separado con hash", v["fragmentos"] and all((c2 / f["archivo"]).exists() and sha(c2 / f["archivo"]) == f["sha256"] for f in v["fragmentos"]))
        orig = Path(sp.VIDEO_LARGO).read_bytes()
        ok("video parcial: no se inventan bytes (cada fragmento coincide con el original)",
           all((c2 / f["archivo"]).read_bytes() == orig[f["ini"]:f["fin"] + 1] for f in v["fragmentos"]))
        ok("video parcial: el nombre incluye _INCOMPLETO", (not v["archivo"]) or "_INCOMPLETO" in v["archivo"], v["archivo"])
    ok("informe y visor marcan INCOMPLETO", "INCOMPLETO" in (c2 / "informe.html").read_text(encoding="utf-8") and "INCOMPLETO" in (c2 / "visor_publicacion.html").read_text(encoding="utf-8"))


def grupo_estructurados():
    print("\n== ESTRUCTURADOS: JSON embebido y de red; solo datos de la pagina pedida ==")
    c = adquirir([BASE + "/pub/abc123"])
    ind = leer_json(c / "datos_estructurados" / "indice_datos_estructurados.json")
    acept = ind["aceptados"]
    origenes = " ".join(a["origen"] for a in acept)
    ok("acepta ld+json de la pagina", "script#" in origenes and any("ld+json" in str(a) or "script" in a["origen"] for a in acept))
    ok("acepta __NEXT_DATA__", "__NEXT_DATA__" in origenes, origenes)
    ok("acepta asignacion JS (window.__STATE__)", sum(1 for a in acept if a["origen"].startswith("embebido")) >= 3, origenes)
    ok("acepta la respuesta de red /api/pub/abc123", "red:" + BASE + "/api/pub/abc123" in origenes)
    desc = " ".join(d["origen"] for d in ind["descartados"])
    ok("descarta /api/related (otra publicacion)", "/api/related" in desc, desc)
    ok("descarta el ld+json de la organizacion (no es de la pagina)", any("script#" in d["origen"] for d in ind["descartados"]))
    orig = sorted(p.name for p in (c / "datos_estructurados" / "imagenes_originales").glob("*"))
    ok("descarga las 5 imagenes originales de la publicacion (%s)" % orig, len([o for o in orig if "orig_abc123_" in o]) == 5, orig)
    ok("NO descarga imagenes de la publicacion relacionada (zzz999)", not any("zzz999" in o for o in orig) and not any("zzz999" in i["url"] for i in ind["imagenes"]))
    ok("las imagenes originales tienen hash coincidente", all(sha(c / i["archivo"]) == i["sha256"] for i in ind["imagenes"] if i.get("archivo")))
    estados = {i["estado"] for i in ind["imagenes"]}
    ok("estados de imagenes registrados (%s)" % sorted(estados), "DESCARGADA" in estados)
    verificar_integridad(c, "estructurados")
    ok("informe lista los datos estructurados", "Datos estructurados" in (c / "informe.html").read_text(encoding="utf-8"))


def grupo_errores():
    print("\n== ERRORES: falta de red, pagina sin imagenes, 403, lista mixta ==")
    c = adquirir(["http://127.0.0.1:1/", BASE + "/sin-imagenes", BASE + "/estatus/403"])
    subs = sorted(p.name for p in c.iterdir() if p.is_dir() and p.name.startswith("url_"))
    ok("varias URLs: una subcarpeta por URL (%s)" % subs, len(subs) == 3, subs)
    ok("cada URL tiene su propio registro_acciones.txt", all((c / s / "registro_acciones.txt").exists() for s in subs))
    l1 = (c / subs[0] / "registro_acciones.txt").read_text(encoding="utf-8")
    l2 = (c / subs[1] / "registro_acciones.txt").read_text(encoding="utf-8")
    ok("los registros individuales no se mezclan", "127.0.0.1:1/" in l1 and "sin-imagenes" not in l1 and "sin-imagenes" in l2)
    glob = (c / "registro_acciones.txt").read_text(encoding="utf-8")
    ok("el registro global contiene las tres URLs", all(k in glob for k in ("127.0.0.1:1/", "sin-imagenes", "estatus/403")))
    d0 = leer_json(c / subs[0] / "datos_tecnicos.json")
    ok("falta de red: URL 1 FALLIDA, registrada y sin abortar", d0["estado"] == "FALLIDA" and "Fallo la navegacion" in l1, d0["estado"])
    d1 = leer_json(c / subs[1] / "datos_tecnicos.json")
    ok("la URL 2 se capturo COMPLETA pese al fallo de la 1", d1["estado"] == "COMPLETA", d1["estado"])
    rec = leer_json(c / subs[1] / "recursos" / "recursos.json")
    ok("pagina sin imagenes: 0 imagenes, 0 videos, sin errores", not rec["imagenes"] and not rec["videos"])
    ok("pagina sin imagenes: el visor lo indica", "no cargo imagenes" in (c / subs[1] / "visor_publicacion.html").read_text(encoding="utf-8"))
    ok("texto visible conserva acentos", "camion" in (c / subs[1] / "texto_visible.txt").read_text(encoding="utf-8"))
    d2 = leer_json(c / subs[2] / "datos_tecnicos.json")
    ok("HTTP 403: se documenta sin eludir", d2["http_status"] == 403 and any("no se eludio" in o for o in d2["observaciones"]), d2["observaciones"])
    ok("falla de la URL 1: el acta y el informe se generan igual", (c / "acta.pdf").exists() and (c / "informe.pdf").exists())
    verificar_integridad(c, "errores")
    # manifiesto global incluye subcarpetas
    man = leer_json(c / "manifest.json")
    ok("manifiesto incluye archivos de las subcarpetas", any(a["ruta"].startswith(subs[1] + "/") for a in man["archivos"]))
    ok("manifiesto marca el HAR completo como reservado", any(a["reservado"] for a in man["archivos"]))
    # fallo de un paso interno no aborta: forzamos error en el PDF
    c2 = None
    import playwright.sync_api as pws
    real_pdf = pws.Page.pdf

    def pdf_roto(self, *a, **k):
        raise RuntimeError("fallo simulado de pdf")
    pws.Page.pdf = pdf_roto
    try:
        c2 = adquirir([BASE + "/sin-imagenes"], cfg_prueba(formato_informe="html", formato_acta="html"))
    finally:
        pws.Page.pdf = real_pdf
    dt = leer_json(c2 / "datos_tecnicos.json")
    paso_pdf = [p for p in dt["pasos"] if p["nombre"] == "PDF de la pagina"][0]
    ok("si falla un paso (PDF simulado) se registra y se continua", (not paso_pdf["ok"]) and dt["estado"] == "PARCIAL" and (c2 / "captura_pantalla_completa.png").exists() and (c2 / "dom_renderizado.html").exists())
    ok("el fallo consta en el registro con ERROR", "[ERROR] Paso 'PDF de la pagina' fallo" in (c2 / "registro_acciones.txt").read_text(encoding="utf-8"))
    # NTP local
    c3 = adquirir([BASE + "/sin-imagenes"], cfg_prueba(ntp_servidores=["127.0.0.1:1", "127.0.0.1:%d" % NTP_PORT]))
    r = leer_json(c3 / "control_reloj.json")
    ok("NTP: respuesta del servidor falso, diferencia ~ +2.5 s (servidor - equipo)", r["metodo"] == "NTP" and abs(r["diferencia_segundos"] - 2.5) < 0.3, r.get("diferencia_segundos"))
    ok("NTP: se registran los intentos fallidos previos", r["intentos"][0]["resultado"] == "FALLO" and r["intentos"][1]["resultado"] == "OK")
    ok("NTP: el informe expresa el signo de la diferencia", "+2." in (c3 / "informe.html").read_text(encoding="utf-8"))
    # sin NINGUNA via de reloj
    c4 = adquirir([BASE + "/sin-imagenes"], cfg_prueba(http_date_urls=["http://127.0.0.1:1"]))
    r = leer_json(c4 / "control_reloj.json")
    ok("sin NTP ni HTTP: se informa 'no disponible' sin abortar", r["metodo"] == "NO_DISPONIBLE" and r["diferencia_segundos"] is None and (c4 / "acta.pdf").exists())
    # lista desde .txt
    lista = TMP / "urls.txt"
    lista.write_text("# comentario\n%s/sin-imagenes\n\n%s/pub/abc123\n%s/sin-imagenes\n" % (BASE, BASE, BASE), encoding="utf-8")
    c5 = adquirir([], extra=["--lista", str(lista)])
    subs5 = [p.name for p in c5.iterdir() if p.is_dir() and p.name.startswith("url_")]
    ok("lista .txt: ignora comentarios, vacias y duplicadas (2 URLs)", len(subs5) == 2, subs5)


def grupo_perfil():
    print("\n== PERFIL PERSISTENTE / HAR SANITIZADO / SESION ==")
    cf = cfg_prueba()
    collector.main(["--config", str(cf), "sesion", "--url", BASE + "/set-cookie", "--prueba-auto", "2"])
    c = adquirir([BASE + "/echo-cookie"], cf, ["--sesion", "si"])
    t = (c / "texto_visible.txt").read_text(encoding="utf-8")
    ok("perfil dedicado: la cookie de la 'sesion manual' esta presente en la adquisicion", "VALOR_PERSISTENTE" in t, t)
    acta = (c / "acta.html").read_text(encoding="utf-8")
    ok("acta asienta que se uso sesion iniciada", "<b>SI.</b>" in acta and "nunca maneja ni almacena credenciales" in acta)
    c2 = adquirir([BASE + "/echo-cookie"], cf, ["--sesion", "no"])
    # sin --sesion no se usa el perfil: contexto limpio
    t2 = (c2 / "texto_visible.txt").read_text(encoding="utf-8")
    ok("sin sesion: contexto limpio (no usa el perfil)", "VALOR_PERSISTENTE" not in t2, t2)
    ok("acta asienta que NO hubo sesion", "<b>NO.</b>" in (c2 / "acta.html").read_text(encoding="utf-8"))
    # HAR
    c3 = adquirir([BASE + "/form"])
    full = (c3 / "har_completo_RESERVADO.har").read_text(encoding="utf-8")
    san = (c3 / "har_sanitizado.har").read_text(encoding="utf-8")
    secretos = ["SECRETPASS", "SECRETTOKEN999", "SECRETCOOKIE123", "SECRETQUERY555", "SECRETACCESS777", "SECRETCSRF"]
    presentes_full = [s for s in secretos if s in full]
    ok("(control) el HAR completo conserva los datos tal cual: %s" % presentes_full, len(presentes_full) >= 4)
    filtrados = [s for s in secretos if s in san]
    ok("HAR sanitizado: no contiene ningun secreto %s" % filtrados, not filtrados, filtrados)
    ok("HAR sanitizado: conserva estructura (entradas) y marca [REDACTADO]", "[REDACTADO]" in san and json.loads(san)["log"]["entries"])
    ok("HAR sanitizado (modo omitir): cuerpos omitidos con SHA-256 del original", "Cuerpo omitido" in san and "SHA-256 del cuerpo original" in san)
    ent = json.loads(san)["log"]["entries"]
    ok("HAR sanitizado: cabeceras Authorization/Cookie redactadas y token de la URL redactado",
       all(h["value"] == "[REDACTADO]" for e in ent for h in e["request"]["headers"] if h["name"].lower() in ("authorization", "cookie")) and "SECRETQUERY555" not in san)
    log = (c3 / "registro_acciones.txt").read_text(encoding="utf-8")
    ok("se advierte el envio de contrasena y se trata el HAR completo como reservado", "ADVERTENCIA" in log and "RESERVADO" in log)
    inf = (c3 / "informe.html").read_text(encoding="utf-8")
    ok("el visor NO enlaza ni expone el HAR completo como contenido (solo lo lista como reservado)", "RESERVADO" in (c3 / "visor_publicacion.html").read_text(encoding="utf-8") and "href=\"har_completo_RESERVADO.har\"" not in (c3 / "visor_publicacion.html").read_text(encoding="utf-8"))
    ok("el informe marca el HAR completo como RESERVADO", "RESERVADO" in inf)


def grupo_asistida():
    print("\n== ASISTIDA: Chromium sin ventana (auto) y Chromium VISIBLE bajo xvfb ==")
    cf = cfg_prueba()
    c = adquirir([BASE + "/pub/abc123"], cf, ["--prueba-auto", "3", "--sesion", "si"], comando="asistida")
    d = leer_json(c / "datos_tecnicos.json")
    ok("asistida (sin ventana): captura la pagina actual", d["modo"] == "asistida" and d["estado"] in ("COMPLETA", "PARCIAL") and (c / "captura_pantalla_completa.png").exists(), d["estado"])
    ok("asistida: acta indica modo asistido y sesion", "Captura asistida" in (c / "acta.html").read_text(encoding="utf-8") and "<b>SI.</b>" in (c / "acta.html").read_text(encoding="utf-8"))
    ok("asistida: HAR, video y estructurados presentes", all((c / f).exists() for f in ("har_completo_RESERVADO.har", "har_sanitizado.har", "grabacion_sesion.webm")) and (c / "datos_estructurados").exists())
    verificar_integridad(c, "asistida")
    if shutil.which("xvfb-run"):
        antes = set((TMP / "salida").glob("ADQ_*"))
        env = dict(os.environ, TINKUY_PRUEBA_VISIBLE="1")
        p = subprocess.run(["xvfb-run", "-a", sys.executable, str(RAIZ / "collector.py"), "--config", str(cf), "asistida", "--no-interactivo",
                            "--url", BASE + "/lazy", "--prueba-auto", "4", "--sesion", "si", "--operador", "Op", "--cargo", "Perito",
                            "--lugar", "Lab", "--expediente", "VIS-1"], capture_output=True, text=True, env=env, timeout=200)
        nuevas = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)
        ok("visible (xvfb): la ejecucion termina bien", p.returncode == 0 and nuevas, (p.returncode, p.stderr[-300:]))
        if nuevas:
            c = nuevas[-1]
            log = (c / "registro_acciones.txt").read_text(encoding="utf-8")
            ok("visible (xvfb): se lanzo Chromium VISIBLE", "VISIBLE" in log)
            ok("visible: captura de pantalla, DOM y texto", all((c / f).exists() for f in ("captura_pantalla_completa.png", "dom_renderizado.html", "texto_visible.txt")))
            ok("visible: pagina.pdf generado (Chromium %s lo permite en modo visible)" % "158", (c / "pagina.pdf").exists() and "PDF de la pagina guardado" in log)
            ok("visible: HAR y video de la sesion", (c / "har_completo_RESERVADO.har").exists() and (c / "grabacion_sesion.webm").exists())
            verificar_integridad(c, "visible")
        antes = set((TMP / "salida").glob("ADQ_*"))
        p = subprocess.run(["xvfb-run", "-a", sys.executable, str(AQUI / "prueba_respaldo_pdf.py"), str(cf), BASE + "/sin-imagenes"],
                           capture_output=True, text=True, env=env, timeout=200)
        nuevas = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)
        ok("respaldo PDF forzado (fallo simulado en visible): termina con codigo 3 (URL PARCIAL: un paso fallo pero el respaldo genero el PDF)", p.returncode == 3 and nuevas, (p.returncode, p.stderr[-300:]))
        if nuevas:
            c = nuevas[-1]
            log = (c / "registro_acciones.txt").read_text(encoding="utf-8")
            ok("respaldo PDF: se registra el error del paso y se genera el PDF por segunda carga", "[ERROR] Paso 'PDF de la pagina' fallo" in log and (c / "pagina.pdf").exists() and "segunda carga" in log)
            ok("respaldo PDF: queda aclarado en el informe", "SEGUNDA CARGA" in (c / "informe.html").read_text(encoding="utf-8"))
    else:
        ok("visible (xvfb): NO PROBADO (no hay xvfb-run)", False)


def grupo_plantillas():
    print("\n== PLANTILLAS Y FORMATOS ==")
    cf = cfg_prueba(organismo="Organismo de Prueba", dependencia="Dependencia de Prueba", formato_informe="html", formato_acta="pdf",
                    colores={"primario": "#123456", "secundario": "#654321", "fondo": "#ffffff", "texto": "#000000", "acento": "#ff0000"},
                    fuente="Georgia, serif", aclaraciones=["Aclaracion adicional de prueba."], titulo_informe="Titulo personalizado XYZ",
                    pie_pagina="Tinkuy WEB v1.0 - Gabriel Dellavitta 2026")
    c = adquirir([BASE + "/sin-imagenes"], cf)
    ok("formato_informe=html: solo HTML", (c / "informe.html").exists() and not (c / "informe.pdf").exists())
    ok("formato_acta=pdf: solo PDF (sin HTML ni temporales)", (c / "acta.pdf").exists() and not (c / "acta.html").exists() and not list(c.glob("_tmp*")))
    inf = (c / "informe.html").read_text(encoding="utf-8")
    ok("encabezado con organismo y dependencia", "Organismo de Prueba" in inf and "Dependencia de Prueba" in inf and "<header" in inf)
    ok("colores, fuente, titulo y aclaraciones desde config.json", "#123456" in inf and "Georgia" in inf and "Titulo personalizado XYZ" in inf and "Aclaracion adicional de prueba." in inf)
    ok("acta PDF: contiene organismo y el pie en cada hoja", "Organismo de Prueba" in pdf_texto(c / "acta.pdf") and "Página 1 de" in pdf_texto(c / "acta.pdf"))
    ok("los datos al adquirir prevalecen (operador/expediente/lugar)", "Operador Prueba" in inf and "EXP-PRUEBA/2026" in inf and "Santa Fe" in inf)
    # solo dependencia vacia
    cf2 = cfg_prueba(organismo="Solo Organismo", dependencia="", formato_acta="html", formato_informe="html")
    c2 = adquirir([BASE + "/sin-imagenes"], cf2)
    i2 = (c2 / "informe.html").read_text(encoding="utf-8")
    ok("dependencia vacia: no deja texto ni elemento vacio", "Solo Organismo" in i2 and 'class="dep"' not in i2)
    # operador desde config si no se pasa (modo no interactivo)
    cf3 = cfg_prueba(operador="Operador de Config", cargo_operador="Cargo de Config", lugar="Lugar de Config", expediente="EXP-CONFIG", formato_acta="html", formato_informe="html")
    c3 = adquirir([BASE + "/sin-imagenes"], cf3, datos=False)
    ok("sin argumentos se usa config.json", "Operador de Config" in (c3 / "informe.html").read_text(encoding="utf-8") and "EXP-CONFIG" in c3.name)
    # plantilla editable: cambiar y re-renderizar
    t = RAIZ / "templates" / "informe.html.j2"
    orig = t.read_text(encoding="utf-8")
    try:
        t.write_text(orig.replace("<h1>{{ titulo_informe }}</h1>", "<h1>PLANTILLA EDITADA {{ titulo_informe }}</h1>"), encoding="utf-8")
        c4 = adquirir([BASE + "/sin-imagenes"], cfg_prueba(formato_acta="html", formato_informe="html"))
        ok("las plantillas Jinja2 se pueden editar y se usan", "PLANTILLA EDITADA" in (c4 / "informe.html").read_text(encoding="utf-8"))
        t.write_text("{% for %}", encoding="utf-8")  # plantilla rota
        c5 = adquirir([BASE + "/sin-imagenes"], cfg_prueba(formato_acta="html", formato_informe="html"))
        ok("plantilla de informe rota: se registra el error y la adquisicion termina (acta y manifiesto igual)", (c5 / "acta.html").exists() and (c5 / "manifest.json").exists() and "No se pudo generar informe" in (c5 / "registro_acciones.txt").read_text(encoding="utf-8"))
    finally:
        t.write_text(orig, encoding="utf-8")


def grupo_limpieza():
    print("\n== LIMPIEZA de datos de sesion del perfil de Chromium ==")
    cf = cfg_prueba()
    cfgd = json.loads(Path(cf).read_text(encoding="utf-8"))
    perfil = Path(cfgd["carpeta_perfil"])
    collector.main(["--config", str(cf), "sesion", "--url", BASE + "/set-cookie", "--prueba-auto", "2"])
    ok("(preparacion) el perfil con la sesion existe y tiene archivos", perfil.exists() and collector.estadisticas_dir(perfil)[0] > 10)
    rc = collector.main(["--config", str(cf), "limpiar", "--no-interactivo"] if False else ["--config", str(cf), "limpiar"])
    ok("sin --confirmar y sin consola interactiva no borra nada", rc == 2 and perfil.exists(), rc)
    # perfil 'en uso' simulado (SingletonLock apuntando a un proceso vivo)
    lock = perfil / "SingletonLock"
    try:
        os.symlink("equipo-%d" % os.getpid(), str(lock))
        rc = collector.main(["--config", str(cf), "limpiar", "--confirmar"])
        ok("si Chromium esta usando el perfil: no borra y lo informa", rc == 1 and perfil.exists())
    finally:
        if os.path.lexists(str(lock)):
            os.unlink(str(lock))
    c0 = adquirir([BASE + "/echo-cookie"], cf, ["--sesion", "si"])
    ok("(antes) la sesion esta en el perfil", "VALOR_PERSISTENTE" in (c0 / "texto_visible.txt").read_text(encoding="utf-8"))
    n, b = collector.estadisticas_dir(perfil)
    rc = collector.main(["--config", str(cf), "limpiar", "--confirmar"])
    ok("limpiar --confirmar: elimina el perfil por completo", rc == 0 and not perfil.exists(), rc)
    reg = (TMP / "salida" / "registro_limpieza.txt").read_text(encoding="utf-8")
    ok("deja constancia en registro_limpieza.txt (UTC, ruta, cantidad) sin volcar contenido", "LIMPIEZA" in reg and "%d archivos" % n in reg and "VALOR_PERSISTENTE" not in reg and "Limpieza COMPLETA" in reg, reg[-300:])
    c1 = adquirir([BASE + "/echo-cookie"], cf, ["--sesion", "si"])
    ok("(despues) la cookie de la sesion ya no esta", "VALOR_PERSISTENTE" not in (c1 / "texto_visible.txt").read_text(encoding="utf-8"))
    rc = collector.main(["--config", str(cf), "limpiar", "--confirmar"])
    ok("limpiar sobre perfil ya limpio: informa que no hay nada y no falla", rc == 0)
    # --limpiar-perfil al terminar una adquisicion con sesion
    collector.main(["--config", str(cf), "sesion", "--url", BASE + "/set-cookie", "--prueba-auto", "2"])
    c2 = adquirir([BASE + "/echo-cookie"], cf, ["--sesion", "si", "--limpiar-perfil"])
    ok("--limpiar-perfil: se usa la sesion en la captura y luego se elimina el perfil", "VALOR_PERSISTENTE" in (c2 / "texto_visible.txt").read_text(encoding="utf-8") and not perfil.exists())
    acta = (c2 / "acta.html").read_text(encoding="utf-8")
    ok("el acta asienta la eliminacion de los datos de sesion", "se eliminaron los datos guardados en el perfil dedicado" in acta)
    ok("el HAR completo (evidencia) no se modifica: sigue en el manifiesto con su hash", verificar_integridad(c2, "limpieza") is not None)
    c3 = adquirir([BASE + "/sin-imagenes"], cf)
    ok("sin sesion ni limpieza el acta no incluye esa fila", "Datos de sesion del navegador" not in (c3 / "acta.html").read_text(encoding="utf-8"))
    # protecciones
    for ruta, motivo in ((str(RAIZ), "carpeta de la herramienta"), ("/", "raiz"), (str(Path.home()), "carpeta de usuario")):
        try:
            collector.validar_dir_perfil(Path(ruta)); rechazo = False
        except ValueError:
            rechazo = True
        ok("proteccion: se niega a borrar %s" % motivo, rechazo)
    ajena = TMP / "no_es_perfil"; ajena.mkdir(exist_ok=True); (ajena / "documento_importante.txt").write_text("no borrar", encoding="utf-8")
    cfa = cfg_prueba(carpeta_perfil=str(ajena))
    rc = collector.main(["--config", str(cfa), "limpiar", "--confirmar"])
    ok("proteccion: carpeta que no parece un perfil de Chromium no se borra", rc == 2 and (ajena / "documento_importante.txt").exists(), rc)


def grupo_neutro():
    print("\n== NEUTRALIDAD: acta y documentos sin ambito presupuesto (judicial, DFIR, administrativo...) ==")
    import re
    base = ["--formato-informe", "html", "--formato-acta", "html", "--operador", "Gabriel", "--cargo", "Analista DFIR", "--lugar", "Santa Fe"]
    palabras = re.compile(r"\b(causa|autos|penal|civil|juzgado|fiscal|fiscalia|tribunal|judicial|caratula|testigo|autoridad|expediente|perito)\b", re.I)

    def run(cfg=None, extra=None):
        args = ["--config", str(cfg or cfg_prueba()), "adquirir", "--no-interactivo", "--url", BASE + "/sin-imagenes", "--sesion", "no"] + base + (extra or [])
        antes = set((TMP / "salida").glob("ADQ_*"))
        collector.main(args)
        c = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)[-1]
        return (c / "acta.html").read_text(encoding="utf-8"), (c / "informe.html").read_text(encoding="utf-8"), (c / "visor_publicacion.html").read_text(encoding="utf-8"), c

    def sin_etiquetas(h):
        h = re.sub(r"<style.*?</style>", " ", h, flags=re.S)
        return re.sub(r"<[^>]+>", " ", h)

    a, i, v, c = run(extra=["--referencia", "IR-2026-014", "--descripcion", "Ransomware en servidor de archivos", "--solicitante", "CSIRT interno"])
    ok("por defecto: apertura neutra 'con referencia a ... (descripcion) ... a solicitud de ...'",
       "con referencia a <b>IR-2026-014</b> (Ransomware en servidor de archivos), a solicitud de <b>CSIRT interno</b>, realiza la adquisicion de contenido web" in a, a[a.find("<p>En"):a.find("<p>En") + 450])
    for nombre, h in (("acta", a), ("informe", i), ("visor", v)):
        hallazgo = palabras.findall(sin_etiquetas(h).replace("IR-2026-014", ""))
        ok("%s: sin vocabulario judicial por defecto %s" % (nombre, hallazgo[:3]), not hallazgo, hallazgo[:3])
    ok("informe: rotulos neutros 'Referencia', 'Descripcion', 'Solicitante'", "<th>Referencia</th><td>IR-2026-014</td>" in i and "<th>Descripcion</th>" in i and "<th>Solicitante</th>" in i)
    ok("visor: rotulo neutro 'Referencia'", "<th>Referencia</th>" in v)
    ok("firma neutra por defecto y cierre neutro", "Conforme / responsable interviniente (si corresponde)" in a and "se da por finalizada la adquisicion" in a)
    ok("el acta mantiene las aclaraciones fijas (contenido dinamico, sin eludir controles, sin credenciales)", "contenido web es dinamico" in a and "no elude controles de acceso" in a and "no maneja ni almacena credenciales" in a)
    ok("el nombre de la carpeta usa la referencia", "IR-2026-014" in c.name, c.name)
    a2, i2, v2, c2 = run(extra=[])
    ok("sin referencia, descripcion ni solicitante: la frase no deja huecos ni rotulos vacios", ", con referencia" not in a2 and "a solicitud" not in a2 and "<th>Referencia</th>" not in i2)
    a3, i3, v3, c3 = run(extra=["--descripcion", "Solo descripcion"])
    ok("solo descripcion: se usa como referencia en la frase", "con referencia a <b>Solo descripcion</b>" in a3)
    # DFIR por config
    cf = cfg_prueba(titulo_acta="Acta de adquisicion de evidencia digital - Respuesta a incidentes", etiqueta_expediente="Incidente", marco_acta="en el marco del incidente",
                    rotulo_solicitante="Responsable del servicio afectado", firmantes_acta=["Analista DFIR", "Responsable del servicio afectado"],
                    texto_cierre_acta="Se cierra la adquisicion y se firma de conformidad.")
    a4, i4, v4, c4 = run(cf, ["--referencia", "INC-0042", "--solicitante", "Mesa de ayuda"])
    ok("DFIR por config: titulo, marco, rotulos, firmas y cierre propios", "Acta de adquisicion de evidencia digital - Respuesta a incidentes" in a4 and "en el marco del incidente <b>INC-0042</b>" in a4 and "<th>Incidente</th>" in i4 and "<th>Responsable del servicio afectado</th>" in i4 and a4.count('class="firma"') == 3 and "Se cierra la adquisicion y se firma de conformidad." in a4)
    cf2 = cfg_prueba(texto_apertura_acta="Se deja constancia de que {operador} ({cargo}) adquirio contenido web en {lugar}. {rotulo}: {referencia}. Detalle: {descripcion}. Pidio: {solicitante}. Con {herramienta}. {inexistente}")
    a5, i5, v5, c5 = run(cf2, ["--referencia", "R-7", "--descripcion", "Phishing", "--solicitante", "SOC"])
    ok("texto_apertura_acta con marcadores {referencia} {descripcion} {solicitante} ...", "Se deja constancia de que Gabriel (Analista DFIR) adquirio contenido web en Santa Fe. Referencia: R-7. Detalle: Phishing. Pidio: SOC. Con Tinkuy Web v1.0. {inexistente}" in a5, a5[a5.find("<p>"):a5.find("<p>") + 260])
    a6, i6, v6, c6 = run(cfg_prueba(texto_apertura_acta="Texto con <b>HTML</b> & llaves {"))
    ok("apertura con HTML/llaves sueltas: se escapa y no rompe la adquisicion", "&lt;b&gt;HTML&lt;/b&gt;" in a6 and (c6 / "manifest.json").exists())
    # claves de versiones anteriores: se avisan y NO se usan
    cf3 = cfg_prueba(materia="penal", caratula="Titulo viejo", requirente="Solicitante viejo")
    _, avisos = collector.cargar_config(cf3)
    ok("config con claves de versiones anteriores: se avisa de cada una", sum("se ignora" in a_ for a_ in avisos) >= 3, avisos)
    a7, i7, v7, c7 = run(cf3, ["--referencia", "X-1"])
    ok("las claves obsoletas no se usan (no aparecen en el acta)", "Titulo viejo" not in a7 and "Solicitante viejo" not in a7)
    # argumentos y config
    cf4 = cfg_prueba(expediente="CFG-1", descripcion="Desc config", solicitante="Sol config")
    a8, i8, v8, c8 = run(cf4)
    ok("sin argumentos se usan referencia, descripcion y solicitante de config.json", "CFG-1" in a8 and "Desc config" in a8 and "Sol config" in a8)
    a9, i9, v9, c9 = run(cf4, ["--expediente", "ARG-2", "--solicitante", "Sol arg"])
    ok("los argumentos prevalecen sobre config.json (--expediente sigue funcionando)", "ARG-2" in a9 and "CFG-1" not in a9 and "Sol arg" in a9 and "Sol config" not in a9)
    pdf = adquirir([BASE + "/sin-imagenes"], cfg_prueba(formato_informe="html", formato_acta="pdf"), ["--sesion", "no", "--referencia", "PDF-1"])
    t = pdf_texto(pdf / "acta.pdf")
    ok("acta PDF neutra: texto, referencia y pie por hoja", "con referencia a PDF-1" in t.replace("\n", " ").replace("  ", " ") and "Página 1 de" in t and "Tinkuy WEB v1.0 - Gabriel Dellavitta 2026" in t, t[:300])
    verificar_integridad(c9, "neutro")
    ok("datos_adquisicion.json registra referencia/descripcion/solicitante (sin campos de materia)", {"descripcion", "solicitante"} <= set(leer_json(c9 / "datos_adquisicion.json")) and "materia" not in leer_json(c9 / "datos_adquisicion.json"))


def grupo_robustez():
    print("\n== ROBUSTEZ: como se comporta ante errores ==")
    import contextlib
    import io
    # 1) config.json ilegible -> aborta sin crear nada
    malo = TMP / "cfg_roto.json"; malo.write_text("{ esto no es json", encoding="utf-8")
    antes = set((TMP / "salida").glob("ADQ_*")) if (TMP / "salida").exists() else set()
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = collector.main(["--config", str(malo), "adquirir", "--no-interactivo", "--url", BASE + "/sin-imagenes"])
    ok("config.json ilegible: aborta con codigo 2 y mensaje claro, sin crear carpeta", rc == 2 and "ERROR de configuracion" in out.getvalue() and set((TMP / "salida").glob("ADQ_*")) == antes, (rc, out.getvalue()[:120]))
    # 2) claves desconocidas / obsoletas
    raro = cfg_prueba(operdor="typo", grabar_video=False)
    _, avisos = collector.cargar_config(raro)
    ok("clave desconocida (tipeo) y obsoleta: se avisan", any("operdor" in a_ for a_ in avisos) and any("grabar_video" in a_ for a_ in avisos), avisos)
    # 3) codigos de salida
    cf = cfg_prueba(formato_informe="html", formato_acta="html")
    base = ["--config", str(cf), "adquirir", "--no-interactivo", "--sesion", "no", "--operador", "Op", "--cargo", "C", "--lugar", "L"]
    with contextlib.redirect_stdout(io.StringIO()):
        rc_ok = collector.main(base + ["--url", BASE + "/sin-imagenes"])
        rc_url = collector.main(base + ["--url", BASE + "/sin-imagenes", "--url", "http://127.0.0.1:1/"])
    ok("codigo de salida 0 si todo salio COMPLETO", rc_ok == 0, rc_ok)
    ok("codigo de salida 3 si alguna URL no quedo COMPLETA", rc_url == 3, rc_url)
    # 4) Chromium no puede iniciar
    real = collector.lanzar_contexto
    def sin_chromium(*a, **k):
        raise RuntimeError("BrowserType.launch: Executable doesn't exist at X. Please run: playwright install")
    collector.lanzar_contexto = sin_chromium
    try:
        antes = set((TMP / "salida").glob("ADQ_*"))
        with contextlib.redirect_stdout(io.StringIO()):
            rc = collector.main(base + ["--url", BASE + "/sin-imagenes"])
    finally:
        collector.lanzar_contexto = real
    c = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)[-1]
    dt = leer_json(c / "datos_tecnicos.json")
    log = (c / "registro_acciones.txt").read_text(encoding="utf-8")
    ok("Chromium no instalado: la URL queda FALLIDA (no PARCIAL), con la indicacion de como arreglarlo", dt["estado"] == "FALLIDA" and "playwright install chromium" in log, dt["estado"])
    ok("Chromium no instalado: igual se generan acta, manifiesto y SHA256SUMS", all((c / f).exists() for f in ("acta.html", "manifest.json", "SHA256SUMS.txt")) and rc == 3, rc)
    # 5) falla DENTRO de la captura despues de abrir Chromium -> PARCIAL y se guardan HAR y video
    real_ac = collector.acciones_captura
    def acciones_rotas(*a, **k):
        raise ValueError("fallo simulado en acciones")
    collector.acciones_captura = acciones_rotas
    try:
        antes = set((TMP / "salida").glob("ADQ_*"))
        with contextlib.redirect_stdout(io.StringIO()):
            collector.main(base + ["--url", BASE + "/sin-imagenes"])
    finally:
        collector.acciones_captura = real_ac
    c = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)[-1]
    ok("error inesperado tras abrir Chromium: PARCIAL, y el HAR y el video se guardan igual", leer_json(c / "datos_tecnicos.json")["estado"] == "PARCIAL" and (c / "har_completo_RESERVADO.har").exists() and (c / "har_sanitizado.har").exists() and (c / "grabacion_sesion.webm").exists())
    ok("el error queda en las observaciones del informe", "fallo simulado en acciones" in (c / "informe.html").read_text(encoding="utf-8"))
    # 6) Ctrl+C durante la captura
    def acciones_interrumpidas(*a, **k):
        raise KeyboardInterrupt()
    collector.acciones_captura = acciones_interrumpidas
    try:
        antes = set((TMP / "salida").glob("ADQ_*"))
        with contextlib.redirect_stdout(io.StringIO()):
            collector.main(base + ["--url", BASE + "/sin-imagenes"])
    finally:
        collector.acciones_captura = real_ac
    c = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)[-1]
    ok("Ctrl+C: URL INTERRUMPIDA, HAR guardado y paquete sellado", leer_json(c / "datos_tecnicos.json")["estado"] == "INTERRUMPIDA" and (c / "har_sanitizado.har").exists() and (c / "SHA256SUMS.txt").exists())
    # 7) falla el sellado (manifiesto): se informa, se generan hashes igual y el codigo es 1
    real_m = collector.generar_manifest
    def manifest_roto(*a, **k):
        raise OSError("disco lleno (simulado)")
    collector.generar_manifest = manifest_roto
    try:
        antes = set((TMP / "salida").glob("ADQ_*"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = collector.main(base + ["--url", BASE + "/sin-imagenes"])
    finally:
        collector.generar_manifest = real_m
    c = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)[-1]
    ok("falla el manifiesto: codigo 1, se dice que NO quedo sellado y se escribe SHA256SUMS igual",
       rc == 1 and "NO quedo sellado" in out.getvalue() and (c / "SHA256SUMS.txt").exists() and not (c / "manifest.json").exists(), (rc, out.getvalue()[-200:]))
    ok("el motivo consta en el registro", "disco lleno (simulado)" in (c / "registro_acciones.txt").read_text(encoding="utf-8") + (c / "registro_cierre.txt").read_text(encoding="utf-8"))
    # 8) plantilla rota -> documento fallido -> codigo 1
    t = RAIZ / "templates" / "acta.html.j2"; orig = t.read_text(encoding="utf-8")
    try:
        t.write_text("{% for %}", encoding="utf-8")
        antes = set((TMP / "salida").glob("ADQ_*"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = collector.main(base + ["--url", BASE + "/sin-imagenes"])
    finally:
        t.write_text(orig, encoding="utf-8")
    c = sorted(set((TMP / "salida").glob("ADQ_*")) - antes)[-1]
    ok("acta que no se pudo generar: codigo 1, se nombra el documento faltante y el paquete igual tiene hashes", rc == 1 and "NO SE GENERARON: acta.html" in out.getvalue() and (c / "SHA256SUMS.txt").exists(), (rc, out.getvalue()[-250:]))
    # 9) registro: error de disco
    class ArchivoRoto:
        def write(self, _): raise OSError("sin espacio")
        def flush(self): pass
        def fileno(self): return 0
        def close(self): pass
    lg = collector.Registro(TMP / "r_roto.txt")
    lg.archivos["roto"] = ArchivoRoto()
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        lg.info("a"); lg.info("b")
    ok("registro: el error de escritura se avisa una vez, se cuenta y el otro archivo sigue escribiendose", lg.fallos == 2 and err.getvalue().count("ADVERTENCIA") == 1 and "b" in (TMP / "r_roto.txt").read_text(encoding="utf-8"), (lg.fallos, err.getvalue()))
    lg.archivos.pop("roto"); lg.cerrar()
    # 10) asistida sin consola: no captura a ciegas
    class Ctx:
        pages = [type("P", (), {"wait_for_timeout": staticmethod(lambda ms: time.sleep(ms / 1000.0))})()]
    real_in = builtins.input
    def sin_stdin(*_):
        raise EOFError()
    builtins.input = sin_stdin
    try:
        resp = collector.esperar_enter_operador(Ctx())
    finally:
        builtins.input = real_in
    ok("captura asistida sin consola (EOF): no hay confirmacion, no se captura", resp is False)
    # 11) utilidades compartidas
    ok("desc_error: 'Tipo: primera linea' acotada", collector.desc_error(ValueError("a\nb")) == "ValueError: a" and collector.desc_error(KeyError()) == "KeyError" and len(collector.desc_error(ValueError("x" * 999), 50)) < 70)
    ok("ruta_cfg: absoluta tal cual, relativa junto a collector.py", collector.ruta_cfg({"k": "/tmp/x"}, "k") == Path("/tmp/x") and collector.ruta_cfg({"k": "rel"}, "k") == RAIZ / "rel")


def grupo_unidad():
    print("\n== UNIDAD: TLS, prompts, .bat, compilacion ==")
    import py_compile
    try:
        py_compile.compile(str(RAIZ / "collector.py"), doraise=True)
        ok("py_compile collector.py", True)
    except Exception as e:
        ok("py_compile collector.py", False, e)
    b = (RAIZ / "ejecutar.bat").read_bytes()
    ok("ejecutar.bat: ASCII puro", max(b) < 128)
    ok("ejecutar.bat: saltos de linea CRLF en todas las lineas", b.count(b"\n") == b.count(b"\r\n") and b.count(b"\r") == b.count(b"\r\n"))
    t = b.decode("ascii")
    ok("ejecutar.bat: prueba py -3.12-64, py -3.13-64, py -3-64, python, python3 y carpeta de usuario", all(k in t for k in ("-3.12-64", "-3.13-64", "-3-64", "probar_exe python", "python3", "LOCALAPPDATA")))
    ok("ejecutar.bat: winget x64 --scope user, pagina oficial, .venv\\listo.txt, playwright install chromium",
       "--architecture x64 --scope user" in t and "python.org/downloads" in t and "listo.txt" in t and "playwright install chromium" in t)
    ok("ejecutar.bat: recrea .venv si es de 32 bits", "rmdir /s /q" in t and "--verificar-python" in t)
    ok("collector.py --verificar-python (este Python es 3.9+ de 64 bits)", collector.main(["--verificar-python"]) == 0)
    # prompts
    respuestas = iter(["REF-INT", "Descripcion Int", "Solicitante Int", "Operador Int", "Cargo Int", "Lugar Int", "s"])
    real = builtins.input
    builtins.input = lambda *_: next(respuestas)
    try:
        class A: pass
        a = A(); a.descripcion = a.solicitante = a.expediente = a.operador = a.cargo = a.lugar = a.sesion = None
        d = collector.resolver_datos(collector.CONFIG_DEFECTO, a, True, False)
    finally:
        builtins.input = real
    ok("se piden referencia, descripcion, solicitante, operador, cargo, lugar y sesion al adquirir", d == {"expediente": "REF-INT", "descripcion": "Descripcion Int", "solicitante": "Solicitante Int", "operador": "Operador Int", "cargo": "Cargo Int", "lugar": "Lugar Int", "sesion": True}, d)
    a = A(); a.expediente = "X"; a.operador = "Y"; a.cargo = "Z"; a.lugar = "W"; a.sesion = "no"
    cfgx = dict(collector.CONFIG_DEFECTO, operador="de config")
    d = collector.resolver_datos(cfgx, a, False, False)
    ok("los argumentos de linea de comandos prevalecen sobre config.json", d["operador"] == "Y" and d["sesion"] is False)
    # URLs
    respuestas = iter(["pagina.local/a", "http://x.test/b", "ftp://malo", "pagina.local/a", ""])
    builtins.input = lambda *_: next(respuestas)
    try:
        class B: url = None; lista = None
        urls = collector.reunir_urls(B(), True)
    finally:
        builtins.input = real
    ok("URLs pegadas: normaliza, descarta esquemas no http(s) y duplicadas", urls == ["https://pagina.local/a", "http://x.test/b"], urls)
    # TLS contra servidor local con certificado autofirmado
    if shutil.which("openssl"):
        d = TMP / "tls"; d.mkdir(parents=True, exist_ok=True)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(d / "k.pem"), "-out", str(d / "c.pem"),
                        "-days", "30", "-subj", "/CN=localhost/O=Prueba TLS", "-addext", "subjectAltName=DNS:localhost"], capture_output=True, check=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(d / "c.pem"), str(d / "k.pem"))
        s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(5); pt = s.getsockname()[1]

        def srv():
            while True:
                try:
                    cn, _ = s.accept()
                    try:
                        ctx.wrap_socket(cn, server_side=True).close()
                    except Exception:
                        cn.close()
                except Exception:
                    return
        threading.Thread(target=srv, daemon=True).start()
        r = collector.info_tls("localhost", pt)
        esperado = subprocess.run(["openssl", "x509", "-in", str(d / "c.pem"), "-noout", "-fingerprint", "-sha256"], capture_output=True, text=True).stdout.strip().split("=")[1]
        ok("TLS: huella SHA-256 coincide con openssl", r.get("huella_sha256") == esperado, (r.get("huella_sha256"), esperado))
        ok("TLS: sujeto, emisor y vigencia informados", "Prueba TLS" in r.get("sujeto", "") and r.get("emisor") and r.get("vigencia_hasta"), r)
        ok("TLS: certificado autofirmado se informa como NO verificado (no se oculta)", r["verificado"] is False and "NO verificado" in r["error"])
    else:
        ok("TLS: NO PROBADO (sin openssl)", False)
    # sanitizacion de parametros de URL
    ok("sanitizador: redacta token en la URL", "SECRET" not in collector._redactar_url("http://a/b?token=SECRET&x=1", ["token"]) and "x=1" in collector._redactar_url("http://a/b?token=SECRET&x=1", ["token"]))
    ok("sanitizador: 'design' no se confunde con 'sig'", "design=1" in collector._redactar_url("http://a/b?design=1", ["sig"]))


GRUPOS = {"basicas": grupo_basicas, "medios": grupo_medios, "estructurados": grupo_estructurados, "errores": grupo_errores,
          "perfil": grupo_perfil, "asistida": grupo_asistida, "plantillas": grupo_plantillas, "limpieza": grupo_limpieza, "neutro": grupo_neutro, "robustez": grupo_robustez, "unidad": grupo_unidad}

if __name__ == "__main__":
    shutil.rmtree(TMP / "salida", ignore_errors=True) if len(sys.argv) == 1 else None
    TMP.mkdir(parents=True, exist_ok=True)
    elegidos = sys.argv[1:] or list(GRUPOS)
    for g in elegidos:
        try:
            GRUPOS[g]()
        except Exception as e:
            import traceback
            traceback.print_exc()
            ok("grupo %s terminó sin excepcion" % g, False, repr(e))
    fallas = [r for r in RESULTADOS if not r[1]]
    print("\n==== RESUMEN: %d pruebas, %d OK, %d con falla ====" % (len(RESULTADOS), len(RESULTADOS) - len(fallas), len(fallas)))
    for n, _, d in fallas:
        print("  FALLA:", n, "|", d)
    sys.exit(1 if fallas else 0)

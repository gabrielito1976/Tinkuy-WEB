# -*- coding: utf-8 -*-
"""Simula que page.pdf falla en Chromium visible (la PRIMERA vez) para probar el respaldo por segunda carga."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import collector
import playwright.sync_api as pws

real = pws.Page.pdf
estado = {"n": 0}


def pdf_falla_la_primera(self, *a, **k):
    estado["n"] += 1
    if estado["n"] == 1:
        raise RuntimeError("PrintToPDF is not implemented (simulado)")
    return real(self, *a, **k)


pws.Page.pdf = pdf_falla_la_primera
cfg, url = sys.argv[1], sys.argv[2]
sys.exit(collector.main(["--config", cfg, "asistida", "--no-interactivo", "--url", url, "--prueba-auto", "3", "--sesion", "si",
                         "--operador", "Op", "--cargo", "Perito", "--lugar", "Lab", "--expediente", "RESPALDO",
                         "--formato-informe", "html", "--formato-acta", "html"]))

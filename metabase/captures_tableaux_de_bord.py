#!/usr/bin/env python3
"""Captures d'écran automatiques des tableaux de bord Metabase (navigateur sans interface).

Fonctionne DANS la même machine que Metabase (Colab) : aucun lien public n'est nécessaire.

    pip install playwright && python -m playwright install --with-deps chromium
    python3 metabase/captures_tableaux_de_bord.py --compteur CPT-00430 --jour 2025-01-29

Produit dans `sorties/metabase/` une image PNG par tableau de bord, une capture du drill-through
(compteur choisi + courbe de charge du jour) et un PDF regroupant toutes les captures.
"""
import argparse
import json
import re
import time
import urllib.request
from pathlib import Path


def api(url, chemin, corps=None, session=None):
    req = urllib.request.Request(url + chemin, data=None if corps is None else json.dumps(corps).encode(),
                                 method="POST" if corps is not None else "GET")
    req.add_header("Content-Type", "application/json")
    if session:
        req.add_header("X-Metabase-Session", session)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or "null")


def tableaux(url, session):
    for c in api(url, "/api/collection", session=session):
        if c.get("name") == "SmartGrid Analytics" and not c.get("archived"):
            items = api(url, f"/api/collection/{c['id']}/items", session=session)
            items = items.get("data", items)
            return sorted([(i["id"], i["name"]) for i in items if i["model"] == "dashboard"],
                          key=lambda x: x[1])
    raise SystemExit("Collection « SmartGrid Analytics » introuvable : lancer d'abord creer_tableaux_de_bord.py")


def attendre_chargement(page, delai=120):
    t0 = time.time()
    page.wait_for_timeout(4000)
    while time.time() - t0 < delai:
        en_cours = page.evaluate("""() => document.querySelectorAll(
            '[data-testid="loading-indicator"], [data-testid="loading-spinner"], .LoadingSpinner').length""")
        if en_cours == 0:
            break
        page.wait_for_timeout(1500)
    page.wait_for_timeout(3000)          # fin des animations des graphiques


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:3000")
    p.add_argument("--email", default="admin@smartgrid.bj")
    p.add_argument("--mot-de-passe", default="SmartGrid2025!")
    p.add_argument("--compteur", help="compteur à afficher pour la capture du drill-through")
    p.add_argument("--jour", help="jour de la courbe de charge (AAAA-MM-JJ)")
    p.add_argument("--sortie", default="sorties/metabase")
    a = p.parse_args()

    from playwright.sync_api import sync_playwright

    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    session = api(a.url, "/api/session", {"username": a.email, "password": a.mot_de_passe})["id"]
    liste = tableaux(a.url, session)
    captures = []
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        ctx = nav.new_context(viewport={"width": 1600, "height": 1500}, device_scale_factor=1.5,
                              locale="fr-FR")
        ctx.add_cookies([{"name": "metabase.SESSION", "value": session, "url": a.url}])
        page = ctx.new_page()
        page.goto(a.url, wait_until="networkidle")
        if "/auth/login" in page.url:                     # repli : connexion par le formulaire
            page.fill("input[name=username]", a.email)
            page.fill("input[name=password]", a.mot_de_passe)
            page.click("button[type=submit]")
            page.wait_for_load_state("networkidle")
        cas = [(i, n, "") for i, n in liste]
        operationnel = [x for x in liste if x[1].startswith("3")]
        if operationnel and a.compteur:
            params = f"?compteur={a.compteur}" + (f"&jour={a.jour}" if a.jour else "")
            cas.append((operationnel[0][0], operationnel[0][1] + " - drill-through " + a.compteur, params))
        for id_tdb, nom, params in cas:
            page.goto(f"{a.url}/dashboard/{id_tdb}{params}", wait_until="networkidle")
            attendre_chargement(page)
            fichier = sortie / (re.sub(r"[^A-Za-z0-9]+", "_", nom).strip("_") + ".png")
            page.screenshot(path=str(fichier), full_page=True)
            captures.append(fichier)
            print("  capture :", fichier)
        nav.close()

    from PIL import Image
    images = [Image.open(f).convert("RGB") for f in captures]
    pdf = sortie / "tableaux_de_bord_SmartGrid.pdf"
    images[0].save(pdf, save_all=True, append_images=images[1:], resolution=150)
    print("  PDF     :", pdf)


if __name__ == "__main__":
    main()

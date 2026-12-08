#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Banc d'essai EasyOCR pour CircusVOIP
====================================

Rejoue des captures de la ligne HUD (« Zone: ... Pos: x y z ») avec
plusieurs reglages d'EasyOCR et compare chaque lecture a la verite.
Sans mesure, chaque reglage reste un pari : l'allowlist l'a montre
(0 % de lectures, abandonnee sans savoir pourquoi).

A poser dans le dossier du client (a cote de circusvoip_sc_ocr.py), puis
lancer avec le Python du client :

  1) Recolter des captures : client lance avec --debug-ocr (ou bouton
     Debug). Le dossier circusvoip_debug recoit des
     *_coords_raw.png, une toutes les 5 s, 50 au maximum. Varier les
     situations : hangar, station, planete claire (Microtech), vaisseau,
     coordonnees negatives, km. Copier ces images dans un dossier a
     part, et fermer le client avant le banc (deux EasyOCR sur le meme
     GPU fausseraient les temps).

  2) Premier passage, sans verite :
       python circusvoip_banc_easyocr.py <dossier>
     Ecrit <dossier>\\verite.csv, pre-rempli avec la lecture actuelle.
     Ouvrir chaque image et CORRIGER la colonne texte_hud pour qu'elle
     dise exactement ce que l'ecran affiche. Mettre « ? » si illisible
     (l'image sera ignoree).

  3) Second passage :
       python circusvoip_banc_easyocr.py <dossier>
     Affiche un tableau par reglage et ecrit banc_resultats.csv (une
     ligne par image et par reglage).

Options : --configs actuel,passe1,marge   (sous-ensemble)
          --gamma 0.3                     (sinon : celui de la zone)
          --cpu                           (forcer EasyOCR sur CPU)

Rien n'est modifie dans le client : le banc ne fait que lire.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import statistics
import sys
import time

ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)


# ----------------------------------------------------------------------
#  Reglages compares
# ----------------------------------------------------------------------
# Tous derivent de « passe1 » (pretraitement actuel, UNE passe) pour
# qu'un ecart ne s'explique que par le parametre change.

BASE_READTEXT = dict(detail=1, paragraph=False, contrast_ths=0.1,
                     adjust_contrast=0.5, min_size=8)

# Caracteres jamais affiches sur la ligne HUD. Une blocklist ne retire
# que ces confusions-la, au lieu d'imposer une liste fermee comme
# l'allowlist (dont un caractere oublie suffit a tout casser).
BLOCKLIST = "|!?;'\"()[]{}<>/\\@#$%^&*+=~`"

CONFIGS = {
    "actuel": dict(
        doc="Pipeline du client tel quel (3 passes, gamma 0,5 comme en prod)",
        pipeline_module=True),
    "passe1": dict(
        doc="Meme pretraitement, une seule passe (reference des variantes)"),
    "gamma_zone": dict(
        doc="Gamma de la zone (0,3 en 4K : chemin jamais pris en temps reel)",
        gamma="zone"),
    "echelle64": dict(
        doc="Agrandissement pour une ligne de 64 px au lieu de x4",
        echelle="auto64"),
    "tophat": dict(
        doc="Fond clair : top-hat (garde les traits fins plus clairs que "
            "leur voisinage, efface le fond lisse)",
        filtre="tophat"),
    "clahe": dict(
        doc="Fond clair : contraste local (CLAHE) avant agrandissement",
        filtre="clahe"),
    "tophat_max": dict(
        doc="Top-hat sur le canal le plus clair",
        filtre="tophat", canal="max"),
    "neutre": dict(
        doc="Fond clair teinte : garde le blanc NEUTRE du HUD, assombrit "
            "tout pixel colore (neige bleutee, ciel, lumiere chaude)",
        filtre="neutre"),
    "neutre_tophat": dict(
        doc="Neutralite puis top-hat",
        filtre="neutre_tophat"),
    "blocklist": dict(
        doc="Interdit les symboles absents du HUD",
        readtext=dict(blocklist=BLOCKLIST)),
    "sans_contraste": dict(
        doc="Sans 2e reconnaissance a contraste force",
        readtext=dict(contrast_ths=0.0)),
    "beam": dict(
        doc="Decodeur beamsearch (5) au lieu de greedy",
        readtext=dict(decoder="beamsearch", beamWidth=5)),
    "canvas": dict(
        doc="canvas_size 5000 : detection sans reduction de l'image",
        readtext=dict(canvas_size=5000)),
    "canal_max": dict(
        doc="Luminosite = canal le plus clair au lieu du gris",
        canal="max"),
    "reco_seule": dict(
        doc="Sans detection : toute la ligne reconnue d'un bloc "
            "(pas de rattrapage du '-')",
        reco_seule=True),
}


# ----------------------------------------------------------------------
#  Module OCR du client
# ----------------------------------------------------------------------

def charger_module(cpu: bool):
    import circusvoip_sc_ocr as s
    s.set_logger(lambda _m: None)
    if cpu:
        s.set_force_cpu(True)
    s._ensure_imaging()
    reader = s._get_easy_ocr()
    if reader is None:
        sys.exit("EasyOCR indisponible (voir l'installation du client).")
    return s, reader


def remettre_a_zero(s):
    """Etat global du parseur : une image ne doit pas influencer la
    suivante (verrou Keeger, indicateur de tiret)."""
    lock = getattr(s, "_keeger_lock", None)
    if lock is not None and hasattr(lock, "suffix"):
        lock.suffix = None
    s._minus_was_restored = False


def gamma_de_la_zone(img_h: int) -> float:
    """Gamma de la zone enregistree, sinon deduit de la hauteur."""
    try:
        with open(os.path.join(ICI, "circusvoip_client_config.json"),
                  encoding="utf-8") as f:
            z = json.load(f).get("zone_coords") or {}
        if "gamma" in z:
            return float(z["gamma"])
    except Exception:
        pass
    return 0.3 if img_h >= 25 else 0.5


# ----------------------------------------------------------------------
#  Pretraitement et lecture
# ----------------------------------------------------------------------

_LUTS = {}


def _gamma(cv2, np, arr, g):
    lut = _LUTS.get(g)
    if lut is None:
        lut = np.array([((i / 255.0) ** (1.0 / g)) * 255 for i in range(256)],
                       dtype=np.uint8)
        _LUTS[g] = lut
    return cv2.LUT(arr, lut)


def pretraiter(s, img, cfg, gamma):
    """Reproduit _process_coords_img, avec les variantes du reglage."""
    cv2, np = s._cv2, s._np
    h, w = img.shape[:2]
    f = cfg.get("echelle", 4)
    if f == "auto64":
        f = max(2.0, 64.0 / h)
    taille = (int(round(w * f)), int(round(h * f)))
    canal = cfg.get("canal", "gris")

    def lum(a):
        if a.ndim == 2:
            return a
        return a.max(axis=2) if canal == "max" else cv2.cvtColor(
            a, cv2.COLOR_BGR2GRAY)

    filtre = cfg.get("filtre")
    if filtre == "tophat":
        # Le texte HUD est fait de traits fins. Un top-hat soustrait a
        # chaque pixel le fond « lisse » de son voisinage : il ne reste
        # que ce qui est plus clair que ses alentours a petite echelle.
        # Sur une neige uniforme le fond tombe a ~0, meme s'il est blanc.
        g = lum(img)
        k = max(5, (h // 2) | 1)
        el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        th = cv2.morphologyEx(g, cv2.MORPH_TOPHAT, el)
        th = cv2.normalize(th, None, 0, 255, cv2.NORM_MINMAX)
        return cv2.resize(th, taille, interpolation=cv2.INTER_CUBIC)
    if filtre in ("neutre", "neutre_tophat"):
        # Le texte HUD est un blanc gris (R=V=B, mesure du 28/11 : 239).
        # Chroma = ecart entre canaux : ~0 pour le texte, > 0 des que le
        # fond est teinte. On retire 4x la chroma a la luminosite.
        f32 = img.astype(np.float32)
        chroma = f32.max(axis=2) - f32.min(axis=2)
        n = np.clip(f32.max(axis=2) - 4.0 * chroma, 0, 255).astype(np.uint8)
        if filtre == "neutre_tophat":
            k = max(5, (h // 2) | 1)
            el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
            n = cv2.normalize(cv2.morphologyEx(n, cv2.MORPH_TOPHAT, el),
                              None, 0, 255, cv2.NORM_MINMAX)
        return cv2.resize(n, taille, interpolation=cv2.INTER_CUBIC)
    if filtre == "clahe":
        g = lum(img)
        cl = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(max(1, w // 64), 1))
        big = cv2.resize(cl.apply(g), taille, interpolation=cv2.INTER_CUBIC)
        return _gamma(cv2, np, big, gamma)

    if gamma <= 0.35:
        # Chemin « 4K » : gamma puis agrandissement. Le client passe
        # l'image COULEUR a EasyOCR sur ce chemin.
        g = _gamma(cv2, np, img, gamma)
        if canal == "max":
            g = lum(g)
        return cv2.resize(g, taille, interpolation=cv2.INTER_CUBIC)
    d = cv2.fastNlMeansDenoisingColored(img, None, 10, 10, 7, 21)
    big = cv2.resize(lum(d), taille, interpolation=cv2.INTER_CUBIC)
    return _gamma(cv2, np, big, gamma)


def regrouper(results):
    """Meme regroupement en lignes que _easy_ocr_image."""
    if not results:
        return ""
    results = sorted(results, key=lambda r: r[0][0][1])
    avg_h = sum(abs(r[0][2][1] - r[0][0][1]) for r in results) / len(results)
    tol = max(avg_h * 0.5, 8)
    lignes, cur = [], [results[0]]
    for r in results[1:]:
        cy = (r[0][0][1] + r[0][2][1]) / 2
        cp = (cur[-1][0][0][1] + cur[-1][0][2][1]) / 2
        if abs(cy - cp) <= tol:
            cur.append(r)
        else:
            lignes.append(cur)
            cur = [r]
    lignes.append(cur)
    out = []
    for ligne in lignes:
        ligne.sort(key=lambda r: r[0][0][0])
        out.append(" ".join(r[1] for r in ligne if r[1]))
    return "\n".join(out)


def lire(s, reader, img, cfg, gamma):
    """Une lecture. Rend (pos | None, texte brut, tiret restaure, conf min)."""
    remettre_a_zero(s)
    if cfg.get("pipeline_module"):
        s._zone_coords_external = {"gamma": gamma}
        pos = s._process_coords_img(img)
        return pos, "(pipeline complet)", bool(s._minus_was_restored), None

    easy_img = pretraiter(s, img, cfg, gamma)
    kw = dict(BASE_READTEXT)
    kw.update(cfg.get("readtext") or {})
    if cfg.get("reco_seule"):
        cv2 = s._cv2
        g = easy_img if easy_img.ndim == 2 else cv2.cvtColor(
            easy_img, cv2.COLOR_BGR2GRAY)
        H, W = g.shape[:2]
        rk = {k: v for k, v in kw.items()
              if k in ("decoder", "beamWidth", "allowlist", "blocklist",
                       "contrast_ths", "adjust_contrast", "detail",
                       "paragraph")}
        res = reader.recognize(g, horizontal_list=[[0, W, 0, H]],
                               free_list=[], **rk)
    else:
        res = reader.readtext(easy_img, **kw)
    s._minus_was_restored = False
    if res and not cfg.get("reco_seule"):
        try:
            res = s._restore_minus_signs(easy_img, res)
        except Exception:
            pass
    texte = regrouper(res)
    conf = min((float(r[2]) for r in res), default=None)
    pos = s._parse_coords(s._normalize_numbers(texte)) if texte else None
    if not (pos and pos.get("x") is not None and pos.get("container_id")):
        pos = None
    return pos, texte, bool(s._minus_was_restored), conf


# ----------------------------------------------------------------------
#  Verdict
# ----------------------------------------------------------------------

AXES = ("x", "y", "z")


def _proche(a, b):
    return abs(a - b) <= max(0.011, abs(b) * 1e-6)


def verdict(lu, vrai):
    """exact | signe | unite | zone | autre | non_lu."""
    if lu is None:
        return "non_lu"
    vals = [(float(lu.get(k) or 0), float(vrai.get(k) or 0)) for k in AXES]
    coords_ok = all(_proche(a, b) for a, b in vals)
    cid_ok = str(lu.get("container_id")) == str(vrai.get("container_id"))
    if coords_ok:
        return "exact" if cid_ok else "zone"
    if all(_proche(abs(a), abs(b)) for a, b in vals):
        return "signe"
    for a, b in vals:
        if not _proche(a, b) and b and abs(abs(a / b) - 1000) < 10:
            return "unite"
        if not _proche(a, b) and a and abs(abs(b / a) - 1000) < 10:
            return "unite"
    return "autre"


# ----------------------------------------------------------------------
#  Programme
# ----------------------------------------------------------------------

def type_de_fond(cv2, img):
    """Clair / moyen / sombre, d'apres la mediane du gris de la capture
    brute. La mediane suit le fond : le texte n'occupe qu'une petite part
    des pixels."""
    import numpy as np
    m = float(np.median(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))
    return "clair" if m >= 150 else ("moyen" if m >= 80 else "sombre")


def lister_images(dossier):
    raw = sorted(glob.glob(os.path.join(dossier, "*_coords_raw.png")))
    if raw:
        return raw
    exclus = ("_minus_", "coords_easy", "coords_tess")
    return sorted(p for p in glob.glob(os.path.join(dossier, "*.png"))
                  if not any(e in os.path.basename(p) for e in exclus))


def ecrire_gabarit(s, reader, images, chemin, gamma_fixe):
    import cv2
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["fichier", "texte_hud"])
        for p in images:
            img = cv2.imread(p)
            g = gamma_fixe or 0.5
            _pos, texte, _r, _c = lire(s, reader, img, CONFIGS["passe1"], g)
            w.writerow([os.path.basename(p), texte.replace("\n", " ")])
    print(f"Gabarit ecrit : {chemin}")
    print("Corrige la colonne texte_hud d'apres chaque image ('?' si "
          "illisible), puis relance la meme commande.")


def charger_verite(s, chemin):
    verite = {}
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter=";"):
            t = (row.get("texte_hud") or "").strip()
            if not t or t == "?":
                continue
            remettre_a_zero(s)
            pos = s._parse_coords(t)
            if not (pos and pos.get("container_id")):
                print(f"  ! verite illisible par le parseur, ignoree : "
                      f"{row['fichier']} -> {t!r}")
                continue
            verite[row["fichier"]] = pos
    return verite


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("dossier")
    ap.add_argument("--configs", default=",".join(CONFIGS))
    ap.add_argument("--gamma", type=float, default=None)
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args()

    noms = [n.strip() for n in a.configs.split(",") if n.strip()]
    inconnus = [n for n in noms if n not in CONFIGS]
    if inconnus:
        sys.exit(f"Reglages inconnus : {inconnus}. Choix : {list(CONFIGS)}")

    images = lister_images(a.dossier)
    if not images:
        sys.exit("Aucune capture trouvee (*_coords_raw.png).")

    s, reader = charger_module(a.cpu)
    import cv2

    chemin_verite = os.path.join(a.dossier, "verite.csv")
    if not os.path.exists(chemin_verite):
        ecrire_gabarit(s, reader, images, chemin_verite, a.gamma)
        return
    verite = charger_verite(s, chemin_verite)
    images = [p for p in images if os.path.basename(p) in verite]
    if not images:
        sys.exit("Aucune image avec une verite exploitable.")

    imgs = {p: cv2.imread(p) for p in images}
    h0 = next(iter(imgs.values())).shape[0]
    g_zone = a.gamma if a.gamma is not None else gamma_de_la_zone(h0)
    print(f"{len(images)} images, hauteur {h0} px, gamma de zone {g_zone}")
    fonds = {p: type_de_fond(cv2, im) for p, im in imgs.items()}

    # Chauffe : la premiere lecture paie l'initialisation (CUDA, cache).
    lire(s, reader, imgs[images[0]], CONFIGS["passe1"], 0.5)

    lignes, bilan = [], {}
    for nom in noms:
        cfg = CONFIGS[nom]
        g = g_zone if cfg.get("gamma") == "zone" else 0.5
        compte, temps, tirets = {}, [], 0
        par_fond = {}
        for p in images:
            t0 = time.perf_counter()
            pos, texte, restaure, conf = lire(s, reader, imgs[p], cfg, g)
            ms = (time.perf_counter() - t0) * 1000
            v = verdict(pos, verite[os.path.basename(p)])
            compte[v] = compte.get(v, 0) + 1
            pf = par_fond.setdefault(fonds[p], {})
            pf[v] = pf.get(v, 0) + 1
            temps.append(ms)
            tirets += int(restaure)
            lignes.append([nom, os.path.basename(p), fonds[p], v, f"{ms:.0f}",
                           "" if conf is None else f"{conf:.2f}",
                           int(restaure), texte.replace("\n", " | ")])
        bilan[nom] = (compte, statistics.median(temps), tirets, par_fond)

    n = len(images)
    cols = ("exact", "signe", "unite", "zone", "autre", "non_lu")
    print()
    print(f"{'reglage':<15}" + "".join(f"{c:>8}" for c in cols)
          + f"{'ms med':>8}{'tirets':>8}")
    for nom in noms:
        compte, med, tirets, _pf = bilan[nom]
        print(f"{nom:<15}" + "".join(f"{compte.get(c, 0):>8}" for c in cols)
              + f"{med:>8.0f}{tirets:>8}")
    print(f"(sur {n} images ; « tirets » = '-' rattrapes par l'analyse "
          f"des pixels)")
    for fond in ("clair", "moyen", "sombre"):
        nf = sum(1 for p in images if fonds[p] == fond)
        if not nf:
            continue
        print(f"\nFond {fond} ({nf} images) : lectures exactes")
        for nom in noms:
            ex = bilan[nom][3].get(fond, {}).get("exact", 0)
            print(f"  {nom:<15}{ex:>4}/{nf}  ({100 * ex / nf:.0f} %)")
    print()
    for nom in noms:
        print(f"  {nom:<15}{CONFIGS[nom]['doc']}")

    sortie = os.path.join(a.dossier, "banc_resultats.csv")
    with open(sortie, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["reglage", "fichier", "fond", "verdict", "ms", "conf_min",
                    "tiret_restaure", "texte_brut"])
        w.writerows(lignes)
    print(f"\nDetail : {sortie}")


if __name__ == "__main__":
    main()

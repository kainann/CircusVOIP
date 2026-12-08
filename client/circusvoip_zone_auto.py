#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Detection automatique de la zone OCR — prototype autonome
=========================================================

Aujourd'hui, auto_ocr_zone() DEVINE la zone : des pourcentages de la
resolution, ajustes a la main ecran par ecran (0,307 en 4K apres mesure,
0,237 en ultrawide...). Un HUD a une autre echelle, un ecran inattendu
ou la ligne « Client: » ajoutee au-dessus suffisent a lire a cote.

Ici on CHERCHE la ligne au lieu de la deviner :

  1. capture large du coin haut-droit (la ou SC dessine r_DisplayInfo) ;
  2. EasyOCR detecte toutes les lignes du bloc, une seule fois (1-2 s) ;
  3. on retient la ligne qui contient « Zone » et « Pos » ;
  4. hauteur prise sur CETTE ligne, marges bornees par l'interligne,
     donc jamais deux lignes dans la zone ;
  5. largeur selon l'alignement du bloc (mesure sur les autres lignes) ;
  6. validation : la zone trouvee doit se lire avec le pipeline normal.

Si une etape echoue, la fonction rend None avec la raison : jamais une
zone fausse presentee comme bonne.

Usage hors client (aucune modification du client) :

  python circusvoip_zone_auto.py capture1.png [capture2.png ...]
      Captures PLEIN ECRAN de SC (touche Impr. ecran). Ecrit a cote
      <capture>_zone.png avec le rectangle trouve dessine dessus.

  python circusvoip_zone_auto.py --ecrans
      Cherche en direct sur chaque ecran, SC lance avec r_DisplayInfo.

A poser a cote de circusvoip_sc_ocr.py et lancer avec le Python du client.
"""

from __future__ import annotations

import os
import re
import statistics
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)

# Region de recherche, en fraction de l'ecran. DisplayInfo fait ~19
# lignes en haut a droite (551 px en 4K, soit 25 % de la hauteur) ; la
# ligne Zone est dans les toutes premieres.
RECHERCHE_LARGEUR = 0.60
RECHERCHE_HAUTEUR = 0.20

# « Zone » tel qu'EasyOCR le deforme (Z/2, o/0, n/m/h).
_RX_ZONE = re.compile(r"(?<![a-z0-9])[z2][o0][nmh][e3c]\s*[:;.,]?", re.I)
_RX_POS = re.compile(r"(?<![a-z0-9])p[o0][s5]\s*[:;.,]?", re.I)
_RX_COORD = re.compile(r"\d[\d.,]*\s*k?m\b", re.I)


def _boite(bbox):
    xs = [float(p[0]) for p in bbox]
    ys = [float(p[1]) for p in bbox]
    return min(xs), min(ys), max(xs), max(ys)


def _lignes(boites):
    """Regroupe les boites [(x0,y0,x1,y1,texte)] en lignes, de haut en bas."""
    if not boites:
        return []
    bs = sorted(boites, key=lambda b: (b[1] + b[3]) / 2)
    lignes, cur = [], [bs[0]]
    for b in bs[1:]:
        h = statistics.median(c[3] - c[1] for c in cur)
        cy = (b[1] + b[3]) / 2
        cy_cur = statistics.median((c[1] + c[3]) / 2 for c in cur)
        if abs(cy - cy_cur) <= 0.5 * h:
            cur.append(b)
        else:
            lignes.append(cur)
            cur = [b]
    lignes.append(cur)
    out = []
    for L in lignes:
        L.sort(key=lambda b: b[0])
        out.append(dict(
            x0=min(b[0] for b in L), x1=max(b[2] for b in L),
            y0=min(b[1] for b in L), y1=max(b[3] for b in L),
            h=statistics.median(b[3] - b[1] for b in L),
            texte=" ".join(b[4] for b in L)))
    return out


def _score(ligne):
    t = ligne["texte"]
    return (2 * bool(_RX_ZONE.search(t)) + 2 * bool(_RX_POS.search(t))
            + min(3, len(_RX_COORD.findall(t))))


def _alignement(lignes, h):
    """'droite', 'gauche' ou None selon les bords communs du bloc."""
    if len(lignes) < 3:
        return None
    gauches = [L["x0"] for L in lignes]
    droites = [L["x1"] for L in lignes]
    sg, sd = statistics.pstdev(gauches), statistics.pstdev(droites)
    if sd < 0.6 * h and sd < sg:
        return "droite"
    if sg < 0.6 * h and sg < sd:
        return "gauche"
    return None


def affiner_vertical(cv2, np, gris, x0, x1, y0, y1):
    """Bornes verticales exactes de la ligne, au pixel pres.

    Les cadres d'EasyOCR sont agrandis (add_margin) : ils debordent sur
    les lignes voisines. Or l'interligne de r_DisplayInfo est minuscule
    -- releve du 28/11 en 4K : ligne Zone sur les rangees 29-45, ligne
    suivante des 48, soit 2 rangees vides. On mesure donc le texte
    lui-meme : top-hat (independant du fond, clair ou sombre), seuil
    d'Otsu, puis comptage des pixels de texte rangee par rangee.

    Rend (haut, bas, hauteur_texte) -- bas exclusif, marges comprises --
    ou None.
    """
    H = gris.shape[0]
    h = max(4, y1 - y0)
    a, b = max(0, int(y0 - h)), min(H, int(y1 + h))
    bande = gris[a:b, max(0, int(x0)):int(x1)]
    if bande.size == 0:
        return None
    # Noyau a l'echelle d'un TRAIT, pas de la ligne : sur le sable de
    # Pyro III (28/11), un noyau de 11 px laissait passer les ondulations
    # du sol et fusionnait deux lignes ; 7 px les efface.
    k = max(5, int(0.3 * h) | 1)
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    th = cv2.morphologyEx(bande, cv2.MORPH_TOPHAT, el)
    _, bin_ = cv2.threshold(th, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    prof = (bin_ > 0).sum(axis=1)
    centre = int((y0 + y1) / 2) - a
    coeur = prof[max(0, centre - 2):centre + 3]
    if coeur.size == 0 or coeur.max() == 0:
        return None
    # Seuil bas : les jambages (p, y, g, _) ne font que 2-13 pixels par
    # rangee, contre 100-300 pour le corps du texte. Les rangees vides
    # entre deux lignes, elles, sont a 0.
    seuil = max(2, 0.01 * float(np.median(coeur)))
    plein = prof >= seuil
    if not plein[centre]:
        # Centre tombe sur un trou (ligne courte) : rangee pleine la plus
        # proche.
        idx = np.where(plein)[0]
        if idx.size == 0:
            return None
        centre = int(idx[np.argmin(np.abs(idx - centre))])
    haut = centre
    while haut > 0 and plein[haut - 1]:
        haut -= 1
    bas = centre
    while bas < len(plein) - 1 and plein[bas + 1]:
        bas += 1
    # Rangees vides jusqu'a la ligne voisine, de chaque cote.
    vide_haut = 0
    while haut - vide_haut - 1 >= 0 and not plein[haut - vide_haut - 1]:
        vide_haut += 1
    vide_bas = 0
    while bas + vide_bas + 1 < len(plein) and not plein[bas + vide_bas + 1]:
        vide_bas += 1
    texte_h = bas - haut + 1
    marge = max(1, round(0.12 * texte_h))
    # Toujours laisser au moins une rangee vide entre la zone et la
    # ligne voisine (sauf si la bande s'arrete la : bord d'ecran).
    m_haut = min(marge, max(0, vide_haut - 1)) if haut - vide_haut > 0 \
        else min(marge, vide_haut)
    m_bas = min(marge, max(0, vide_bas - 1)) \
        if bas + vide_bas < len(plein) - 1 else min(marge, vide_bas)
    return a + haut - m_haut, a + bas + 1 + m_bas, texte_h


def _detecter_boites(s, reader, img):
    """Detection sur l'image brute ET sur sa version top-hat (fond clair),
    union des resultats. Operation ponctuelle : le double cout est sans
    importance."""
    cv2 = s._cv2
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    k = 9
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    th = cv2.normalize(cv2.morphologyEx(gris, cv2.MORPH_TOPHAT, el),
                       None, 0, 255, cv2.NORM_MINMAX)
    vues = [("brut", gris), ("tophat", th)]
    resultats = {}
    for nom, im in vues:
        with s._EASY_OCR_LOCK:
            res = reader.readtext(im, detail=1, paragraph=False, min_size=6)
        resultats[nom] = [(*_boite(b), str(t)) for b, t, _c in res]
    return resultats


def detecter_dans_image(s, reader, ecran, origine=(0, 0)):
    """Cherche la ligne Zone dans une image PLEIN ECRAN (BGR).

    origine : position de l'ecran sur le bureau (pixels physiques), pour
    rendre une zone directement utilisable par mss.
    Rend (zone | None, diagnostic).
    """
    H, W = ecran.shape[:2]
    rx0 = int(W * (1 - RECHERCHE_LARGEUR))
    rh = int(H * RECHERCHE_HAUTEUR)
    region = ecran[0:rh, rx0:W]
    diag = {"region": (rx0, 0, W - rx0, rh)}

    par_vue = _detecter_boites(s, reader, region)
    # La PREMIERE ligne « Zone ... Pos » en partant du haut. Il y en a
    # plusieurs : a la surface de Pyro III (28/11), pyro3 puis
    # SolarSystem puis Root. La premiere est le conteneur le plus proche,
    # celle que le client lit. On ne prend donc pas « la mieux lue ».
    meilleure, vue_retenue, lignes_vue = None, None, []
    for nom, boites in par_vue.items():
        lignes = _lignes(boites)
        for L in lignes:
            sc = _score(L)
            if sc >= 4 and (meilleure is None
                            or L["y0"] < meilleure[1]["y0"] - 0.5 * L["h"]):
                meilleure, vue_retenue, lignes_vue = (sc, L), nom, lignes
    diag["lignes"] = {n: [L["texte"] for L in _lignes(b)]
                      for n, b in par_vue.items()}
    if meilleure is None:
        diag["raison"] = ("aucune ligne « Zone ... Pos ... » trouvee "
                          "(r_DisplayInfo actif ? SC sur cet ecran ?)")
        return None, diag
    L = meilleure[1]
    diag["vue"] = vue_retenue
    diag["ligne"] = L["texte"]
    h = L["h"]

    # Hauteur : la ligne elle-meme, plus une marge que l'interligne borne,
    # pour ne jamais deborder sur la ligne voisine.
    cy = (L["y0"] + L["y1"]) / 2
    ecarts = [abs((M["y0"] + M["y1"]) / 2 - cy) for M in lignes_vue
              if M is not L and abs((M["y0"] + M["y1"]) / 2 - cy) > 0.6 * h]
    pas = min(ecarts) if ecarts else 2.0 * h
    marge_v = max(1.0, min(0.25 * h, (pas - (L["y1"] - L["y0"])) / 2 - 1))
    y0 = max(0, int(L["y0"] - marge_v))
    y1 = min(rh, int(L["y1"] + marge_v + 0.5))
    gris = s._cv2.cvtColor(region, s._cv2.COLOR_BGR2GRAY)
    fin = affiner_vertical(s._cv2, s._np, gris, L["x0"], L["x1"],
                           L["y0"], L["y1"])
    texte_h = None
    if fin:
        y0, y1, texte_h = fin
        diag["vertical"] = "ajuste au pixel"
    else:
        diag["vertical"] = "cadres EasyOCR (ajustement impossible)"

    # Largeur : selon l'alignement du bloc. Le nom de zone change de
    # longueur, donc on laisse du jeu du cote qui bouge.
    largeur_ligne = L["x1"] - L["x0"]
    align = _alignement(lignes_vue, h)
    diag["alignement"] = align or "inconnu"
    jeu = max(0.40 * largeur_ligne, 6 * h)
    if align == "gauche":
        x0 = L["x0"] - h
        x1 = L["x1"] + jeu
    else:
        # Aligne a droite, ou inconnu : bord droit fixe, gauche variable.
        x1 = L["x1"] + h
        x0 = L["x0"] - jeu
    # Largeur MINIMALE, independante de la ligne du moment. Le 28/11, une
    # detection faite a la surface de Pyro III (« Zone: pyro3 Pos: ... »,
    # ligne courte) a donne 971 px de large, alors qu'une ligne de hangar
    # en fait 1100+ : elle aurait ete coupee des l'entree dans un
    # batiment. La police est a chasse fixe et l'avance d'un caractere
    # vaut ~0,66 x la hauteur du texte (11,21 px pour 17 px en 4K) : on
    # reserve la place de 100 caracteres.
    # Quand la hauteur est connue, ce minimum REMPLACE le jeu de 40 % :
    # sinon une ligne deja longue (hangar, 1115 px) donnait une zone de
    # 1571 px, pleine de decor inutile a lire.
    if texte_h:
        avance = 0.66 * texte_h
        diag["avance_caractere"] = round(avance, 2)
        largeur_min = 100 * avance
        if align == "gauche":
            x0 = L["x0"] - h
            x1 = max(L["x1"] + 2 * avance, x0 + largeur_min)
        else:
            x1 = L["x1"] + h
            x0 = min(L["x0"] - 2 * avance, x1 - largeur_min)
    x0 = max(0, int(x0))
    x1 = min(region.shape[1], int(x1 + 0.5))

    zone = {
        "left": origine[0] + rx0 + x0,
        "top": origine[1] + y0,
        "width": x1 - x0,
        "height": y1 - y0,
        # 0,5 partout : le 28/11, sur 8 captures 4K, le chemin 0,3 a perdu
        # le '-' de x sur les 4 valeurs negatives ; 0,5 n'en a perdu aucun.
        "gamma": 0.5,
    }
    diag["local"] = (rx0 + x0, y0, x1 - x0, y1 - y0)

    # Validation : la zone doit se lire avec le pipeline du client.
    crop = ecran[y0:y1, rx0 + x0:rx0 + x1]
    s._zone_coords_external = {"gamma": zone["gamma"]}
    pos = s._process_coords_img(crop)
    diag["lecture"] = pos
    if not (pos and pos.get("container_id") and pos.get("x") is not None):
        diag["raison"] = "zone trouvee mais illisible par le pipeline"
        return None, diag
    return zone, diag


def charger():
    import circusvoip_sc_ocr as s
    s.set_logger(lambda _m: None)
    s._ensure_imaging()
    reader = s._get_easy_ocr()
    if reader is None:
        sys.exit("EasyOCR indisponible.")
    return s, reader


def _afficher(nom, zone, diag):
    print(f"\n== {nom}")
    for vue, lignes in (diag.get("lignes") or {}).items():
        print(f"  lignes vues ({vue}) : {len(lignes)}")
        for t in lignes[:8]:
            print(f"     {t}")
    if zone is None:
        print(f"  ECHEC : {diag.get('raison')}")
        if diag.get("ligne"):
            print(f"  ligne retenue : {diag['ligne']}")
        return
    print(f"  ligne retenue ({diag['vue']}) : {diag['ligne']}")
    print(f"  alignement : {diag['alignement']} · vertical : "
          f"{diag.get('vertical')}")
    print(f"  ZONE : {zone}")
    p = diag["lecture"]
    print(f"  lecture : {p.get('zone')} cid={p.get('container_id')} "
          f"x={p.get('x')} y={p.get('y')} z={p.get('z')}")


def main(argv):
    s, reader = charger()
    cv2 = s._cv2
    if argv and argv[0] == "--ecrans":
        import mss
        with mss.mss() as sct:
            for i, mon in enumerate(sct.monitors[1:], 1):
                img = cv2.cvtColor(s._np.array(sct.grab(mon)),
                                   cv2.COLOR_BGRA2BGR)
                zone, diag = detecter_dans_image(
                    s, reader, img, (mon["left"], mon["top"]))
                _afficher(f"ecran {i} ({mon['width']}x{mon['height']})",
                          zone, diag)
        return
    if not argv:
        print(__doc__)
        return
    for chemin in argv:
        img = cv2.imread(chemin)
        if img is None:
            print(f"\n== {chemin} : illisible")
            continue
        zone, diag = detecter_dans_image(s, reader, img)
        _afficher(os.path.basename(chemin), zone, diag)
        out = img.copy()
        rx, ry, rw, rh = diag["region"]
        cv2.rectangle(out, (rx, ry), (rx + rw, ry + rh), (255, 160, 0), 2)
        if diag.get("local"):
            x, y, w, h = diag["local"]
            couleur = (0, 200, 0) if zone else (0, 0, 255)
            cv2.rectangle(out, (x, y), (x + w, y + h), couleur, 2)
        sortie = os.path.splitext(chemin)[0] + "_zone.png"
        cv2.imwrite(sortie, out)
        print(f"  image annotee : {sortie}")


if __name__ == "__main__":
    main(sys.argv[1:])

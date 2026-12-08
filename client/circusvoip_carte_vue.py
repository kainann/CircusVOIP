# -*- coding: utf-8 -*-
# [CircusVOIP 0.5] Copie du prototype proto_carte_starmap 2.46, utilisee par
# circusvoip_phone_carte.py. Deux changements : le message « Aucun lieu... » passe
# sur deux lignes quand la carte est etroite, et l'attribut OpenGL n'est pose que
# si l'application Qt n'existe pas encore.
"""
proto_carte_starmap
===================

Test de la Carte dans la tablette du CircusPhone : Stanton et Pyro, en trois
niveaux. Projet CircusVOIP, plan claude/PLAN_PROTO_CARTE_3D.md. Suite du
test microTech (proto_carte_microtech 1.2).

    systeme : l'etoile et ses planetes (distances comprimees, vraies
              directions), avec leurs cartes
    region  : une planete et ses lunes
    astre   : le globe d'un astre avec sa carte, ses lieux et ses OM

Nyx (2.29) : l'etoile et ses lieux (Levski, gateways, stations, points de
transit) ; 2.45 : Nyx I (en jeu ; sans carte de surface ni lieux, ses OM
seulement) ; Nyx II et III pas encore en jeu.

On entre dans une planete ou une lune en cliquant dessus ; Retour (ou la
touche Retour arriere) remonte d'un niveau. Stanton / Pyro dans la barre.

Dans la vue astre, comme le test microTech : filtres, noms complets ou
courts (« …SM0-22 ») ou point seul, places quand le globe s'arrete ; survol
= nom complet ; clic ou Tab = lieu choisi ; Entree = centrer dessus.

Lancer : double-clic, ou  py proto_carte_starmap.py
Souris : glisser = tourner, clic gauche = entrer / choisir, clic droit =
    retour, molette = zoom (vue astre seulement, 2.7).
Clavier (cliquer d'abord sur la carte) : fleches = tourner, + / - = zoom
    (vue astre seulement),
    Tab / Maj+Tab = astre ou lieu suivant / precedent, Entree = y aller
    (vue astre : centrer), Retour arriere = deselectionner, puis remonter.
Echap : quitter. On peut deplacer la tablette en la tenant par son bord.

Distances a l'echelle (2.2, demande de Kainan) : 1 km en jeu = 1 km sur
la carte, dans chaque vue ; les astres trop petits pour etre vus sont
grossis (signale a cote de la barre d'echelle, en bas a droite).

Zoom comme OreMap (2.4) : clic gauche sur un astre = la camera y vole
(~0,7 s) ; clic droit = retour anime, a l'angle d'avant ; en entrant dans un
astre, on garde l'angle de vue. Les autres planetes restent visibles et
cliquables dans une region.

Molette (2.7, demande de Kainan) : seulement en vue astre (planete ou
lune), vers le curseur : le point de la surface sous le curseur y reste.
En vues systeme et region, la molette ne fait rien : on navigue par clics.

Vol (2.8, Kainan : « le zoom fait retrecir l'astre avant de le faire
grossir ») : la camera glisse d'abord de cote en gardant l'astre vise a la
meme profondeur (il vient au centre sans changer de taille), puis avance
droit dessus ; il grossit regulierement jusqu'a sa vraie taille. Retour :
le meme vol a l'envers. Plus aucun retrecissement ni saut de taille (mesure
sur 73 vols x jusqu'a 72 angles). Connu, pas corrige : un vol d'une region
a une autre passe en ligne droite, souvent a travers l'etoile (deja en 2.7).

Molette en vue astre (2.9, Kainan : « ne doit pas rentrer dans la
planete ») : chaque cran divise l'ALTITUDE par 1,15 (avant : la distance au
centre ; la camera entrait dans l'astre au 10e cran). 2.10 : crans -5 a 14
(choix de Kainan ; 14 = altitude 37 % du rayon). Barre d'echelle : echelle
de la surface au centre de l'ecran. Glisser et fleches : vitesse
proportionnelle a l'altitude.

Carte 2D (2.10, demande de Kainan) : bouton « Carte 2D » en haut a droite en
vue astre, « Carte 3D » au meme endroit pour revenir. Carte de surface a
plat (longitude -180 a 180, nord en haut, repetee a gauche et a droite),
grille de 30 degres, memes lieux, filtres, noms, survol, fiche et clavier
que le globe ; glisser = deplacer ; molette = zoom vers le curseur, de la
carte entiere jusqu'a la meme echelle au sol que le globe au cran 14. Elle
s'ouvre centree sur le point au centre du globe ; zoom : globe par defaut =
carte entiere, cran 14 = zoom maximal, proportionnel entre les deux ; retour
au globe face au centre de la carte (vue d'avant si la carte n'a pas bouge).
Recherche, 2.24 (Kainan) : onglet toujours disponible, toutes vues ;
arborescence du systeme (planetes, leurs lunes, la planete elle-meme, les
lieux en couleur), depliee selon la vue (systeme : planetes repliees ;
region : la planete et ses lunes ; astre : ses lieux) ; le champ cherche
dans tout le systeme ; clic sur un astre : on y va ; sur un lieu : on va a
son astre puis on le centre. Version 2.17, remplacee :
Recherche (2.17, microTech seulement) : onglet « Recherche » colle au bord
gauche ; au clic, un panneau glisse vers la droite (colle au bord gauche,
l'onglet accroche a son bord droit) : champ de recherche en haut (sans
accents, majuscules ni ponctuation ; tous les mots tapes), liste des lieux
par ordre alphabetique, nom dans la couleur du type (suit les filtres).
Clic ou Entree sur un lieu : il est choisi (fiche) et le globe tourne vers
lui (carte 2D : elle se deplace ; une station ramene au globe). Echap ou
l'onglet : le panneau se referme.
Marqueurs perso (2.18-2.19, demande de Kainan) : bouton « Marqueur perso »
dans la barre (vue astre) ; il deplie les filtres des marqueurs perso, un
par type (Cave, Epave, Rochers, Autre), chacun dans sa couleur ; coche =
montre. Les marqueurs eux-memes viendront plus tard (position du joueur,
partage) : ils seront dessines en losange de la couleur de leur type, dans
la recherche, et (2.20) dans les hexagones comme les autres lieux, un rond
par type. Carte 2D : pas de boutons de systeme.
Recentrer = carte entiere. Clic droit = retour a la region, comme sur le
globe. 2.16 : pas de station sur la carte 2D (elles sont dans l'espace ;
filtre Stations grise), elles restent sur le globe a leur altitude. Les noms des lieux evitent l'echelle, l'aide et les boutons de
systeme.

Hexagones (2.13, idee de Kainan ; remplace les regions de la 2.12 ; 2.26 :
seulement si au moins 45 % (2.28) des lieux au sol, marqueurs perso compris,
partagent un hexagone, et 10 lieux au moins ; sinon lieux un a un) :
toute la surface est decoupee une fois pour toutes en hexagones (grille
geodesique, HEXA_FREQUENCE = 3 : 92 cellules dont 12 pentagones, un a
chaque pole), independamment des lieux, pour accueillir aussi les futurs
marqueurs personnels. Hexagone vide : rien. Hexagone occupe : contour et
nombre d'avant-postes ; clic (ou Tab puis Entree) : il s'ouvre et montre
ses avant-postes avec leurs noms, l'hexagone ouvert avant se referme ; clic
dans l'hexagone ouvert : il se referme.
2.14-2.15 (Kainan) : les lieux au sol vont dans les hexagones, villes
comprises (2.20 : marqueurs perso aussi) ; stations et OM, en orbite,
restent a part. Un rond par type (villes jaune, avant-postes rouge-orange,
marqueurs dans la couleur de leur type), cote a cote ;
les filtres retirent leurs ronds, un hexagone sans lieu visible n'est pas
dessine. Contour neutre (trait clair borde de sombre).
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
import unicodedata
from array import array

from PySide6.QtCore import (QCoreApplication, QEasingCurve, QEvent, QObject,  # noqa: E402
                            QParallelAnimationGroup, QPoint, QPointF, QPropertyAnimation,
                            QRect, QRectF, Qt, QTimer, Signal)

if QCoreApplication.instance() is None:        # dans le client, l'application existe deja
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)

from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication,  # noqa: E402
                           QKeySequence, QMatrix4x4, QPainter, QPen, QPolygonF, QShortcut,
                           QSurfaceFormat, QTransform, QVector3D)
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLShader,  # noqa: E402
                              QOpenGLShaderProgram, QOpenGLTexture)
from PySide6.QtOpenGLWidgets import QOpenGLWidget  # noqa: E402
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsScene,  # noqa: E402
                               QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
from shiboken6 import VoidPtr  # noqa: E402

# Dossier des donnees (cartes, lieux_astres.json). Version autonome (2.39,
# PyInstaller) : les donnees sont dans le dossier d'extraction du programme.
DOSSIER = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DOSSIER)
import circusvoip_carte_donnees as cd  # noqa: E402
from circusvoip_carte_chargeur import ChargeurCartes  # noqa: E402

VERSION = "2.46 (03/12/2026)"
FOND = (5, 7, 13)

# Couleurs de chaque systeme (comme OreMap) : fond de la carte, etoile,
# halo, couleur des boutons de systeme en bas a droite.
THEMES = {
    "Stanton": {"fond": (5, 7, 13), "etoile": (1.0, 0.95, 0.80), "halo": (255, 236, 190),
                "accent": "#22d3ee", "tuile": (6, 12, 20), "orbite": (0.12, 0.22, 0.32),
                "nom_etoile": "#ffe9b0"},
    "Pyro": {"fond": (16, 8, 3), "etoile": (1.0, 0.40, 0.02), "halo": (255, 110, 10),
             "accent": "#ff7a1a", "tuile": (24, 12, 4), "orbite": (0.30, 0.22, 0.16),
             "nom_etoile": "#ff9a4a"},
    # 2.29 : couleurs choisies par Claude (les donnees du jeu ne donnent pas
    # la couleur de l'etoile de Nyx) : bleu-violet froid.
    "Nyx": {"fond": (7, 7, 16), "etoile": (0.82, 0.86, 1.0), "halo": (175, 190, 255),
            "accent": "#a5b4fc", "tuile": (9, 10, 24), "orbite": (0.20, 0.22, 0.36),
            "nom_etoile": "#c7d2fe"},
}

# Zoom de la vue astre (2.9) : un cran de molette divise l'ALTITUDE de la
# camera par ZOOM_PAS (avant : la distance au centre, et la camera entrait
# dans l'astre au 10e cran). 2.10 : 14 crans au plus (choix de Kainan,
# altitude 37 % du rayon).
ZOOM_PAS = 1.15
# 07/12 (Kainan) : dans l'espace (hors zone d'un astre), vue centree sur le
# joueur, molette autour de lui ; au plus pres, 100 km sur le petit cote.
FOCUS_PAS = 2.0
FOCUS_COTE_MIN_KM = 100.0
ZOOM_CRANS = (-5, 14)
# Hexagones (2.13, idee de Kainan, essai sur microTech seulement) : toute la
# surface est decoupee une fois pour toutes en hexagones (grille geodesique :
# icosaedre subdivise, 12 pentagones dont un a chaque pole), independamment
# des lieux, pour accueillir aussi les futurs marqueurs personnels. Un
# hexagone vide n'est pas dessine. HEXA_FREQUENCE : 2 = 42 cellules,
# 3 = 92, 4 = 162 (10 n^2 + 2).
# 2.26 (Kainan) : hexagones si les lieux au sol (villes, avant-postes,
# marqueurs perso) se regroupent vraiment : au moins PART_HEXA d'entre eux
# partagent un hexagone avec un autre lieu ; et au moins MIN_HEXA lieux
# (2 lieux dans le meme hexagone ne justifient pas d'hexagones). Sinon, lieux
# un a un. (2.22 : seuil de 15 lieux, Pyro IV en avait sans en avoir besoin.)
PART_HEXA = 0.45           # 2.28 (Kainan) : 45 % (50 % en 2.26)
MIN_HEXA = 10
# 2.24 : la recherche est toujours disponible (toutes les vues, tous les astres)
HEXA_FREQUENCE = 3
# 2.31 : un lieu rattache a l'etoile a moins de cette distance d'une planete
# est montre dans la vue region de la planete (bases minieres de Stanton :
# 300 000 km au plus ; stations de Lagrange : 1,29 million de km au moins).
REGION_LIEU_KM = 1.0e6
INTERVALLE_GESTE_MS = 33    # 30 images/s au plus pendant un geste
ARRET_MS = 180              # les noms des lieux se placent apres ce temps sans geste

CATEGORIES = [              # (cle, bouton, couleur, priorite des noms)
    ("ville", "Villes", "#ffc828", 0),
    ("om", "OM", "#50c8ff", 1),
    ("orbite", "Stations", "#b48cff", 2),
    ("site", "Avant-postes", "#ff5a46", 3),
]
COULEUR = {k: QColor(c) for k, _b, c, _p in CATEGORIES}
PRIORITE = {k: p for k, _b, _c, p in CATEGORIES}
LIBELLE = {"ville": "Ville", "om": "Orbital marker", "orbite": "Station en orbite",
           "site": "Avant-poste / site", "perso": "Marqueur perso"}
PRIORITE["perso"] = 1

# Marqueurs personnels (2.18, demande de Kainan) : (cle, nom, couleur). Couleurs
# choisies pour se distinguer des categories du jeu ; dessines en losange.
TYPES_MARQUEUR = [("cave", "Cave", "#c98a3e"), ("epave", "Épave", "#2ee6a6"),
                  ("rochers", "Rochers", "#9aa6b2"), ("autre", "Autre", "#ff6fd8")]
NOM_MARQUEUR = {k: n for k, n, _c in TYPES_MARQUEUR}
COULEUR_MARQUEUR = {k: QColor(c) for k, _n, c in TYPES_MARQUEUR}


def couleur_lieu(l):
    return COULEUR_MARQUEUR[l["type"]] if l["categorie"] == "perso" else COULEUR[l["categorie"]]

GL_FLOAT = 0x1406
GL_TRIANGLES = 0x0004
GL_LINES = 0x0001
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100

VS = """#version 120
attribute vec3 a_pos;
attribute vec2 a_uv;
uniform mat4 u_mvp;
uniform mat4 u_mv;
varying vec2 v_uv;
varying vec3 v_n;
varying vec3 v_p;
void main() {
    gl_Position = u_mvp * vec4(a_pos, 1.0);
    v_uv = a_uv;
    v_n = mat3(u_mv) * a_pos;
    v_p = (u_mv * vec4(a_pos, 1.0)).xyz;
}
"""

# u_mode : 0 couleur unie ; 1 carte, eclairee depuis la camera (vue astre) ;
# 2 carte, eclairee par une direction (vue region) ; 3 carte, eclairee par
# l'etoile placee en u_etoile (vue systeme).
FS = """#version 120
varying vec2 v_uv;
varying vec3 v_n;
varying vec3 v_p;
uniform sampler2D u_tex;
uniform float u_mode;
uniform float u_a_tex;
uniform vec3 u_coul;
uniform vec3 u_soleil;
uniform vec3 u_etoile;
uniform float u_grille;
uniform float u_alpha;
uniform float u_jn;
uniform vec3 u_sol;
// Jour et nuit (0.5) : la normale dans le repere de l'astre se deduit des
// coordonnees de texture (u : longitude -180..180 ; v : latitude -90..90),
// sur le globe comme sur la carte a plat. u_sol : direction de l'etoile dans
// ce repere (rotation de l'astre comprise). 0 nuit, 1 jour, crepuscule doux.
float jour_de(out float d) {
    float lo = radians(-180.0 + 360.0 * v_uv.x);
    float la = radians(-90.0 + 180.0 * v_uv.y);
    d = dot(vec3(cos(la) * cos(lo), cos(la) * sin(lo), sin(la)), u_sol);
    return smoothstep(-0.12, 0.10, d);
}
const vec3 TEINTE_NUIT = vec3(0.015, 0.025, 0.06);
void main() {
    if (u_mode < 0.5) { gl_FragColor = vec4(u_coul, u_alpha); return; }
    if (u_mode > 3.5) {
        vec3 c4 = u_a_tex > 0.5 ? texture2D(u_tex, v_uv).rgb : u_coul;
        if (u_jn > 0.5) {
            float d4;
            float j4 = jour_de(d4);
            c4 = c4 * mix(0.30, 1.0, j4) + (1.0 - j4) * TEINTE_NUIT;
        }
        gl_FragColor = vec4(c4, 1.0);
        return;
    }
    vec3 n = normalize(v_n);
    float e;
    float j = 1.0;
    if (u_jn > 0.5) {
        float d;
        j = jour_de(d);
        if (u_mode < 1.5) e = mix(0.15, 1.0, j) * (0.80 + 0.20 * max(n.z, 0.0));
        else e = mix(0.08, 1.0, j) * (0.50 + 0.50 * max(d, 0.0));
    }
    else if (u_mode < 1.5) e = 0.42 + 0.58 * max(n.z, 0.0);
    else if (u_mode < 2.5) e = 0.38 + 0.62 * max(dot(n, normalize(u_soleil)), 0.0);
    else e = 0.40 + 0.60 * max(dot(n, normalize(u_etoile - v_p)), 0.0);
    vec3 c = u_a_tex > 0.5 ? texture2D(u_tex, v_uv).rgb : u_coul;
    c = c * e + (1.0 - j) * TEINTE_NUIT;
    e = 1.0;
    float g = 0.0;
    if (u_grille > 0.0) {
        float lon = v_uv.x * 360.0;
        float lat = v_uv.y * 180.0;
        float dlo = abs(mod(lon + 15.0, 30.0) - 15.0) * cos(radians(lat - 90.0));
        float dla = abs(mod(lat + 15.0, 30.0) - 15.0);
        g = (min(dlo, dla) < u_grille) ? 0.22 : 0.0;
    }
    gl_FragColor = vec4(mix(c * e, vec3(0.75, 0.85, 1.0), g), 1.0);
}
"""


def vecteur(lat, lon, r=1.0):
    """Repere de l'astre : z = pole nord, x = longitude 0 (comme les donnees)."""
    la, lo = math.radians(lat), math.radians(lon)
    return (r * math.cos(la) * math.cos(lo), r * math.cos(la) * math.sin(lo), r * math.sin(la))


def lire_lieux():
    """{astre: (lieux, om_rayons, source des OM)} ; chaque lieu recoit xyz."""
    with open(os.path.join(DOSSIER, "lieux_astres.json"), encoding="utf-8") as f:
        brut = json.load(f)
    out = {}
    for nom, a in brut.items():
        R = cd.ASTRES[nom]["rayon_km"]
        for p in a["lieux"]:
            r = a["om_rayons"] if p["categorie"] == "om" else 1.0 + max(p["alt_km"] or 0.0, 0.0) / R
            p["xyz"] = QVector3D(*vecteur(p["lat"], p["lon"], r))
            p.setdefault("nom_court", p["nom"])
        out[nom] = (a["lieux"], a["om_rayons"], a["om_source"])
    return out


class Region:
    """Hexagone de la surface d'un astre et les avant-postes qu'il contient
    (2.13 ; 2.12 : regions calculees d'apres les positions)."""
    __slots__ = ("lieux", "centre", "contour", "centre_ll", "contour_ll", "rayon", "_q", "plat", "cellule")

    def __init__(self, lieux, centre, contour, contour_plat=None):
        self.lieux, self.centre, self.contour = lieux, centre, contour
        self.centre_ll = lat_lon(centre)
        self.contour_ll = [lat_lon(v) for v in (contour_plat or contour)]
        # rayon angulaire (radians) : pour ecarter vite une region cachee
        self.rayon = max(math.acos(max(-1.0, min(1.0, sum(p * q for p, q in zip(v, centre)))))
                         for v in contour)
        self._q = None
        self.plat = None            # carte 2D : (contour en degres, longitude de reference, point du nombre)

    def contour_q(self):
        """Contour en QVector3D (cree une fois)."""
        if self._q is None:
            self._q = [QVector3D(*v) for v in self.contour]
        return self._q


def lat_lon(v):
    x, y, z = v
    return math.degrees(math.asin(max(-1.0, min(1.0, z)))), math.degrees(math.atan2(y, x))


def _unitaire(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return tuple(x / n for x in v)


def _enveloppe(points):
    """Enveloppe convexe (chaine monotone), sens trigonometrique."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cote(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    bas, haut = [], []
    for p in pts:
        while len(bas) >= 2 and cote(bas[-2], bas[-1], p) <= 0:
            bas.pop()
        bas.append(p)
    for p in reversed(pts):
        while len(haut) >= 2 and cote(haut[-2], haut[-1], p) <= 0:
            haut.pop()
        haut.append(p)
    return bas[:-1] + haut[:-1]


_PHI = (1 + 5 ** 0.5) / 2
_GRILLES = {}


def grille_hexagones(n):
    """Cellules de la grille geodesique de frequence n : [(centre, contour)],
    vecteurs unitaires du repere de l'astre (z = nord). Centres = sommets de
    l'icosaedre subdivise ; contour = centres des triangles autour, dans
    l'ordre, bords recoupes (arcs). Un sommet de l'icosaedre a chaque pole."""
    if n in _GRILLES:
        return _GRILLES[n]
    V = [(-1, _PHI, 0), (1, _PHI, 0), (-1, -_PHI, 0), (1, -_PHI, 0), (0, -1, _PHI), (0, 1, _PHI),
         (0, -1, -_PHI), (0, 1, -_PHI), (_PHI, 0, -1), (_PHI, 0, 1), (-_PHI, 0, -1), (-_PHI, 0, 1)]
    F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
         (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
         (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    a = _unitaire(V[5])                     # ce sommet va au pole nord
    k = _unitaire((a[1], -a[0], 0.0))       # axe de rotation (a x z)
    ang = math.acos(max(-1.0, min(1.0, a[2])))
    c, s_ = math.cos(ang), math.sin(ang)

    def tourner(v):
        d = sum(p * q for p, q in zip(k, v))
        cr = (k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0])
        return tuple(v[i] * c + cr[i] * s_ + k[i] * d * (1 - c) for i in range(3))
    V = [tourner(_unitaire(v)) for v in V]
    index, P = {}, []

    def sommet(v):
        cle = tuple(round(x, 7) for x in v)
        if cle not in index:
            index[cle] = len(P)
            P.append(v)
        return index[cle]
    autour = {}
    for f in F:
        A, B, C = (V[i] for i in f)
        g = {}
        for i in range(n + 1):
            for j in range(n + 1 - i):
                g[(i, j)] = sommet(_unitaire(tuple((A[t] * i + B[t] * j + C[t] * (n - i - j)) / n
                                                   for t in range(3))))
        tris = []
        for i in range(n):
            for j in range(n - i):
                tris.append((g[(i, j)], g[(i + 1, j)], g[(i, j + 1)]))
                if i + j < n - 1:
                    tris.append((g[(i + 1, j)], g[(i + 1, j + 1)], g[(i, j + 1)]))
        for t in tris:
            m = _unitaire(tuple(sum(P[i][q] for i in t) for q in range(3)))
            for i in t:
                autour.setdefault(i, []).append(m)
    cellules = []
    for i, centre in enumerate(P):
        ref = (0.0, 0.0, 1.0) if abs(centre[2]) < 0.9 else (1.0, 0.0, 0.0)
        e1 = _unitaire((ref[1] * centre[2] - ref[2] * centre[1], ref[2] * centre[0] - ref[0] * centre[2],
                        ref[0] * centre[1] - ref[1] * centre[0]))
        e2 = (centre[1] * e1[2] - centre[2] * e1[1], centre[2] * e1[0] - centre[0] * e1[2],
              centre[0] * e1[1] - centre[1] * e1[0])
        coins = sorted(autour[i], key=lambda v: math.atan2(sum(p * q for p, q in zip(v, e2)),
                                                           sum(p * q for p, q in zip(v, e1))))
        def recoupe(k):                     # bords recoupes : ils restent courbes a l'ecran
            return [_unitaire(tuple(a_[q] + (b_[q] - a_[q]) * t / k for q in range(3)))
                    for a_, b_ in zip(coins, coins[1:] + coins[:1]) for t in range(k)]
        # globe : 2 points par bord (calcul a chaque image) ; carte 2D : 8
        # (contour transforme d'un bloc, les bords y sont tres courbes vers les poles)
        cellules.append((centre, recoupe(2), (e1, e2), [_plan(v, centre, e1, e2) for v in coins], recoupe(8)))
    _GRILLES[n] = cellules
    return cellules


def _plan(v, c, e1, e2):
    """Projection gnomonique de v sur le plan tangent en c."""
    vc = sum(p * q for p, q in zip(v, c))
    return (sum(p * q for p, q in zip(v, e1)) / vc, sum(p * q for p, q in zip(v, e2)) / vc)


def _dans(pt, poly):
    """Point dans un polygone (plan), par comptage des croisements."""
    x, y = pt
    dedans = False
    for (xa, ya), (xb, yb) in zip(poly, poly[1:] + poly[:1]):
        if (ya > y) != (yb > y) and x < xa + (y - ya) * (xb - xa) / (yb - ya):
            dedans = not dedans
    return dedans


CATEGORIES_HEXA = ("ville", "site", "perso")   # dans les hexagones ; stations et OM restent a part
# Ordre des ronds d'un hexagone : villes, avant-postes, puis un rond par type
# de marqueur perso (2.20, Kainan : « ce sont des POI, donc dans les hexagones »).
ORDRE_RONDS = ("ville", "site") + tuple(k for k, _n, _c in TYPES_MARQUEUR)


def cle_rond(l):
    """Rond d'un lieu dans un hexagone : sa categorie, ou le type du marqueur."""
    return l["type"] if l["categorie"] == "perso" else l["categorie"]


def couleur_rond(cle):
    return COULEUR_MARQUEUR[cle] if cle in COULEUR_MARQUEUR else COULEUR[cle]


def hexagones_utiles(lieux):
    """Hexagones d'un astre si ses lieux au sol s'y regroupent vraiment
    (PART_HEXA, MIN_HEXA), sinon aucun."""
    au_sol = sum(1 for l in lieux if l["categorie"] in CATEGORIES_HEXA)
    if au_sol < MIN_HEXA:
        return []
    hexa = hexagones_occupes(lieux, HEXA_FREQUENCE)
    partages = sum(len(h.lieux) for h in hexa if len(h.lieux) >= 2)
    return hexa if partages >= PART_HEXA * au_sol else []


def hexagones_occupes(lieux, n):
    """Hexagones qui contiennent au moins un lieu au sol (villes et
    avant-postes) ; les vides sont omis. Les stations (2.15, Kainan) et les
    OM, en orbite, restent a part."""
    cellules = grille_hexagones(n)
    contenu = {}
    for l in lieux:
        if l["categorie"] not in CATEGORIES_HEXA:
            continue
        v = vecteur(l["lat"], l["lon"])
        # l'hexagone DESSINE qui contient le lieu (parmi les centres les plus
        # proches) ; le centre le plus proche seul ne suit pas exactement le
        # contour dessine
        proches = sorted(range(len(cellules)), key=lambda k: -sum(p * q for p, q in zip(cellules[k][0], v)))[:4]
        i = next((k for k in proches if _dans(_plan(v, cellules[k][0], *cellules[k][2]), cellules[k][3])),
                 proches[0])
        contenu.setdefault(i, []).append(l)
    regions = []
    for i, ls in sorted(contenu.items()):
        r = Region(ls, cellules[i][0], cellules[i][1], cellules[i][4])
        r.cellule = i                  # numero de l'hexagone dans la grille
        regions.append(r)
    return regions


def ease(t):
    """Courbe des vols, celle d'OreMap (lente, rapide, lente)."""
    t = max(0.0, min(1.0, t))
    return 2 * t * t if t < 0.5 else -1 + (4 - 2 * t) * t


def lisse(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def dos_camera(yaw, pitch):
    """Direction du point vise vers la camera (repere d'affichage), pour
    les angles de Carte._camera()."""
    y, p = math.radians(yaw), math.radians(pitch)
    return (-math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y))


def systeme_de(nom):
    return cd.ASTRES[nom]["systeme"]


def a_des_lunes(nom):
    return bool(cd.satellites(nom))


def position_km(nom):
    """Position de l'astre dans le repere d'affichage, en km, A L'ECHELLE :
    X = x du systeme, Y = nord du systeme (z), Z = -y. Vu depuis le nord,
    x vers la droite et y vers le haut."""
    a = cd.ASTRES[nom]
    return (a["x_gm"] * 1e6, 0.0, -a["y_gm"] * 1e6)


def rayon_km(nom):
    return cd.ASTRES[nom]["rayon_km"]


def distance_km(a, b):
    return math.dist(position_km(a), position_km(b))


def etendue_systeme(systeme):
    """Distance a l'etoile de la planete la plus eloignee ; sans planete
    (Nyx, 2.29), du lieu du systeme le plus eloigne. 2.31 : les lieux ne
    changent pas le cadrage d'un systeme qui a des planetes (Nyx Gateway, a
    69,6 Gm de Stanton, aurait rapetisse toute la vue)."""
    e = cd.etoile(systeme)
    d = [distance_km(e, n) for n in cd.planetes(systeme)]
    # 2.45 : ceintures de l'etoile comprises (Nyx : Nyx I a 7,5 Gm, Keeger
    # Belt a 48 Gm ; Stanton et Pyro inchanges)
    d += [a["r_ext_km"] for a in cd.anneaux(systeme) if a["centre"] == e]
    if not d:
        d = [math.dist(position_km(e), position_lieu_km(l)) for l in cd.lieux_systeme(systeme)]
    return max(d)


def position_lieu_km(l):
    """Position d'un lieu du systeme (2.29), meme repere que position_km."""
    return (l["x_gm"] * 1e6, l["z_gm"] * 1e6, -l["y_gm"] * 1e6)


def est_lieu_systeme(x):
    return isinstance(x, dict) and "x_gm" in x


# Filtres des lieux du systeme (2.32 : Points Lagrange ; 2.33, Kainan :
# Gateways, Wikelo, Mining Bases) : (famille, bouton, categorie de la couleur).
# Un bouton n'apparait que si la vue (systeme ou region) a des lieux de sa
# famille : Lagrange, gateways et Wikelo en vue systeme, bases en vue region.
# 2.40 (Kainan) : Points Lagrange, Wikelo et Mining Bases decoches au
# demarrage ; Gateways coche.
FAMILLES_DECOCHEES = {"lagrange", "wikelo", "mining", "rab", "cluster"}   # 2.42-2.43 (Kainan)
FAMILLES = [("lagrange", "Points Lagrange", "orbite"), ("gateway", "Gateways", "orbite"),
            ("wikelo", "Wikelo", "orbite"), ("mining", "Mining Bases", "site"),
            ("rab", "Bases astéroïdes", "site"), ("cluster", "Clusters", "om")]   # 2.42 : Pyro
_FAMILLE_DE_LIBELLE = {"Station de Lagrange": "lagrange", "Point de Lagrange": "lagrange",
                       "Station de Lagrange hors service (Pyrotechnic Amalgamated)": "lagrange",
                       "Station (gateway)": "gateway", "Station (Wikelo Emporium)": "wikelo",
                       "Base minière": "mining", "Base minière abandonnée": "mining",
                       "Base sur astéroïde abandonnée": "rab", "Amas d'astéroïdes": "cluster"}


def famille(l):
    """Famille filtrable d'un lieu du systeme, ou None (Levski, stations de
    Nyx, points de transit : toujours montres)."""
    return _FAMILLE_DE_LIBELLE.get(l["libelle"])



def nom_carte(l):
    """Nom ecrit sur la carte (2.32, Kainan : limiter le texte des stations
    de Lagrange) : « HUR-L1 » pour « HUR-L1 Green Glade Station » ; le nom
    complet reste au survol, dans la fiche et la recherche."""
    if l["libelle"] == "Station de Lagrange" and re.match(r"^[A-Z]{3}-L\d ", l["nom"]):
        return l["nom"].split(" ", 1)[0]      # 2.43 : pas « Rod's » pour Rod's Fuel 'N Supplies
    return l["nom"]


def etendue_lunes(planete):
    return max([distance_km(planete, l) for l in cd.satellites(planete)] or [rayon_km(planete) * 4])


def km_lisible(km):
    if km >= 1e6:
        v = f"{km / 1e6:.2f}".rstrip("0").rstrip(".")
        return f"{v} million{'s' if km >= 2e6 else ''} de km".replace(".", ",")
    if km >= 10:
        return f"{km:,.0f} km".replace(",", " ")
    return f"{km:.1f} km".replace(".", ",")


def affiche(nom):
    """Nom d'astre affiche avec une majuscule (2.25, Kainan : « MicroTech » ;
    les donnees du jeu ecrivent « microTech »). Les noms de lieux restent
    tels que CIG les ecrit."""
    return nom[:1].upper() + nom[1:]


def fil(vue):
    """Fil d'Ariane : Stanton › Crusader › Daymar."""
    genre, nom = vue
    if genre == "systeme":
        return nom
    sys_ = systeme_de(nom)
    if genre == "region":
        return f"{sys_}  ›  {affiche(nom)}"
    p = cd.planete_de(nom)
    return (f"{sys_}  ›  {affiche(nom)}" if p == nom
            else f"{sys_}  ›  {affiche(p)}  ›  {affiche(nom)}")


# ======================================================================
#  La carte
# ======================================================================

class Carte(QOpenGLWidget):
    """Les trois vues (systeme, region, astre) dans UN espace a l'echelle :
    les distances sont vraies (1 km en jeu = 1 km sur la carte), la camera
    vole d'une vue a l'autre comme dans OreMap.

    Clic gauche sur un astre : on y va (animation ~0,7 s) ; clic droit,
    Retour ou Retour arriere : on revient, a l'angle qu'on avait avant
    d'entrer. La molette zoome, en vue astre seulement.

    Tailles : un astre trop petit pour etre vu dans la vue courante est
    grossi (« echelle des tailles » de la vue) ; en vue astre, tout est a sa
    vraie taille. Les astres de moins de quelques pixels sont dessines par
    un repere. Positions calculees en double precision cote Python,
    relatives au point vise : la carte graphique (float) reste precise de
    100 millions de km au metre."""

    vue_changee = Signal(object)
    marqueurs_change = Signal()         # marqueurs perso ou leurs filtres changes
    plat_change = Signal(bool)          # carte 2D affichee ou non
    systeme_change = Signal(str)

    PITCH = {"systeme": 58.0, "region": 42.0, "astre": 12.0}
    RECUL_ASTRE = 3.6         # vue astre : camera a 3,6 rayons du centre
    DUREE_ANIM = 0.7          # s, comme OreMap

    def __init__(self, facteur, parent=None):
        super().__init__(parent)
        fmt = QSurfaceFormat()
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.f = facteur
        self.vue = ("systeme", "Stanton")
        c, d, p, t = self.cadrage(self.vue)
        self.cible, self.base, self.pitch, self.taille = c, d, p, t
        self.yaw = 0.0
        self.zoom = 1.0
        self.cameras = {}            # vue -> (yaw, pitch, zoom) a la sortie
        self.focus_km = None         # vues systeme/region : point suivi (joueur dans l'espace)
        self.lieux = lire_lieux()
        self.filtres = {k for k, *_ in CATEGORIES} | {"perso"}   # marqueurs perso : toujours
        self.marqueurs = {}             # astre -> [marqueurs perso] (a venir : position, partage)
        self.filtres_marqueurs = {k for k, _n, _c in TYPES_MARQUEUR}   # types de marqueurs montres (2.19)
        self.ecran = []              # vue astre : (lieu, QPointF) visibles, hors regions fermees
        self._regions = {}           # astre -> [Region] (calculees a la premiere visite)
        self.regions_ecran = []      # (Region, QPolygonF, QPointF du nombre ou None) a l'ecran
        self.region_ouverte = None   # region dont les avant-postes sont affiches
        self.corps_ecran = []        # (nom, QPointF, rayon px a l'ecran)
        self.lieux_sys_ecran = []    # vue systeme : (lieu du systeme, QPointF) (2.29, Nyx)
        self.familles_masquees = set(FAMILLES_DECOCHEES)   # filtres des lieux du systeme decoches (2.32-2.40)
        self._occupe_noms = []       # zones prises par les reperes et noms des astres
        self.noms = []
        self.survol = None
        self.choisi = None
        self._tuile_survol = None
        self._glisse = None
        self._appui = None
        self._bouton = None
        self._en_geste = False
        self._dernier = 0.0
        self._anim = None
        self._vue_avant = self.vue      # vue de depart du vol en cours
        self._recul = False             # vol vers une vue plus large (retour)
        self._e_anim = None             # avancement du vol (courbe ease), None hors vol
        self._surdessin = None          # vol : (astre suivi, rayon dessine en km)
        self.plat = False               # vue astre : carte 2D (2.10)
        # Jour et nuit (0.5) : fonctions donnees par l'application, None sans
        # mesure. rotation(nom) -> angle de l'astre (degres) ; soleil_local(nom)
        # -> direction de l'etoile dans le repere de l'astre.
        self.rotation = None
        self.soleil_local = None
        self.marge_gauche = 0.0         # largeur couverte par le panneau de recherche ouvert
        self.zones_gauche = []          # onglet / panneau de recherche (les noms les evitent)
        self.plat_lon = 0.0             # carte 2D : centre (degres) et cran de zoom
        self.plat_lat = 0.0
        self.plat_cran = 0
        self._prog = None
        self._quad = None
        self._sphere = None
        self._cercle = None
        self._tex = {}
        self.ms_dessin = 0.0
        self.police = QFont()
        self.police.setPixelSize(max(9, round(9.5 * facteur)))
        self.police_gras = QFont(self.police)
        self.police_gras.setBold(True)
        self.police_corps = QFont(self.police)
        self.police_corps.setPixelSize(max(10, round(11 * facteur)))
        self.police_corps.setBold(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setContextMenuPolicy(Qt.PreventContextMenu)
        self._prochain = QTimer(self)
        self._prochain.setSingleShot(True)
        self._prochain.setTimerType(Qt.PreciseTimer)
        self._prochain.timeout.connect(self.update)
        self._arret = QTimer(self)
        self._arret.setSingleShot(True)
        self._arret.timeout.connect(self._fin_geste)
        self._minuterie_anim = QTimer(self)
        self._minuterie_anim.setTimerType(Qt.PreciseTimer)
        self._minuterie_anim.setInterval(INTERVALLE_GESTE_MS)
        self._minuterie_anim.timeout.connect(self._pas_anim)
        self.chargeur = ChargeurCartes(os.path.join(DOSSIER, "cartes"), self)
        self.chargeur.carte_prete.connect(lambda _n, _r: self.update())
        self.chargeur.precharger(cd.planetes("Stanton"), True)

    # ------------------------------------------------------------ vues
    def systeme_vu(self):
        return self.vue[1] if self.vue[0] == "systeme" else systeme_de(self.vue[1])

    def cadrage(self, vue):
        """(cible km, recul km, pitch, echelle des tailles km) d'une vue."""
        genre, nom = vue
        if genre == "systeme":
            ext = etendue_systeme(nom)
            return (0.0, 0.0, 0.0), ext * 3.3, self.PITCH["systeme"], ext
        if genre == "region":
            ext = etendue_lunes(nom)
            return position_km(nom), ext * 3.1, self.PITCH["region"], ext
        R = rayon_km(nom)
        return position_km(nom), R * self.RECUL_ASTRE, self.PITCH["astre"], R * 0.2

    def dist(self):
        """Distance de la camera au point vise. Vue astre : le zoom divise
        l'altitude (la camera ne descend jamais sous la surface)."""
        if self.vue[0] == "astre":
            R = rayon_km(self.vue[1])
            return R + (self.base - R) / self.zoom
        return self.base / self.zoom

    def cran(self):
        """Numero du cran de zoom (0 : vue par defaut)."""
        return round(math.log(self.zoom) / math.log(ZOOM_PAS))

    def _etat(self):
        return (self.cible, self.dist(), self.yaw, self.pitch, self.taille)

    def aller(self, vue, anime=True, angle=None):
        """Va a une vue. angle : (yaw, pitch, zoom) a reprendre (retour),
        sinon celui garde pour cette vue, sinon celui par defaut ; en vue
        astre, on garde l'angle courant (on s'approche de face, comme
        OreMap)."""
        if vue == self.vue and self._anim is None:
            return
        if self.plat:
            self._vers_3d()                     # le vol part de la vue 3D equivalente
        sys_avant = self.systeme_vu()
        self.quitter_focus()
        self.cameras[self.vue] = (self.yaw, self.pitch, self.zoom)
        depart = self._etat()
        cible, base, pitch, taille = self.cadrage(vue)
        yaw, zoom = self.yaw, 1.0
        if angle is not None:
            yaw, pitch, zoom = angle
        elif vue[0] == "astre":
            pitch = self.pitch if self.vue[0] != "systeme" else pitch
        elif vue in self.cameras:
            yaw, pitch, zoom = self.cameras[vue]
        elif vue[0] == "systeme":
            yaw = 0.0
        if vue[0] == "region":
            self.chargeur.precharger(cd.satellites(vue[1]), True)
        self._vue_avant = self.vue
        self.region_ouverte = None
        niveau = {"systeme": 0, "region": 1, "astre": 2}
        self._recul = niveau[vue[0]] < niveau[self.vue[0]]
        self.vue = vue
        self.survol = None
        self.choisi = None
        self.noms = []
        arrivee = (cible, base / zoom, yaw, pitch, taille)
        if not anime or sys_avant != self.systeme_vu():
            self._poser(arrivee, zoom)
        else:
            self._anim = (time.perf_counter(), depart, arrivee, zoom)
            self._en_geste = True
            self._minuterie_anim.start()
            self._pas_anim()
        self.vue_changee.emit(vue)

    # ------------------------------------------------------------ focus (07/12)
    def suivre_point(self, monde_km):
        """Vues systeme et region : centre la vue sur ce point (le joueur
        dans l'espace) ; la molette zoome alors autour de lui."""
        if self.vue[0] == "astre" or self._anim is not None or self.plat:
            return
        self.focus_km = tuple(float(c) for c in monde_km)
        self.cible = self.focus_km
        self.noms = []
        self.update()

    def quitter_focus(self):
        """Retour au cadrage normal de la vue (zoom 1, centre de la vue)."""
        if self.vue[0] == "astre" or (self.focus_km is None and self.zoom == 1.0):
            self.focus_km = None
            return
        self.base /= self.zoom
        self.taille /= self.zoom
        self.zoom = 1.0
        self.focus_km = None

    def _zoom_focus_max(self):
        _proj, fov = self._projection()
        # fov est l'angle du petit cote de la carte (cf. _projection)
        cote = min(self.width(), self.height()) / max(1, self.height())
        d_min = FOCUS_COTE_MIN_KM / 2.0 / (math.tan(math.radians(fov) / 2.0) * cote)
        return max(1.0, self.base / d_min)

    def zoomer_focus(self, sens):
        if self.focus_km is None:
            return False
        z = max(1.0, min(self._zoom_focus_max(), self.zoom * FOCUS_PAS ** sens))
        if z == self.zoom:
            return False
        self.zoom = z
        self.noms = []
        self.update()
        return True

    def _poser(self, etat, zoom):
        cible, dist, yaw, pitch, taille = etat
        self.cible, self.yaw, self.pitch, self.taille = cible, yaw, pitch, taille
        self.zoom = zoom
        if self.vue[0] == "astre":
            R = rayon_km(self.vue[1])
            self.base = R + (dist - R) * zoom
        else:
            self.base = dist * zoom
        self._anim = None
        self._e_anim = None
        self._surdessin = None
        self._minuterie_anim.stop()
        self._en_geste = False
        self.noms = []
        self.update()

    def _pas_anim(self):
        """Une image du vol (comme OreMap : ~0,7 s, courbe « ease »).

        Vers un astre (clic gauche) : la camera glisse d'abord de cote en
        gardant la cible A LA MEME PROFONDEUR, qui revient au centre sans
        changer de taille (35 % du vol) ; puis elle avance droit sur la
        cible. Au retour (clic droit, vue plus large), c'est le meme vol a
        l'envers : on recule face a l'astre qu'on quitte, puis la camera
        glisse en le gardant a la meme profondeur.

        2.6 : la cible sortait de l'ecran pendant le vol. 2.8 (Kainan : « le
        zoom fait retrecir l'astre avant de le faire grossir ») : en centrant,
        la camera suivait le point vise, donc un astre au premier plan
        s'eloignait (jusqu'a -32 % avant de grossir) ; et l'echelle des
        tailles baissait plus vite que le recul (jusqu'a -65 %). Le mode
        (aller ou retour) se choisit au niveau des vues, plus a la distance
        (Crusader -> region de Hurston etait traite en retour)."""
        if self._anim is None:
            self._minuterie_anim.stop()
            return
        t0, (c0, d0, y0, p0, s0), (c1, d1, y1, p1, s1), zoom = self._anim
        t = min(1.0, (time.perf_counter() - t0) / self.DUREE_ANIM)
        dy = (y1 - y0 + 180.0) % 360.0 - 180.0
        self._surdessin = None
        V = tuple(b - a for a, b in zip(c0, c1))         # du point vise de depart a celui d'arrivee
        F = 0.35 if math.sqrt(sum(v * v for v in V)) > 1e-9 * max(d0, d1) else 0.0

        def log_interp(a, b, u):
            return math.exp(math.log(a) + (math.log(b) - math.log(a)) * u)

        def k_a(nom, avance):
            garde, self._e_anim = self._e_anim, avance
            k = self._k_taille(nom)
            self._e_anim = garde
            return k

        def taille_suivie(nom, d, u, ga, gb, tenir):
            """Echelle des tailles pour que l'astre suivi (au centre, a la
            distance d) passe regulierement de la taille ga a gb a l'ecran
            (en rayon / distance). tenir (« debut » ou « fin ») : l'astre est
            a sa vraie taille a l'autre bout ; on tient la taille grossie de
            ce cote-la tant que sa vraie taille ne l'a pas depassee, puis on
            la relache en douceur (pas de saut a l'arrivee)."""
            g = ga ** (1.0 - u) * gb ** u
            if tenir:
                ref = ga if tenir == "debut" else gb
                vraie = rayon_km(nom) / d
                g = max(g, ref * max(0.0, min(1.0, 2.0 - vraie / ref)))
            return d * g / self._k_taille(nom)

        if not self._recul:
            b0 = dos_camera(y0, p0)
            bv = sum(x * y for x, y in zip(b0, V))
            r0 = d0 - bv                     # profondeur de la cible vue de la camera de depart
            devant = r0 > 0
            if t < F:
                # La camera glisse de cote en gardant la cible a la meme
                # profondeur : elle revient au centre sans changer de taille.
                u = lisse(t / F)
                self.cible = tuple(a + u * v for a, v in zip(c0, V))
                d = r0 + (1.0 - u) * bv if devant else d0
                self.yaw, self.pitch = y0, p0
                self.taille = s0
                self._e_anim = 0.0
            else:
                u = ease((t - F) / (1.0 - F)) if F < 1.0 else 1.0
                dm = r0 if (F > 0 and devant) else d0
                self.cible = c1
                d = log_interp(dm, d1, u)
                self.yaw, self.pitch = y0 + dy * u, p0 + (p1 - p0) * u
                self._e_anim = u
                nom = self.vue[1] if self.vue[1] in cd.ASTRES else None
                if nom is None:
                    self.taille = log_interp(s0, s1, u)
                else:
                    # L'astre vise ne retrecit pas avant de grossir : s'il
                    # arrive a sa vraie taille, il garde sa taille de depart
                    # jusqu'a ce qu'elle prenne le relais ; s'il arrive
                    # grossi, il va regulierement d'une taille a l'autre.
                    ga, gb = k_a(nom, 0.0) * s0 / dm, k_a(nom, 1.0) * s1 / d1
                    vraie = rayon_km(nom) / d1 >= gb
                    self.taille = taille_suivie(nom, d, u, ga, gb, "debut" if vraie else None)
                    if vraie:
                        # Il grossit regulierement des que la camera avance,
                        # jusqu'a sa vraie taille a l'arrivee.
                        a1 = rayon_km(nom) / d1
                        self._surdessin = (nom, d * ga ** (1.0 - u) * a1 ** u)
        else:
            b1 = dos_camera(y1, p1)
            bv = sum(x * y for x, y in zip(b1, V))
            r1 = d1 + bv                     # profondeur de l'astre quitte vue de la camera d'arrivee
            devant = r1 > 0
            G = 1.0 - F
            if t < G:
                u = ease(t / G)
                dm = r1 if (F > 0 and devant) else d1
                self.cible = c0
                d = log_interp(d0, dm, u)
                self.yaw, self.pitch = y0 + dy * u, p0 + (p1 - p0) * u
                self._e_anim = u
                nom = self._vue_avant[1]
                # L'astre quitte ne repasse pas sous sa taille d'arrivee.
                ga, gb = k_a(nom, 0.0) * s0 / d0, k_a(nom, 1.0) * s1 / dm
                vraie = rayon_km(nom) / d0 >= ga
                self.taille = taille_suivie(nom, d, u, ga, gb, "fin" if vraie else None)
                if vraie:
                    a0 = rayon_km(nom) / d0
                    self._surdessin = (nom, d * a0 ** (1.0 - u) * gb ** u)
            else:
                u = lisse((t - G) / F) if F > 0 else 1.0   # 2.23 : F = 0 (meme point vise) -> plus de division par zero
                self.cible = tuple(a + u * v for a, v in zip(c0, V))
                d = r1 - u * bv if devant else d1
                self.yaw, self.pitch = y1, p1
                self.taille = s1
                self._e_anim = 1.0
        self.zoom = 1.0
        self.base = d
        if t >= 1.0:
            self._poser((c1, d1, y1, p1, s1), zoom)
            self.vue_changee.emit(self.vue)
            return
        self.update()

    def entrer(self, nom):
        """Clic sur un astre. Une planete qui a des lunes : sa region (depuis
        le systeme, ou depuis une autre region) ; sinon l'astre lui-meme."""
        a = cd.ASTRES[nom]
        if a["genre"] == "etoile":
            return self.aller(("systeme", a["systeme"]))
        if a["genre"] == "planete" and a_des_lunes(nom):
            if self.vue[0] == "systeme" or cd.planete_de(self.vue[1]) != nom:
                return self.aller(("region", nom))
        self.aller(("astre", nom))

    def remonter(self):
        """Retour, a l'angle qu'on avait avant d'entrer."""
        genre, nom = self.vue
        if genre == "systeme":
            return
        if genre == "astre":
            p = cd.planete_de(nom)
            if a_des_lunes(p):
                vue = ("region", p)
            else:
                vue = ("systeme", systeme_de(nom))
        else:
            vue = ("systeme", systeme_de(nom))
        self.aller(vue, angle=self.cameras.get(vue))

    def recentrer(self):
        if self.plat:                               # carte 2D : la carte entiere
            self.plat_cran, self.plat_lon, self.plat_lat = 0, 0.0, 0.0
            self._borner_plat()
            return self.demander_rendu()
        self.quitter_focus()                        # 07/12 : fin du suivi du joueur
        self.cameras.pop(self.vue, None)
        self._vue_avant = self.vue
        self._recul = False
        cible, base, pitch, taille = self.cadrage(self.vue)
        yaw = 0.0 if self.vue[0] == "systeme" else self.yaw
        self._anim = (time.perf_counter(), self._etat(), (cible, base, yaw, pitch, taille), 1.0)
        self._en_geste = True
        self._minuterie_anim.start()

    def changer_systeme(self, s):
        self.cameras = {}
        self.aller(("systeme", s), anime=False)
        self.systeme_change.emit(s)

    # ------------------------------------------------------------ rendu
    def demander_rendu(self, geste=True):
        if geste:
            self._en_geste = True
            self.noms = []
            self._arret.start(ARRET_MS)
        if self._prochain.isActive():
            return
        attente = INTERVALLE_GESTE_MS - (time.perf_counter() - self._dernier) * 1000
        self._prochain.start(max(0, int(attente)))

    def _fin_geste(self):
        if self._anim is not None:
            return
        self._en_geste = False
        self.update()

    def _vbo(self, data):
        buf = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        buf.create()
        buf.bind()
        octets = data.tobytes()
        buf.allocate(VoidPtr(octets), len(octets))
        buf.release()
        return buf, len(data) // 5

    def initializeGL(self):
        prog = QOpenGLShaderProgram(self)
        ok = prog.addShaderFromSourceCode(QOpenGLShader.Vertex, VS)
        ok = prog.addShaderFromSourceCode(QOpenGLShader.Fragment, FS) and ok
        prog.bindAttributeLocation("a_pos", 0)
        prog.bindAttributeLocation("a_uv", 1)
        if not (prog.link() and ok):
            print("Erreur des shaders :", prog.log())
            return
        self._prog = prog
        n_lat, n_lon = 48, 96
        sph = array("f")

        def s(i, j):
            return vecteur(-90.0 + 180.0 * i / n_lat, -180.0 + 360.0 * j / n_lon) + (j / n_lon, i / n_lat)
        for i in range(n_lat):
            for j in range(n_lon):
                a, b, c, d = s(i, j), s(i, j + 1), s(i + 1, j + 1), s(i + 1, j)
                for v in (a, b, c, a, c, d):
                    sph.extend(v)
        self._sphere = self._vbo(sph)
        cer = array("f")
        n = 720
        for k in range(n):
            a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
            cer.extend((math.cos(a0), 0.0, math.sin(a0), 0.0, 0.0))
            cer.extend((math.cos(a1), 0.0, math.sin(a1), 0.0, 0.0))
        self._cercle = self._vbo(cer)
        quad = array("f")
        for lon, lat, u, v in ((-180, -90, 0, 0), (180, -90, 1, 0), (180, 90, 1, 1),
                               (-180, -90, 0, 0), (180, 90, 1, 1), (-180, 90, 0, 1)):
            quad.extend((lon, lat, 0.0, u, v))
        self._quad = self._vbo(quad)
        self.context().aboutToBeDestroyed.connect(self._liberer)

    def _liberer(self):
        """Rend la memoire (fermeture de la carte), contexte OpenGL courant."""
        if self._sphere is None:
            return
        self.chargeur.arreter()
        self.chargeur.oublier()
        self.makeCurrent()
        for t in self._tex.values():
            t.destroy()
        self._tex = {}
        for b in [self._sphere, self._cercle, getattr(self, "_quad", None)] + list(self.__dict__.get("_vbo_anneaux", {}).values()):
            if b is not None:
                b[0].destroy()
        self.__dict__.pop("_vbo_anneaux", None)
        self._sphere = self._cercle = self._quad = None
        self.doneCurrent()

    def _texture(self, nom, reduite):
        cle = (nom, reduite)
        if cle in self._tex:
            return self._tex[cle]
        img = self.chargeur.image(nom, reduite)
        if img is None:
            return self._tex.get((nom, not reduite))   # l'autre taille, en attendant
        tex = QOpenGLTexture(img, QOpenGLTexture.GenerateMipMaps)
        tex.setMinificationFilter(QOpenGLTexture.LinearMipMapLinear)
        tex.setMagnificationFilter(QOpenGLTexture.Linear)
        tex.setWrapMode(QOpenGLTexture.DirectionS, QOpenGLTexture.Repeat)
        tex.setWrapMode(QOpenGLTexture.DirectionT, QOpenGLTexture.ClampToEdge)
        self._tex[cle] = tex
        self.chargeur.oublier(nom, reduite)
        return tex

    def _projection(self):
        w, h = max(1, self.width()), max(1, self.height())
        fov = 35.0 if w >= h else math.degrees(2 * math.atan(math.tan(math.radians(17.5)) * h / w))
        proj = QMatrix4x4()
        d = self.dist()
        proj.perspective(fov, w / h, d * 0.002, d * 1000.0)
        return proj, fov

    def _camera(self):
        cam = QMatrix4x4()
        cam.translate(0.0, 0.0, -self.dist())
        cam.rotate(self.pitch, 1.0, 0.0, 0.0)
        cam.rotate(self.yaw, 0.0, 1.0, 0.0)
        return cam

    def _rel(self, p):
        """Position relative au point vise (double precision, puis float)."""
        return QVector3D(p[0] - self.cible[0], p[1] - self.cible[1], p[2] - self.cible[2])

    def _visibles(self):
        """Astres montres dans la vue : etoile et planetes du systeme ; les
        lunes de la planete de la region (ou de l'astre) visee."""
        s = self.systeme_vu()
        p_vue = None if self.vue[0] == "systeme" else cd.planete_de(self.vue[1])
        out = []
        for n, a in cd.ASTRES.items():
            if a["systeme"] != s:
                continue
            if a["genre"] == "lune" and a["parent"] != p_vue:
                continue
            out.append(n)
        return out

    def _k_taille(self, nom):
        """Part de l'echelle des tailles donnee a un astre grossi."""
        a = cd.ASTRES[nom]
        if a["genre"] == "etoile":
            return 0.03
        if a["genre"] == "lune":
            return 0.028
        k = min(0.045, max(0.024, 0.028 + 0.008 * math.log10(a["rayon_km"] / 400.0)))
        # Planete de la region : grossie a 4,5 %. Pendant un vol, le passage
        # se fait en douceur (2.8 ; avant, saut au clic).
        e = self._e_anim
        if e is None or self._vue_avant == self.vue:
            e = 1.0                             # hors vol, ou Recentrer
        w = e if (self.vue[0] == "region" and nom == self.vue[1]) else 0.0
        if self._vue_avant[0] == "region" and nom == self._vue_avant[1]:
            w = max(w, 1.0 - e)
        return k + (0.045 - k) * w

    def _jour_nuit(self, nom):
        """(angle de dessin, direction de l'etoile dans le repere de l'astre)
        ou None si la rotation de l'astre n'est pas connue.

        Vue astre : globe dans son propre repere (angle 0), comme les lieux,
        les marqueurs et le joueur ; c'est la nuit qui tourne. Vues region et
        systeme : globe tourne de son vrai angle, la face eclairee regarde
        l'etoile. Pendant un vol, passage progressif de l'un a l'autre."""
        if self.rotation is None or self.soleil_local is None or cd.ASTRES[nom]["genre"] == "etoile":
            return None
        try:
            th = self.rotation(nom)
            sol = self.soleil_local(nom) if th is not None else None
        except Exception:
            return None
        if th is None or sol is None:
            return None
        e = self._e_anim
        if e is None or self._vue_avant == self.vue:
            e = 1.0
        w = e if self.vue == ("astre", nom) else 0.0
        if self._vue_avant == ("astre", nom):
            w = max(w, 1.0 - e)
        th = (th + 180.0) % 360.0 - 180.0
        return th * (1.0 - w), sol

    def rayon_affiche(self, nom):
        """Rayon dessine (km) : vrai rayon, grossi s'il serait invisible a
        l'echelle des tailles de la vue."""
        if self._surdessin is not None and self._surdessin[0] == nom:
            return max(rayon_km(nom), self._surdessin[1])     # astre suivi pendant un vol
        taille = self.taille if self.vue[0] == "astre" else self.taille / self.zoom
        return max(rayon_km(nom), taille * self._k_taille(nom))

    def paintGL(self):
        t0 = time.perf_counter()
        self._dernier = t0
        p = QPainter(self)
        p.beginNativePainting()
        f = self.context().functions()
        dpr = self.devicePixelRatioF()
        f.glViewport(0, 0, int(self.width() * dpr), int(self.height() * dpr))
        fond = THEMES[self.systeme_vu()]["fond"]
        f.glClearColor(fond[0] / 255, fond[1] / 255, fond[2] / 255, 1.0)
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        proj, fov = self._projection()
        cam = self._camera()
        if self.plat:
            if self._prog is not None:
                self._prog.bind()
                self._prog.setUniformValue1i("u_tex", 0)
                self._dessiner_plat(f)
                self._prog.release()
            self.corps_ecran = []
        elif self._prog is not None:
            f.glEnable(GL_DEPTH_TEST)
            self._prog.bind()
            self._prog.setUniformValue1i("u_tex", 0)
            self._prog.setUniformValue1f("u_alpha", 1.0)   # opaque hors anneaux (2.44)
            self._dessiner_orbites(f, proj, cam)
            self._dessiner_astres(f, proj, cam, fov)
            self._dessiner_anneaux(f, proj, cam)
            self._prog.release()
            f.glDisable(GL_DEPTH_TEST)
        p.endNativePainting()
        if self.plat:
            self._dessiner_grille_plat(p)
            self._projeter_lieux_plat()
            self._projeter_regions_plat()
            self._fermer_regions()
            if not self._en_geste and not self.noms:
                self._placer_noms()
            self._dessiner_lieux(p)
        elif self.vue[0] == "astre" and (self._anim is None or self._vue_avant == self.vue):
            self._projeter_lieux(proj, cam)
            self._fermer_regions()
            if not self._en_geste and not self.noms:
                self._placer_noms()
            self._dessiner_lieux(p)
        else:
            self.ecran = []
            self.regions_ecran = []
        self._projeter_lieux_systeme(proj, cam)
        self._dessiner_reperes_systeme(p)        # 2.42 : sous les astres et leurs noms
        self._dessiner_corps_2d(p)
        self._dessiner_noms_anneaux(p)
        self._dessiner_lieux_systeme(p)
        self._dessiner_echelle(p, fov)
        self._dessiner_tuiles(p)
        self._dessiner_aide(p)
        p.end()
        self.ms_dessin = (time.perf_counter() - t0) * 1000

    def _attributs(self, buf):
        prog = self._prog
        buf.bind()
        prog.enableAttributeArray(0)
        prog.enableAttributeArray(1)
        prog.setAttributeBuffer(0, GL_FLOAT, 0, 3, 20)
        prog.setAttributeBuffer(1, GL_FLOAT, 12, 2, 20)

    def _dessiner_orbites(self, f, proj, cam):
        """Orbites vraies. Cachees quand on est trop pres (ce ne serait plus
        qu'un trait qui passe a cote de l'astre)."""
        prog = self._prog
        self._attributs(self._cercle[0])
        prog.setUniformValue1f("u_mode", 0.0)
        prog.setUniformValue1f("u_grille", 0.0)
        prog.setUniformValue("u_coul", QVector3D(*THEMES[self.systeme_vu()]["orbite"]))
        etoile = cd.etoile(self.systeme_vu())
        d = self.dist()
        for n in self._visibles():
            a = cd.ASTRES[n]
            if a["genre"] == "etoile":
                continue
            centre = etoile if a["genre"] == "planete" else a["parent"]
            r = distance_km(centre, n)
            if d < r * 0.05 or d > r * 400:
                continue
            m = QMatrix4x4()
            m.translate(self._rel(position_km(centre)))
            m.scale(r, 1.0, r)
            prog.setUniformValue("u_mvp", proj * cam * m)
            f.glDrawArrays(GL_LINES, 0, self._cercle[1])
        self._cercle[0].release()

    def _dessiner_astres(self, f, proj, cam, fov):
        prog = self._prog
        w, h = self.width(), self.height()
        focale = 0.5 * h / math.tan(math.radians(fov) / 2)
        theme = THEMES[self.systeme_vu()]
        etoile = cd.etoile(self.systeme_vu())
        prog.setUniformValue("u_etoile", cam.map(self._rel(position_km(etoile))))
        self._attributs(self._sphere[0])
        lointain = self.dist() * 1000.0
        self.corps_ecran = []
        espace = {}                              # nom -> (centre vue camera, rayon dessine, rayon px)
        for n in self._visibles():
            rel = self._rel(position_km(n))
            v = cam.map(rel)
            prof = -v.z()
            if prof <= 0:
                continue
            r = self.rayon_affiche(n)
            rpx = r * focale / prof
            q = (proj * cam).map(rel) if prof < lointain else None
            if q is None:
                continue
            pt = QPointF((q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * h)
            self.corps_ecran.append((n, pt, rpx))
            espace[n] = (v, r, rpx)
            if rpx < 1.5:
                continue                         # repere 2D seulement
            jn = self._jour_nuit(n)
            m = QMatrix4x4()
            m.translate(rel)
            m.rotate(-90.0, 1.0, 0.0, 0.0)       # pole nord vers le haut
            if jn is not None and jn[0]:
                m.rotate(jn[0], 0.0, 0.0, 1.0)  # rotation de l'astre sur lui-meme
            m.scale(r)
            mv = cam * m
            prog.setUniformValue("u_mvp", proj * mv)
            prog.setUniformValue("u_mv", mv)
            if cd.ASTRES[n]["genre"] == "etoile":
                prog.setUniformValue1f("u_mode", 0.0)
                prog.setUniformValue("u_coul", QVector3D(*theme["etoile"]))
                prog.setUniformValue1f("u_grille", 0.0)
                f.glDrawArrays(GL_TRIANGLES, 0, self._sphere[1])
                continue
            vise = self.vue[0] == "astre" and n == self.vue[1]
            tex = self._texture(n, not (vise and rpx > 200))
            prog.setUniformValue1f("u_mode", 1.0 if vise else 3.0)
            prog.setUniformValue1f("u_jn", 1.0 if jn is not None else 0.0)
            if jn is not None:
                prog.setUniformValue("u_sol", QVector3D(*jn[1]))
            prog.setUniformValue1f("u_a_tex", 1.0 if tex is not None else 0.0)
            prog.setUniformValue("u_coul", QVector3D(0.4, 0.4, 0.4))
            prog.setUniformValue1f("u_grille", 0.18 / max(1.0, self.zoom ** 0.7) if (vise and rpx > 150) else 0.0)
            if tex is not None:
                tex.bind(0)
            f.glDrawArrays(GL_TRIANGLES, 0, self._sphere[1])
            if tex is not None:
                tex.release()
        prog.setUniformValue1f("u_grille", 0.0)
        prog.setUniformValue1f("u_jn", 0.0)
        self._sphere[0].release()
        # Lune collee a sa planete a l'ecran (pendant un vol, ou de loin) :
        # ni repere ni nom, et pas de clic par erreur.
        pos = {n: (pt, r) for n, pt, r in self.corps_ecran}
        garde = []
        for n, pt, r in self.corps_ecran:
            a = cd.ASTRES[n]
            if a["genre"] == "lune" and a["parent"] in pos and not (self.vue[0] == "astre" and n == self.vue[1]):
                pp, rp = pos[a["parent"]]
                if math.hypot(pt.x() - pp.x(), pt.y() - pp.y()) < max(rp, 4.5 * self.f) + 12 * self.f:
                    continue
            if self._derriere(n, espace):
                continue
            garde.append((n, pt, r))
        self.corps_ecran = garde

    def _derriere(self, n, espace):
        """Vrai si le centre de n est cache par un astre dessine plus proche
        (2.27) : ni repere, ni nom, ni clic sur une lune passee derriere sa
        planete. L'astre vise n'est jamais cache."""
        if self.vue[0] == "astre" and n == self.vue[1]:
            return False
        v = espace[n][0]
        lv = v.lengthSquared()
        if lv <= 0:
            return False
        for m, (c, R, rpx) in espace.items():
            if m == n or rpx < 1.5:
                continue                         # astre non dessine : ne cache rien
            t = QVector3D.dotProduct(c, v) / lv
            if t <= 0 or t >= 1:
                continue                         # pas entre la camera et n
            if (v * t - c).lengthSquared() < R * R:
                return True
        return False

    # ------------------------------------------------------------ anneaux (2.44)
    def _anneaux_visibles(self):
        """Anneaux a dessiner : celui de l'etoile en vue systeme seulement
        (l'Aaron Halo, de 19 a 20,5 Gm, passe par l'orbite de Crusader : en vue
        region il remplirait l'ecran) ; celui d'un astre quand cet astre est
        montre (Yela : region de Crusader, vue astre)."""
        if self.plat:
            return []
        vis = set(self._visibles())
        out = []
        for a in cd.anneaux(self.systeme_vu()):
            if cd.ASTRES[a["centre"]]["genre"] == "etoile":
                if self.vue[0] == "systeme":
                    out.append(a)
            elif a["centre"] in vis and self.vue[0] != "systeme":
                out.append(a)
        return out

    def _vbo_anneau(self, ratio):
        """Couronne plate de rayon exterieur 1 et interieur ratio (plan XZ),
        360 segments, creee une fois par anneau."""
        cache = self.__dict__.setdefault("_vbo_anneaux", {})
        if ratio not in cache:
            d = array("f")
            n = 360
            for k in range(n):
                a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
                i0 = (ratio * math.cos(a0), 0.0, ratio * math.sin(a0), 0.0, 0.0)
                i1 = (ratio * math.cos(a1), 0.0, ratio * math.sin(a1), 0.0, 0.0)
                o0 = (math.cos(a0), 0.0, math.sin(a0), 0.0, 0.0)
                o1 = (math.cos(a1), 0.0, math.sin(a1), 0.0, 0.0)
                for v in (i0, o0, o1, i0, o1, i1):
                    d.extend(v)
            cache[ratio] = self._vbo(d)
        return cache[ratio]

    def _dessiner_anneaux(self, f, proj, cam):
        """Anneaux translucides dans le plan du systeme, a leurs vraies
        dimensions (donnees du jeu), caches par les astres devant eux
        (profondeur testee, non ecrite). Epaisseur non dessinee (Aaron Halo :
        29 600 km pour 1,5 million de km de large). Largeur inconnue (Nyx) :
        trait fin."""
        anneaux = self._anneaux_visibles()
        if not anneaux:
            return
        prog = self._prog
        prog.setUniformValue1f("u_mode", 0.0)
        prog.setUniformValue1f("u_grille", 0.0)
        f.glEnable(GL_BLEND)
        f.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        f.glDepthMask(False)
        for a in anneaux:
            if a["r_int_km"] >= a["r_ext_km"]:
                self._dessiner_anneau_trait(f, proj, cam, a)
                continue
            buf = self._vbo_anneau(round(a["r_int_km"] / a["r_ext_km"], 6))
            self._attributs(buf[0])
            m = QMatrix4x4()
            m.translate(self._rel(position_km(a["centre"])))
            m.scale(a["r_ext_km"])
            prog.setUniformValue("u_mvp", proj * cam * m)
            prog.setUniformValue("u_mv", cam * m)
            etoile = cd.ASTRES[a["centre"]]["genre"] == "etoile"
            prog.setUniformValue("u_coul", QVector3D(0.62, 0.56, 0.48) if etoile else QVector3D(0.72, 0.74, 0.78))
            prog.setUniformValue1f("u_alpha", 0.20 if etoile else 0.14)
            f.glDrawArrays(GL_TRIANGLES, 0, buf[1])
            buf[0].release()
        f.glDepthMask(True)
        f.glDisable(GL_BLEND)
        prog.setUniformValue1f("u_alpha", 1.0)

    def _dessiner_anneau_trait(self, f, proj, cam, a):
        """Ceinture de largeur inconnue (Nyx, 2.44) : trait fin a son rayon,
        trois cercles serres pour qu'il se voie."""
        prog = self._prog
        self._attributs(self._cercle[0])
        prog.setUniformValue("u_coul", QVector3D(0.62, 0.56, 0.48))
        prog.setUniformValue1f("u_alpha", 0.85)
        for k in (0.996, 1.0, 1.004):
            m = QMatrix4x4()
            m.translate(self._rel(position_km(a["centre"])))
            m.scale(a["r_ext_km"] * k, 1.0, a["r_ext_km"] * k)
            prog.setUniformValue("u_mvp", proj * cam * m)
            f.glDrawArrays(GL_LINES, 0, self._cercle[1])
        self._cercle[0].release()

    def _dessiner_noms_anneaux(self, p):
        """Nom d'un anneau de l'etoile (vue systeme), au point de l'anneau le
        plus bas a l'ecran, hors des zones prises."""
        anneaux = [a for a in self._anneaux_visibles() if cd.ASTRES[a["centre"]]["genre"] == "etoile"]
        if not anneaux:
            return
        proj, _fov = self._projection()
        mvp = proj * self._camera()
        w, h = self.width(), self.height()
        occupe = list(self._occupe_noms) + self._zones_reservees()
        police = QFont(self.police)
        police.setItalic(True)
        fm = QFontMetricsF(police)
        for a in anneaux:
            c = position_km(a["centre"])
            r = (a["r_int_km"] + a["r_ext_km"]) / 2
            pts = []
            for k in range(72):
                t = 2 * math.pi * k / 72
                q = mvp.map(self._rel((c[0] + r * math.cos(t), c[1], c[2] + r * math.sin(t))))
                x, y = (q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * h
                if 0 < x < w and 0 < y < h:
                    pts.append((y, x))
            tw, th = fm.horizontalAdvance(a["nom"]) + 6, fm.height() + 2
            trait = a["r_int_km"] >= a["r_ext_km"]        # ceinture fine : nom sous le trait
            for y, x in sorted(pts, reverse=True):
                b = QRectF(x - tw / 2, y + 3 * self.f if trait else y - th / 2, tw, th)
                if QRectF(0, 0, w, h).contains(b) and not any(b.intersects(o) for o in occupe):
                    p.setFont(police)
                    p.setPen(QColor(190, 175, 150, 200))
                    p.drawText(b, Qt.AlignCenter, a["nom"])
                    occupe.append(b)
                    self._occupe_noms.append(b)           # les noms des lieux l'evitent
                    break

    # ------------------------------------------------------------ reperes et noms des astres
    def _dessiner_halo(self, p):
        from PySide6.QtGui import QRadialGradient
        for n, pt, r in self.corps_ecran:
            if cd.ASTRES[n]["genre"] != "etoile" or r < 3:
                continue
            h = THEMES[self.systeme_vu()]["halo"]
            g = QRadialGradient(pt, r * 2.1)
            g.setColorAt(0.45, QColor(*h, 95))
            g.setColorAt(1.0, QColor(*h, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(pt, r * 2.1, r * 2.1)

    def _rayon_clic(self, rpx, genre):
        """Rayon a l'ecran d'un astre, ou de son repere s'il est trop petit."""
        rep = (6.0 if genre == "etoile" else 4.5 if genre == "planete" else 3.5) * self.f
        return max(rpx, rep) if rpx < 6 * self.f else rpx

    def _dessiner_corps_2d(self, p):
        p.setRenderHint(QPainter.Antialiasing, True)
        self._dessiner_halo(p)
        fm = QFontMetricsF(self.police_corps)
        w, h = self.width(), self.height()
        theme = THEMES[self.systeme_vu()]
        disques = []
        for n, pt, rpx in self.corps_ecran:
            r = self._rayon_clic(rpx, cd.ASTRES[n]["genre"])
            disques.append(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r))
        occupe = list(disques) + [b for b, _t, _g in self.noms]
        reperes_lieux = []                                # 2.29 : reperes des lieux du systeme
        for l, q in self.lieux_sys_ecran:
            r = self._rayon_point(l) + 2 * self.f
            reperes_lieux.append(QRectF(q.x() - r, q.y() - r, 2 * r, 2 * r))
        occupe += reperes_lieux
        self._occupe_noms = occupe

        def ordre(e):
            g = cd.ASTRES[e[0]]["genre"]
            return (0 if e[0] == self.vue[1] else 1, {"etoile": 0, "planete": 1, "lune": 2}[g], -e[2])
        for (n, pt, rpx), propre in sorted(zip(self.corps_ecran, disques), key=lambda e: ordre(e[0])):
            if not (-60 < pt.x() < w + 60 and -60 < pt.y() < h + 60):
                continue
            g = cd.ASTRES[n]["genre"]
            r = self._rayon_clic(rpx, g)
            if rpx < 6 * self.f:
                coul = {"etoile": QColor(*theme["halo"]), "planete": QColor("#7fb4ff"),
                        "lune": QColor("#aab4c2")}[g]
                p.setPen(QPen(QColor(0, 0, 0), 1.0 * self.f))
                p.setBrush(coul)
                p.drawEllipse(pt, r, r)
            if n in (self.survol, self.choisi):
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255, 255, 255) if n == self.choisi else QColor(150, 190, 255),
                              1.6 * self.f))
                p.drawEllipse(pt, r + 4 * self.f, r + 4 * self.f)
            if rpx > 0.42 * min(w, h) or (self.vue[0] == "astre" and n == self.vue[1]):
                continue                         # astre vise : son nom est dans le fil
            tw, th = fm.horizontalAdvance(n) + 8, fm.height() + 2
            e = 4 * self.f
            places = (QRectF(pt.x() - tw / 2, pt.y() + r + e, tw, th),
                      QRectF(pt.x() + r + e, pt.y() - th / 2, tw, th),
                      QRectF(pt.x() - tw / 2, pt.y() - r - e - th, tw, th),
                      QRectF(pt.x() - r - e - tw, pt.y() - th / 2, tw, th))
            b = next((b for b in places if not any(b.intersects(o) for o in occupe if o is not propre)), None)
            if b is None and reperes_lieux:
                # 2.42 : le nom d'un astre passe avant les lieux du systeme
                # (Terminus entoure de bases) : il peut couvrir leurs reperes,
                # jamais un autre astre ni un autre nom
                b = next((b for b in places if not any(b.intersects(o) for o in occupe
                                                       if o is not propre and o not in reperes_lieux)), None)
            if b is None:
                continue
            occupe.append(b)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRoundedRect(b, 3, 3)
            p.setFont(self.police_corps)
            p.setPen(QColor(theme["nom_etoile"]) if g == "etoile" else QColor(255, 255, 255)
                     if g == "planete" else QColor("#c9d1d9"))
            p.drawText(b, Qt.AlignCenter, affiche(n))
        if isinstance(self.choisi, str):
            a = cd.ASTRES[self.choisi]
            if a["genre"] == "etoile":
                l2 = f"Étoile · rayon {km_lisible(a['rayon_km'])}"
            else:
                genre = "Planète" if a["genre"] == "planete" else "Lune"
                centre = cd.etoile(a["systeme"]) if a["genre"] == "planete" else a["parent"]
                n_l = max(0, len(self.lieux.get(self.choisi, ([], 0, ""))[0]) - 6)
                l2 = (f"{genre} · rayon {km_lisible(a['rayon_km'])} · à "
                      f"{km_lisible(distance_km(centre, self.choisi))} de {centre} · "
                      f"{n_l} lieux · Entrée : y aller")
            self._boite(p, 8 + self.marge_gauche, self.height() - 60 * self.f, affiche(self.choisi), l2)

    def _dessiner_echelle(self, p, fov):
        """Barre d'echelle (distances vraies) ; signale les astres grossis."""
        d = self.dist()
        if self.vue[0] == "astre":
            d -= rayon_km(self.vue[1])      # echelle de la surface au centre de l'ecran (2.9)
        km_px = d * 2 * math.tan(math.radians(fov) / 2) / max(1, self.height())
        lat_note = ""
        if self.plat:                       # carte 2D : le long du parallele du centre
            km_px = (math.pi * rayon_km(self.vue[1]) / 180.0) / self._ppd() * math.cos(math.radians(self.plat_lat))
            lat = round(self.plat_lat)
            lat_note = "  à l'équateur" if lat == 0 else f"  à {abs(lat)}° {'N' if lat > 0 else 'S'}"
        cible = 110 * self.f * km_px
        e = 10 ** math.floor(math.log10(cible))
        km = next(m * e for m in (1, 2, 5, 10) if m * e >= cible)
        L = km / km_px
        grossis = any(self.rayon_affiche(n) > rayon_km(n) * 1.01 for n, _pt, rpx in self.corps_ecran
                      if rpx >= 1.5)
        note = "  ·  distances vraies, astres grossis pour être visibles" if grossis else ""
        x1, y = self.width() - 16 * self.f - self._largeur_tuiles(), self.height() - 14 * self.f
        p.setPen(QPen(QColor("#8b949e"), 1.5))
        p.drawLine(QPointF(x1 - L, y), QPointF(x1, y))
        p.drawLine(QPointF(x1 - L, y - 4), QPointF(x1 - L, y + 4))
        p.drawLine(QPointF(x1, y - 4), QPointF(x1, y + 4))
        p.setFont(self.police)
        p.drawText(QRectF(x1 - 900, y - 22 * self.f, 900, 18 * self.f),
                   Qt.AlignRight | Qt.AlignVCenter, km_lisible(km) + lat_note + note)

    def _dessiner_aide(self, p):
        """Rappel des clics, comme OreMap."""
        if isinstance(self.choisi, (str, dict, Region)):
            return
        p.setFont(self.police)
        p.setPen(QColor("#556677"))
        p.drawText(QRectF(12 * self.f + self.marge_gauche, self.height() - 24 * self.f, 600, 18 * self.f),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "Clic gauche : choisir  ·  molette : zoom  ·  clic droit : retour"
                   if self.vue[0] == "astre" else
                   "Clic gauche : zoom  ·  clic droit : retour")

    # ------------------------------------------------------------ boutons de systeme (bas droite)
    def _cote_tuile(self):
        return round(46 * self.f)

    def _largeur_tuiles(self):
        return 0.0 if self.plat else self._cote_tuile() + 12 * self.f

    def _tuiles(self):
        if self.plat:                   # carte 2D : pas de boutons de systeme (2.18, Kainan)
            return {}
        c = self._cote_tuile()
        m, e = 10 * self.f, 6 * self.f
        x = self.width() - m - c
        return {s: QRectF(x, self.height() - m - c - i * (c + e), c, c)
                for i, s in enumerate(reversed(cd.SYSTEMES))}

    def _tuile_sous(self, pos):
        for s, r in self._tuiles().items():
            if r.contains(pos):
                return s
        return None

    def _dessiner_tuiles(self, p):
        """Un bouton par systeme avec son dessin : etoile, orbites, planetes
        a leur vraie direction (distances en racine carree pour le dessin)."""
        p.setRenderHint(QPainter.Antialiasing, True)
        actif = self.systeme_vu()
        police = QFont(self.police_gras)
        police.setPixelSize(max(8, round(6.6 * self.f)))
        police.setLetterSpacing(QFont.AbsoluteSpacing, 0.6 * self.f)
        for s, r in self._tuiles().items():
            t = THEMES[s]
            acc = QColor(t["accent"])
            on = s == actif
            survol = self._tuile_survol == s
            p.setPen(QPen(acc if (on or survol) else QColor(acc.red(), acc.green(), acc.blue(), 110),
                          (1.8 if on else 1.0) * self.f / 1.5))
            p.setBrush(QColor(*t["tuile"], 235))
            p.drawRoundedRect(r, 3 * self.f / 1.5, 3 * self.f / 1.5)
            cx, cy = r.center().x(), r.top() + r.height() * 0.40
            rmax = r.width() * 0.32
            # planetes avec leur orbite ; Nyx (2.30, Kainan : « que les planetes
            # comme logo ») : ses planetes pas encore en jeu, positions des donnees
            pts = [(cd.ASTRES[n]["x_gm"], cd.ASTRES[n]["y_gm"], True) for n in cd.planetes(s)]
            pts += [(x, y, True) for _n, x, y in cd.PLANETES_A_VENIR.get(s, [])]
            dmax = max(math.hypot(x, y) for x, y, _o in pts)
            faible = QColor(acc.red(), acc.green(), acc.blue(), 70 if on else 45)
            for x, y, orbite in pts:
                d = math.hypot(x, y)
                rr = rmax * math.sqrt(d / dmax)
                if orbite:
                    p.setPen(QPen(faible, 0.8))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(QPointF(cx, cy), rr, rr)
                p.setPen(Qt.NoPen)
                p.setBrush(acc if on else QColor(acc.red(), acc.green(), acc.blue(), 160))
                rp = (1.3 if orbite else 0.9) * self.f
                p.drawEllipse(QPointF(cx + x / d * rr, cy - y / d * rr), rp, rp)
            p.setBrush(acc if on else QColor(acc.red(), acc.green(), acc.blue(), 180))
            p.drawEllipse(QPointF(cx, cy), 2.4 * self.f, 2.4 * self.f)
            p.setFont(police)
            p.setPen(acc if on else QColor(acc.red(), acc.green(), acc.blue(), 170))
            p.drawText(QRectF(r.left(), r.bottom() - r.height() * 0.26, r.width(), r.height() * 0.22),
                       Qt.AlignCenter, s.upper())

    # ------------------------------------------------------------ lieux du systeme (2.29, Nyx)
    def _projeter_lieux_systeme(self, proj, cam):
        """Vues systeme et region : lieux rattaches a l'etoile (stations de
        Lagrange, gateways, bases minieres, Levski...), a leur vraie position,
        hors vol. 2.31 : un lieu a moins de REGION_LIEU_KM d'une planete (les
        bases minieres de Stanton, a 300 000 km au plus) est montre dans la
        vue region de cette planete, comme une lune, et pas en vue systeme ;
        les autres (a 1,29 million de km au moins) en vue systeme. Un lieu
        cache par un astre (en 3D, vrai rayon de l'astre) n'est pas montre ;
        un lieu pres d'un astre grossi reste visible (HUR-L1 tombe sur le
        disque de Hurston en vue systeme)."""
        self.lieux_sys_ecran = []
        if self.plat or self.vue[0] == "astre" or (self._anim is not None and self._vue_avant != self.vue):
            return
        w, h = self.width(), self.height()
        mvp = proj * cam
        region = self.vue[1] if self.vue[0] == "region" else None
        # vrai rayon : un astre grossi pour etre visible ne cache pas une
        # station qui est en realite a cote de lui
        spheres = [(cam.map(self._rel(position_km(n))), rayon_km(n))
                   for n, _pt, rpx in self.corps_ecran if rpx >= 1.5]
        for l in self.lieux_du_systeme(self.systeme_vu()):
            if self._region_du_lieu(l) != region:
                continue
            if famille(l) in self.familles_masquees:
                continue
            rel = self._rel(position_lieu_km(l))
            if -cam.map(rel).z() <= 0:
                continue
            q = mvp.map(rel)
            x, y = (q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * h
            if not (-60 < x < w + 60 and -60 < y < h + 60):
                continue
            v = cam.map(rel)
            lv = v.lengthSquared()
            cache = False
            for c, R in spheres:                     # segment camera -> lieu dans une sphere ?
                t = QVector3D.dotProduct(c, v) / lv
                if 0 < t < 1 and (v * t - c).lengthSquared() < R * R:
                    cache = True
                    break
            if not cache:
                self.lieux_sys_ecran.append((l, QPointF(x, y)))

    def _region_du_lieu(self, l):
        """Planete a moins de REGION_LIEU_KM du lieu, ou None (calcule une fois)."""
        cache = self.__dict__.setdefault("_region_lieu", {})
        cle = id(l)
        if cle not in cache:
            # planetes qui ont une vue region (des lunes) : Pyro I n'en a pas,
            # ses points de Lagrange (a 0,83 Gm) restent en vue systeme (2.42)
            p = min([n for n in cd.planetes(l["systeme"]) if a_des_lunes(n)] or [None],
                    key=lambda n: math.dist(position_km(n), position_lieu_km(l)) if n else 0)
            cache[cle] = p if p and math.dist(position_km(p), position_lieu_km(l)) < REGION_LIEU_KM else None
        return cache[cle]

    def _lignes_systeme(self, l):
        """Fiche : distance a l'etoile ; en vue region, a la planete."""
        c = self.vue[1] if self.vue[0] == "region" else cd.etoile(self.systeme_vu())
        d = math.dist(position_km(c), position_lieu_km(l))
        return l["nom"], f"{l['libelle']} · à {km_lisible(d)} de {affiche(c)}"

    def _dessiner_lieux_systeme(self, p):
        """Repere de la couleur de sa categorie (ville : rond jaune ; station :
        rond violet ; point de transit : carre bleu, comme les OM) et nom
        place sans cacher un astre, un autre repere ni un autre nom."""
        if not self.lieux_sys_ecran:
            return
        # Noms : places a l'arret seulement (2.31, CPU : Stanton a 77 lieux),
        # gardes tant que la vue ne bouge pas.
        if not self._en_geste:
            cle = (self.vue, self.yaw, self.pitch, self.zoom, self.base, self.cible,
                   self.width(), self.height(), self.marge_gauche)
            if getattr(self, "_noms_sys_cle", None) != cle:
                self._noms_sys_cle = cle
                self._noms_sys = self._placer_noms_systeme()
            for b, texte, gros in self._noms_sys:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 150))
                p.drawRoundedRect(b, 3, 3)
                p.setFont(self.police_gras if gros else self.police)
                p.setPen(QColor(255, 255, 255))
                p.drawText(b, Qt.AlignCenter, texte)
        if est_lieu_systeme(self.survol) and self.survol is not self.choisi:
            pt = next((q for l, q in self.lieux_sys_ecran if l is self.survol), None)
            if pt is not None:
                self._boite(p, pt.x() + 14 * self.f, pt.y() - 30 * self.f, *self._lignes_systeme(self.survol))
        if est_lieu_systeme(self.choisi):
            self._boite(p, 8 + self.marge_gauche, self.height() - 60 * self.f, *self._lignes_systeme(self.choisi))

    def _dessiner_reperes_systeme(self, p):
        """Reperes des lieux du systeme (2.42 : dessines avant les astres,
        pour que les noms des astres restent lisibles par-dessus)."""
        if not self.lieux_sys_ecran:
            return
        p.setRenderHint(QPainter.Antialiasing, True)
        for l, pt in self.lieux_sys_ecran:
            r = self._rayon_point(l)
            p.setPen(QPen(QColor(0, 0, 0), 1.2 * self.f))
            p.setBrush(COULEUR[l["categorie"]])
            if l["categorie"] == "om":
                p.drawRect(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r))
            else:
                p.drawEllipse(pt, r, r)
            if l is self.choisi or l is self.survol:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255, 255, 255), 1.6 * self.f))
                p.drawEllipse(pt, r + 3 * self.f, r + 3 * self.f)

    def _placer_noms_systeme(self):
        """Noms des lieux du systeme : villes, points, stations, puis bases
        minieres ; un nom qui ne trouve pas de place n'est pas ecrit (le
        repere reste, nom au survol)."""
        occupe = list(self._occupe_noms) + self._zones_reservees()
        cadre = QRectF(0, 0, self.width(), self.height())
        fm, fmg = QFontMetricsF(self.police), QFontMetricsF(self.police_gras)
        noms = []
        for l, pt in sorted(self.lieux_sys_ecran, key=lambda e: PRIORITE[e[0]["categorie"]]):
            if not cadre.contains(pt):
                continue
            gros = l["categorie"] == "ville"
            m = fmg if gros else fm
            texte = nom_carte(l)
            tw, th = m.horizontalAdvance(texte) + 6, m.height() + 2
            e = self._rayon_point(l) + 3 * self.f
            for dx, dy in ((e, -th / 2), (-e - tw, -th / 2), (-tw / 2, -th - e), (-tw / 2, e)):
                b = QRectF(pt.x() + dx, pt.y() + dy, tw, th)
                if cadre.contains(b) and not any(b.intersects(o) for o in occupe):
                    occupe.append(b)
                    noms.append((b, texte, gros))
                    break
        return noms

    def _lieu_systeme_sous(self, pos, marge=None):
        """Lieu du systeme sous le curseur : a moins de 11 px « telephone »,
        ou, avec marge=0, sur son repere (rayon du repere + 2 px)."""
        meilleur, d_min = None, None
        for l, pt in self.lieux_sys_ecran:
            lim = 11 * self.f if marge is None else self._rayon_point(l) + 2 * self.f
            d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
            if d < lim and (d_min is None or d < d_min):
                meilleur, d_min = l, d
        return meilleur

    def changer_famille(self, fam, on):
        """Filtre d'une famille de lieux du systeme (2.32-2.33)."""
        (self.familles_masquees.discard if on else self.familles_masquees.add)(fam)
        if est_lieu_systeme(self.choisi) and famille(self.choisi) in self.familles_masquees:
            self.choisi = None
        self.survol = None
        self._noms_sys_cle = None
        self.update()

    def familles_de_la_vue(self, vue):
        """Familles filtrables presentes dans une vue systeme ou region."""
        if vue[0] not in ("systeme", "region"):
            return set()
        systeme = vue[1] if vue[0] == "systeme" else systeme_de(vue[1])
        region = vue[1] if vue[0] == "region" else None
        return {famille(l) for l in self.lieux_du_systeme(systeme)
                if famille(l) and self._region_du_lieu(l) == region}

    def lieux_du_systeme(self, systeme):
        """Lieux du systeme, crees une fois (le meme objet d'une image a
        l'autre : survol et choix)."""
        cache = self.__dict__.setdefault("_lieux_sys", {})
        if systeme not in cache:
            cache[systeme] = cd.lieux_systeme(systeme)
            for l in cache[systeme]:
                l["systeme"] = systeme
        return cache[systeme]

    def choisir_lieu_systeme(self, l, systeme):
        """Recherche : lieu du systeme choisi (fiche) ; on passe a la vue
        systeme si besoin (il y est toujours visible)."""
        if self.vue != ("systeme", systeme):
            self.aller(("systeme", systeme))
        self.choisi = l
        self.update()

    def _corps_sous(self, pos):
        meilleur, d_min = None, None
        for nom, pt, rpx in self.corps_ecran:
            r = self._rayon_clic(rpx, cd.ASTRES[nom]["genre"])
            d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
            if d <= r + 3 * self.f and (d_min is None or d - r < d_min):
                meilleur, d_min = nom, d - r
        return meilleur

    # ------------------------------------------------------------ vue astre : lieux
    def _projeter_lieux(self, proj, cam):
        nom = self.vue[1]
        R = rayon_km(nom)
        modele = QMatrix4x4()
        modele.translate(self._rel(position_km(nom)))
        modele.rotate(-90.0, 1.0, 0.0, 0.0)
        modele.scale(R)
        mv = cam * modele
        mvp = proj * mv
        w, h = self.width(), self.height()
        centre = mv.map(QVector3D(0, 0, 0))
        self._projeter_regions(mv, mvp)
        self.ecran = []
        for lieu in self.lieux_et_marqueurs(nom):
            if lieu["categorie"] not in self.filtres:
                continue
            pv = mv.map(lieu["xyz"])
            dist = pv.length()
            d = pv / dist
            dc = QVector3D.dotProduct(d, centre)
            disc = dc * dc - centre.lengthSquared() + R * R
            if disc > 0 and dc - math.sqrt(disc) < dist - 1e-3 * R:
                continue                       # cache par le globe
            q = mvp.map(lieu["xyz"])
            self.ecran.append((lieu, QPointF((q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * h)))

    # ------------------------------------------------------------ regions (2.12)
    def _visible(self, l):
        """Lieu montre par les filtres (categories, et types de marqueurs)."""
        return l["categorie"] in self.filtres and (l["categorie"] != "perso" or l["type"] in self.filtres_marqueurs)

    def regions(self):
        """Hexagones de l'astre vise qui contiennent au moins un lieu montre
        par les filtres. Lieux du jeu et marqueurs perso (2.20). Seulement
        si les lieux s'y regroupent vraiment (2.26, hexagones_utiles)."""
        if self.vue[0] != "astre":
            return []
        nom = self.vue[1]
        if nom not in self._regions:
            tous = self.lieux.get(nom, ([], 0, ""))[0] + self.marqueurs.get(nom, [])
            self._regions[nom] = hexagones_utiles(tous)
        return [r for r in self._regions[nom] if any(self._visible(l) for l in r.lieux)]

    def maj_marqueurs(self, nom=None):
        """A appeler quand les marqueurs d'un astre changent : les hexagones
        sont recalcules ; l'hexagone ouvert le reste."""
        nom = nom or self.vue[1]
        ouvert = getattr(self.region_ouverte, "cellule", None)
        self._regions.pop(nom, None)
        self.__dict__.pop("_cache_comptes", None)
        self.region_ouverte = None
        if ouvert is not None and self.vue == ("astre", nom):
            self.region_ouverte = next((r for r in self.regions() if r.cellule == ouvert), None)
        self.noms = []
        self.marqueurs_change.emit()
        self.update()

    def _comptes(self, reg):
        """[(rond, nombre)] des lieux montres de la region, dans l'ordre
        villes, avant-postes, types de marqueurs (garde en memoire jusqu'au
        prochain changement de filtres ou de marqueurs)."""
        cache = self.__dict__.setdefault("_cache_comptes", {})
        out = cache.get(id(reg))
        if out is None:
            n = {}
            for l in reg.lieux:
                if self._visible(l):
                    n[cle_rond(l)] = n.get(cle_rond(l), 0) + 1
            out = [(k, n[k]) for k in ORDRE_RONDS if k in n]
            cache[id(reg)] = out
        return out

    def _police_nombre(self):
        if not hasattr(self, "_pol_nombre"):
            self._pol_nombre = QFont(self.police_gras)
            self._pol_nombre.setPixelSize(max(8, round(9 * self.f)))      # 2.21 : plus petit (12 avant)
            self._fm_nombre = QFontMetricsF(self._pol_nombre)
            self._tailles_nombre = {}
        return self._pol_nombre

    def _ronds(self, reg, centre):
        """Un rond par type de lieu (2.15, Kainan), centres sur centre :
        [(categorie, nombre, QRectF)]. 2.21 (Kainan) : ronds plus petits, et
        en grille quand ils sont plusieurs (2 : cote a cote ; 3-4 : 2 x 2 ;
        5-6 : 3 x 2…), la derniere ligne centree. Un nombre a deux chiffres
        allonge son rond."""
        self._police_nombre()
        comptes = self._comptes(reg)
        cle = tuple(n for _c, n in comptes)
        tailles = self._tailles_nombre.get(cle)
        if tailles is None:
            fm = self._fm_nombre
            h = fm.height() + 1.5 * self.f
            tailles = self._tailles_nombre[cle] = [(max(h, fm.horizontalAdvance(str(n)) + 6 * self.f), h)
                                                   for n in cle]
        if not tailles:
            return []
        ecart = 2 * self.f
        n = len(tailles)
        cols = math.ceil(math.sqrt(n))
        lignes = math.ceil(n / cols)
        cw = max(w for w, _h in tailles)            # cases de meme largeur : colonnes alignees
        ch = tailles[0][1]
        haut = lignes * ch + (lignes - 1) * ecart
        out = []
        for i, ((cat, nb), (w, h)) in enumerate(zip(comptes, tailles)):
            ligne, col = divmod(i, cols)
            dans_ligne = min(cols, n - ligne * cols)    # derniere ligne : centree
            larg = dans_ligne * cw + (dans_ligne - 1) * ecart
            x = centre.x() - larg / 2 + col * (cw + ecart) + (cw - w) / 2
            y = centre.y() - haut / 2 + ligne * (ch + ecart)
            out.append((cat, nb, QRectF(x, y, w, h)))
        return out

    def _rect_nombre(self, reg, centre):
        """Rectangle qui englobe les ronds d'une region (clic, place)."""
        ronds = self._ronds(reg, centre)
        if not ronds:
            return QRectF(centre, centre)
        r = ronds[0][2]
        for _c, _n, q in ronds[1:]:
            r = r.united(q)
        return r

    def _projeter_regions(self, mv, mvp):
        """Globe : contour de chaque region sur la surface ; la partie cachee
        derriere le globe est ramenee sur son bord."""
        self.regions_ecran = []
        regions = self.regions()
        if not regions:
            return
        inv, ok = mv.inverted()
        if not ok:
            return
        C = inv.map(QVector3D(0, 0, 0))             # camera, repere de l'astre (rayon 1)
        dC = C.length()
        if dC <= 1.0:
            return
        ch, h = C / dC, 1.0 / dC
        s = math.sqrt(1.0 - h * h)
        w, hh = self.width(), self.height()

        def ecran(v):
            q = mvp.map(v)
            return QPointF((q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * hh)
        lim = math.acos(h)                              # rayon angulaire de la face visible
        for reg in regions:
            cc = QVector3D.dotProduct(QVector3D(*reg.centre), ch)
            if math.acos(max(-1.0, min(1.0, cc))) > lim + reg.rayon:
                continue                                # entierement derriere le globe
            poly, vus = QPolygonF(), 0
            for v in reg.contour_q():
                vc = QVector3D.dotProduct(v, ch)
                if vc > h:
                    vus += 1
                else:                                   # sur le bord visible du globe
                    perp = v - ch * vc
                    L = perp.length()
                    if L < 1e-9:
                        continue
                    v = ch * h + perp * (s / L)
                poly.append(ecran(v))
            if vus == 0:
                continue
            c = QVector3D(*reg.centre)
            nb = ecran(c) if QVector3D.dotProduct(c, ch) > h else poly.boundingRect().center()
            self.regions_ecran.append((reg, poly, nb))

    def _preparer_plat(self, reg):
        """Contour d'une region sur la carte a plat, en degres (x = longitude
        deroulee, y = latitude), calcule une fois. Une region autour d'un
        pole devient une bande accrochee au bord, repetee sur 3 tours."""
        lat_c, lon_c = reg.centre_ll
        ll = reg.contour_ll
        n = len(ll)
        pas = [(ll[(i + 1) % n][1] - ll[i][1] + 180.0) % 360.0 - 180.0 for i in range(n)]
        tour = sum(pas)
        poly = QPolygonF()
        if abs(tour) > 180.0:
            U = [ll[0][1]]
            for i in range(n - 1):
                U.append(U[-1] + pas[i])
            chaine = [(ll[i][0], U[i] + k * tour) for k in (-1, 0, 1) for i in range(n)]
            pole = 90.0 if lat_c > 0 else -90.0
            for lat, lon in chaine:
                poly.append(QPointF(lon, lat))
            poly.append(QPointF(chaine[-1][1], pole))
            poly.append(QPointF(chaine[0][1], pole))
            # le nombre, au milieu de ses lieux (le pole est au bord de la carte)
            nb = (sum(l["lat"] for l in reg.lieux) / len(reg.lieux),
                  math.degrees(math.atan2(sum(math.sin(math.radians(l["lon"])) for l in reg.lieux),
                                          sum(math.cos(math.radians(l["lon"])) for l in reg.lieux))))
            ref = U[0]
        else:
            for lat, lon in ll:
                poly.append(QPointF(lon_c + (lon - lon_c + 180.0) % 360.0 - 180.0, lat))
            nb, ref = (lat_c, lon_c), lon_c
        reg.plat = (poly, ref, nb)

    def _projeter_regions_plat(self):
        self.regions_ecran = []
        ppd = self._ppd()
        cadre = QRectF(0, 0, self.width(), self.height())
        for reg in self.regions():
            if reg.plat is None:
                self._preparer_plat(reg)
            poly, ref, nb = reg.plat
            decal = 360.0 * round((self.plat_lon - ref) / 360.0)
            T = QTransform(ppd, 0.0, 0.0, -ppd, self.width() / 2.0 + (decal - self.plat_lon) * ppd,
                           self.height() / 2.0 + self.plat_lat * ppd)
            p = T.map(poly)
            if p.boundingRect().intersects(cadre):
                self.regions_ecran.append((reg, p, self._plat_vers_ecran(*nb)))

    def _fermer_regions(self):
        """Les lieux des regions fermees ne sont pas affiches un a un (sauf le
        lieu choisi) : leur region montre leurs nombres."""
        caches = set()
        for reg in self.regions():
            if reg is not self.region_ouverte:
                caches.update(id(l) for l in reg.lieux)
        if caches:
            self.ecran = [(l, q) for l, q in self.ecran if id(l) not in caches or l is self.choisi]
        # Les nombres d'une region ne cachent pas un lieu affiche seul, une
        # autre pastille ni les boutons : ils se decalent a cote.
        obst = self._zones_reservees()            # boutons de systeme, echelle, aide
        for l, pt in self.ecran:                  # lieux affiches seuls
            r = self._rayon_point(l) + 2 * self.f
            obst.append(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r))
        for i, (reg, poly, nb) in enumerate(self.regions_ecran):
            if reg is self.region_ouverte or nb is None:
                continue
            rc = self._rect_nombre(reg, nb)
            if any(rc.intersects(o) for o in obst):
                ex, ey = rc.width() * 0.9, rc.height() * 1.3
                for dx, dy in ((0, -ey), (0, ey), (ex, 0), (-ex, 0), (ex, -ey), (-ex, -ey), (ex, ey), (-ex, ey)):
                    r2 = rc.translated(dx, dy)
                    if not any(r2.intersects(o) for o in obst):
                        rc = r2
                        self.regions_ecran[i] = (reg, poly, rc.center())
                        break
            obst.append(rc)

    def basculer_region(self, reg):
        """Clic sur une region : elle s'ouvre (la precedente se referme) ; clic
        sur la region ouverte : elle se referme."""
        self.region_ouverte = None if reg is self.region_ouverte else reg
        if isinstance(self.choisi, (dict, Region)):
            self.choisi = None
        self.survol = None
        self.noms = []
        self.update()

    def _region_sous(self, pos):
        """Nombre d'une region fermee, sinon interieur d'une region (fermee
        d'abord, puis la region ouverte)."""
        for reg, poly, nb in self.regions_ecran:
            if reg is not self.region_ouverte and nb is not None:
                d = 3 * self.f
                if self._rect_nombre(reg, nb).adjusted(-d, -d, d, d).contains(pos):
                    return reg
        for ouverte in (False, True):
            for reg, poly, nb in self.regions_ecran:
                if (reg is self.region_ouverte) == ouverte and poly.containsPoint(pos, Qt.OddEvenFill):
                    return reg
        return None

    def _dessiner_regions(self, p):
        """Contour neutre (trait clair borde de sombre, lisible sur la neige
        comme sur l'eau) ; un rond sombre par type de lieu, borde et chiffre
        dans la couleur du type (villes jaune, avant-postes rouge-orange),
        comme les filtres et les points."""
        p.setRenderHint(QPainter.Antialiasing, True)
        for reg, poly, nb in self.regions_ecran:
            ouverte = reg is self.region_ouverte
            vise = reg is self.survol or reg is self.choisi
            p.setBrush(QColor(13, 17, 23, 25 if ouverte else (95 if vise else 65)))
            p.setPen(QPen(QColor(13, 17, 23, 170), 3.2 * self.f))
            p.drawPolygon(poly)
            pen = QPen(QColor(235, 240, 245, 230 if vise else 190), (1.6 if vise else 1.2) * self.f)
            if ouverte:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(poly)
        p.setFont(self._police_nombre())
        for reg, poly, nb in self.regions_ecran:
            if reg is self.region_ouverte or nb is None:
                continue
            vise = reg is self.survol or reg is self.choisi
            for cat, n, rc in self._ronds(reg, nb):
                coul = couleur_rond(cat)
                p.setPen(QPen(coul if not vise else QColor(255, 255, 255), (1.5 if vise else 1.1) * self.f))
                p.setBrush(QColor(13, 17, 23, 235))
                p.drawRoundedRect(rc, rc.height() / 2, rc.height() / 2)
                p.setPen(coul)
                p.drawText(rc, Qt.AlignCenter, str(n))

    def _lignes_region(self, reg):
        mots = {"ville": ("ville", "villes"), "site": ("avant-poste", "avant-postes"),
                "cave": ("cave", "caves"), "epave": ("épave", "épaves"),
                "rochers": ("rochers", "rochers"), "autre": ("autre", "autres")}
        comptes = self._comptes(reg)
        detail = ", ".join(f"{n} {mots[c][n > 1]}" for c, n in comptes)
        lieux = sorted((l for l in reg.lieux if self._visible(l)),
                       key=lambda l: (PRIORITE[l["categorie"]], l["nom"]))
        noms = [l["nom"] for l in lieux]
        action = "clic : regrouper" if reg is self.region_ouverte else "clic : afficher"
        l2 = ", ".join(noms[:3]) + (f" et {len(noms) - 3} autres" if len(noms) > 3 else "")
        return f"Hexagone · {detail} · {action}", l2

    def _rayon_point(self, lieu):
        return (4.5 if lieu["categorie"] in ("ville", "om", "perso") else 3.2) * self.f

    # ------------------------------------------------------------ marqueurs perso (2.18)
    def lieux_et_marqueurs(self, nom):
        """Lieux du jeu et marqueurs perso des types montres (2.19)."""
        return self.lieux.get(nom, ([], 1.45, ""))[0] + [
            m for m in self.marqueurs.get(nom, []) if m["type"] in self.filtres_marqueurs]

    def changer_filtres_marqueurs(self, types):
        self.filtres_marqueurs = set(types)
        self.__dict__.pop("_cache_comptes", None)
        visibles = self.regions()
        if self.region_ouverte is not None and self.region_ouverte not in visibles:
            self.region_ouverte = None
        if isinstance(self.choisi, dict) and self.choisi["categorie"] == "perso" \
                and self.choisi["type"] not in self.filtres_marqueurs:
            self.choisi = None
        self.survol = None
        self.noms = []
        self.marqueurs_change.emit()
        self.update()



    def _zones_reservees(self):
        """Zones ou les noms des lieux ne vont pas (2.10) : boutons de
        systeme, barre d'echelle, aide en bas a gauche."""
        f, w, h = self.f, self.width(), self.height()
        zones = [r.adjusted(-4 * f, -4 * f, 4 * f, 4 * f) for r in self._tuiles().values()]
        x1 = w - 16 * f - self._largeur_tuiles()
        zones.append(QRectF(x1 - 300 * f, h - 40 * f, 300 * f + 10 * f, 40 * f))
        zones.append(QRectF(self.marge_gauche, h - 30 * f, 330 * f, 30 * f))
        zones.extend(self.zones_gauche)
        return zones

    def _placer_noms(self):
        """Nom complet, sinon nom court, sinon rien (le point seul)."""
        fm = QFontMetricsF(self.police)
        fmg = QFontMetricsF(self.police_gras)
        occupe = self._zones_reservees()
        for reg, _poly, nb in self.regions_ecran:
            if reg is not self.region_ouverte and nb is not None:
                occupe.append(self._rect_nombre(reg, nb))
        for lieu, pt in self.ecran:
            r = self._rayon_point(lieu)
            occupe.append(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r))
        cadre = QRectF(0, 0, self.width(), self.height())
        noms = []
        for lieu, pt in sorted(self.ecran, key=lambda e: PRIORITE[e[0]["categorie"]]):
            gros = lieu["categorie"] in ("ville", "om")
            m = fmg if gros else fm
            essais = [lieu["nom"]]
            if lieu["nom_court"] != lieu["nom"]:
                essais.append(lieu["nom_court"])
            ecart = self._rayon_point(lieu) + 3 * self.f
            pose = None
            for texte in essais:
                tw, th = m.horizontalAdvance(texte) + 6, m.height() + 2
                for dx, dy in ((ecart, -th / 2), (-ecart - tw, -th / 2), (-tw / 2, -th - ecart),
                               (-tw / 2, ecart), (ecart, -th), (ecart, 0),
                               (-ecart - tw, -th), (-ecart - tw, 0)):
                    b = QRectF(pt.x() + dx, pt.y() + dy, tw, th)
                    if cadre.contains(b) and not any(b.intersects(o) for o in occupe):
                        pose = (b, texte)
                        break
                if pose:
                    break
            if pose:
                occupe.append(pose[0])
                noms.append((pose[0], pose[1], gros))
        self.noms = noms

    def _dessiner_lieux(self, p):
        self._dessiner_regions(p)
        p.setRenderHint(QPainter.Antialiasing, True)
        for lieu, pt in self.ecran:
            r = self._rayon_point(lieu)
            p.setPen(QPen(QColor(0, 0, 0), 1.2 * self.f))
            p.setBrush(couleur_lieu(lieu))
            if lieu["categorie"] == "om":
                p.drawRect(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r))
            elif lieu["categorie"] == "perso":          # losange
                q = r * 1.35
                p.drawPolygon(QPolygonF([QPointF(pt.x(), pt.y() - q), QPointF(pt.x() + q, pt.y()),
                                         QPointF(pt.x(), pt.y() + q), QPointF(pt.x() - q, pt.y())]))
            else:
                p.drawEllipse(pt, r, r)
            if lieu is self.choisi or lieu is self.survol:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255, 255, 255), 1.6 * self.f))
                p.drawEllipse(pt, r + 3 * self.f, r + 3 * self.f)
        for b, texte, gros in self.noms:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(b, 3, 3)
            p.setFont(self.police_gras if gros else self.police)
            p.setPen(QColor(255, 255, 255))
            p.drawText(b, Qt.AlignCenter, texte)
        if isinstance(self.survol, dict) and self.survol is not self.choisi:
            pt = next((q for l, q in self.ecran if l is self.survol), None)
            if pt is not None:
                l1, l2 = self._lignes(self.survol)
                self._boite(p, pt.x() + 14 * self.f, pt.y() - 30 * self.f, l1, l2)
        if isinstance(self.survol, Region) and self.survol is not self.choisi \
                and self.survol is not self.region_ouverte:
            nb = next((q for r, _p, q in self.regions_ecran if r is self.survol), None)
            if nb is not None:
                l1, l2 = self._lignes_region(self.survol)
                d = self._rect_nombre(self.survol, nb).width() / 2 + 10 * self.f
                self._boite(p, nb.x() + d, nb.y() - 30 * self.f, l1, l2)
        if isinstance(self.choisi, dict):
            l1, l2 = self._lignes(self.choisi)
            self._boite(p, 8 + self.marge_gauche, self.height() - 60 * self.f, l1, l2)
        if isinstance(self.choisi, Region):
            l1, l2 = self._lignes_region(self.choisi)
            self._boite(p, 8 + self.marge_gauche, self.height() - 60 * self.f, l1, l2)
        if len(self.lieux.get(self.vue[1], ([], 0, ""))[0]) <= 6:
            p.setFont(self.police)
            p.setPen(QColor("#8b949e"))
            p.drawText(QRectF(8, 8, self.width() - 16, 48), Qt.AlignHCenter | Qt.TextWordWrap,
                       "Aucun lieu dans les fichiers du jeu pour cet astre (OM seulement)")

    def _lignes(self, lieu):
        ns = "N" if lieu["lat"] >= 0 else "S"
        eo = "E" if lieu["lon"] >= 0 else "O"
        lib = LIBELLE[lieu["categorie"]]
        if lieu["categorie"] == "perso":
            lib += f" ({NOM_MARQUEUR[lieu['type']]})"
        l2 = f"{lib} · {abs(lieu['lat']):.1f}° {ns}, {abs(lieu['lon']):.1f}° {eo}"
        if lieu["categorie"] == "orbite" and lieu.get("alt_km"):
            l2 += f" · {km_lisible(lieu['alt_km'])} d'altitude"
        if lieu["categorie"] == "om":
            om = self.lieux[self.vue[1]]
            l2 += f" · {km_lisible((om[1] - 1) * rayon_km(self.vue[1]))} d'altitude"
            if om[2].startswith("suppose"):
                l2 += " (supposée)"
        return lieu["nom"], l2

    def _boite(self, p, x, y, l1, l2):
        fm, fmg = QFontMetricsF(self.police), QFontMetricsF(self.police_gras)
        w = max(fmg.horizontalAdvance(l1), fm.horizontalAdvance(l2)) + 16 * self.f / 1.5
        h = fmg.height() + fm.height() + 10 * self.f / 1.5
        x = min(max(4, x), self.width() - w - 4)
        y = min(max(4, y), self.height() - h - 4)
        p.setPen(QPen(QColor("#30363d"), 1))
        p.setBrush(QColor(13, 17, 23, 235))
        p.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
        p.setPen(QColor(255, 255, 255))
        p.setFont(self.police_gras)
        p.drawText(QRectF(x + 8, y + 4, w, fmg.height()), Qt.AlignLeft | Qt.AlignVCenter, l1)
        p.setPen(QColor("#8b949e"))
        p.setFont(self.police)
        p.drawText(QRectF(x + 8, y + 4 + fmg.height(), w, fm.height()),
                   Qt.AlignLeft | Qt.AlignVCenter, l2)

    def _lieu_sous(self, pos):
        meilleur, d_min = None, 11 * self.f
        for lieu, pt in self.ecran:
            d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
            if d < d_min:
                meilleur, d_min = lieu, d
        return meilleur

    def _sous(self, pos):
        if self.ecran:
            l = self._lieu_sous(pos)
            if l is not None:
                return l
        if self.lieux_sys_ecran:
            # 2.31 : le repere vise exactement l'emporte ; sinon l'astre sous
            # le curseur (une station de Lagrange tombe sur le disque grossi
            # de sa planete) ; sinon le lieu le plus proche
            l = self._lieu_systeme_sous(pos, 0)
            if l is not None:
                return l
            c = self._corps_sous(pos) if self.vue[0] != "astre" else None
            if c is not None:
                return c
            l = self._lieu_systeme_sous(pos)
            if l is not None:
                return l
        if self.regions_ecran:
            r = self._region_sous(pos)
            if r is not None:
                return r
        if self.vue[0] == "astre":
            # 07/12 (Kainan) : en vue astre, les autres astres dessines
            # (planete derriere une lune, lune devant sa planete) ne se
            # cliquent pas ; on change d'astre par Retour ou la recherche.
            return None
        return self._corps_sous(pos)

    # ------------------------------------------------------------ carte 2D (2.10)
    def _ppd_ajuste(self):
        """Pixels par degre de la carte entiere a l'ecran (cran 0)."""
        return min(self.width() / 360.0, self.height() / 180.0)

    def _ppd_comme_3d(self, cran3d):  # noqa: D401
        """Pixels par degre qui donnent, au sol, la meme echelle que la vue
        3D a ce cran (altitude 2,6 rayons / 1,15^cran)."""
        _proj, fov = self._projection()
        alt_r = (self.RECUL_ASTRE - 1.0) / ZOOM_PAS ** cran3d
        return (math.pi / 180.0) * self.height() / (alt_r * 2 * math.tan(math.radians(fov) / 2))

    def _cran_plat_max(self):
        """Zoom de la carte 2D : au plus la meme echelle au sol que la 3D au
        cran maximal (14)."""
        r = self._ppd_comme_3d(ZOOM_CRANS[1]) / self._ppd_ajuste()
        return max(0, int(math.floor(math.log(r) / math.log(ZOOM_PAS) + 1e-9)))

    def _ppd(self):
        return self._ppd_ajuste() * ZOOM_PAS ** self.plat_cran

    def _borner_plat(self):
        self.plat_lon = (self.plat_lon + 180.0) % 360.0 - 180.0
        demi = self.height() / 2.0 / self._ppd()
        self.plat_lat = 0.0 if demi >= 90.0 else max(-90.0 + demi, min(90.0 - demi, self.plat_lat))

    def _plat_vers_ecran(self, lat, lon):
        ppd = self._ppd()
        dl = (lon - self.plat_lon + 180.0) % 360.0 - 180.0
        return QPointF(self.width() / 2.0 + dl * ppd, self.height() / 2.0 - (lat - self.plat_lat) * ppd)

    def _ecran_vers_plat(self, pos):
        ppd = self._ppd()
        return (self.plat_lat - (pos.y() - self.height() / 2.0) / ppd,
                self.plat_lon + (pos.x() - self.width() / 2.0) / ppd)

    def basculer_plat(self):
        """Bouton Carte 2D / Carte 3D (vue astre). La carte 2D s'ouvre centree
        sur le point au centre du globe ; zoom : globe par defaut (cran 0) =
        carte entiere, cran 14 = zoom maximal de la carte, proportionnel
        entre les deux. Retour : le globe face au centre de la carte (la vue
        3D d'avant, telle quelle, si on n'a pas touche a la carte)."""
        if self.vue[0] != "astre" or self._anim is not None:
            return
        if self.plat:
            self._vers_3d()
        else:
            nmax = self._cran_plat_max()
            n = round(max(0, self.cran()) * nmax / ZOOM_CRANS[1])
            self.plat_cran = max(0, min(nmax, n))
            self.plat_lat = self.pitch                      # centre du globe a l'ecran
            self.plat_lon = -90.0 - self.yaw
            self._borner_plat()
            self._plat_ouverture = (self.yaw, self.pitch, self.zoom,
                                    self.plat_lon, self.plat_lat, self.plat_cran)
            if isinstance(self.choisi, dict) and self.choisi["categorie"] == "orbite":
                self.choisi = None
            self.plat = True
        self.survol = None
        self.noms = []
        self.plat_change.emit(self.plat)
        self.update()

    def _vers_3d(self):
        o = getattr(self, "_plat_ouverture", None)
        if o is not None and o[3:] == (self.plat_lon, self.plat_lat, self.plat_cran):
            self.yaw, self.pitch, self.zoom = o[:3]         # carte non touchee : vue d'avant
        else:
            nmax = self._cran_plat_max()
            n = round(self.plat_cran * ZOOM_CRANS[1] / nmax) if nmax else 0
            self.zoom = ZOOM_PAS ** max(0, min(ZOOM_CRANS[1], n))
            self.yaw = -90.0 - self.plat_lon
            self.pitch = max(-89.0, min(89.0, self.plat_lat))
        self._plat_ouverture = None
        self.plat = False
        self.plat_change.emit(False)

    def _dessiner_plat(self, f):
        """La carte de surface a plat (longitude -180 a gauche, nord en haut),
        repetee de part et d'autre pour qu'on puisse la faire tourner."""
        prog = self._prog
        nom = self.vue[1]
        ppd = self._ppd()
        dx, dy = self.width() / 2.0 / ppd, self.height() / 2.0 / ppd
        proj = QMatrix4x4()
        proj.ortho(self.plat_lon - dx, self.plat_lon + dx, self.plat_lat - dy, self.plat_lat + dy, -1.0, 1.0)
        tex = self._texture(nom, False)
        self._attributs(self._quad[0])
        prog.setUniformValue1f("u_mode", 4.0)
        jn = self._jour_nuit(nom)
        prog.setUniformValue1f("u_jn", 1.0 if jn is not None else 0.0)
        if jn is not None:
            prog.setUniformValue("u_sol", QVector3D(*jn[1]))
        prog.setUniformValue1f("u_grille", 0.0)
        prog.setUniformValue1f("u_a_tex", 1.0 if tex is not None else 0.0)
        prog.setUniformValue("u_coul", QVector3D(0.4, 0.4, 0.4))
        if tex is not None:
            tex.bind(0)
        for k in (-1, 0, 1):
            m = QMatrix4x4()
            m.translate(360.0 * k, 0.0, 0.0)
            prog.setUniformValue("u_mvp", proj * m)
            prog.setUniformValue("u_mv", m)
            f.glDrawArrays(GL_TRIANGLES, 0, self._quad[1])
        if tex is not None:
            tex.release()
        prog.setUniformValue1f("u_jn", 0.0)
        self._quad[0].release()

    def _dessiner_grille_plat(self, p):
        """Grille de 30 degres, comme sur le globe."""
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(QColor(191, 217, 255, 60), 1))
        w, h = self.width(), self.height()
        haut, bas = self._plat_vers_ecran(90.0, self.plat_lon).y(), self._plat_vers_ecran(-90.0, self.plat_lon).y()
        lat_g, lon_g = self._ecran_vers_plat(QPointF(0, 0))
        lon = math.floor(lon_g / 30.0) * 30.0
        while True:
            x = w / 2.0 + (lon - self.plat_lon) * self._ppd()
            if x > w:
                break
            if x >= 0:
                p.drawLine(QPointF(x, max(0.0, haut)), QPointF(x, min(float(h), bas)))
            lon += 30.0
        for lat in range(-60, 90, 30):
            y = self._plat_vers_ecran(lat, self.plat_lon).y()
            if 0 <= y <= h:
                p.drawLine(QPointF(0, y), QPointF(w, y))

    def _projeter_lieux_plat(self):
        self.ecran = []
        w, h = self.width(), self.height()
        for lieu in self.lieux_et_marqueurs(self.vue[1]):
            # 2.16 (Kainan) : les stations sont dans l'espace, pas au sol ; la
            # carte 2D ne les montre pas (elles restent sur le globe).
            if lieu["categorie"] not in self.filtres or lieu["categorie"] == "orbite":
                continue
            q = self._plat_vers_ecran(lieu["lat"], lieu["lon"])
            if -20 <= q.x() <= w + 20 and -20 <= q.y() <= h + 20:
                self.ecran.append((lieu, q))

    def _deplacer_plat(self, dx, dy):
        ppd = self._ppd()
        self.plat_lon -= dx / ppd
        self.plat_lat += dy / ppd
        self._borner_plat()
        self.survol = None
        self.demander_rendu()

    def zoomer_plat(self, pos, sens):
        """Un cran de zoom de la carte 2D ; le point sous le curseur y reste."""
        n = max(0, min(self._cran_plat_max(), self.plat_cran + sens))
        if n == self.plat_cran:
            return
        lat, lon = self._ecran_vers_plat(pos)
        self.plat_cran = n
        ppd = self._ppd()
        self.plat_lon = lon - (pos.x() - self.width() / 2.0) / ppd
        self.plat_lat = lat + (pos.y() - self.height() / 2.0) / ppd
        self._borner_plat()
        self.noms = []
        self.demander_rendu()

    # ------------------------------------------------------------ actions
    def aller_au_lieu(self, lieu):
        """Lieu choisi dans la recherche (2.17) : il est selectionne (fiche) et
        amene au centre, en tournant le globe (vol) ou en deplacant la carte
        2D. Une station (absente de la carte 2D) fait revenir au globe."""
        if self.vue[0] != "astre":
            return
        if self.plat and lieu["categorie"] == "orbite":
            self.basculer_plat()
        self.choisi = lieu
        self.survol = None
        self.noms = []
        if self.plat:
            self.plat_lon, self.plat_lat = lieu["lon"], lieu["lat"]
            self._borner_plat()
            return self.update()
        if self._anim is not None:
            self._poser(self._anim[2], self._anim[3])
        arrivee = (self.cible, self.dist(), -90.0 - lieu["lon"],
                   max(-89.0, min(89.0, lieu["lat"])), self.taille)
        self._vue_avant = self.vue
        self._recul = False
        self._anim = (time.perf_counter(), self._etat(), arrivee, self.zoom)
        self._en_geste = True
        self._minuterie_anim.start()

    def centrer_sur(self, lieu):
        if self.plat:
            self.plat_lon, self.plat_lat = lieu["lon"], lieu["lat"]
            self._borner_plat()
            return self.demander_rendu()
        self.yaw = -90.0 - lieu["lon"]
        self.pitch = max(-80.0, min(80.0, lieu["lat"]))
        self.demander_rendu()

    def changer_filtres(self, filtres):
        self.filtres = set(filtres) | {"perso"}
        self.__dict__.pop("_cache_comptes", None)
        if isinstance(self.choisi, dict) and self.choisi["categorie"] not in self.filtres:
            self.choisi = None
        visibles = self.regions()
        if self.region_ouverte is not None and self.region_ouverte not in visibles:
            self.region_ouverte = None
        if isinstance(self.choisi, Region) and self.choisi not in visibles:
            self.choisi = None
        self.survol = None
        self.noms = []
        self.update()

    def _suivant(self, sens):
        fermees = [(r, nb) for r, _p, nb in self.regions_ecran
                   if r is not self.region_ouverte and nb is not None]
        if self.ecran or fermees:
            elems = [l for l, q in sorted(list(self.ecran) + fermees, key=lambda e: (e[1].x(), e[1].y()))]
        else:
            w, h = self.width(), self.height()
            elems = [(n, q) for n, q, r in self.corps_ecran
                     if 0 <= q.x() <= w and 0 <= q.y() <= h and cd.ASTRES[n]["genre"] != "etoile"
                     and not (self.vue[0] == "astre" and n == self.vue[1])]
            elems += [(l, q) for l, q in self.lieux_sys_ecran if 0 <= q.x() <= w and 0 <= q.y() <= h]
            elems = [e for e, q in sorted(elems, key=lambda e: (e[1].x(), e[1].y()))]
        if not elems:
            return
        if self.choisi in elems:
            i = (elems.index(self.choisi) + sens) % len(elems)
        else:
            i = 0 if sens > 0 else len(elems) - 1
        self.choisi = elems[i]
        self.update()


    # ------------------------------------------------------------ evenements
    def mousePressEvent(self, ev):
        self._bouton = ev.button()
        self._appui = ev.position()
        if ev.button() == Qt.LeftButton and self._tuile_sous(ev.position()) is None:
            self._glisse = ev.position()
        else:
            self._glisse = None

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        if self._glisse is not None and ev.buttons() & Qt.LeftButton:
            if self._appui is not None and math.hypot(pos.x() - self._appui.x(),
                                                      pos.y() - self._appui.y()) < 4:
                return
            d = pos - self._glisse
            self._appui = None
            self._glisse = pos
            if self._anim is not None:
                self._poser(self._anim[2], self._anim[3])
            if self.plat:
                return self._deplacer_plat(d.x(), d.y())
            k = 0.35 / self.f / (self.zoom if self.vue[0] == "astre" else 1.0)
            self.yaw += d.x() * k
            self.pitch = max(-89.0, min(89.0, self.pitch + d.y() * k))
            self.survol = None
            self.demander_rendu()
            return
        tuile = self._tuile_sous(pos)
        if tuile != self._tuile_survol:
            self._tuile_survol = tuile
            self.update()
        if tuile is not None:
            self.setCursor(Qt.PointingHandCursor)
            return
        survol = self._sous(pos)
        if survol is not self.survol:
            self.survol = survol
            self.setCursor(Qt.PointingHandCursor if survol is not None else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, ev):
        clic = self._appui is not None and ev.button() == self._bouton
        self._glisse = None
        self._appui = None
        if not clic:
            return
        if ev.button() == Qt.RightButton:
            return self.remonter()               # clic droit : retour (OreMap)
        if ev.button() != Qt.LeftButton:
            return
        tuile = self._tuile_sous(ev.position())
        if tuile is not None:
            if tuile != self.systeme_vu():
                self.changer_systeme(tuile)
            return
        cible = self._sous(ev.position())
        if isinstance(cible, Region):
            self.basculer_region(cible)
        elif isinstance(cible, dict):
            self.choisi = cible
            self.update()
        elif cible is not None:
            self.entrer(cible)
        elif self.vue[0] == "astre":
            self.choisi = None
            self.update()

    def leaveEvent(self, ev):
        if self.survol is not None or self._tuile_survol is not None:
            self.survol = None
            self._tuile_survol = None
            self.update()

    def wheelEvent(self, ev):
        ev.accept()
        if self.vue[0] != "astre":          # 2.7 : molette en vue astre seulement...
            if self._anim is None:          # ... sauf autour du joueur dans l'espace (07/12)
                self.zoomer_focus(1 if ev.angleDelta().y() > 0 else -1)
            return
        if self._anim is not None:
            self._poser(self._anim[2], self._anim[3])
        sens = 1 if ev.angleDelta().y() > 0 else -1
        if self.plat:
            return self.zoomer_plat(ev.position(), sens)
        self.zoomer_vers(ev.position(), sens)

    # ------------------------------------------------------------ zoom vers le curseur
    def _rayon_ecran(self, pos):
        """Rayon de la camera passant par un point de l'ecran, en coordonnees
        relatives au point vise : (origine, direction normalisee)."""
        proj, _fov = self._projection()
        inv, ok = (proj * self._camera()).inverted()
        if not ok:
            return None
        x = 2.0 * pos.x() / max(1, self.width()) - 1.0
        y = 1.0 - 2.0 * pos.y() / max(1, self.height())
        a = inv.map(QVector3D(x, y, -1.0))
        b = inv.map(QVector3D(x, y, 1.0))
        d = b - a
        return a, d.normalized()

    def _surface_sous_curseur(self, pos):
        """Vue astre : direction (repere de l'astre) du point de la surface
        sous le curseur, ou None si le curseur est a cote du globe."""
        r = self._rayon_ecran(pos)
        if r is None:
            return None
        a, d = r
        R = rayon_km(self.vue[1])
        b = QVector3D.dotProduct(a, d)
        c = a.lengthSquared() - R * R
        disc = b * b - c
        if disc < 0:
            return None
        t = -b - math.sqrt(disc)
        if t <= 0:
            return None
        return (a + d * t) / R

    def _ecran_de(self, rel):
        proj, _fov = self._projection()
        q = (proj * self._camera()).map(rel)
        return ((q.x() + 1) * 0.5 * self.width(), (1 - q.y()) * 0.5 * self.height())

    def _changer_cran(self, sens):
        """Un cran de zoom (+1 : approcher), dans les limites ; False si on
        est deja a la limite."""
        n = max(ZOOM_CRANS[0], min(ZOOM_CRANS[1], self.cran() + sens))
        if n == self.cran():
            return False
        self.zoom = ZOOM_PAS ** n
        return True

    def zoomer_vers(self, pos, sens):
        """Un cran de zoom de la vue astre vers le curseur : la camera tourne
        autour de l'astre pour garder sous le curseur le point de la surface
        vise (comme une carte du globe). Hors vue astre : rien (2.7)."""
        if self.vue[0] != "astre":
            return
        S = self._surface_sous_curseur(pos)
        if not self._changer_cran(sens):
            return
        if S is not None:
            self._garder_sous_curseur(S, pos)
        self.noms = []
        self.demander_rendu()

    def _garder_sous_curseur(self, S, pos):
        """Tourne la camera (yaw, pitch) pour que le point S de la surface
        (repere de rendu, relatif au centre, rayon 1) revienne sous pos.
        Quelques pas de Gauss-Newton sur l'ecart a l'ecran."""
        R = rayon_km(self.vue[1])
        cible = QPointF(pos)
        for _ in range(4):
            def ecart(yaw, pitch):
                y0, p0 = self.yaw, self.pitch
                self.yaw, self.pitch = yaw, pitch
                x, y = self._ecran_de(S * R)
                self.yaw, self.pitch = y0, p0
                return x - cible.x(), y - cible.y()
            e0 = ecart(self.yaw, self.pitch)
            if math.hypot(*e0) < 0.3:
                break
            h = 0.05
            ey = ecart(self.yaw + h, self.pitch)
            ep = ecart(self.yaw, self.pitch + h)
            j11, j21 = (ey[0] - e0[0]) / h, (ey[1] - e0[1]) / h
            j12, j22 = (ep[0] - e0[0]) / h, (ep[1] - e0[1]) / h
            det = j11 * j22 - j12 * j21
            if abs(det) < 1e-9:
                break
            dyaw = -(j22 * e0[0] - j12 * e0[1]) / det
            dpitch = -(-j21 * e0[0] + j11 * e0[1]) / det
            self.yaw += max(-20.0, min(20.0, dyaw))
            self.pitch = max(-89.0, min(89.0, self.pitch + max(-20.0, min(20.0, dpitch))))

    def keyPressEvent(self, ev):
        k = ev.key()
        pas = 6.0 / (self.zoom if self.vue[0] == "astre" else 1.0)
        if self.plat and k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            e = 40.0 * self.f
            return self._deplacer_plat({Qt.Key_Left: e, Qt.Key_Right: -e}.get(k, 0.0),
                                       {Qt.Key_Up: e, Qt.Key_Down: -e}.get(k, 0.0))
        if self.plat and k in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus):
            c = QPointF(self.width() / 2.0, self.height() / 2.0)
            return self.zoomer_plat(c, -1 if k == Qt.Key_Minus else 1)
        if k == Qt.Key_Left:
            self.yaw -= pas
        elif k == Qt.Key_Right:
            self.yaw += pas
        elif k == Qt.Key_Up:
            self.pitch = max(-89.0, self.pitch - pas)
        elif k == Qt.Key_Down:
            self.pitch = min(89.0, self.pitch + pas)
        elif k in (Qt.Key_Plus, Qt.Key_Equal) and self.vue[0] == "astre":
            self._changer_cran(1)
        elif k == Qt.Key_Minus and self.vue[0] == "astre":
            self._changer_cran(-1)
        elif k == Qt.Key_Tab:
            return self._suivant(1)
        elif k == Qt.Key_Backtab:
            return self._suivant(-1)
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.choisi is not None:
            if isinstance(self.choisi, Region):
                return self.basculer_region(self.choisi)
            if est_lieu_systeme(self.choisi):
                return                             # vue systeme : deja visible
            if isinstance(self.choisi, dict):
                return self.centrer_sur(self.choisi)
            return self.entrer(self.choisi)
        elif k == Qt.Key_Backspace:
            if self.choisi is not None:
                self.choisi = None
                return self.update()
            return self.remonter()
        else:
            return super().keyPressEvent(ev)
        self.demander_rendu()

    def focusNextPrevChild(self, suivant):
        return False                 # Tab reste dans la carte


# ======================================================================
#  La tablette (fenetre de l'overlay + carte posee dessus)
# ======================================================================

def geometrie(scr_w, scr_h):
    body_h = max(420, min(760, int(scr_h * 0.62)))
    sy = body_h / 440.0
    ecran_h = body_h - int(56 * sy) - int(16 * sy)
    facteur = round(0.648 * scr_h / ecran_h, 3)
    tab_ph = int(ecran_h * facteur)
    tab_pw = int(min(scr_w * 0.66, tab_ph * 16 / 9))
    return {"facteur": facteur, "tab_logique": (int(tab_pw / facteur), ecran_h),
            "marge": int(14 * facteur),
            "haut": int(40 * facteur)}       # bordure du haut, avec « CircusPhone »


BOUTON = ("QPushButton{color:#c9d1d9;background:#161b22;border:1px solid #30363d;"
          "border-radius:6px;padding:2px 8px;font-size:8pt;}"
          "QPushButton:checked{background:#1f6feb33;border-color:%s;color:#ffffff;}"
          "QPushButton:disabled{color:#484f58;border-color:#21262d;}")


class Ecran(QWidget):
    """Ce que voit l'app : barre (fil, systemes, filtres, retour, recentrer)
    + zone de la carte."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("background:#05070d;")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        barre = QWidget()
        barre.setStyleSheet("background:#0d1117;")
        h = QHBoxLayout(barre)
        h.setContentsMargins(8, 4, 8, 4)
        h.setSpacing(4)

        def bouton(texte, couleur="#58a6ff", coche=False):
            b = QPushButton(texte)
            b.setCheckable(coche)
            b.setFocusPolicy(Qt.NoFocus)
            b.setStyleSheet(BOUTON % couleur)
            return b
        self.retour = bouton("‹ Retour")
        h.addWidget(self.retour)
        self.titre = QLabel("")
        self.titre.setStyleSheet("color:#c9d1d9;font-size:9pt;font-weight:700;padding-left:6px;")
        h.addWidget(self.titre, 1)
        self.filtres = {}
        for cle, nom, couleur, _p in CATEGORIES:
            b = bouton(nom, couleur, True)
            b.setChecked(True)
            h.addWidget(b)
            self.filtres[cle] = b
        # vues systeme et region : filtres des lieux du systeme (2.32-2.33)
        self.familles = {}
        for fam, nom, cat in FAMILLES:
            b = bouton(nom, COULEUR[cat].name(), True)
            b.setChecked(fam not in FAMILLES_DECOCHEES)
            b.hide()
            h.addWidget(b)
            self.familles[fam] = b
        h.addSpacing(6)
        self.systemes = {}               # boutons de systeme : en bas a droite de la carte
        self.marqueur = bouton("Marqueur perso ▾", "#ff6fd8", True)   # 2.18
        h.addWidget(self.marqueur)
        self.recentrer = bouton("Recentrer")
        h.addWidget(self.recentrer)
        self.plat = bouton("Carte 2D")       # vue astre : carte a plat / globe (2.10)
        h.addWidget(self.plat)
        v.addWidget(barre)
        self.zone = QWidget()
        v.addWidget(self.zone, 1)

    def montrer_vue(self, vue):
        self.titre.setText(fil(vue))
        astre = vue[0] == "astre"
        for b in self.filtres.values():
            b.setVisible(astre)
        self.plat.setVisible(astre)
        self.marqueur.setVisible(astre)
        self.retour.setEnabled(vue[0] != "systeme")
        sys_ = vue[1] if vue[0] == "systeme" else systeme_de(vue[1])
        for s, b in self.systemes.items():
            b.setChecked(s == sys_)


def sans_accents(t):
    """Texte compare sans accents, majuscules ni ponctuation (« sm0 22 »
    trouve « SM0-22 »)."""
    t = unicodedata.normalize("NFKD", t)
    return "".join(c for c in t if c.isalnum() or c.isspace()).lower()


class OngletRecherche(QWidget):
    """Onglet « Recherche » colle au bord gauche de la carte (2.17)."""
    clique = Signal()

    def __init__(self, f, parent):
        super().__init__(parent)
        self.f = f
        self.ouvert = False
        self.setFixedSize(round(26 * f), round(108 * f))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Rechercher un lieu")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clique.emit()

    def paintEvent(self, ev):
        f = self.f
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(-8 * f, 0.5, -0.5, -0.5)   # coins arrondis a droite seulement
        p.setPen(QPen(QColor("#22d3ee") if self.ouvert else QColor("#30363d"), 1.2))
        p.setBrush(QColor(13, 17, 23, 235))
        p.drawRoundedRect(r, 7 * f, 7 * f)
        cx, cy = self.width() / 2, 14 * f                         # loupe
        p.setPen(QPen(QColor("#c9d1d9"), 1.6 * f / 1.465 * 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx - 1.5 * f, cy - 1.5 * f), 4.2 * f, 4.2 * f)
        p.drawLine(QPointF(cx + 1.6 * f, cy + 1.6 * f), QPointF(cx + 5 * f, cy + 5 * f))
        police = QFont()
        police.setPixelSize(round(10 * f))
        police.setBold(True)
        p.setFont(police)
        p.setPen(QColor("#c9d1d9"))
        p.translate(self.width() / 2, self.height() / 2 + 9 * f)
        p.rotate(-90)
        p.drawText(QRectF(-45 * f, -8 * f, 90 * f, 16 * f), Qt.AlignCenter, "Recherche")
        p.end()


class ArbreRecherche(QTreeWidget):
    """Arborescence de la recherche avec ses propres fleches (2.41, Kainan :
    « petite fleche illisible » : celles de Windows sont noires sur le fond
    sombre). Chevron clair : > replie, v deplie ; le clic reste celui de Qt."""

    def __init__(self, f):
        super().__init__()
        self.f = f

    def drawBranches(self, p, rect, index):
        it = self.itemFromIndex(index)
        if it is None or it.childCount() == 0:
            return
        s = 3.0 * self.f
        cx = rect.right() - self.indentation() / 2.0
        cy = rect.center().y() + 0.5
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#c9d1d9"), max(1.3, 1.1 * self.f), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if it.isExpanded():
            pts = [QPointF(cx - s, cy - s / 2), QPointF(cx, cy + s / 2), QPointF(cx + s, cy - s / 2)]
        else:
            pts = [QPointF(cx - s / 2, cy - s), QPointF(cx + s / 2, cy), QPointF(cx - s / 2, cy + s)]
        p.drawPolyline(QPolygonF(pts))
        p.restore()


class PanneauRecherche(QFrame):
    """Panneau de recherche (2.24, Kainan) : arborescence du systeme vu.
    Planetes (de la plus proche a la plus eloignee de l'etoile) ; sous une
    planete, ses lunes puis une ligne au nom de la planete ; sous chaque lune ou
    planete sans lune, ses lieux (couleur de leur type). Ce qui est deplie
    suit la vue : systeme = planetes repliees ; region = la planete depliee
    (ses lunes) ; astre = l'astre deplie (ses lieux). Le champ cherche dans
    tout le systeme et deplie ce qui correspond."""
    choisi = Signal(object)          # ("astre", nom) ou ("lieu", lieu, astre)
    fermer = Signal()

    def __init__(self, f, parent):
        super().__init__(parent)
        self.f = f
        self.lieux = []                 # lieux de l'arborescence, par numero
        self.astre_de = []              # astre de chaque lieu
        self.items_astre = {}           # astre -> item ; ("lieux", planete) -> item
        self.setObjectName("panneau")
        px = lambda v: f"{round(v * f)}px"  # noqa: E731
        self.setStyleSheet(
            f"#panneau{{background:rgba(13,17,23,240);border-right:1px solid #30363d;}}"
            f"QLabel{{color:#8b949e;font-size:{px(10)};background:transparent;}}"
            f"QLabel#titre{{color:#c9d1d9;font-size:{px(12)};font-weight:700;}}"
            f"QLineEdit{{background:#0d1117;color:#e6edf3;border:1px solid #30363d;border-radius:{px(6)};"
            f"padding:{px(4)} {px(7)};font-size:{px(11.5)};selection-background-color:#1f6feb;}}"
            f"QLineEdit:focus{{border-color:#22d3ee;}}"
            f"QTreeWidget{{background:transparent;border:none;outline:none;font-size:{px(11)};color:#c9d1d9;}}"
            f"QTreeWidget::item{{padding:{px(2)} {px(2)};border-radius:{px(4)};}}"
            f"QTreeWidget::item:hover{{background:rgba(255,255,255,18);}}"
            f"QTreeWidget::item:selected{{background:transparent;}}"
            f"QScrollBar:vertical{{background:transparent;width:{px(7)};}}"
            f"QScrollBar::handle:vertical{{background:#30363d;border-radius:{px(3)};min-height:{px(24)};}}"
            f"QScrollBar::add-line,QScrollBar::sub-line{{height:0;}}")
        v = QVBoxLayout(self)
        m = round(10 * f)
        v.setContentsMargins(m, m, round(6 * f), m)
        v.setSpacing(round(6 * f))
        self.titre = QLabel("Recherche")
        self.titre.setObjectName("titre")
        v.addWidget(self.titre)
        self.champ = QLineEdit()
        self.champ.setPlaceholderText("Astre ou lieu…")
        self.champ.setClearButtonEnabled(True)
        self.champ.textChanged.connect(self.filtrer)
        self.champ.returnPressed.connect(self._premier)
        self.champ.installEventFilter(self)
        v.addWidget(self.champ)
        self.compte = QLabel("")
        v.addWidget(self.compte)
        self.arbre = ArbreRecherche(f)
        self.arbre.setHeaderHidden(True)
        self.arbre.setSelectionMode(QTreeWidget.NoSelection)   # 2.25 : pas de ligne surlignee
        self.arbre.setIndentation(round(12 * f))
        self.arbre.setFocusPolicy(Qt.StrongFocus)
        self.arbre.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.arbre.setTextElideMode(Qt.ElideRight)
        self.arbre.itemClicked.connect(self._item)
        self.arbre.itemActivated.connect(self._item)
        v.addWidget(self.arbre, 1)
        self.vue = ("systeme", "")

    # ------------------------------------------------------------ construction
    def remplir(self, systeme, lieux_de, lieux_sys=()):
        """lieux_de(astre) -> lieux a montrer (filtres appliques) ; lieux_sys :
        lieux rattaches a l'etoile (2.29, Nyx), apres les planetes."""
        self.titre.setText(f"Recherche · {systeme}")
        self.arbre.clear()
        self.lieux, self.astre_de, self.items_astre = [], [], {}
        gras = QFont()
        gras.setBold(True)
        etoile = cd.etoile(systeme)
        pl = sorted(cd.planetes(systeme), key=lambda n: distance_km(etoile, n))

        def ajouter_lieux(parent, astre):
            for l in sorted(lieux_de(astre), key=lambda l: sans_accents(l["nom"])):
                it = QTreeWidgetItem(parent, [l["nom"]])
                it.setForeground(0, couleur_lieu(l))
                it.setToolTip(0, f"{l['nom']} · {LIBELLE[l['categorie']]}")
                it.setData(0, Qt.UserRole, ("lieu", len(self.lieux)))
                self.lieux.append(l)
                self.astre_de.append(astre)

        for p in pl:
            ip = QTreeWidgetItem(self.arbre, [affiche(p)])
            ip.setFont(0, gras)
            ip.setForeground(0, QColor("#e6edf3"))
            ip.setData(0, Qt.UserRole, ("astre", p))
            self.items_astre[p] = ip
            lunes = sorted(cd.satellites(p), key=lambda n: distance_km(p, n))
            if lunes:
                for lu in lunes:
                    il = QTreeWidgetItem(ip, [affiche(lu)])
                    il.setForeground(0, QColor("#aab4c2"))
                    il.setData(0, Qt.UserRole, ("astre", lu))
                    self.items_astre[lu] = il
                    ajouter_lieux(il, lu)
                n = len(lieux_de(p))
                if n:
                    ig = QTreeWidgetItem(ip, [affiche(p)])       # 2.25 : juste le nom de la planete
                    ig.setForeground(0, QColor("#8b949e"))
                    ig.setData(0, Qt.UserRole, ("astre", p))
                    self.items_astre[("lieux", p)] = ig
                    ajouter_lieux(ig, p)
            else:
                ajouter_lieux(ip, p)
        for l in sorted(lieux_sys, key=lambda l: sans_accents(l["nom"])):
            it = QTreeWidgetItem(self.arbre, [l["nom"]])
            it.setForeground(0, COULEUR[l["categorie"]])
            it.setToolTip(0, f"{l['nom']} · {l['libelle']}")
            it.setData(0, Qt.UserRole, ("lieu", len(self.lieux)))
            self.lieux.append(l)
            self.astre_de.append(("systeme", systeme))
        self.filtrer(self.champ.text())

    def suivre_vue(self, vue):
        """Deplie ce qui correspond a la vue (sans recherche en cours)."""
        self.vue = vue
        if self.champ.text().strip():
            return
        self.arbre.collapseAll()
        genre, nom = vue
        if genre == "region" and nom in self.items_astre:
            self.items_astre[nom].setExpanded(True)
        elif genre == "astre" and nom in self.items_astre:
            it = self.items_astre[nom]
            planete = cd.planete_de(nom)
            if planete in self.items_astre:
                self.items_astre[planete].setExpanded(True)
            it.setExpanded(True)
            if ("lieux", nom) in self.items_astre:          # planete a lunes : ses lieux
                self.items_astre[("lieux", nom)].setExpanded(True)
            self.arbre.scrollToItem(it, QTreeWidget.PositionAtTop)


    # ------------------------------------------------------------ recherche
    def filtrer(self, texte):
        """Garde ce qui contient tous les mots tapes (sans accents,
        majuscules ni ponctuation), avec ses parents ; deplie autour."""
        mots = [sans_accents(m).replace(" ", "") for m in texte.split()]

        def correspond(it):
            return all(m in sans_accents(it.text(0)).replace(" ", "") for m in mots)
        n = 0

        def passer(it):
            nonlocal n
            vu_enfant = False
            for k in range(it.childCount()):
                vu_enfant |= passer(it.child(k))
            soi = bool(mots) and correspond(it)
            vu = not mots or soi or vu_enfant
            if mots and soi and it.data(0, Qt.UserRole)[0] == "lieu":
                n += 1
            it.setHidden(not vu)
            if mots:
                it.setExpanded(vu_enfant)
            return vu
        for k in range(self.arbre.topLevelItemCount()):
            passer(self.arbre.topLevelItem(k))
        if mots:
            self.compte.setText(f"{n} lieu{'x' if n > 1 else ''} trouvé{'s' if n > 1 else ''}")
        else:
            self.compte.setText(f"{len(self.lieux)} lieu{'x' if len(self.lieux) > 1 else ''} dans le système")
            self.suivre_vue(self.vue)

    def _premier(self):
        """Entree : le premier lieu visible (sinon le premier astre)."""
        trouve = None
        it = self.arbre.topLevelItem(0)
        pile = [self.arbre.topLevelItem(k) for k in range(self.arbre.topLevelItemCount())][::-1]
        while pile:
            it = pile.pop()
            if it.isHidden():
                continue
            if it.data(0, Qt.UserRole)[0] == "lieu":
                trouve = it
                break
            if trouve is None and sans_accents(self.champ.text()).replace(" ", "") in sans_accents(it.text(0)).replace(" ", ""):
                trouve = trouve or it
            pile.extend(it.child(k) for k in range(it.childCount() - 1, -1, -1))
        if trouve is not None:
            self.arbre.setCurrentItem(trouve)
            self._item(trouve)

    def _item(self, it, _col=0):
        genre, val = it.data(0, Qt.UserRole)
        if genre == "astre":
            self.choisi.emit(("astre", val))
        else:
            self.choisi.emit(("lieu", self.lieux[val], self.astre_de[val]))

    def eventFilter(self, obj, ev):
        if obj is self.champ:
            if ev.type() == QEvent.ShortcutOverride and ev.key() == Qt.Key_Escape:
                ev.accept()                 # Echap ferme le panneau, pas l'application
                return True
            if ev.type() == QEvent.KeyPress:
                if ev.key() == Qt.Key_Escape:
                    self.fermer.emit()
                    return True
                if ev.key() == Qt.Key_Down:
                    self.arbre.setFocus()
                    if self.arbre.currentItem() is None:
                        self.arbre.setCurrentItem(self.arbre.topLevelItem(0))
                    return True
        return super().eventFilter(obj, ev)


class Recherche(QObject):
    """Onglet + panneau de recherche poses sur la carte (2.17) : l'onglet
    est colle au bord gauche ; au clic, le panneau glisse vers la droite en
    restant colle au bord gauche, l'onglet accroche a son bord droit."""

    def __init__(self, fenetre, carte, f):
        super().__init__(fenetre)
        self.fen, self.carte, self.f = fenetre, carte, f
        self.ouvert = False
        self._attente = None            # lieu a centrer une fois arrive sur son astre
        self.panneau = PanneauRecherche(f, fenetre)
        self.onglet = OngletRecherche(f, fenetre)
        self.onglet.clique.connect(self.basculer)
        self.panneau.choisi.connect(self._choisi)
        self.panneau.fermer.connect(self.fermer)
        self.panneau.hide()
        self.onglet.hide()
        self.anim = QParallelAnimationGroup(self)
        self.a_pan = QPropertyAnimation(self.panneau, b"pos", self)
        self.a_ong = QPropertyAnimation(self.onglet, b"pos", self)
        for a in (self.a_pan, self.a_ong):
            a.setDuration(220)
            a.setEasingCurve(QEasingCurve.OutCubic)
            self.anim.addAnimation(a)
        self.anim.finished.connect(self._fin)

    def largeur(self):
        return round(250 * self.f)

    def _positions(self, ouvert):
        h = self.fen.height()
        y = round(h * 0.42 - self.onglet.height() / 2)
        x = self.largeur() if ouvert else 0
        return QPoint(x - self.largeur(), 0), QPoint(x, y)

    def ajuster(self):
        self.panneau.resize(self.largeur(), self.fen.height())
        p, o = self._positions(self.ouvert)
        self.panneau.move(p)
        self.onglet.move(o)
        self._zones()

    def _zones(self):
        g = QRectF(self.onglet.geometry())
        zones = [g.adjusted(-4, -4, 4, 4)] if self.onglet.isVisible() else []
        if self.ouvert:
            zones.append(QRectF(0, 0, self.largeur(), self.fen.height()))
        self.carte.zones_gauche = zones
        self.carte.marge_gauche = float(self.largeur()) if self.ouvert else 0.0
        self.carte.noms = []
        self.carte.update()

    def _lieux_de(self, astre):
        c = self.carte
        return [l for l in c.lieux_et_marqueurs(astre) if l["categorie"] in c.filtres]

    def montrer(self, vue=None):
        """Onglet toujours visible (2.24). L'arborescence est refaite si le
        systeme, les filtres ou les marqueurs changent ; ce qui est deplie
        suit la vue."""
        vue = vue or self.carte.vue
        systeme = self.carte.systeme_vu()
        signature = (systeme, frozenset(self.carte.filtres), frozenset(self.carte.filtres_marqueurs),
                     tuple(id(m) for ms in self.carte.marqueurs.values() for m in ms),
                     frozenset(self.carte.familles_masquees))
        if signature != getattr(self, "_signature", None):
            self._signature = signature
            self.panneau.vue = vue
            self.panneau.remplir(systeme, self._lieux_de,
                                 [l for l in self.carte.lieux_du_systeme(systeme)
                                  if famille(l) not in self.carte.familles_masquees])
        self.panneau.suivre_vue(vue)
        if self.carte._anim is None and self._attente is not None:
            l, astre = self._attente
            if vue == ("astre", astre):
                self._attente = None
                self.carte.aller_au_lieu(l)
        self.onglet.show()
        self.onglet.raise_()
        self.ajuster()

    def basculer(self):
        self.fermer() if self.ouvert else self.ouvrir()

    def ouvrir(self):
        if self.ouvert:
            return
        self.ouvert = True
        self.onglet.ouvert = True
        self.panneau.show()
        self.panneau.raise_()
        self.onglet.raise_()
        self._animer()
        self._zones()
        self.fen.activateWindow()
        self.panneau.champ.setFocus()
        self.panneau.champ.selectAll()

    def fermer(self):
        if not self.ouvert:
            return
        self.ouvert = False
        self.onglet.ouvert = False
        self._animer()
        self.carte.setFocus()

    def _animer(self):
        self.anim.stop()
        p, o = self._positions(self.ouvert)
        self.a_pan.setStartValue(self.panneau.pos())
        self.a_pan.setEndValue(p)
        self.a_ong.setStartValue(self.onglet.pos())
        self.a_ong.setEndValue(o)
        self.anim.start()
        self.onglet.update()

    def _fin(self):
        if not self.ouvert:
            self.panneau.hide()
        self._zones()

    def _choisi(self, choix):
        """Clic dans l'arborescence : un astre, on y va (une planete a lunes
        : sa region) ; un lieu, on va a son astre puis on le centre."""
        c = self.carte
        if choix[0] == "astre":
            nom = choix[1]
            if c.vue == ("astre", nom):
                return
            if cd.ASTRES[nom]["genre"] == "planete" and a_des_lunes(nom) and c.vue != ("region", nom):
                return c.aller(("region", nom))
            return c.aller(("astre", nom))
        _g, lieu, astre = choix
        if isinstance(astre, tuple):                    # lieu du systeme (2.29)
            return c.choisir_lieu_systeme(lieu, astre[1])
        if c.vue == ("astre", astre):
            return c.aller_au_lieu(lieu)
        self._attente = (lieu, astre)
        c.aller(("astre", astre))


class MenuMarqueurs(QFrame):
    """Liste deroulee sous le bouton « Marqueur perso » (2.19) : un filtre par
    type de marqueur (Cave, Epave, Rochers, Autre), chacun dans sa couleur ;
    coche = montre. Posee sur la carte (la barre est dans la tablette, sous
    la fenetre de la carte) ; elle reste ouverte pendant qu'on coche."""
    change = Signal(object)          # ensemble des types montres

    def __init__(self, f, parent):
        super().__init__(parent)
        self.f = f
        self.setObjectName("menu")
        self.setStyleSheet(f"#menu{{background:rgba(13,17,23,245);border:1px solid #30363d;"
                           f"border-radius:{round(6 * f)}px;}}")
        v = QVBoxLayout(self)
        v.setContentsMargins(round(4 * f), round(4 * f), round(4 * f), round(4 * f))
        v.setSpacing(round(1 * f))
        self.boutons = {}
        for k, _nom, _coul in TYPES_MARQUEUR:
            b = QPushButton()
            b.setCheckable(True)
            b.setChecked(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.toggled.connect(lambda _on, k=k: self._bascule(k))
            v.addWidget(b)
            self.boutons[k] = b
            self._style(k)
        self.adjustSize()
        self.hide()

    def _style(self, k):
        """Coche : losange plein et nom dans la couleur du type ; decoche :
        losange vide, gris."""
        b = self.boutons[k]
        coul = dict((t, c) for t, _n, c in TYPES_MARQUEUR)[k] if b.isChecked() else "#6e7681"
        b.setText(f"{'◆' if b.isChecked() else '◇'}  {NOM_MARQUEUR[k]}")
        px = lambda v: f"{round(v * self.f)}px"  # noqa: E731
        b.setStyleSheet(f"QPushButton{{color:{coul};background:transparent;border:none;text-align:left;"
                        f"padding:{px(5)} {px(10)};font-size:{px(11.5)};font-weight:600;"
                        f"border-radius:{px(4)};}}"
                        f"QPushButton:hover{{background:rgba(255,255,255,22);}}")

    def _bascule(self, k):
        self._style(k)
        self.change.emit(self.types())

    def types(self):
        return {k for k, b in self.boutons.items() if b.isChecked()}


class FenetreCarte(QWidget):
    """Fenetre de la carte, posee sur l'ecran de la tablette. Elle APPARTIENT
    a la tablette (parent) : Windows garde une fenetre possedee au-dessus de
    sa proprietaire, donc un clic sur la barre ne la cache pas (bug de la 1.1
    du test microTech : ecran noir)."""

    def __init__(self, proprietaire):
        super().__init__(proprietaire, Qt.Window | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint | Qt.Tool)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.recherche = None

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.recherche is not None:
            self.recherche.ajuster()


class Tablette(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.NoDropShadowWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        ecran = QGuiApplication.primaryScreen()
        geo = ecran.geometry()
        self.geo = geometrie(geo.width(), geo.height())
        f = self.geo["facteur"]
        self._drag = None
        self.scene = QGraphicsScene(self)
        self.vue = QGraphicsView(self.scene, self)
        self.vue.setFrameShape(QFrame.NoFrame)
        self.vue.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.vue.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.vue.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                                | QPainter.SmoothPixmapTransform)
        self.vue.setBackgroundBrush(QColor(*FOND))
        self.contenu = Ecran()
        self.proxy = self.scene.addWidget(self.contenu)
        lw, lh = self.geo["tab_logique"]
        m, haut = self.geo["marge"], self.geo["haut"]
        pw, ph = int(round(lw * f)), int(round(lh * f))
        self.contenu.setFixedSize(lw, lh)
        self.scene.setSceneRect(0, 0, lw, lh)
        self.vue.setTransform(QTransform.fromScale(f, f))
        self.vue.setGeometry(m, haut, pw, ph)
        self.setFixedSize(pw + 2 * m, ph + haut + m)
        dispo = ecran.availableGeometry()
        self.move(dispo.x() + (dispo.width() - self.width()) // 2,
                  dispo.y() + (dispo.height() - self.height()) // 2)

        self.fen_carte = FenetreCarte(self)
        self.carte = Carte(f)
        self.fen_carte.layout().addWidget(self.carte)
        self.carte.vue_changee.connect(self.contenu.montrer_vue)
        self.contenu.montrer_vue(self.carte.vue)
        self.carte.vue_changee.connect(self._boutons_familles)
        for fam, b in self.contenu.familles.items():
            b.toggled.connect(lambda on, fam=fam: self._filtre_famille(fam, on))
        self._boutons_familles(self.carte.vue)
        for b in self.contenu.filtres.values():
            b.toggled.connect(self._filtres)
        for s, b in self.contenu.systemes.items():
            b.clicked.connect(lambda _c=False, s=s: self._systeme(s))
        self.contenu.recentrer.clicked.connect(self.carte.recentrer)
        self.contenu.retour.clicked.connect(self.carte.remonter)
        self.contenu.plat.clicked.connect(self.carte.basculer_plat)
        self.carte.plat_change.connect(self._plat_change)
        self.recherche = Recherche(self.fen_carte, self.carte, f)
        self.menu_marqueurs = MenuMarqueurs(f, self.fen_carte)
        self.menu_marqueurs.change.connect(self._filtres_marqueurs)
        self.contenu.marqueur.clicked.connect(self._menu_marqueurs)
        self.carte.marqueurs_change.connect(lambda: self.recherche.montrer())
        self.carte.installEventFilter(self)
        self._etat_bouton_marqueur()
        self.fen_carte.recherche = self.recherche
        self.carte.vue_changee.connect(self._recherche_vue)
        QTimer.singleShot(0, lambda: self.recherche.montrer())
        for b in [self.contenu.recentrer, self.contenu.retour, self.contenu.plat]:
            b.clicked.connect(self._carte_devant)
        sc = QShortcut(QKeySequence("Escape"), self)
        sc.setContext(Qt.ApplicationShortcut)
        sc.activated.connect(QApplication.instance().quit)

    def _menu_marqueurs(self):
        """Bouton « Marqueur perso » : la liste se deplie sous lui, sur la carte."""
        m = self.menu_marqueurs
        self._etat_bouton_marqueur()
        if m.isVisible():
            m.hide()
            return
        b = self.contenu.marqueur
        p_scene = self.proxy.mapToScene(QPointF(b.mapTo(self.contenu, QPoint(0, 0))))
        p_glob = self.vue.viewport().mapToGlobal(self.vue.mapFromScene(p_scene))
        local = self.fen_carte.mapFromGlobal(p_glob)
        m.adjustSize()
        x = max(0, min(local.x(), self.fen_carte.width() - m.width()))
        m.move(x, 4)
        m.show()
        m.raise_()
        self._carte_devant()

    def _boutons_familles(self, vue):
        """Un filtre par famille presente dans la vue (2.33)."""
        presentes = self.carte.familles_de_la_vue(vue)
        for fam, b in self.contenu.familles.items():
            b.setVisible(fam in presentes)

    def _filtre_famille(self, fam, on):
        self.carte.changer_famille(fam, on)
        self.recherche.montrer()
        self._carte_devant()

    def _filtres_marqueurs(self, types):
        self.carte.changer_filtres_marqueurs(types)
        self._etat_bouton_marqueur()

    def _etat_bouton_marqueur(self):
        """Bouton allume (comme les filtres) si au moins un type est montre."""
        self.contenu.marqueur.setChecked(bool(self.menu_marqueurs.types()))

    def eventFilter(self, obj, ev):
        # un clic sur la carte replie la liste des marqueurs
        if obj is self.carte and ev.type() == QEvent.MouseButtonPress and self.menu_marqueurs.isVisible():
            self.menu_marqueurs.hide()
        return super().eventFilter(obj, ev)

    def _recherche_vue(self, vue):
        self.recherche.montrer(vue)
        if vue[0] != "astre":
            self.menu_marqueurs.hide()

    def _plat_change(self, on):
        self.contenu.plat.setText("Carte 3D" if on else "Carte 2D")
        self.contenu.filtres["orbite"].setEnabled(not on)   # pas de station en 2D (2.16)

    def _systeme(self, s):
        self.carte.aller(("systeme", s))
        self.contenu.montrer_vue(self.carte.vue)
        self._carte_devant()

    def _filtres(self):
        self.carte.changer_filtres(k for k, b in self.contenu.filtres.items() if b.isChecked())
        self.recherche.montrer()
        self._carte_devant()

    def _carte_devant(self):
        """Filet de securite : la carte repasse devant la tablette."""
        if self.fen_carte.isVisible():
            self.fen_carte.raise_()

    def event(self, ev):
        if ev.type() in (QEvent.WindowActivate, QEvent.MouseButtonRelease):
            QTimer.singleShot(0, self._carte_devant)
        return super().event(ev)

    def rect_global_zone(self):
        z = self.contenu.zone
        p_scene = self.proxy.mapToScene(QPointF(z.mapTo(self.contenu, QPoint(0, 0))))
        p_glob = self.vue.viewport().mapToGlobal(self.vue.mapFromScene(p_scene))
        f = self.geo["facteur"]
        return QRect(p_glob, QPoint(p_glob.x() + int(z.width() * f) - 1,
                                    p_glob.y() + int(z.height() * f) - 1))

    def _placer(self):
        self.fen_carte.setGeometry(self.rect_global_zone())

    def showEvent(self, ev):
        self.fen_carte.show()
        QTimer.singleShot(0, self._placer)

    def hideEvent(self, ev):
        self.fen_carte.hide()

    def moveEvent(self, ev):
        self._placer()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag = ev.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, ev):
        if self._drag is not None:
            self.move(ev.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, ev):
        self._drag = None

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#30363d"), 1.5))
        p.setBrush(QColor("#1a1a1a"))
        f = self.geo["facteur"]
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 28 * f, 28 * f)
        # « CircusPhone » en haut a gauche, comme le bandeau du telephone.
        haut = self.geo["haut"]
        petit = QFont("sans-serif")
        petit.setPixelSize(max(10, int(haut * 0.34)))
        petit.setWeight(QFont.Medium)
        grand = QFont("sans-serif")
        grand.setPixelSize(max(14, int(haut * 0.52)))
        grand.setWeight(QFont.DemiBold)
        fm_p, fm_g = QFontMetricsF(petit), QFontMetricsF(grand)
        x = 28 * f
        ligne = haut / 2 + fm_g.ascent() / 2 - fm_g.descent() / 2 + 1
        p.setFont(petit)
        p.setPen(QColor("#888888"))
        p.drawText(QPointF(x, ligne), "Circus")
        p.setFont(grand)
        p.setPen(QColor("#ffffff"))
        p.drawText(QPointF(x + fm_p.horizontalAdvance("Circus"), ligne), "Phone")
        p.end()


def main():
    app = QApplication(sys.argv)
    tab = Tablette()
    app.aboutToQuit.connect(tab.carte._liberer)
    tab.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

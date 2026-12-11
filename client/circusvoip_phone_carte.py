# -*- coding: utf-8 -*-
"""
circusvoip_phone_carte -- app Star Map du CircusPhone (0.5)
===========================================================

Integre la carte du prototype proto_carte_starmap 2.46
(circusvoip_carte_vue.py) dans le telephone et la tablette, avec la position
du joueur (point « Vous », calcul dans circusvoip_carte_position.py) et ses
marqueurs perso (fichier local, circusvoip_carte_marqueurs.py ; le partage
viendra plus tard).

  - Tablette (paysage) : l'interface du prototype (barre, recherche,
    boutons de systeme).
  - Telephone (portrait) : barre courte (retour, nom de la vue, Filtres,
    2D/3D), filtres dans une liste deroulante, recherche sur toute la
    largeur, boutons de systeme plus petits, fiches en haut de la carte.

La carte est une fenetre OpenGL A PART, rattachee a l'overlay et posee sur
la zone de l'app : un QOpenGLWidget place dans la scene agrandie de la
tablette reste fige. Elle n'est visible que si le telephone est ouvert, l'app
affichee et le voile reseau absent. Rien n'est dessine quand elle est cachee ;
elle est detruite (memoire graphique rendue) apres LIBERATION_MS, et la vue
est reprise telle quelle a la reouverture.

Clavier (D-pad du telephone) : fleches = tourner / deplacer, Entree =
choisir le premier element puis y aller, Retour = fermer la liste ou la
recherche, deselectionner, remonter d'un niveau, puis accueil.

Position du joueur (seulement quand la carte est visible) :
  - toutes les POSITION_MS, la ligne 1 du HUD deja lue par le client
    (aucune lecture d'ecran en plus) ; elle suffit a pied dehors ;
  - sinon la chaine complete (/hierarchy, comme l'Urgence) toutes les
    CHAINE_CIRCUS_S ; une lecture toutes les APPRENTISSAGE_S meme a pied,
    pour apprendre l'identifiant du systeme ;
  - bouton ◎ : la carte va sur le joueur et le suit, jusqu'a ce qu'on la
    bouge. A chaque ouverture (app lancee, ou telephone rouvert par F6),
    elle va sur l'astre ou il se trouve si sa position est connue.
  - vues region et systeme, ou globe tres dezoome : un cercle cyan entoure
    l'astre ou se trouve le joueur (comme OreMap), avec « Vous ».

Marqueurs perso (05/12, Kainan) :
  - bouton ＋ (tablette : « ＋ Marqueur ») : petite fenetre sur la carte, nom
    (vide : « Cave 3 »), type, et un ecran de verification de ce qui sera
    enregistre. La position est FIGEE a l'ouverture ; « Relire ma
    position » la reprend (position de plus de RELEVE_FRAIS_S : une lecture
    est lancee et la remplace des qu'elle arrive) ;
  - sur un astre : losange sur le globe, la carte 2D, dans les hexagones et
    la recherche (dessin du prototype) ;
  - dans l'espace : seulement si le systeme est connu (suppose : accepte,
    et ecrit) ; losange dessine en vues systeme et region. Systeme inconnu :
    « Enregistrer » grise, boutons Stanton / Pyro / Nyx ;
  - clic sur un marqueur : sa fiche, avec Renommer (nom et type, la position
    ne change pas) et Supprimer (confirmation) ;
  - clavier, fenetre ouverte : Entree = taper le nom (Entree a nouveau =
    Enregistrer), gauche/droite = type, Retour = sortir du champ puis fermer.

GPS (05/12, Kainan ; calculs dans circusvoip_carte_gps.py) :
  - « ➤ Guider » dans la fiche d'un marqueur, d'un lieu du jeu ou d'une
    station ; la carte suit le joueur ;
  - [10/12] astre : en arrivant sur lui, sa fiche s'ouvre (« ➤ Guider ») et
    saut quantique vers lui, fini dans sa zone ;
  - bandeau en haut de la carte : liste des etapes (gateway et saut si
    autre systeme, quantum vers la planete puis vers la lune, avec l'OM et
    le lieu les plus proches de la cible a viser), etapes faites barrees,
    cochees toutes seules (meme sautees) ;
  - sur l'astre de la cible : boussole, distance, denivele, vitesse de
    rapprochement, arrivee estimee ; « Arrive » sous 50 m, Terminer ;
  - boussole (Kainan, 05/12 : pas de nord) : la cible est une marque FIXE
    au-dessus du cadran, l'aiguille montre ou regarde le joueur (CamDir :
    Circus OCR 0.1.7+, r_DisplayInfo 2, ligne 1 = l'astre ; a defaut, sa
    direction de marche apres 3 m). Aiguille sur la marque = « ↑ Devant
    toi » (vert) ; sinon « ↗ 25° à droite » / « ↖ 40° à gauche ». Ni l'un
    ni l'autre : « ? » et « Avance de quelques pas ». Voie « camdir » lue 4 fois/s par un
    abonnement a part, seulement en mode boussole ;
  - trait pointille cyan du joueur vers ce que vise l'etape en cours.
"""

from __future__ import annotations

import math
import threading
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QKeyEvent, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF, QRegion, QVector3D)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from circusvoip_phone_apps import PhoneApp

LIBERATION_MS = 20000       # carte cachee depuis ce temps : memoire rendue
SUIVI_MS = 200              # filet : la fenetre de la carte suit la zone
FOND = "#05070d"
# Position du joueur (cf. en-tete)
POSITION_MS = 1000          # lecture de la ligne 1, mise a jour du point
CHAINE_CIRCUS_S = 2.0       # chaine complete (~35-80 ms avec Circus OCR)
APPRENTISSAGE_S = 30.0      # a pied : apprendre l'identifiant du systeme
LIGNE_FRAICHE_S = 5.0       # ligne d'astre recente : la chaine est inutile
ANCIENNE_S = 15.0           # au-dela, le point passe en gris (« il y a ... »)
OUVERTURE_S = 20.0          # a l'ouverture, aller sur le joueur si connu d'ici la
CERCLE_SOUS_PX = 30         # vue astre : globe plus petit (rayon a l'ecran) -> cercle
COULEUR_JOUEUR = "#22d3ee"
# Marqueurs perso
RELEVE_FRAIS_S = 3.0        # position plus ancienne : une lecture est lancee a l'ouverture
MESSAGE_MS = 2500           # « ✓ Marqueur enregistré »
ID_PROVISOIRE = "recu-provisoire"   # 06/12 : marqueur recu, pas encore ajoute
# GPS : orientation (CamDir)
REGARD_MS = 250             # boussole rafraichie 4 fois/s quand CamDir est lu
CAMDIR_VIEUX_S = 2.0        # CamDir plus ancien : boussole nord en haut
CHAINE_RAPIDE_S = 1.5       # chaine des lignes 1 a 4 plus ancienne : /hierarchy reprend
JOURNAL_CAMDIR_S = 1.0      # 09/12 : releve CamDir dans le journal, au plus 1 ligne/s (boussole)
# Jour et nuit (circusvoip_carte_rotation)
JOUR_NUIT_S = 10.0          # carte redessinee au moins toutes les 10 s : la nuit avance
# Telephone : textes de la recherche et du bandeau du GPS (09/12, Kainan)
TEXTE_PORTRAIT = 1.25


# ----------------------------------------------------------------------
#  Icone d'accueil (dessinee : planete a anneau)
# ----------------------------------------------------------------------
def _dessiner_icone(taille=128):
    pm = QPixmap(taille, taille)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    s = float(taille)
    p.setPen(QColor("#30363d"))
    p.setBrush(QColor("#161b22"))
    p.drawRoundedRect(QRectF(0.5, 0.5, s - 1, s - 1), s * 0.24, s * 0.24)
    p.setPen(Qt.NoPen)
    for x, y, r in ((0.22, 0.24, 0.018), (0.80, 0.20, 0.025), (0.74, 0.78, 0.016),
                    (0.24, 0.74, 0.022)):
        p.setBrush(QColor("#c9d1d9"))
        p.drawEllipse(QPointF(s * x, s * y), s * r, s * r)
    anneau = QRectF(-s * 0.37, -s * 0.11, s * 0.74, s * 0.22)
    trait = QPen(QColor("#ffc828"), s * 0.045, Qt.SolidLine, Qt.RoundCap)

    def demi_anneau(depart):
        p.save()
        p.translate(s / 2, s / 2)
        p.rotate(-22)
        p.setPen(trait)
        p.setBrush(Qt.NoBrush)
        p.drawArc(anneau, depart * 16, 180 * 16)
        p.restore()
    demi_anneau(0)                                   # derriere la planete
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#22d3ee"))
    p.drawEllipse(QPointF(s / 2, s / 2), s * 0.21, s * 0.21)
    ombre = QPainterPath()
    ombre.addEllipse(QPointF(s / 2, s / 2), s * 0.21, s * 0.21)
    clair = QPainterPath()
    clair.addEllipse(QPointF(s * 0.44, s * 0.43), s * 0.23, s * 0.23)
    p.setBrush(QColor(5, 40, 70, 130))
    p.drawPath(ombre.subtracted(clair))
    demi_anneau(180)                                 # devant
    p.end()
    return pm


class _IconeCarte:
    def __get__(self, obj, objtype=None):
        cls = objtype or type(obj)
        pm = cls.__dict__.get("_icone_cache")
        if pm is None:
            try:
                pm = _dessiner_icone()
            except Exception:
                return "\U0001FA90"
            cls._icone_cache = pm
        return pm


def _date_texte(iso):
    try:
        import circusvoip_carte_marqueurs as cmq
        return cmq.date_texte(iso)
    except Exception:
        return ""


# ----------------------------------------------------------------------
#  Le point « Vous » sur la carte (telephone et tablette)
# ----------------------------------------------------------------------
def _mixin_joueur(cm):
    """Ajoute a la carte du prototype le point du joueur, sa fiche et le
    clic dessus. Le prototype n'est pas modifie : le dessin se glisse juste
    avant l'echelle (sous les boutons de systeme)."""
    import circusvoip_carte_position as cp
    cd = cm.cd

    class JoueurMixin:
        joueur = None               # SuiviPosition.point
        joueur_age = 0.0
        joueur_raison = ""
        joueur_fiche = False
        joueur_ecran = None         # QPointF du point (ou du centre du cercle) dessine
        joueur_rayon = 0.0          # rayon du cercle autour de l'astre (0 : point seul)
        joueur_zone = None          # cercle seul : etiquette « Vous », seule zone cliquable (06/12)
        # Marqueurs perso : ceux des astres sont dans self.marqueurs (prototype) ;
        # ceux de l'espace ici, dessines en vues systeme et region.
        marqueurs_espace = []
        espace_ecran = []           # [(marqueur, QPointF)] dessines
        actions_marqueur = None     # rappel(action, marqueur) : "renommer", "supprimer"
        fiche_en_haut = False       # telephone : fiches en haut de la carte
        texte_jour = None           # (astre, lat, lon) -> « Nuit · lever dans 12 min » ou None
        message = ""                # « ✓ Marqueur enregistré » (quelques secondes)
        _zones_actions = {}         # action -> (QRectF, marqueur) des boutons de la fiche
        _fiche_actions = None
        gps = None                  # {"cible", "vise"} pendant un guidage (circusvoip_carte_gps)
        haut_reserve = 0.0          # telephone : hauteur du bandeau du GPS (fiches en dessous)
        _voir_cache = False         # 09/12 : _point_joueur rend aussi un point derriere l'astre

        # -- dessin
        def paintGL(self):
            self._zones_actions = {}
            self._fiche_actions = None
            super().paintGL()

        def _dessiner_echelle(self, p, fov):
            try:
                self._dessiner_marqueurs_espace(p)
            except Exception:
                self.espace_ecran = []
            try:
                self._dessiner_joueur(p)
            except Exception:
                self.joueur_ecran = None
            try:
                self._dessiner_gps(p)
            except Exception:
                pass
            try:
                self._dessiner_fiche_astre(p)
            except Exception:
                pass
            super()._dessiner_echelle(p, fov)
            if self.message:
                self._dessiner_message(p)

        def _dessiner_message(self, p):
            fm = QFontMetricsF(self.police_gras)
            w = fm.horizontalAdvance(self.message) + 24
            h = fm.height() + 12
            # Telephone : en bas (la fiche est en haut) ; tablette : en haut.
            y = self.height() - h - 62 * self.f if self.fiche_en_haut else 12 * self.f
            b = QRectF((self.width() - w) / 2, y, w, h)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(QColor("#2ea043"), 1.2))
            p.setBrush(QColor(13, 17, 23, 240))
            p.drawRoundedRect(b, h / 2, h / 2)
            p.setFont(self.police_gras)
            p.setPen(QColor("#3fb950"))
            p.drawText(b, Qt.AlignCenter, self.message)

        # -- [ASTRE 10/12/2026] fiche de l'astre de la vue (choix B de Kainan :
        # en arrivant sur un astre, sa fiche s'ouvre, avec « ➤ Guider » ; pas
        # de halo, Kainan : « c'est ecrit »). Cachee quand un lieu ou un
        # marqueur est choisi (sa fiche prend la place), pendant un guidage,
        # pendant le vol et en carte 2D.
        def _fiche_astre(self):
            genre, A = self.vue
            if (genre != "astre" or A not in cd.ASTRES or cd.ASTRES[A]["genre"] == "etoile"
                    or self.choisi is not None or self.gps or self.plat
                    or self._anim is not None or not callable(self.actions_marqueur)):
                return None
            f = getattr(self, "_fiche_corps", None)
            if f is None or f["astre"] != A:
                f = self._fiche_corps = {"nom": cm.affiche(A), "categorie": "astre",
                                         "genre": "corps", "astre": A}
            return f

        def _dessiner_fiche_astre(self, p):
            m = self._fiche_astre()
            if m is None:
                return
            A = m["astre"]
            a = cd.ASTRES[A]
            parts = [{"planete": "Planète", "lune": "Lune"}.get(a["genre"], "Astre")
                     + (f" de {cm.affiche(a['parent'])}" if a["genre"] == "lune" else "")
                     + f" · {a['systeme']}"]
            j = self.joueur
            if j is not None:
                if j.get("genre") == "astre" and j.get("astre") == A:
                    parts.append("tu es dessus")
                elif j.get("systeme") != a["systeme"]:
                    parts.append(f"tu es dans {j.get('systeme') or 'un autre système'}")
                else:
                    import circusvoip_carte_gps as cg
                    me = cg.mesure(j, cg.cible_astre(A))
                    if me is not None:
                        parts.append(f"à {cp.distance_texte(me['distance'])} de toi")
            self._fiche_actions = m
            reserve = self.haut_reserve
            if self.fiche_en_haut and len(self.lieux.get(A, ([], 0, ""))[0]) <= 6:
                # le prototype ecrit « Aucun lieu... » en haut : la fiche passe dessous
                self.haut_reserve = reserve + 50 * self.f
            try:
                self._boite(p, 8, self.height() - 60 * self.f, m["nom"], " · ".join(parts))
            finally:
                self.haut_reserve = reserve
                self._fiche_actions = None

        # -- GPS : trait du joueur vers l'etape en cours
        def _dessiner_gps(self, p):
            g = self.gps
            if not g or not g.get("vise") or (self._anim is not None and self._vue_avant != self.vue):
                return
            pt = self._point_vise(g)
            cache = False
            if pt is None:
                # 09/12 (Kainan : « le point se trouve derriere quand j'arrive ») :
                # de l'autre cote du globe, il est dessine quand meme, en pointille.
                self._voir_cache = True
                try:
                    pt = self._point_vise(g)
                finally:
                    self._voir_cache = False
                cache = pt is not None
            if pt is None:
                return
            f = self.f
            coul = QColor(COULEUR_JOUEUR)
            if cache:
                coul.setAlpha(170)
            p.setRenderHint(QPainter.Antialiasing, True)
            src = self.joueur_ecran
            if src is not None and math.hypot(src.x() - pt.x(), src.y() - pt.y()) > 12 * f:
                for larg, c in ((4.5 * f, QColor(0, 0, 0, 110 if cache else 150)), (2.0 * f, coul)):
                    stylo = QPen(c, larg, Qt.DashLine, Qt.RoundCap)
                    stylo.setDashPattern([1.5, 3.0] if cache else [3.0, 2.5])
                    p.setPen(stylo)
                    p.drawLine(src, pt)
            p.setBrush(Qt.NoBrush)
            if not cache:
                p.setPen(QPen(QColor(0, 0, 0, 170), 4.0 * f))
                p.drawEllipse(pt, 10 * f, 10 * f)
                p.setPen(QPen(coul, 2.0 * f))
                p.drawEllipse(pt, 10 * f, 10 * f)
                return
            # derriere le globe : cercle pointille, point au centre, « derrière »
            p.setPen(QPen(QColor(0, 0, 0, 150), 4.0 * f))
            p.drawEllipse(pt, 10 * f, 10 * f)
            stylo = QPen(coul, 2.0 * f, Qt.DashLine, Qt.FlatCap)
            stylo.setDashPattern([2.0, 1.6])
            p.setPen(stylo)
            p.drawEllipse(pt, 10 * f, 10 * f)
            p.setPen(Qt.NoPen)
            p.setBrush(coul)
            p.drawEllipse(pt, 2.6 * f, 2.6 * f)
            texte = "derrière"
            fm = QFontMetricsF(self.police)
            lw = fm.horizontalAdvance(texte) + 8
            b = QRectF(pt.x() - lw / 2, pt.y() + 13 * f, lw, fm.height() + 2)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawRoundedRect(b, 3, 3)
            p.setFont(self.police)
            p.setPen(coul)
            p.drawText(b, Qt.AlignCenter, texte)

        def _point_vise(self, g):
            """Point a l'ecran de ce que vise l'etape en cours, ou None."""
            dessines = {n: pt for n, pt, _r in self.corps_ecran}

            def astre(n):
                if n in dessines:
                    return QPointF(dessines[n])
                pl = cd.planete_de(n)
                return QPointF(dessines[pl]) if pl in dessines else None

            def lieu_sys(nom):
                return next((QPointF(q) for l, q in self.lieux_sys_ecran if l.get("nom") == nom), None)
            genre = g["vise"][0]
            if genre == "astre":
                return astre(g["vise"][1])
            if genre == "lieu_sys":
                return lieu_sys(g["vise"][1])
            if genre == "point":                     # balise quantique sur l'astre (06/12)
                b = g["vise"][1]
                return self._point_joueur({"genre": "astre", "astre": b["astre"], "systeme": b["systeme"],
                                           "lat": b["lat"], "lon": b["lon"], "alt_m": b["alt_m"]})
            c = g["cible"]
            if c["genre"] == "corps":                # 10/12 : l'astre lui-meme
                return astre(c["astre"])
            if c["genre"] == "astre":
                pt = self._point_joueur({"genre": "astre", "astre": c["astre"], "systeme": c["systeme"],
                                         "lat": c["lat"], "lon": c["lon"], "alt_m": c["alt_m"]})
                if pt is None and self.vue != ("astre", c["astre"]) and c["systeme"] == self.systeme_vu():
                    pt = astre(c["astre"])
                return pt
            if c.get("station"):
                return lieu_sys(c["nom"])
            return self._point_joueur({"genre": "espace", "systeme": c["systeme"],
                                       "xyz_m": c["xyz_m"], "pres_de": None})

        # -- marqueurs perso dans l'espace
        def _dessiner_marqueurs_espace(self, p):
            """Vues systeme et region : losange de la couleur du type et nom,
            a la position SolarSystem enregistree (vrai rayon des astres pour
            savoir s'il est cache, comme les lieux du systeme)."""
            self.espace_ecran = []
            if (self.plat or self.vue[0] == "astre" or not self.marqueurs_espace
                    or (self._anim is not None and self._vue_avant != self.vue)):
                return
            s = self.systeme_vu()
            proj, _fov = self._projection()
            cam = self._camera()
            mvp = proj * cam
            w, h = self.width(), self.height()
            spheres = [(cam.map(self._rel(cm.position_km(n))), cm.rayon_km(n))
                       for n, _pt, rpx in self.corps_ecran if rpx >= 1.5]
            for m in self.marqueurs_espace:
                if m["systeme"] != s or m["type"] not in self.filtres_marqueurs:
                    continue
                x, y, z = m["xyz_m"]
                rel = self._rel((x / 1000.0, z / 1000.0, -y / 1000.0))
                v = cam.map(rel)
                if -v.z() <= 0:
                    continue
                q = mvp.map(rel)
                sx, sy = (q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * h
                if not (-20 < sx < w + 20 and -20 < sy < h + 20):
                    continue
                lv = v.lengthSquared()
                if any(0 < QVector3D.dotProduct(c, v) / lv < 1
                       and (v * (QVector3D.dotProduct(c, v) / lv) - c).lengthSquared() < R * R
                       for c, R in spheres):
                    continue
                self.espace_ecran.append((m, QPointF(sx, sy)))
            p.setRenderHint(QPainter.Antialiasing, True)
            f = self.f
            for m, pt in self.espace_ecran:
                q = 4.5 * f * 1.35
                p.setPen(QPen(QColor(0, 0, 0), 1.2 * f))
                p.setBrush(cm.COULEUR_MARQUEUR[m["type"]])
                p.drawPolygon(QPolygonF([QPointF(pt.x(), pt.y() - q), QPointF(pt.x() + q, pt.y()),
                                         QPointF(pt.x(), pt.y() + q), QPointF(pt.x() - q, pt.y())]))
                if m is self.choisi:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(255, 255, 255), 1.6 * f))
                    p.drawEllipse(pt, q + 3 * f, q + 3 * f)
                p.setFont(self.police)
                fm = QFontMetricsF(self.police)
                b = QRectF(pt.x() + q + 3 * f, pt.y() - fm.height() / 2 - 1,
                           fm.horizontalAdvance(m["nom_court"]) + 6, fm.height() + 2)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 150))
                p.drawRoundedRect(b, 3, 3)
                p.setPen(QColor(255, 255, 255))
                p.drawText(b, Qt.AlignCenter, m["nom_court"])
            if isinstance(self.choisi, dict) and self.choisi.get("genre") == "espace":
                l1, l2 = self._lignes(self.choisi)
                self._boite(p, 8 + self.marge_gauche, self.height() - 60 * f, l1, l2)

        def _marqueur_espace_sous(self, pos):
            meilleur, d_min = None, 11 * self.f
            for m, pt in self.espace_ecran:
                d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
                if d < d_min:
                    meilleur, d_min = m, d
            return meilleur

        # -- fiche d'un marqueur perso (astre ou espace) : texte et boutons
        def _lignes(self, lieu):
            if isinstance(lieu, dict) and lieu.get("categorie") == "perso" and lieu.get("id"):
                if lieu is self.choisi:
                    self._fiche_actions = lieu      # la boite qui suit porte les boutons
                return self._lignes_marqueur(lieu)
            if isinstance(lieu, dict) and lieu is self.choisi:
                self._fiche_actions = lieu          # lieu du jeu : « Guider »
            return super()._lignes(lieu)

        def _lignes_systeme(self, l):
            if l is self.choisi:
                self._fiche_actions = l             # station, gateway : « Guider »
            return super()._lignes_systeme(l)

        def _actions_de(self, m):
            if m.get("provisoire"):
                # 06/12 : marqueur recu, montre sans etre enregistre
                return [("guider", "➤ Guider", COULEUR_JOUEUR), ("ajouter", "＋ Ajouter", "#3fb950")]
            if m.get("categorie") == "perso" and m.get("id"):
                return [("guider", "➤ Guider", COULEUR_JOUEUR), ("partager", "⤴ Partager", "#ff6fd8"),
                        ("renommer", "Renommer", "#58a6ff"), ("supprimer", "Supprimer", "#f85149")]
            return [("guider", "➤ Guider", COULEUR_JOUEUR)]

        def _couleur_fiche(self, m):
            if m.get("genre") == "corps":
                return QColor(COULEUR_JOUEUR)
            if m.get("categorie") == "perso":
                return cm.COULEUR_MARQUEUR[m["type"]]
            return cm.COULEUR.get(m.get("categorie"), QColor("#ffffff"))

        def _lignes_marqueur(self, m):
            r = m["donnees"]
            nom_de = getattr(self, "nom_contact", None) or (lambda n: str(n))
            if m.get("provisoire"):
                parts = [f"Reçu de {nom_de(m.get('auteur') or '?')} · pas dans tes marqueurs · "
                         f"{cm.NOM_MARQUEUR[m['type']]}"]
            else:
                parts = [f"Marqueur perso · {cm.NOM_MARQUEUR[m['type']]}"]
            if r["genre"] == "astre":
                A = r["astre"]
                ns = "N" if r["lat"] >= 0 else "S"
                eo = "E" if r["lon"] >= 0 else "O"
                parts.append(f"{cm.affiche(A)} · {abs(r['lat']):.2f}° {ns}, {abs(r['lon']):.2f}° {eo}")
                alt = r["alt_m"]
                parts.append(f"altitude {'-' if alt < 0 else ''}{cp.distance_texte(abs(alt))}")
                lieu, d = cp.lieu_proche(self.lieux.get(A, ([], 0, ""))[0], r["lat"], r["lon"],
                                         cm.rayon_km(A))
                if lieu is not None:
                    parts.append(f"à {cp.distance_texte(d)} de {lieu['nom']}")
            else:
                t = f"Espace · {r['systeme']}" + {"suppose": " (supposé)", "deduit": " (après le saut)"}.get(
                    r.get("systeme_etat"), "")
                nom, d = cp.proche_dans_espace(r["systeme"], r["xyz_m"])
                if nom is not None:
                    t += f" · à {cp.distance_texte(d)} de {cm.affiche(nom)}"
                parts.append(t)
            cree = _date_texte(r.get("cree"))
            if r.get("partage_par"):
                parts.append(f"partagé par {nom_de(r['partage_par'])} {_date_texte(r.get('partage_le'))}".rstrip())
            elif cree and not m.get("provisoire"):
                parts.append("créé " + cree)
            return m["nom"], " · ".join(parts)

        def _boite(self, p, x, y, l1, l2):
            m, self._fiche_actions = self._fiche_actions, None
            if m is None or not callable(self.actions_marqueur):
                return super()._boite(p, x, y, l1, l2)
            # Fiche du marqueur choisi : texte sur plusieurs lignes, puis
            # Renommer et Supprimer. Telephone : en haut ; tablette : en bas
            # a gauche, au-dessus de l'aide.
            f = self.f
            fm, fmg = QFontMetricsF(self.police), QFontMetricsF(self.police_gras)
            marge = 8.0
            maxi = max(80.0, min(self.width() - 2 * marge - 8, 420.0 * f))
            mots = Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap
            r1 = fmg.boundingRect(QRectF(0, 0, maxi, 1000), mots, l1)
            r2 = fm.boundingRect(QRectF(0, 0, maxi, 1000), mots, l2)
            boutons = self._actions_de(m)
            larg = [fm.horizontalAdvance(t) + 22 for _k, t, _c in boutons]
            bh = fm.height() + 10
            tw = min(maxi, max(r1.width(), r2.width(), sum(larg) + 8 * (len(larg) - 1)) + 2)
            # 06/12 : 4 boutons ne tiennent pas sur un telephone : retour a la ligne
            rangs, ligne_w = [[]], 0.0
            for i, bw in enumerate(larg):
                if rangs[-1] and ligne_w + 8 + bw > tw:
                    rangs.append([])
                    ligne_w = 0.0
                ligne_w += (8 if rangs[-1] else 0) + bw
                rangs[-1].append(i)
            w = tw + 2 * marge
            h = r1.height() + r2.height() + len(rangs) * (bh + 6) + 10
            if self.fiche_en_haut:
                x, y = 4, 6 + self.haut_reserve
            else:
                y = self.height() - h - 36 * f
            x = min(max(4.0, x), self.width() - w - 4)
            y = min(max(4.0, y), self.height() - h - 4)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(QColor("#30363d"), 1))
            p.setBrush(QColor(13, 17, 23, 240))
            p.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
            p.setPen(self._couleur_fiche(m))
            p.setFont(self.police_gras)
            p.drawText(QRectF(x + marge, y + 4, tw, r1.height()), mots, l1)
            p.setPen(QColor("#8b949e"))
            p.setFont(self.police)
            p.drawText(QRectF(x + marge, y + 4 + r1.height(), tw, r2.height()), mots, l2)
            by0 = y + 10 + r1.height() + r2.height()
            rang_de = {i: k for k, rg in enumerate(rangs) for i in rg}
            bx, rang_prec = x + marge, 0
            for i, ((cle, texte, coul), bw) in enumerate(zip(boutons, larg)):
                if rang_de[i] != rang_prec:
                    bx, rang_prec = x + marge, rang_de[i]
                by = by0 + rang_de[i] * (bh + 6)
                b = QRectF(bx, by, bw, bh)
                plein = cle == "guider"
                p.setPen(QPen(QColor(coul), 1))
                p.setBrush(QColor(coul) if plein else QColor(22, 27, 34, 255))
                p.drawRoundedRect(b, 5, 5)
                p.setPen(QColor("#031014") if plein else QColor(coul))
                p.setFont(self.police_gras if plein else self.police)
                p.drawText(b, Qt.AlignCenter, texte)
                self._zones_actions[cle] = (b, m)
                bx += bw + 8

        def keyPressEvent(self, ev):
            if (ev.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(self.choisi, dict)
                    and self.choisi.get("genre") == "espace"):
                return                              # deja visible (vues systeme et region)
            super().keyPressEvent(ev)

        def _cercle_joueur(self, j):
            """(centre, rayon px) du cercle autour de l'astre du joueur, ou
            None. Vues region et systeme ; vue astre si le globe est petit.
            Astre non dessine dans la vue (lune en vue systeme) : sa planete."""
            if j is None or j["genre"] != "astre" or self.plat:
                return None
            if self._anim is not None and self._vue_avant != self.vue:
                return None
            if j["systeme"] != self.systeme_vu():
                return None
            dessines = {n: (pt, rpx) for n, pt, rpx in self.corps_ecran}
            A = j["astre"]
            if A not in dessines:
                A = cd.planete_de(A)
                if A not in dessines:
                    return None
            pt, rpx = dessines[A]
            if self.vue == ("astre", j["astre"]) and rpx >= CERCLE_SOUS_PX * self.f:
                return None                         # globe assez grand : le point suffit
            return QPointF(pt), max(rpx + 5 * self.f, 9 * self.f)

        def _dessiner_joueur(self, p):
            self.joueur_ecran = None
            self.joueur_rayon = 0.0
            self.joueur_zone = None
            j = self.joueur
            f = self.f
            vieux = self.joueur_age > ANCIENNE_S
            coul = QColor("#8b949e" if vieux else COULEUR_JOUEUR)
            cercle = self._cercle_joueur(j)
            pt = self._point_joueur(j) if j is not None else None
            if cercle is not None:
                c, r = cercle
                p.setRenderHint(QPainter.Antialiasing, True)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(0, 0, 0, 170), 4.5 * f))
                p.drawEllipse(c, r, r)
                p.setPen(QPen(coul, 2.2 * f))
                p.drawEllipse(c, r, r)
                if pt is None:                      # pas de point : le logo sur le haut du cercle
                    # (le nom de l'astre est a cote, pas au-dessus)
                    # en haut a droite du cercle : l'astre reste visible
                    b = self._logo_joueur(p, QPointF(c.x() + r * 0.7071, c.y() - r * 0.7071), coul, vieux)
                    self.joueur_ecran, self.joueur_rayon = c, r
                    # Kainan (06/12) : « je ne peux pas cliquer sur microtech car ça
                    # clique sur mon point ». Le disque reste a l'astre (on y entre),
                    # seul le logo ouvre la fiche.
                    self.joueur_zone = b.adjusted(-4 * f, -4 * f, 4 * f, 4 * f)
            if pt is not None:
                self.joueur_ecran = pt
                self._logo_joueur(p, pt, coul, vieux)
            if self.joueur_fiche:
                l1, l2 = self._lignes_joueur()
                self._boite(p, 8 + self.marge_gauche, self.height() - 60 * self.f, l1, l2)

        def _logo_joueur(self, p, centre, coul, vieux):
            """Kainan (06/12) : « le Vous est trop gros et peut-etre pas
            necessaire, un logo devrait permettre de comprendre que c'est
            nous ». Pastille cyan (grise si la lecture est ancienne), bord
            blanc, silhouette blanche ; rend son rectangle."""
            f = self.f
            r = 8.0 * f
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(QColor(0, 0, 0, 170), 3.5 * f))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(centre, r, r)
            p.setPen(QPen(QColor(255, 255, 255, 240 if not vieux else 170), 1.6 * f))
            p.setBrush(coul)
            p.drawEllipse(centre, r, r)
            # silhouette : tete et epaules, coupees par le bord de la pastille
            blanc = QColor(255, 255, 255, 245 if not vieux else 190)
            p.save()
            chemin = QPainterPath()
            chemin.addEllipse(centre, r - 0.8 * f, r - 0.8 * f)
            p.setClipPath(chemin)
            p.setPen(Qt.NoPen)
            p.setBrush(blanc)
            p.drawEllipse(QPointF(centre.x(), centre.y() - 2.2 * f), 2.6 * f, 2.6 * f)
            p.drawEllipse(QPointF(centre.x(), centre.y() + 6.4 * f), 5.4 * f, 4.4 * f)
            p.restore()
            return QRectF(centre.x() - r, centre.y() - r, 2 * r, 2 * r)

        def _etiquette_vous(self, p, gauche, coul):
            """« Vous » sur fond sombre, son bord gauche centre sur `gauche`."""
            p.setFont(self.police_gras)
            fm = QFontMetricsF(self.police_gras)
            b = QRectF(gauche.x(), gauche.y() - fm.height() / 2 - 1,
                       fm.horizontalAdvance("Vous") + 8, fm.height() + 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawRoundedRect(b, 3, 3)
            p.setPen(coul)
            p.drawText(b, Qt.AlignCenter, "Vous")
            return b

        def _point_joueur(self, j):
            """Le point a l'ecran, ou None s'il n'est pas dans la vue."""
            if self._anim is not None and self._vue_avant != self.vue:
                return None                         # pendant un vol
            if not j.get("systeme") or j["systeme"] != self.systeme_vu():
                return None
            if j["genre"] == "astre":
                A = j["astre"]
                if self.plat:
                    if self.vue != ("astre", A):
                        return None
                    return self._plat_vers_ecran(j["lat"], j["lon"])
                if A not in self._visibles():
                    return None
                if self.vue != ("astre", A):
                    return None                     # vues systeme et region : le cercle
                R = cm.rayon_km(A)
                k = self.rayon_affiche(A) * max(1.0005, 1.0 + j["alt_m"] / 1000.0 / R)
                x, y, z = cd.vecteur(j["lat"], j["lon"], k)
                c = cm.position_km(A)
                # Meme repere que le globe dessine (pole nord vers le haut).
                return self._projeter_monde((c[0] + x, c[1] + z, c[2] - y), A,
                                            sur_corps=not self._voir_cache)
            if self.plat or (j.get("pres_de") and self.vue[0] == "astre"):
                return None                         # astre voisin : vues systeme et region
            x, y, z = j["xyz_m"]
            return self._projeter_monde((x / 1000.0, z / 1000.0, -y / 1000.0), None)

        def _projeter_monde(self, monde, corps, sur_corps=True):
            proj, _fov = self._projection()
            cam = self._camera()
            rel = self._rel(monde)
            v = cam.map(rel)
            if -v.z() <= 0:
                return None
            q = (proj * cam).map(rel)
            w, h = self.width(), self.height()
            x, y = (q.x() + 1) * 0.5 * w, (1 - q.y()) * 0.5 * h
            if not (-20 < x < w + 20 and -20 < y < h + 20):
                return None
            dist = v.length()
            d = v / dist
            for n, _pt, rpx in self.corps_ecran:
                if rpx < 1.5:
                    continue
                c = cam.map(self._rel(cm.position_km(n)))
                R = self.rayon_affiche(n)
                if n == corps:                      # cache par l'astre lui-meme ?
                    if not sur_corps:
                        continue
                    dc = QVector3D.dotProduct(d, c)
                    disc = dc * dc - c.lengthSquared() + R * R
                    if disc > 0 and dc - math.sqrt(disc) < dist - 1e-3 * R:
                        return None
                    continue
                t = QVector3D.dotProduct(c, v) / (dist * dist)
                if 0 < t < 1 and (v * t - c).lengthSquared() < R * R:
                    return None
            return QPointF(x, y)

        # -- fiche
        def _lignes_joueur(self):
            j = self.joueur
            if j is None:
                return "Vous", self.joueur_raison or "Position inconnue."
            l1 = "Vous"
            if self.joueur_age > ANCIENNE_S:
                l1 += f" · position d'il y a {cp.age_texte(self.joueur_age)}"
            parts = []
            if j["genre"] == "astre":
                A = j["astre"]
                ns = "N" if j["lat"] >= 0 else "S"
                eo = "E" if j["lon"] >= 0 else "O"
                parts.append(f"{cm.affiche(A)} · {abs(j['lat']):.2f}° {ns}, {abs(j['lon']):.2f}° {eo}")
                alt = j["alt_m"]
                parts.append(f"altitude {'-' if alt < 0 else ''}{cp.distance_texte(abs(alt))}")
                lieu, d = cp.lieu_proche(self.lieux.get(A, ([], 0, ""))[0], j["lat"], j["lon"], cm.rayon_km(A))
                if lieu is not None:
                    parts.append(f"à {cp.distance_texte(d)} de {lieu['nom']}")
                jour = self.texte_jour(A, j["lat"], j["lon"]) if self.texte_jour else None
                if jour:
                    parts.append(jour)
            else:
                s = j.get("systeme")
                if s is None:
                    parts.append("Espace · système inconnu : touchez Stanton, Pyro ou Nyx")
                else:
                    t = f"Espace · {s}" + {"suppose": " (supposé)", "deduit": " (après le saut)"}.get(
                        j.get("systeme_etat"), "")
                    nom, d = cp.proche_dans_espace(s, j["xyz_m"])
                    if nom is not None:
                        t += f" · à {cp.distance_texte(d)} de {cm.affiche(nom)}"
                    parts.append(t)
            if j.get("dans"):
                parts.append("dans " + ", ".join(j["dans"][:2]))
            if self.joueur_raison and self.joueur_age > ANCIENNE_S:
                # Une lecture ratee ne compte que si la position vieillit :
                # tant qu'elle est recente, elle reste juste (05/12).
                parts.append(self.joueur_raison)
            parts.append(f"HUD : {j.get('brut', '')}")     # verification en jeu (0.5)
            return l1, " · ".join(parts)

        # -- clic sur le point : sa fiche
        def mouseReleaseEvent(self, ev):
            if self._appui is not None and ev.button() == Qt.LeftButton:
                pos = ev.position()
                for action, (b, m) in list(self._zones_actions.items()):
                    if b.contains(pos):
                        self._glisse = None
                        self._appui = None
                        if callable(self.actions_marqueur):
                            self.actions_marqueur(action, m)
                        return
                m = self._marqueur_espace_sous(pos)
                if m is not None:
                    self._glisse = None
                    self._appui = None
                    self.choisi = m
                    self.joueur_fiche = False
                    self.update()
                    return
            # 06/12 : plus de fiche « Vous » (Kainan : « ce bloc pose probleme,
            # pas interessant pour l'utilisateur ») ; un clic sur le logo est
            # un clic ordinaire sur la carte.
            super().mouseReleaseEvent(ev)
            if self.choisi is not None and self.joueur_fiche:
                self.joueur_fiche = False
                self.update()

    return JoueurMixin


# ----------------------------------------------------------------------
#  [10/12/2026] Filtres des stations de Nyx (Kainan : « un filtre juste
#  pour Nyx sur les QV Breaker et People's Service »)
# ----------------------------------------------------------------------
# Deux familles de plus pour les filtres du prototype : leurs boutons
# n'apparaissent que dans une vue qui a de ces stations (seulement Nyx),
# comme ceux des Points Lagrange. Cochees au depart. Le prototype n'est pas
# modifie : sa fonction famille() est enveloppee une fois au chargement.
FAMILLES_NYX = [("qv", "QV Breaker", "orbite"), ("pss", "People's Service", "orbite")]


def _famille_station(nom):
    if nom.startswith("QV Breaker Station"):
        return "qv"
    if nom.startswith("People's Service Station"):
        return "pss"
    return None


def _familles_nyx(cm):
    if getattr(cm, "_familles_nyx", False):
        return
    cm._familles_nyx = True
    cm.FAMILLES = list(cm.FAMILLES) + FAMILLES_NYX
    famille_origine = cm.famille

    def famille(l):
        return famille_origine(l) or _famille_station(str(l.get("nom") or ""))
    cm.famille = famille


# ----------------------------------------------------------------------
#  Telephone en portrait : carte, barre et recherche adaptees
# ----------------------------------------------------------------------
def _classes_portrait(cm):
    """Sous-classes du module de la carte (cm), creees a son chargement."""

    class CartePortrait(cm.Carte):
        def _cote_tuile(self):
            return round(44 * self.f)

        def _dessiner_aide(self, p):
            pass                                    # pas la place

        def _zones_reservees(self):
            f, w, h = self.f, self.width(), self.height()
            zones = [r.adjusted(-4 * f, -4 * f, 4 * f, 4 * f) for r in self._tuiles().values()]
            x1 = w - 16 * f - self._largeur_tuiles()
            zones.append(QRectF(x1 - 150 * f, h - 40 * f, 160 * f, 40 * f))
            zones.extend(self.zones_gauche)
            return zones

        def _dessiner_echelle(self, p, fov):
            """Comme le prototype, avec une note courte."""
            d = self.dist()
            if self.vue[0] == "astre":
                d -= cm.rayon_km(self.vue[1])
            km_px = d * 2 * cm.math.tan(cm.math.radians(fov) / 2) / max(1, self.height())
            note = ""
            if self.plat:
                km_px = ((cm.math.pi * cm.rayon_km(self.vue[1]) / 180.0) / self._ppd()
                         * cm.math.cos(cm.math.radians(self.plat_lat)))
            cible = 80 * self.f * km_px
            e = 10 ** cm.math.floor(cm.math.log10(cible))
            km = next(m * e for m in (1, 2, 5, 10) if m * e >= cible)
            L = km / km_px
            if any(self.rayon_affiche(n) > cm.rayon_km(n) * 1.01
                   for n, _pt, rpx in self.corps_ecran if rpx >= 1.5):
                note = "astres grossis"
            x1 = self.width() - 12 * self.f - self._largeur_tuiles()
            y = self.height() - 12 * self.f
            p.setPen(QPen(QColor("#8b949e"), 1.5))
            p.drawLine(QPointF(x1 - L, y), QPointF(x1, y))
            p.drawLine(QPointF(x1 - L, y - 4), QPointF(x1 - L, y + 4))
            p.drawLine(QPointF(x1, y - 4), QPointF(x1, y + 4))
            p.setFont(self.police)
            p.drawText(QRectF(x1 - 300, y - 20 * self.f, 300, 16 * self.f),
                       Qt.AlignRight | Qt.AlignVCenter, cm.km_lisible(km))
            if note:
                p.drawText(QRectF(x1 - 300, y - 35 * self.f, 300, 16 * self.f),
                           Qt.AlignRight | Qt.AlignVCenter, note)

        def _boite(self, p, x, y, l1, l2):
            """Fiche a la largeur de la carte, texte sur plusieurs lignes ;
            celles du bas passent en haut (l'echelle et les boutons de
            systeme occupent le bas)."""
            fm, fmg = QFontMetricsF(self.police), QFontMetricsF(self.police_gras)
            marge = 8.0
            maxi = max(60.0, self.width() - 2 * marge - 8)
            mots = Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap
            if y < self.height() - 70 * self.f:
                # 09/12 (Kainan : « le texte en gris prend trop place et je
                # pense qu'il est inutile ») : au survol, le nom seul. Les
                # fiches (en bas, remontees en haut) gardent leur detail.
                l2 = ""
            r1 = fmg.boundingRect(QRectF(0, 0, maxi, 1000), mots, l1)
            r2 = fm.boundingRect(QRectF(0, 0, maxi, 1000), mots, l2) if l2 else QRectF()
            tw = min(maxi, max(r1.width(), r2.width()) + 2)
            w = tw + 2 * marge
            h = r1.height() + r2.height() + 8
            if y >= self.height() - 70 * self.f:
                x, y = 4, 6 + getattr(self, "haut_reserve", 0.0)
            x = min(max(4.0, x), self.width() - w - 4)
            y = min(max(4.0, y), self.height() - h - 4)
            p.setPen(QPen(QColor("#30363d"), 1))
            p.setBrush(QColor(13, 17, 23, 235))
            p.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
            p.setPen(QColor(255, 255, 255))
            p.setFont(self.police_gras)
            p.drawText(QRectF(x + marge, y + 4, tw, r1.height()), mots, l1)
            p.setPen(QColor("#8b949e"))
            p.setFont(self.police)
            p.drawText(QRectF(x + marge, y + 4 + r1.height(), tw, r2.height()), mots, l2)

    class EcranPortrait(QWidget):
        """Barre courte ; les memes boutons que cm.Ecran, ranges dans la
        liste « Filtres » (MenuFiltres)."""

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setAttribute(Qt.WA_StyledBackground, True)
            self.setStyleSheet(f"background:{FOND};")
            v = QVBoxLayout(self)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(0)
            barre = QWidget()
            barre.setStyleSheet("background:#0d1117;")
            h = QHBoxLayout(barre)
            h.setContentsMargins(5, 4, 5, 4)
            h.setSpacing(4)

            def bouton(texte, couleur="#58a6ff", coche=False):
                b = QPushButton(texte)
                b.setCheckable(coche)
                b.setFocusPolicy(Qt.NoFocus)
                b.setStyleSheet(cm.BOUTON % couleur)
                return b
            self.retour = bouton("‹")
            self.retour.setFixedWidth(28)
            h.addWidget(self.retour)
            self.titre = QLabel("")
            self.titre.setStyleSheet("color:#c9d1d9;font-size:9pt;font-weight:700;"
                                     "padding-left:3px;")
            self.titre.setMinimumWidth(1)
            h.addWidget(self.titre, 1)
            self.ma_position = bouton("◎", COULEUR_JOUEUR, True)
            self.ma_position.setFixedWidth(30)
            self.ma_position.setToolTip("Ma position")
            h.addWidget(self.ma_position)
            self.nouveau = bouton("＋", "#ff6fd8")
            self.nouveau.setFixedWidth(30)
            self.nouveau.setToolTip("Nouveau marqueur à ma position")
            h.addWidget(self.nouveau)
            self.bouton_filtres = bouton("Filtres ▾", "#58a6ff", True)
            h.addWidget(self.bouton_filtres)
            self.plat = bouton("2D")
            self.plat.setFixedWidth(34)
            h.addWidget(self.plat)
            v.addWidget(barre)
            self.zone = QWidget()
            v.addWidget(self.zone, 1)
            self.filtres, self.familles, self.systemes = {}, {}, {}
            for cle, nom, couleur, _p in cm.CATEGORIES:
                b = bouton(nom, couleur, True)
                b.setChecked(True)
                self.filtres[cle] = b
            for fam, nom, cat in cm.FAMILLES:
                b = bouton(nom, cm.COULEUR[cat].name(), True)
                b.setChecked(fam not in cm.FAMILLES_DECOCHEES)
                self.familles[fam] = b
            self.marqueur = bouton("", "#ff6fd8", True)     # sans usage en portrait
            self.marqueur.setParent(self)
            self.marqueur.hide()
            self.recentrer = bouton("Recentrer")

        def montrer_vue(self, vue):
            genre, nom = vue
            self._nom = nom if genre == "systeme" else cm.affiche(nom)
            self._elider()
            astre = genre == "astre"
            for b in self.filtres.values():
                b.setVisible(astre)
            self.plat.setVisible(astre)
            self.retour.setEnabled(genre != "systeme")

        def _elider(self):
            fm = self.titre.fontMetrics()
            self.titre.setText(fm.elidedText(getattr(self, "_nom", ""), Qt.ElideRight,
                                             max(20, self.titre.width() - 4)))

        def resizeEvent(self, ev):
            super().resizeEvent(ev)
            QTimer.singleShot(0, self, self._elider)

        def texte_plat(self, on):
            self.plat.setText("3D" if on else "2D")

    class MenuFiltres(QFrame):
        """Liste deroulee sous « Filtres », posee sur la carte."""

        def __init__(self, ecran, menu_marqueurs, parent):
            super().__init__(parent)
            self.setObjectName("filtres")
            self.setStyleSheet("#filtres{background:rgba(13,17,23,245);"
                               "border:1px solid #30363d;border-radius:6px;}")
            v = QVBoxLayout(self)
            v.setContentsMargins(6, 6, 6, 6)
            v.setSpacing(3)
            for b in list(ecran.filtres.values()) + list(ecran.familles.values()):
                v.addWidget(b)
            self.titre_marqueurs = QLabel("Marqueurs perso")
            self.titre_marqueurs.setStyleSheet("color:#8b949e;font-size:8pt;background:transparent;"
                                               "padding-top:3px;")
            v.addWidget(self.titre_marqueurs)
            v.addWidget(menu_marqueurs)
            v.addWidget(ecran.recentrer)
            self.menu_marqueurs = menu_marqueurs
            self.hide()

        def montrer_vue(self, vue):
            astre = vue[0] == "astre"
            self.titre_marqueurs.setVisible(astre)
            self.menu_marqueurs.setVisible(astre)

        def placer(self):
            """En haut a droite de la carte, a la taille de son contenu."""
            p = self.parentWidget()
            self.layout().invalidate()
            self.layout().activate()
            h = self.layout().totalSizeHint().height()
            w = min(max(170, self.layout().totalSizeHint().width()), p.width() - 8)
            self.setGeometry(p.width() - w - 4, 4, w, min(h, p.height() - 8))

    class RecherchePortrait(cm.Recherche):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            # 09/12 (Kainan : « le texte de recherche [...] est un peu trop
            # petit ») : textes du panneau agrandis de TEXTE_PORTRAIT. Les
            # regles ajoutees a la fin remplacent celles du prototype.
            pan = self.panneau
            f = getattr(pan, "f", 1.0) * TEXTE_PORTRAIT
            px = lambda v: f"{round(v * f)}px"      # noqa: E731
            pan.setStyleSheet(pan.styleSheet()
                              + f"QLabel{{font-size:{px(10)};}}"
                              + f"QLabel#titre{{font-size:{px(12)};}}"
                              + f"QLineEdit{{font-size:{px(11.5)};}}"
                              + f"QTreeWidget{{font-size:{px(11)};}}")

        def largeur(self):
            return max(120, self.fen.width() - self.onglet.width())

        def _choisi(self, choix):
            super()._choisi(choix)
            self.fermer()                          # le panneau couvre la carte

    return CartePortrait, EcranPortrait, MenuFiltres, RecherchePortrait


# ----------------------------------------------------------------------
#  Marqueur perso : petite fenetre (nom, type, verification) et confirmation
# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
#  06/12 (Kainan) : suivi du joueur dans la region d'une planete, et
#  hexagone du joueur ouvert tout seul
# ----------------------------------------------------------------------
REGION_MARGE = 1.25         # region d'une planete : 1,25 x l'orbite de sa lune la plus lointaine
_GRILLE = {}


def _planete_de_region(cm, systeme, xyz):
    """Planete a lunes dont le joueur (dans l'espace, xyz SolarSystem en m)
    est dans la region, ou None. Entre Crusader et Daymar (63 000 km), le
    joueur n'est pres d'aucun astre (4 rayons) mais reste dans la region de
    Crusader : la carte n'a pas a passer par la vue systeme."""
    cd = cm.cd
    meilleur = None
    for n, a in cd.ASTRES.items():
        if a["systeme"] != systeme or a["genre"] != "planete" or not cm.a_des_lunes(n):
            continue
        c = (a["x_gm"] * 1e9, a["y_gm"] * 1e9, 0.0)
        r_max = max(math.dist(c, (cd.ASTRES[l]["x_gm"] * 1e9, cd.ASTRES[l]["y_gm"] * 1e9, 0.0))
                    for l in cd.satellites(n))
        k = math.dist(xyz, c) / max(1.0, REGION_MARGE * r_max)
        if k < 1.0 and (meilleur is None or k < meilleur[1]):
            meilleur = (n, k)
    return meilleur[0] if meilleur else None


def _cellule_de(cm, lat, lon):
    """Numero de l'hexagone de la grille de la carte qui contient (lat, lon),
    avec le meme test que les lieux (cm.hexagones_occupes)."""
    n = cm.HEXA_FREQUENCE
    cellules = _GRILLE.get(n)
    if cellules is None:
        cellules = _GRILLE[n] = cm.grille_hexagones(n)
    v = cm.vecteur(lat, lon)
    proches = sorted(range(len(cellules)), key=lambda k: -sum(p * q for p, q in zip(cellules[k][0], v)))[:4]
    return next((k for k in proches
                 if cm._dans(cm._plan(v, cellules[k][0], *cellules[k][2]), cellules[k][3])), proches[0])


def _classes_marqueur(cm):
    """Fenetres posees sur la carte (enfants de sa fenetre, comme les listes
    de filtres). Telephone : en bas, types sur 2 lignes ; tablette : a
    droite du globe, types sur une ligne."""
    import html as _html
    import circusvoip_carte_marqueurs as cmq

    def esc(t):
        return _html.escape(str(t), quote=False)

    def rgba(coul, a):
        c = QColor(coul)
        return f"rgba({c.red()},{c.green()},{c.blue()},{a})"

    class FenetreMarqueur(QFrame):
        enregistrer = Signal(str, str)      # nom (vide : nom par defaut), type
        annuler = Signal()
        relire = Signal()
        systeme = Signal(str)               # systeme designe (systeme inconnu)

        def __init__(self, f, portrait, parent):
            super().__init__(parent)
            self.f, self.portrait = f, portrait
            self._defaut = lambda _t: ""
            self.edition = False
            px = lambda v: f"{round(v * f)}px"      # noqa: E731
            self.px = px
            self.setObjectName("fenmarq")
            self.setStyleSheet(
                f"#fenmarq{{background:rgba(13,17,23,248);border:1px solid #30363d;"
                f"border-radius:{px(10)};}}"
                f"QLabel{{background:transparent;color:#c9d1d9;font-size:{px(11)};}}"
                f"QLineEdit{{background:#0d1117;color:#e6edf3;border:1px solid #30363d;"
                f"border-radius:{px(6)};padding:{px(5)} {px(8)};font-size:{px(12)};"
                f"selection-background-color:#1f6feb;}}"
                f"QLineEdit:focus{{border-color:#ff6fd8;}}")
            v = QVBoxLayout(self)
            v.setContentsMargins(round(12 * f), round(10 * f), round(12 * f), round(10 * f))
            v.setSpacing(round(5 * f))
            h = QHBoxLayout()
            self.titre = QLabel("Nouveau marqueur")
            self.titre.setStyleSheet(f"font-size:{px(13.5)};font-weight:700;color:#ffffff;")
            h.addWidget(self.titre, 1)
            fermer = QPushButton("✕")
            fermer.setFocusPolicy(Qt.NoFocus)
            fermer.setCursor(Qt.PointingHandCursor)
            fermer.setStyleSheet(f"QPushButton{{color:#8b949e;background:transparent;border:none;"
                                 f"font-size:{px(13)};padding:0 {px(2)};}}"
                                 f"QPushButton:hover{{color:#ffffff;}}")
            fermer.clicked.connect(self.annuler)
            h.addWidget(fermer)
            v.addLayout(h)
            self.sous_titre = QLabel("À ta position actuelle, lue sur le HUD")
            self.sous_titre.setStyleSheet(f"color:#8b949e;font-size:{px(10)};")
            self.sous_titre.setWordWrap(True)
            v.addWidget(self.sous_titre)
            h = QHBoxLayout()
            self.lib_nom = QLabel("Nom")
            self.lib_nom.setStyleSheet(f"color:#8b949e;font-size:{px(10.5)};")
            self.compte = QLabel(f"0 / {cmq.NOM_MAX}")
            self.compte.setStyleSheet(f"color:#6e7681;font-size:{px(10)};")
            h.addWidget(self.lib_nom, 1)
            h.addWidget(self.compte)
            v.addLayout(h)
            self.champ = QLineEdit()
            self.champ.setMaxLength(cmq.NOM_MAX)
            self.champ.textChanged.connect(
                lambda t: self.compte.setText(f"{len(t)} / {cmq.NOM_MAX}"))
            self.champ.returnPressed.connect(self._valider)
            v.addWidget(self.champ)
            lib = QLabel("Type")
            lib.setStyleSheet(f"color:#8b949e;font-size:{px(10.5)};")
            v.addWidget(lib)
            grille = QGridLayout()
            grille.setSpacing(round(5 * f))
            self.types = {}
            groupe = QButtonGroup(self)
            groupe.setExclusive(True)
            for i, (k, nom, coul) in enumerate(cm.TYPES_MARQUEUR):
                b = QPushButton(f"◆  {nom}")
                b.setCheckable(True)
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    f"QPushButton{{color:{coul};background:#161b22;border:1px solid #30363d;"
                    f"border-radius:{px(6)};padding:{px(6)} {px(4)};font-size:{px(11)};"
                    f"font-weight:600;}}"
                    f"QPushButton:checked{{background:{rgba(coul, 46)};border:{px(2)} solid {coul};}}")
                b.toggled.connect(lambda on, k=k: on and self._type_change(k))
                groupe.addButton(b)
                if portrait:
                    grille.addWidget(b, i // 2, i % 2)
                else:
                    grille.addWidget(b, 0, i)
                self.types[k] = b
            v.addLayout(grille)
            lib = QLabel("Ce qui sera enregistré")
            lib.setStyleSheet(f"color:#8b949e;font-size:{px(10.5)};padding-top:{px(3)};")
            self.lib_ecran = lib
            v.addWidget(lib)
            self.ecran = QLabel("")
            self.ecran.setObjectName("ecranverif")
            self.ecran.setWordWrap(True)
            self.ecran.setTextFormat(Qt.RichText)
            self.ecran.setStyleSheet(
                f"#ecranverif{{background:#010409;border:1px solid #21262d;border-radius:{px(6)};"
                f"padding:{px(6)} {px(8)};font-size:{px(10.5)};color:#e6edf3;"
                f"font-family:Consolas,'DejaVu Sans Mono',monospace;}}")
            v.addWidget(self.ecran)
            self.choix_systeme = QWidget()
            self.choix_systeme.setObjectName("choixsys")
            self.choix_systeme.setStyleSheet("#choixsys{background:transparent;}")
            vs = QVBoxLayout(self.choix_systeme)
            vs.setContentsMargins(0, 0, 0, 0)
            vs.setSpacing(round(3 * f))
            lib = QLabel("Je suis dans le système :")
            lib.setStyleSheet(f"color:#8b949e;font-size:{px(10.5)};")
            vs.addWidget(lib)
            hs = QHBoxLayout()
            hs.setSpacing(round(5 * f))
            vs.addLayout(hs)
            for nom in ("Stanton", "Pyro", "Nyx"):
                b = QPushButton(nom)
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(cm.BOUTON % "#58a6ff")
                b.clicked.connect(lambda _c=False, nom=nom: self.systeme.emit(nom))
                hs.addWidget(b)
            hs.addStretch(1)
            v.addWidget(self.choix_systeme)
            self.bouton_relire = QPushButton("↻ Relire ma position")
            self.bouton_relire.setFocusPolicy(Qt.NoFocus)
            self.bouton_relire.setCursor(Qt.PointingHandCursor)
            self.bouton_relire.setStyleSheet(
                f"QPushButton{{color:#58a6ff;background:transparent;border:none;text-align:left;"
                f"font-size:{px(11)};padding:{px(2)} 0;}}"
                f"QPushButton:hover{{text-decoration:underline;}}"
                f"QPushButton:disabled{{color:#6e7681;}}")
            self.bouton_relire.clicked.connect(self.relire)
            v.addWidget(self.bouton_relire, 0, Qt.AlignLeft)
            self.erreur = QLabel("")
            self.erreur.setWordWrap(True)
            self.erreur.setStyleSheet(f"color:#f85149;font-size:{px(10.5)};")
            self.erreur.hide()
            v.addWidget(self.erreur)
            h = QHBoxLayout()
            h.setSpacing(round(8 * f))
            b_annuler = QPushButton("Annuler")
            self.b_ok = QPushButton("Enregistrer")
            for b, coul, fond in ((b_annuler, "#c9d1d9", "#21262d"), (self.b_ok, "#ffffff", "#238636")):
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    f"QPushButton{{color:{coul};background:{fond};border:1px solid #30363d;"
                    f"border-radius:{px(6)};padding:{px(7)} {px(10)};font-size:{px(11.5)};"
                    f"font-weight:600;}}"
                    f"QPushButton:disabled{{color:#6e7681;background:#161b22;border-color:#21262d;}}")
                h.addWidget(b, 1)
            b_annuler.clicked.connect(self.annuler)
            self.b_ok.clicked.connect(self._valider)
            v.addLayout(h)
            self.hide()

        # -- ouverture
        def ouvrir(self, edition, nom, type_, defaut):
            """defaut(type) -> nom propose quand le champ est vide."""
            self.edition = edition
            self._defaut = defaut
            self.titre.setText("Modifier le marqueur" if edition else "Nouveau marqueur")
            self.sous_titre.setText("Le nom et le type changent ; la position, non." if edition
                                    else "À ta position actuelle, lue sur le HUD")
            self.lib_ecran.setText("Position enregistrée (ne change pas)" if edition
                                   else "Ce qui sera enregistré")
            self.bouton_relire.setVisible(not edition)
            self.erreur.hide()
            self.champ.setText(nom)
            self.types.get(type_, self.types["cave"]).setChecked(True)
            self._type_change(self.type_choisi())
            self.show()
            self.placer()
            self.raise_()

        def type_choisi(self):
            return next((k for k, b in self.types.items() if b.isChecked()), "cave")

        def changer_type(self, sens):
            cles = [k for k, _n, _c in cm.TYPES_MARQUEUR]
            i = (cles.index(self.type_choisi()) + sens) % len(cles)
            self.types[cles[i]].setChecked(True)

        def _type_change(self, k):
            d = self._defaut(k)
            self.champ.setPlaceholderText(d)
            self.lib_nom.setText(f"Nom (vide : « {d} »)" if d else "Nom")

        def _valider(self):
            if self.b_ok.isEnabled():
                self.enregistrer.emit(self.champ.text(), self.type_choisi())

        def montrer_erreur(self, texte):
            self.erreur.setText(texte)
            self.erreur.setVisible(bool(texte))
            self.placer()

        # -- ecran de verification
        def montrer(self, verif, en_cours=False, cree=""):
            """verif : circusvoip_carte_marqueurs.verification (ou lignes
            d'un marqueur enregistre, en modification)."""
            px = self.px
            if verif["ok"]:
                rangs = []
                for lib, val in verif["lignes"]:
                    coul = "#e6edf3"
                    if lib == "Lecture" and verif.get("vieux"):
                        coul = "#d29922"
                    if lib == "Lecture" and en_cours:
                        val += " · lecture en cours…"
                    rangs.append(f"<tr><td style='color:#8b949e;padding-right:{px(10)};'>"
                                 f"{esc(lib)}</td><td style='color:{coul};'>{esc(val)}</td></tr>")
                if cree:
                    rangs.append(f"<tr><td style='color:#8b949e;padding-right:{px(10)};'>Créé</td>"
                                 f"<td>{esc(cree)}</td></tr>")
                texte = f"<table cellspacing='0' cellpadding='1'>{''.join(rangs)}</table>"
                if verif.get("vieux") and not en_cours:
                    texte += (f"<div style='color:#d29922;margin-top:{px(4)};'>Position ancienne : "
                              f"relis-la si tu as bougé.</div>")
                self.choix_systeme.hide()
            else:
                texte = (f"<div style='color:#f0883e;font-weight:700;'>⚠ {esc(verif['titre'])}</div>")
                if verif.get("brut"):
                    texte += f"<div style='color:#8b949e;'>Lu : {esc(verif['brut'])}</div>"
                texte += (f"<div style='margin-top:{px(4)};font-family:sans-serif;font-weight:400;"
                          f"color:#c9d1d9;'>"
                          f"{esc(verif['texte'])}</div>")
                if en_cours:
                    texte += f"<div style='color:#8b949e;margin-top:{px(4)};'>Lecture en cours…</div>"
                self.choix_systeme.setVisible(verif["titre"] == "Système inconnu")
            self.ecran.setText(texte)
            self.b_ok.setEnabled(bool(verif["ok"]))
            self.bouton_relire.setEnabled(not en_cours)
            self.placer()

        def placer(self):
            p = self.parentWidget()
            if p is None or not self.isVisible():
                return
            f = self.f
            if self.portrait:
                w = max(160, p.width() - 8)
            else:
                w = min(max(200, p.width() - 16), round(330 * f))
            self.layout().activate()
            h = min(self.heightForWidth(w) if self.hasHeightForWidth() else self.sizeHint().height(),
                    p.height() - 8)
            h = max(h, min(self.minimumSizeHint().height(), p.height() - 8))
            if self.portrait:
                self.setGeometry(4, p.height() - h - 4, w, h)
            else:
                self.setGeometry(p.width() - w - 8, 8, w, h)

    class BoiteConfirmation(QFrame):
        confirmer = Signal()
        annuler = Signal()

        def __init__(self, f, parent):
            super().__init__(parent)
            self.f = f
            px = lambda v: f"{round(v * f)}px"      # noqa: E731
            self.setObjectName("confirm")
            self.setStyleSheet(
                f"#confirm{{background:rgba(13,17,23,250);border:1px solid rgba(248,81,73,110);"
                f"border-radius:{px(10)};}}"
                f"QLabel{{background:transparent;color:#c9d1d9;font-size:{px(11)};}}")
            v = QVBoxLayout(self)
            v.setContentsMargins(round(14 * f), round(12 * f), round(14 * f), round(12 * f))
            v.setSpacing(round(6 * f))
            self.titre = QLabel("")
            self.titre.setWordWrap(True)
            self.titre.setStyleSheet(f"font-size:{px(13)};font-weight:700;color:#ffffff;")
            v.addWidget(self.titre)
            t = QLabel("Le marqueur disparaît de la carte et de la recherche. "
                       "Cette action ne s'annule pas.")
            t.setWordWrap(True)
            t.setStyleSheet(f"color:#8b949e;font-size:{px(10.5)};")
            v.addWidget(t)
            h = QHBoxLayout()
            h.setSpacing(round(8 * f))
            for texte, coul, fond, sig in (("Annuler", "#c9d1d9", "#21262d", self.annuler),
                                           ("Supprimer", "#ffffff", "#da3633", self.confirmer)):
                b = QPushButton(texte)
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(f"QPushButton{{color:{coul};background:{fond};border:1px solid #30363d;"
                                f"border-radius:{px(6)};padding:{px(7)} {px(10)};font-size:{px(11.5)};"
                                f"font-weight:600;}}")
                b.clicked.connect(sig)
                h.addWidget(b, 1)
            v.addLayout(h)
            self.ident = None
            self.hide()

        def ouvrir(self, ident, nom):
            self.ident = ident
            self.titre.setText(f"Supprimer « {nom} » ?")
            self.show()
            self.placer()
            self.raise_()

        def placer(self):
            p = self.parentWidget()
            if p is None or not self.isVisible():
                return
            w = min(p.width() - 16, round(300 * self.f))
            self.layout().activate()
            h = self.heightForWidth(w) if self.hasHeightForWidth() else self.sizeHint().height()
            self.setGeometry((p.width() - w) // 2, max(8, (p.height() - h) // 2), w, h)

    class FenetrePartage(QFrame):
        """06/12 : « ⤴ Partager » d'un marqueur perso. Page 1 : contacts et
        groupes de la messagerie ; page 2 : confirmation (ce qui part)."""
        envoyer = Signal(str, str)          # cle de conversation, libelle
        annuler = Signal()

        def __init__(self, f, portrait, parent):
            super().__init__(parent)
            self.f, self.portrait = f, portrait
            px = lambda v: f"{round(v * f)}px"      # noqa: E731
            self.px = px
            self.setObjectName("fenpart")
            self.setStyleSheet(
                f"#fenpart{{background:rgba(13,17,23,248);border:1px solid #30363d;"
                f"border-radius:{px(10)};}}"
                f"QLabel{{background:transparent;color:#c9d1d9;font-size:{px(11)};}}"
                f"QScrollArea{{background:transparent;border:none;}}"
                f"QScrollBar:vertical{{width:{px(6)};background:transparent;border:none;}}"
                f"QScrollBar::handle:vertical{{background:#30363d;border-radius:{px(3)};min-height:{px(20)};}}"
                f"QScrollBar::add-line,QScrollBar::sub-line{{height:0;}}"
                f"QScrollBar::add-page,QScrollBar::sub-page{{background:transparent;}}")
            v = QVBoxLayout(self)
            v.setContentsMargins(round(12 * f), round(10 * f), round(12 * f), round(10 * f))
            v.setSpacing(round(6 * f))
            h = QHBoxLayout()
            self.titre = QLabel("")
            self.titre.setWordWrap(True)
            self.titre.setStyleSheet(f"font-size:{px(13.5)};font-weight:700;color:#ffffff;")
            h.addWidget(self.titre, 1)
            fermer = QPushButton("✕")
            fermer.setFocusPolicy(Qt.NoFocus)
            fermer.setCursor(Qt.PointingHandCursor)
            fermer.setStyleSheet(f"QPushButton{{color:#8b949e;background:transparent;border:none;"
                                 f"font-size:{px(13)};padding:0 {px(2)};}}"
                                 f"QPushButton:hover{{color:#ffffff;}}")
            fermer.clicked.connect(self.annuler)
            h.addWidget(fermer, 0, Qt.AlignTop)
            v.addLayout(h)
            # page 1 : destinataires
            self.zone = QScrollArea()
            self.zone.setWidgetResizable(True)
            self.zone.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            hote = QWidget()
            hote.setObjectName("hotepart")
            hote.setStyleSheet("#hotepart{background:transparent;}")
            self.liste = QVBoxLayout(hote)
            self.liste.setContentsMargins(0, 0, 0, 0)
            self.liste.setSpacing(round(5 * f))
            self.zone.setWidget(hote)
            v.addWidget(self.zone, 1)
            # page 2 : confirmation
            self.texte = QLabel("")
            self.texte.setWordWrap(True)
            self.texte.setStyleSheet(f"color:#c9d1d9;font-size:{px(11)};")
            v.addWidget(self.texte)
            self.ecran = QLabel("")
            self.ecran.setObjectName("ecranpart")
            self.ecran.setWordWrap(True)
            self.ecran.setTextFormat(Qt.RichText)
            self.ecran.setStyleSheet(
                f"#ecranpart{{background:#010409;border:1px solid #21262d;border-radius:{px(6)};"
                f"padding:{px(6)} {px(8)};font-size:{px(10.5)};color:#e6edf3;"
                f"font-family:Consolas,'DejaVu Sans Mono',monospace;}}")
            v.addWidget(self.ecran)
            self.erreur = QLabel("")
            self.erreur.setWordWrap(True)
            self.erreur.setStyleSheet(f"color:#f85149;font-size:{px(10.5)};")
            v.addWidget(self.erreur)
            self.boutons = QWidget()
            self.boutons.setObjectName("btnpart")
            self.boutons.setStyleSheet("#btnpart{background:transparent;}")
            hb = QHBoxLayout(self.boutons)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(round(8 * f))
            self.b_retour = QPushButton("Retour")
            self.b_ok = QPushButton("Envoyer")
            for b, coul, fond in ((self.b_retour, "#c9d1d9", "#21262d"), (self.b_ok, "#ffffff", "#1f6feb")):
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    f"QPushButton{{color:{coul};background:{fond};border:1px solid #30363d;"
                    f"border-radius:{px(6)};padding:{px(7)} {px(10)};font-size:{px(11.5)};"
                    f"font-weight:600;}}")
                hb.addWidget(b, 1)
            self.b_retour.clicked.connect(self._page_choix)
            self.b_ok.clicked.connect(self._envoyer)
            v.addWidget(self.boutons)
            self.dest = []                  # [(cle, libelle, sous, groupe)]
            self.lignes = []
            self.idx = 0
            self.choix = None
            self.ident = None
            self.nom = ""
            self.hide()

        def ouvrir(self, ident, nom, verif_lignes, destinataires):
            self.ident, self.nom = ident, nom
            self._lignes_verif = verif_lignes
            self.dest = list(destinataires)
            self._page_choix()
            self.show()
            self.placer()
            self.raise_()

        def _bouton_dest(self, i, cle, libelle, sous, groupe):
            px = self.px
            b = QPushButton(libelle + (f"\n{sous}" if sous else ""))
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton{{color:#e6edf3;background:#161b22;border:1px solid #21262d;"
                f"border-radius:{px(6)};padding:{px(6)} {px(9)};font-size:{px(11.5)};text-align:left;}}"
                f"QPushButton:hover{{border-color:#388bfd;}}")
            b.clicked.connect(lambda _c=False, i=i: self.choisir(i))
            return b

        def _vider(self):
            while self.liste.count():
                it = self.liste.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.deleteLater()
            self.lignes = []

        def _page_choix(self):
            px = self.px
            self.choix = None
            self.titre.setText(f"Partager « {self.nom} »")
            self._vider()
            section = None
            for i, (cle, libelle, sous, groupe) in enumerate(self.dest):
                if section != groupe:
                    section = groupe
                    t = QLabel("GROUPES" if groupe else "CONTACTS")
                    t.setStyleSheet(f"color:#8b949e;font-size:{px(10)};font-weight:700;"
                                    f"padding-top:{px(2)};")
                    self.liste.addWidget(t)
                b = self._bouton_dest(i, cle, libelle, sous, groupe)
                self.liste.addWidget(b)
                self.lignes.append(b)
            if not self.dest:
                t = QLabel("Aucun contact ni groupe. Ajoute un numéro dans l'app Contacts "
                           "pour pouvoir partager.")
                t.setWordWrap(True)
                t.setStyleSheet(f"color:#8b949e;font-size:{px(11)};")
                self.liste.addWidget(t)
            self.liste.addStretch(1)
            self.idx = min(self.idx, max(0, len(self.lignes) - 1))
            self.zone.show()
            for w in (self.texte, self.ecran, self.erreur, self.boutons):
                w.hide()
            self.peindre()
            self.placer()

        def choisir(self, i):
            if not 0 <= i < len(self.dest):
                return
            self.idx = i
            self.choix = self.dest[i]
            cle, libelle, _sous, groupe = self.choix
            px = self.px
            self.titre.setText(f"Envoyer à {libelle} ?")
            self.texte.setText(
                "Tu vas envoyer la position exacte de ce marqueur à tous les membres du groupe. "
                "Ils pourront la voir sur leur carte et s'y rendre." if groupe else
                "Tu vas envoyer la position exacte de ce marqueur. "
                "Il pourra la voir sur sa carte et s'y rendre.")
            rangs = [f"<tr><td style='color:#8b949e;padding-right:{px(10)};'>Nom</td>"
                     f"<td style='color:#e0a35a;'>{esc(self.nom)}</td></tr>"]
            for lib, val in self._lignes_verif:
                rangs.append(f"<tr><td style='color:#8b949e;padding-right:{px(10)};'>{esc(lib)}</td>"
                             f"<td>{esc(val)}</td></tr>")
            self.ecran.setText(f"<table cellspacing='0' cellpadding='1'>{''.join(rangs)}</table>")
            self.erreur.hide()
            self.zone.hide()
            self.texte.show()
            self.ecran.show()
            self.boutons.show()
            self.placer()

        def montrer_erreur(self, texte):
            self.erreur.setText(texte)
            self.erreur.setVisible(bool(texte))
            self.placer()

        def _envoyer(self):
            if self.choix is not None:
                self.envoyer.emit(self.choix[0], self.choix[1])

        def en_confirmation(self):
            return self.choix is not None

        def touche(self, direction):
            """D-pad : haut/bas dans la liste, Entree choisit ; confirmation :
            Entree envoie, gauche revient a la liste."""
            if self.choix is not None:
                if direction == "enter":
                    self._envoyer()
                elif direction == "left":
                    self._page_choix()
                return True
            if direction in ("up", "down") and self.lignes:
                self.idx = max(0, min(len(self.lignes) - 1, self.idx + (1 if direction == "down" else -1)))
                self.peindre()
                self.zone.ensureWidgetVisible(self.lignes[self.idx])
            elif direction == "enter" and self.lignes:
                self.choisir(self.idx)
            return True

        def peindre(self):
            for i, b in enumerate(self.lignes):
                coul = "#388bfd" if i == self.idx else "#21262d"
                st = b.styleSheet()
                debut = st.find("border:1px solid ")
                if debut >= 0:
                    b.setStyleSheet(st[:debut] + f"border:1px solid {coul};" + st[st.find(";", debut) + 1:])

        def placer(self):
            p = self.parentWidget()
            if p is None or not self.isVisible():
                return
            f = self.f
            if self.portrait:
                w = max(160, p.width() - 8)
            else:
                w = min(max(200, p.width() - 16), round(330 * f))
            self.layout().activate()
            if self.choix is None:
                # liste : hauteur selon le nombre de lignes, au plus 70 % de la carte
                sections = len({d[3] for d in self.dest}) or 1
                besoin = round((64 + 52 * max(1, len(self.dest)) + 24 * sections) * f)
                h = min(besoin, int(p.height() * 0.7))
            else:
                h = self.heightForWidth(w) if self.hasHeightForWidth() else self.sizeHint().height()
            h = max(min(h, p.height() - 8), min(self.minimumSizeHint().height(), p.height() - 8))
            if self.portrait:
                self.setGeometry(4, p.height() - h - 4, w, h)
            else:
                self.setGeometry(p.width() - w - 8, 8, w, h)

    return FenetreMarqueur, BoiteConfirmation, FenetrePartage


# ----------------------------------------------------------------------
#  GPS : bandeau pose en haut de la carte (etapes, boussole)
# ----------------------------------------------------------------------
def _classe_gps(cm):
    import html as _html
    import circusvoip_carte_gps as cg
    import circusvoip_carte_position as cp

    def esc(t):
        return _html.escape(str(t), quote=False)

    class Boussole(QWidget):
        """Kainan (06/12) : « fleche fixe vers le haut qui correspond a nous, et
        c'est le cercle exterieur avec le point orange qui tourne quand je
        bouge ». La fleche = ou le joueur regarde (CamDir) ou va (direction de
        deplacement) ; la cible est un point sur le cercle, a droite si elle
        est a droite. Sans regard connu : nord en haut (« N ») et la cible a
        son cap, sans fleche."""

        def __init__(self, f, parent=None):
            super().__init__(parent)
            self.f = f
            self.ecart = None                   # cap - regard (-180..180) ; > 0 : cible a droite
            self.cap = None                     # cap vers la cible (sans regard : nord en haut)
            self.couleur = QColor(COULEUR_JOUEUR)
            self.setFixedSize(round(74 * f), round(80 * f))

        def paintEvent(self, ev):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            s = min(self.width(), self.height() * 100 / 108)
            p.translate(self.width() / 2, self.height() - s / 2 - 1)
            p.scale(s / 100.0, s / 100.0)
            devant = self.ecart is not None and abs(self.ecart) <= cg.DEVANT_DEG
            vert = QColor("#3fb950")
            angle = self.ecart if self.ecart is not None else self.cap
            p.setPen(QPen(vert if devant else QColor("#30363d"), 2))
            p.setBrush(QColor("#010409"))
            p.drawEllipse(QPointF(0, 0), 44, 44)
            # cercle tournant : graduations et point de la cible
            p.save()
            if angle is not None:
                p.rotate(angle)
            p.setPen(QPen(QColor("#30363d"), 2, Qt.SolidLine, Qt.RoundCap))
            for k in range(1, 12):              # graduations tous les 30 degres
                p.save()
                p.rotate(k * 30)
                p.drawLine(QPointF(0, -44), QPointF(0, -38))
                p.restore()
            if angle is not None:
                p.setPen(QPen(QColor(0, 0, 0, 200), 2))
                p.setBrush(vert if devant else self.couleur)
                p.drawEllipse(QPointF(0, -44), 7, 7)
            p.restore()
            if self.ecart is None:
                police = QFont(self.font())
                police.setPixelSize(15 if self.cap is not None else 26)
                police.setBold(True)
                p.setFont(police)
                p.setPen(QColor("#8b949e" if self.cap is not None else "#6e7681"))
                if self.cap is not None:
                    p.drawText(QRectF(-20, -38, 40, 20), Qt.AlignCenter, "N")
                else:
                    p.drawText(QRectF(-30, -20, 60, 40), Qt.AlignCenter, "?")
                p.end()
                return
            fleche = QPainterPath()             # fixe vers le haut : nous
            fleche.moveTo(0, -32)
            fleche.lineTo(13, 14)
            fleche.lineTo(0, 6)
            fleche.lineTo(-13, 14)
            fleche.closeSubpath()
            p.setPen(QPen(QColor(0, 0, 0, 160), 1.5))
            p.setBrush(vert if devant else QColor("#e6edf3"))
            p.drawPath(fleche)
            p.end()

    class BandeauGPS(QFrame):
        arreter = Signal()

        def __init__(self, f, portrait, parent):
            super().__init__(parent)
            self.f, self.portrait = f, portrait
            self.etapes_ouvertes = False
            self.plie = False                       # 06/12 : bandeau replie sur une ligne
            self._etat = None
            # 09/12 (Kainan : « le texte [...] du suivi du guider est un peu
            # trop petit ») : textes agrandis sur le telephone.
            t = TEXTE_PORTRAIT if portrait else 1.0
            px = lambda v: f"{round(v * f * t)}px"  # noqa: E731
            self.px = px
            self.setObjectName("gps")
            self._style(COULEUR_JOUEUR)
            v = QVBoxLayout(self)
            v.setContentsMargins(round(9 * f), round(7 * f), round(9 * f), round(7 * f))
            v.setSpacing(round(4 * f))
            h = QHBoxLayout()
            h.setSpacing(round(6 * f))
            tv = QVBoxLayout()
            tv.setSpacing(0)
            self.titre = QLabel("")
            self.titre.setTextFormat(Qt.RichText)
            self.lieu = QLabel("")
            self.lieu.setStyleSheet(f"color:#8b949e;font-size:{px(10)};")
            self.lieu.setWordWrap(True)
            tv.addWidget(self.titre)
            tv.addWidget(self.lieu)
            h.addLayout(tv, 1)
            self.terminer = QPushButton("Terminer")
            self.terminer.setFocusPolicy(Qt.NoFocus)
            self.terminer.setCursor(Qt.PointingHandCursor)
            self.terminer.setStyleSheet(
                f"QPushButton{{color:#fff;background:#238636;border:1px solid #2ea043;"
                f"border-radius:{px(6)};padding:{px(5)} {px(9)};font-size:{px(11)};font-weight:700;}}")
            self.terminer.clicked.connect(self.arreter)
            h.addWidget(self.terminer, 0, Qt.AlignTop)
            # Kainan (06/12) : « mettre une petite fleche vers le haut pour
            # plier cette fenetre gps ».
            plier = QPushButton("▴")
            plier.setToolTip("Replier le guidage")
            plier.setFocusPolicy(Qt.NoFocus)
            plier.setCursor(Qt.PointingHandCursor)
            plier.setFixedSize(round(28 * f), round(28 * f))
            plier.setStyleSheet(cm.BOUTON % "#58a6ff")
            plier.clicked.connect(self._basculer_plie)
            self.plier = plier
            h.addWidget(plier, 0, Qt.AlignTop)
            fermer = QPushButton("✕")
            fermer.setToolTip("Arrêter le guidage")
            fermer.setFocusPolicy(Qt.NoFocus)
            fermer.setCursor(Qt.PointingHandCursor)
            fermer.setFixedSize(round(28 * f), round(28 * f))
            fermer.setStyleSheet(cm.BOUTON % "#58a6ff")
            fermer.clicked.connect(self.arreter)
            self.fermer = fermer
            h.addWidget(fermer, 0, Qt.AlignTop)
            v.addLayout(h)
            self.zone_mesure = QWidget()
            self.zone_mesure.setObjectName("zm")
            self.zone_mesure.setStyleSheet("#zm{background:transparent;}")
            hm = QHBoxLayout(self.zone_mesure)
            hm.setContentsMargins(0, 0, 0, 0)
            hm.setSpacing(round(10 * f))
            self.boussole = Boussole(f)
            hm.addWidget(self.boussole)
            mv = QVBoxLayout()
            mv.setSpacing(0)
            self.consigne = QLabel("")
            self.consigne.setStyleSheet(f"color:{COULEUR_JOUEUR};font-size:{px(13)};font-weight:800;")
            self.distance = QLabel("")
            self.distance.setStyleSheet(f"color:#ffffff;font-size:{px(22)};font-weight:800;")
            self.detail = QLabel("")
            self.detail.setWordWrap(True)
            self.detail.setStyleSheet(f"color:#c9d1d9;font-size:{px(10.5)};")
            for w in (self.consigne, self.distance, self.detail):
                mv.addWidget(w)
            hm.addLayout(mv, 1)
            v.addWidget(self.zone_mesure)
            self.liste = QLabel("")
            self.liste.setTextFormat(Qt.RichText)
            self.liste.setWordWrap(True)
            v.addWidget(self.liste)
            self.pied = QLabel("")
            self.pied.setTextFormat(Qt.RichText)
            self.pied.setWordWrap(True)
            self.pied.setStyleSheet(f"color:#8b949e;font-size:{px(10)};")
            self.pied.linkActivated.connect(self._basculer_etapes)
            v.addWidget(self.pied)
            self.hide()

        def _style(self, bord):
            px = self.px
            self.setStyleSheet(f"#gps{{background:rgba(13,17,23,246);border:1px solid {bord};"
                               f"border-radius:{px(8)};}}"
                               f"QLabel{{background:transparent;color:#c9d1d9;font-size:{px(11)};}}")

        def _basculer_plie(self, *_):
            self.plie = not self.plie
            self.plier.setText("▾" if self.plie else "▴")
            self.plier.setToolTip("Déplier le guidage" if self.plie else "Replier le guidage")
            if self._etat is not None:
                self.montrer(*self._etat)

        def _resume(self, etat):
            """Bandeau replie : l'etape en cours et la distance, sur une ligne."""
            m = etat["mesure"]
            if etat["mode"] == "arrive":
                return "✓ Arrivé" + (f" · à {cp.distance_texte(m['distance'])}" if m else "")
            e = etat["etapes"][0] if etat["etapes"] else None
            if etat["mode"] == "boussole" and m is not None and m.get("cap") is not None:
                regard = etat.get("regard")
                t = (cg.consigne(m["cap"], regard) if regard is not None
                     else f"Cap {m['cap']:.0f}° ({cg.cardinal(m['cap'])})")
            else:
                t = ("➤ " + e["texte"]) if e is not None else ""
            if m is not None and etat["mode"] in ("boussole", "vol", "pose"):
                t += f" · {cp.distance_texte(m['distance'])}"
            elif e is not None and e.get("sous"):
                t += f" · {e['sous'].split(' · ')[0]}"
            return t

        def _basculer_etapes(self, *_):
            self.etapes_ouvertes = not self.etapes_ouvertes
            if self._etat is not None:
                self.montrer(*self._etat)

        def montrer(self, etat, cible, couleur, age=None):
            self._etat = (etat, cible, couleur, age)
            px = self.px
            mode = etat["mode"]
            m = etat["mesure"]
            arrive = mode == "arrive"
            self._style("#3fb950" if arrive else COULEUR_JOUEUR)
            self.titre.setText(f"<span style='color:{couleur};font-weight:700;font-size:{px(12)};'>"
                               f"{'◆ ' if cible.get('categorie') == 'perso' else '● '}{esc(cible['nom'])}</span>")
            if cible["genre"] == "corps":           # 10/12 : vers un astre
                self.lieu.setText(f"Astre · {esc(cible['systeme'])}")
            elif cible["genre"] == "astre":
                self.lieu.setText(f"{esc(cg.nom_astre(cible['astre']))} · {esc(cible['systeme'])}")
            else:
                self.lieu.setText(f"Espace · {esc(cible['systeme'])}")
            self.terminer.setVisible(arrive)
            self.fermer.setVisible(not arrive)
            if self.plie:
                self.lieu.setText(f"<span style='color:{'#3fb950' if arrive else COULEUR_JOUEUR};"
                                  f"font-weight:700;font-size:{px(11)};'>{esc(self._resume(etat))}</span>")
                for w in (self.zone_mesure, self.liste, self.pied):
                    w.setVisible(False)
                self.placer()
                return
            boussole = mode in ("boussole", "vol", "pose", "arrive") and m is not None
            self.zone_mesure.setVisible(boussole)
            if boussole:
                self.boussole.ecart = None
                self.boussole.cap = m.get("cap") if m is not None else None
                self.boussole.couleur = QColor(couleur)
                # 06/12 : le cadran seulement pour une cible sans balise quantique
                self.boussole.setVisible(mode == "boussole" and m.get("cap") is not None and not arrive)
                if arrive:
                    self.consigne.setText("✓ Arrivé")
                    self.consigne.setStyleSheet(f"color:#3fb950;font-size:{px(15)};font-weight:800;")
                    self.distance.setText("" if cible["genre"] == "corps"
                                          else f"à {cp.distance_texte(m['distance'])}")
                    self.detail.setText("")
                elif m.get("cap") is not None and mode in ("pose", "vol"):
                    # Balise quantique atteinte : distance et denivele, sans cadran.
                    self.consigne.setStyleSheet(f"color:{COULEUR_JOUEUR};font-size:{px(13)};font-weight:800;")
                    self.consigne.setText(f"Pose-toi à {esc(cible['nom'])}" if mode == "pose"
                                          else f"Rejoins {esc(cible['nom'])}")
                    self.distance.setText(cp.distance_texte(m["distance"]))
                    dz = m["denivele"]
                    t = ("cible " + cp.distance_texte(abs(dz)) + (" plus bas" if dz < 0 else " plus haut")
                         if abs(dz) >= 10 else "même altitude")
                    self.detail.setText(t + self._vitesse(etat))
                elif m.get("cap") is not None:
                    regard = etat.get("regard")
                    if regard is not None:
                        self.boussole.ecart = cg.ecart(m["cap"], regard)
                    devant = regard is not None and abs(cg.ecart(m["cap"], regard)) <= cg.DEVANT_DEG
                    self.consigne.setStyleSheet(f"color:{'#3fb950' if devant else COULEUR_JOUEUR};"
                                                f"font-size:{px(13)};font-weight:800;")
                    # 06/12 (Kainan : « pourquoi je dois avancer ») : sans regard,
                    # le cap a suivre avec la boussole du casque.
                    self.consigne.setText(cg.consigne(m["cap"], regard) if regard is not None
                                          else f"Cap {m['cap']:.0f}° ({cg.cardinal(m['cap'])})")
                    self.distance.setText(cp.distance_texte(m["distance"]))
                    dz = m["denivele"]
                    t = ("cible " + cp.distance_texte(abs(dz)) + (" plus bas" if dz < 0 else " plus haut")
                         if abs(dz) >= 10 else "même altitude")
                    t = (f"cap {m['cap']:.0f}° ({cg.cardinal(m['cap'])}) · " if regard is not None
                         else "à la boussole du casque · ") + t
                    self.detail.setText(t + self._vitesse(etat))
                else:
                    self.consigne.setStyleSheet(f"color:{COULEUR_JOUEUR};font-size:{px(13)};font-weight:800;")
                    self.consigne.setText("Approche" if mode == "boussole" else "Vol vers la cible")
                    self.distance.setText(cp.distance_texte(m["distance"]))
                    self.detail.setText(("jusqu'à la zone de " + esc(cg.nom_astre(cible["astre"]))
                                         if cible["genre"] in ("astre", "corps") else "en ligne droite")
                                        + self._vitesse(etat))
            montrer_liste = not boussole or self.etapes_ouvertes
            self.liste.setVisible(montrer_liste and not arrive)
            if montrer_liste and not arrive:
                self.liste.setText(self._liste(etat))
            pied = []
            if boussole and not arrive:
                faites = sum(1 for c, _t in etat["faites"] if c != "depart")
                tot = faites + sum(1 for e in etat["etapes"] if e["genre"] != "attente")
                fl = "▴" if self.etapes_ouvertes else "▾"
                pied.append(f"Étape {faites + 1} sur {tot}"
                            f" · <a href='etapes' style='color:#58a6ff;'>étapes {fl}</a>")
            if age is not None and age > 3:
                pied.append(f"<span style='color:{'#d29922' if age > 15 else '#8b949e'};'>"
                            f"lecture il y a {cp.age_texte(age)}</span>")
            if boussole and mode == "boussole" and m.get("cap") is not None and not arrive:
                source = etat.get("regard_source")
                if source == "camdir":
                    pied.append("flèche = ton regard")
                elif source == "marche":
                    pied.append("flèche = ta direction de déplacement")
                elif etat.get("regard_info") == cg.ROTATION_TEXTE:
                    pied.append(cg.ROTATION_TEXTE)  # 09/12 : rotation de l'astre pas encore mesuree
            self.pied.setText(" · ".join(pied))
            self.pied.setVisible(bool(pied))
            self.boussole.update()
            self.placer()

        @staticmethod
        def _vitesse(etat):
            v, eta = etat.get("vitesse"), etat.get("eta")
            if v is None or eta is None:
                return ""
            vt = f"{v:.0f} m/s" if v < 1000 else f"{cp.distance_texte(v)}/s"
            return f" · {vt} · arrivée ≈ {cg.duree_texte(eta)}"

        def _liste(self, etat):
            px = self.px
            rangs = []
            num = 0
            for cle, texte in etat["faites"]:
                if cle != "depart":
                    num += 1
                    texte = f"{num}. {texte}"
                rangs.append(f"<tr><td style='color:#6e7681;padding-right:{px(5)};'>✓</td>"
                             f"<td style='color:#6e7681;text-decoration:line-through;'>{esc(texte)}</td></tr>")
            for i, e in enumerate(etat["etapes"]):
                en_cours = i == 0
                if e["genre"] != "attente":
                    num += 1
                    t = f"{num}. {e['texte']}"
                else:
                    t = e["texte"]
                coul = "#ffffff" if en_cours else "#c9d1d9"
                poids = "700" if en_cours else "400"
                sous = (f"<br><span style='color:#8b949e;font-size:{px(10)};font-weight:400;'>{esc(e['sous'])}</span>"
                        if e["sous"] else "")
                rangs.append(f"<tr><td style='color:{COULEUR_JOUEUR if en_cours else '#8b949e'};"
                             f"padding-right:{px(5)};'>{'➤' if en_cours else '○'}</td>"
                             f"<td style='color:{coul};font-weight:{poids};'>{esc(t)}{sous}</td></tr>")
            return f"<table cellspacing='0' cellpadding='1'>{''.join(rangs)}</table>"

        def placer(self):
            p = self.parentWidget()
            if p is None or not self.isVisible():
                return
            if self.portrait:
                w = max(160, p.width() - 8)
            else:
                w = min(max(220, p.width() - 16), round(360 * self.f))
            self.layout().activate()
            h = self.heightForWidth(w) if self.hasHeightForWidth() else self.sizeHint().height()
            h = min(max(h, self.minimumSizeHint().height()), p.height() - 8)
            if self.portrait:
                self.setGeometry(4, 4, w, h)
            else:
                # Tablette : en haut a gauche, apres l'onglet de la recherche.
                self.setGeometry(round(34 * self.f), 8, w, h)

    return BandeauGPS


# ----------------------------------------------------------------------
#  Une vue de la carte (barre dans l'app + fenetre OpenGL)
# ----------------------------------------------------------------------
class _VueCarte(QObject):
    """Construite pour un mode (telephone ou tablette) et un facteur ;
    reprend le cablage de la classe Tablette du prototype."""

    def __init__(self, app, cm, tablette, facteur, etat):
        super().__init__(app)
        self.app, self.cm = app, cm
        self.portrait = tablette is None
        self.f = facteur
        self._dans_champ = False
        self._ferme_a = 0.0
        self._plat_a_reprendre = None
        self.menu_filtres = None
        ov = app.overlay
        joueur = _mixin_joueur(cm)
        if self.portrait:
            CarteP, EcranC, MenuF, RechercheC = _classes_portrait(cm)
            CarteC = type("CarteJoueurPortrait", (joueur, CarteP), {})
        else:
            EcranC, RechercheC = cm.Ecran, cm.Recherche
            CarteC = type("CarteJoueur", (joueur, cm.Carte), {})
        self.ecran = EcranC(app)
        if not self.portrait:
            b = QPushButton("◎ Ma position")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setStyleSheet(cm.BOUTON % COULEUR_JOUEUR)
            barre = self.ecran.recentrer.parentWidget().layout()
            barre.insertWidget(barre.indexOf(self.ecran.recentrer), b)
            self.ecran.ma_position = b
            n = QPushButton("＋ Marqueur")
            n.setFocusPolicy(Qt.NoFocus)
            n.setToolTip("Nouveau marqueur à ma position")
            n.setStyleSheet(cm.BOUTON % "#ff6fd8")
            barre.insertWidget(barre.indexOf(self.ecran.recentrer), n)
            self.ecran.nouveau = n
        # Sans parent Qt : une fenetre OpenGL enfant du telephone oblige Qt a
        # detruire et recreer celui-ci au premier lancement (il disparait un
        # instant). Le lien « au-dessus du telephone » est pose par _rattacher.
        self.fen = cm.FenetreCarte(None)
        self.fen.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.fen.setStyleSheet(f"background:{FOND};")
        self.carte = CarteC(facteur)
        self.carte.setFocusPolicy(Qt.NoFocus)       # les fleches passent par le D-pad
        self.fen.layout().setContentsMargins(0, 0, 0, 0)
        self.fen.layout().addWidget(self.carte)
        self.menu_marqueurs = cm.MenuMarqueurs(facteur, self.fen)
        FenM, BoiteC, FenP = _classes_marqueur(cm)
        self.form = FenM(facteur, self.portrait, self.fen)
        self.confirm = BoiteC(facteur, self.fen)
        self.partage = FenP(facteur, self.portrait, self.fen)
        self.bandeau = _classe_gps(cm)(facteur, self.portrait, self.fen)
        self._reprendre(etat)

        c, e = self.carte, self.ecran
        c.vue_changee.connect(self._vue_changee)
        for fam, b in e.familles.items():
            b.toggled.connect(lambda on, fam=fam: self._filtre_famille(fam, on))
        for b in e.filtres.values():
            b.toggled.connect(self._filtres)
        e.recentrer.clicked.connect(app._arreter_suivi)      # 07/12 : avant le recadrage
        e.recentrer.clicked.connect(c.recentrer)
        e.retour.clicked.connect(c.remonter)
        e.plat.clicked.connect(c.basculer_plat)
        c.plat_change.connect(self._plat_change)
        self.recherche = RechercheC(self.fen, c, facteur)
        self.recherche.panneau.fermer.connect(self._note_fermeture)
        self.menu_marqueurs.change.connect(self._filtres_marqueurs)
        if self.portrait:
            self.menu_filtres = MenuF(e, self.menu_marqueurs, self.fen)
            e.bouton_filtres.clicked.connect(self._basculer_filtres)
        else:
            e.marqueur.clicked.connect(self._ouvrir_marqueurs)
            e.marqueur.setChecked(bool(self.menu_marqueurs.types()))
        c.marqueurs_change.connect(self._marqueurs_change)
        e.ma_position.clicked.connect(app._bouton_position)
        e.nouveau.clicked.connect(app._bouton_nouveau)
        c.fiche_en_haut = self.portrait
        c.actions_marqueur = app._action_marqueur
        self.form.enregistrer.connect(app._enregistrer_marqueur)
        self.form.annuler.connect(app._fermer_formulaire)
        self.form.relire.connect(app._relire_position)
        self.form.systeme.connect(app._systeme_formulaire)
        self.form.champ.installEventFilter(self)
        self.confirm.confirmer.connect(app._supprimer_confirme)
        self.partage.envoyer.connect(app._envoyer_partage)
        self.partage.annuler.connect(self.partage.hide)
        c.nom_contact = app._nom_contact
        self.bandeau.arreter.connect(app._arreter_gps)
        self.confirm.annuler.connect(self.confirm.hide)
        self.fen.installEventFilter(self)
        self.ecran.installEventFilter(self)
        c.systeme_change.connect(app._systeme_touche)
        c.vue_changee.connect(app._vue_changee_joueur)
        c.installEventFilter(self)
        self.fen.recherche = self.recherche
        # Saisie dans la recherche : le D-pad doit alors etre laisse au champ.
        # Le panneau ouvre la fenetre au premier plan, comme les autres apps.
        self.recherche.panneau.champ.installEventFilter(self)
        self.recherche.onglet.clique.disconnect()
        self.recherche.onglet.clique.connect(self._basculer_recherche)
        QApplication.instance().focusChanged.connect(self._focus)
        self._habiller(c.vue)

    # -------------------------------------------------- etat
    def _reprendre(self, etat):
        if not etat:
            return
        c, e = self.carte, self.ecran
        c.filtres = set(etat["filtres"])
        c.filtres_marqueurs = set(etat["filtres_marqueurs"])
        c.familles_masquees = set(etat["familles_masquees"])
        c.marqueurs = etat["marqueurs"]
        for cle, b in e.filtres.items():
            b.setChecked(cle in c.filtres)
        for fam, b in e.familles.items():
            b.setChecked(fam not in c.familles_masquees)
        for k, b in self.menu_marqueurs.boutons.items():
            b.blockSignals(True)
            b.setChecked(k in c.filtres_marqueurs)
            b.blockSignals(False)
            self.menu_marqueurs._style(k)
        vue = etat["vue"]
        if vue != c.vue:
            c.aller(vue, anime=False)
        c.yaw, c.pitch, c.zoom = etat["camera"]
        c.cible, c.base = c.cadrage(vue)[:2]
        c.cameras = dict(etat["cameras"])
        self._plat_a_reprendre = etat["plat"]

    def etat(self):
        c = self.carte
        if c._anim is not None:                     # vol en cours : son arrivee
            arrivee, zoom = c._anim[2], c._anim[3]
            camera = (arrivee[2], arrivee[3], zoom)
        else:
            camera = (c.yaw, c.pitch, c.zoom)
        plat = (c.plat_lon, c.plat_lat, c.plat_cran) if c.plat else self._plat_a_reprendre
        return {"vue": c.vue, "camera": camera, "cameras": dict(c.cameras),
                "filtres": set(c.filtres), "filtres_marqueurs": set(c.filtres_marqueurs),
                "familles_masquees": set(c.familles_masquees), "marqueurs": c.marqueurs,
                "plat": plat}

    # -------------------------------------------------- cablage
    def _habiller(self, vue):
        self.ecran.montrer_vue(vue)
        if not self.portrait:
            QTimer.singleShot(0, self, self._ajuster_barre)
        presentes = self.carte.familles_de_la_vue(vue)
        for fam, b in self.ecran.familles.items():
            b.setVisible(fam in presentes)
        if self.menu_filtres is not None:
            self.menu_filtres.montrer_vue(vue)
            if self.menu_filtres.isVisible():
                self.menu_filtres.placer()
        elif vue[0] != "astre":
            self.menu_marqueurs.hide()

    def _ajuster_barre(self):
        """Tablette : « ＋ Marqueur » devient « ＋ » quand le fil (Stanton ›
        Hurston) ne tient plus dans la barre."""
        t, n = self.ecran.titre, self.ecran.nouveau
        if not self.ecran.isVisible():
            return
        n.setText("＋ Marqueur")
        self.ecran.layout().activate()
        t.parentWidget().layout().activate()
        if t.width() < t.sizeHint().width():
            n.setText("＋")

    def _vue_changee(self, vue):
        self._habiller(vue)
        if self.fen.isVisible():
            self.recherche.montrer(vue)
            self._menus_devant()

    def _plat_change(self, on):
        if self.portrait:
            self.ecran.texte_plat(on)
        else:
            self.ecran.plat.setText("Carte 3D" if on else "Carte 2D")
        self.ecran.filtres["orbite"].setEnabled(not on)

    def _filtres(self, *_):
        self.carte.changer_filtres(k for k, b in self.ecran.filtres.items() if b.isChecked())
        self.recherche.montrer()
        self._menus_devant()

    def _filtre_famille(self, fam, on):
        self.carte.changer_famille(fam, on)
        self.recherche.montrer()
        self._menus_devant()

    def _filtres_marqueurs(self, types):
        self.carte.changer_filtres_marqueurs(types)
        if not self.portrait:
            self.ecran.marqueur.setChecked(bool(types))

    def _marqueurs_change(self):
        self.recherche.montrer()
        self._menus_devant()

    def _menus_devant(self):
        for m in (self.bandeau, self.menu_filtres, None if self.portrait else self.menu_marqueurs,
                  self.form, self.confirm):
            if m is not None and m.isVisible():
                m.raise_()

    def _basculer_filtres(self):
        m = self.menu_filtres
        if m.isVisible():
            self.fermer_menus()
        else:
            self.recherche.fermer()
            m.show()
            m.placer()
            m.raise_()
            self.ecran.bouton_filtres.setChecked(True)

    def _ouvrir_marqueurs(self):
        """Tablette : la liste des marqueurs sous son bouton, sur la carte."""
        m = self.menu_marqueurs
        b = self.ecran.marqueur
        b.setChecked(bool(m.types()))
        if m.isVisible():
            m.hide()
            return
        local = self.fen.mapFromGlobal(self.app.vers_ecran(b, QPoint(0, 0)))
        m.adjustSize()
        m.move(max(0, min(local.x(), self.fen.width() - m.width())), 4)
        m.show()
        m.raise_()

    def fermer_menus(self):
        ferme = False
        if self.menu_filtres is not None:
            ferme = self.menu_filtres.isVisible()
            self.menu_filtres.hide()
            self.ecran.bouton_filtres.setChecked(False)
        elif self.menu_marqueurs.isVisible():
            self.menu_marqueurs.hide()
            ferme = True
        return ferme

    # -------------------------------------------------- recherche et saisie
    def _basculer_recherche(self):
        if self.recherche.ouvert:
            self.recherche.fermer()
            return
        self.fermer_menus()
        premier_plan = getattr(self.app.overlay, "_win32_force_foreground", None)
        if callable(premier_plan):
            try:
                premier_plan()
            except Exception:
                pass
        self.recherche.ouvrir()

    def _note_fermeture(self):
        self._ferme_a = time.monotonic()

    def _focus(self, _ancien, nouveau):
        p = self.recherche.panneau
        self._dans_champ = nouveau is not None and (nouveau is p.champ or nouveau is p.arbre
                                                    or nouveau is self.form.champ)

    def dans_champ(self):
        return self._dans_champ

    def champ_vide(self):
        p = self.recherche.panneau
        if QApplication.focusWidget() is p.champ:
            return not p.champ.text().strip()
        if QApplication.focusWidget() is self.form.champ:
            return not self.form.champ.text()
        return True

    def entrer_champ_marqueur(self):
        """Donne le clavier au nom du marqueur (comme la recherche)."""
        premier_plan = getattr(self.app.overlay, "_win32_force_foreground", None)
        if callable(premier_plan):
            try:
                premier_plan()
            except Exception:
                pass
        self.fen.activateWindow()
        self.form.champ.setFocus(Qt.OtherFocusReason)
        self.form.champ.end(False)

    def sortir_champ(self):
        if QApplication.focusWidget() is self.form.champ:
            self.form.champ.clearFocus()
            self._dans_champ = False

    def eventFilter(self, obj, ev):
        t = ev.type()
        if obj is self.ecran and t == QEvent.Resize and not self.portrait:
            QTimer.singleShot(0, self, self._ajuster_barre)
            return False
        if obj is self.fen:
            if t == QEvent.Resize:
                self.form.placer()
                self.confirm.placer()
                self.bandeau.placer()
            return False
        if obj is self.form.champ:
            if t == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
                self._note_fermeture()
                self.app._fermer_formulaire()       # Echap : la fenetre se ferme
                return True
            return False
        if obj is self.carte:
            if t == QEvent.MouseButtonPress:
                self.fermer_menus()                 # un clic sur la carte replie les listes
            elif t == QEvent.Wheel or (t == QEvent.MouseMove and ev.buttons() & Qt.LeftButton):
                # la carte bougee a la main : plus de suivi. 07/12 : sauf
                # dans l'espace, ou molette et rotation se font autour du joueur.
                if self.carte.focus_km is None:
                    self.app._arreter_suivi()
            elif t in (QEvent.KeyPress, QEvent.ShortcutOverride):
                ev.accept()                         # touches : par le D-pad seul, sinon doublees
                return True
        return False

    # -------------------------------------------------- clavier
    def touche(self, direction):
        cle = {"left": Qt.Key_Left, "right": Qt.Key_Right, "up": Qt.Key_Up,
               "down": Qt.Key_Down, "enter": Qt.Key_Return}.get(direction)
        if cle is None:
            return False
        if self.confirm.isVisible():
            return True                             # souris seulement
        if self.partage.isVisible():
            return self.partage.touche(direction)
        if self.form.isVisible():
            # Fenetre du marqueur : Entree = taper le nom, gauche/droite = type.
            if direction == "enter":
                self.entrer_champ_marqueur()
            elif direction in ("left", "right"):
                self.form.changer_type(-1 if direction == "left" else 1)
            return True
        c = self.carte
        if direction == "enter" and c.choisi is None:
            c._suivant(1)                           # d'abord choisir
        else:
            c.keyPressEvent(QKeyEvent(QEvent.KeyPress, cle, Qt.NoModifier))
        return True

    def retour(self):
        if time.monotonic() - self._ferme_a < 0.35:
            return True                             # Echap deja traite par le champ
        if self.confirm.isVisible():
            self.confirm.hide()
            return True
        if self.partage.isVisible():
            if self.partage.en_confirmation():
                self.partage._page_choix()          # confirmation -> liste
            else:
                self.partage.hide()
            return True
        if self.form.isVisible():
            if QApplication.focusWidget() is self.form.champ:
                self.sortir_champ()                 # champ vide : on en sort d'abord
            else:
                self.app._fermer_formulaire()
            return True
        if self.recherche.ouvert:
            self.recherche.fermer()
            self._note_fermeture()
            return True
        if self.fermer_menus():
            return True
        c = self.carte
        if c.joueur_fiche:
            c.joueur_fiche = False
            c.update()
            return True
        if c.choisi is not None:
            c.choisi = None
            c.update()
            return True
        if c.vue[0] != "systeme":
            c.remonter()
            return True
        return False

    # -------------------------------------------------- fenetre
    def montrer(self, rect, rayon):
        neuf = not self.fen.isVisible()
        if self.fen.geometry() != rect or neuf:
            self.fen.setGeometry(rect)
            self._arrondir(rayon)
        if neuf:
            self._rattacher()
            self.fen.show()
            self.fen.raise_()
            if self._plat_a_reprendre is not None and self.carte.vue[0] == "astre":
                c = self.carte
                c.plat_lon, c.plat_lat, c.plat_cran = self._plat_a_reprendre
                c.plat = True
                c._borner_plat()
                c.plat_change.emit(True)
            self._plat_a_reprendre = None
            self.recherche.montrer(self.carte.vue)
            self._menus_devant()
            self.carte.update()

    def _rattacher(self):
        """La carte appartient au telephone pour Windows (elle reste au-dessus
        de lui, meme apres un clic sur la barre), pas pour Qt."""
        proprietaire = self.app.overlay.windowHandle()
        if proprietaire is not None:
            self.fen.winId()                        # cree la fenetre native
            self.fen.windowHandle().setTransientParent(proprietaire)

    def _arrondir(self, r):
        """Coins du bas arrondis comme l'ecran du telephone."""
        w, h = self.fen.width(), self.fen.height()
        if r <= 0 or w <= 2 * r or h <= 2 * r:
            self.fen.clearMask()
            return
        forme = QPainterPath()
        forme.setFillRule(Qt.WindingFill)
        forme.addRoundedRect(QRectF(0, 0, w, h), r, r)
        forme.addRect(QRectF(0, 0, w, h - r))
        self.fen.setMask(QRegion(forme.simplified().toFillPolygon().toPolygon()))

    def cacher(self):
        if self.fen.isVisible():
            if self.recherche.ouvert:
                self.recherche.fermer()
            self.fermer_menus()
            self.fen.hide()
        self._dans_champ = False

    def detruire(self):
        self.cacher()
        try:
            QApplication.instance().focusChanged.disconnect(self._focus)
        except (RuntimeError, TypeError):
            pass
        for arret in (self.carte._prochain, self.carte._arret, self.carte._minuterie_anim):
            arret.stop()
        try:
            self.carte.chargeur.arreter()
            self.carte._liberer()                   # rend la memoire graphique
        except Exception as e:
            self.app.services.log(f"[STAR MAP] liberation : {e}")
        self.fen.recherche = None
        self.fen.hide()
        self.fen.deleteLater()
        self.ecran.hide()
        self.app.layout().removeWidget(self.ecran)
        self.ecran.deleteLater()
        self.deleteLater()


# ----------------------------------------------------------------------
#  L'app
# ----------------------------------------------------------------------
class _Messager(QObject):
    """Rapporte au fil de l'interface la chaine lue dans un fil a part."""
    chaine_lue = Signal(object, float)


def _core():
    try:
        import circusvoip_core as core
        return core
    except Exception:
        return None


class StarMapApp(PhoneApp):
    APP_ID = "starmap"
    APP_NAME = "Star Map"
    APP_ICON = _IconeCarte()
    TABLETTE = True

    def __init__(self, screen_w, screen_h, screen_radius, services, parent=None):
        super().__init__(screen_w, screen_h, screen_radius, services, parent)
        self.overlay = parent
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("StarMap")
        self.setStyleSheet(f"#StarMap{{background:{FOND};border-radius:{int(screen_radius)}px;}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._erreur = QLabel("")
        self._erreur.setWordWrap(True)
        self._erreur.setAlignment(Qt.AlignCenter)
        self._erreur.setStyleSheet("color:#c9d1d9;background:transparent;padding:14px;")
        self._erreur.hide()
        lay.addWidget(self._erreur)
        self._vue = None
        self._cle = None
        self._etat = None
        self._echec = False
        self._active = False
        self._suivi = QTimer(self)
        self._suivi.setInterval(SUIVI_MS)
        self._suivi.timeout.connect(self._synchroniser)
        self._liberation = QTimer(self)
        self._liberation.setSingleShot(True)
        self._liberation.setInterval(LIBERATION_MS)
        self._liberation.timeout.connect(self._liberer)
        self._bientot = QTimer(self)
        self._bientot.setSingleShot(True)
        self._bientot.setInterval(0)
        self._bientot.timeout.connect(self._synchroniser)
        if self.overlay is not None:
            self.overlay.installEventFilter(self)
            pile = getattr(self.overlay, "_stack", None)
            if pile is not None:
                pile.currentChanged.connect(self._page_changee)
        # A la fermeture du client : textures rendues, decodage arrete.
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        # Position du joueur : gardee par l'app (survit a la carte detruite).
        try:
            import circusvoip_carte_position as cp
            self._pos = cp.SuiviPosition()
        except Exception as e:
            self._pos = None
            self.services.log(f"[STAR MAP] position indisponible : {type(e).__name__}: {e}")
        self._suivre = False
        self._ouverture = None              # heure d'ouverture (aller sur le joueur)
        self._centrage = False              # vue changee par le suivi, pas par le joueur
        self._ligne_ts = None
        self._ligne_cle = None
        self._ligne_astre = -1e9            # derniere ligne 1 d'astre (monotonic)
        self._derniere_chaine = -1e9
        self._lecture = False
        self._vieux = None
        self._messager = _Messager(self)
        self._messager.chaine_lue.connect(self._chaine_lue)
        self._tic = QTimer(self)
        self._tic.setInterval(POSITION_MS)
        self._tic.timeout.connect(self._tic_position)
        # Marqueurs perso (fichier local, cf. circusvoip_carte_marqueurs).
        try:
            import circusvoip_carte_marqueurs as cmq
            self._marqueurs = cmq.Marqueurs(journal=self.services.log)
        except Exception as e:
            self._marqueurs = None
            self.services.log(f"[STAR MAP] marqueurs indisponibles : {type(e).__name__}: {e}")
        # Jour et nuit : rotation des astres mesuree sur le HUD (fichier local).
        try:
            import circusvoip_carte_rotation as crot
            self._rot = crot.Rotations(journal=self.services.log)
            self._crot = crot
        except Exception as e:
            self._rot = self._crot = None
            self.services.log(f"[STAR MAP] jour et nuit indisponibles : {type(e).__name__}: {e}")
        self._jour_nuit_dessin = 0.0
        self._releve = None                 # position figee de la fenetre du marqueur
        self._releve_attendu = False        # une lecture demandee doit la remplacer
        self._edition = None                # id du marqueur renomme (sinon : creation)
        self._provisoire = None             # 06/12 : marqueur recu montre sans etre ajoute
        self._apres_construction = None     # (id a montrer, guider) en attendant la carte
        self._gps = None                    # guidage en cours (circusvoip_carte_gps.Guidage)
        self._camdir = None                 # circusvoip_carte_gps.LecteurCamDir (boussole)
        self._tic_regard = QTimer(self)
        self._tic_regard.setInterval(REGARD_MS)
        self._tic_regard.timeout.connect(self._tic_rapide)
        self._chaine_cle = None             # derniere chaine rapide appliquee
        self._fin_message = QTimer(self)
        self._fin_message.setSingleShot(True)
        self._fin_message.setInterval(MESSAGE_MS)
        self._fin_message.timeout.connect(self._effacer_message)

    def peut_etre_reconstruite(self):
        return False                                # la carte est toujours sombre

    # -------------------------------------------------- cycle de vie
    def on_show(self):
        self._active = True
        self._echec = False
        self._ouverture = time.monotonic()
        self._bientot.start()

    def on_hide(self):
        self._cacher()

    def shutdown(self):
        self._suivi.stop()
        self._tic.stop()
        self._arreter_camdir()
        self._sauver_rotations()
        self._liberer()

    def _page_changee(self, _i):
        # Apres Tablette.ajuster, qui pose la largeur de la page.
        if self.overlay._stack.currentWidget() is self:
            self._bientot.start()
        elif self._vue is not None or self._suivi.isActive():
            self._cacher()

    def eventFilter(self, obj, ev):
        if obj is self.overlay:
            t = ev.type()
            if t == QEvent.Hide:
                self._cacher()
            elif t in (QEvent.Show, QEvent.Move, QEvent.Resize, QEvent.WindowActivate):
                if t == QEvent.Show:
                    self._ouverture = time.monotonic()  # telephone rouvert : aller sur le joueur
                if self._doit_montrer():
                    if t == QEvent.Move and self._vue is not None and self._vue.fen.isVisible():
                        self._synchroniser()        # la carte suit le glissement
                    else:
                        self._bientot.start()
        return False

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._bientot.start()

    # -------------------------------------------------- affichage
    def _doit_montrer(self):
        ov = self.overlay
        if ov is None or not ov.isVisible():
            return False
        ouvert = getattr(ov, "is_open", None)
        if callable(ouvert) and not ouvert():
            return False
        pile = getattr(ov, "_stack", None)
        if pile is not None and pile.currentWidget() is not self:
            return False
        voile = getattr(ov, "_voile_reseau", None)
        return voile is None or voile.isHidden()

    def _tablette(self):
        t = getattr(self.overlay, "_tablette", None)
        return t if t is not None and t.active else None

    def vers_ecran(self, widget, point):
        """Point d'un widget de l'app en coordonnees de l'ecran, aussi dans
        la scene agrandie de la tablette."""
        t = self._tablette()
        if t is None:
            return widget.mapToGlobal(point)
        p = t.proxy.mapToScene(QPointF(widget.mapTo(t.porteur, point)))
        return t.vue.viewport().mapToGlobal(t.vue.mapFromScene(p))

    def _synchroniser(self):
        if not self._doit_montrer():
            voile = getattr(self.overlay, "_voile_reseau", None)
            if (self.overlay is not None and voile is not None and not voile.isHidden()
                    and self.overlay._stack.currentWidget() is self):
                # Voile reseau : cachee, mais on continue de surveiller son retrait.
                if self._vue is not None:
                    self._vue.cacher()
                self._suivi.start()
                return
            self._cacher()
            return
        self._active = True
        self._liberation.stop()
        self._suivi.start()
        if self._echec:
            return
        t = self._tablette()
        facteur = t.geo["facteur"] if t is not None else 1.0
        cle = (t is not None, facteur)
        try:
            if self._vue is not None and cle != self._cle:
                self._liberer()                     # telephone <-> tablette
                self._suivi.start()
            if self._vue is None:
                self._construire(t, facteur)
                self._cle = cle
            z = self._vue.ecran.zone
            self.layout().activate()
            self._vue.ecran.layout().activate()
            if z.width() < 20 or z.height() < 20:
                return
            haut_gauche = self.vers_ecran(z, QPoint(0, 0))
            rect = QRect(haut_gauche.x(), haut_gauche.y(),
                         int(z.width() * facteur), int(z.height() * facteur))
            self._vue.montrer(rect, int(self._screen_rad * facteur))
            if not self._tic.isActive() and self._pos is not None:
                self._tic.start()
                self._tic_position()
                if self._ouverture is not None:
                    self._pousser_joueur()          # position deja connue : y aller
        except Exception as e:
            self._abandonner(e)

    def _construire(self, tablette, facteur):
        import circusvoip_carte_vue as cm
        _familles_nyx(cm)
        self._vue = _VueCarte(self, cm, tablette, facteur, self._etat)
        self.layout().addWidget(self._vue.ecran)
        self._vue.ecran.show()
        self._erreur.hide()
        self._vieux = None
        # 09/12 : carte neuve, hexagones tous fermes : celui du joueur est a rouvrir
        self._hex_cle = None
        self._hex_auto = None
        self._brancher_jour_nuit()
        self._appliquer_marqueurs()
        self._pousser_joueur(recentrer=self._suivre)
        self._maj_gps()
        if self._apres_construction is not None:
            ident, guider = self._apres_construction
            self._apres_construction = None
            self._montrer_id(ident, guider)

    def _abandonner(self, e):
        """Carte impossible (fichier manquant, OpenGL) : message, et le reste
        du telephone continue."""
        self._echec = True
        self.services.log(f"[STAR MAP] indisponible : {type(e).__name__}: {e}")
        if self._vue is not None:
            try:
                self._vue.detruire()
            except Exception:
                pass
            self._vue = None
        self._erreur.setText(f"Star Map indisponible\n\n{type(e).__name__} : {e}")
        self._erreur.show()

    def _cacher(self):
        self._active = False
        if self._provisoire is not None and self._gps is None:
            self._provisoire = None             # « Voir sur la carte » : provisoire
            if self._vue is not None:
                self._appliquer_marqueurs()
        self._suivi.stop()
        self._bientot.stop()
        self._tic.stop()
        self._arreter_camdir()
        self._sauver_rotations()
        if self._vue is not None:
            self._vue.cacher()
            if not self._liberation.isActive():
                self._liberation.start()

    def _liberer(self):
        self._liberation.stop()
        if self._vue is None:
            return
        try:
            self._etat = self._vue.etat()
            self._vue.detruire()
        except Exception as e:
            self.services.log(f"[STAR MAP] fermeture : {type(e).__name__}: {e}")
        self._vue = None
        self._cle = None

    # -------------------------------------------------- clavier
    def dans_champ(self):
        v = self._vue
        return bool(v is not None and v.dans_champ())

    def champ_courant_vide(self):
        v = self._vue
        return bool(v is not None and v.champ_vide())

    def handle_nav(self, direction):
        v = self._vue
        if v is None or v.dans_champ():
            return False
        if direction != "enter":
            self._arreter_suivi()
        return v.touche(direction)

    # -------------------------------------------------- position du joueur
    def _lire_ligne(self):
        """(position, horodatage) de la ligne 1 deja lue par le client."""
        prov = getattr(self.services, "pos_provider", None)
        if not callable(prov):
            return None, None
        try:
            pos = prov()
        except Exception:
            return None, None
        if not isinstance(pos, dict) or pos.get("x") is None:
            return None, None
        core = _core()
        ts = getattr(getattr(core, "state", None), "my_pos_ts", None) if core else None
        return pos, (float(ts) if ts else None)

    def _tic_position(self):
        v = self._vue
        if self._pos is None or v is None or not v.fen.isVisible():
            return
        maintenant = time.monotonic()
        change = False
        pos, ts = self._lire_ligne()
        if pos is not None:
            cle = ts if ts is not None else (pos.get("zone"), pos.get("x"), pos.get("y"), pos.get("z"))
            if cle != self._ligne_cle:
                self._ligne_cle = cle
                change = self._pos.depuis_ligne(pos, ts if ts is not None else maintenant)
                # Nouvelle ligne : d'astre, elle suffit ; sinon (vaisseau,
                # batiment) la chaine est lue tout de suite.
                self._ligne_astre = maintenant if self._pos.ligne_suffit else -1e9
        rapide = self._chaine_rapide()      # 06/12 : lignes 1 a 4 en continu
        if rapide:
            self._derniere_chaine = maintenant
            change = change or rapide == "change"
        if not self._lecture and not rapide:
            depuis = maintenant - self._derniere_chaine
            if maintenant - self._ligne_astre > LIGNE_FRAICHE_S:
                if depuis >= CHAINE_CIRCUS_S:
                    self._lancer_chaine()
            elif depuis >= APPRENTISSAGE_S:
                self._lancer_chaine()               # apprendre l'identifiant du systeme
        age = self._pos.age(maintenant)
        vieux = age is not None and age > ANCIENNE_S
        if change or vieux != self._vieux or (vieux and v.carte.joueur_fiche):
            self._vieux = vieux
            self._pousser_joueur(recentrer=change)
        else:
            # 09/12 (Kainan : « j'apparais sur Lorville mais l'hexagone ne
            # s'ouvre pas ») : joueur immobile, vue amenee sur son astre a la
            # main : son hexagone s'ouvre sans attendre qu'il bouge.
            avant = v.carte.region_ouverte
            self._hexagone_joueur()
            if v.carte.region_ouverte is not avant:
                v.carte.update()
        self._maj_gps()
        # 06/12 : table de Stanton, plus seulement les astres mesures
        if self._rot is not None and maintenant - self._jour_nuit_dessin >= JOUR_NUIT_S:
            self._jour_nuit_dessin = maintenant
            v.carte.update()                        # la nuit avance
        if v.form.isVisible():
            if change and self._releve_attendu:
                self._figer(relancer=False)         # la lecture demandee est arrivee
            self._maj_formulaire()                  # age de la lecture

    def _lancer_chaine(self):
        self._lecture = True
        self._derniere_chaine = time.monotonic()
        threading.Thread(target=self._lire_chaine, args=(self._derniere_chaine,),
                         name="starmap-chaine", daemon=True).start()

    def _lire_chaine(self, t0):
        """Fil a part : la reponse de Circus OCR peut tarder."""
        hier = None
        try:
            rep = _core()._service_ocr().hierarchie(double_lecture=False, timeout=20.0)
            hier = (rep or {}).get("hierarchy")
        except Exception:
            hier = None
        try:
            self._messager.chaine_lue.emit(hier, t0)
        except RuntimeError:
            pass                                    # client en cours de fermeture

    def _chaine_lue(self, hier, t0):
        self._lecture = False
        self._appliquer_chaine(hier, t0)
        self._maj_gps()

    def _appliquer_chaine(self, hier, t0):
        self._mesurer_rotation(hier, t0)
        if self._pos is None:
            return False
        apprendre = time.monotonic() - self._ligne_astre <= LIGNE_FRAICHE_S
        change = self._pos.depuis_chaine(hier, t0, apprendre_seulement=apprendre)
        self._pousser_joueur(recentrer=change)
        if self._releve_attendu:
            self._figer(relancer=False)
            self._maj_formulaire()
        return change

    # -------------------------------------------------- lignes 1 a 4 en continu (06/12)
    def _lecteur(self):
        """Lecteur du HUD (lignes 1 a 4 et CamDir), actif tant que la carte
        est visible ; None s'il est indisponible."""
        if self._camdir is None:
            try:
                import circusvoip_carte_gps as cg
                import circusvoip_ocr_service as so
                self._camdir = cg.LecteurCamDir(so._call, journal=self.services.log)
            except Exception as e:
                self.services.log(f"[STAR MAP] lecteur du HUD indisponible : {type(e).__name__}: {e}")
                return None
        if self._camdir.indisponible:
            return self._camdir
        self._camdir.demarrer()
        return self._camdir

    def _chaine_rapide(self):
        """Applique la derniere chaine des lignes 1 a 4 si elle est fraiche.
        Rend False (rien de frais : /hierarchy prend le relais), True, ou
        « change » si la position a change."""
        lec = self._lecteur()
        c = lec.chaine() if lec is not None else None
        if c is None or time.monotonic() - c[1] > CHAINE_RAPIDE_S:
            return False
        if c[2] == self._chaine_cle:
            return True
        self._chaine_cle = c[2]
        return "change" if self._appliquer_chaine(c[0], c[1]) else True

    def _tic_rapide(self):
        """Boussole : 5 fois par seconde, la position des lignes 1 a 4 puis le GPS."""
        if self._chaine_rapide() == "change" and self._vue is not None:
            self._vue.carte.update()
        self._maj_gps()

    # -------------------------------------------------- jour et nuit
    def _brancher_jour_nuit(self):
        c = self._vue.carte
        if self._rot is None:
            return
        c.rotation = self._rot.angle
        c.soleil_local = self._rot.soleil_local
        rot, crot = self._rot, self._crot
        c.texte_jour = lambda a, lat, lon: crot.texte_jour(rot, a, lat, lon)

    def _mesurer_rotation(self, hier, t0):
        """Chaine lue sur un astre avec la ligne SolarSystem : rotation de
        l'astre (cf. circusvoip_carte_rotation)."""
        if self._rot is None or not hier:
            return
        try:
            systeme = hier.get("system") or {}
            # t0 : debut de la lecture (monotonic) -> heure reelle
            t = time.time() - max(0.0, time.monotonic() - t0)
            astre = self._rot.mesurer_chaine(hier.get("chain") or [], systeme, t)
            if astre is not None and self._vue is not None:
                self._vue.carte.update()
        except Exception as e:
            self.services.log(f"[STAR MAP] rotation : {type(e).__name__}: {e}")

    def _sauver_rotations(self):
        if self._rot is not None:
            self._rot.sauver(force=True)

    def _pousser_joueur(self, recentrer=False):
        v = self._vue
        if v is None or self._pos is None:
            return
        c = v.carte
        c.joueur = self._pos.point
        c.joueur_age = self._pos.age() or 0.0
        c.joueur_raison = self._pos.raison
        try:
            self._journal_position()
        except Exception:
            pass
        if (self._ouverture is not None and self._pos.point is not None
                and time.monotonic() - self._ouverture < OUVERTURE_S):
            self._suivre = True                     # ouverture : la carte va sur le joueur
            recentrer = True
        if self._ouverture is not None and (self._pos.point is not None
                                            or time.monotonic() - self._ouverture >= OUVERTURE_S):
            self._ouverture = None
        if recentrer and self._suivre:
            self._centrer()
        self._hexagone_joueur()
        v.ecran.ma_position.setChecked(self._suivre)
        c.update()

    def _journal_position(self):
        """[10/12/2026] Une ligne [STAR MAP] position a chaque changement
        d'etat (pas a chaque lecture) : lue ou non et pourquoi, systeme et
        comment il est connu, lecteur des lignes 1 a 4."""
        j = self._pos.point
        lec = self._camdir
        lecteur = ("absent" if lec is None else "indisponible" if lec.indisponible
                   else "frais" if (lec.chaine() is not None
                                    and time.monotonic() - lec.chaine()[1] <= CHAINE_RAPIDE_S)
                   else "rien de frais")
        if j is None:
            cle = ("aucune", self._pos.raison, lecteur)
            texte = f"aucune ({self._pos.raison or 'pas de raison'}) · lecteur lignes 1-4 : {lecteur}"
        elif j["genre"] == "astre":
            cle = ("astre", j["astre"], lecteur)
            texte = f"sur {j['astre']} ({j['systeme']}) · lecteur lignes 1-4 : {lecteur}"
        else:
            cle = ("espace", j.get("systeme"), j.get("systeme_etat"), j.get("systeme_source"),
                   self._pos.cid_courant, lecteur)
            texte = (f"espace, systeme {j.get('systeme') or 'inconnu'} [{j.get('systeme_etat')}]"
                     f" ({j.get('systeme_source') or '-'}) · SolarSystem {self._pos.cid_courant}"
                     f" · lecteur lignes 1-4 : {lecteur}")
        if cle != getattr(self, "_journal_cle", None):
            self._journal_cle = cle
            self.services.log(f"[STAR MAP] position : {texte}")

    def _hexagone_joueur(self):
        """Kainan (06/12) : « quand notre position est dans une region
        hexagonale d'un astre, afficher les POI de cette zone ». Sur le globe
        ou la carte 2D de l'astre du joueur, l'hexagone ou il entre s'ouvre ;
        celui ouvert ainsi se referme quand il en sort vers un hexagone vide.
        Un hexagone ouvert ou ferme a la main reste comme il est tant que le
        joueur ne change pas d'hexagone."""
        c = self._vue.carte
        j = self._pos.point if self._pos is not None else None
        if (j is None or j.get("genre") != "astre" or c.vue != ("astre", j["astre"])
                or c._anim is not None):
            self._hex_cle = None
            return
        import circusvoip_carte_vue as cm
        try:
            cle = (j["astre"], _cellule_de(cm, j["lat"], j["lon"]))
        except Exception:
            return
        if cle == getattr(self, "_hex_cle", None):
            return
        self._hex_cle = cle
        reg = next((r for r in c.regions() if r.cellule == cle[1]), None)
        auto = getattr(self, "_hex_auto", None)
        if reg is not None:
            if c.region_ouverte is not reg:
                c.region_ouverte = reg
                c.noms = []
            self._hex_auto = reg
        elif auto is not None and c.region_ouverte is auto:
            c.region_ouverte = None
            c.noms = []
            self._hex_auto = None

    def _centrer(self):
        v, j = self._vue, self._pos.point if self._pos is not None else None
        if v is None or j is None:
            return
        c = v.carte
        import circusvoip_carte_vue as cm
        self._centrage = True
        try:
            if j["genre"] == "astre":
                vue = ("astre", j["astre"])
                if c.vue != vue:
                    c.aller(vue, anime=False)
                if c.plat:
                    c.plat_lon, c.plat_lat = j["lon"], j["lat"]
                    c._borner_plat()
                else:
                    c.yaw = -90.0 - j["lon"]
                    c.pitch = max(-80.0, min(80.0, j["lat"]))
                c.noms = []                         # noms des lieux replaces
            elif j.get("systeme"):
                vue = ("systeme", j["systeme"])
                pl = cm.cd.planete_de(j["pres_de"]) if j.get("pres_de") else None
                if pl is None and j.get("xyz_m"):
                    pl = _planete_de_region(cm, j["systeme"], j["xyz_m"])
                if pl is not None and cm.a_des_lunes(pl):
                    vue = ("region", pl)
                if c.vue != vue:
                    c.aller(vue, anime=False)
                # 07/12 (Kainan) : hors zone d'un astre, la vue se centre sur
                # le joueur et la molette zoome autour de lui (jusqu'a 100 km).
                if j.get("xyz_m") and not c.plat:
                    x, y, z = j["xyz_m"]
                    c.suivre_point((x / 1000.0, z / 1000.0, -y / 1000.0))
        finally:
            self._centrage = False
        c.update()

    def _arreter_suivi(self):
        self._ouverture = None                      # le joueur a pris la main
        if self._vue is not None and self._vue.carte.focus_km is not None:
            self._vue.carte.quitter_focus()         # 07/12 : la vue reprend son cadrage
            self._vue.carte.recentrer()
        if self._suivre:
            self._suivre = False
            if self._vue is not None:
                self._vue.ecran.ma_position.setChecked(False)

    def _vue_changee_joueur(self, _vue):
        if not self._centrage:
            self._arreter_suivi()                   # vue choisie par le joueur

    def _bouton_position(self):
        v = self._vue
        if v is None or self._pos is None:
            return
        if self._pos.point is None or self._pos.systeme_inconnu():
            self._suivre = False
            # 06/12 : sans fiche « Vous », un message court dit pourquoi
            self._montrer_message("Système inconnu : touche Stanton, Pyro ou Nyx"
                                  if self._pos.systeme_inconnu()
                                  else "Position inconnue : HUD non lu")
        else:
            self._suivre = True
            self._centrer()
        self._pousser_joueur()
        if not self._lecture and time.monotonic() - self._ligne_astre > LIGNE_FRAICHE_S:
            self._lancer_chaine()                   # lecture tout de suite

    def _systeme_touche(self, s):
        """Tuile de systeme touchee : elle designe le systeme du joueur
        quand on ne le connait pas."""
        if self._pos is not None and self._pos.systeme_inconnu():
            if self._pos.choisir_systeme(s):
                self._pousser_joueur()

    # -------------------------------------------------- marqueurs perso
    def _figer(self, relancer=True):
        """Prend la position du moment pour la fenetre du marqueur (elle ne
        bouge plus ensuite). Position trop ancienne : une lecture est
        lancee, et son resultat remplacera celle-ci."""
        p = self._pos.point if self._pos is not None else None
        self._releve = {"point": dict(p) if p else None,
                        "raison": self._pos.raison if self._pos is not None else ""}
        self._releve_attendu = False
        if not relancer or self._pos is None:
            return
        age = self._pos.age()
        ligne_fraiche = time.monotonic() - self._ligne_astre <= LIGNE_FRAICHE_S
        if p is None or age is None or age > RELEVE_FRAIS_S:
            if not ligne_fraiche or p is None:
                self._releve_attendu = True
                if not self._lecture:
                    self._lancer_chaine()

    def _bouton_nouveau(self):
        v = self._vue
        if v is None:
            return
        if v.form.isVisible() and self._edition is None:
            self._fermer_formulaire()               # ＋ une 2e fois : referme
            return
        if self._marqueurs is None:
            self._montrer_message("Marqueurs indisponibles (voir le journal)")
            return
        v.fermer_menus()
        if v.recherche.ouvert:
            v.recherche.fermer()
        v.confirm.hide()
        self._edition = None
        self._figer()
        st = self._marqueurs
        v.form.ouvrir(False, "", st.dernier_type, st.nom_par_defaut)
        self._maj_formulaire()
        v.entrer_champ_marqueur()

    def _relire_position(self):
        if self._edition is None:
            self._figer()
            if self._releve_attendu is False and self._pos is not None:
                # Ligne d'astre fraiche : deja a jour, mais on relit quand meme
                # la chaine si le systeme est inconnu.
                if self._pos.systeme_inconnu() and not self._lecture:
                    self._releve_attendu = True
                    self._lancer_chaine()
            self._maj_formulaire()

    def _systeme_formulaire(self, s):
        """« Je suis dans : Stanton » (systeme inconnu)."""
        self._systeme_touche(s)
        self._figer(relancer=False)
        self._maj_formulaire()

    def _lieux_astre(self, astre):
        v = self._vue
        if v is None or not astre:
            return []
        return v.carte.lieux.get(astre, ([], 0, ""))[0]

    def _maj_formulaire(self):
        v = self._vue
        if v is None or not v.form.isVisible():
            return
        import circusvoip_carte_marqueurs as cmq
        if self._edition is not None:
            m = self._marqueurs.trouver(self._edition)
            if m is None:
                return self._fermer_formulaire()
            verif = {"ok": True, "lignes": cmq.lignes_position(m, self._lieux_astre(m.get("astre")))}
            v.form.montrer(verif, cree=cmq.date_texte(m.get("cree")))
            return
        r = self._releve or {"point": None, "raison": ""}
        p = r["point"]
        age = max(0.0, time.monotonic() - p["ts"]) if p and p.get("ts") is not None else None
        verif = cmq.verification(p, age, self._lieux_astre(p.get("astre") if p else None),
                                 r.get("raison", ""))
        v.form.montrer(verif, en_cours=self._releve_attendu)

    def _fermer_formulaire(self):
        v = self._vue
        self._edition = None
        self._releve = None
        self._releve_attendu = False
        if v is not None:
            v.sortir_champ()
            v.form.hide()

    def _enregistrer_marqueur(self, nom, type_):
        v = self._vue
        st = self._marqueurs
        if v is None or st is None:
            return
        import circusvoip_carte_marqueurs as cmq
        try:
            if self._edition is not None:
                m = st.modifier(self._edition, nom, type_)
                texte = "✓ Marqueur modifié"
            else:
                pos = cmq.position_du_point((self._releve or {}).get("point"))
                if pos is None:
                    return
                m = st.ajouter(pos, nom, type_)
                texte = "✓ Marqueur enregistré"
        except OSError as e:
            v.form.montrer_erreur(f"Enregistrement impossible : {e}")
            return
        if m is None:
            return self._fermer_formulaire()
        self._fermer_formulaire()
        self._appliquer_marqueurs(choisir=m["id"])
        self._montrer_message(texte)

    def _action_marqueur(self, action, m):
        """Boutons de la fiche d'un marqueur (ou d'un lieu : « Guider »)."""
        if action == "guider":
            return self._guider(m)
        if action == "ajouter" and m.get("provisoire"):
            return self._ajouter_provisoire()
        v = self._vue
        st = self._marqueurs
        if v is None or st is None or st.trouver(m.get("id")) is None:
            return
        if action == "partager":
            return self._ouvrir_partage(st.trouver(m["id"]))
        if action == "renommer":
            v.fermer_menus()
            v.confirm.hide()
            self._edition = m["id"]
            r = st.trouver(m["id"])
            v.form.ouvrir(True, r["nom"], r["type"],
                          lambda t, i=m["id"]: st.nom_par_defaut(t, sauf=i))
            self._maj_formulaire()
            v.entrer_champ_marqueur()
        elif action == "supprimer":
            self._fermer_formulaire()
            v.confirm.ouvrir(m["id"], m["nom"])

    # -------------------------------------------------- partage (06/12)
    def _nom_contact(self, numero):
        """Nom du carnet pour un numero, sinon le numero."""
        rep = getattr(self.services, "repertoire", None)
        if rep is not None:
            try:
                return rep.afficher(str(numero)) or str(numero)
            except Exception:
                pass
        return str(numero)

    def _destinataires(self):
        """[(cle de conversation, libelle, sous-titre, groupe)] : contacts du
        carnet, puis groupes de la messagerie (pas ceux ou l'on est seul)."""
        out = []
        rep = getattr(self.services, "repertoire", None)
        if rep is not None:
            try:
                for num, nom in rep.liste() or []:
                    out.append((str(num), str(nom or num), f"contact · {num}", False))
            except Exception as e:
                self.services.log(f"[STAR MAP] partage : contacts illisibles : {e}")
        fn = getattr(self.services, "groupes", None)
        try:
            import circusvoip_phone_groupes as grp
        except Exception:
            grp = None
        if fn is not None and grp is not None:
            try:
                for g in fn() or []:
                    if not g.get("id") or grp.est_seul(g):
                        continue
                    n = len(g.get("membres") or [])
                    out.append((grp.cle_conversation(g["id"]), str(g.get("nom") or "Groupe"),
                                f"groupe · {n} membres", True))
            except Exception as e:
                self.services.log(f"[STAR MAP] partage : groupes illisibles : {e}")
        return out

    def _ouvrir_partage(self, r):
        v = self._vue
        if v is None or r is None:
            return
        import circusvoip_carte_marqueurs as cmq
        self._fermer_formulaire()
        v.confirm.hide()
        v.fermer_menus()
        self._partage_id = r["id"]
        lignes = [(lib, val) for lib, val in cmq.lignes_position(r) if lib not in ("x / y / z", "x", "y", "z")]
        lignes.insert(0, ("Type", cmq.NOM_TYPE.get(r["type"], r["type"])))
        v.partage.ouvrir(r["id"], r["nom"], lignes, self._destinataires())

    def _envoyer_partage(self, cle, libelle):
        v = self._vue
        st = self._marqueurs
        if v is None or st is None:
            return
        import circusvoip_carte_marqueurs as cmq
        r = st.trouver(getattr(self, "_partage_id", None))
        texte = cmq.encoder_partage(r) if r is not None else None
        if texte is None:
            v.partage.montrer_erreur("Ce marqueur ne peut pas être partagé.")
            return
        fn = getattr(self.services, "envoyer_message", None)
        if fn is None:
            v.partage.montrer_erreur("Messagerie indisponible : mets le client à jour.")
            return
        try:
            ok = fn(cle, texte)
        except Exception as e:
            self.services.log(f"[STAR MAP] partage : envoi KO : {type(e).__name__}: {e}")
            ok = False
        if ok is False:
            v.partage.montrer_erreur("Envoi impossible : connexion au serveur perdue ?")
            return
        v.partage.hide()
        self.services.log(f"[STAR MAP] marqueur « {r['nom']} » partagé vers {cle}")
        self._montrer_message(f"✓ Envoyé à {libelle}")

    # Marqueur recu par la messagerie (appele par la bulle de la conversation)
    def montrer_recu(self, recu, auteur, guider=False):
        """Montre un marqueur recu : le sien s'il est deja aux memes
        coordonnees, sinon en provisoire (« ＋ Ajouter » dans sa fiche)."""
        deja = self._marqueurs.meme_endroit(recu) if self._marqueurs is not None else None
        if deja is not None:
            self._provisoire = None
            ident = deja["id"]
        else:
            self._provisoire = {"recu": dict(recu), "auteur": str(auteur or "")}
            ident = ID_PROVISOIRE
        # la carte va sur le marqueur, pas sur le joueur
        self._ouverture = None
        self._suivre = False
        if self._vue is None:
            self._apres_construction = (ident, guider)
        else:
            self._montrer_id(ident, guider)

    def _montrer_id(self, ident, guider):
        v = self._vue
        if v is None:
            return
        self._appliquer_marqueurs(choisir=ident)
        c = v.carte
        if guider and isinstance(c.choisi, dict) and c.choisi.get("id") == ident:
            self._guider(c.choisi)

    def _ajouter_provisoire(self):
        p, st = self._provisoire, self._marqueurs
        if p is None or st is None:
            return
        try:
            m, nouveau = st.ajouter_recu(p["recu"], p["auteur"])
        except (OSError, ValueError) as e:
            self._montrer_message(f"Ajout impossible : {e}")
            return
        self._provisoire = None
        self._appliquer_marqueurs(choisir=m["id"])
        self._montrer_message("✓ Ajouté à tes marqueurs" if nouveau else "Déjà dans tes marqueurs")

    def _supprimer_confirme(self):
        v = self._vue
        if v is None or self._marqueurs is None:
            return
        ident = v.confirm.ident
        v.confirm.hide()
        try:
            ok = self._marqueurs.supprimer(ident)
        except OSError as e:
            self._montrer_message(f"Suppression impossible : {e}")
            return
        if ok:
            c = v.carte
            if isinstance(c.choisi, dict) and c.choisi.get("id") == ident:
                c.choisi = None
            self._appliquer_marqueurs()
            self._montrer_message("Marqueur supprimé")

    def _appliquer_marqueurs(self, choisir=None):
        """Marqueurs du fichier -> carte : ceux des astres dans les donnees
        du prototype (globe, carte 2D, hexagones, recherche), ceux de
        l'espace dessines par la carte du joueur. choisir : id du marqueur
        a selectionner (fiche), juste apres l'avoir cree ou renomme."""
        v = self._vue
        if v is None or self._marqueurs is None:
            return
        import circusvoip_carte_vue as cm
        c = v.carte
        par_astre, espace, par_id = {}, [], {}
        sources = list(self._marqueurs.liste)
        if self._provisoire is not None:
            sources.append(dict(self._provisoire["recu"], id=ID_PROVISOIRE))
        for r in sources:
            nom = r["nom"]
            d = {"id": r["id"], "nom": nom, "nom_court": nom if len(nom) <= 16 else nom[:15] + "…",
                 "categorie": "perso", "type": r["type"], "donnees": r}
            if r["id"] == ID_PROVISOIRE:
                d.update(provisoire=True, auteur=self._provisoire["auteur"])
            if r["genre"] == "astre":
                if r.get("astre") not in cm.cd.ASTRES:
                    continue
                d.update(lat=r["lat"], lon=r["lon"], alt_km=r["alt_m"] / 1000.0,
                         xyz=QVector3D(*cm.vecteur(r["lat"], r["lon"])))
                par_astre.setdefault(r["astre"], []).append(d)
            else:
                d.update(genre="espace", systeme=r["systeme"], xyz_m=r["xyz_m"])
                espace.append(d)
            par_id[r["id"]] = d
        avant = c.choisi.get("id") if isinstance(c.choisi, dict) else None
        ouvert = getattr(c.region_ouverte, "cellule", None)
        c.marqueurs = par_astre
        c.marqueurs_espace = espace
        c._regions.clear()                          # hexagones recalcules
        c.__dict__.pop("_cache_comptes", None)
        c.region_ouverte = None
        if ouvert is not None:
            c.region_ouverte = next((r for r in c.regions() if r.cellule == ouvert), None)
        cible = choisir or avant
        if cible is not None:
            m = par_id.get(cible)
            c.choisi = m
            if m is not None and choisir:
                c.joueur_fiche = False
                r = m["donnees"]
                if r["genre"] == "astre":
                    if c.vue != ("astre", r["astre"]):
                        self._arreter_suivi()
                        c.aller(("astre", r["astre"]), anime=False)
                        c.choisi = m
                    reg = next((g for g in c.regions() if m in g.lieux), None)
                    if reg is not None:
                        c.region_ouverte = reg      # son hexagone s'ouvre
                else:
                    # Dans l'espace : visible en vues systeme et region.
                    vue = ("systeme", r["systeme"])
                    pl = cm.cd.planete_de(r["pres_de"]) if r.get("pres_de") in cm.cd.ASTRES else None
                    if pl and cm.a_des_lunes(pl):
                        vue = ("region", pl)
                    if c.vue[0] == "astre" or c.systeme_vu() != r["systeme"]:
                        self._arreter_suivi()
                        c.aller(vue, anime=False)
                        c.choisi = m
        c.survol = None
        c.noms = []
        c.marqueurs_change.emit()
        c.update()

    # -------------------------------------------------- GPS
    def _guider(self, m):
        """« ➤ Guider » dans une fiche : marqueur perso, lieu du jeu sur un
        astre, ou lieu du systeme (station, gateway)."""
        v = self._vue
        if v is None:
            return
        import circusvoip_carte_gps as cg
        import circusvoip_carte_vue as cm
        c = v.carte
        try:
            if m.get("genre") == "corps":           # 10/12 : fiche de l'astre de la vue
                self.services.log(f"[STAR MAP] GPS : vers l'astre {m['astre']}")
                cible = cg.cible_astre(m["astre"])
            elif m.get("categorie") == "perso" and m.get("donnees"):
                cible = cg.cible_marqueur(m["donnees"])
            elif cm.est_lieu_systeme(m):
                cible = cg.cible_lieu_systeme(m, m.get("systeme") or c.systeme_vu())
            else:
                astre = next((a for a, (ls, _r, _s) in c.lieux.items() if any(l is m for l in ls)), None)
                if astre is None:
                    return
                cible = cg.cible_lieu(m, astre, c.lieux[astre][1])
        except Exception as e:
            self.services.log(f"[STAR MAP] GPS : cible impossible : {type(e).__name__}: {e}")
            return
        self._lancer_guidage(cible)

    def _lancer_guidage(self, cible):
        v = self._vue
        if v is None:
            return
        import circusvoip_carte_gps as cg
        c = v.carte
        self._gps = cg.Guidage(cible, self._pos.point if self._pos is not None else None)
        v.bandeau.etapes_ouvertes = False
        c.choisi = None
        c.joueur_fiche = False
        self._suivre = True
        self._centrer()
        self._maj_gps()
        v.bandeau.raise_()
        if not self._lecture and time.monotonic() - self._ligne_astre > LIGNE_FRAICHE_S:
            self._lancer_chaine()                   # position fraiche pour les etapes

    def _maj_gps(self):
        v = self._vue
        if v is None:
            return
        c = v.carte
        if self._gps is None:
            if v.bandeau.isVisible() or c.gps is not None:
                v.bandeau.hide()
                c.gps = None
                c.haut_reserve = 0.0
                c.update()
            return
        p = self._pos.point if self._pos is not None else None
        etat = self._gps.maj(p, c.lieux, ts=p.get("ts") if p else None)
        etat["regard"], etat["regard_info"] = self._regard(etat, p)
        etat["regard_source"] = "camdir" if etat["regard"] is not None else None
        # 06/12 (Kainan : « on ne peut pas juste se baser sur ma CamDir et
        # oublier le deplacement ? ») : plus de direction de deplacement. Sans
        # CamDir utilisable, la boussole montre le cap a suivre, nord en haut.
        cible = self._gps.cible
        import circusvoip_carte_vue as cm
        if cible.get("categorie") == "perso":
            coul = cm.COULEUR_MARQUEUR.get(cible.get("type"), QColor("#ff6fd8")).name()
        else:
            coul = cm.COULEUR.get(cible.get("categorie"), QColor("#ffffff")).name()
        if not v.bandeau.isVisible():
            v.bandeau.show()
        v.bandeau.montrer(etat, cible, coul, self._pos.age() if self._pos is not None else None)
        v.bandeau.raise_()
        c.gps = {"cible": cible, "vise": etat["vise"]}
        haut = float(v.bandeau.geometry().bottom() + 4) if v.portrait else 0.0
        if haut != c.haut_reserve:
            c.haut_reserve = haut
        c.update()

    def _arreter_gps(self):
        self._gps = None
        self._tic_regard.stop()
        self._maj_gps()

    def _regard(self, etat, p):
        """(cap regarde, None) depuis CamDir, ou (None, raison) ; a defaut,
        _maj_gps prend la direction de marche (etat["route"]). Lu seulement
        en mode boussole, et utilisable seulement si la ligne 1 est celle de
        l'astre : dans un vaisseau, CamDir est donne dans son repere."""
        m = etat.get("mesure")
        if etat.get("mode") != "boussole" or not m or m.get("cap") is None or not p:
            self._tic_regard.stop()
            return None, None
        lec = self._lecteur()
        if lec is None:
            return None, "CamDir indisponible"
        if lec.indisponible:
            return None, "CamDir absent (Circus OCR 0.1.7 ou plus)"
        if not self._tic_regard.isActive():
            self._tic_regard.start()
        # 06/12 : CamDir est donne dans le repere de l'astre, meme dans un
        # vaisseau (Kainan, tour complet en vol stationnaire au-dessus de
        # Daymar : regard CamDir = nez du Corsair a 3,8 +- 0,7 degres pres).
        if p.get("genre") != "astre":
            return None, "CamDir utilisable seulement pres d'un astre"
        d = self._camdir.derniere()
        if d is None or time.monotonic() - d[3] > CAMDIR_VIEUX_S:
            return None, "CamDir non lu (r_DisplayInfo 2 ?)"
        import circusvoip_carte_gps as cg
        # 09/12 : CamDir est dans le repere du systeme solaire ; le regard est
        # tourne de la rotation de l'astre a l'instant de la lecture, MESUREE
        # sur le HUD (la table de Valalol peut etre loin : Yela, 140 degres).
        rot, src = None, None
        if self._rot is not None:
            src = self._rot.source(p["astre"])
            if src == "mesure":
                rot = self._rot.angle(p["astre"], time.time() - (time.monotonic() - d[3]))
        cap, elev = cg.regard_camdir(d[0], d[1], d[2], p["lat"], p["lon"], rot or 0.0)
        self._journal_camdir(d, p, cap, elev, m.get("cap"), rot, src)
        if rot is None:
            return None, cg.ROTATION_TEXTE
        return cap, None

    def _journal_camdir(self, d, p, regard, elev, cap_cible, rot=None, src=None):
        """09/12 (Kainan) : releve pour caler CamDir. Au plus une ligne par
        JOURNAL_CAMDIR_S, seulement en mode boussole : CamDir brut, position
        (lat, lon, altitude, ligne du HUD), regard calcule, cap vers la cible.
        Le vrai cap du vaisseau se deduit ensuite de la trajectoire."""
        maintenant = time.monotonic()
        if maintenant - getattr(self, "_camdir_journal", -1e9) < JOURNAL_CAMDIR_S:
            return
        self._camdir_journal = maintenant
        try:
            rotation = "?" if rot is None else f"{rot:.1f}"
            self.services.log(
                f"[STAR MAP] CAMDIR a={d[0]:.1f} b={d[1]:.1f} c={d[2]:.1f} "
                f"astre={p.get('astre')} lat={p['lat']:.5f} lon={p['lon']:.5f} "
                f"alt={p.get('alt_m') or 0:.0f} regard={regard:.1f} elev={elev:.1f} "
                f"cap_cible={cap_cible if cap_cible is not None else -1:.1f} rotation={rotation} source={src} "
                f"age_camdir={maintenant - d[3]:.2f} t={time.time():.2f} hud={p.get('brut', '')}")
        except Exception:
            pass

    def _arreter_camdir(self):
        self._tic_regard.stop()
        if self._camdir is not None:
            self._camdir.arreter()

    def _montrer_message(self, texte):
        v = self._vue
        if v is None:
            return
        v.carte.message = texte
        v.carte.update()
        self._fin_message.start()

    def _effacer_message(self):
        if self._vue is not None:
            self._vue.carte.message = ""
            self._vue.carte.update()

    def handle_back(self):
        v = self._vue
        return bool(v is not None and v.retour())


# ----------------------------------------------------------------------
#  Marqueur recu dans la messagerie (06/12) : appele par la bulle de la
#  conversation (circusvoip_client.py), qui ne connait pas la carte.
# ----------------------------------------------------------------------
def _app_carte(overlay):
    cache = getattr(overlay, "_app_cache", None) or {}
    return cache.get(StarMapApp.APP_ID)


def etat_marqueur_recu(overlay, recu):
    """{"deja": nom du marqueur deja aux memes coordonnees (ou None),
    "distance": « à 2,4 km de toi » si le joueur est sur le meme astre}."""
    import circusvoip_carte_marqueurs as cmq
    out = {"deja": None, "distance": None}
    app = _app_carte(overlay)
    st = getattr(app, "_marqueurs", None) if app is not None else None
    if st is None:
        try:
            st = cmq.Marqueurs()
        except Exception:
            st = None
    if st is not None:
        deja = st.meme_endroit(recu)
        if deja is not None:
            out["deja"] = deja["nom"]
    pos = getattr(app, "_pos", None) if app is not None else None
    p = getattr(pos, "point", None) if pos is not None else None
    try:
        if p and recu.get("genre") == "astre" and p.get("genre") == "astre" \
                and p.get("astre") == recu.get("astre"):
            import circusvoip_carte_donnees as cd
            import circusvoip_carte_position as cp
            R = cd.ASTRES[recu["astre"]]["rayon_km"] * 1000.0
            a = cd.vecteur(p["lat"], p["lon"], 1.0)
            b = cd.vecteur(recu["lat"], recu["lon"], 1.0)
            ang = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)))))
            d = ang * R
            out["distance"] = "à ta position" if d < 10 else f"à {cp.distance_texte(d)} de toi"
    except Exception:
        pass
    return out


def action_marqueur_recu(overlay, recu, auteur, action):
    """« ajouter » : dans les marqueurs (rend (nom, nouveau)) ; « voir » et
    « guider » : ouvre la Star Map sur le marqueur (provisoire s'il n'est
    pas dans les marqueurs)."""
    import circusvoip_carte_marqueurs as cmq
    app = _app_carte(overlay)
    if action == "ajouter":
        st = getattr(app, "_marqueurs", None) if app is not None else None
        st = st if st is not None else cmq.Marqueurs()
        m, nouveau = st.ajouter_recu(recu, auteur)
        if app is not None:
            if app._provisoire is not None and cmq.memes_coordonnees(app._provisoire["recu"], recu):
                app._provisoire = None
            if app._vue is not None:
                app._appliquer_marqueurs()
        return m["nom"], nouveau
    lancer = getattr(overlay, "_launch_app", None)
    if lancer is None:
        return None
    lancer(StarMapApp)
    app = _app_carte(overlay)
    if app is not None:
        app.montrer_recu(recu, auteur, guider=(action == "guider"))
    return None

# -*- coding: utf-8 -*-
"""
circusvoip_carte_rotation -- rotation des astres, pour le jour et la nuit (0.5)
=============================================================================

Sans Qt. Kainan (05/12/2026) : « effet assombri + rotation sur la starmap ».

Dans Star Citizen les astres ne se deplacent pas : ils tournent seulement
sur eux-memes, autour de leur axe z (pole nord). La nuit d'un lieu depend
donc de l'angle de rotation de son astre a cet instant.

On le MESURE avec le HUD, sans donnees exterieures : quand la lecture
/hierarchy donne en meme temps la position du joueur dans le repere de
l'astre (qui tourne) et dans le repere SolarSystem (fixe), l'ecart d'angle
autour de z entre les deux EST la rotation de l'astre :

    global - centre = Rz(angle) . local

Deux mesures espacees donnent la vitesse ; ensuite l'angle se prevoit :
angle(t) = angle_ref + vitesse . (t - t_ref). Les mesures sont gardees dans
circusphone_rotations.json (temps reel, en secondes depuis 1970) : selon les
outils de la communaute (VerseTime, Star-Citizen-Navigation), la rotation
suit l'heure reelle (reference 01/01/2020 UTC), donc une mesure reste bonne
d'une session a l'autre. Chaque passage la recale ; un ecart important est
note dans le journal (ce qui dirait si la rotation depend du serveur).

Non pris en compte : ombre d'une planete sur sa lune (eclipse).
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from pathlib import Path

import circusvoip_carte_donnees as cd

FICHIER = Path(__file__).resolve().parent / "circusphone_rotations.json"
SERIE_SANS_VITESSE_S = 600.0    # sans vitesse connue, deux mesures plus espacees ne se raccordent pas
VITESSE_APRES_S = 20.0          # vitesse calculee apres 20 s de mesures
ANGLE_SANS_VITESSE_S = 120.0    # une mesure seule vaut pour 2 minutes
RECALAGE_DEG = 20.0             # ecart a la prevision au-dela duquel la serie repart
VITESSE_MIN, VITESSE_MAX = 0.0005, 2.0     # degres par seconde (jours de 2 min a 8 jours)
ECART_Z_MAX = 0.002             # z local et z global doivent coincider (fraction du rayon)
SAUVER_S = 60.0

# Table des astres de Stanton (06/12, Kainan : « la nuit est bonne sur microtech,
# il faudrait faire pareil sur tous les autres astres »), pour ceux qui n'ont pas
# encore ete mesures. Source : Database.json de Star-Citizen-Navigation
# (Valalol, licence MIT, Copyright (c) 2022 Valalol, donnees de 2023, deja la
# source des OM de lieux_astres.json). Par astre : (duree du jour en heures,
# angle au 01/01/2020 00:00 UTC en degres) ; angle(t) = angle_2020 +
# 0,1 / duree * (t - 01/01/2020), meme convention que la mesure (global -
# centre = Rz(angle) . local). Controle : microTech releve le 06/12/2026 a
# 11:23:18 (HUD de Kainan) = 24,90 degres, table = 20,71 degres (4,2 degres
# d'ecart, ~3 min de rotation). Une mesure sur place remplace la table.
# Pyro et Nyx : absents de cette table, mesure seulement.
REF_2020 = 1577836800.0
TABLE = {
    "Hurston": (2.48000002, 19.3888861),
    "Arial": (5.51000023, 38.5142349),
    "Aberdeen": (2.5999999, 116.9448295),
    "Magda": (1.94000006, 242.7977464),
    "Ita": (4.8499999, 243.1995839),
    "Crusader": (5.0999999, 300.5161454),
    "Cellin": (4.44999981, 253.6008872),
    "Daymar": (2.48000002, 30.5679523),
    "Yela": (1.8200005, 219.0293123),
    "ArcCorp": (3.1099999, 230.8844272),
    "Lyria": (6.42999983, 359.4217912),
    "Wala": (6.32000017, 135.56548),
    "microTech": (4.11999989, 217.3176777),
    "Calliope": (4.59000015, 212.4774149),
    "Clio": (0.0, 359.9997019),           # ne tourne pas d'apres la table
    "Euterpe": (4.28000021, 269.2381553),
}


def _table(astre):
    """(t_ref, angle_ref, vitesse en degres/s) d'apres la table, ou None."""
    v = TABLE.get(astre)
    if v is None:
        return None
    duree_h, angle_2020 = v
    return REF_2020, angle_2020, (0.1 / duree_h if duree_h else 0.0)


def _centre_m(astre):
    a = cd.ASTRES[astre]
    return (a["x_gm"] * 1e9, a["y_gm"] * 1e9, 0.0)


def _etoile_m(astre):
    e = cd.ASTRES.get(cd.etoile(cd.ASTRES[astre]["systeme"]), {})
    return (e.get("x_gm", 0.0) * 1e9, e.get("y_gm", 0.0) * 1e9, 0.0)


def _rayon_m(astre):
    return cd.ASTRES[astre]["rayon_km"] * 1000.0


def astre_de_niveau(nom):
    """Astre designe par un niveau de la chaine du HUD, ou None."""
    try:
        return cd._astre_de_zone(re.sub(r"\s+", "_", str(nom or "").strip().lower()))[0]
    except Exception:
        return None


def duree_texte(s):
    m = int(round(s / 60.0))
    if m < 1:
        return "moins d'1 min"
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h {m % 60:02d}"


def texte_jour(rot, astre, lat, lon, t=None):
    """« Jour · soleil à 34° · coucher dans 23 min », ou None si la rotation
    de l'astre n'est pas encore mesuree."""
    if rot is None:
        return None
    h = rot.hauteur_soleil(astre, lat, lon, t)
    if h is None:
        return None
    if h > 0.0:
        texte = f"Jour · soleil à {h:.0f}°"
    elif h > -6.0:
        texte = "Crépuscule"
    else:
        texte = "Nuit"
    p = rot.passage(astre, lat, lon, t)
    if p is not None:
        texte += f" · {p[0]} dans {duree_texte(p[1])}"
    return texte


def _ecart(a, b):
    """a - b ramene dans -180..180."""
    return (a - b + 180.0) % 360.0 - 180.0


class Rotations:
    """Angle de rotation des astres, mesure et prevu."""

    def __init__(self, chemin=None, journal=None):
        self.chemin = Path(chemin or FICHIER)
        self.journal = journal or (lambda _t: None)
        self.d = {}
        self._sauve = 0.0
        self._modifie = False
        self.charger()

    # -------------------------------------------------- fichier
    def charger(self):
        try:
            d = json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for nom, r in (d.get("astres") or {}).items() if isinstance(d, dict) else ():
            try:
                if nom in cd.ASTRES:
                    self.d[nom] = {"t": float(r["t"]), "angle": float(r["angle"]) % 360.0,
                                   "vitesse": (float(r["vitesse"]) if r.get("vitesse") is not None
                                               else None),
                                   "t0": float(r.get("t0", r["t"])), "a0": float(r.get("a0", r["angle"])),
                                   "au": float(r.get("au", r["angle"]))}
            except (KeyError, TypeError, ValueError):
                continue

    def sauver(self, force=False):
        if not self._modifie or (not force and time.time() - self._sauve < SAUVER_S):
            return
        tmp = self.chemin.with_name(self.chemin.name + ".tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "astres": self.d}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.chemin)
            self._sauve = time.time()
            self._modifie = False
        except OSError as e:
            self.journal(f"[STAR MAP] rotations : ecriture impossible ({e})")

    # -------------------------------------------------- lecture
    def connue(self, astre):
        r = self.d.get(astre)
        return r is not None and r.get("vitesse") is not None

    def _modele(self, astre, t):
        """(t_ref, angle_ref, vitesse, source) : la mesure d'abord, la table
        ensuite ; None si rien. Une mesure sans vitesse prend celle de la
        table, sinon elle ne vaut que 2 minutes."""
        r = self.d.get(astre)
        tab = _table(astre)
        if r is not None:
            if r.get("vitesse") is not None:
                return r["t"], r["angle"], r["vitesse"], "mesure"
            if tab is not None:
                return r["t"], r["angle"], tab[2], "mesure"
            if abs(t - r["t"]) <= ANGLE_SANS_VITESSE_S:
                return r["t"], r["angle"], 0.0, "mesure"
        if tab is not None:
            return tab[0], tab[1], tab[2], "table"
        return None

    def source(self, astre):
        """« mesure », « table » ou None : d'ou vient l'angle de l'astre."""
        m = self._modele(astre, time.time())
        return m[3] if m is not None else None

    def angle(self, astre, t=None):
        """Angle (degres) de l'astre a l'instant t (temps reel), ou None."""
        t = time.time() if t is None else t
        m = self._modele(astre, t)
        if m is None:
            return None
        t_ref, a_ref, v, _src = m
        return (a_ref + v * (t - t_ref)) % 360.0

    def soleil_local(self, astre, t=None):
        """Direction de l'etoile vue de l'astre, dans SON repere (qui tourne),
        ou None si sa rotation est inconnue."""
        a = self.angle(astre, t)
        if a is None or astre not in cd.ASTRES:
            return None
        c, e = _centre_m(astre), _etoile_m(astre)
        x, y, z = e[0] - c[0], e[1] - c[1], e[2] - c[2]
        n = math.sqrt(x * x + y * y + z * z) or 1.0
        x, y, z = x / n, y / n, z / n
        r = math.radians(a)
        return (x * math.cos(r) + y * math.sin(r), -x * math.sin(r) + y * math.cos(r), z)

    def hauteur_soleil(self, astre, lat, lon, t=None):
        """Hauteur de l'etoile (degres) au-dessus de l'horizon d'un lieu, ou None."""
        s = self.soleil_local(astre, t)
        if s is None:
            return None
        u = cd.vecteur(lat, lon, 1.0)
        return math.degrees(math.asin(max(-1.0, min(1.0, s[0] * u[0] + s[1] * u[1] + s[2] * u[2]))))

    def passage(self, astre, lat, lon, t=None):
        """Prochain lever ou coucher de l'etoile en un lieu :
        ("lever" | "coucher", secondes) ou None (rotation inconnue, ou
        l'etoile ne passe pas l'horizon : jour ou nuit polaire)."""
        t = time.time() if t is None else t
        m = self._modele(astre, t)
        if m is None or not m[2]:
            return None
        jour = 360.0 / abs(m[2])
        h0 = self.hauteur_soleil(astre, lat, lon, t)
        pas = jour / 240.0
        a, ha = t, h0
        for k in range(1, 241):
            b = t + k * pas
            hb = self.hauteur_soleil(astre, lat, lon, b)
            if (ha > 0.0) != (hb > 0.0):
                for _ in range(30):
                    m = (a + b) / 2.0
                    hm = self.hauteur_soleil(astre, lat, lon, m)
                    if (hm > 0.0) == (ha > 0.0):
                        a, ha = m, hm
                    else:
                        b = m
                return ("coucher" if h0 > 0.0 else "lever"), b - t
            a, ha = b, hb
        return None

    # -------------------------------------------------- mesure
    def mesurer(self, astre, local, glob, t=None):
        """local : position du joueur dans le repere de l'astre (m) ; glob :
        la meme dans le repere SolarSystem (m), lues dans la MEME capture.
        Rend l'angle mesure, ou None si la mesure n'est pas sure."""
        if astre not in cd.ASTRES or cd.ASTRES[astre]["genre"] == "etoile":
            return None
        t = time.time() if t is None else t
        c = _centre_m(astre)
        gx, gy, gz = glob[0] - c[0], glob[1] - c[1], glob[2] - c[2]
        lx, ly, lz = local
        R = _rayon_m(astre)
        if abs(lz - gz) > ECART_Z_MAX * R or math.hypot(lx, ly) < 0.01 * R or math.hypot(gx, gy) < 0.01 * R:
            return None                                 # pas le meme point, ou trop pres d'un pole
        if abs(math.hypot(lx, ly, lz) - math.hypot(gx, gy, gz)) > ECART_Z_MAX * R:
            return None                                 # distances au centre differentes
        th = (math.degrees(math.atan2(gy, gx)) - math.degrees(math.atan2(ly, lx))) % 360.0
        r = self.d.get(astre)
        if r is not None and t <= r["t"]:
            return None                                 # lecture plus ancienne que la derniere
        if r is None or (r.get("vitesse") is None and t - r["t"] > SERIE_SANS_VITESSE_S):
            self.d[astre] = {"t": t, "angle": th, "vitesse": None, "t0": t, "a0": th, "au": th}
            self._modifie = True
            return th
        w = r.get("vitesse") or 0.0
        prevu = r["au"] + w * (t - r["t"])
        ecart = _ecart(th, prevu)
        if r.get("vitesse") is not None and t - r["t"] > 3600.0 and abs(ecart) > RECALAGE_DEG:
            self.journal(f"[STAR MAP] rotation de {astre} recalee : {ecart:+.1f} degres "
                         f"d'ecart a la prevision apres {(t - r['t']) / 3600:.1f} h")
            r.update(t0=t, a0=th, au=th)
            prevu, ecart = th, 0.0
        au = prevu + ecart
        r.update(t=t, angle=th, au=au)
        if t - r["t0"] >= VITESSE_APRES_S:
            v = (au - r["a0"]) / (t - r["t0"])
            if VITESSE_MIN <= abs(v) <= VITESSE_MAX:
                premiere = r.get("vitesse") is None
                r["vitesse"] = v
                if premiere:
                    self.journal(f"[STAR MAP] rotation de {astre} : {v:.5f} degres/s "
                                 f"(jour de {360.0 / abs(v) / 3600:.2f} h)")
                    self.sauver(force=True)
        self._modifie = True
        return th

    def mesurer_chaine(self, chaine, systeme, t=None, astre_de=None):
        """Chaine du HUD deja normalisee (cf. circusvoip_carte_position) :
        un niveau d'astre avec ses x/y/z et le niveau SolarSystem avec les
        siens. astre_de(nom de zone) -> nom de l'astre ou None. Rend le nom
        de l'astre mesure, ou None."""
        astre_de = astre_de or astre_de_niveau
        if not chaine or not systeme:
            return None
        try:
            glob = (float(systeme["x"]), float(systeme["y"]), float(systeme["z"]))
        except (KeyError, TypeError, ValueError):
            return None
        for niveau in chaine:
            astre = astre_de(niveau.get("name"))
            if astre is None:
                continue
            try:
                local = (float(niveau["x"]), float(niveau["y"]), float(niveau["z"]))
            except (KeyError, TypeError, ValueError):
                return None
            th = self.mesurer(astre, local, glob, t)
            self.sauver()
            return astre if th is not None else None
        return None

# -*- coding: utf-8 -*-
"""
circusvoip_carte_position -- position du joueur pour la Star Map (0.5)
=====================================================================

Sans Qt ni OpenGL. Transforme les lectures du HUD en un « point » pour la
carte, en appliquant les regles decidees avec Kainan (05/12/2026) :

  1. Une ligne d'astre (OOC_Stanton_1_Hurston, pyro5, nyx1...) dans la
     lecture : c'est ELLE qui place le point (latitude, longitude,
     altitude). Ses coordonnees tournent avec l'astre : immobile, le point
     ne bouge pas, comme le globe de la carte.
  2. Jamais de point sur un astre calcule avec la ligne SolarSystem : elle
     ne tourne pas avec l'astre (environ 600 m/s de derive au sol de
     Hurston), le point glisserait sur le globe.
  3. Ligne d'astre illisible un moment : on garde la derniere position sure,
     qui vieillit (la carte la montre « ancienne »).
  4. Aucun astre dans la chaine (plein espace, point de Lagrange) : la ligne
     SolarSystem place le point dans la vue systeme. Pres d'un astre sans sa
     ligne, le point n'est montre que dans les vues systeme et region, ou la
     rotation de l'astre ne se voit pas.

Deux sources :
  - la ligne 1 du HUD, lue en continu par le client (state.my_pos) : elle
    suffit a pied dehors ou en EVA pres d'un astre ;
  - la chaine complete (route /hierarchy du service OCR, comme l'app
    Urgence), mise en forme par circusvoip_phone_urgence.
    position_depuis_hierarchie, sans le modifier (fichier partage avec le
    serveur).

Systeme stellaire : la ligne SolarSystem porte l'identifiant d'instance du
systeme (« SolarSystem_783323188128 », cf. meme_systeme de l'Urgence), mais
pas son nom. On APPREND identifiant -> nom chaque fois qu'une lecture nomme
son systeme (astre, station, gateway, lieu connu : Lorville, Levski,
Keeger...). Un identifiant jamais vu : la destination de la derniere
gateway reconnue, sinon « systeme inconnu » (le joueur le choisit avec les
tuiles de la carte).
"""

from __future__ import annotations

import math
import re
import time

import circusvoip_carte_donnees as cd

try:                                    # module partage client/serveur : lu, jamais modifie
    import circusvoip_phone_urgence as _U
except Exception:                       # pragma: no cover - absent : forme minimale
    _U = None

# Au-dela, une variation est une lecture fausse (plus vite que la lumiere) ;
# elle n'est retenue que si la lecture suivante la confirme.
VITESSE_MAX_M_S = 3.0e8
# Point de l'espace a moins de ce nombre de rayons d'un astre : on est dans
# son voisinage, sa rotation compte (pas de point sur son globe).
VOISINAGE_RAYONS = 4.0
# Deplacement en dessous duquel on garde le point precedent (bruit de lecture).
BRUIT_M = 0.5
# Ligne de l'astre absente de la chaine pres de lui (06/12) : manquee un moment
# (on garde la position sure), ou vraiment quittee (en orbite hors de sa
# zone : Kainan, « lecture il y a 2 min » en orbite de microTech).
GARDE_ASTRE_S = 10.0
GARDE_ECART_M = 50e3

ETAT_SUR, ETAT_DEDUIT, ETAT_SUPPOSE, ETAT_CHOISI, ETAT_INCONNU = (
    "sur", "deduit", "suppose", "choisi", "inconnu")

# ----------------------------------------------------------------------
#  Noms du HUD -> systeme
# ----------------------------------------------------------------------
_RE_SYSTEME = re.compile(r"(?<![a-z])(stanton|pyro|nyx)(?![a-z])")
_RE_STAN = re.compile(r"(?<![a-z])stan(?![a-z])")
_RE_PYRO_LAGRANGE = re.compile(r"(?:^|[_\-\s])p\d+l(?:\d|eo)")       # rs_int_p2l4, p6leo
_RE_STANTON_LAGRANGE = re.compile(r"(?<![a-z])(?:hur|cru|arc|mic)[\-_\s]?l(?:\d|eo)")
_RE_GATEWAY = re.compile(r"(?<![a-z])([a-z]+)[\-_]([a-z]+)[\-_\s]?jp")
# Lieux qui n'existent que dans un systeme : leur nom dans une zone du HUD
# donne le systeme (Kainan, 10/12 : « Lorville c'est Stanton, Ruin Station
# c'est Pyro »). Recherche par sous-chaine dans le nom normalise (minuscules,
# espaces -> _). Keeger (rs_int_layout_keeger_03, People's Service Station
# Theta, releve du 10/12) et Glaciem : les deux ceintures de Nyx.
_VILLES = {"lorville": "Stanton", "area18": "Stanton", "area_18": "Stanton",
           "orison": "Stanton", "new_babbage": "Stanton", "newbabbage": "Stanton",
           "levski": "Nyx", "keeger": "Nyx", "glaciem": "Nyx",
           "ruin_station": "Pyro", "ruinstation": "Pyro",
           "checkmate": "Pyro", "orbituary": "Pyro", "patch_city": "Pyro",
           "patchcity": "Pyro", "gaslight": "Pyro", "starlight": "Pyro"}
_JETON_SYSTEME = {"stan": "Stanton", "stanton": "Stanton", "pyro": "Pyro", "nyx": "Nyx"}


def _norme(nom) -> str:
    return re.sub(r"\s+", "_", str(nom or "").strip().lower())


def systeme_du_nom(nom):
    """Systeme designe sans doute possible par un nom de niveau, ou None."""
    z = _norme(nom)
    if not z:
        return None
    astre, par_tag = cd._astre_de_zone(z)
    if astre is not None and par_tag:
        return cd.ASTRES[astre]["systeme"]
    m = _RE_SYSTEME.search(z.replace("-", "_"))
    if m:
        return _JETON_SYSTEME[m.group(1)]       # gateway : le 1er nom = ou elle est
    if _RE_STAN.search(z):
        return "Stanton"
    if _RE_PYRO_LAGRANGE.search(z):
        return "Pyro"
    if _RE_STANTON_LAGRANGE.search(z):
        return "Stanton"
    for ville, s in _VILLES.items():
        if ville in z:
            return s
    return None


def destination_gateway(nom):
    """Systeme ou mene la gateway nommee (rs_comm_pyro-nyx_jp -> Nyx), ou None."""
    m = _RE_GATEWAY.search(_norme(nom))
    if not m:
        return None
    if _JETON_SYSTEME.get(m.group(1)) is None:
        return None
    return _JETON_SYSTEME.get(m.group(2))


def _nom_affiche(niveau):
    if _U is not None:
        try:
            return _U.nom_affiche(niveau)
        except Exception:
            pass
    return str((niveau or {}).get("name") or "?")


def _float3(d):
    try:
        return float(d["x"]), float(d["y"]), float(d["z"])
    except (KeyError, TypeError, ValueError):
        return None


def _brut(nom, xyz):
    if xyz is None:
        return f"{nom} (sans coordonnées)"
    return f"{nom} {xyz[0]:.1f} {xyz[1]:.1f} {xyz[2]:.1f} m"


# ----------------------------------------------------------------------
#  Suivi
# ----------------------------------------------------------------------
class SuiviPosition:
    """Garde la derniere position sure et ce qu'on sait du systeme.

    point (dict) ou None :
      genre "astre"  : astre, systeme, lat, lon, alt_m, local (x, y, z m)
      genre "espace" : systeme (ou None), systeme_etat, systeme_source
                       (comment il est connu, texte), xyz_m (SolarSystem),
                       pres_de (astre voisin ou None)
      communs        : ts (time.monotonic de la lecture), source ("ligne" ou
                       "chaine"), dans (noms des niveaux plus proches que le
                       repere), brut (texte du HUD pour verification)
    """

    def __init__(self, horloge=time.monotonic):
        self.horloge = horloge
        self.point = None
        self.raison = "En attente d'une lecture du HUD."
        self.systemes = {}              # identifiant SolarSystem -> nom (appris)
        self.appris = {}                # identifiant SolarSystem -> comment (texte)
        self.cid_courant = None
        self.dernier_systeme = None     # dernier systeme sur
        self.destination = None         # derniere gateway reconnue -> systeme
        self._en_attente = None         # saut a confirmer
        self.ligne_suffit = False       # la derniere ligne 1 etait une ligne d'astre

    # -------------------------------------------------- ligne 1
    def depuis_ligne(self, pos, ts=None):
        """Lecture de la ligne 1 (dict zone/x/y/z du client). Rend True si
        le point a change. ligne_suffit dit si elle a place le point (ligne
        d'astre) ; sinon il faut la chaine complete."""
        self.ligne_suffit = False
        if not isinstance(pos, dict):
            return False
        xyz = _float3(pos)
        noms = [pos.get(k) for k in ("container_name", "zone", "displayinfo_name") if pos.get(k)]
        for nom in noms:
            s = systeme_du_nom(nom)
            if s:
                self._systeme_sur(s, None)
            d = destination_gateway(nom)
            if d:
                self.destination = d
        for nom in noms:
            astre, par_tag = cd._astre_de_zone(_norme(nom))
            if astre is None or not par_tag:
                continue
            if xyz is None:
                return False
            self.ligne_suffit = True
            return self._point_astre(astre, xyz, ts, "ligne", [], _brut(nom, xyz))
        return False

    # -------------------------------------------------- chaine complete
    def depuis_chaine(self, hier, ts=None, apprendre_seulement=False):
        """Chaine lue par /hierarchy (forme du service OCR). Rend True si le
        point a change. apprendre_seulement : la ligne 1 place deja le point
        (ligne d'astre recente) ; la chaine ne sert qu'a apprendre
        l'identifiant du systeme."""
        if not hier:
            self.raison = "Pas de nouvelle lecture du HUD (jeu au second plan ?)."
            return False
        position = None
        if _U is not None:
            try:
                position = _U.position_depuis_hierarchie(hier, lecture_simple=True)
            except Exception:
                position = None
        if position is None:
            position = {"chain": [{"name": d.get("name"), "cid": d.get("container_id"),
                                   "x": d.get("x"), "y": d.get("y"), "z": d.get("z")}
                                  for d in (hier.get("chain") or [])],
                        "system": hier.get("system")}
        chaine = position.get("chain") or []
        systeme = position.get("system") or {}
        cid = systeme.get("cid") or systeme.get("container_id")
        if cid is not None and str(cid).startswith("name:"):
            cid = None
        self.cid_courant = str(cid) if cid else None

        # Ce que la chaine dit du systeme (et apprentissage de l'identifiant).
        sur, sur_par = None, None
        for niveau in chaine:
            s = systeme_du_nom(niveau.get("name")) or systeme_du_nom(niveau.get("cid"))
            if s and sur is None:
                sur, sur_par = s, _nom_affiche(niveau)
            d = destination_gateway(niveau.get("name"))
            if d:
                self.destination = d
        if sur:
            self._systeme_sur(sur, self.cid_courant, f"connu par ton passage à {sur_par}")
        if apprendre_seulement:
            return False

        # 1. Un astre dans la chaine : lui seul place le point.
        dans = []
        for niveau in chaine:
            nom = str(niveau.get("name") or "")
            astre, par_tag = cd._astre_de_zone(_norme(nom))
            if astre is None:
                dans.append(_nom_affiche(niveau))
                continue
            xyz = _float3(niveau)
            if xyz is None:
                if par_tag:
                    return self._garder(f"{cd.ASTRES[astre]['nom']} lu sans coordonnées.")
                dans.append(_nom_affiche(niveau))
                continue
            R = cd.ASTRES[astre]["rayon_km"] * 1000.0
            r = math.sqrt(sum(c * c for c in xyz))
            if not par_tag and not (0.8 * R <= r <= 60.0 * R):
                dans.append(_nom_affiche(niveau))   # batiment au nom de sa planete
                continue
            return self._point_astre(astre, xyz, ts, "chaine", dans, _brut(nom, xyz))

        # 2. Pas d'astre : la ligne SolarSystem, si elle est lisible.
        xyz = None
        if systeme.get("x") is not None:
            xyz = _float3(systeme)
        if xyz is None:
            return self._garder("Ligne SolarSystem illisible.")
        nom_sys, etat = self._resoudre_systeme(sur)
        source = self._source(etat, sur_par if sur else None)
        pres_de = self._voisin(nom_sys, xyz) if nom_sys else None
        if (pres_de is not None and self.point is not None and self.point["genre"] == "astre"
                and self.point["astre"] == pres_de):
            # Ligne de l'astre manquee : on garde la position sure (regle 3),
            # mais 10 s au plus, et seulement si SolarSystem met le joueur a
            # la meme distance du centre. Sinon il a quitte la zone de l'astre
            # (orbite haute) : le point passe dans l'espace, pres de l'astre.
            a = cd.ASTRES[pres_de]
            r_sys = math.dist(xyz, (a["x_gm"] * 1e9, a["y_gm"] * 1e9, 0.0))
            r_pt = a["rayon_km"] * 1000.0 + float(self.point.get("alt_m") or 0.0)
            if (self._ts(ts) - self.point["ts"] <= GARDE_ASTRE_S
                    and abs(r_sys - r_pt) <= GARDE_ECART_M):
                return self._garder(f"Ligne de {pres_de} non lue.")
        return self._poser({
            "genre": "espace", "systeme": nom_sys, "systeme_etat": etat,
            "systeme_source": source, "xyz_m": xyz, "pres_de": pres_de, "ts": self._ts(ts), "source": "chaine",
            "dans": dans, "brut": _brut("SolarSystem" + (f"_{self.cid_courant}"
                                                         if self.cid_courant else ""), xyz)})

    # -------------------------------------------------- systeme
    def _systeme_sur(self, s, cid, comment=None):
        self.dernier_systeme = s
        if cid:
            for autre in [k for k, v in self.systemes.items() if v == s and k != cid]:
                del self.systemes[autre]        # nouvelle shard : l'ancien identifiant ne sert plus
                self.appris.pop(autre, None)
            self.systemes[cid] = s
            if comment:
                self.appris[cid] = comment
        if self.destination == s:
            self.destination = None             # arrive

    def _resoudre_systeme(self, sur):
        if sur:
            return sur, ETAT_SUR
        cid = self.cid_courant
        if cid and cid in self.systemes:
            return self.systemes[cid], ETAT_SUR
        if cid and self.systemes:
            # Identifiant jamais vu alors qu'on en connait : autre systeme.
            if self.destination and self.destination not in self.systemes.values():
                return self.destination, ETAT_DEDUIT
            return None, ETAT_INCONNU
        if self.dernier_systeme:
            return self.dernier_systeme, ETAT_SUPPOSE
        return None, ETAT_INCONNU

    def _source(self, etat, lu_dans=None):
        """Comment le systeme d'un point de l'espace est connu (texte de la
        fenetre des marqueurs perso)."""
        if lu_dans:
            return f"lu sur le HUD ({lu_dans})"
        if etat == ETAT_SUR:
            return self.appris.get(self.cid_courant) or "identifiant SolarSystem déjà vu"
        if etat == ETAT_DEDUIT:
            return "déduit de la gateway empruntée"
        if etat == ETAT_SUPPOSE:
            return "supposé : dernier système connu, numéro SolarSystem non lu"
        return None

    def choisir_systeme(self, s):
        """Le joueur designe son systeme (tuile de la carte) quand il est
        inconnu : retenu pour l'identifiant courant."""
        if s not in cd.SYSTEMES:
            return False
        self._systeme_sur(s, self.cid_courant, "choisi sur la carte")
        p = self.point
        if p is not None and p["genre"] == "espace" and p["systeme_etat"] in (ETAT_INCONNU, ETAT_SUPPOSE):
            p = dict(p, systeme=s, systeme_etat=ETAT_CHOISI, systeme_source="choisi sur la carte")
            p["pres_de"] = self._voisin(s, p["xyz_m"])
            self.point = p
            return True
        return False

    def systeme_inconnu(self):
        p = self.point
        return p is not None and p["genre"] == "espace" and p["systeme_etat"] == ETAT_INCONNU

    @staticmethod
    def _voisin(systeme, xyz):
        """Astre du systeme dont on est dans le voisinage, ou None."""
        meilleur, d_min = None, None
        for n, a in cd.ASTRES.items():
            if a["systeme"] != systeme or a["genre"] == "etoile":
                continue
            d = math.dist(xyz, (a["x_gm"] * 1e9, a["y_gm"] * 1e9, 0.0))
            R = a["rayon_km"] * 1000.0
            if d < VOISINAGE_RAYONS * R and (d_min is None or d / R < d_min):
                meilleur, d_min = n, d / R
        return meilleur

    # -------------------------------------------------- point
    def _ts(self, ts):
        return float(ts if ts is not None else self.horloge())

    def _point_astre(self, astre, xyz, ts, source, dans, brut):
        lat, lon, alt = cd.lat_lon_alt(xyz[0], xyz[1], xyz[2],
                                       cd.ASTRES[astre]["rayon_km"] * 1000.0)
        self._systeme_sur(cd.ASTRES[astre]["systeme"], None)
        return self._poser({"genre": "astre", "astre": astre,
                            "systeme": cd.ASTRES[astre]["systeme"], "systeme_etat": ETAT_SUR,
                            "lat": lat, "lon": lon, "alt_m": alt, "local": xyz,
                            "ts": self._ts(ts), "source": source, "dans": dans, "brut": brut})

    def _garder(self, raison):
        """Lecture inutilisable : la position sure precedente reste (elle
        vieillit). Jamais de repli sur SolarSystem pres d'un astre."""
        self.raison = raison
        return False

    @staticmethod
    def _repere(p):
        if p["genre"] == "astre":
            return ("astre", p["astre"]), p["local"]
        return ("espace", p.get("systeme")), p["xyz_m"]

    def _poser(self, nouveau):
        """Retient le point. True si l'affichage doit changer."""
        ancien = self.point
        self.raison = ""
        if ancien is None:
            self.point = nouveau
            return True
        rep_a, xa = self._repere(ancien)
        rep_n, xn = self._repere(nouveau)
        if rep_a == rep_n:
            d = math.dist(xa, xn)
            dt = max(1e-3, nouveau["ts"] - ancien["ts"])
            if d / dt > VITESSE_MAX_M_S:
                # Saut impossible : retenu seulement si la lecture suivante
                # le confirme (une lecture fausse ne se repete pas).
                att = self._en_attente
                if att is not None and self._repere(att)[0] == rep_n and \
                        math.dist(self._repere(att)[1], xn) / max(1e-3, nouveau["ts"] - att["ts"]) \
                        <= VITESSE_MAX_M_S:
                    self._en_attente = None
                    self.point = nouveau
                    return True
                self._en_attente = nouveau
                return False
            self._en_attente = None
            if d < BRUIT_M and ancien.get("systeme_etat") == nouveau.get("systeme_etat"):
                # Meme endroit : on rafraichit l'heure, pas le dessin.
                self.point = dict(ancien, ts=nouveau["ts"], source=nouveau["source"],
                                  dans=nouveau["dans"], brut=nouveau["brut"])
                return False
        self._en_attente = None
        self.point = nouveau
        return True

    def age(self, maintenant=None):
        if self.point is None:
            return None
        return max(0.0, self._ts(maintenant) - self.point["ts"])


# ----------------------------------------------------------------------
#  Textes de la fiche
# ----------------------------------------------------------------------
def age_texte(s):
    s = int(s)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    return f"{s // 3600} h"


def distance_texte(m):
    if m < 1000:
        return f"{int(round(m))} m"
    km = m / 1000.0
    if km < 10:
        return f"{km:.1f} km".replace(".", ",")
    if km < 1e6:
        return f"{km:,.0f} km".replace(",", " ")
    v = f"{km / 1e6:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{v} million{'s' if km >= 2e6 else ''} de km"


def lieu_proche(lieux, lat, lon, rayon_km):
    """(lieu, distance m au sol) du lieu le plus proche sur l'astre (OM exclus)."""
    meilleur, d_min = None, None
    la, lo = math.radians(lat), math.radians(lon)
    for l in lieux or []:
        if l.get("categorie") in ("om", "perso"):
            continue
        lb, lob = math.radians(l["lat"]), math.radians(l["lon"])
        c = (math.sin(la) * math.sin(lb) + math.cos(la) * math.cos(lb) * math.cos(lo - lob))
        d = math.acos(max(-1.0, min(1.0, c))) * rayon_km * 1000.0
        if d_min is None or d < d_min:
            meilleur, d_min = l, d
    return meilleur, d_min


def proche_dans_espace(systeme, xyz):
    """(nom, distance m) de l'astre (a sa surface) ou du lieu du systeme le
    plus proche d'un point SolarSystem."""
    meilleur, d_min = None, None
    for n, a in cd.ASTRES.items():
        if a["systeme"] != systeme or a["genre"] == "etoile":
            continue
        d = math.dist(xyz, (a["x_gm"] * 1e9, a["y_gm"] * 1e9, 0.0)) - a["rayon_km"] * 1000.0
        if d_min is None or d < d_min:
            meilleur, d_min = n, max(0.0, d)
    for l in cd.lieux_systeme(systeme):
        d = math.dist(xyz, (l["x_gm"] * 1e9, l["y_gm"] * 1e9, l["z_gm"] * 1e9))
        if d_min is None or d < d_min:
            meilleur, d_min = l["nom"], d
    return meilleur, d_min

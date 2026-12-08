# -*- coding: utf-8 -*-
"""
circusvoip_carte_marqueurs -- marqueurs perso de la Star Map (0.5)
=================================================================

Sans Qt. Les marqueurs sont gardes dans circusphone_marqueurs.json, a cote
du client. Rien n'est envoye, sauf un marqueur que le joueur partage par la
messagerie (bouton « Partager » de sa fiche, cf. plus bas).

Regles decidees avec Kainan (05/12/2026) :
  - la position est prise a l'ouverture de la fenetre (« figee ») ; le
    bouton « Relire ma position » la reprend ;
  - sur un astre : latitude, longitude et altitude de la ligne de l'astre
    (elles tournent avec lui), et ses x/y/z locaux en metres ;
  - dans l'espace : x/y/z SolarSystem, seulement si le systeme est connu
    (meme seulement suppose : le joueur le voit sur l'ecran de verification
    et valide) ; systeme inconnu : pas d'enregistrement ;
  - nom vide : nom par defaut, « Cave 3 » (type et numero suivant) ;
  - renommer (nom et type ; la position ne change pas) et supprimer.

Format du fichier :
    {"version": 1, "dernier_type": "cave", "marqueurs": [
      {"id": "m...", "nom": "Cave près de Lorville", "type": "cave",
       "cree": "2026-12-05T14:20:00", "genre": "astre", "systeme": "Stanton",
       "astre": "Hurston", "lat": 34.9, "lon": -113.6, "alt_m": 300.0,
       "local_m": [x, y, z]},
      {"id": "m...", "nom": "Épave 1", "type": "epave", "cree": "...",
       "genre": "espace", "systeme": "Stanton", "systeme_etat": "sur",
       "systeme_source": "connu par ton passage à microTech",
       "xyz_m": [x, y, z], "pres_de": "microTech"}]}
  Un marqueur recu par la messagerie et ajoute porte en plus
  "partage_par" (numero de l'expediteur) et "partage_le" (date).

Partage (decide avec Kainan le 06/12/2026) :
  - envoye depuis la fiche d'un marqueur perso seulement, vers un contact
    ou un groupe, apres confirmation ;
  - voyage comme un message texte : « [marq] » puis un JSON court
    (encoder_partage), le serveur ne change pas (file differee, anti-spam
    et groupes inchanges) ; anciens clients non geres ;
  - copie a un instant donne, sans synchronisation ;
  - a la reception, rien n'est ajoute sans clic ; un marqueur recu aux
    MEMES COORDONNEES EXACTES qu'un des siens (meme astre, memes lat/lon/
    altitude enregistrees, ou memes x/y/z dans l'espace) est « deja dans
    tes marqueurs », quel que soit son nom (Kainan).
"""

from __future__ import annotations

import json
import math
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

import circusvoip_carte_donnees as cd
import circusvoip_carte_position as cp

FICHIER = Path(__file__).resolve().parent / "circusphone_marqueurs.json"
VERSION = 1
NOM_MAX = 32
TYPES = [("cave", "Cave"), ("epave", "Épave"), ("rochers", "Rochers"), ("autre", "Autre")]
NOM_TYPE = dict(TYPES)
# Memes couleurs que la carte (circusvoip_carte_vue.TYPES_MARQUEUR), pour la
# messagerie qui n'importe pas la carte.
COULEUR_TYPE = {"cave": "#c98a3e", "epave": "#2ee6a6", "rochers": "#9aa6b2", "autre": "#ff6fd8"}
ETAT_TEXTE = {"suppose": " (supposé)", "deduit": " (après le saut)", "choisi": " (choisi)"}


# ----------------------------------------------------------------------
#  Textes
# ----------------------------------------------------------------------
def nettoyer_nom(nom):
    """Nom saisi : sans caracteres de controle ni espaces en trop, NOM_MAX au plus."""
    nom = re.sub(r"\s+", " ", str(nom or ""))
    return re.sub(r"[\x00-\x1f\x7f]", "", nom).strip()[:NOM_MAX]


def nombre(v, dec=1):
    """-328445.53 -> « -328 445,5 » (espaces insecables)."""
    t = f"{v:,.{dec}f}"
    if t.startswith("-") and float(t[1:].replace(",", "")) == 0:
        t = t[1:]                                   # pas de « -0,0 »
    return t.replace(",", "\u00a0").replace(".", ",")


def lat_lon_texte(lat, lon, dec=4):
    ns = "N" if lat >= 0 else "S"
    eo = "E" if lon >= 0 else "O"
    return f"{abs(lat):.{dec}f}° {ns}\u2003{abs(lon):.{dec}f}° {eo}"


def date_texte(iso):
    """« 2026-12-05T14:20:00 » -> « le 05/12 à 14:20 »."""
    try:
        d = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return ""
    return d.strftime("le %d/%m à %H:%M")


def nom_astre(nom):
    try:
        return cd.ASTRES[nom]["nom"]
    except (KeyError, TypeError):
        return str(nom)


# ----------------------------------------------------------------------
#  Position (point du suivi -> ce qui sera enregistre)
# ----------------------------------------------------------------------
def position_du_point(point):
    """Partie « position » d'un marqueur, prise du point du suivi
    (SuiviPosition.point), ou None si on ne peut pas l'enregistrer."""
    if not point:
        return None
    if point.get("genre") == "astre":
        try:
            return {"genre": "astre", "systeme": point["systeme"], "astre": point["astre"],
                    "lat": float(point["lat"]), "lon": float(point["lon"]),
                    "alt_m": float(point["alt_m"]),
                    "local_m": [float(c) for c in point["local"]]}
        except (KeyError, TypeError, ValueError):
            return None
    if point.get("genre") == "espace" and point.get("systeme"):
        try:
            return {"genre": "espace", "systeme": point["systeme"],
                    "systeme_etat": point.get("systeme_etat") or "sur",
                    "systeme_source": point.get("systeme_source") or "",
                    "xyz_m": [float(c) for c in point["xyz_m"]],
                    "pres_de": point.get("pres_de")}
        except (KeyError, TypeError, ValueError):
            return None
    return None


def verification(point, age_s=None, lieux_astre=None, raison=""):
    """Contenu de l'ecran « Ce qui sera enregistre ».

    Rend un dict : ok (bool), lignes [(libelle, valeur)], et, si ok est
    faux, titre et texte (pourquoi on ne peut pas enregistrer), brut (ce
    qui a ete lu). lieux_astre : lieux de l'astre (pour « Pres de »)."""
    if not point:
        return {"ok": False, "lignes": [], "titre": "Position inconnue",
                "texte": (raison or "Aucune lecture du HUD pour l'instant.")
                + " Affiche ta position dans le jeu (HUD), puis relis-la.",
                "brut": ""}
    pos = position_du_point(point)
    if pos is None:
        return {"ok": False, "lignes": [], "titre": "Système inconnu",
                "texte": ("Dans l'espace, le marqueur garde ta position dans le système : "
                          "il faut savoir lequel. Touche Stanton, Pyro ou Nyx ci-dessous, "
                          "ou passe près d'un astre ou d'une station, puis relis ta position."),
                "brut": " › ".join(list(point.get("dans") or []) + [point.get("brut", "")]).strip(" ›")}
    lignes = lignes_position(pos, lieux_astre)
    if age_s is not None:
        lignes.append(("Lecture", f"HUD il y a {cp.age_texte(age_s)} · figée"))
    return {"ok": True, "lignes": lignes, "vieux": age_s is not None and age_s > 15.0}


def lignes_position(pos, lieux_astre=None):
    """[(libelle, valeur)] d'une position enregistree ou a enregistrer."""
    lignes = []
    if pos["genre"] == "astre":
        A = pos["astre"]
        lignes.append(("Astre", f"{nom_astre(A)} · {pos['systeme']}"))
        lignes.append(("Lat / Lon", lat_lon_texte(pos["lat"], pos["lon"])))
        alt = pos["alt_m"]
        lignes.append(("Altitude", ("-" if alt < 0 else "") + cp.distance_texte(abs(alt))))
        x, y, z = pos["local_m"]
        lignes.append(("x / y / z", f"{nombre(x)}\u2003{nombre(y)}\u2003{nombre(z)} m"))
        try:
            R = cd.ASTRES[A]["rayon_km"]
        except KeyError:
            R = None
        if lieux_astre and R:
            lieu, d = cp.lieu_proche(lieux_astre, pos["lat"], pos["lon"], R)
            if lieu is not None:
                lignes.append(("Près de", f"à {cp.distance_texte(d)} de {lieu['nom']}"))
    else:
        s = pos["systeme"]
        lignes.append(("Lieu", f"Espace · {s}{ETAT_TEXTE.get(pos.get('systeme_etat'), '')}"))
        if pos.get("systeme_source"):
            lignes.append(("Système", pos["systeme_source"]))
        for k, c in zip("xyz", pos["xyz_m"]):
            lignes.append((k, f"{nombre(c / 1000.0)} km"))
        nom, d = cp.proche_dans_espace(s, pos["xyz_m"])
        if nom is not None:
            lignes.append(("Près de", f"à {cp.distance_texte(d)} de {nom_astre(nom)}"))
    return lignes


# ----------------------------------------------------------------------
#  Le fichier
# ----------------------------------------------------------------------
def _valide(m):
    """Marqueur lu du fichier, complete ; None s'il est inutilisable."""
    if not isinstance(m, dict) or not m.get("id"):
        return None
    m = dict(m)
    m["nom"] = nettoyer_nom(m.get("nom")) or "Marqueur"
    if m.get("type") not in NOM_TYPE:
        m["type"] = "autre"
    try:
        if m.get("genre") == "astre":
            m["lat"], m["lon"], m["alt_m"] = float(m["lat"]), float(m["lon"]), float(m.get("alt_m", 0.0))
            m["local_m"] = [float(c) for c in m.get("local_m") or cd.vecteur(
                m["lat"], m["lon"], (cd.ASTRES[m["astre"]]["rayon_km"] * 1000.0 + m["alt_m"]))]
            m.setdefault("systeme", cd.ASTRES.get(m["astre"], {}).get("systeme"))
        elif m.get("genre") == "espace":
            m["xyz_m"] = [float(c) for c in m["xyz_m"]]
            if len(m["xyz_m"]) != 3 or not m.get("systeme"):
                return None
        else:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(c) for c in m.get("local_m") or m.get("xyz_m")):
        return None
    return m


# ----------------------------------------------------------------------
#  Partage par la messagerie (06/12)
# ----------------------------------------------------------------------
PREFIXE_PARTAGE = "[marq]"
TAILLE_MAX_PARTAGE = 500            # limite d'un message texte (PHONE_MAX_BODY_LEN)
ALT_MIN_M, ALT_MAX_M = -100_000.0, 10_000_000.0


def encoder_partage(m):
    """Marqueur -> texte du message (« [marq]{...} »), ou None."""
    v = _valide(m)
    if v is None:
        return None
    d = {"v": 1, "n": v["nom"], "t": v["type"], "s": v.get("systeme")}
    if v["genre"] == "astre":
        d.update(g="a", a=v["astre"], la=v["lat"], lo=v["lon"], al=v["alt_m"])
    else:
        d.update(g="e", x=v["xyz_m"], e=v.get("systeme_etat") or "sur", p=v.get("pres_de"))
    texte = PREFIXE_PARTAGE + json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    return texte if len(texte) <= TAILLE_MAX_PARTAGE else None


def est_partage(texte):
    return isinstance(texte, str) and texte.startswith(PREFIXE_PARTAGE)


def decoder_partage(texte):
    """Texte recu -> marqueur controle (sans id), ou None. Tout est verifie :
    nom nettoye, type connu, astre connu et de son systeme, nombres finis."""
    if not est_partage(texte) or len(texte) > TAILLE_MAX_PARTAGE + 100:
        return None
    try:
        d = json.loads(texte[len(PREFIXE_PARTAGE):])
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("v") != 1:
        return None
    nom = nettoyer_nom(d.get("n")) or "Marqueur"
    type_ = d.get("t") if d.get("t") in NOM_TYPE else "autre"
    try:
        if d.get("g") == "a":
            astre = d.get("a")
            A = cd.ASTRES.get(astre) if isinstance(astre, str) else None
            if A is None:
                return None
            lat, lon, alt = float(d["la"]), float(d["lo"]), float(d["al"])
            if not (all(math.isfinite(c) for c in (lat, lon, alt))
                    and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
                    and ALT_MIN_M <= alt <= ALT_MAX_M):
                return None
            m = {"genre": "astre", "systeme": A.get("systeme"), "astre": astre,
                 "lat": lat, "lon": lon, "alt_m": alt,
                 "local_m": [float(c) for c in cd.vecteur(lat, lon, A["rayon_km"] * 1000.0 + alt)]}
        elif d.get("g") == "e":
            s = d.get("s")
            if s not in {a.get("systeme") for a in cd.ASTRES.values()}:
                return None
            xyz = [float(c) for c in d["x"]]
            if len(xyz) != 3 or not all(math.isfinite(c) and abs(c) < 1e15 for c in xyz):
                return None
            pres = d.get("p") if d.get("p") in cd.ASTRES else None
            m = {"genre": "espace", "systeme": s,
                 "systeme_etat": d.get("e") if d.get("e") in ("sur", "suppose", "deduit", "choisi") else "sur",
                 "systeme_source": "", "xyz_m": xyz, "pres_de": pres}
        else:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    m.update(nom=nom, type=type_)
    return m


def memes_coordonnees(a, b):
    """Meme endroit exactement (regle de Kainan, 06/12) : meme astre et memes
    lat/lon/altitude enregistrees, ou meme systeme et memes x/y/z."""
    if not a or not b or a.get("genre") != b.get("genre"):
        return False
    try:
        if a["genre"] == "astre":
            return (a["astre"] == b["astre"]
                    and all(math.isclose(float(a[k]), float(b[k]), rel_tol=0.0, abs_tol=1e-9)
                            for k in ("lat", "lon", "alt_m")))
        return (a["systeme"] == b["systeme"]
                and all(math.isclose(float(x), float(y), rel_tol=0.0, abs_tol=1e-6)
                        for x, y in zip(a["xyz_m"], b["xyz_m"])))
    except (KeyError, TypeError, ValueError):
        return False


class Marqueurs:
    """Liste des marqueurs perso et son fichier."""

    def __init__(self, chemin=None, journal=None):
        self.chemin = Path(chemin or FICHIER)
        self.journal = journal or (lambda _t: None)
        self.liste = []
        self.dernier_type = "cave"
        self.charger()

    # -------------------------------------------------- lecture / ecriture
    def charger(self):
        self.liste = []
        if not self.chemin.exists():
            return
        try:
            d = json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            # Fichier abime : mis de cote (rien n'est perdu), on repart a vide.
            secours = self.chemin.with_suffix(f".corrompu-{int(time.time())}.json")
            try:
                os.replace(self.chemin, secours)
            except OSError:
                pass
            self.journal(f"[STAR MAP] marqueurs illisibles ({e}) : mis de côté dans {secours.name}")
            return
        if not isinstance(d, dict):
            return
        if d.get("dernier_type") in NOM_TYPE:
            self.dernier_type = d["dernier_type"]
        self._autres = {k: v for k, v in d.items() if k not in ("version", "dernier_type", "marqueurs")}
        ignores = 0
        for m in d.get("marqueurs") or []:
            v = _valide(m)
            if v is None:
                ignores += 1
                self._ignores = getattr(self, "_ignores", []) + [m]
            else:
                self.liste.append(v)
        if ignores:
            self.journal(f"[STAR MAP] {ignores} marqueur(s) illisible(s) gardé(s) tels quels")

    def _sauver(self):
        """Ecriture sure (fichier temporaire puis remplacement). Les entrees
        illisibles du fichier sont recopiees telles quelles."""
        d = dict(getattr(self, "_autres", {}))
        d.update({"version": VERSION, "dernier_type": self.dernier_type,
                  "marqueurs": self.liste + list(getattr(self, "_ignores", []))})
        tmp = self.chemin.with_name(self.chemin.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.chemin)

    # -------------------------------------------------- operations
    def trouver(self, ident):
        return next((m for m in self.liste if m["id"] == ident), None)

    def meme_endroit(self, m):
        """Marqueur deja enregistre aux memes coordonnees exactes, ou None."""
        return next((r for r in self.liste if memes_coordonnees(r, m)), None)

    def ajouter_recu(self, recu, auteur="", maintenant=None):
        """Ajoute un marqueur recu (decoder_partage). Rend (marqueur, nouveau) :
        celui deja aux memes coordonnees s'il existe (rien n'est ecrit)."""
        deja = self.meme_endroit(recu)
        if deja is not None:
            return deja, False
        maintenant = (maintenant or datetime.now()).replace(microsecond=0)
        m = {k: v for k, v in recu.items() if k not in ("id", "cree", "partage_par", "partage_le")}
        m.update({"id": "m" + uuid.uuid4().hex[:12],
                  "nom": nettoyer_nom(recu.get("nom")) or self.nom_par_defaut(recu.get("type")),
                  "type": recu.get("type") if recu.get("type") in NOM_TYPE else "autre",
                  "cree": maintenant.isoformat(),
                  "partage_par": str(auteur or ""), "partage_le": maintenant.isoformat()})
        if _valide(m) is None:
            raise ValueError("marqueur recu invalide")
        self.liste.append(m)
        try:
            self._sauver()
        except OSError:
            self.liste.remove(m)
            raise
        return m, True

    def nom_par_defaut(self, type_, sauf=None):
        """« Cave 3 » : le type et le premier numero libre apres le nombre
        de marqueurs de ce type."""
        base = NOM_TYPE.get(type_, "Marqueur")
        pris = {m["nom"].casefold() for m in self.liste if m["id"] != sauf}
        n = sum(1 for m in self.liste if m["type"] == type_ and m["id"] != sauf) + 1
        while f"{base} {n}".casefold() in pris:
            n += 1
        return f"{base} {n}"

    def ajouter(self, position, nom, type_, maintenant=None):
        """Nouveau marqueur (position : position_du_point). Rend le marqueur ;
        OSError si le fichier ne peut pas etre ecrit (rien n'est garde)."""
        if position is None:
            raise ValueError("position impossible a enregistrer")
        type_ = type_ if type_ in NOM_TYPE else "autre"
        m = dict(position)
        m.update({"id": "m" + uuid.uuid4().hex[:12], "type": type_,
                  "nom": nettoyer_nom(nom) or self.nom_par_defaut(type_),
                  "cree": (maintenant or datetime.now()).replace(microsecond=0).isoformat()})
        avant = self.dernier_type
        self.liste.append(m)
        self.dernier_type = type_
        try:
            self._sauver()
        except OSError:
            self.liste.remove(m)
            self.dernier_type = avant
            raise
        return m

    def modifier(self, ident, nom, type_):
        """Renommer : nom et type ; la position ne change pas."""
        m = self.trouver(ident)
        if m is None:
            return None
        type_ = type_ if type_ in NOM_TYPE else m["type"]
        ancien = dict(m)
        m["type"] = type_
        m["nom"] = nettoyer_nom(nom) or self.nom_par_defaut(type_, sauf=ident)
        try:
            self._sauver()
        except OSError:
            m.clear()
            m.update(ancien)
            raise
        return m

    def supprimer(self, ident):
        m = self.trouver(ident)
        if m is None:
            return False
        i = self.liste.index(m)
        self.liste.remove(m)
        try:
            self._sauver()
        except OSError:
            self.liste.insert(i, m)
            raise
        return True

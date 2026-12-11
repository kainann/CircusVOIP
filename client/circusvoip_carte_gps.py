# -*- coding: utf-8 -*-
"""
circusvoip_carte_gps -- GPS de la Star Map (0.5)
================================================

Sans Qt. Decisions de Kainan (05/12/2026) :
  - le GPS est dans la Star Map : « Guider » dans la fiche d'un marqueur
    perso, d'un lieu du jeu ou d'une station ;
  - [ASTRE 10/12/2026] un ASTRE comme destination (bouton « ➤ » de la
    barre, choix A de Kainan) : « Quantum vers <astre> », fini a l'arrivee
    dans sa zone (sa ligne au HUD) ; pas de point precis, donc pas de
    boussole ;
  - une LISTE D'ETAPES : depuis microTech vers une grotte de Daymar,
    « Quantum vers Crusader », puis « Quantum vers Daymar », puis la
    boussole une fois en orbite. Arriver directement a Daymar n'est pas
    grave : les etapes depassees se cochent toutes seules ;
  - pour le saut vers l'astre de la cible : l'OM et le lieu (POI) les plus
    proches de la cible, a viser ;
  - autre systeme : la gateway, puis le saut ;
  - en orbite : la boussole, fleche liee a CamDir (haut = ou tu regardes),
    « Devant toi » sous DEVANT_DEG ; sans CamDir, nord en haut.

CamDir (releve du 05/12 a la surface de microTech, Circus OCR 0.1.7,
r_DisplayInfo 2 : N, NE, S, O retrouves a 2 degres pres, tete levee
+43, baissee -43) :
  - « CamDir: a b c » = angles en degres de la camera dans le repere de la
    ZONE de la ligne 1 (l'astre, si on est dehors ; le vaisseau sinon) ;
  - direction regardee = Rz(-c) . Ry(-b) . Rx(a) . (0, 1, 0) ; cette
    formule rend la direction en MIROIR est-ouest : son cap se lit avec
    est = haut ^ nord pour retrouver la boussole du casque ;
  - correction du 06/12 (Kainan : « ta boussole n'indique pas le bon
    sens ») : le cap VERS UN LIEU se calcule avec l'est vrai, nord ^ haut,
    cote des longitudes CROISSANTES de atan2(y, x), comme le cap de
    Star-Citizen-Navigation (Valalol, longitude = -atan2(X, Y), utilise en
    jeu pour trouver les grottes). Le lot du 05/12 avait retourne aussi le
    cap vers la cible : cible et regard etaient en miroir l'un de l'autre,
    d'ou une aiguille qui tournait a l'envers.
  - enregistrements continus du 06/12 : regard continu au passage des
    bascules d'angles (4,6 degres au plus entre deux lectures). Tour complet
    du Corsair en vol stationnaire au-dessus de Daymar (lat 18,9, 1277
    lectures) : le regard CamDir, lu dans le repere de DAYMAR, suit le nez
    du vaisseau (donne par le cercle que decrit le siege, rayon 28 m) a
    3,8 +- 0,7 degres pres sur 360 degres. CamDir est donc dans le repere de
    l'astre, meme dans un vaisseau (pas dans celui de la ligne 1), et la
    formule est verifiee loin de l'equateur, sur un 2e astre.
  - 09/12 (Kainan, captures et journal CAMDIR, vrai cap tire de la
    trajectoire) : la formule est juste, mais CamDir est donne dans le
    repere du SYSTEME SOLAIRE (fixe), pas dans celui de l'astre (qui
    tourne). Le regard doit donc etre tourne de la rotation de l'astre au
    meme instant (circusvoip_carte_rotation, global - centre =
    Rz(angle) . local) : c - angle. Verifie sur 5 captures (Daymar et
    Yela, matin et apres-midi) : ecart restant 0 a 10 degres ; dans le
    journal, le decalage suivait la rotation de Yela (3,3 degres/min).
    D'ou les « demi-tours » : Yela avait tourne de 180 degres de plus.
    Le releve du 06/12 sur Daymar (3,8 degres) etait la rotation du moment.
  - 09/12 soir (journal CAMDIR de Kainan, Yela, 57 lectures en ligne
    droite et 2 captures du HUD) : le miroir est-ouest ci-dessus etait
    faux. Il ne tombait juste qu'aux longitudes -90 et +90, ou se trouvaient
    les releves de Yela, et l'erreur grandissait ailleurs (19 degres a la
    longitude -79). Formule juste : Rz(c - rotation) . Ry(b) . Rx(a) .
    (0, 1, 0), cap lu avec l'est vrai, comme le cap vers la cible. Ecart au
    cap du HUD et a la trajectoire : -0,4 a +2,1 degres. L'elevation
    tombe a -2,5 et -0,1 degre en vol a plat.

Les etapes sont recalculees a chaque lecture depuis la position du joueur
(rien a retenir sinon celles deja faites, pour les montrer barrees).
"""

from __future__ import annotations

import math
import re
from collections import deque

import circusvoip_carte_donnees as cd
import circusvoip_carte_position as cp

ARRIVEE_M = 50.0            # « Arrivé » sous cette distance (marqueur perso)
ARRIVEE_POSE_M = 300.0      # avant-poste, ville : « Arrivé » sous 300 m
ARRIVEE_ORBITE_M = 5000.0   # OM, station en orbite : « Arrivé » sous 5 km
PRES_BALISE_M = 100e3       # a moins de 100 km de la balise visee : saut fait
BALISE_SOL_MAX_M = 300e3    # cible sans balise : lieu au sol si a moins de 300 km, sinon l'OM s'il est plus pres
# Balises quantiques (06/12, Kainan : « il faut indiquer qu'on peut quantum sur
# ce point ») : toutes les entrees de lieux_astres.json en ont une (avant-postes,
# villes, stations, OM). Les marqueurs perso (grottes, epaves) n'en ont pas.
AVEC_BALISE = ("ville", "site", "om", "orbite")
DEVANT_DEG = 10.0           # flèche « devant toi » sous cet écart (CamDir)
ROTATION_TEXTE = "rotation de l'astre en cours de mesure (lecture du HUD)"
PROCHE_ESPACE_M = 100e6     # cible dans l'espace : plus de saut quantique sous 100 000 km
REGION_RAYONS = 4.0         # voisinage d'un astre (comme le suivi de position)
LISSAGE = 0.35              # vitesse de rapprochement : moyenne glissante
# Direction de deplacement (sans CamDir). 06/12 : l'enregistrement de Kainan
# dans le Corsair pose pres de Daymar montre le vaisseau qui oscille de
# +-3 m sur place (x de -4076 a -4082 m toutes les ~6 s) : avec 3 m, la
# direction se retournait a chaque oscillation (« derriere toi » / « devant
# toi »). Il faut 20 m au sol dans le meme sens.
ROUTE_MIN_M = 20.0          # direction de deplacement : apres 20 m parcourus au sol
ROUTE_VALIDE_S = 15.0       # ... gardee 15 s apres la derniere mesure
POINTS_CARDINAUX = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")


# ----------------------------------------------------------------------
#  Positions (SolarSystem, metres)
# ----------------------------------------------------------------------
def centre_m(astre):
    a = cd.ASTRES[astre]
    return (a["x_gm"] * 1e9, a["y_gm"] * 1e9, 0.0)


def rayon_m(astre):
    return cd.ASTRES[astre]["rayon_km"] * 1000.0


def lieu_sys_m(l):
    return (l["x_gm"] * 1e9, l["y_gm"] * 1e9, l["z_gm"] * 1e9)


def nom_astre(n):
    return cd.ASTRES.get(n, {}).get("nom", n)


def etendue_region_m(planete):
    """Rayon de la region d'une planete : ses lunes comprises."""
    d = [math.dist(centre_m(planete), centre_m(l)) for l in cd.satellites(planete)]
    return max([REGION_RAYONS * rayon_m(planete)] + [x * 1.3 for x in d])


def cardinal(cap):
    return POINTS_CARDINAUX[int(((cap % 360) + 22.5) // 45) % 8]


# ----------------------------------------------------------------------
#  Cibles
# ----------------------------------------------------------------------
def cible_marqueur(r):
    """Marqueur perso (enregistrement du fichier)."""
    c = {"nom": r["nom"], "type": r.get("type"), "categorie": "perso", "systeme": r["systeme"]}
    if r["genre"] == "astre":
        c.update(genre="astre", astre=r["astre"], lat=r["lat"], lon=r["lon"], alt_m=r["alt_m"])
    else:
        c.update(genre="espace", xyz_m=tuple(r["xyz_m"]), station=False)
    return c


def cible_lieu(l, astre, om_ratio=1.0):
    """Lieu du jeu sur un astre (ville, avant-poste, station en orbite, OM)."""
    R = rayon_m(astre)
    if l.get("categorie") == "om":
        alt = (om_ratio - 1.0) * R
    else:
        alt = max(float(l.get("alt_km") or 0.0), 0.0) * 1000.0
    return {"nom": l["nom"], "categorie": l.get("categorie"), "genre": "astre", "astre": astre,
            "systeme": cd.ASTRES[astre]["systeme"], "lat": l["lat"], "lon": l["lon"], "alt_m": alt}


def cible_astre(astre):
    """[ASTRE 10/12/2026] L'astre lui-meme comme destination (genre
    « corps ») : on y saute, le guidage s'arrete dans sa zone."""
    return {"nom": nom_astre(astre), "categorie": "astre", "genre": "corps", "astre": astre,
            "systeme": cd.ASTRES[astre]["systeme"]}


def cible_lieu_systeme(l, systeme):
    """Station, gateway... rattachee a l'etoile : cible de saut quantique."""
    return {"nom": l["nom"], "categorie": l.get("categorie"), "genre": "espace", "systeme": systeme,
            "xyz_m": lieu_sys_m(l), "station": True}


# ----------------------------------------------------------------------
#  Ou est le joueur
# ----------------------------------------------------------------------
def ou_est(point):
    """{systeme, astre (dans sa zone ou son voisinage), dans_zone, planete
    (region), xyz (SolarSystem approche, ou None)} ; None si inconnu."""
    if not point or not point.get("systeme"):
        return None
    s = point["systeme"]
    if point["genre"] == "astre":
        A = point["astre"]
        return {"systeme": s, "astre": A, "dans_zone": True, "planete": cd.planete_de(A) or A,
                "xyz": centre_m(A)}
    xyz = tuple(point["xyz_m"])
    A = point.get("pres_de")
    planete = cd.planete_de(A) if A else None
    if planete is None:
        for p in cd.planetes(s):
            if math.dist(xyz, centre_m(p)) < etendue_region_m(p):
                planete = p
                break
    return {"systeme": s, "astre": A, "dans_zone": False, "planete": planete, "xyz": xyz}


def chemin_systemes(a, b):
    """[a, ..., b] par les gateways, ou None."""
    if a == b:
        return [a]
    vus, file = {a: None}, deque([a])
    while file:
        s = file.popleft()
        for l in cd.lieux_systeme(s):
            d = gateway_vers(l)
            if d and d not in vus:
                vus[d] = s
                if d == b:
                    out = [b]
                    while vus[out[-1]] is not None:
                        out.append(vus[out[-1]])
                    return out[::-1]
                file.append(d)
    return None


def gateway_vers(l):
    """Systeme (connu de la carte) ou mene une gateway, ou None."""
    if "gateway" not in str(l.get("libelle", "")).lower():
        return None
    mot = str(l.get("nom", "")).split(" ")[0]
    return mot if mot in cd.SYSTEMES else None


def gateway(systeme, vers):
    return next((l for l in cd.lieux_systeme(systeme) if gateway_vers(l) == vers), None)


# ----------------------------------------------------------------------
#  Visee : OM et lieu les plus proches de la cible
# ----------------------------------------------------------------------
def _sol(lat1, lon1, lat2, lon2, R):
    a, b = math.radians(lat1), math.radians(lat2)
    c = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(math.radians(lon1 - lon2))
    return math.acos(max(-1.0, min(1.0, c))) * R


def _xyz_local(lat, lon, r):
    return cd.vecteur(lat, lon, r)


def visees(cible, lieux):
    """[(nom, distance m)] : l'OM le plus proche et le lieu au sol le plus
    proche de la cible (sur son astre). La cible elle-meme si c'est un lieu
    du jeu."""
    A = cible["astre"]
    R = rayon_m(A)
    pts, om_ratio, _src = lieux.get(A, ([], 1.0, "")) if lieux else ([], 1.0, "")
    pos = _xyz_local(cible["lat"], cible["lon"], R + cible["alt_m"])
    om, poi = None, None
    for l in pts:
        if l.get("categorie") == "perso":
            continue
        if l.get("categorie") == "om":
            d = math.dist(pos, _xyz_local(l["lat"], l["lon"], R * om_ratio))
            if om is None or d < om[1]:
                om = (l["nom"], d)
        elif l.get("categorie") in ("ville", "site"):
            d = _sol(cible["lat"], cible["lon"], l["lat"], l["lon"], R)
            if poi is None or d < poi[1]:
                poi = (l["nom"], d)
    return [v for v in (om, poi) if v is not None]


def a_balise(cible):
    return cible.get("categorie") in AVEC_BALISE


def balise_proche(cible, lieux):
    """Cible sans balise quantique : (lieu cible_lieu, distance m a la cible)
    de la balise ou sauter (lieu au sol le plus proche, ou l'OM le plus
    proche si le lieu au sol est loin et l'OM plus pres), ou None."""
    A = cible["astre"]
    R = rayon_m(A)
    pts, om_ratio, _src = lieux.get(A, ([], 1.0, "")) if lieux else ([], 1.0, "")
    pos = _xyz_local(cible["lat"], cible["lon"], R + cible["alt_m"])
    om, sol = None, None
    for l in pts:
        cat = l.get("categorie")
        if cat == "om":
            d = math.dist(pos, _xyz_local(l["lat"], l["lon"], R * om_ratio))
            if om is None or d < om[1]:
                om = (l, d)
        elif cat in ("ville", "site"):
            d = _sol(cible["lat"], cible["lon"], l["lat"], l["lon"], R)
            if sol is None or d < sol[1]:
                sol = (l, d)
    choix = sol
    if sol is None or (sol[1] > BALISE_SOL_MAX_M and om is not None and om[1] < sol[1]):
        choix = om
    if choix is None:
        return None
    return cible_lieu(choix[0], A, om_ratio), choix[1]


def _local_m(p):
    return _xyz_local(p["lat"], p["lon"], rayon_m(p["astre"]) + p["alt_m"])


def arrivee_m(cible):
    cat = cible.get("categorie")
    if cat in ("ville", "site"):
        return ARRIVEE_POSE_M
    if cat in ("om", "orbite"):
        return ARRIVEE_ORBITE_M
    return ARRIVEE_M


def texte_visee(cible, lieux):
    v = visees(cible, lieux)
    if cible.get("categorie") in ("ville", "site", "om", "orbite"):
        return f"vise {cible['nom']} directement"
    if not v:
        return ""
    return "vise " + " ou ".join(f"{n} (à {cp.distance_texte(d)})" for n, d in v)


# ----------------------------------------------------------------------
#  Etapes
# ----------------------------------------------------------------------
def _etape(cle, texte, sous="", vise=None, genre="saut"):
    return {"cle": cle, "texte": texte, "sous": sous, "vise": vise, "genre": genre}


def _dist_txt(ou, xyz, rayon=0.0):
    """Distance du joueur a un point (a la surface d'un astre de ce rayon)."""
    if ou is None or ou.get("xyz") is None:
        return ""
    return cp.distance_texte(max(0.0, math.dist(ou["xyz"], xyz) - rayon))


def etapes(point, cible, lieux=None):
    """Etapes restantes depuis la position du joueur ; la premiere est en
    cours. Chacune : cle, texte, sous (detail), vise (ce que montre le trait
    de la carte : ("astre", nom), ("lieu_sys", nom) ou ("cible",)), genre
    ("saut", "boussole", "vol", "attente")."""
    ou = ou_est(point)
    if point is None:
        return [_etape("attente", "En attente de ta position", "lecture du HUD", genre="attente")]
    if ou is None:
        return [_etape("systeme", "Système inconnu : touche Stanton, Pyro ou Nyx sur la carte",
                       genre="attente")]
    out = []
    s_c = cible["systeme"]
    ici = ou
    if ou["systeme"] != s_c:
        route = chemin_systemes(ou["systeme"], s_c)
        if route is None:
            return [_etape("route", f"Pas de route connue vers {s_c}", genre="attente")]
        for a, b in zip(route, route[1:]):
            g = gateway(a, b)
            sous = _dist_txt(ici, lieu_sys_m(g)) if ici is not None and g else ""
            out.append(_etape(f"gw:{a}>{b}", f"Quantum vers {g['nom'] if g else b + ' Gateway'}",
                              sous, ("lieu_sys", g["nom"]) if g else None))
            out.append(_etape(f"saut:{b}", f"Saute vers {b}", "par le trou de ver", None))
            ici = None                       # apres le saut : position pas encore connue
    if cible["genre"] == "corps":
        # [ASTRE 10/12/2026] Vers un astre : la planete d'abord s'il s'agit
        # d'une lune et qu'on n'est pas dans sa region, puis l'astre. Fini
        # quand on est dans SA zone (une lune de la cible ne compte pas).
        A = cible["astre"]
        P = cd.planete_de(A) or A
        if ici is not None and ici["dans_zone"] and ici["astre"] == A:
            return [_etape(f"a:{A}", f"Tu es sur {nom_astre(A)}", "", ("astre", A), "fin")]
        if P != A and not (ici is not None and ici["planete"] == P):
            out.append(_etape(f"q:{P}", f"Quantum vers {nom_astre(P)}",
                              _dist_txt(ici, centre_m(P), rayon_m(P)), ("astre", P)))
            d_pa = max(0.0, math.dist(centre_m(P), centre_m(A)) - rayon_m(A))
            d_txt = f"{cp.distance_texte(d_pa)} depuis {nom_astre(P)}"
        else:
            d_txt = _dist_txt(ici, centre_m(A), rayon_m(A))
        out.append(_etape(f"q:{A}", f"Quantum vers {nom_astre(A)}", d_txt, ("astre", A)))
        return out
    if cible["genre"] == "astre":
        A = cible["astre"]
        P = cd.planete_de(A) or A
        sur_A = ici is not None and ici["astre"] == A
        if P != A and not sur_A and not (ici is not None and ici["planete"] == P):
            out.append(_etape(f"q:{P}", f"Quantum vers {nom_astre(P)}",
                              _dist_txt(ici, centre_m(P), rayon_m(P)), ("astre", P)))
        # 06/12 : saut quantique directement sur la balise (la cible si elle
        # en a une, sinon la balise la plus proche), puis l'approche.
        if a_balise(cible):
            balise, d_bc = cible, 0.0
        else:
            bp = balise_proche(cible, lieux)
            balise, d_bc = bp if bp is not None else (None, None)
        sur_place = False
        if point.get("genre") == "astre" and point.get("astre") == A:
            # [BALISE 09/12/2026] Kainan : arrive en orbite d'Arial, le GPS
            # l'envoyait sur Coven (a 264 km de la cible) alors qu'il en
            # etait peut-etre plus pres ; puis, en quittant Coven vers la
            # cible, « Quantum vers Coven » revenait des 100 km depasses.
            # Le saut vers la balise n'a de sens que s'il rapproche : il est
            # fait (ou inutile) des que le joueur est a moins de
            # (balise -> cible) + PRES_BALISE_M de la cible. Ca comprend
            # l'ancienne regle (a moins de 100 km de la balise, inegalite
            # triangulaire) et ne revient plus en s'approchant de la cible.
            p = _local_m(point)
            d_pc = math.dist(p, _local_m(cible))
            sur_place = d_pc < PRES_BALISE_M
            if balise is not None:
                d_bc3 = math.dist(_local_m(balise), _local_m(cible))
                sur_place = (sur_place or d_pc <= d_bc3 + PRES_BALISE_M
                             or math.dist(p, _local_m(balise)) < PRES_BALISE_M)
        # 06/12 (Kainan : « le parcours est incorrect, il manque Daymar ») :
        # les balises au sol et les OM d'un astre ne se visent qu'une fois
        # pres de lui. Hors de sa zone : d'abord « Quantum vers <astre> ».
        # Seules les stations en orbite (Everus Harbor...) se visent de loin.
        station = balise is not None and balise.get("categorie") == "orbite"
        if not sur_A and not station and (balise is None or not sur_place):
            if out and out[-1]["cle"] == f"q:{P}":
                # apres le saut vers la planete : distance depuis elle
                d_pa = max(0.0, math.dist(centre_m(P), centre_m(A)) - rayon_m(A))
                d_txt = f"{cp.distance_texte(d_pa)} depuis {nom_astre(P)}"
            else:
                d_txt = _dist_txt(ici, centre_m(A), rayon_m(A))
            out.append(_etape(f"q:{A}", f"Quantum vers {nom_astre(A)}", d_txt, ("astre", A)))
        if balise is not None and not sur_place:
            sous = []
            if station and not sur_A:
                sous.append(_dist_txt(ici, centre_m(A), rayon_m(A)))
            if balise is not cible:
                sous.append(f"à {cp.distance_texte(d_bc)} de {cible['nom']}")
            if not station:
                sous.append(f"marqueur rouge (caché) : passe par un autre OM de {nom_astre(A)}")
            vise = (("point", balise) if sur_A else ("astre", A))
            out.append(_etape(f"qb:{balise['nom']}", f"Quantum vers {balise['nom']}",
                              " · ".join(x for x in sous if x), vise))
        if a_balise(cible) and cible.get("categorie") in ("ville", "site"):
            out.append(_etape(f"p:{cible['nom']}", f"Pose-toi à {cible['nom']}", "", ("cible",), "pose"))
        elif a_balise(cible):
            out.append(_etape(f"v:{cible['nom']}", f"Rejoins {cible['nom']}", "", ("cible",), "vol"))
        else:
            out.append(_etape(f"b:{A}", f"Suis la boussole jusqu'à {cible['nom']}", "",
                              ("cible",), "boussole"))
        return out
    # cible dans l'espace
    xyz = cible["xyz_m"]
    loin = ici is None or ici.get("xyz") is None or math.dist(ici["xyz"], xyz) > PROCHE_ESPACE_M
    if loin:
        if cible.get("station"):
            out.append(_etape(f"q:{cible['nom']}", f"Quantum vers {cible['nom']}",
                              _dist_txt(ici, xyz), ("lieu_sys", cible["nom"])))
        else:
            nom, d = cp.proche_dans_espace(s_c, xyz)
            if nom is not None:
                vise = ("astre", nom) if nom in cd.ASTRES else ("lieu_sys", nom)
                out.append(_etape(f"q:{nom}", f"Quantum vers {nom_astre(nom)}",
                                  f"le marqueur est à {cp.distance_texte(d)} de là", vise))
    out.append(_etape(f"v:{cible['nom']}", f"Vole jusqu'à {cible['nom']}", "", ("cible",), "vol"))
    return out


# ----------------------------------------------------------------------
#  Boussole (sur l'astre de la cible)
# ----------------------------------------------------------------------
def _norm(v):
    l = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / l for c in v)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def repere(lat, lon, camdir=False):
    """(haut, nord, est) au sol, dans le repere de l'astre. est = nord ^ haut
    (longitudes croissantes) ; camdir=True : son oppose, pour lire le cap
    d'une direction donnee par la formule de CamDir (cf. tete du module)."""
    u = _norm(cd.vecteur(lat, lon, 1.0))
    z = (0.0, 0.0, 1.0)
    k = _dot(z, u)
    n = _norm(tuple(z[i] - k * u[i] for i in range(3)))
    if abs(k) > 0.999999:                       # au pole : nord indefini
        n = (1.0, 0.0, 0.0)
    e = _norm((n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]))
    if camdir:
        e = (-e[0], -e[1], -e[2])
    return u, n, e


def cap_vers(lat1, lon1, lat2, lon2):
    """Cap initial (degres, 0 = nord, 90 = est du jeu) du chemin le plus
    court, comme la boussole du casque."""
    p = cd.vecteur(lat1, lon1, 1.0)
    c = cd.vecteur(lat2, lon2, 1.0)
    d = tuple(c[i] - p[i] for i in range(3))
    _u, n, e = repere(lat1, lon1)
    return math.degrees(math.atan2(_dot(d, e), _dot(d, n))) % 360.0


def regard_camdir(a, b, c, lat, lon, rotation=0.0):
    """(cap, elevation) en degres de la direction regardee, a partir de
    CamDir (repere du systeme solaire, a pied comme dans un vaisseau) et de
    la rotation de l'astre au meme instant (degres, cf. tete du module).

    [CAMDIR 09/12/2026] Rz(c - rotation) . Ry(b) . Rx(a) . (0, 1, 0), cap lu
    avec l'est vrai. L'ancienne formule (Rz(-c) . Ry(-b), est inverse)
    n'etait juste qu'aux longitudes -90 et +90 : ailleurs l'erreur
    grandissait avec l'ecart de longitude (19 degres a la longitude -79 de
    Yela)."""
    ra, rb, rc = (math.radians(x) for x in (a, b, c - rotation))
    # (0,1,0) -> Rx(a) -> Ry(b) -> Rz(c - rotation)
    v = (0.0, math.cos(ra), math.sin(ra))
    v = (v[0] * math.cos(rb) + v[2] * math.sin(rb), v[1], -v[0] * math.sin(rb) + v[2] * math.cos(rb))
    v = (v[0] * math.cos(rc) - v[1] * math.sin(rc), v[0] * math.sin(rc) + v[1] * math.cos(rc), v[2])
    u, n, e = repere(lat, lon)
    cap = math.degrees(math.atan2(_dot(v, e), _dot(v, n))) % 360.0
    elev = math.degrees(math.asin(max(-1.0, min(1.0, _dot(v, u)))))
    return cap, elev


def ecart(cap, regard):
    """Angle (-180..180) dont tourner depuis le regard ; > 0 : a droite."""
    return (cap - regard + 540.0) % 360.0 - 180.0


def consigne(cap, regard):
    """« ↑ Devant toi », « ↗ 25° à droite », « ↖ 40° à gauche », « ↓ Derrière toi »."""
    d = ecart(cap, regard)
    if abs(d) <= DEVANT_DEG:
        return "↑ Devant toi"
    if abs(d) >= 150:
        return "↓ Derrière toi"
    return f"{'↗' if d > 0 else '↖'} {abs(d):.0f}° à {'droite' if d > 0 else 'gauche'}"


def mesure(point, cible):
    """Distance (m), cap (deg), denivele (m), distance au sol (m) du joueur
    a la cible, ou None si on ne peut pas la calculer."""
    if point is None or point.get("systeme") != cible["systeme"]:
        return None
    if cible["genre"] == "corps":
        # [ASTRE 10/12/2026] distance a la surface ; 0 une fois dans sa zone
        A = cible["astre"]
        if point.get("genre") == "astre" and point.get("astre") == A:
            return {"distance": 0.0, "cap": None, "denivele": None, "sol": None}
        ou = ou_est(point)
        if ou and ou.get("xyz") is not None:
            return {"distance": max(0.0, math.dist(ou["xyz"], centre_m(A)) - rayon_m(A)),
                    "cap": None, "denivele": None, "sol": None}
        return None
    if cible["genre"] == "astre":
        A = cible["astre"]
        R = rayon_m(A)
        if point["genre"] == "astre" and point["astre"] == A:
            p = _xyz_local(point["lat"], point["lon"], R + point["alt_m"])
            c = _xyz_local(cible["lat"], cible["lon"], R + cible["alt_m"])
            return {"distance": math.dist(p, c),
                    "sol": _sol(point["lat"], point["lon"], cible["lat"], cible["lon"], R),
                    "cap": cap_vers(point["lat"], point["lon"], cible["lat"], cible["lon"]),
                    "denivele": cible["alt_m"] - point["alt_m"]}
        ou = ou_est(point)
        if ou and ou.get("xyz") is not None:
            return {"distance": max(0.0, math.dist(ou["xyz"], centre_m(A)) - R), "cap": None,
                    "denivele": None, "sol": None}
        return None
    ou = ou_est(point)
    if ou and ou.get("xyz") is not None:
        return {"distance": math.dist(ou["xyz"], cible["xyz_m"]), "cap": None, "denivele": None,
                "sol": None}
    return None


# ----------------------------------------------------------------------
#  Suivi d'un guidage
# ----------------------------------------------------------------------
class Guidage:
    """Une cible et ce qu'on a deja fait. maj(point) rend l'etat a afficher."""

    def __init__(self, cible, point=None):
        self.cible = cible
        self.faites = []                    # [(cle, texte)] dans l'ordre
        self._prec = None
        self._d_prec = None
        self.vitesse = None                 # m/s de rapprochement (lissee)
        self._etape = None                  # etape en cours : la vitesse repart a zero quand elle change
        self._ancre = None                  # (astre, lat, lon) du dernier pas mesure
        self._route = None                  # (cap de marche, instant)
        # 06/12 : plus de ligne « Départ » (Kainan : « le terme départ ne veut
        # rien dire et ne sert à rien »).

    def maj(self, point, lieux=None, ts=None):
        R = etapes(point, self.cible, lieux)
        stable = R[0]["genre"] != "attente"
        if stable:
            cles = {e["cle"] for e in R}
            # une etape revenue (demi-tour) n'est plus faite
            self.faites = [f for f in self.faites if f[0] not in cles]
            for e in self._prec or []:
                if e["cle"] not in cles and all(f[0] != e["cle"] for f in self.faites):
                    self.faites.append((e["cle"], e["texte"]))
            self._prec = R
        m = mesure(point, self.cible)
        mode = R[0]["genre"]
        cle = (R[0]["cle"], m is not None and m["cap"] is not None)
        if cle != self._etape:              # autre etape, ou autre facon de mesurer
            self._etape = cle
            self._d_prec = None
            self.vitesse = None
        if m is not None and ts is not None:
            if self._d_prec is not None and ts > self._d_prec[1]:
                v = (self._d_prec[0] - m["distance"]) / (ts - self._d_prec[1])
                self.vitesse = v if self.vitesse is None else self.vitesse + LISSAGE * (v - self.vitesse)
            if self._d_prec is None or ts > self._d_prec[1]:
                self._d_prec = (m["distance"], ts)
        route = self._direction_de_marche(point, ts)
        arrive = ((m is not None and mode in ("boussole", "vol", "pose")
                   and m["distance"] < arrivee_m(self.cible))
                  or mode == "fin")             # 10/12 : astre atteint (cible « corps »)
        eta = None
        if m is not None and self.vitesse is not None and self.vitesse > 0.5 and not arrive:
            eta = m["distance"] / self.vitesse
        return {"etapes": R, "faites": list(self.faites), "mode": "arrive" if arrive else mode,
                "mesure": m, "vitesse": self.vitesse, "eta": eta, "vise": R[0]["vise"],
                "route": route}

    def _direction_de_marche(self, point, ts):
        """Cap du deplacement sur l'astre (a defaut de CamDir) : mesure apres
        ROUTE_MIN_M parcourus, oublie ROUTE_VALIDE_S apres le dernier pas."""
        if not point or point.get("genre") != "astre" or ts is None:
            self._ancre = None
            return None
        ici = (point["astre"], point["lat"], point["lon"])
        a = self._ancre
        if a is None or a[0] != ici[0]:
            self._ancre = ici
        elif _sol(a[1], a[2], ici[1], ici[2], rayon_m(ici[0])) >= ROUTE_MIN_M:
            self._route = (cap_vers(a[1], a[2], ici[1], ici[2]), ts)
            self._ancre = ici
        if self._route is not None and ts - self._route[1] <= ROUTE_VALIDE_S:
            return self._route[0]
        return None


def duree_texte(s):
    s = int(round(s))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{round(s / 60)} min"
    return f"{s // 3600} h {round((s % 3600) / 60):02d}"


_RE_LIGNE_HUD = re.compile(
    r"Zone\s*:\s*(?P<nom>.+?)\s+Pos\s*:\s*"
    r"(?P<x>-?\d+(?:\.\d+)?)\s*(?P<ux>k?m)\s+"
    r"(?P<y>-?\d+(?:\.\d+)?)\s*(?P<uy>k?m)\s+"
    r"(?P<z>-?\d+(?:\.\d+)?)\s*(?P<uz>k?m)", re.IGNORECASE)


def _ligne_depuis_texte(texte):
    """[10/12/2026] Ligne du HUD -> {container_name, container_id, x, y, z}
    (metres), ou None. Le nom perd sa parenthese (« (Planters Claim) ») et
    son identifiant d'instance (12 chiffres et plus, rendu a part)."""
    m = _RE_LIGNE_HUD.search(str(texte or ""))
    if not m:
        return None
    nom = re.sub(r"\s*\([^)]*\)\s*", " ", m.group("nom")).strip()
    cid = None
    mi = re.match(r"^(.*?)[\s_]+(\d{10,})$", nom)
    if mi:
        nom, cid = mi.group(1).strip(), mi.group(2)
    if not nom:
        return None
    k = {"km": 1000.0, "m": 1.0}
    try:
        xyz = [float(m.group(a)) * k[m.group("u" + a).lower()] for a in "xyz"]
    except (KeyError, ValueError):
        return None
    return {"container_name": nom, "container_id": cid or f"name:{nom.lower()}",
            "x": xyz[0], "y": xyz[1], "z": xyz[2]}


# ----------------------------------------------------------------------
#  Lecture de CamDir (Circus OCR 0.1.7+, voie « camdir »)
# ----------------------------------------------------------------------
class LecteurCamDir:
    """Abonnement a la voie « camdir » de Circus OCR, pendant la boussole
    seulement. Fil a part ; derniere() rend (a, b, c, instant monotonic)
    de la derniere lecture sure, ou None.

    appel(methode, chemin, corps=None, timeout=...) -> (code, json) : celui
    de circusvoip_ocr_service (meme adresse que le client). Circus OCR
    n'est pas modifie : une voie absente (version ancienne) rend le
    lecteur « indisponible », sans autre effet."""

    CADENCE_S = 0.2
    BATTEMENT_S = 10.0
    # 06/12 : aussi les lignes 1 a 4 (zone du joueur, astre, SolarSystem,
    # Root : enregistrement de Kainan, 784 lectures). La carte y prend la
    # chaine des zones 5 fois par seconde, au lieu de /hierarchy toutes les 2 s.
    VOIES = ["line-1", "line-2", "line-3", "line-4", "camdir"]

    def __init__(self, appel, journal=None, client=None):
        import os
        import threading
        self._appel = appel
        self._journal = journal or (lambda _t: None)
        self.client = client or f"circusvoip-starmap-{os.getpid()}"
        self._stop = threading.Event()
        self._fil = None
        self._derniere = None
        self._chaine = None                 # (hier, instant monotonic, ts de Circus OCR)
        self._voies = None                  # voies acceptees par le service
        self.indisponible = None            # texte si la voie n'existe pas
        self._threading = threading

    def actif(self):
        return self._fil is not None and self._fil.is_alive()

    def demarrer(self):
        if self.actif() or self.indisponible:
            return
        self._stop.clear()
        self._fil = self._threading.Thread(target=self._boucle, name="starmap-camdir", daemon=True)
        self._fil.start()

    def arreter(self):
        if self._fil is None:
            return
        self._stop.set()
        self._fil = None
        self._derniere = None
        self._chaine = None

    def derniere(self):
        return self._derniere

    def chaine(self):
        """(hier, instant monotonic, ts) de la derniere chaine lue sur les
        lignes 1 a 4, au format de /hierarchy, ou None."""
        return self._chaine

    @staticmethod
    def chaine_des_lignes(par_ligne):
        """Lignes 1 a 4 -> {"chain": [...], "system": {...}} comme /hierarchy,
        ou None si la ligne 1 n'est pas lue."""
        chaine, systeme = [], None
        for i in range(1, 5):
            r = par_ligne.get(f"line-{i}")
            if not isinstance(r, dict) or r.get("state") != "detected":
                break
            p = r.get("parsed") or {}
            nom = p.get("container_name") or p.get("zone") or p.get("displayinfo_name")
            if not nom or not all(isinstance(p.get(k), (int, float)) for k in "xyz"):
                # [10/12/2026] Ligne non decodee par Circus OCR : relue ici
                # depuis son texte (« Zone: sector_ht_a_desert_001 (Planters
                # Claim) Pos: 175.7966km ... » : la parenthese du nom du
                # lieu la faisait rejeter, la chaine s'arretait au vaisseau).
                p = _ligne_depuis_texte(r.get("text"))
                if p is None:
                    break
                nom = p["container_name"]
            niveau = {"name": str(nom), "container_name": str(nom),
                      "container_id": p.get("container_id"),
                      "x": float(p["x"]), "y": float(p["y"]), "z": float(p["z"])}
            bas = str(nom).lower()
            if bas.startswith("root"):
                break
            if bas.startswith("solarsystem"):
                systeme = niveau
                break
            chaine.append(niveau)
        if not chaine:
            return None
        if systeme is None and not any(cd._astre_de_zone(n["name"].lower())[1] for n in chaine):
            # [10/12/2026] Chaine coupee avant l'astre et SolarSystem (ligne
            # illisible, ou plus de 4 niveaux) : elle ne placerait pas le
            # joueur ; None laisse /hierarchy (chaine complete) prendre le relais.
            return None
        return {"chain": chaine, "system": systeme}

    def _abonner(self):
        for voies in (self.VOIES, ["camdir"], ["line-1", "camdir"]):
            code, _r = self._appel("POST", "/subscriptions",
                                   {"clientId": self.client, "lineIds": voies, "maxHz": 5},
                                   timeout=2.0)
            if code == 200:
                self._voies = voies
                return True
            if code is None:
                return False
        self.indisponible = "voie camdir absente (Circus OCR 0.1.7 ou plus recent requis)"
        self._journal(f"[STAR MAP] CamDir : {self.indisponible}")
        return False

    def _boucle(self):
        import time as _t
        abonne = False
        battement = 0.0
        try:
            while not self._stop.is_set():
                maintenant = _t.monotonic()
                if not abonne:
                    abonne = self._abonner()
                    battement = maintenant
                    if not abonne:
                        if self.indisponible:
                            return
                        self._stop.wait(2.0)
                        continue
                elif maintenant - battement > self.BATTEMENT_S:
                    battement = maintenant
                    code, _r = self._appel("POST", f"/subscriptions/{self.client}/heartbeat",
                                           timeout=1.0)
                    if code != 200:
                        abonne = False
                        continue
                code, rep = self._appel("GET", "/broker/latest?lineIds=" + ",".join(self._voies or ["camdir"]),
                                        timeout=1.0)
                if code == 200 and isinstance(rep, dict):
                    par_ligne = {str(it.get("lineId")): it.get("result")
                                 for it in rep.get("latest") or [] if isinstance(it, dict)}
                    r1 = par_ligne.get("line-1") or {}
                    ts1 = r1.get("ts") if isinstance(r1, dict) else None
                    if ts1 is None and isinstance(r1, dict):   # pas d'horodatage : le contenu
                        ts1 = repr([(par_ligne.get(f"line-{i}") or {}).get("parsed") for i in range(1, 5)])
                    if ts1 is not None and (self._chaine is None or self._chaine[2] != ts1):
                        hier = self.chaine_des_lignes(par_ligne)
                        if hier is not None:
                            self._chaine = (hier, _t.monotonic(), ts1)
                    for it in rep.get("latest") or []:
                        if not isinstance(it, dict) or it.get("lineId") != "camdir":
                            continue
                        r = it.get("result") or {}
                        cam = r.get("camdir") if isinstance(r, dict) else None
                        if (isinstance(cam, dict) and r.get("state") == "detected"
                                and all(isinstance(cam.get(k), (int, float)) for k in "abc")):
                            cle = (cam["a"], cam["b"], cam["c"], r.get("ts"))
                            if self._derniere is None or self._derniere[4] != cle[3]:
                                self._derniere = (float(cam["a"]), float(cam["b"]),
                                                  float(cam["c"]), _t.monotonic(), cle[3])
                self._stop.wait(self.CADENCE_S)
        finally:
            if abonne:
                self._appel("DELETE", f"/subscriptions/{self.client}", timeout=1.0)

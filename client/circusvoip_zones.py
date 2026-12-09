# -*- coding: utf-8 -*-
"""
circusvoip_zones -- zones et positions du HUD de Star Citizen (0.5)
====================================================================

Ce qui reste de l'ancien module OCR une fois la lecture de l'ecran confiee
a Circus OCR (firesstones) : tout ce qui ne lit pas l'ecran.

  - Parseur du texte du HUD (parse_coords) : Circus OCR rend le texte lu,
    le client le repasse ici pour que tous les joueurs obtiennent les memes
    container_id et noms de zone. Listes de zones connues, correction des
    noms abimes par l'OCR, nom lisible (pretty_container_name).
  - Proximite : distance, volume (compute_proximity_volume), attenuation
    verticale dans les vaisseaux (is_ship_zone, VERTICAL_WEIGHT_FACTOR).
  - Filtres de containers : are_containers_similar, _is_sticky_zone_variant,
    lieux a echo (is_cave_container, is_big_hangar, is_echo_container).
  - Capture d'ecran (capture_region, capture_with_backoff, list_monitors,
    get_screen_resolution, auto_ocr_zone) : scan du casque et image jointe
    au compte rendu de l'app Urgence. Le masque DisplayInfo est cache
    pendant la capture (set_capture_callbacks).

Dependances : re (parseur) ; mss, numpy, opencv-python pour la capture,
charges a la premiere capture seulement.
"""

from __future__ import annotations

from typing import Callable, Optional


# ======================================================================
# Constantes (rendues publiques pour cohérence avec applis utilisatrices)
# ======================================================================

RADIUS_TRIGGER  = 5.0    # metres : seuil "tres proche" (audible 100%)
AUDIBLE_RANGE_M = 30.0   # metres : portee max audible en proximite


# ======================================================================
# Logging
# ======================================================================

_logger: Callable[[str], None] = lambda line: None  # silent par defaut

def set_logger(fn: Callable[[str], None]) -> None:
    """Branche un callback de log. Recoit une ligne par evenement notable
    (zones corrigees, capture impossible, etc.). Si non appele, le module
    est silencieux."""
    global _logger
    _logger = fn


# ======================================================================
# Moniteurs et zones
# ======================================================================

def list_monitors() -> list[dict]:
    """Retourne la liste des moniteurs vus par mss.

    Chaque dict : {"left": int, "top": int, "width": int, "height": int}
    en COORDONNEES PHYSIQUES (pixels reels). L'ecran 0 (mss[0]) est ignore
    car c'est l'union de tous les ecrans, on retourne uniquement les ecrans
    individuels (mss[1:]).

    Note : l'application appelante doit etre DPI-aware pour avoir les bons
    pixels physiques (Windows : SetProcessDpiAwarenessContext(-4) avant tout
    import Qt/Tk)."""
    try:
        import mss
        with mss.mss() as sct:
            # monitors[0] = bounding box globale (tous ecrans)
            # monitors[1..N] = ecrans individuels
            return list(sct.monitors[1:])
    except Exception:
        # Fallback : un faux ecran 1920x1080 a (0,0)
        return [{"left": 0, "top": 0, "width": 1920, "height": 1080}]


def _get_screen_resolution() -> tuple[int, int]:
    """Retourne (width, height) du moniteur principal en pixels physiques.
    Helper interne pour auto_ocr_zone."""
    try:
        import mss
        with mss.mss() as sct:
            mon = sct.monitors[1]
            return mon["width"], mon["height"]
    except Exception:
        return 1920, 1080


def get_screen_resolution() -> tuple[int, int]:
    """Alias public de _get_screen_resolution. Retourne (width, height)
    du moniteur principal en pixels physiques."""
    return _get_screen_resolution()


def auto_ocr_zone(monitor: Optional[dict] = None) -> dict:
    """Calcule une zone de capture HUD par defaut sur le moniteur donne
    (ou ecran principal si None). Retourne un dict mss-compatible :
    {"left": int, "top": int, "width": int, "height": int, "gamma": float}
    en pixels physiques. La cle "gamma" est une valeur de pre-traitement
    (entre 0.3 et 0.5) que le pipeline OCR utilise.

    L'heuristique se base sur les ratios HUD courants (en haut a droite
    de l'ecran) et a ete ajustee empiriquement sur 1920x1080, 2560x1440,
    3440x1440 ultrawide, 3840x2160."""
    if monitor is None:
        sw, sh = _get_screen_resolution()
        mon_left = 0
        mon_top = 0
    else:
        sw = monitor["width"]
        sh = monitor["height"]
        mon_left = monitor["left"]
        mon_top = monitor["top"]

    aspect_ratio = sw / sh if sh > 0 else 16 / 9
    is_ultrawide = aspect_ratio > 2.0  # 21:9 ~= 2.33, 32:9 ~= 3.55

    if sh >= 1800:
        # 4K et au-dela : formule relative.
        # 0.307 = 1179 px en 4K (3840) → ajuste suite a retour utilisateur
        # 12/05/2026 (Kainan), qui a mesure pile la largeur de la ligne
        # "Zone: ... Pos : ..." du DisplayInfo SC. Avant : 0.35 = 1344 px,
        # mais ca debordait a gauche du HUD reel (le masque DisplayInfo
        # qui s'aligne sur la zone OCR depassait visuellement).
        # Marge de securite : si l'OCR rate des parses, remonter a 0.32.
        width = int(sw * 0.307)
        height = int(sh * 0.0135)   # ~29 px en 4K
    elif sh >= 1300:
        # 1440p : QHD 2560x1440 (16:9) OU ultrawide 3440x1440 (21:9)
        if is_ultrawide:
            # Ultrawide 21:9 (3440x1440) : zone manuelle 23.7% qui marche
            width = int(sw * 0.237)
        else:
            # QHD 16:9 classique (2560x1440)
            width = int(sw * 0.288)
        height = 18
    else:
        # 1080p et moins
        if is_ultrawide:
            width = int(sw * 0.237)
        else:
            width = int(sw * 0.35)
        height = 16  # 1 ligne + interligne, 2e ligne exclue

    top = mon_top                    # colle en haut
    left = mon_left + sw - width     # colle au bord droit (pas de marge)

    # Gamma du pretraitement : 0.3 pour 4K+ (testé OK), 0.5 sinon (plus doux)
    gamma = 0.3 if (sw >= 3000 or sh >= 1800) else 0.5

    return {
        "left":   left,
        "top":    top,
        "width":  width,
        "height": height,
        "gamma":  gamma,
    }



# ======================================================================
# Bloc parsing OCR (extrait du client1, autonome)
# ======================================================================
import re

def _normalize_zone_name(zone_name: str) -> str:
    """
    Normalise le nom de zone pour que 2 joueurs au meme endroit
    aient la meme valeur malgre les variations OCR.

    Exemples :
      "Levski all-001"        -> "levski"
      "levski all-9001"       -> "levski"
      "levski_all-001"        -> "levski"
      "tevski all-001"        -> "levski"  (OCR: t -> l)
      "ievski"                -> "levski"  (OCR: i -> l)
      "llevski"               -> "levski"  (OCR: double l)
      "levskit"               -> "levski"  (OCR: t parasite)
      "evski"                 -> "levski"  (OCR: 1ere lettre tombee)
      "area18 all-003"        -> "area18"
      "porttressler all-001"  -> "porttressler"
      "ruin_station all-002"  -> "ruin_station"
    """
    if not zone_name:
        return ""
    # Lowercase
    name = zone_name.lower()
    # Enlever tout a partir de "all-" (variante OCR : all-001, all-901, all-9001...)
    name = re.sub(r"\s*[_\s]?\s*all[-_\s]+\d+.*$", "", name)
    # Nettoyer les espaces/underscores en fin
    name = name.strip().rstrip("_ ")
    # Remplacer espaces par underscore pour la comparaison
    name = re.sub(r"\s+", "_", name)
    # Enlever les underscores suivis de 1-2 caracteres en fin
    # (OCR parasite type "levski_l" ou "levski_a")
    name = re.sub(r"_[a-z]{1,2}$", "", name)

    # ---- Correction OCR : zones connues ----
    # On compare contre une liste de noms canoniques et on accepte les
    # variantes proches (caracteres OCR-confondus : l<->t<->i<->1, o<->0, etc.)
    name = _correct_ocr_zone(name)
    return name


# Mapping de caracteres OCR-confondus (erreurs frequentes de lecture)
_OCR_CHAR_EQUIV = {
    "l": "lti1|!",
    "i": "ilt1|!",
    "o": "o0",
    "s": "s5",
    "e": "ec",  # parfois e lu comme c
    "v": "vy",
    "a": "a4",
    # m <-> n : confusion observee 16/07/2026 dans le log positions du VPS
    # (session hugo) : "misc_prospector" lu "nisc_prospeceot", "nisc_progector",
    # "nisc_probector", "ni5g_probpector"... — 7 lectures distinctes commencant
    # par "nisc"/"ni5g" ont fui vers le serveur (cids name: divergents ->
    # micro-coupures VOIP). Rejeu du matcher sur le corpus : m<->n rattrape
    # 6 des 13 fuites observees (distance passe de 3 a 2 = seuil).
    # Controle collisions intra-whitelist avant/apres (383 zones) : UNE seule
    # paire nouvelle, hangar_xlfront_distributioncenter <->
    # hangar_mediumtop_distributioncenter a distance 7 = seuil 7 (noms 33+
    # chars, meme batiment, match exact prioritaire) — risque negligeable.
    "m": "mn",
    # 2 <-> z : confusion observee 07/05/2026 sur "pyro2" lu "pyroz" en boucle
    # (HUD Pyro avec petit rendu, l'OCR voit z au lieu du 2). Sans cette
    # equivalence, la fuzzy match resolvait pyroz indifferemment vers pyro1,
    # pyro2, pyro3... et prenait pyro1 (premier de la liste, distance egale).
    # Avec l'equivalence : pyroz match exactement pyro2 (distance 0), donc
    # priorite absolue. Aucune zone connue ne contient un z legitime au
    # milieu d'un mot ou un 2 causerait conflit, donc l'ajout est safe.
    "2": "2z",
    # 6 <-> g : confusion observee sur "pyro6" lu "pyrog" (cf commentaires
    # historiques dans la liste _KNOWN_ZONES_STATIONS).
    # 6 <-> b : confusion observee 15/05/2026 sur "pyro6" lu "pyrob" en boucle
    # (logs Kainan, session 09:52-12:16, 137 lectures dont 22 mal canonicalisees
    # vers "pyro1" et 3 vers "pyro5" parce que distance Levenshtein egale a 1
    # vers chacun de ces noms et "pyro1" arrivait en premier dans la liste.
    # Le rattrapage CID SIMILAIRE compensait partiellement mais creait des
    # cercles vicieux quand last_pos devenait pyro1. Pas de collision avec
    # pyro5b : "pyrob" matche pyro6 a distance 0 (avec equivalence) et bat
    # pyro5b a distance 1 (insertion du 5).
    "6": "6gb",
    # 7 <-> z : confusion observee 09/05/2026 sur "ANVL_Hornet_F7CM_Mk2"
    # lu "anvl_hornet_fzcm_mk2" en boucle (16 variantes du meme vaisseau
    # dans une session de test). Le 7 et le Z se ressemblent dans le HUD
    # SC en petit rendu, surtout en gras. Sans cette equivalence, le
    # container_id du Hornet F7CM est instable et change a chaque frame
    # entre f7cm et fzcm -> 2 joueurs dans le meme Hornet auraient des
    # container_id differents -> plus de proximity audio.
    "7": "7z",
    # r <-> n : confusion observee sur "inferno" lu "irferno" (CRUS Starfighter
    # Inferno). Moins frequente que les autres mais peut casser le matching
    # de noms longs. Risque de faux positif minime : peu de zones ont une
    # paire r/n adjacente (anvil/anvl, hangar/hangan).
    "r": "rn",
    "n": "nr",
    # k <-> h : confusion observee sur "hornkt" au lieu de "hornet" (1
    # variante OCR sur le Hornet). Tres ponctuel.
    "k": "kh",
    "h": "hk",
}

# Liste des zones connues (a enrichir selon les stations/vaisseaux frequentes)
# Categories :
#   - stations : noms canoniques des stations et lunes
#   - ships    : noms de vaisseaux tels qu'ils apparaissent dans l'overlay
#                (le suffixe numerique type "9917714663391" est strip avant match)
#   - interiors: sous-zones (decks, hangars) avec hierarchie complete
_KNOWN_ZONES_STATIONS = [
    "levski",
    "levski_all-001",        # variante affichee dans le HUD SC ("levski all-001")
    "area18",
    "area18_central-001",    # variante affichee dans le HUD SC ("Area18 central-001")
    "lorville",
    "newbabbage",
    "port_olisar",
    "grimhex",
    "everus_harbor",
    "port_tressler",
    "porttressler",
    "baijini_point",
    "seraphim_station",
    "microtech",
    "arccorp",
    "hurston",
    "crusader",
    "delamar",
    "solarsystem",
    # ---- Systeme Pyro (Stanton+Pyro sont les 2 systemes ouverts en 4.0+) ----
    # Liste complete des 6 planetes + 6 lunes de Pyro V.
    # Les noms internes SC sont numeriques (pyro1..6, pyro5a..f) et le HUD les
    # affiche tels quels. Tester avec toutes les planetes ajoutees : le fuzzy
    # matcher + _OCR_CHAR_EQUIV (0/o, 5/s, 6/g) resout correctement les erreurs
    # OCR typiques : "pyros"->"pyro5", "pyr06"->"pyro6", "pyrog"->"pyro6".
    "pyro1",                        # Pyro I
    "pyro2",                        # Monox
    "pyro3",                        # Bloom
    "pyro4",                        # Pyro IV
    "pyro5",                        # Pyro V (gazeuse, avec les 6 lunes ci-dessous)
    "pyro6",                        # Terminus
    "pyro5a",                       # Ignis
    "pyro5b",                       # Vatra
    "pyro5c",                       # Adir
    "pyro5d",                       # Fairo
    "pyro5e",                       # Fuego
    "pyro5f",                       # Vuur
]

_KNOWN_ZONES_SHIPS = [
    # Famille MISC Hull : cargo modulaire en 5 tailles (A a E).
    # SC affiche en realite "MISC_Hull" (sans la lettre) dans le nom du
    # container, peu importe la taille reelle du vaisseau. La lettre A/B/C/D/E
    # n'est pas dans le nom de container HUD.
    #
    # IMPORTANT : la differenciation entre 2 Hulls (A vs C) se fait via le
    # `container_id` numerique unique (ex: "9979823193652") extrait du HUD SC,
    # PAS via le nom. Donc 2 joueurs dans 2 Hulls differents auront des
    # container_id numeriques differents -> pas de confusion audio. Chaque
    # spawn de vaisseau = 1 container_id numerique unique.
    #
    # On garde donc :
    #   - "misc_hull" : nom le plus frequent dans les lectures HUD
    #   - "misc_hull_a" a "misc_hull_e" : pour le cas hypothetique ou SC
    #     afficherait la lettre dans le HUD (pas observe en pratique mais
    #     conserves pour robustesse).
    "misc_hull",
    "misc_hull_a",
    "misc_hull_b",
    "misc_hull_c",
    "misc_hull_d",
    "misc_hull_e",
    "misc_starfarer",
    "misc_starfarer_teach",  # Starfarer Gemini (variante militaire) ou Tonker
    "misc_freelancer",
    "misc_prospector",
    "misc_reliant",
    "rsi_aurora",
    # [BUILD 81 16/11/2026] RSI Aurora Mk II. HUD releve le 16/11 :
    # "Zone: RSI_Aurora_Mk2_929988319332 Pos: -0.04m 6.98m 0.58m".
    # Sans cette entree le nom etait rabattu sur "rsi_aurora" (Mk I) :
    # la proximite n'en souffrait pas (le numero d'instance fait foi),
    # mais les deux generations portaient le meme nom de zone.
    "rsi_aurora_mk2",
    "rsi_constellation",
    "rsi_constellation_phoenix",  # variante luxe
    "rsi_constellation_andromeda",  # variante de base, conservee pour completude
    "rsi_constellation_aquila",     # variante exploration
    "rsi_constellation_taurus",     # variante cargo
    # [BUILD 81 14/11/2026] Constellation Centaurus : HUD releve
    # "RSI_Constellation_MK5_Centaurus_<id>". Sans cette entree, le nom
    # passait par le fuzzy matcher et pouvait etre rabattu sur une autre
    # Constellation.
    "rsi_constellation_mk5_centaurus",
    "rsi_perseus",           # ajoute apres session test 27/04/2026
    "rsi_polaris",
    # [BUILD 81 14/11/2026] RSI Galaxy : HUD releve le 14/11
    # "RSI_Galaxy_875447454457".
    "rsi_galaxy",
    # [BUILD 81 16/11/2026] RSI Skylark, chasseur monoplace embarque du
    # Constellation Mk V. HUD releve le 16/11 :
    # "Zone: RSI_Skylark_929988319050 Pos: -0.00m 2.13m 0.18m".
    "rsi_skylark",
    # [BUILD 81 16/11/2026] RSI Ursa Medivac (rover medical). HUD releve
    # le 16/11 : "Zone: RSI_Ursa_Medivac_929988319787 Pos: -0.69m 0.98m
    # 1.03m". Seule cette variante de l'Ursa a ete observee : ne pas
    # extrapoler les autres ("RSI_Ursa", "RSI_Ursa_Fortuna"...), les
    # ajouter au fil des releves.
    "rsi_ursa_medivac",
    # [BUILD 81 16/11/2026] RSI Zeus Mk II CL (cargo). HUD releve le
    # 16/11 : "Zone: RSI_Zeus_CL_929988330266 Pos: -0.31m -7.02m -0.75m".
    # Seule la variante CL a ete observee : ES et MR a ajouter au fil des
    # releves, sans extrapoler leur nom.
    "rsi_zeus_cl",
    # [BUILD 81 16/11/2026] RSI Salvation (recuperation). HUD releve le
    # 16/11 : "Zone: RSI_Salvation_929988318646 Pos: -0.00m 7.06m -0.62m".
    "rsi_salvation",
    # [BUILD 81 16/11/2026] RSI Hermes. HUD releve le 16/11 :
    # "Zone: RSI_Hermes_929988331287 Pos: 0.77m -19.65m -0.88m".
    "rsi_hermes",
    "rsi_scorpius",
    "aegs_avenger",          # AEGS = Aegis Dynamics (abreviation SC)
    "aegs_gladius",
    "aegs_hammerhead",
    "aegs_redeemer",
    "aegs_retaliator",
    "aegs_vanguard",
    "aegs_idris",            # Idris-M / Idris-P
    "aegs_idris_p",
    "aegs_idris_m",
    # Anciens alias "aegis_*" conserves pour compat
    "aegis_avenger",
    "aegis_gladius",
    "aegis_hammerhead",
    "aegis_redeemer",
    "aegis_retaliator",
    "aegis_vanguard",
    "anvil_hornet",
    "anvil_terrapin",
    "anvil_valkyrie",
    # ANVL = Anvil Aerospace (forme courte HUD SC, remplace anvil_* dans certains cas)
    "anvl_paladin",          # ANVL Paladin (vaisseau cargo/ingenierie)
    "anvl_carrack",
    "anvl_hornet",
    # Variantes Hornet : SC affiche les sous-modeles complets dans le HUD
    # (ex: "ANVL_Hornet_F7CM_Mk2_852401931548"). On ajoute les principaux
    # sous-modeles pour que le fuzzy matcher puisse canonicaliser.
    # _OCR_CHAR_EQUIV gere la confusion 7<->z donc "fzcm" matchera f7cm.
    "anvl_hornet_f7a_mk2",          # F7A = militaire Mk2
    "anvl_hornet_f7c_mk2",          # F7C = civil Mk2
    "anvl_hornet_f7c_s_mk2",        # F7C-S Hornet Ghost Mk2
    "anvl_hornet_f7c_r_mk2",        # F7C-R Hornet Tracker Mk2
    "anvl_hornet_f7c_m_mk2",        # F7C-M Super Hornet Mk2
    "anvl_hornet_f7cm_mk2",         # F7CM Hornet Heartseeker Mk2 (vu en test 09/05)
    "anvl_hornet_super",
    "anvl_hornet_tracker",
    "anvl_hornet_ghost",
    "anvl_valkyrie",
    "anvl_terrapin",
    # Vaisseaux vus dans le showroom A18 ASOP (test 09/05/2026)
    "anvl_c8r_pisces",              # C8R Pisces (medical), forme courte HUD
    "anvl_c8x_pisces",
    "anvl_pisces",                  # Pisces tout court (forme legacy)
    "anvl_asgard",                  # Asgard (vaisseau cargo lourd)
    "anvl_arrow",                   # Arrow (intercepteur)
    "anvl_gladiator",
    # [BUILD 81 16/11/2026] Anvil Liberator. HUD releve le 16/11 :
    # "Zone: ANVL_Liberator_931636322382 Pos: 6.56m 19.23m -2.03m".
    "anvl_liberator",
    # MISC ships
    "misc_freelancer",
    "misc_freelancer_dur",
    "misc_freelancer_max",
    "misc_freelancer_mis",
    "misc_freelancer_dis",
    "misc_starlancer_max",
    "misc_starlancer_taci",
    # [BUILD 81 16/11/2026] MISC Starlite. HUD releve le 16/11 :
    # "Zone: MISC_Starlite_931636322383 Pos: 0.10m 9.83m -3.58m".
    "misc_starlite",
    # [BUILD 81 16/11/2026] MISC Fortune. HUD releve le 16/11 :
    # "Zone: MISC_Fortune_931636324095 Pos: -0.08m 5.65m 0.84m".
    "misc_fortune",
    "misc_prospector",
    "misc_razor",
    "misc_razor_lx",
    "misc_razor_ex",
    "misc_reliant",
    "misc_reliant_kore",
    "misc_reliant_sen",
    "misc_reliant_tana",
    "misc_reliant_mako",
    "misc_fury",                     # Fury (chasseur leger)
    "misc_fury_lx",                  # Fury LX (variante luxe)
    "misc_fury_miru",                # Fury Miru (variante mining, vu test 09/05)
    "misc_hull_a",
    "misc_hull_b",
    "misc_hull_c",
    "misc_endeavor",
    "misc_genesis",
    "misc_odyssey",
    # AEGS ships - variantes manquantes
    "aegs_eclipse",                  # Eclipse (bombardier furtif), vu test 09/05
    "aegs_javelin",
    "aegs_nautilus",
    "aegs_pioneer",
    "aegs_reclaimer",
    "aegs_sabre",
    "aegs_sabre_comet",
    "aegs_sabre_raven",
    "aegs_starkiller",
    # Tumbril (vehicules terrestres) - alias TMBL court avec sous-variantes
    "tmbl_storm",                    # Tumbril Storm (tank d'assaut)
    "tmbl_storm_aa",                 # Storm AA (anti-aerien), vu test 09/05
    "tmbl_ranger",
    "tmbl_ranger_cv",
    "tmbl_ranger_rc",
    "tmbl_ranger_tr",
    # Greycat (vehicules / GRIN court)
    "grin_mdc",                      # MDC (Mining Drill Cart), vu test 09/05
    "grin_ptv",                      # PTV (Personal Transport Vehicle)
    # [BUILD 81 16/11/2026] Greycat UTV. HUD releve le 16/11 :
    # "Zone: GRIN_UTV_931636322836 Pos: -0.34m -0.35m 0.50m".
    # Sans cette entree, le nom etait rabattu sur "grin_ptv". Les noms
    # Greycat sont tres courts et tres proches (PTV / UTV / STV) : une
    # seule lettre mal lue suffit a passer de l'un a l'autre, et la liste
    # n'y peut rien. Le numero d'instance, lui, reste juste.
    "grin_utv",
    "grin_roc",                      # ROC (Remote Operated Cart, mining)
    "grin_roc_ds",
    # Mirai (MRAI court)
    "mrai_pulse",                    # Pulse (hoverbike), vu test 09/05
    "mrai_pulse_lx",
    "mrai_razor",
    "mrai_razor_lx",
    "mrai_razor_ex",
    "mrai_fury",
    "mrai_fury_lx",
    # Origin (suite)
    "origin_85x",
    # Origin 125a — decouvert par verification systematique du log positions
    # VPS du 16/07/2026 : 277 lectures de Kainan (vol 16h34-16h36 locale)
    # TOUTES en fuite (zone inconnue). ⚠ Le HUD emet "ORIG_125a" (prefixe
    # ABREGE) alors que les Origin historiques ci-dessous sont en "origin_*"
    # (forme longue). Le fuzzy rattrape orig_XXX -> origin_XXX pour les
    # anciens (2 insertions <= seuil), mais le 125a n'avait aucune entree
    # a portee. On garde la forme observee. Variantes vues : ortg_125a,
    # u_orig_125a_720 (rattrapees par fuzzy + zone collante).
    # Si d'autres vaisseaux Origin recents sortent en "ORIG_", les ajouter
    # sous cette forme abregee.
    "orig_125a",
    "origin_100i",
    "origin_300i",
    "origin_315p",
    "origin_325a",
    "origin_350r",
    "origin_400i",
    "origin_600i",
    "origin_890jump",
    "drak_cutlass",          # DRAK = Drake Interplanetary (abreviation SC)
    "drak_cutlass_black",    # variante combat (vue 30x en tests)
    "drak_cutlass_red",      # variante medical
    "drak_cutlass_blue",     # variante police
    "drak_cutlass_steel",    # variante transport troupes
    # Vaisseaux de MISSION Drake (abordage) — observes 16/07/2026 lors des
    # missions d'abordage du Glaciem Ring (Nyx) :
    #   - "DRAK_Cutlass_Black_PU_Boarding" : Cutlass cible/support de mission,
    #     SANS id d'instance dans le HUD -> cid retombe sur name: (partage
    #     entre deux Cutlass de mission distincts — limitation connue, cf.
    #     backlog b61 point 6). Variantes OCR observees et rattrapees par
    #     cette entree : cuflass (40x chez Skywat !), cutiass, biack,
    #     blackpu, cuf_lass.
    #   - "DRAK_Caterpillar_Boarded_<id>" : Caterpillar aborde, AVEC id
    #     d'instance (strip standard). Variantes : calerpillar, dfak_,
    #     caterp_llar, caterpfllar.
    "drak_cutlass_black_pu_boarding",
    "drak_caterpillar_boarded",
    "drak_buccaneer",
    "drak_caterpillar",
    "drak_command_module",   # module de pilotage (cockpit) du Caterpillar - container_id distinct du vaisseau
    "drak_corsair",
    "drak_corsair_elevator_platform",  # plateforme d'ascenseur du Corsair
    "drak_cutter",
    "drak_cutter_rambler",   # variante exploration
    "drak_cutter_scout",     # variante reconnaissance
    "drak_dragonfly",
    "drak_herald",
    # Drake Ironclad — nouveau vaisseau, observe 16/07/2026 avec id
    # d'instance propre ("DRAK_Ironclad_720570013379"). Variante OCR vue
    # chez Kainan : "drak_tronclad" (i<->t, rattrapee a distance 0 avec
    # l'equivalence l/t/i existante).
    "drak_ironclad",
    # Drake Ironclad Assault — variante distincte, observee 28/08/2026 en
    # Pyro ("DRAK_Ironclad_Assault_793865919501", 2728 lectures sur trois
    # joueurs). Entree PROPRE et non alias de "drak_ironclad" : ce sont
    # deux vaisseaux differents, au meme titre que les variantes de
    # Cutlass. Le fuzzy ne pouvait pas rattraper -- 21 chars donnent un
    # seuil de 3 et l'ecart avec "drak_ironclad" vaut 8 insertions.
    #
    # Sans cette entree, les 14 graphies observees (a5sault, assaglt,
    # assaule, assaultu, orak_, rak_, dfsk_...) repartaient BRUTES au
    # serveur, chacune avec son propre cid name:. Consequence mesuree le
    # 28/08 : deux joueurs du meme vaisseau ne partageaient aucun
    # container, distance_detail() ne trouvait pas de repere commun et
    # l'app Urgence affichait "Pas de distance" -- le repli SolarSystem
    # etant bloque a dessein en orbite de Pyro 4.
    #
    # Verifie apres ajout : 10 des 14 graphies se canonicalisent.
    "drak_ironclad_assault",
    "drak_vulture",
    # DRAK ships vus en test 09/05/2026 (showroom A18)
    "drak_mule",             # Mule (cargo leger, hover)
    "drak_clipper",          # Clipper (cargo medium)
    "drak_kraken",           # Kraken (capital ship)
    "drak_kraken_privateer",
    "crusader_ares",
    "crusader_mercury",
    "crusader_a1_spirit",
    "crusader_a2_hercules",
    "crusader_c1_spirit",
    "crusader_c2_hercules",
    "crusader_e1_spirit",
    "crusader_m2_hercules",
    # Forme courte CRUS Spirit : SC affiche parfois juste "CRUS Spirit C1" au lieu
    # de "CRUS_Spirit_C1" (espace au lieu d'underscore). L'OCR lit en plus souvent
    # "CRUS Soirit" (p -> o) ou "CRUS Soicit" (p -> o, r -> c). La canonicalisation
    # via fuzzy rattrape les variantes.
    "crus_spirit_a1",
    "crus_spirit_c1",
    "crus_spirit_e1",
    "crus_starfighter_ion",      # Crusader Ares Ion (chasseur, vu 14x en tests)
    "crus_starfighter_inferno",  # Crusader Ares Inferno (variante de l'Ion)
    "argo_mpuv",
    "argo_mole",
    # [BUILD 81 16/11/2026] ARGO MOTH. HUD releve le 16/11 :
    # "Zone: ARGO_MOTH_931636322186 Pos: -0.05m -4.89m -6.65m".
    # Sans cette entree, le nom etait rabattu sur "argo_mole" (une lettre
    # d'ecart sur quatre).
    "argo_moth",
    "argo_raft",
    "argo_srv",
    "consolidated_mustang",
    "consolidated_pisces",
    "tumbril_cyclone",
    "tumbril_nova",
    "tumbril_ranger",
    # Aliases courts Tumbril : SC affiche parfois "TMBL_Nova", "TMBL_Cyclone"
    # (constructor abbreviation visible dans le HUD lors de l'entree dans
    # un vaisseau au dealership). On garde aussi les formes longues
    # "tumbril_*" pour compat avec d'autres contextes.
    "tmbl_cyclone",
    "tmbl_nova",
    # Greycat Industrial : STV (Small Terrestrial Vehicle), buggy de surface
    # offert avec certains packages. SC affiche "GRIN_STV" dans le HUD.
    "grin_stv",
    # GLSN Basher — nouveau vaisseau constructeur GLSN, observe 16/07/2026
    # (hangar Levski, 51 lectures serveur, ZERO variante OCR : l'entree est
    # preventive, pour rattraper les futures lectures bruitees).
    "glsn_basher",
    # Kruger L-21 Wolf — nom technique confirme par Kainan le 17/07/2026 :
    # "KRIG_L21_Wolf" (KRIG = Kruger Intergalactic). C'etait LA zone la plus
    # bruitee du log positions VPS du 16/07 : ~3700 lectures de hugo reparties
    # sur ~30 graphies (kric/krig/kaig, l2/lz/l2i/lzi/l2_i, wo/io/wolf/iolf/
    # wol/iol...) — confusions g<->c, 1<->i/z, l<->i et troncatures du "Wolf".
    # Chaque graphie produisait un cid name: divergent. Le fuzzy + la zone
    # collante font converger la constellation vers cette canonique.
    "krig_l21_wolf",
]

_KNOWN_ZONES_INTERIORS = [
    # Levski - decks
    "levski_v2_middeck",
    "levski_v2_topdeck",
    "levski_v2_lowerdeck",
    "levski_v2_refindeck",        # refinery deck
    "levski_v2_bottomdeck",       # deck du bas - ajoute 14/05/2026 : sans
                                  # cette entree le fuzzy matcher ne pouvait
                                  # canonicaliser aucune variante OCR
                                  # ("bottondeck", "vz", "tevski"...), d'ou des
                                  # container_id incoherents entre clients et
                                  # des joueurs "hors de portee" a tort.
    # Hangars Levski Nyx (tailles : small/medium/large/xl - top/front)
    "hangar_xltop_levski_nyx",
    "hangar_xlfront_levski_nyx",
    "hangar_largetop_levski_nyx",
    "hangar_largefront_levski_nyx",
    "hangar_mediumtop_levski_nyx",
    "hangar_mediumfront_levski_nyx",
    "hangar_smalltop_levski_nyx",
    "hangar_smallfront_levski_nyx",
    # Reststops (hors stations) - le format reel en jeu est "RestStop"
    # (CamelCase) mais on canonicalise en lowercase.
    "hangar_xltop_reststop",
    "hangar_largetop_reststop",
    "hangar_largefront_reststop",
    "hangar_mediumtop_reststop",
    "hangar_mediumfront_reststop",
    "hangar_smalltop_reststop",
    "hangar_smallfront_reststop",
    # Reststops Pyro (variantes avec suffixe _pyro, observees a Pyro)
    "hangar_xltop_reststop_pyro",
    "hangar_largetop_reststop_pyro",
    "hangar_largefront_reststop_pyro",
    "hangar_mediumtop_reststop_pyro",
    "hangar_mediumfront_reststop_pyro",
    "hangar_smalltop_reststop_pyro",
    "hangar_smallfront_reststop_pyro",
    # Reststops Nyx (forme courte "_rest_nyx" observee en jeu).
    # SC affiche "Hangar_MediumFront_Rest_NYX" avec "Rest" (pas "RestStop")
    # et "NYX" (avec Y majuscule). Observe sur le serveur via logs multi-joueurs.
    # IMPORTANT : la canonicalisation fuzzy rattrape "haroar" -> "hangar"
    # (r/n confusion) et "nvy" -> "nyx" (v/y confusion).
    "hangar_xltop_rest_nyx",
    "hangar_largetop_rest_nyx",
    "hangar_largefront_rest_nyx",
    "hangar_mediumtop_rest_nyx",
    "hangar_mediumfront_rest_nyx",
    "hangar_smalltop_rest_nyx",
    "hangar_smallfront_rest_nyx",
    # [13/08/2026] Hangars "Collector". "Hangar_XLTop_Collector"
    # (cid 865695625805) observe en session, systeme Stanton, coordonnees
    # tres eloignees des corps planetaires -- station isolee.
    #
    # Les huit variantes sont inscrites comme pour les autres lieux : la
    # grille taille x position est structurelle (small/medium/large/xl,
    # top/front), pas un nom devine. Sans les voisines, une lecture
    # "Hangar_LargeTop_Collector" se ferait rabattre par le fuzzy sur
    # "hangar_largetop_reststop" -- un autre lieu, a l'autre bout du
    # systeme.
    "hangar_xltop_collector",
    "hangar_xlfront_collector",
    "hangar_largetop_collector",
    "hangar_largefront_collector",
    "hangar_mediumtop_collector",
    "hangar_mediumfront_collector",
    "hangar_smalltop_collector",
    "hangar_smallfront_collector",
    # GrimHex (Green Imperial Housing Exchange, asteroide Yela).
    # SC affiche "Hangar_MediumFront_GrimHEX_<cid>" (avec "HEX" en majuscules)
    # mais la canonicalisation passe tout en lowercase donc le suffixe stocke
    # est "_grimhex". Ajoute 23/05/2026 suite a observation Kainan :
    # sans ces entrees, l'OCR mappait "hangar_mediumfront_grimhex" sur
    # "hangar_mediumfront_rest_nyx" (Levski) par fuzzy match, ce qui creait
    # une fausse proximite inter-stations entre Yela et Nyx.
    "hangar_xltop_grimhex",
    "hangar_xlfront_grimhex",
    "hangar_largetop_grimhex",
    "hangar_largefront_grimhex",
    "hangar_mediumtop_grimhex",
    "hangar_mediumfront_grimhex",
    "hangar_smalltop_grimhex",
    "hangar_smallfront_grimhex",
    # DistributionCenter (Stanton) - nouvelle famille observee 04/06/2026.
    # SC affiche "Hangar_<Taille><Position>_DistributionCenter_<cid>" dans
    # le HUD (ex : "Hangar_LargeTop_DistributionCenter_420059395203").
    # Sans ces entrees, l'OCR de chaque joueur peut donner une variante
    # legerement differente (espaces vs underscores selon le rendu visuel)
    # -> container_id divergent entre clients -> joueurs "hors de portee"
    # a tort dans le meme hangar physique. Observe sur Skywat vs Kainan/Hugo :
    # Skywat lisait "HangarLargeTop" (HUD brut) et Kainan/Hugo lisaient
    # "Hangar LargeTop" -> 2 zones differentes cote serveur.
    # 8 tailles ajoutees par anticipation (cf. convention reststop/grimhex).
    # Si la famille existe aussi a Pyro, on ajoutera "_pyro" plus tard.
    "hangar_xltop_distributioncenter",
    "hangar_xlfront_distributioncenter",
    "hangar_largetop_distributioncenter",
    "hangar_largefront_distributioncenter",
    "hangar_mediumtop_distributioncenter",
    "hangar_mediumfront_distributioncenter",
    "hangar_smalltop_distributioncenter",
    "hangar_smallfront_distributioncenter",
    # Habitats (habs loues) des rest stops - releve Kainan CRU-L5 07/07/2026.
    "rs_habs_005_occu_001",
    "reststop_cargo_occu_0001",    # cargo habitat reststop (plusieurs instances)
    "reststop_cargo_occu_0002",
    "reststop_cargo_occu_0003",
    "reststop_cargo_occu_0004",
    # Cargo deck Pyro reststops (forme courte "rs_cargo_NNN" observee
    # en jeu, distincte du "reststop_cargo_occu_*" ci-dessus). Suffixe
    # "_001" sera probablement decline en _002, _003... si SC en cree
    # plusieurs instances, a observer dans les logs et enrichir.
    "rs_cargo_001",
    # Transit carriages
    "transitcarriage_levskilarge",
    "transitcarriage_levskismall",
    "transitcarriage_levskimedium",
    "transitcarriage_elev_util",   # ascenseur utilitaire
    "transitcarriage_ez_habs",     # ascenseur des habs (EZ Habs) - CRU-L5 07/07/2026
    "transitcarriage_elev_util_securityclearance",  # ascenseur security clearance
    "transitcarriage_lorville_tram",   # tram Lorville (gare centrale)
    "transitcarriage_ugfacilitylta",  # ascenseur UGF (underground facility)
    "transitcarriage_reststop_small",  # tram intra-reststop (Pyro R&R notamment)
    "transitcarriage_newbabbage_hospital",  # ascenseur hopital New Babbage (microTech)
    # Shuttle A18 (Area18, ArcCorp)
    "transitcarriage_a18_shuttle_a",
    "transitcarriage_a18_shuttle_b",
    "transitcarriage_a18_shuttle_c",
    "transitcarriage_a18_shuttle_d",
    # Ascenseurs intra-vaisseaux (assets propres au vaisseau, distincts du
    # container_id du vaisseau lui-meme). Observe 04/06/2026 sur le Carrack
    # Anvil : un joueur dans l'ascenseur intra-Carrack a un cid different
    # du Carrack lui-meme (-> "TransitCarriage ANVL Carrack Elevator <cid>"
    # dans le HUD SC). Sans cette entree, le fuzzy match pouvait le mapper
    # par erreur sur un autre transitcarriage_*.
    # Si d'autres vaisseaux ont un ascenseur intra (Reclaimer, 890 Jump,
    # Hammerhead...), ajouter sous la meme convention en les observant.
    "transitcarriage_anvl_carrack_elevator",
    # Ascenseur arriere du RSI Polaris — observe 16/07/2026 (82 lectures
    # serveur + 4 variantes OCR : transiicarriage, trans_tcarriage,
    # transitcarr_age, trars_ecarr_age — toutes rattrapees, dist 0-3,
    # seuil 7). NOTE : observe alors que le joueur etait dans un PERSEUS
    # (asset d'ascenseur Polaris reutilise par CIG dans le Perseus,
    # lectures propres, pas une erreur OCR). ⚠ A verifier en jeu : cet
    # ascenseur porte-t-il un id d'instance comme celui du Carrack ?
    # Sans id, deux vaisseaux distincts partageraient le cid name: de
    # leur ascenseur (cf. backlog b61 point 6).
    "transitcarriage_rsi_polaris_rear_elevator",
    # TransportCarriage GrimHex - ascenseurs principaux observes 23/05/2026
    # ATTENTION : SC utilise DEUX nomenclatures distinctes :
    #   - "TransitCarriage_*"   : trams/ascenseurs Levski, A18, Lorville, UGF, reststops
    #   - "TransportCarriage_*" : ascenseurs GrimHex (au moins) - autre type d'asset
    # Les deux coexistent dans le jeu (info confirmee par Kainan). Ne PAS
    # mapper l'un sur l'autre. Forme observee : "TransportCarriage_Stanton_GrimHex_Elevator_<nom>_<cid>".
    # Sans ces entrees, le fuzzy matcher canonicalisait correctement le nom complet
    # (vu que c'est exact, juste lowercase) mais aucun rattrapage des variantes
    # OCR pourries n'etait possible.
    "transportcarriage_stanton_grimhex_elevator_default",
    "transportcarriage_stanton_grimhex_elevator_mainconcourse",
    # [BUILD 81 16/11/2026] Ascenseurs du RSI Galaxy. Le MEME nom sert a
    # plusieurs ascenseurs distincts du meme vaisseau ; trois instances
    # relevees le 16/11 :
    #   - "TransportCarriage_VehicleElevators_Galaxy_931636333220
    #      Pos: -0.29m 0.19m 1.76m"  (celui par lequel on monte a bord)
    #   - "TransportCarriage_VehicleElevators_Galaxy_931636333265
    #      Pos: -0.44m 0.11m 1.75m"  (pont inferieur <-> pont superieur)
    #   - "TransportCarriage_VehicleElevators_Galaxy_931636333217
    #      Pos: -0.89m 0.25m 1.76m"
    # Seul le numero d'instance les distingue. Famille "TransportCarriage_*"
    # (cf. note GrimHex ci-dessus), a ne pas confondre avec
    # "TransitCarriage_*".
    #
    # Chaque ascenseur est un lieu a part : tant qu'on est dessus, on n'est
    # ni dans le Galaxy ni dans le hangar pour la proximite, et deux
    # joueurs dans deux ascenseurs ne sont pas dans le meme lieu.
    #
    # PIEGE : ces numeros ne different que de un ou deux chiffres (217,
    # 220, 265) et les positions locales sont quasi identiques (~0, ~0,
    # 1.76). _are_containers_similar() les juge donc "similaires", et la
    # boucle du client ([CID SIMILAIRE]) prendrait l'un pour une lecture
    # bruitee de l'autre si deux lectures successives tombaient sur deux
    # ascenseurs sans rien entre les deux.
    #
    # PISTE NOTEE (16/11) : la DEUXIEME ligne du HUD permet de ne
    # pas se tromper. Sur l'ascenseur ...217 elle donnait
    #   "Zone: RSI_Galaxy_931636324667 Pos: 10.71m -34.35m 5.55m"
    # soit la position du joueur dans le repere du VAISSEAU. Elle dit a la
    # fois dans quel vaisseau se trouve l'ascenseur et ou il s'y trouve :
    # de quoi distinguer les ascenseurs entre eux, et calculer une distance
    # entre un joueur dans l'ascenseur et un joueur dans le vaisseau (qui
    # aujourd'hui ne s'entendent pas, les lieux etant differents).
    # Non exploite : la lecture temps reel ne lit qu'UNE ligne.
    # _hier_decouper() / _hier_parser_segment() savent deja lire cette
    # deuxieme ligne (verifie sur ce texte), mais capture_hierarchy() est
    # prevue pour un declenchement ponctuel, pas pour la boucle.
    "transportcarriage_vehicleelevators_galaxy",
    # Seraphim Station - entrees Crusader LEO (Low Earth Orbit)
    # Le "1" final est un CHIFFRE (leo1, leo2...), pas une lettre L
    "rs_entry_cru-leo1",
    "rs_entry_cru-leo2",
    "rs_entry_cru-leo3",
    # Hall commercial des rest stops Crusader LEO (releve Kainan CRU-L5,
    # 07/07/2026 : OCR "rs comm cru leol" -> leo1). Meme famille que les
    # rs_entry_cru-leoN ci-dessus ; le fuzzy rattrape _<->- et l<->1.
    "rs_comm_cru-leo1",
    # Underground Facilities (bunkers) - le "_0001_int" est le format observe
    # en jeu (_int = interieur). Si d'autres numeros apparaissent dans les logs
    # on pourra enrichir ou ajouter un strip du numero interne.
    "objectcontainer-ugf_ita_a_0001_int",
    "objectcontainer-ugf_ita_b_0001_int",
    "objectcontainer-ugf_ita_c_0001_int",
    "objectcontainer-ugf_cor_a_0001_int",
    "objectcontainer-ugf_dls_a_0001_int",
    # Teach's Ship Shop (boutique de vaisseaux) — observe 16/07/2026
    # (18 lectures serveur, format "ObjectContainer_TeachsShipShop").
    # Underscore et non tiret apres "objectcontainer" (contrairement aux
    # ugf ci-dessus) : la normalisation des separateurs unifie de toute
    # facon, mais on garde la forme observee.
    "objectcontainer_teachsshipshop",
    # Instance brokered (hangar / lieu instancie) — observe 26/07/2026.
    # Forme reelle : "ObjectContainerBrokeredInstance_<id 12 chiffres>".
    # L'id est desormais extrait comme container_id par _PAT_FIRST_CONTAINER
    # (cf. [SEP_ID]), donc c'est bien le prefixe seul qui est canonicalise.
    # Deux joueurs dans deux instances differentes partagent ce nom mais ont
    # des container_id distincts : la proximite les separe correctement.
    "objectcontainerbrokeredinstance",
    # POI (Points of Interest) dans l'espace
    "tsg_gascloud_001",            # gas cloud events (plusieurs instances)
    "tsg_gascloud_002",
    "tsg_gascloud_003",
    "tsg_gascloud_004",
    # Stations/outposts sur planetes/lunes
    "keeger_segment_social_001",   # outpost type Keeger
    "keeger_segment_social_002",
    "keeger_segment_social_003",
    # Stations Nyx - layout Keeger (intérieur station)
    # Le "_01", "_02", "_03" designe la station physique (1ere, 2e, 3e station Keeger
    # du systeme). On garde le numero dans la whitelist pour que 2 joueurs dans 2
    # stations DIFFERENTES aient un container_id DIFFERENT (pas de fausse proximite).
    # La forme sans suffixe est aussi observee (OCR qui coupe le numero final,
    # ou zone affichee sans numero dans certains cas). Observations logs :
    # - tester A (4K 16:9) : 100% "rs_int_layout_keeger" (sans suffixe)
    # - tester B (2K 21:9) / tester C (1080p) : melange rs_/ts_ (r->t confusion OCR), avec/sans _02
    "rs_int_layout_keeger",
    "rs_int_layout_keeger_01",
    "rs_int_layout_keeger_02",
    "rs_int_layout_keeger_03",
    # Numéros 04 à 10 ajoutés préventivement : on ne les a pas encore observés
    # en jeu, mais si SC les utilise pour de nouvelles stations Keeger, la
    # whitelist les reconnaitra sans mise a jour manuelle. Si le nombre passe
    # un jour a >10, il faudra etendre ou passer a une detection par pattern.
    "rs_int_layout_keeger_04",
    "rs_int_layout_keeger_05",
    "rs_int_layout_keeger_06",
    "rs_int_layout_keeger_07",
    "rs_int_layout_keeger_08",
    "rs_int_layout_keeger_09",
    "rs_int_layout_keeger_10",
    # Object Containers (surfaces/orbites planetaires Stanton)
    # Les 4 planetes principales + les 12 lunes.
    # Structure OOC_Stanton_<N><lettre>_<nom> :
    #   N = numero de la planete (1..4)
    #   lettre = identifiant de la lune (a, b, c, d)
    #   nom = nom propre
    "ooc_stanton_1_hurston",
    "ooc_stanton_1a_ariel",
    "ooc_stanton_1b_aberdeen",
    "ooc_stanton_1c_magda",
    "ooc_stanton_1d_ita",
    "ooc_stanton_2_crusader",
    "ooc_stanton_2a_cellin",
    "ooc_stanton_2b_daymar",
    "ooc_stanton_2c_yela",
    "ooc_stanton_3_arccorp",
    "ooc_stanton_3a_lyria",
    "ooc_stanton_3b_wala",
    "ooc_stanton_4_microtech",
    "ooc_stanton_4a_calliope",
    "ooc_stanton_4b_clio",
    "ooc_stanton_4c_euterpe",
    # Note sur glaciemring : NE PAS ajouter "glaciemring_segment_mission_genrl"
    # ici. Ce serait canonicaliser le suffixe "_001-024" (segment precis) en
    # le PERDANT -> tous les joueurs des rings auraient le meme container_id
    # -> fausse proximite entre segments eloignes. Laissant la whitelist sans
    # entree, le code utilise "name:glaciemring_segment_mission_genrl_001-024"
    # comme container_id en fallback, ce qui preserve le numero de segment.
    # Area18
    "area18_shuttle",
    "area18_metro",
    # Area18 - Object Containers internes (zones publiques de la ville).
    # SC affiche ces noms avec le prefixe "OC_" (ObjectContainer) suivi
    # de l'abreviation de la ville (a18) et du sous-type (sp = spaceport,
    # cbd = central business district, etc.). Ajout 09/05/2026 apres
    # observation de variantes OCR critiques :
    #   - oc_a18_sp_int (canonique) lu comme oc_al8_5p_int, 0c_018_sp_int,
    #     dc_a18_5p_int, oc_al8_sq_int, etc.
    #   - Sans entree dans _KNOWN_ZONES, le fuzzy match retournait juste
    #     la valeur normalisee bruitee, donc 2 joueurs dans le MEME spaceport
    #     d'A18 avaient des container_id differents -> coupure VOIP totale.
    # _OCR_CHAR_EQUIV gere les confusions 1<->l, s<->5, o<->0, donc
    # toutes les variantes OCR vont matcher la canonique.
    "oc_a18_sp_int",                      # Spaceport interieur (CRITIQUE - hub de groupe)
    "oc_a18",                              # Forme courte (lecture OCR tronquee, vue 1x)
    "oc_a18_cbd_int",                     # Central Business District
    "oc_a18_riker_memorial_spaceport",
    "oc_a18_central_int",
    "oc_a18_commercial_int",
    "oc_a18_residential_int",
    # Hangars Area18 (XL, large, medium, small ; top et front)
    "hangar_xltop_areal8",                # Hangar XL top A18 (test 09/05)
    "hangar_xlfront_areal8",
    "hangar_largetop_areal8",
    "hangar_largefront_areal8",
    "hangar_mediumtop_areal8",
    "hangar_mediumfront_areal8",
    "hangar_smalltop_areal8",
    "hangar_smallfront_areal8",
    # Variantes "area18" (sans "l" en plus) au cas ou SC change la
    # convention de nommage. Le fuzzy mappera de toute facon.
    "hangar_xltop_area18",
    "hangar_largetop_area18",
    "hangar_mediumtop_area18",
    "hangar_smalltop_area18",
    # Lorville
    "lorville_shuttle",
    "lorville_metro",
    # Lorville - buildings interiors (Level 19 etc., ObjectContainer avec les zones int)
    # Forme canonique : "l19" avec lettre L (level 19), l'OCR peut le lire "119"
    # (l minuscule ressemble a 1), mais _OCR_CHAR_EQUIV["l"] contient "1" donc
    # le fuzzy fusionne les deux variantes.
    "lorville_l19_int",
    "objectcontainer-lorville_cbd_int",   # Central Business District
    # Fix 26/05/2026 Kainan : c'etait "5p_int" (Five Points, hypothese
    # erronee initiale). Le screenshot du HUD SC affiche bien "sp_int"
    # (Spaceport interieur). "5p" etait juste une lecture OCR pourrie
    # de "sp" - on canonicalise sur la VRAIE valeur affichee par SC.
    "objectcontainer-lorville_sp_int",    # Spaceport interieur
    # Gates Lorville - 6 portes d'entree/sortie (gate_01 a gate_06).
    # Observe 26/05/2026 Kainan via screenshots HUD SC. Le HUD utilise
    # 2 formes orthographiques :
    #   - "ObjectContainer-gate1_int"   (forme courte, sans zero-pad et
    #     sans separateur entre "gate" et le numero)
    #   - "ObjectContainer-gate_01_int" (forme longue avec underscore)
    # On ajoute uniquement la forme courte "gate1" pour gate 1 (la seule
    # observee en variante courte) et la forme longue pour 01-06. Le
    # fuzzy matcher convergera les 2 quand l'OCR bave (distance 1-2).
    "objectcontainer-gate1_int",
    "objectcontainer-gate_01_int",
    "objectcontainer-gate_02_int",
    "objectcontainer-gate_03_int",
    "objectcontainer-gate_04_int",
    "objectcontainer-gate_05_int",
    "objectcontainer-gate_06_int",
    "hangar_smalltop_lorville",
    "hangar_mediumtop_lorville",
    "hangar_largetop_lorville",
    "hangar_xltop_lorville",
    # New Babbage
    "newbabbage_shuttle",
    "newbabbage_metro",
    "objectcontainer-newbab_domes_int_001",  # Dome Newbab (interieur)
    # Zones New Babbage ajoutees 02/07/2026 (log + screenshots Kainan, qui
    # font foi sur l'orthographe reelle du HUD SC) :
    # - "ObjectContainer-newbab_sp_transit_int_001" (TIRET apres
    #   ObjectContainer, comme domes_int). Sans cette entree l'OCR sortait
    #   des variantes brutes instables (underscore, "odjectcortairier_
    #   rewbab...", "rlewbab"...) -> zones differentes entre joueurs au
    #   meme endroit.
    "objectcontainer-newbab_sp_transit_int_001",  # transit spaceport int.
    # - "ObjectContainerModifier_SP_INT" (COLLE, underscore) : spaceport
    #   New Babbage. Sans entree exacte, le fuzzy mappait a tort sur
    #   "objectcontainer-lorville_sp_int" (Lorville, Hurston !) -> fausse
    #   localisation inter-planetes.
    "objectcontainermodifier_sp_int",
    # - Hangars de surface New Babbage (convention _top comme Lorville ;
    #   xltop observe en jeu avec cid, autres tailles par anticipation).
    "hangar_smalltop_newbabbage",
    "hangar_mediumtop_newbabbage",
    "hangar_largetop_newbabbage",
    "hangar_xltop_newbabbage",
    # - "TransitCarriage NewBabbage Hangars <cid>" : tram vers les hangars.
    #   Sans cette entree, le fuzzy mappait a tort sur
    #   "transitcarriage_newbabbage_hospital" (Hangars ~ hospital).
    "transitcarriage_newbabbage_hangars",
    # - "TransitCarriage_Hta_Circular_<cid>" : ligne circulaire HtA
    #   (screen 02/07/2026). Rattrape aussi les variantes OCR "cifcular",
    #   "flta_circular".
    "transitcarriage_hta_circular",
    # Orison (Crusader / Stanton 2) - ville flottante.
    # Zones observees 23/05/2026 Kainan (screen + log debug). Le HUD SC
    # affiche les noms avec underscores et numerotation des elements
    # (Util_A, Shuttle_A, etc.). Ne PAS extrapoler vers _B, _C... sans
    # observation directe : la convention SC n'est pas systematique
    # (ex: Lorville n'a qu'un tram, Levski a Large/Medium/Small).
    # Hangars Orison (Crusader). Famille ajoutee 22/07/2026 suite au test du
    # 20/07 : les joueurs etaient dans le hangar largetop, dont l'OCR est tres
    # instable (9 graphies observees pour 162 positions, la valeur correcte
    # "hangar_largetop_orison" n'etant JAMAIS lue proprement : g lu c/a/d/q,
    # top->tod, hangar->hardar/hanqar). Sans entree cible, les 9 variantes
    # passaient brutes. Avec "hangar_largetop_orison" dans la whitelist, les 9
    # canonicalisent (distance 1-3 <= seuil 3 pour 22 chars ; n<->r existant
    # rattrape hardar->hangar). Verifie : _orison est a >=7 des suffixes
    # voisins (_levski_nyx, _reststop) -> pas de collision intra-whitelist.
    # largetop = SEULE taille observee terrain ; les autres tailles sont
    # ajoutees par symetrie de convention (comme Levski/Reststop/Grimhex).
    # Retirer une taille si elle n'existe pas au spaceport Orison.
    "hangar_xltop_orison",
    "hangar_xlfront_orison",
    "hangar_largetop_orison",       # observe test 20/07 : 9 graphies OCR, 162 pos
    "hangar_largefront_orison",
    "hangar_mediumtop_orison",
    "hangar_mediumfront_orison",   # screen + log, cid 304252274855
    "hangar_smalltop_orison",
    "hangar_smallfront_orison",
    "oc_arcade_int_001",            # ObjectContainer arcade (commerce/loisirs)
    "oc_orison_hospital_int_001",   # ObjectContainer hopital interieur
    "spaceport_interior",           # interieur du spaceport
    "spaceport_transit",            # zone de transit spaceport
    # TransitCarriage Orison - ascenseurs et navettes intra-Orison.
    # Convention "transitcarriage_orison_<usage>[_<index>]"
    "transitcarriage_orison_hospital",            # ascenseur vers hopital
    "transitcarriage_orison_elev_ht_circular",    # ascenseur hightech circular
    "transitcarriage_orison_util_a",              # ascenseur utilitaire A
    "transitcarriage_orison_shuttle_a",           # navette shuttle A
    # "ObjectContainerModifier-NNN" : nouveau type d'asset observe a Orison
    # (23/05/2026 Kainan). Le screen montre "ObjectContainerModifier-003"
    # qui est un magasin. Comme pour ObjectContainer-NNN, le numero NNN
    # identifie un emplacement specifique, pas un index generique.
    # Ne JAMAIS ajouter d'autres numeros sans observation directe.
    "objectcontainermodifier-003",
    # Containers generiques de zones de stations
    # SC affiche "ObjectContainer Entry" / "ObjectContainer Commercial"
    # comme zones generiques pour les entrees / zones commerce des stations.
    "objectcontainer_entry",       # zone d'entree de station
    "objectcontainer_commercial",  # zone commerce de station
    # "ObjectContainer-NNN" : forme numerique observee. ATTENTION : le numero
    # NNN identifie un LIEU specifique, pas un index generique. Ne JAMAIS
    # ajouter des numeros non observes :
    #   - "ObjectContainer-000" = GrimHex (observe 23/05/2026 Kainan)
    #   - "ObjectContainer-028" = Orison (observe 23/05/2026 Kainan)
    # Si on ajoute par exemple "001-006" sans preuve, le fuzzy matcher
    # (distance Levenshtein 1-2 entre les 3 derniers chiffres) va mapper
    # "ObjectContainer-028" sur "ObjectContainer-000" puisque les deux
    # canoniques sont dans la liste -> fausse proximite inter-stations
    # entre GrimHex et Orison.
    # NOTE : le code expose ces zones avec cid="name:objectcontainer-NNN"
    # (pas d'ID numerique dans le HUD), donc le canonical EST l'identifiant.
    # L'OCR produit des variantes pourries pour le mot "ObjectContainer"
    # qui sont rattrapees par _OCR_NAME_FIXES (cf "ObjedtContainer",
    # "ObjectCortairer", "bjectContainer", etc.). Le suffixe -NNN reste
    # exact (les chiffres OCR sont fiables sur 3 caracteres).
    "objectcontainer-000",
    "objectcontainer-028",
    # Pyro - containers generiques de batiments
    # ATTENTION : SC expose le MEME nom+ID pour plusieurs batiments distincts
    # (cf point 6 de la roadmap). On stabilise juste le nom canonique ici,
    # le probleme de differenciation multi-batiment est a resoudre autrement.
    "rastarinteriorgridhost",
    # Pyro - rock outposts (exploration/salvage surface)
    # Le "091" et "001" sont des IDs numeriques stables du container SC
    # (differents de celui du vaisseau). "o" et "0" sont confondus par OCR,
    # on garde la forme "091" / "001" (chiffres) car c'est ce que SC affiche
    # en realite dans le HUD.
    # [13/08/2026] Ces trois entrees etaient ecrites "rockol_" -- avec les
    # LETTRES o et l -- alors que le commentaire ci-dessus dit garder la
    # forme chiffree. Le normaliseur de prefixe convertit "rockol" en
    # "rock01" AVANT la comparaison : elles ne pouvaient donc jamais
    # correspondre exactement, et ne servaient qu'a attirer d'autres
    # grottes par fuzzy. C'est ce qui a rabattu un
    # "rock01_unoc_001_size02_001_int" reellement lu sur la premiere
    # d'entre elles, le 13/08 en session.
    "rock01_occu_091_size03_001_int",
    "rock01_occu_091_size03_002_int",
    "rock01_occu_091_size03_003_int",
    # [13/08/2026] Zones OBSERVEES en session sur Hurston (Stanton), lors
    # des tests de l'app Urgence. Ajoutees parce que reellement lues a
    # l'ecran, jamais extrapolees -- cf. l'avertissement plus bas sur les
    # contested zones.
    "rock01_unoc_001_size02_001_int",   # grotte, surface Hurston
    "int_s1_dc_sasu_magnolia",          # centre de distribution Sasu Magnolia
    "ab_mine_stanton1_sml_003",         # mine d'asteroides, ceinture Stanton
    # [LAGRANGE 13/08/2026] Points de Lagrange de Stanton.
    #
    # Format SC : "OOC_Stanton<N>_L<M>", N = numero de planete
    # (1 Hurston, 2 Crusader, 3 ArcCorp, 4 microTech), M = numero du
    # point. Affiches "HUR-L1", "CRU-L3"... sur la starmap.
    #
    # Une seule de ces zones a ete OBSERVEE (ooc_stanton1_l1, le
    # 13/08). Les 19 autres sont inscrites parce que les points de
    # Lagrange sont une donnee STRUCTURELLE du systeme -- cinq points
    # par corps, par definition orbitale -- et non des noms devines.
    # C'est ce qui les distingue des contested zones, ou le nom lui-meme
    # etait l'inconnue.
    #
    # Elles servent de filet : _correct_ocr_zone reconnait deja le
    # FORMAT et court-circuite le fuzzy, mais si l'OCR abime le nom au
    # point que le motif ne matche plus, le nom retombait sur le chemin
    # normal et le nettoyage des parasites mangeait le "_L1".
    "ooc_stanton1_l1",          # HUR-L1
    "ooc_stanton1_l2",          # HUR-L2
    "ooc_stanton1_l3",          # HUR-L3
    "ooc_stanton1_l4",          # HUR-L4
    "ooc_stanton1_l5",          # HUR-L5
    "ooc_stanton2_l1",          # CRU-L1
    "ooc_stanton2_l2",          # CRU-L2
    "ooc_stanton2_l3",          # CRU-L3
    "ooc_stanton2_l4",          # CRU-L4
    "ooc_stanton2_l5",          # CRU-L5
    "ooc_stanton3_l1",          # ARC-L1
    "ooc_stanton3_l2",          # ARC-L2
    "ooc_stanton3_l3",          # ARC-L3
    "ooc_stanton3_l4",          # ARC-L4
    "ooc_stanton3_l5",          # ARC-L5
    "ooc_stanton4_l1",          # MIC-L1
    "ooc_stanton4_l2",          # MIC-L2
    "ooc_stanton4_l3",          # MIC-L3
    "ooc_stanton4_l4",          # MIC-L4
    "ooc_stanton4_l5",          # MIC-L5
    # Dealerships Pyro - showrooms vaisseaux/vehicules en surface.
    # SC affiche "dealership_rundown_001" (Rundown station, Pyro). Le suffixe
    # numerique distingue les multiples instances du meme dealership.
    "dealership_rundown_001",
    # Contested zones Pyro - zones PvP a points d'interet.
    # Format observe : "p<num>l<num>_contestedzone".
    # IMPORTANT : "p5l2" / "p2l4" contiennent la lettre "l" (Lagrange),
    # pas le chiffre "1". L'OCR peut confondre l/1, mais le canonique est
    # avec "l".
    # ATTENTION CRITIQUE : NE JAMAIS extrapoler vers des combinaisons non
    # observees. Si "p3l1_contestedzone" n'est pas dans la liste mais que
    # "p2l4" et "p5l2" y sont, le fuzzy match (distance Levenshtein 2 sur
    # les chiffres) va mapper "p3l1" sur le plus proche -> fausse proximite
    # PvP entre deux contested zones distinctes. Bug initial : "p2l4" lu
    # correctement etait map sur "p5l2" car seul "p5l2" etait dans la liste
    # (observe 23/05/2026 Kainan, session Checkmate). Ajouter UNIQUEMENT
    # au fil des observations directes.
    "p5l2_contestedzone",
    "p2l4_contestedzone",   # Pyro 2 Lagrange 4 (Checkmate Station), observe 23/05/2026 Kainan
    # Contested zone rewards (loot terminal des contested zones Pyro).
    # Observe a Checkmate (cid:name expose donc canonical = identifiant).
    # Comme pour p<N>l<N>, le chiffre final identifie un lieu specifique.
    # Ne pas extrapoler.
    "rs_cz_rewards_001",
    # Interieurs de stations Pyro Lagrange (format "rs_int_p<num>l<num>").
    # Comme pour p5l2_contestedzone, le "l" est un L (Lagrange), pas un 1.
    # L'OCR le lit souvent en "p214" (l->1), mais l'equivalence OCR
    # _OCR_CHAR_EQUIV["l"] = "lti1|!" rattrape la confusion via le fuzzy.
    # Seuls p2l4 a ete observe en jeu pour l'instant ; ajouter les autres
    # combinaisons p<n>l<n> au fil des observations.
    "rs_int_p2l4",
    # Refinery deck Pyro (process raffinage minerai). Variante non-pyro
    # (rs_refinery tout court) non observee a date.
    "rs_refinery_pyro",
    # Encounters Pyro - harvestable object containers (rencontres aleatoires
    # dans l'espace Pyro, type epaves/conteneurs). Le suffixe "_001" est un
    # numero d'instance ; SC peut spawner _002, _003 etc. Ajoute 15/05/2026
    # apres observation logs Kainan : 11 variantes OCR de ce nom long sur
    # 32 lectures, "cid_similar" ne rattrapait qu'1 fois sur 32 faute
    # d'ancre canonique dans _KNOWN_ZONES. Memes consequences potentielles
    # que pour levski_v2_bottomdeck (joueurs "hors de portee" a tort si
    # leurs OCR convergent vers des variantes differentes).
    "locationharvestableobjectcontainer_ab_pyro_int_enctr_001",
    # [BUILD 81 16/11/2026] Hall de l'exposition IAE 2026. HUD releve le
    # 16/11 : "Zone: ht_iae_2026_hall Pos: 41.12m 6.16m -27.28m" -- SANS
    # numero d'instance, donc le nom sert a lui seul d'identifiant de lieu
    # (cid "name:ht_iae_2026_hall"). Sans cette entree, une lecture bruitee
    # ("ha11", "1ae"...) donnait un autre identifiant le temps d'une
    # lecture. A SURVEILLER : si l'expo a plusieurs halls portant ce meme
    # nom, deux joueurs dans deux halls differents seront vus dans le meme
    # lieu (meme cas que ObjectContainer_Commercial). L'annee est dans le
    # nom : l'IAE 2027 demandera sa propre entree.
    "ht_iae_2026_hall",
]

# Liste unifiee (conservee pour compat + utilisee par le fuzzy match)
_KNOWN_ZONES = _KNOWN_ZONES_STATIONS + _KNOWN_ZONES_SHIPS + _KNOWN_ZONES_INTERIORS

# Precompute : version normalisee (separateurs collapses en _) de chaque zone.
# Liste de tuples (zone_canonique, zone_normalisee, len_normalisee)
_KNOWN_ZONES_NORM = [
    (z, re.sub(r"[_\s-]+", "_", z), len(re.sub(r"[_\s-]+", "_", z)))
    for z in _KNOWN_ZONES
]


def _ocr_distance_threshold(name_len: int) -> int:
    """
    Seuil adaptatif de distance OCR selon la longueur du nom candidat.
    Les noms longs ont statistiquement plus d'erreurs OCR.
      <=  6 chars : 1 erreur  (stations courtes : levski, area18, hurston...)
       7-15 chars : 2 erreurs
      16-25 chars : 3 erreurs
      26-32 chars : 4 erreurs
       > 32 chars : 6 erreurs (fix tester B / 2K 21:9 ultrawide, 27/04/2026)

    NOTE 16/07/2026 : l'affirmation historique « les zones courtes ont une
    distance mutuelle min de 3 » est FAUSSE (pyro1<->pyro2 = 1, les lettres
    de misc_hull = 1, etc. — 325 paires de la whitelist sont a distance <=
    seuil commun). Ce qui protege reellement : (1) le match EXACT est teste
    en premier, une lecture propre ne passe jamais par le fuzzy ; (2) les
    ambiguites reelles observees (pyrob -> pyro1/pyro6) ont ete reglees au
    cas par cas par des equivalences ciblees. NE PAS monter les seuils des
    tranches courtes/moyennes : une lecture bruitee sauterait vers une zone
    SOEUR (cutlass_black <-> blue a 2, freelancer_* a 2-3...).

    MAJ 27/04/2026 : sur ultrawide 21:9, l'OCR cumule plus d'erreurs (3-4
    confusions par lecture : r->t, n->u, s->y, v->n) sur les noms tres longs
    type "hangar_mediumfront_rest_nyx" (27 chars). Le seuil etait 4 mais les
    distances reelles atteignent 7-9. On passe a 6 pour les noms 26-32 chars
    et 7 pour les > 32 chars. Verifie : aucune zone connue de la whitelist
    n'est a moins de 7 d'une autre zone connue de meme famille -> pas de
    confusion intra-whitelist (testé : medium vs large vs small, rest vs
    reststop, nyx vs pyro vs levski_nyx : toujours dist >= 7).
    """
    if name_len <= 6:
        return 1
    if name_len <= 15:
        return 2
    if name_len <= 25:
        return 3
    if name_len <= 32:
        return 6
    return 7

def _ocr_char_equal(ca: str, cb: str) -> bool:
    """True si ca et cb sont identiques OU confondus par OCR."""
    if ca == cb:
        return True
    # Separateurs equivalents
    if ca in "_- " and cb in "_- ":
        return True
    # Confusions OCR
    for canon, variants in _OCR_CHAR_EQUIV.items():
        if ca in variants and cb in variants:
            return True
    return False


def _ocr_distance(a: str, b: str) -> int:
    """
    Distance d'edition (Levenshtein) entre deux chaines, ou les substitutions
    de caracteres OCR-confondus et de separateurs coutent 0.

    Gere donc au meme niveau : substitutions OCR (t<->l, o<->0), separateurs
    decales (_, -, espace), insertions et suppressions.

    Coupure rapide si difference de longueur trop importante.
    """
    la, lb = len(a), len(b)
    if a == b:
        return 0
    # Coupure rapide pour gain de perf
    if abs(la - lb) > 6:
        return 99

    # Programmation dynamique (Wagner-Fischer avec coup 0 sur substitutions OCR)
    # dp[i][j] = distance entre a[:i] et b[:j]
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        curr = [i] + [0] * lb
        for j in range(1, lb + 1):
            sub_cost = 0 if _ocr_char_equal(a[i-1], b[j-1]) else 1
            curr[j] = min(
                prev[j] + 1,           # suppression de a[i-1]
                curr[j-1] + 1,         # insertion de b[j-1]
                prev[j-1] + sub_cost,  # substitution (ou match gratuit)
            )
        prev = curr
    return prev[lb]


# Cache LRU simple pour _correct_ocr_zone : l'OCR lit souvent les memes zones
# (meme nom plusieurs fois par seconde). Un hit cache evite tout le fuzzy match.
# Limite a 2048 entrees pour eviter les fuites si l'OCR produit beaucoup de bruit.
_ZONE_CORRECT_CACHE = {}
_ZONE_CORRECT_CACHE_MAX = 2048


def _correct_ocr_zone(name: str) -> str:
    """
    Si le nom est proche d'une zone connue (distance OCR <= seuil adaptatif),
    retourne la zone canonique. Sinon retourne le nom tel quel.

    Strategie :
      1) Cache LRU (hit immediat sur les zones deja vues)
      2) Strip des suffixes numeriques (IDs de vaisseaux type "9917714663391")
         et des IDs bruites par OCR (mix lettres/chiffres long type "841541787am8")
      3) Normalisation separateurs (espace/tiret -> underscore, collapse)
      4) Match fuzzy contre la whitelist avec seuil adaptatif
      5) Fallback "pivot" : zone connue contenue (fuzzy) dans le candidat
         ou candidat contenu (fuzzy) dans une zone connue
    """
    if not name:
        return name

    # Cache
    cached = _ZONE_CORRECT_CACHE.get(name)
    if cached is not None:
        return cached

    result = _correct_ocr_zone_impl(name)

    # Store in cache (bornee)
    if len(_ZONE_CORRECT_CACHE) >= _ZONE_CORRECT_CACHE_MAX:
        # Drop un element arbitraire (pas de vrai LRU, trop complexe pour le gain)
        _ZONE_CORRECT_CACHE.pop(next(iter(_ZONE_CORRECT_CACHE)), None)
    _ZONE_CORRECT_CACHE[name] = result
    return result


# Format des points de Lagrange de Stanton : "OOC_Stanton<N>_L<M>".
# [1lI] a chaque position de chiffre : l'OCR y rend regulierement des
# lettres. Le "ooc" initial est optionnel, il arrive qu'il soit rate.
_RE_LAGRANGE_BRUT = re.compile(
    r"^(?:[o0]{1,3}c[\s_]*)?stanton[\s_]*([1-9lI])[\s_]+l[\s_]*([1-9lI])$",
    re.IGNORECASE)


_FAMILLES_NUMEROTEES = (
    # (mots attendus, motif de decoupe)
    #
    # bunker_013_cave_int_001 : avant-postes souterrains de Pyro. Deux
    # numeros variables, trois mots fixes.
    (("bunker", "cave", "int"),
     re.compile(r"^([a-z]{4,8})[_-](\d{1,4})[_-]([a-z]{3,6})"
                r"[_-]([a-z]{2,5})[_-]?(\d{1,4})?$")),
)


def _reparer_famille_numerotee(nom: str):
    """Reconstruit un nom de la forme "mot_NNN_mot_mot_NNN".

    [31/08/2026] Les bunkers ne peuvent pas entrer dans la whitelist : il
    y en a des dizaines, numerotes, et lister chaque combinaison serait
    intenable. Mais leur SQUELETTE est fixe -- "bunker", "cave", "int" --
    et c'est lui que l'OCR abime.

    Observe le 31/08 dans un seul bunker, sur 26 lectures : la forme
    correcte 20 fois, et SIX graphies parasites (buiker_, _nt_, _iht_,
    tronquee, et deux chiffres faux). Chacune produisait son propre
    container : deux joueurs dans le meme bunker ne se voyaient pas au
    meme endroit.

    On repare les MOTS, jamais les CHIFFRES. "018" au lieu de "013" est
    un numero de bunker parfaitement plausible : le corriger reviendrait
    a deplacer le joueur dans un autre lieu reel. Le bruit sur les
    chiffres est laisse a la zone collante, qui rattache une lecture
    inconnue proche de la precedente -- et qui continue de s'appliquer
    ici, puisqu'un nom reconstruit par motif n'entre pas dans
    _KNOWN_ZONES.

    Rend None si le nom ne ressemble a aucune famille connue : on ne
    fabrique jamais un nom a partir de rien.
    """
    if not nom:
        return None
    for mots, motif in _FAMILLES_NUMEROTEES:
        m = motif.match(nom)
        if not m:
            continue
        groupes = m.groups()
        lus = (groupes[0], groupes[2], groupes[3])
        # Chaque mot doit etre RECONNAISSABLE. Le seuil suit la longueur :
        # une erreur sur "int" (3 lettres) est deja beaucoup, trois sur
        # "bunker" ne le sont pas -- c'est ce qui laisse "ouflke" dehors,
        # et c'est voulu : a ce niveau de degradation on devinerait.
        for lu, attendu in zip(lus, mots):
            seuil = 1 if len(attendu) <= 4 else 2
            if _ocr_distance(lu, attendu) > seuil:
                break
        else:
            num1, num2 = groupes[1], groupes[4]
            base = f"{mots[0]}_{num1}_{mots[1]}_{mots[2]}"
            return f"{base}_{num2}" if num2 else base
    return None


def _zone_sans_id(name: str) -> str:
    """Etape 1 de _correct_ocr_zone_impl : retire les suffixes d'ID
    (numeriques, colles, bruites) et uniformise les separateurs.

    [BUILD 81 17/11/2026] Sortie de _correct_ocr_zone_impl sans aucun
    changement, pour que la memoire par instance (plus bas) sache si une
    lecture etait EXACTE avec exactement la meme normalisation.
    """
    # --- Step 1 : strip des suffixes d'ID ---
    # (a) suffixe purement numerique separe long (>= 6 chiffres) :
    #     "_9917714663391", "_841555881873".
    #     Les suffixes courts type "_001", "_002" font partie du nom canonique
    #     (tsg_gascloud_002, keeger_segment_social_001) et NE doivent PAS etre strip.
    #     [\d_]* apres les 6+ chiffres : tolere un ID COUPE par un underscore
    #     par l'OCR — bug reel observe le 10/07/2026 chez Kainan
    #     ("drak_buccaneer_568079072_714") : sans ca, le \b (frontiere de mot)
    #     ne peut jamais tomber au milieu de "..._714" (underscore = caractere
    #     de mot) et les 4 patterns de strip echouaient tous -> la zone
    #     partait BRUTE au serveur (cid name: divergent).
    stripped = re.sub(r"[_\s-]+\d{6,}[\d_]*\b.*$", "", name)
    # (a bis) suffixe numerique colle sans separateur : "misc_prospector841541787448"
    #        On exige >= 6 chiffres consecutifs pour ne pas couper des noms
    #        legitimes comme "levski_v2" (seulement 1 chiffre) ou "area18"
    #        (qui est entierement dans _KNOWN_ZONES donc geree avant).
    #        Meme tolerance [\d_]* que (a) pour les IDs coupes par underscore.
    stripped = re.sub(r"\d{6,}[\d_]*\b.*$", "", stripped)
    # (b) suffixe alphanumerique COMMENÇANT par un chiffre long (ID bruite par OCR).
    #     Ex: "_841541787am8" (chiffres+lettres melanges), "_3415417374g6"
    #     On exige au moins 5 chars dont au moins 4 chiffres pour eviter de
    #     happer des suffixes legitimes type "_001", "_002", "_prospert0r".
    stripped = re.sub(r"[_\s-]+\d[a-z0-9]{4,}\b.*$", "", stripped, flags=re.IGNORECASE)
    # (c) suffixe de >= 6 chars contenant un "o" qui est probablement un "0" OCR
    #     (IDs type "o9ool1", "oo9ool1") : sequence longue qui ressemble
    #     a un nombre avec substitutions OCR (o->0, l->1, i->1, z->2, b->6, s->5).
    #     Seuil 6 pour eviter de happer "_001" (3 chars) ou "_oo02" (4 chars).
    stripped = re.sub(
        r"[_\s-]+[o0-9bilszg]{6,}\b.*$",
        "", stripped,
        flags=re.IGNORECASE
    )
    stripped = stripped.strip("_ -")
    # Normaliser les separateurs : espace/tiret/underscore -> underscore simple
    return re.sub(r"[_\s-]+", "_", stripped)


def _correct_ocr_zone_impl(name: str) -> str:
    """Implementation sans cache (voir _correct_ocr_zone)."""
    # Match exact direct (cas le plus frequent : zone deja canonique)
    if name in _KNOWN_ZONES:
        return name

    normalized = _zone_sans_id(name)

    if normalized in _KNOWN_ZONES:
        return normalized

    # --- Step 2 : fuzzy match avec seuil adaptatif ---
    # Utilise _KNOWN_ZONES_NORM precalcule
    candidate = normalized if normalized else name
    lc = len(candidate)
    threshold = _ocr_distance_threshold(lc)
    best_zone = None
    best_dist = threshold + 1
    for z, z_norm, lz_norm in _KNOWN_ZONES_NORM:
        # Skip rapide si difference de longueur trop importante
        if abs(lz_norm - lc) > threshold:
            continue
        d = _ocr_distance(candidate, z_norm)
        if d < best_dist:
            best_dist = d
            best_zone = z
            if d == 0:
                break
    if best_zone is not None and best_dist <= threshold:
        return best_zone

    # --- Step 3 : fallback "pivot" ---
    # Ce fallback est couteux (sliding window x Levenshtein), on le borne :
    #   - candidat >= 8 chars
    #   - debordement max 40% de la longueur de la zone
    #   - pour chaque zone, on cherche la MEILLEURE fenetre (pas la premiere)
    best_zone = None
    best_score = 99
    if lc >= 8:
        for z, z_norm, lz in _KNOWN_ZONES_NORM:
            if lz < 8:
                continue
            # Debordement max autorise : 40% de la longueur de la zone canonique
            max_overhang = max(4, lz * 4 // 10)

            # Cas 1 : z_norm est (fuzzy) inclus dans candidate (suffix/prefix parasite)
            if lc >= lz and (lc - lz) <= max_overhang:
                max_err = 2 if lz <= 15 else 3
                # Meilleure distance sur toutes les fenetres
                best_win_dist = max_err + 1
                for i in range(lc - lz + 1):
                    d = _ocr_distance(candidate[i:i+lz], z_norm)
                    if d < best_win_dist:
                        best_win_dist = d
                        if d == 0:
                            break
                if best_win_dist <= max_err:
                    score = best_win_dist * 100 + (lc - lz)
                    if score < best_score:
                        best_score = score
                        best_zone = z
            # Cas 2 : candidate est (fuzzy) inclus dans z_norm (debut/fin tombe)
            elif lz > lc and (lz - lc) <= max_overhang:
                max_err = 2 if lc <= 15 else 3
                best_win_dist = max_err + 1
                for i in range(lz - lc + 1):
                    d = _ocr_distance(candidate, z_norm[i:i+lc])
                    if d < best_win_dist:
                        best_win_dist = d
                        if d == 0:
                            break
                if best_win_dist <= max_err:
                    score = best_win_dist * 100 + (lz - lc)
                    if score < best_score:
                        best_score = score
                        best_zone = z
    if best_zone is not None:
        return best_zone

    # --- Step 3 : reconstruction par MOTIF (familles numerotees) ---
    famille = _reparer_famille_numerotee(normalized or name)
    if famille:
        return famille

    # Aucun match fuzzy : retourner le nom NORMALISE (separateurs uniformises)
    # plutot que le nom brut. Ainsi "Hangar MediumFront Rest Nyx" devient
    # "hangar_mediumfront_rest_nyx" meme si le fuzzy match a echoue. Permet
    # que des lectures consecutives "Hangar Mediumfront Rest Nyx" et
    # "Hangar  MediumFront  Rest  Nyx" (espaces variables) donnent le meme
    # container_id, au lieu de noms differents qui casseraient la proximity.
    if normalized:
        return normalized
    return name


# Corrections OCR pour l'affichage UI des container_name.
# Ces remplacements sont appliques sur le nom brut de l'OCR pour produire
# un nom lisible. NE PAS les utiliser pour l'identification (le container_id
# numerique sert deja a ca) - uniquement pour l'affichage humain.
#
# Ordre important : corriger les mots les plus longs avant les plus courts
# pour eviter que "Hangar" soit corrige depuis "Hanaar" puis re-casse.
_OCR_NAME_FIXES = [
    # "Ob ject" / "ob ject" : espace parasite OCR dans "Object" (tres frequent).
    # Applique EN TOUT PREMIER pour que les autres fixes ObjectContainer/Object
    # matchent ensuite les variantes corrigees. Sans ca, on se retrouve avec
    # des container_id type "name:ob jectcontainer-lorville cbd int" qui restent
    # differents du bon "name:objectcontainer-lorville cbd int".
    ("Ob ject",         "Object"),
    ("ob ject",         "object"),
    ("OB ject",         "Object"),
    ("Ob  ject",        "Object"),   # double espace
    ("ob  ject",        "object"),
    # Mots techniques SC recurrents
    ("Obiectcontainer", "ObjectContainer"),
    ("ObiectContainer", "ObjectContainer"),
    ("Obiect",          "Object"),
    ("TransitCarriade", "TransitCarriage"),
    ("Hanaar",          "Hangar"),
    # "Haroar" / "haroar" : confusion OCR n -> r dans "Hangar" (observee sur
    # les zones Hangar_MediumFront_Rest_NYX en perspective : le "n" devient "r"
    # sur certaines resolutions/angles de camera).
    ("Haroar",          "Hangar"),
    ("haroar",          "hangar"),
    ("HAROAR",          "Hangar"),
    # "ts_int_layout_keeger" et "s_int_layout_keeger" : confusions OCR
    # du vrai prefixe "rs_" (rest stop). Observees chez tester B (2K 21:9) et tester C (1080p).
    # Sans ce fix, 2 joueurs dans la MEME station ont des container_id
    # differents ("name:rs_..." vs "name:ts_...") -> pas de proximity possible.
    # Le prefixe "rs_" est le canonique (seul lu par tester A / 4K 16:9 qui a un OCR stable).
    ("Ts_int_layout_keeger", "Rs_int_layout_keeger"),
    ("ts_int_layout_keeger", "rs_int_layout_keeger"),
    ("TS_int_layout_keeger", "Rs_int_layout_keeger"),
    # Forme avec le "r" coupe en bord de zone OCR (s_int_layout_keeger)
    # observee chez tester B (2K 21:9 ultrawide). On prefixe avec "r" pour matcher la forme rs_.
    # Attention : il faut que ce fix soit appele AVANT celui "ts_" car
    # "ts_int..." contient aussi "s_int..." et on ne veut pas le double-patcher.
    # L'ordre ci-dessus (ts_ avant s_) est donc important.
    ("S_int_layout_keeger", "Rs_int_layout_keeger"),
    ("Solarsvstem",     "Solarsystem"),
    ("Solar_svstem",    "Solar_System"),
    # Microtech mal lu (M -> N)
    ("Nicrotech",       "Microtech"),
    ("nicrotech",       "microtech"),
    # Variantes de "OOC" (Out Of Container) au debut.
    # IMPORTANT : toutes sont normalisees en "OOc" (pas "OOC ") pour garder la
    # coherence avec la casse naturelle du HUD SC et eviter qu'on ait 2 variantes
    # canoniques differentes qui cassent la stabilite du container_id.
    ("OOC ",            "OOc "),
    ("OOc ",            "OOc "),   # canonique
    ("0Oc ",            "OOc "),
    ("0oc ",            "OOc "),
    ("Ooc ",            "OOc "),
    ("0OC ",            "OOc "),
    ("O0C ",            "OOc "),   # O majuscule + 0 chiffre + C majuscule
    ("O0c ",            "OOc "),
    ("OGc ",            "OOc "),
    ("OGC ",            "OOc "),
    ("GOc ",            "OOc "),
    # Suffixes frequents
    (" Entrv",          " Entry"),
    (" entrv",          " Entry"),
    (" Entrv ",         " Entry "),
    # "GS" (ship designation) mal lu
    (" G5 ",            " GS "),
    (" G5S ",           " GS "),
    # Lorville / Loreville variantes (lu en 1080p CPU)
    ("Lorvile",         "Lorville"),     # l manquant
    ("lorvile",         "lorville"),
    ("Loreville",       "Lorville"),     # e parasite entre r et v
    ("loreville",       "lorville"),
    # MediumTop variantes (m -> n, casse T)
    ("MediunTop",       "MediumTop"),
    ("Mediumtop",       "MediumTop"),
    ("mediumtop",       "MediumTop"),
    ("mediuntop",       "MediumTop"),
    # SmallTop / BigTop variantes (casse)
    ("Smalltop",        "SmallTop"),
    ("smalltop",        "SmallTop"),
    ("SmallTop",        "SmallTop"),   # canonique
    ("Bigtop",          "BigTop"),
    ("bigtop",          "BigTop"),
    # SecurityClearance (casse C)
    ("Securityclearance", "SecurityClearance"),
    ("securityclearance", "SecurityClearance"),
    # ANVL Pisces designation - c8R est la variante SC canonique
    (" cbr Pisces",     " C8R Pisces"),   # 8 lu comme b
    (" cbR Pisces",     " C8R Pisces"),
    (" c8R Pisces",     " C8R Pisces"),   # canonique minuscule -> majuscule
    (" c8r Pisces",     " C8R Pisces"),
    (" CBR Pisces",     " C8R Pisces"),
    # "5p int" / "5P int" - le 5 souvent lu "s" ou "S"
    (" sp int",         " 5p int"),
    (" Sp int",         " 5p int"),
    (" SP int",         " 5p int"),
    # ObjectContainer - casse premiere lettre instable
    ("objectContainer", "ObjectContainer"),
    ("objectcontainer", "ObjectContainer"),
    # ObjectContainer_Entry : forme canonique EST avec underscore
    # Variantes observees normalisees (sans _, avec espace, avec ~, avec L colle, avec 'a' parasite...)
    # ORDRE IMPORTANT : les variantes les plus specifiques (avec parasites) d'abord
    ("ObjectContainera _Entry",  "ObjectContainer_Entry"),
    ("ObjectContainera_Entry",   "ObjectContainer_Entry"),
    ("Objectcontainera _Entry",  "ObjectContainer_Entry"),
    ("Objectcontainera_Entry",   "ObjectContainer_Entry"),
    ("ObjectContainer __Entry",  "ObjectContainer_Entry"),
    ("ObjectContainer__Entry",   "ObjectContainer_Entry"),
    ("Objectcontainer __Entry",  "ObjectContainer_Entry"),
    ("Objectcontainer__Entry",   "ObjectContainer_Entry"),
    ("ObjectContainer _Entry",   "ObjectContainer_Entry"),   # espace avant _
    ("Objectcontainer _Entry",   "ObjectContainer_Entry"),
    ("ObjectContainer LEntry",   "ObjectContainer_Entry"),
    ("Objectcontainer LEntry",   "ObjectContainer_Entry"),
    ("Objectcontainer lentry",   "ObjectContainer_Entry"),
    ("ObjectContainer ~Entry",   "ObjectContainer_Entry"),
    ("Objectcontainer ~Entry",   "ObjectContainer_Entry"),
    ("Objectcontainer Entry",    "ObjectContainer_Entry"),   # espace au lieu de _
    ("ObjectContainer Entry",    "ObjectContainer_Entry"),
    ("Objectcontainer_Entry",    "ObjectContainer_Entry"),   # c minuscule
    ("ObjectContainerEntry",     "ObjectContainer_Entry"),   # sans separateur
    ("Objectcontainerentry",     "ObjectContainer_Entry"),
    ("ObjectContainerentry",     "ObjectContainer_Entry"),
    # Hangar sans espace vs avec (canonique : avec espaces/underscores separateurs)
    ("HangarSmallTop",  "Hangar SmallTop"),
    ("HangarMediumTop", "Hangar MediumTop"),
    ("HangarBigTop",    "Hangar BigTop"),
    # ===== Fixes ajoutes 23/05/2026 (session GrimHex Kainan) =====
    # "De fault" : l'OCR coupe visuellement "Default" en "De" + "fault"
    # sur les TransportCarriage GrimHex. Sans fix, le canonical produit est
    # "transportcarriage_..._de_fault" au lieu de "..._default", ce qui ne
    # matche aucune entree connue et casse le rattrapage fuzzy.
    ("De fault",        "Default"),
    ("De faut",         "Default"),       # variante observee avec coupure
    ("DE fault",        "Default"),
    ("de fault",        "default"),
    # "Starton" : OCR confond n -> r dans "Stanton" sur certains angles.
    # Sans fix, "TransportCarriage_Starton_GrimHex_..." est canonicalise
    # differemment de "TransportCarriage_Stanton_GrimHex_..." -> 2 joueurs
    # cote a cote dans le meme ascenseur peuvent etre vus comme separes.
    ("Starton",         "Stanton"),
    ("starton",         "stanton"),
    ("STARTON",         "Stanton"),
    # "bjectContainer" / "bjectcontainer" : OCR perd le O initial sur certains
    # cadrages (le O est mange par le bord de la zone OCR). Observe sur le
    # hangar GrimHex (cid 304252101071).
    # ATTENTION : ces fixes DOIVENT etre prefixes d'un espace pour eviter
    # de matcher au milieu d'un mot comme "ObjectContainerModifier". Sans
    # le prefixe espace, "ObjectContainerModifier" matche "bjectContainer"
    # a l'interieur -> remplacement crash -> "OObjectContainerModifier".
    (" bjectContainer", " ObjectContainer"),
    (" bjectcontainer", " objectcontainer"),
    (" BjectContainer", " ObjectContainer"),
    # "ObjectContaine" (sans le r final) : OCR coupe le r final dans certains
    # cadrages. Observe sur le hangar GrimHex.
    ("ObjectContaine ",  "ObjectContainer "),   # espace evite de matcher "Container" au milieu
    ("ObjectContaine-",  "ObjectContainer-"),
    ("Objectcontaine ",  "Objectcontainer "),
    ("Objectcontaine-",  "Objectcontainer-"),
    # "ObjedtContainer" : c -> d apres O (OCR confond la cedille du c).
    ("ObjedtContainer", "ObjectContainer"),
    ("Objedtcontainer", "Objectcontainer"),
    # "ObjectCortairer" : confusion lourde n->r et n->r sur "Container".
    # Tres ponctuel (1 occurrence dans la session, parmi 31 lectures propres).
    ("ObjectCortairer", "ObjectContainer"),
    ("Objectcortairer", "Objectcontainer"),
    # "Grimhe }" / "Grimhe *" / "Grimhe )" : OCR confond x -> caractere
    # parasite sur GrimHex en bord de zone. Observe a 2 reprises.
    ("Grimhe }",        "GrimHex"),
    ("Grimhe *",        "GrimHex"),
    ("Grimhe )",        "GrimHex"),
    ("grimhe }",        "grimhex"),
    ("grimhe *",        "grimhex"),
    # "Flevator" : F au lieu de E sur Elevator (1 occurrence tres degradee).
    ("Flevator",        "Elevator"),
    ("flevator",        "elevator"),
    # "Mainconcour se" : split visuel "MainConcourse" -> "Mainconcour se"
    # sur les TransportCarriage GrimHex.
    ("Mainconcour se",  "MainConcourse"),
    ("mainconcour se",  "mainconcourse"),
    ("MainConcour se",  "MainConcourse"),
    # "TransportCal r Tage" : degradation tres lourde de "TransportCarriage"
    # (1 occurrence parmi 6 lectures). Pattern specifique pour ne pas casser
    # d'autres mots commencant par "Transport".
    ("TransportCal r Tage", "TransportCarriage"),
    ("Transportcal r tage", "Transportcarriage"),
    # ===== Fixes ajoutes 23/05/2026 (session Orison Kainan) =====
    # "Orisom" / "Orisori" / "Orisor" : variantes OCR de "Orison" (n -> m/ri/r).
    # Observees sur les TransitCarriage Orison et zones internes.
    # Fixes specifiques car m<->n et i parasites ne sont pas dans _OCR_CHAR_EQUIV
    # (ajout global trop risque : casserait medium/main/etc.).
    ("Orisom",          "Orison"),
    ("orisom",          "orison"),
    ("Orisori",         "Orison"),
    ("orisori",         "orison"),
    ("Orisor ",         "Orison "),     # espace evite de matcher "Orisor" au milieu d'un mot
    ("Orisor_",         "Orison_"),
    ("orisor ",         "orison "),
    ("orisor_",         "orison_"),
    # "risom" / "risori" : perte du "O" initial sur "Orison".
    # Le contexte (precede par un mot, suivi de "Elev"/"Hospital"/etc.) limite
    # le risque de faux positifs.
    ("e risom",         "e Orison"),    # "TransitCarriage risom Elev" -> "TransitCarriage Orison Elev"
    ("e risori",        "e Orison"),
    # "Hlospital" / "nospital" : variantes OCR de "Hospital".
    ("Hlospital",       "Hospital"),
    ("hlospital",       "hospital"),
    (" nospital",       " hospital"),   # espace avant pour eviter matcher au milieu
    (" Nospital",       " Hospital"),
    # "Trarisit" : "ri" parasite au lieu de "n" sur "Transit".
    ("TrarisitCarriage", "TransitCarriage"),
    ("trarisitcarriage", "transitcarriage"),
    ("Trarisitcarriage", "Transitcarriage"),
    # "Stantori" / "Stantor" : variantes OCR de "Stanton" (n -> ri/r).
    # Vues sur les zones "OOC Stanton 2 Crusader".
    ("Stantori",        "Stanton"),
    ("stantori",        "stanton"),
    ("Stantor ",        "Stanton "),
    ("stantor ",        "stanton "),
    # "Spacedort" / "Spacepori" / "Sparepoci" : variantes OCR de "Spaceport"
    # (Orison spaceport). Le mot apparait dans "Spaceport_interior" et
    # "Spaceport_transit".
    ("Spacedort",       "Spaceport"),
    ("spacedort",       "spaceport"),
    ("Spacepori",       "Spaceport"),
    ("spacepori",       "spaceport"),
    ("Sparepoci",       "Spaceport"),
    ("sparepoci",       "spaceport"),
    # "Crhs sader" / "Crusader 3l GrOCo" : degradations lourdes ponctuelles
    # de "Crusader" sur "OOC_Stanton_2_Crusader". Le contexte (precede par
    # "2") limite le risque.
    ("2 Crhs sader",    "2 Crusader"),
    ("2 crhs sader",    "2 crusader"),
    # "arcadle" / "arcarle" / "argade" : variantes OCR de "arcade"
    # (OC_arcade_int_001 a Orison). Le mot "arcade" est specifique a Orison
    # dans le HUD SC, donc fix global est safe.
    ("arcadle",         "arcade"),
    ("Arcadle",         "Arcade"),
    ("arcarle",         "arcade"),
    ("Arcarle",         "Arcade"),
    ("argade",          "arcade"),
    ("Argade",          "Arcade"),
]

def _pretty_container_name(raw_name: str) -> str:
    """
    Corrige un nom de container lu par l'OCR pour l'affichage UI.
    N'affecte PAS l'identification (qui utilise container_id numerique).
    """
    if not raw_name:
        return raw_name
    name = raw_name
    # Appliquer les corrections texte simples
    for wrong, right in _OCR_NAME_FIXES:
        name = name.replace(wrong, right)
    # Correction "Oc Stanton" en debut de nom (un O manquant au debut) :
    # utiliser regex avec ancre ^ pour eviter de matcher dans "OOc Stanton"
    name = re.sub(r"^Oc Stanton", "OOc Stanton", name)
    # [LAGRANGE 13/08/2026] Points de Lagrange, AVANT le nettoyage des
    # parasites.
    #
    # SC ecrit "OOC_Stanton1_L1". L'OCR rend "OOc Stantonl Ll" : les deux
    # chiffres deviennent des lettres. Le "Ll" final fait alors deux
    # caracteres isoles en fin de nom, et le strip de parasites ci-dessous
    # le mangeait -- on obtenait "ooc_stanton1", impossible de distinguer
    # L1 de L5. Observe en session le 13/08.
    #
    # Reconnaitre le FORMAT plutot que lister les zones : il y a 4 planetes
    # x 5 points dans Stanton, et les lister reviendrait a extrapoler 19
    # entrees sur une seule observee -- exactement ce que l'avertissement
    # des contested zones interdit. Le format, lui, est certain.
    #
    # La substitution l/I -> 1 est sure ICI : les deux positions sont des
    # chiffres par construction, un "L" de Lagrange n'y figure jamais.
    m_lag = _RE_LAGRANGE_BRUT.match(name.strip())
    if m_lag:
        num_astre = m_lag.group(1).lower().replace("l", "1").replace("i", "1")
        num_point = m_lag.group(2).lower().replace("l", "1").replace("i", "1")
        return f"ooc_stanton{num_astre}_l{num_point}"

    # Nettoyer les parasites OCR : caracteres isoles colles en fin du nom.
    # Ex: "ObjectContainer_Entry S", "ObjectContainer_Entry 48", "ObjectContainer_Entry I"
    # Applique 2 fois pour gerer "... S I" -> "..."
    #
    # ATTENTION : avant CHAQUE passe de strip, on verifie si le nom termine par
    # un suffixe numerique LEGITIME (rs_int_layout_keeger_NN, tsg_gascloud_NNN...).
    # Si oui, on colle le suffixe au nom avec un underscore pour qu'il survive
    # au strip. Ce check est fait dans la boucle pour gerer les cas type
    # "rs int layout keeger 04 X" : la 1ere passe enleve le X parasite, puis
    # la 2e passe verifie le 04 et le preserve.
    for _ in range(2):
        # Check suffixe legitime
        m_legit = re.match(
            r"^(.+?)[\s_]+(-?\d{1,3})\s*$",
            name,
            flags=re.IGNORECASE,
        )
        if m_legit:
            base_raw = m_legit.group(1)
            suffix_num = m_legit.group(2).lstrip("-")
            base_norm = re.sub(r"[\s_-]+", "_", base_raw.strip().lower())
            candidate = f"{base_norm}_{suffix_num.zfill(2)}"
            # Acceptable si :
            #  (a) candidate exact dans la whitelist
            #  (b) candidate canonicalise via _correct_ocr_zone est dans la
            #      whitelist (couvre les variantes OCR : rs_int_zayout_keeger,
            #      rs_intlayout_keeger, rs_int_layout_keegeri, etc.).
            #      _correct_ocr_zone fait du fuzzy match Levenshtein contre
            #      _KNOWN_ZONES_NORM avec seuil adaptatif.
            # Sans ce check, le strip parasite mange le _04 pour toute variante
            # OCR du nom.
            is_legit = candidate in _KNOWN_ZONES
            if not is_legit:
                canonical = _correct_ocr_zone(candidate)
                is_legit = canonical in _KNOWN_ZONES
            if is_legit:
                # Suffixe legitime -> coller au nom avec underscore
                name = f"{base_raw.strip()}_{suffix_num.zfill(2)}"
                # Le nom est maintenant "<base>_<NN>" donc le strip ci-dessous
                # ne le touchera pas (pas d'espace avant le NN).
        name = re.sub(r"\s+[A-Za-z0-9]{1,2}\s*$", "", name).strip()
    # Retirer le suffixe "P<digits>" colle au nom (prefixe persistence SC).
    # SC affiche parfois "AEGS Idris P9875352433452" au lieu de "AEGS Idris 9875352433452",
    # ce qui fait varier le container_id et rompt la proximity. On retire tout
    # ce qui est " P<10+ chiffres>" ou "P<10+ chiffres>" colle au nom.
    # Applique APRES le nettoyage parasite (pour que "Idris P123 S" -> "Idris P123" -> "Idris").
    name = re.sub(r"\s*P\s*\d{10,}\s*$", "", name).strip()
    # Normaliser les noms "Solarsystem Zoooooo...<i|1>" / "Zoooooo...oi" qui varient
    # selon l'OCR (nombre de 'o' different, 'i' ou '1' final).
    # Regle : si le nom se termine par Z + une sequence de o + i|1|l, on canonise
    # en "Z" + "o" * N + "1" (N fixe arbitraire) pour stabiliser le container_id.
    name = re.sub(
        r"([Zz])(o+)[il1]\b",
        lambda m: m.group(1) + "o" * 10 + "1",
        name
    )
    # Normalisation prefixe grotte : SC utilise "rock01_" ou "sand01_" suivi de
    # "occu" ou "unoc" + suffixes numeriques. L'OCR varie entre "rock01", "rocko1",
    # "rockol", "rocko01", "Rock01" etc. a chaque lecture -> container_id instable
    # -> les joueurs se perdent mutuellement entre 2 lectures.
    # Regle : normaliser le prefixe grotte en "rock01"/"sand01" tout en preservant
    # le reste (suffixes _NNN_sizeNN_NNN_int[-NNN] identifiant l'instance precise).
    # Le pattern matche uniquement en tete de chaine, juste avant "_occu" ou "_unoc"
    # (avec espace ou underscore comme separateur) pour etre sur de ne toucher qu'au
    # prefixe et pas au milieu d'autres noms.
    name = re.sub(
        r"^(rock|sand)[o0O]*[l1I]+(?=[\s_](?:occu|unoc)[\s_])",
        lambda m: m.group(1) + "01",
        name,
        flags=re.IGNORECASE,
    )
    # [13/08/2026] "stanton" est TOUJOURS suivi du numero du systeme, jamais
    # d'une lettre : SC ecrit "ab_mine_stanton1_sml_003", et l'OCR rend
    # regulierement "stantonl" (l minuscule) ou "stantonI". Le caractere
    # suivant est un chiffre par construction, donc la correction ne peut
    # pas detruire un nom legitime -- contrairement a une substitution
    # l->1 appliquee partout, qui casserait "levski" ou "calliope".
    name = re.sub(r"(stanton)[lI|]", lambda m: m.group(1) + "1", name,
                  flags=re.IGNORECASE)
    # Adoption du nom canonique : si le nom (espaces -> underscores, lowercase)
    # correspond exactement a une zone connue dont le nom canonique est tout
    # en underscores, on remplace les espaces par des underscores dans le nom
    # affiche. Cela corrige l'affichage UI pour qu'il montre le vrai nom SC
    # ("rs_int_layout_keeger_04") au lieu de la version avec espaces parasites
    # OCR ("rs int layout keeger_04").
    # On preserve la casse originale du nom (ne touche qu'aux espaces).
    # Limite : on ne touche pas aux noms qui contiennent un espace mais ne
    # sont pas dans la whitelist (ex: "OOc Stanton 4 Microtech" est legitime
    # avec espaces).
    name_underscored = re.sub(r"\s+", "_", name.strip()).lower()
    if name_underscored in _KNOWN_ZONES:
        # Le nom est dans la whitelist sous forme tout-en-underscores ->
        # remplacer les espaces par des underscores tout en preservant la casse
        name = re.sub(r"\s+", "_", name.strip())
    return name
_PAT_POS_ANY = re.compile(
    r"[Pp][o0O][sS]\s*[:\;\s]\s*"
    # Apres chaque chiffre : accepter soit l'unite canonique (m/km), soit
    # jusqu'a 4 caracteres alpha/parentheses/crochets parasites (artefacts OCR :
    # "Omi", "ui", "u)", "uu]", "u1", "l" etc.). Ces residus apparaissent quand
    # une source lumineuse (ex: etoile de Nyx derriere le HUD) deforme le
    # rendu des lettres m/km. Le groupe capturant unite est conserve (utilise
    # en aval pour detecter km vs m) ; si l'unite est polluee, elle sera vide
    # et le fallback "assume km" sera utilise.
    r"(-?[\d.]+)\s*(k[mn]?|km|m|[a-zA-Z\])]{0,4})?[\s,]+"
    r"(-?[\d.]+)\s*(k[mn]?|km|m|[a-zA-Z\])]{0,4})?[\s,\n]+"
    r"[a-zA-Z]{0,2}(-?[\d.]+)\s*(k[mn]?|km|m|[a-zA-Z\])]{0,4})?",
    re.IGNORECASE
)
# Nom de zone sur la meme ligne que Pos:
# La classe de caracteres accepte lettres, chiffres, underscore, tirets et espaces.
# Le tiret est necessaire pour les noms de grottes avec sous-index comme
# "rock01_unoc_001_size04_002_int-001" (le -001 est un sous-numero d'instance).
_PAT_ZONE_LINE = re.compile(
    r"[Zz][A-Za-z0-9]{1,4}\s*[:\;]\s*([A-Za-z0-9][A-Za-z0-9_\- ]*?)\s+[Pp][o0O][sS]",
    re.IGNORECASE
)
# Fallback : capturer le premier mot seulement si pas de "Pos:" sur la meme ligne
_PAT_ZONE_LINE_SIMPLE = re.compile(
    r"[Zz][A-Za-z0-9]{1,4}\s*[:\;]\s*([A-Za-z0-9][A-Za-z0-9_\-]*)",
    re.IGNORECASE
)

# Server ID patterns
# Pattern server ID : deux-points obligatoires (evite de matcher "Server FPS:")
# Tolere les espaces parasites OCR entre segments et le point a la place du tiret.
# re.MULTILINE pour que $ matche fin de ligne et pas fin de fichier entier.
_PAT_SERVER  = re.compile(
    r"[Ss]erver\s*:\s*(pub[-\s][a-zA-Z0-9\-\.\s]+?)(?:\s*,|\s*restarts|\s*$)",
    re.IGNORECASE | re.MULTILINE
)
_PAT_SHARD   = re.compile(r"\[shard\s+(\d+)", re.IGNORECASE)
_PAT_ALTITUDE = re.compile(r"[Aa]ltitude\s+([\d.]+)")



_SYSTEM_ZONE_PREFIXES = ("solarsystem", "solar_system", "root")
# Note: "stanton", "pyro", "nyx" retires   "OOC Stanton 4 Microtech" contient "stanton"

# Pattern regex tolerant aux erreurs OCR sur "SolarSystem" :
# - Premier bloc "solar" : tolere chiffre/lettre similaires (o->0/q, l->1/i, a->4)
# - Separateur optionnel : espace, _, -, ou rien
# - Second bloc "system" : tolere variantes
#     y -> v (Solarsvstem - cas reel observe)
#     m -> rn (Solarsystern)
#     manque de lettre (Solarsystm, Solarsystern)
# Cas couverts : Solarsystem, SolarSystem, Solarsvstem, So1arSystem,
# Solar System, Solar_System, S0larSystem, So-larSystem, etc.
_SYSTEM_ZONE_REGEX = re.compile(
    r"s[o0q][l1i][a4o]r[\s_\-]?s[yvz][s5]t[ae3][mn]+",
    re.IGNORECASE,
)




def _fix_server_id(raw: str) -> str:
    """Corrige les erreurs OCR dans le server ID SC."""
    def _levenshtein(a, b):
        if len(a) < len(b): return _levenshtein(b, a)
        if not b: return len(a)
        prev = list(range(len(b) + 1))
        for ca in a:
            curr = [prev[0] + 1]
            for j, cb in enumerate(b):
                curr.append(min(prev[j+1]+1, curr[j]+1, prev[j]+(ca!=cb)))
            prev = curr
        return prev[-1]
    raw = re.split(r"[,\s]", raw)[0].strip()
    parts = raw.split("-")
    corrected = []
    known_regions = ("euw1b", "use1b", "usw1b", "apse1b", "euc1b", "sgp1b")
    for i, part in enumerate(parts):
        if i == 0: corrected.append("pub")
        elif i == 1:
            p = part.lower().replace("l","1").replace("i","1")
            best, best_score = p, 0
            for known in known_regions:
                matches = sum(a==b for a,b in zip(p.ljust(len(known)), known))
                if matches > best_score and matches >= len(known)-2:
                    best_score, best = matches, known
            corrected.append(best)
        elif i == 2: corrected.append("sc")
        elif i == 3:
            corrected.append("alpha" if _levenshtein(part.lower(), "alpha") <= 3 else part.lower())
        else:
            corrected.append(part.replace("l","1").replace("L","1").replace("I","1").replace("O","0").replace("o","0"))
    return "-".join(corrected)


# Pattern global pour la premiere ligne de l'overlay SC
# (compile une fois au lieu d'etre recompile a chaque appel)
_PAT_FIRST_CONTAINER = re.compile(
    # Accepte "Zone", "Zole", "Zore", "Zorie" etc. : Z + o + 1-3 alpha + separateur.
    # Les lettres n/o/r/l/e peuvent etre confondues par l'OCR selon le preprocessing.
    r"[Zz][o0O][A-Za-z]{1,3}\s*[:\s]\s*"
    # Premier caractere du nom : lettre OU chiffre suivi d'au moins une lettre.
    # Le cas "chiffre suivi de lettre" couvre les erreurs OCR frequentes type
    # "1evski" (1 lu au lieu de l), "0lisar" (0 au lieu de O), "5tarfarer"
    # (5 au lieu de S). Le _correct_ocr_zone fera la correction fuzzy ensuite.
    # On exclut les noms purement numeriques (ship IDs) en exigeant au moins
    # une lettre dans les 5 premiers chars.
    r"(?P<n>(?:[A-Za-z]|[0-9](?=[A-Za-z]))[A-Za-z0-9_\- ]*?)"
    # ID numerique optionnel, avec prefixe P optionnel (SC affiche parfois "AEGS Idris P 9875352433452").
    # Le P est l'initiale du prefix persistence SC, on l'ignore pour le container_id.
    # [SEP_ID] 26/07/2026 - Le separateur peut etre un underscore et pas
    # seulement une espace : SC ecrit "<Nom>_<id>" et l'espace qu'on croit
    # voir sur les captures est un underscore mal lu par l'OCR. Avec le
    # seul "\s+", un nom comme "ObjectContainerBrokeredInstance_862192228321"
    # etait absorbe EN ENTIER par le groupe <n> : container_id vide, et un
    # nom de zone different a chaque instance (donc jamais canonicalise).
    # Effet de bord repare au passage : un hangar dont l'underscore etait
    # lu correctement produisait "Hangar_XLTop_Orison_8620..." sans cid,
    # alors que la meme position lue avec une espace donnait
    # "Hangar_XLTop_Orison" + cid -> deux zones distinctes pour un meme
    # endroit, et proximite coupee entre joueurs cote a cote.
    # Verifie : aucune des 398 zones connues ne se termine par _<9+ chiffres>,
    # et les suffixes courts (rs_habs_005_occu_001) sont preserves car on
    # exige au moins 10 chiffres.
    r"(?:[\s_]+[Pp]?\s*(?P<id>\d{10,}))?"
    r"\s*[- ]?\s*"
    r"[Pp][o0O]s\s*[:\s]\s*"
    r"(?P<x>-?[\d.]+)\s*(?P<ux>k?m)?[\s]+"
    r"(?P<y>-?[\d.]+)\s*(?P<uy>k?m)?[\s\n]+"
    r"[a-zA-Z]{0,2}(?P<z>-?[\d.]+)\s*(?P<uz>k?m)?",
    re.IGNORECASE
)


# ---------------------------------------------
#  Lock du suffixe Keeger (rs_int_layout_keeger_NN)
# ---------------------------------------------
# SC ne fournit pas de container_id numerique pour les batiments Keeger
# (bizarrement, contrairement aux TransitCarriage et Hangars qui ont un id
# stable). On retombe donc en fallback "name:..." base sur le nom OCR.
#
# Probleme : selon la lecture OCR, le suffixe "_04" est tantot present,
# tantot absent (le "-04" est mal segmente, ou le "04" est avale par le regex
# Pos:). Resultat : le meme batiment alterne entre :
#   - name:rs_int_layout_keeger      (suffixe absent)
#   - name:rs_int_layout_keeger_04   (suffixe present)
# Ce yo-yo declenche un [JUMP CONFIRMED] a chaque oscillation et casse la
# proximity entre joueurs.
#
# Solution : "lock du suffixe". Quand on lit pour la 1ere fois rs_int_layout_keeger
# AVEC un suffixe numerique (_04), on memorise ce suffixe. Tant qu'on reste
# dans la famille rs_int_layout_keeger* (avec ou sans suffixe), on applique
# le suffixe locke. Des qu'on sort vers un autre container (TransitCarriage,
# Hangar, etc.), le lock est reset pour repartir frais a la prochaine entree.
#
# Limitation : si on entre directement dans Keeger sans jamais lire de suffixe
# (cas peu probable, mais possible si OCR systematiquement degrade), le lock
# reste vide et on garde le comportement actuel (id sans suffixe). Pas pire.

# Pattern pour detecter la famille Keeger sur nom DEJA canonicalise.
# Ce pattern est strict : il s'applique apres _correct_ocr_zone qui aura
# transforme les variantes OCR ("rs_int_zayout_keeger", "rs_intlayout_keeger",
# "rs_int_layout_keegeri" etc.) vers le nom canonique "rs_int_layout_keeger".
# On capture le suffixe numerique _NN s'il est present.
# Avant simplification, ce pattern etait tolerant aux variantes OCR mais c'etait
# redondant avec _correct_ocr_zone qui les gere deja via fuzzy match Levenshtein
# contre _KNOWN_ZONES_NORM.
_KEEGER_RE = re.compile(
    r"^rs_int_layout_keeger(?:_(\d{1,3}))?$",
    re.IGNORECASE
)

class _KeegerSuffixLock:
    """Memorise le dernier suffixe Keeger vu pour stabiliser le container_id."""
    def __init__(self):
        self.suffix = None   # str ex: "04" ou None si pas encore lock

    def apply(self, normalized_name: str) -> str:
        """
        Si le nom est dans la famille Keeger :
          - avec suffixe -> on lock ce suffixe et on retourne le nom canonique
          - sans suffixe -> on applique le suffixe locke (s'il existe)
        Si le nom n'est PAS dans la famille Keeger :
          - reset du lock et retour du nom inchange
        """
        m = _KEEGER_RE.match(normalized_name)
        if not m:
            # Sortie de la famille Keeger -> reset
            if self.suffix is not None:
                self.suffix = None
            return normalized_name
        # On est dans la famille Keeger
        suffix_seen = m.group(1)
        if suffix_seen:
            # Lecture avec suffixe -> on lock (si nouveau suffixe, on l'adopte)
            self.suffix = suffix_seen.zfill(2)   # "4" -> "04" pour stabiliser
            return f"rs_int_layout_keeger_{self.suffix}"
        # Lecture sans suffixe
        if self.suffix is not None:
            # On a un suffixe locke -> on l'applique
            return f"rs_int_layout_keeger_{self.suffix}"
        # Pas de lock encore -> retour brut
        return "rs_int_layout_keeger"

_keeger_lock = _KeegerSuffixLock()

# --- Fonctions de validation ---
def _num(s: str):
    try: return float(s.replace(" ", "").replace(",", ".").replace("O", "0"))
    except: return None

def _is_interior_zone(zone_name: str) -> bool:
    """Retourne True si la zone est un interieur (station, vaisseau, etc.)."""
    low = zone_name.lower()

    if re.search(r'\d{6,}', zone_name):
        return True
    # Mots-cles interieur
    for kw in _INTERIOR_KEYWORDS:
        if kw in low:
            return True
    return False

def _zone_to_location(zone_name: str):
    """
    Convertit un nom de zone SC en (system, planet, body).
    Gere tous les formats SC :
      - "microtech"
      - "OOC Stanton 4 Microtech"
      - "OOC_Stanton_4_Microtech" (underscores)
      - "pyro5a"
    """
    if not zone_name:
        return None
    if _is_interior_zone(zone_name):
        return None

    def _try_key(k):
        k = k.lower().strip()
        k = re.sub(r'\s+', '', k)
        if not k or k in ("root",) or k.isdigit():
            return None
        # Essai direct
        r = _ZONE_MAP.get(k)
        if r: return r

        k2 = k.replace('0', 'o')
        r = _ZONE_MAP.get(k2)
        if r: return r

        k3 = k2.replace('1', 'l')
        r = _ZONE_MAP.get(k3)
        if r: return r
        return None

    # Essai 1 : nom complet tel quel
    result = _try_key(zone_name)
    if result:
        return result

    # Normaliser : remplacer underscores par espaces
    normalized = zone_name.replace("_", " ")

    # Essai 2 : nom normalise complet
    result = _try_key(normalized)
    if result:
        return result

    # Essai 3 : tester chaque mot (du dernier au premier)

    words = [w for w in normalized.strip().split() if w and not w.isdigit()]
    for word in reversed(words):
        result = _try_key(word)
        if result:
            return result

    return None


def _is_system_zone(zone_name: str) -> bool:
    """Retourne True si la zone est au niveau systeme (pas un corps celeste minable).

    Accepte :
    - Match exact ou prefixe pour les noms canoniques (solarsystem, root)
    - Variantes OCR via regex tolerant (Solarsvstem, So1arSystem, etc.)
    Ce filtre est important : quand le joueur est dans le menu de SC, la zone
    apparait souvent comme "SolarSystem_<ID>" et il ne faut pas envoyer la
    position au serveur (sinon tous les joueurs en menu se retrouvent dans le
    meme container).
    """
    if not zone_name:
        return False
    low = zone_name.lower().strip()
    # Match canonique (rapide)
    for prefix in _SYSTEM_ZONE_PREFIXES:
        if low == prefix or low.startswith(prefix + "_") or low.startswith(prefix + " "):
            return True
    # Match tolerant OCR : si le nom contient une variante de "SolarSystem"
    # n'importe ou (avec ou sans separateur), on filtre. Plus permissif que
    # le prefixe exact pour rattraper les cas ou l'OCR a corrompu certains
    # caracteres (s -> 5, o -> 0, l -> 1, a -> 4, m -> rn, etc.).
    if _SYSTEM_ZONE_REGEX.search(zone_name):
        return True
    return False



def _are_containers_similar(cid_a: str, cid_b: str) -> bool:
    """
    Detecte si 2 container_id sont des variantes OCR du meme container.

    Retourne True si :
    - Les 2 chaines ont la meme longueur (+/- 2 chars)
    - Elles different de 1 ou 2 caracteres max (distance de Hamming/Levenshtein)

    Typique :
      'name:levski v2 middeck' vs 'name:levski 2 middeck'   -> True (v manque)
      '9917714663391' vs '9917714563391'                      -> True (6 vs 5)
      '9910233194158' vs '9919233194158'                      -> True (0 vs 9)
      '9910233194158' vs '9917714658230'                      -> False (trop different)
    """
    if cid_a is None or cid_b is None:
        return False
    if cid_a == cid_b:
        return True

    # Longueurs doivent etre proches
    la, lb = len(cid_a), len(cid_b)
    if abs(la - lb) > 2:
        return False

    # Chaines trop courtes : ignorer (risque faux positif)
    if min(la, lb) < 6:
        return False

    # Distance de Levenshtein simple (limitee a 2)
    # On utilise une implementation iterative 2-rows
    if la == 0: return lb <= 2
    if lb == 0: return la <= 2

    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        curr = [i] + [0] * lb
        for j in range(1, lb + 1):
            cost = 0 if cid_a[i-1] == cid_b[j-1] else 1
            curr[j] = min(curr[j-1] + 1,       # insertion
                          prev[j] + 1,           # deletion
                          prev[j-1] + cost)      # substitution
        # Early exit : si tous les curr > 2, distance sera > 2
        if min(curr) > 2:
            return False
        prev = curr

    return prev[lb] <= 2


# --- [build 61] Zone collante -----------------------------------------------
# Complement de _are_containers_similar pour les cids "name:" tres bruites.
# Probleme observe 16/07/2026 (log positions VPS, session hugo) : des lectures
# OCR cumulant 3-4 confusions ("misc_piospeekoll", "misc_proepece61"...)
# depassent le seuil du fuzzy matcher whitelist ET la distance 2 de
# _are_containers_similar -> le cid name: bascule 1-2 lectures -> micro-
# coupure VOIP avec les coequipiers du meme container.
# Principe : si la NOUVELLE lecture n'est PAS une zone connue (donc du bruit
# que la whitelist n'a pas su corriger) et qu'elle est a distance OCR
# raisonnable du cid name: PRECEDENT, on colle a l'ancien. La comparaison ne
# se fait que contre UNE zone (celle ou on est deja) -> aucun risque de
# collision inter-zones. Une vraie transition passe toujours : soit la
# nouvelle zone matche la whitelist (exact/fuzzy -> pas du bruit, pas de
# collage), soit les coords bougent (garde <5m dans le core), soit la
# distance depasse STICKY_ZONE_MAX_DIST.
STICKY_ZONE_MAX_DIST = 6


def _is_sticky_zone_variant(cid_last, cid_new) -> bool:
    """True si cid_new (name:) est une variante OCR bruitee de cid_last
    (name:) : nouvelle lecture inconnue de la whitelist ET distance OCR
    (avec equivalences de caracteres) <= STICKY_ZONE_MAX_DIST."""
    if not cid_last or not cid_new or cid_last == cid_new:
        return False
    if not (isinstance(cid_last, str) and isinstance(cid_new, str)):
        return False
    if not (cid_last.startswith("name:") and cid_new.startswith("name:")):
        return False
    name_last = re.sub(r"[_\s-]+", "_", cid_last[5:].strip().lower())
    name_new = re.sub(r"[_\s-]+", "_", cid_new[5:].strip().lower())
    if not name_last or not name_new:
        return False
    # Une lecture qui correspond a une zone CONNUE n'est pas du bruit :
    # c'est une vraie transition, on ne colle jamais.
    if name_new in _KNOWN_ZONES:
        return False
    return _ocr_distance(name_new, name_last) <= STICKY_ZONE_MAX_DIST


def _is_cave_container(container_id: str, container_name: str) -> bool:
    """True si le container correspond a une grotte (active l'echo audio).

    On teste les 2 champs pour resister aux deux formats possibles :
      - container_id       = "name:rock01 occu 001 size03 001 int"
                             (fallback par nom, avec espaces)
      - container_name     = "rock01 occu 001 size03 001 int"
                             (nom brut lu par OCR)
    Le test ignore la casse et les separateurs (espaces, underscores, tirets).
    Tolere aussi les erreurs OCR typiques sur les chiffres :
      - "rocko1" au lieu de "rock01" (0 lu comme o)
      - "sand0l" au lieu de "sand01" (1 lu comme l)
    """
    for raw in (container_id, container_name):
        if not raw:
            continue
        # Normaliser : supprimer prefixe "name:", mettre en lowercase, remplacer
        # separateurs par _ pour homogeneiser
        s = raw.lower()
        if s.startswith("name:"):
            s = s[5:]
        s = re.sub(r"[\s\-]+", "_", s).strip("_")
        # Normaliser les erreurs OCR frequentes sur les chiffres du prefixe :
        # o/0 et l/1 sont tres facilement confondus. On applique sur les 6
        # premiers caracteres uniquement pour ne pas affecter le reste du nom.
        head = s[:7]   # "rock01_" ou "rocko1_" etc.
        head = _norm_ocr_chiffres(head)
        s_norm = head + s[7:]
        # [GROTTES 13/08/2026] Les prefixes sont normalises PAR LA MEME
        # fonction avant comparaison.
        #
        # Sans ca, "rock01_" devenait "r0ck01_" et ne correspondait plus
        # a lui-meme : les grottes de ROCHE n'ont jamais ete detectees
        # depuis l'ecriture de cette fonction, et l'echo ne se
        # declenchait qu'en grotte de SABLE -- "sand01_" ne contenant ni
        # o ni l, il traversait la normalisation intact.
        #
        # Le bug etait invisible : rien n'echoue, l'echo manque
        # simplement. Trouve le 13/08 en branchant l'affichage
        # "Grotte" de l'app Urgence sur cette meme fonction.
        for prefix in _CAVE_CONTAINER_PREFIXES:
            if s_norm.startswith(_norm_ocr_chiffres(prefix)):
                return True
    return False


def _norm_ocr_chiffres(txt: str) -> str:
    """o -> 0 et l -> 1, confusions OCR usuelles sur les chiffres.

    A n'appliquer qu'a un prefixe court : sur un nom entier, elle
    mutilerait les lettres legitimes.
    """
    return txt.replace("o", "0").replace("l", "1")


# --- _CAVE_CONTAINER_PREFIXES ---
_CAVE_CONTAINER_PREFIXES = ("rock01_", "sand01_")


# [ECHO HANGARS 13/08/2026] Demande joueur : la reverb des grottes dans
# les grands hangars.
#
# Convention SC : "Hangar_<Taille><Position>_<Lieu>", quatre tailles --
# small, medium, large, xl -- et deux positions (top, front). On retient
# large et xl : ce sont les volumes ou l'echo s'entend reellement, et
# c'est la limite demandee.
#
# Le test porte sur le NOM, pas sur le cid : les hangars ont un
# identifiant d'instance numerique ("Hangar_XLTop_Levski_Nyx
# 865594446681"), qui ne dit rien de leur taille.
_RE_GRAND_HANGAR = re.compile(r"^hangar_(?:xl|large)(?:top|front)?(?:_|$)",
                              re.IGNORECASE)


def _is_big_hangar(container_id: str, container_name: str) -> bool:
    """True si le container est un hangar de taille large ou XL.

    Meme normalisation que _is_cave_container : prefixe "name:" retire,
    casse ignoree, separateurs homogeneises. Un client lisant
    "Hangar LargeTop ..." et un autre "Hangar_LargeTop_..." doivent
    donner le meme verdict, sinon l'echo se declencherait chez l'un et
    pas chez l'autre dans le meme hangar physique -- exactement le genre
    d'ecart deja observe le 04/06 entre Skywat et Kainan.
    """
    for raw in (container_name, container_id):
        if not raw:
            continue
        s = str(raw).lower()
        if s.startswith("name:"):
            s = s[5:]
        s = re.sub(r"[\s\-]+", "_", s).strip("_")
        if _RE_GRAND_HANGAR.match(s):
            return True
    return False


def _is_echo_container(container_id: str, container_name: str) -> bool:
    """True si le lieu doit declencher la reverb.

    Fonction unique appelee par le client, pour que la liste des lieux
    a echo vive a un seul endroit. _is_cave_container garde son sens
    strict : elle est exportee et utilisee par des forks, lui faire
    renvoyer True sur un hangar ferait mentir son nom.
    """
    return (_is_cave_container(container_id, container_name)
            or _is_big_hangar(container_id, container_name))

# ======================================================================
# Parseur du texte du HUD
# ======================================================================

# Stub de log dedup (le bloc d'origine utilise une version cache; ici
# on delegue simplement au _logger global du module).
# Etat interne de _logger_dedup : memorise le dernier log par cle pour
# pouvoir throttler. Cle = nom logique (ex "zone_corrigee").
# Valeur = (timestamp_du_dernier_log, derniere_value_logguee).
_logger_dedup_last = {}


def _logger_dedup(key, msg, value=None, min_interval=5.0):
    """Log un message via _logger uniquement si :
      - le 'value' change par rapport au precedent pour cette cle, OU
      - 'min_interval' secondes se sont ecoulees depuis le dernier log

    Sans ca, un message repete a chaque lecture spammerait le log a
    plusieurs Hz. Avec ce throttling, on a 1 message au debut puis 1 par
    min_interval tant que la situation ne change pas."""
    import time as _t
    now = _t.time()
    prev = _logger_dedup_last.get(key)
    should_log = False
    if prev is None:
        should_log = True
    else:
        prev_ts, prev_val = prev
        if value is not None and value != prev_val:
            should_log = True
        elif (now - prev_ts) >= min_interval:
            should_log = True
    if should_log:
        _logger_dedup_last[key] = (now, value)
        _logger(msg)

def _parse_coords(text: str):
    """
    Parse le texte OCR de la zone coordonnees.

    Priorites :




    """
    # (Neutralise pour ce module : le debug d'ecriture last_coords.txt
    # est utile dans CircusVOIP mais polluerait un module reutilisable.
    # Pour le reactiver, brancher un logger via set_logger().)

    # Tronquer au 1er '|' : l'OCR insere ce caractere entre deux lignes quand
    # la zone OCR capture 2 lignes du HUD SC (Zone/Pos principale + sous-zone).
    # La 2e ligne est partiellement visible et pollue le parse :
    # ex. "Pos: 345.1m 151.0m 433.24m | Zone; evski 2 Mioueck Pos: 345.1 -151.0 -433.24"
    # Les signes '-' de la 2e ligne peuvent flipper les signes de la 1ere.
    if "|" in text:
        text = text.split("|", 1)[0].strip()

    result = {
        "x": None, "y": None, "z": None,
        "zone": None, "location": None,
        "surface": False,
        "server_id": None,
        "altitude": None,
        "container_id": None,   # ID numerique du container le + local (vaisseau, hangar, ascenseur)
        "container_name": None, # Nom de zone lisible ("TransitCarriage_LevskiLarge", "daymar", ...)
    }

    #    Altitude                                                  
    m_alt = _PAT_ALTITUDE.search(text)
    if m_alt:
        try:
            result["altitude"] = float(m_alt.group(1))
        except Exception:
            pass

    #    Container : 1ere ligne Zone:/Pos: avec ID numerique
    # Format typique :
    #   "Zone: TransitCarriage_LevskiLarge 9911606301781 Pos: -1.09m -2.77m 1.75m"
    #   "Zone: VRIU_12Ja 9894044829300 Pos: 0.44m 0.04m 0.05m"
    #   "Zone: daymar Pos: 295km 12km 300km"   (pas d'ID, nom de planete)
    # On prend la PREMIERE ligne qui contient a la fois "Zone:" et "Pos:"
    m_first = _PAT_FIRST_CONTAINER.search(text)
    if m_first:
        try:
            groups = m_first.groupdict()
            cname = (groups.get("n") or "").strip()
            cid   = groups.get("id")
            cx    = groups.get("x")
            cy    = groups.get("y")
            cz    = groups.get("z")
            cux   = (groups.get("ux") or "").lower()
            cuy   = (groups.get("uy") or "").lower()
            cuz   = (groups.get("uz") or "").lower()
        except Exception:
            # Fallback sur les groupes numerotes si les groupes nommes posent probleme
            cname = (m_first.group(1) or "").strip()
            try:
                cid = m_first.group(2)
            except Exception:
                cid = None
            cx = cy = cz = None
            cux = cuy = cuz = ""

        if cname:
            # Normaliser le nom via _pretty_container_name pour que le container_id
            # soit stable entre lectures (ex: Microtech lu tantot Nicrotech tantot Microtech).
            cname_clean = _pretty_container_name(cname)
            result["container_name"] = cname_clean
            if cid:
                result["container_id"] = cid
                # On a un id numerique stable -> reset du lock Keeger SI on a
                # quitte la famille Keeger. Si une lecture parasite (ex: 2eme ligne
                # du HUD lue par accident) capture un id numerique TransitCarriage
                # alors qu'on est encore dans Keeger, on ne reset PAS le lock,
                # sinon la prochaine lecture Keeger sans suffixe perd le _04.
                # On normalise le nom avant de tester (espaces -> underscores).
                if _keeger_lock.suffix is not None:
                    name_norm = _correct_ocr_zone(cname_clean.lower().strip())
                    if not _KEEGER_RE.match(name_norm):
                        _keeger_lock.suffix = None
            else:
                # Pas d'ID numerique -> utiliser le nom normalise comme identifiant
                # (ex: "daymar", "microtech" en surface planetaire, "OOc Stanton 4 Microtech")
                normalized = _correct_ocr_zone(cname_clean.lower().strip())
                # Lock du suffixe Keeger : stabilise rs_int_layout_keeger_NN entre
                # les lectures OCR ou le suffixe est tantot present tantot absent.
                normalized = _keeger_lock.apply(normalized)
                result["container_id"] = f"name:{normalized}"

            # Extraire aussi les coords directement depuis cette 1ere ligne
            try:
                if cx is not None and cy is not None and cz is not None:
                    x_val = float(cx)
                    y_val = float(cy)
                    z_val = float(cz)
                    # Convertir km en m si besoin
                    if cux.startswith("k"): x_val *= 1000.0
                    if cuy.startswith("k"): y_val *= 1000.0
                    if cuz.startswith("k"): z_val *= 1000.0

                    # GARDE MENU : si la zone est une zone systeme racine
                    # ("SolarSystem_<big_number>") avec coords petites, c'est
                    # qu'on est dans le menu principal de SC (frontend), pas en jeu.
                    # Rejeter pour ne pas envoyer de position (et pour ne pas
                    # mettre tout le monde dans le meme container "menu").
                    if _is_system_zone(cname_clean) and abs(x_val) < 1000 and abs(y_val) < 1000 and abs(z_val) < 1000:
                        # Dedup : pas besoin de logger des milliers de fois la
                        # meme info pendant que le joueur reste sur le menu.
                        # 1 log par minute suffit a savoir qu'on est en menu.
                        # Cle dedup en lowercase pour eviter que les variations
                        # de casse de l'OCR (Solarsystem vs SolarSystem) creent
                        # des cles distinctes qui contournent le dedup.
                        _logger_dedup(
                            "menu_ignore",
                            f"[MENU IGNORE] zone systeme detectee avec coords petites : "
                            f"{cname_clean} pos=({x_val},{y_val},{z_val}) -> position ignoree",
                            value=cname_clean.lower(),
                            min_interval=60.0,
                        )
                        return None

                    result["x"] = x_val
                    result["y"] = y_val
                    result["z"] = z_val
                    # zone : utiliser le nom canonicalise pour la coherence avec
                    # container_id et l'affichage UI. Sans ca, des erreurs OCR
                    # comme "fs_int_layout_keeger_04" (f au lieu de r) appraitraient
                    # dans les logs et l'UI alors que container_id est correct.
                    result["zone"] = _correct_ocr_zone(
                        cname_clean.lower().replace(" ", "_")
                    )
                    # On a tout : container_id + coords -> retour direct
                    # (bypass des anciens patterns all-001/solarsystem)
                    return result
            except (ValueError, TypeError):
                pass

    #    Server ID                                                 
    m_srv = _PAT_SERVER.search(text)
    if m_srv:
        raw_srv = m_srv.group(1).strip()
        # Nettoyage OCR avant fix :


        import re as _re2
        raw_srv = _re2.sub(r'\s+', '', raw_srv)           # supprimer espaces

        fixed   = _fix_server_id(raw_srv)
        result["server_id"] = fixed
        # Extraire et logger le game_id (segment [5]) et game_num (segment [7])
        parts = fixed.split("-")
        game_id  = parts[5] if len(parts) > 5 else None
        game_num = parts[7] if len(parts) > 7 else None
        if game_id or game_num:
            pass  # log desactive
        else:
            pass  # log desactive
    else:
        # Fallback : numero de shard "[shard 357, ...]"
        m_shard = _PAT_SHARD.search(text)
        if m_shard:
            result["server_id"] = f"shard-{m_shard.group(1)}"
            _logger(f"[SERVER SHARD] {result['server_id']}")

    # CamDir supprime   heading via azimut HUD OCR


    #    Zone: NOM Pos: Xkm Ykm Zkm                             
    candidates = []
    for m in _PAT_POS_ANY.finditer(text):
        x = _num(m.group(1)); y = _num(m.group(3)); z = _num(m.group(5))
        if None in (x, y, z): continue

        unit_x = (m.group(2) or "").lower()
        unit_y = (m.group(4) or "").lower()
        unit_z = (m.group(6) or "").lower()

        # Convertit chaque valeur individuellement selon son unite.
        # Detection robuste : on regarde si l'unite commence par 'k' (km) ou
        # contient 'm' (avec tolerance pour le bruit OCR : "mi", "mu1", "m1"...).
        # Si totalement illisible, on assume 'm' par defaut car les coordonnees
        # en 'km' apparaissent presque uniquement dans les zones "Root" ou
        # "SolarSystem" qui sont filtrees ailleurs. En zone container (station,
        # vaisseau), l'unite est TOUJOURS 'm'.
        def _to_meters(val, unit):
            if not unit:
                return val       # pas d'unite : assume metre (format HUD SC)
            u = unit.lstrip()
            if u.startswith("k"):
                return val * 1000.0
            # 'm', 'mi', 'mu', 'm1', 'u1', 'ui', etc. -> metre
            return val

        x_m = _to_meters(x, unit_x)
        y_m = _to_meters(y, unit_y)
        z_m = _to_meters(z, unit_z)

        # Sanity check Z : si Z n'a pas d'unite explicite, l'OCR a peut-etre
        # rate le "m" ou "km" final. On teste les deux interpretations et on
        # garde celle qui donne une magnitude coherente avec le rayon du corps actif.
        # Plage dynamique : R   5% (altitude miniere max ~5% du rayon)
        # Uniquement actif en surface planetaire (x et y en km), pas en station.
        if not unit_z and unit_x.startswith("k") and unit_y.startswith("k"):
            # Estimer le rayon depuis x_m/y_m (on ne connait pas encore z_m)
            _r_est = math.sqrt(x_m*x_m + y_m*y_m)  # rayon equatorial minimum
            if _r_est > 5_000:  # seulement si on est clairement a la surface
                _BODY_MIN = _r_est * 0.90
                _BODY_MAX = _r_est * 1.15
                for z_candidate in [z_m, z]:  # z_m = km assume, z = valeur brute (m)
                    mag = math.sqrt(x_m*x_m + y_m*y_m + z_candidate*z_candidate)
                    if _BODY_MIN <= mag <= _BODY_MAX:
                        if z_candidate != z_m:
                            _logger(f"[COORDS] Z corrige sans unite: {z_candidate:.2f}m "
                                     f"(magnitude {mag:.0f}m = {mag/1000:.0f}km)")
                        z_m = z_candidate
                        break

        # Ignorer si toutes les valeurs sont en metres et tres petites (ship interior)
        if all(u == "m" for u in [unit_x, unit_y, unit_z] if u):
            continue

        magnitude = math.sqrt(x_m*x_m + y_m*y_m + z_m*z_m) / 1000

        # Nom de zone : cherche sur la meme ligne ET la ligne precedente
        # SC peut ecrire "Zone: OOC Stanton 4 Microtech\nPos: 884km..."
        line_start = text.rfind("\n", 0, m.start())
        line_text  = text[line_start:m.start()]
        # Ligne precedente (au cas ou Zone: est separe de Pos:)
        prev_line_start = text.rfind("\n", 0, max(0, line_start - 1))
        prev_line_text  = text[prev_line_start:line_start]

        # Chercher Zone: sur la ligne courante ET les 3 lignes precedentes
        zone_m = None
        search_lines = [line_text]
        _pos = line_start
        for _ in range(3):
            _prev_start = text.rfind("\n", 0, max(0, _pos - 1))
            _prev_text  = text[_prev_start:_pos]
            search_lines.append(_prev_text)
            _pos = _prev_start
            if _pos <= 0:
                break

        for _sl in search_lines:
            zone_m = _PAT_ZONE_LINE.search(_sl + " Pos:")
            if not zone_m:
                zone_m = _PAT_ZONE_LINE_SIMPLE.search(_sl)
            if zone_m:
                break

        zone_name = zone_m.group(1).strip() if zone_m else None

        # Filtrer zones interieures ET zones systeme
        if zone_name and (
            zone_name.lower() == "root"
            or _is_interior_zone(zone_name)
            or _is_system_zone(zone_name)
        ):
            continue

        candidates.append((magnitude, x_m, y_m, z_m, zone_name))

    if candidates:
        candidates.sort(key=lambda c: c[0])
        BODY_MIN =     10.0   # km   exclut ship interior
        BODY_MAX = 50_000.0   # km   exclut SolarSystem/Root (~48M km)
        for mag, x, y, z, zn in candidates:
            if BODY_MIN <= mag <= BODY_MAX:
                result.update(x=x, y=y, z=z, surface=True)
                if zn and not result.get("zone"):
                    normalized = _normalize_zone_name(zn)
                    result["zone"] = normalized if normalized else zn
                    loc = _zone_to_location(zn)
                    if loc: result["location"] = loc
                return result


    # Fallback : cas des stations (Levski, Area18, etc.)
    # L'overlay SC affiche plusieurs lignes :
    #   Zone: TransitCarriage_LevskiLarge... Pos: ...m ...m ...m   (transit, rejete)
    #   Zone: levski_v2 middeck Pos: ...m ...m ...m                (sous-zone, rejete si trop petit)
    #   Zone: levski all-001 Pos: 1300m 2720m 2450m                 (LA bonne position)
    #   Zone: SolarSystem_XXX Pos: -9641669km ...                   (systeme, rejete)
    #   Zone: Root Pos: ...                                         (root, rejete)
    # On cherche une ligne de type "XXX all-NNN" (vraie position station)
    # dans les 5 lignes au-dessus de SolarSystem.
    # Pattern tolerant OCR : accepte "SolarSystem", "Solarsystem", "Solarsvstem",
    # "SolarSvstem" (confusion v/y de l'OCR).
    _pat_solarsystem = re.compile(
        r"[ZL][o0O]ne\s*[:\s]\s*[Ss]olar[_\s]?[SsVv][yvw]stem",
        re.IGNORECASE
    )
    # Ligne de type "XXX all-NNN" ou "XXX_ALL-NNN" : identifie la vraie station
    _pat_station_zone = re.compile(
        r"[ZL][o0O]ne\s*[:\s]\s*([A-Za-z][A-Za-z0-9_ ]*?\s*all[-_]\d+)",
        re.IGNORECASE
    )
    m_ss = _pat_solarsystem.search(text)
    if m_ss:
        # Remonter jusqu'a 5 lignes au-dessus de SolarSystem pour trouver
        # une ligne "XXX all-NNN" qui correspond a la vraie zone station
        ss_line_start = text.rfind("\n", 0, m_ss.start())
        _pos = ss_line_start
        above_lines = []
        for _ in range(5):
            _prev_start = text.rfind("\n", 0, max(0, _pos - 1))
            above_lines.append(text[_prev_start:_pos])
            _pos = _prev_start
            if _pos <= 0:
                break

        # Chercher parmi ces lignes celle qui contient "XXX all-NNN"
        target_line = None
        target_zone = None
        for line in above_lines:
            m_sta = _pat_station_zone.search(line)
            if m_sta:
                target_line = line
                target_zone = m_sta.group(1).strip()
                break

        if target_line:
            # Le texte OCR a souvent des espaces dans les nombres (ex: "958 . 92m")
            # _normalize_numbers corrige ces artefacts
            target_line_clean = _normalize_numbers(target_line)
            m_pos = _PAT_POS_ANY.search(target_line_clean)
            if m_pos:
                x = _num(m_pos.group(1)); y = _num(m_pos.group(3)); z = _num(m_pos.group(5))
                if None not in (x, y, z):
                    unit_x = (m_pos.group(2) or "").lower()
                    unit_y = (m_pos.group(4) or "").lower()
                    unit_z = (m_pos.group(6) or "").lower()

                    def _to_m(val, unit):
                        if unit.startswith("k"): return val * 1000.0
                        if unit == "m":          return val
                        return val * 1000.0

                    x_m = _to_m(x, unit_x)
                    y_m = _to_m(y, unit_y)
                    z_m = _to_m(z, unit_z)

                    result.update(x=x_m, y=y_m, z=z_m, surface=True)
                    # Normaliser le zone_name pour la comparaison entre clients
                    normalized = _normalize_zone_name(target_zone)
                    result["zone"] = normalized if normalized else target_zone
                    loc = _zone_to_location(target_zone)
                    if loc: result["location"] = loc
                    # Log uniquement quand la zone change (evite le spam)
                    _logger_dedup(
                        "coords_station",
                        f"[COORDS STATION] zone={result['zone']} x={x_m:.0f}m y={y_m:.0f}m z={z_m:.0f}m",
                        value=result["zone"],
                        min_interval=30.0,
                    )
                    return result

    return None


def _normalize_numbers(text: str) -> str:
    """Corrige les erreurs OCR typiques dans les nombres."""
    # ============================================================
    # ETAPE 1 : conversions OCR de caracteres -> chiffres
    # ============================================================
    # Doit etre fait AVANT les regles de reconstitution decimale car
    # celles-ci dependent du fait que les nombres soient lisibles comme
    # tels. Ex: "5lm" doit devenir "51m" avant que "(\d+)\s+(\d{1,3})(m|km)"
    # puisse matcher "193 51m" -> "193.51m". Sinon le point decimal entre
    # "193" et "51" n'est pas reconstruit et le parsing donne x=193 y=51
    # au lieu du vrai x=193.51.
    text = re.sub(r"(?<=\d)O(?=\d)", "0", text)
    # O/o/Q entre chiffre et unite (ex: 0.0om -> 0.00m, 0Q0m -> 000m, 0Om -> 00m).
    # Le cas "0Om" (majuscule O apres un 0) est typique : l'OCR lit le 2e zero
    # de "0.00m" comme un O majuscule. Sans ce fix, "165 0Om" reste tel quel et
    # le parser interprete "0" comme z et ignore le reste, donnant z=0 au lieu
    # de la vraie valeur du z (sur la coord suivante).
    text = re.sub(r"(?<=\d)[oOQ](?=m|k)", "0", text)
    text = re.sub(r"(?<=\d)[oQ](?=\d)", "0", text)
    # Q en debut de nombre apres espace (ex: "0 Q0m" -> "0 00m")
    text = re.sub(r"(?<=\s)Q(?=\d)", "0", text)
    # [CORRECTIF 24/08/2026] O/o/Q ISOLE devant l'unite, precede d'une
    # ESPACE : "5 Om" -> "5 0m".
    #
    # La regle (?<=\d)[oOQ](?=m|k) ci-dessus exige un chiffre COLLE a
    # gauche. Or l'OCR coupe frequemment "50m" en "5 Om" -- le zero
    # devient un O ET un espace s'insere. Le O n'a alors plus de chiffre
    # a sa gauche immediate et la regle ne mordait pas.
    #
    # Consequence observee le 24/08/2026 : "-1 1 5 Om 6 1 24m -113 75m"
    # au lieu de "-1 1 52m 6 1 24m -113 1 75m". Le parser prend les trois
    # premiers nombres et rend x=-1 y=1 z=5 au lieu de z=-113,175.
    #
    # C'est le pire mode de panne possible pour la garde anti-saut : la
    # valeur fausse est TOUJOURS LA MEME (-1,1,5), donc trois lectures
    # consecutives "convergent" et [AXIS JUMP CONVERGE] finit par
    # basculer dessus -- la proximite verticale s'effondre et la voix
    # passe pendant quelques secondes, jusqu'a ce qu'il rebascule.
    #
    # La garde exige un CHIFFRE avant l'espace : "Zone: Orison" n'est
    # jamais touche, le O n'y est precede que de lettres ou d'espaces.
    text = re.sub(r"(?<=\d)\s+[oOQ](?=m|k)", "0", text)
    # l   1 dans les nombres (ex: 546.268lkm   546.2681km, "5lm" -> "51m")
    text = re.sub(r"(?<=\d)l(?=\d|k|m)", "1", text)
    text = re.sub(r"(?<=\d)l(?=\b)", "1", text)

    # ============================================================
    # ETAPE 2 : reconstitution des separateurs decimaux
    # ============================================================
    # Corriger "958 . 92" ou "958 , 92" -> "958.92" (espaces autour separateur decimal)
    text = re.sub(r"(\d)\s+[.,]\s+(\d)", r"\1.\2", text)
    # Corriger "1122 .56" ou "1122,56" avec juste 1 espace avant
    text = re.sub(r"(\d)\s+([.,])(\d)", r"\1\2\3", text)
    # Corriger "40, 72m" -> "40.72m" : virgule puis espace puis chiffre
    # (l'OCR produit parfois cette forme, espace insere apres
    # la virgule decimale au lieu d'avant). Le ".," matche les 2 separateurs OCR.
    text = re.sub(r"(\d)[.,]\s+(\d)", r"\1.\2", text)
    # Corriger les decimales eclatees par OCR. Cas typiques :
    #   "2365 45m"      -> "2365.45m"     (1 espace = 1 separateur decimal)
    #   "420 5 9m"      -> "420.59m"      (2 espaces = decimale eclatee en 3)
    #   "420 5 9 12m"   -> "420.5912m"    (3 espaces, rare mais possible)
    #
    # Pour les coords en km on tolere 4 chiffres apres le point (ex: "42 1473km"
    # = "42.1473km"). Les coords en m sont typiquement des coords intra-zone
    # avec 1-3 chiffres de precision (ex: "420.59m").
    #
    # IMPORTANT : on applique les patterns LES PLUS LARGES en premier, sinon
    # la 1ere regle consommerait les espaces les plus a droite et empecherait
    # les suivantes de matcher.
    # Ex: sur "420 5 9m", si on applique d'abord (\d+)\s+(\d{1,3})m,
    # on obtient "420 5.9m" et la regle pour "X Y Z m" ne matche plus.
    #
    # On inclut kM (M majuscule) en plus de km : OCR confond parfois la casse.
    # La normalisation kM->km plus loin (ligne ~2056) ne suffit pas a elle
    # seule car elle s'execute APRES nos regles : si elles n'ont pas matche
    # a cause de la casse, l'occasion est perdue.
    # ============================================================
    # ETAPE 2a : Normaliser les unites OCR erronees AVANT la reconstruction
    # decimale, pour que les regles "(\d+)\s+(\d{1,4})(m|km|kM)\b" matchent
    # meme quand l'OCR a foire le m/km final.
    # Variantes observees :
    #   - "kJ", "kI", "kIl", "kil", "kii", "kIi", "k0l", "kml", "kmi" -> "km"
    #   - "92ii", "92il", "92Ii" -> "92m" (le "m" segmente en 2 jambages)
    # ============================================================
    text = re.sub(r"(\d\.?\d*)\s*[er][mn]\b", r"\1km", text)
    # k suivi de 1-4 chars douteux (I, i, L, l, J, j, ., m) -> km
    text = re.sub(r"(\d\.?\d*)\s*k[IiLlJj\.m]{1,4}\b", r"\1km", text)
    # Variantes OCR de "km" : kM (majuscule), k0/k9 (chiffre lu a la place de m/n),
    # kN (n lu N), k suivi de 1-2 chars douteux
    text = re.sub(r"(\d\.?\d*)\s*k[MN0-9]{1,2}\b", r"\1km", text)
    text = re.sub(r"(\d\.?\d*)\s*k\b(?!m)", r"\1km", text)
    # Unite "m" lue par OCR comme "ii", "il", "Ii", "iL" : observe sur Pyro2
    # 07/05/2026 (frame 14:47:53 : "92ii" au lieu de "92m"). Le "m" final est
    # mal segmente en 2 jambages verticaux que l'OCR voit comme 2 lettres.
    # Pas de \b a la fin car l'OCR colle parfois les ii au caractere suivant.
    text = re.sub(r"(\d\.\d{1,4}|\d+)\s*[iIlL]{2,3}(?=\s|\Z)", r"\1m", text)

    # ============================================================
    # ETAPE 2b : reconstitution des separateurs decimaux
    # ============================================================
    # Corriger "958 . 92" ou "958 , 92" -> "958.92" (espaces autour separateur decimal)
    text = re.sub(r"(\d)\s+[.,]\s+(\d)", r"\1.\2", text)
    # Corriger "1122 .56" ou "1122,56" avec juste 1 espace avant
    text = re.sub(r"(\d)\s+([.,])(\d)", r"\1\2\3", text)
    # Corriger "40, 72m" -> "40.72m" : virgule puis espace puis chiffre
    text = re.sub(r"(\d)[.,]\s+(\d)", r"\1.\2", text)
    # Corriger les decimales eclatees par OCR (1-3 espaces internes).
    # Note 09/05/2026 : on inclut "M" majuscule SIMPLE (sans k) en plus de
    # m/km/kM. l'OCR en 1080p lit parfois l'unite "m" comme "M" (sensible
    # a la casse selon le rendu du HUD). Sans cette extension, "18 76M" reste
    # tel quel et le parser interprete "18" et "76" comme 2 nombres separes
    # -> bug "x=18 y=76 z=-18" au lieu de "x=18.76 y=-18.46 z=-114".
    # [28/08/2026] Separateur decimal lu comme un CHIFFRE, en km.
    #
    # "-236 3 4621km" vaut -236.4621 km, pas -236 puis 3.4621. La virgule
    # du HUD est un trait fin que l'OCR rend en chiffre : '1' dans 1002
    # cas sur 1097, puis '3', '0', '7'. Confirme par 363 correspondances
    # avec une lecture voisine propre portant les MEMES quatre decimales
    # ("-17 1 7997" <-> "-17.7997", "-38 1 0660" <-> "-38.0660").
    #
    # Sans cette regle, la ligne suivante recolle "3 4621km" en
    # "3.4621km" et laisse "-236" seul : le triplet se decale d'un cran
    # et la troisieme coordonnee est jetee. C'etait 716 des 814 lectures
    # encore fausses apres la reparation des decimales, soit la cause
    # DOMINANTE une fois les lettres traitees.
    #
    # Verrouille sur trois conditions simultanees, sinon elle avalerait
    # des coordonnees legitimes : exactement UN chiffre isole, exactement
    # QUATRE decimales derriere, et le suffixe km. L'affichage planetaire
    # de SC n'en donne jamais cinq, et les coordonnees en metres des
    # interieurs n'ont pas ce format.
    text = re.sub(r"(-?\d+)\s+\d\s+(\d{4})\s*(k[mM])\b", r"\1.\2\3", text)
    text = re.sub(r"(\d+)\s+(\d)\s+(\d)\s+(\d{1,2})(m|M|km|kM)\b", r"\1.\2\3\4\5", text)
    text = re.sub(r"(\d+)\s+(\d{1,2})\s+(\d{1,2})(m|M|km|kM)\b",  r"\1.\2\3\4",   text)
    text = re.sub(r"(\d+)\s+(\d{1,4})(m|M|km|kM)\b",              r"\1.\2\3",     text)

    # Fix 1080p (09/05/2026) : l'OCR lit parfois le "m" final comme un "0"
    # (zero), notamment quand le caractere "m" est mal segmente en bas resolution.
    # Cas observe : "313.13m -113.75m" lu comme "313 130 -113 75m" :
    #   - le "." du milieu est devenu un espace (deja gere par les regles ci-dessus)
    #   - le "m" est devenu un "0", donc "313.130" au lieu de "313.13m"
    # Resultat : 4 nombres au lieu de 3 -> parseur prend les 3 premiers et le z
    # -113.75m est ignore.
    # Solution : si on voit "<digits> <digits>0 " suivi par un "-" ou un autre
    # nombre, c'est que le "0" final est probablement un "m" mal lu. On fusionne
    # en "<digits>.<digits>m".
    # Conditions strictes pour eviter les faux positifs :
    #   - Le 2e fragment fait 2-4 chiffres dont le DERNIER est "0"
    #   - Pas de "." avant les chiffres (ne pas casser les vrais decimaux)
    #   - Suivi d'un caractere de fin de coord (espace puis "-", ou fin de ligne)
    text = re.sub(
        r"(?<![\d.])(\d+)\s+(\d{1,3})0(?=\s+[-\d])",
        r"\1.\2m",
        text
    )
    # Supprimer espace apres point decimal (ex: "808. 4356"   "808.4356")
    text = re.sub(r"(\d\.)\ +(\d)", r"\1\2", text)
    text = re.sub(r"(\d)\)(\d)", r"\1.\2", text)
    text = re.sub(r"(\d),(\d)",  r"\1.\2", text)
    # Caracteres parasites entre chiffres : / et \ sont souvent un point decimal
    # mal lu par OCR (ex: "7//74m" qui est 7.74m). Le remplacement par "." est
    # plus sur que par rien, car supprimer transformerait "7//74m" en "774m"
    # (erreur de facteur 100 sur la coord).
    text = re.sub(r"(\d)[|/\\]{1,2}(\d{1,3})(?=m|k|\b)", r"\1.\2", text)
    # Pour les cas "562/78/9" (plusieurs / au milieu), on supprime les / internes
    # APRES avoir traite le cas "simple" ci-dessus.
    text = re.sub(r"(\d)[|/\\]{1,2}(\d)", r"\1\2", text)
    # Supprimer / et \ en debut de nombre apres virgule/espace
    text = re.sub(r"([,\s])[/\\](\d)", r"\1\2", text)
    # Nombres entiers melanges chiffre/lettre finissant par km/m (OCR agressif) :
    # "618.0ol8km" -> "618.0018km" (o->0, l->1 dans le nombre)
    # Applique APRES la normalisation des unites km/kM/k0 -> km, pour etre sur
    # que le regex matche (?:km|m). On ne touche qu'aux sequences qui ressemblent
    # deja a un nombre (au moins 1 chiffre) suivi de km/m, pour ne pas casser
    # les noms de zones.
    def _fix_mixed_number(m):
        s = m.group(0)
        return s.translate(str.maketrans("oOQlI", "00011"))
    text = re.sub(r"\b[\d.oOQlI]*\d[\d.oOQlI]*(?:km|m)\b", _fix_mixed_number, text)

    # ============================================================
    # ETAPE 2 ter : decimales de km abimees  (Pyro, 28/08/2026)
    # ============================================================
    # En Pyro, l'affichage passe en km avec QUATRE decimales
    # ("-97.4531km"). Ces chiffres sont les plus petits glyphes du HUD, et
    # l'OCR y depose regulierement une lettre. Sur 7601 lectures reelles
    # du 28/08, 314 nombres etaient touches.
    #
    # Le degat ne vient pas de la lettre elle-meme : il vient de ce qu'elle
    # COUPE le nombre en deux. Le morceau de gauche perd son suffixe km et
    # repart en metres, le morceau de droite devient un nombre de plus, et
    # le triplet se decale.
    #
    #   "194,65g0km"  -> z = 195 m       au lieu de 194 650 m
    #   "-97 450gkm"  -> y = -97, z = 450  (la 4e valeur est jetee)
    #
    # Deux traitements, selon ce que le caractere vaut vraiment. Verifie en
    # comparant chaque lecture abimee aux lectures voisines immediates, ou
    # les autres decimales concordent :
    #
    #   '#' -> '4'  dans 100 % des cas (15 correspondances)
    #   'S' -> '5'  dans  89 % (19)
    #   'o' -> '0'  dans  88 % (66)  -- deja traite juste au-dessus
    #
    #   'g' -> '9'  dans 24 % SEULEMENT (208 correspondances, reparties sur
    #               les dix chiffres). Ce n'est pas une confusion de forme :
    #               c'est le marqueur d'un glyphe illisible. Le substituer
    #               serait faux trois fois sur quatre.
    #
    # Pour tout ce qui n'est pas fiable, on TRONQUE au premier caractere
    # illisible au lieu de deviner. Une decimale de km vaut 100 m, la
    # deuxieme 10 m, la troisieme 1 m : 82 % des atteintes tombent en 3e ou
    # 4e position, ou la troncature coute au plus 10 m. A comparer aux
    # 194 480 m d'erreur que produit le decoupage actuel.
    #
    # En dessous de deux decimales sures, on ne tronque PAS : on efface le
    # nombre. Le parser ne trouve alors que deux coordonnees et rejette la
    # lecture entiere -- un rejet coute un cycle d'un demi-tour, une
    # position fausse contamine la proximite audio et les balises.
    _DEC_FIABLES = str.maketrans("#SoO", "4500")

    def _reparer_decimales_km(m):
        entier, dec = m.group(1), m.group(2)
        dec = dec.translate(_DEC_FIABLES)
        if dec.isdigit():
            return f"{entier}.{dec}km"
        sures = re.match(r"\d*", dec).group(0)
        if len(sures) >= 2:
            return f"{entier}.{sures}km"
        # Effacement : aucun chiffre ne doit subsister, sinon le parser
        # le prendrait pour une coordonnee et decalerait le triplet.
        return "?"

    # Le separateur peut etre un point, une virgule, un ESPACE, ou deux
    # d'affilee ("-97,.4536km") : quand les decimales contiennent une
    # lettre, les regles de reconstitution plus haut ne s'appliquent pas
    # -- elles exigent toutes des chiffres. C'est pour ca que le motif
    # accepte ici ce qu'elles auraient normalise.
    #
    # L'unite est acceptee dans TOUTES ses variantes OCR (kM, kI, k0, ki,
    # kU...) et reecrite en "km". La normalisation d'unite plus haut ne
    # peut pas s'en charger : elle exige des chiffres propres juste avant
    # le "k", ce qui n'est jamais le cas quand la derniere decimale est
    # abimee. Chacune attendait l'autre, et "194.665gkM" passait entre les
    # deux.
    text = re.sub(r"(\d)\s*[.,]\s*[.,]\s*(\d)", r"\1.\2", text)
    text = re.sub(
        r"(-?\d+)[.,\s]{1,3}(\d[0-9a-zA-Z_#/*]{0,5}?)"
        r"k[mMNuUiIlLjJDd0-9]{0,3}(?![0-9a-zA-Z])",
        _reparer_decimales_km, text)

    # Corriger "808 , 4524km"   "808.4524km" (espace + virgule OCR)
    text = re.sub(r"(\d)\s*,\s*(\d{4}k)", r"\1.\2", text)
    # Corriger "808 . 4524km"   "808.4524km" (espace + point OCR)
    text = re.sub(r"(\d)\s*\.\s*(\d{4}k)", r"\1.\2", text)
    # Corriger "562 7800km"   "562.7800km" (espace seul)
    text = re.sub(r"(\d) (\d{4}k)", r"\1.\2", text)
    # Caracteres parasites entre chiffres (barre de lumiere SC, guillemets, degres...)
    # NE PAS inclure \s dans la classe : les espaces entre chiffres a l'interieur
    # d'un nom de zone (ex: "size04 002 int-001") ne doivent pas etre transformes
    # en points. Les cas d'espaces entre coords sont deja geres par la regle
    # "(\d+)\s+(\d{1,3})(m|km)\b" plus haut qui requiert l'unite m/km derriere.
    text = re.sub(r'(\d)["\u00b0\u00ae\u00a9|!]{1,3}(\d)', r'\1.\2', text)
    # [NOMS 03/09/2026] Les deux regles ci-dessous s'appliquaient a TOUTE
    # la ligne, nom de zone compris, sans garde d'unite. Un nom comme
    # "glaciemring_segment_mission_genrl_002-007" devenait "..._002.007" ;
    # le groupe <n> de _PAT_FIRST_CONTAINER n'accepte pas le point, le
    # motif n'atteignait plus "Pos:" et le container N'ETAIT JAMAIS LU --
    # ni par la boucle principale (proximite audio), ni par la capture de
    # hierarchie (balise). Constate le 03/09 sur une mission Nyx : balise
    # partie sans container, "Position inconnue", HUD pourtant net.
    #
    # Le commentaire de la regle des parasites, plus haut, dit deja qu'il
    # ne faut pas toucher aux chiffres a l'interieur d'un nom de zone ;
    # ces deux regles avaient ete ajoutees sans le meme garde. On exige
    # maintenant une unite (m/km) juste derriere, comme les autres regles
    # de reconstitution decimale : un tiret ou un underscore entre
    # chiffres n'est un separateur decimal perdu que dans une coordonnee.
    # Le second groupe s'arrete a l'unite : "002-007 Pos" n'a pas d'unite,
    # "808-4524km" en a une. "M" majuscule accepte : les regles des
    # decimales eclatees, plus haut, le tolerent encore a ce stade.
    text = re.sub(r"(\d)-(\d{3,})(?=\s*k?[mM]\b)", r"\1.\2", text)
    # Underscore parasite OCR entre 2 nombres (ex: "97 _ 72m" -> "97.72m")
    text = re.sub(r"(\d)\s*_\s*(\d+)(?=\s*k?[mM]\b)", r"\1.\2", text)
    # Supprimer les espaces dans les grands nombres (km, solar system coords)
    # IMPORTANT : on ne touche PAS aux coords en m pour eviter "1085 1.47m" -> "10851.47m"
    # Applique uniquement aux nombres qui finissent par "km" (coordonnees solar system).
    # Execute 2 fois pour gerer "9641670 6501 2km" -> "9641670.6501.2km"
    for _ in range(2):
        text = re.sub(r"(\d+)\s+(\d{3,4}(?:\.\d+)?)\s*km", r"\1.\2km", text)

    # ---- Reconstruction des points decimaux absorbes par OCR ----
    # L'overlay SC affiche les coords en m avec 2 decimales : "0.97m", "12.52m".
    # Parfois l'OCR absorbe completement le point : "0.97m" -> "97m", "7.74m" -> "774m".
    # Dans une ligne Pos: ...m, un entier sans decimale est anormal :
    #   - dans un vaisseau/interior, les coords sont < ~300m et toujours avec decimales
    #   - un entier a 2-3 chiffres (>= 10) est donc probablement une decimale perdue
    # Heuristique : on cible les entiers entre 10 et 999 immediatement suivis de 'm'
    # (pas km) dans un contexte "Pos:". On divise par 100 et on insere le point.
    # Ne pas toucher aux coords deja decimales, ni aux coords < 10 (ambigu).
    # Ne pas toucher aux km (coords planetaires qui peuvent etre de gros entiers).
    def _fix_missing_decimal(m):
        full = m.group(0)
        value = int(m.group(1))
        # Valeur de 2 chiffres (10-99) : probablement X.XX -> X.Y+ separe differemment
        # Ex: "97m" -> "0.97m"  (1 chiffre + 2 decimales coincees)
        # Valeur de 3 chiffres (100-999) : probablement Y.YY ou XY.Z
        # Ex: "774m" -> "7.74m"
        if value < 100:
            # 2 chiffres : 0.XX
            return f"0.{value:02d}m"
        else:
            # 3 chiffres : X.YY (centaine = partie entiere, reste = decimales)
            return f"{value // 100}.{value % 100:02d}m"
    # On cherche dans le texte apres un "Pos:" pour ne toucher que les coords
    # et pas d'autres nombres parasites.
    # D'abord, extraire la zone Pos:...jusqu'au prochain | ou fin de ligne
    def _fix_pos_line(pos_match):
        prefix = pos_match.group(1)
        pos_content = pos_match.group(2)
        # Dans ce contenu, chercher les "<entier>m" (sans point/virgule avant) et fix
        # On ne veut pas toucher "12.34m" ni "295km"
        fixed = re.sub(
            r"(?<![.\d])(\b\d{2,3})m\b",   # entier 2-3 chiffres suivi de m (pas km)
            _fix_missing_decimal,
            pos_content
        )
        return prefix + fixed
    # Appliquer uniquement dans une ligne "Pos:..."
    text = re.sub(
        r"([Pp][o0O]s\s*[:\s]\s*)([^|]*)",
        _fix_pos_line,
        text
    )

    return text


# ======================================================================
# Utilitaires geometriques
# ======================================================================

# [PROXIMITE VERTICALE 28/07/2026] Facteur applique a dz A L'INTERIEUR
# DES VAISSEAUX uniquement.
#
# Probleme : la portee de proximite est une SPHERE de 30 m. Un joueur
# situe 2 m au-dessus, sur le pont superieur, est donc a 2 m — soit dans
# la zone de volume plein (RADIUS_TRIGGER = 5 m), exactement comme s'il
# etait a cote. La cloison entre les ponts n'existe pas pour le calcul.
#
# Correction : multiplier dz avant la racine transforme la sphere en
# ellipsoide aplati. Avec un facteur 10, 2 m de denivele comptent comme
# 20 m et donnent 16 % de volume au lieu de 100 %.
#
# Pourquoi un facteur eleve : le volume est PLEIN sous 5 m. Un facteur
# inferieur a 2,5 ne changerait donc rien a 2 m de denivele.
#
# Pourquoi une ponderation et non un seuil : la courbe reste continue.
# Un seuil vertical franc ferait clignoter la voix d'un joueur pile a la
# limite au moindre bruit de lecture OCR.
#
# Pourquoi les vaisseaux SEULEMENT : ailleurs, un denivele n'implique pas
# de cloison. Sur une planete, dans une grotte, un hangar ou une station,
# quelqu'un 3 m plus haut sur une passerelle ou une caisse doit rester
# audible normalement. Les stations et hangars gardent donc la bulle.
#
# Le repere de coordonnees est LOCAL au vaisseau : Z reste le haut du
# vaisseau quelle que soit son orientation, y compris en manoeuvre.
VERTICAL_WEIGHT_FACTOR = 10.0

_KNOWN_ZONES_SHIPS_NORM = frozenset(
    re.sub(r"[_\s-]+", "_", z.strip().lower()) for z in _KNOWN_ZONES_SHIPS
)


def is_ship_zone(zone_name: str) -> bool:
    """True si la zone est un vaisseau connu.

    Un vaisseau absent de la whitelist renvoie False : la ponderation ne
    s'applique pas et le comportement reste celui d'aujourd'hui. C'est
    une degradation sure — au pire on n'attenue pas, jamais l'inverse.
    """
    if not zone_name:
        return False
    z = re.sub(r"[_\s-]+", "_", str(zone_name).strip().lower())
    return z in _KNOWN_ZONES_SHIPS_NORM


def distance(a: dict, b: dict, z_weight: float = 1.0) -> float:
    """Distance euclidienne 3D entre deux positions {x, y, z}, en metres.
    La cle 'zone' (si presente) est ignoree.

    z_weight multiplie l'ecart vertical avant la racine (1.0 = neutre,
    comportement historique). Voir VERTICAL_WEIGHT_FACTOR ci-dessus.

    Note : ne considere PAS les containers / vaisseaux. Pour CircusVOIP
    qui a une logique container-aware, utilisez votre propre fonction
    distance qui regarde container_id avant d'appeler celle-ci."""
    import math as _m
    dx = a.get("x", 0) - b.get("x", 0)
    dy = a.get("y", 0) - b.get("y", 0)
    dz = (a.get("z", 0) - b.get("z", 0)) * z_weight
    return _m.sqrt(dx * dx + dy * dy + dz * dz)


def compute_proximity_volume(
    d: float,
    audible_range: float = AUDIBLE_RANGE_M,
    force_short: bool = False,
) -> float:
    """Calcule un volume normalise [0.0, 1.0] selon la distance.

    Mode normal (force_short=False) : zone trigger 100% jusqu'a
    RADIUS_TRIGGER, puis fondu QUADRATIQUE entre RADIUS_TRIGGER et
    audible_range. Au-dela : silence.

    Mode chuchotement (force_short=True) : 1.0 jusqu'a 5m, 0.0 au-dela
    (coupure nette). Utile pour modeliser les conversations discretes.

    Historique de la courbe :
    - v1 (linear) : (audible_range - d) / (audible_range - trigger)
      Trop douce : a 10m on etait encore a 0.80, ce qui donnait
      l'impression d'entendre les autres trop loin. Tests joueurs
      "le son ne diminue pas assez vite" (06/05/2026).
    - v2 (quadratique, actuelle) : t = (audible_range - d) / (audible_range - trigger)
      retourne t**2. Decroissance plus rapide au debut (a 10m -> 0.64,
      a 15m -> 0.36) tout en gardant une longue queue audible jusqu'a
      30m. Plus naturelle car proche de la perception humaine du volume.

    Note : contrairement a la version d'origine de CircusVOIP, cette
    fonction ne consulte pas d'etat global. Le caller est responsable
    de passer force_short=True si l'emetteur est en chuchotement.

    IMPORTANT : si on modifie cette formule, modifier aussi
    _proximity_volume dans circusvoip_mannequin.py pour que les volumes
    calcules par le mannequin et le client restent identiques."""
    if force_short:
        return 1.0 if d <= 5.0 else 0.0
    if d <= RADIUS_TRIGGER:
        return 1.0
    if d >= audible_range:
        return 0.0
    t = (audible_range - d) / (audible_range - RADIUS_TRIGGER)
    return t * t


# ======================================================================
# Capture d'ecran (mss)
# ======================================================================
# Sert au scan du casque (boussole) et a l'image jointe au compte rendu
# de l'app Urgence. La lecture du HUD, elle, est faite par Circus OCR.

import math

# Imports paresseux : cv2, numpy et mss ne sont charges qu'a la premiere
# capture (capture_region appelle _ensure_imaging).
_cv2 = None
_np = None
_mss = None

def _ensure_imaging():
    """Lazy-load cv2, numpy, mss au 1er besoin."""
    global _cv2, _np, _mss
    if _cv2 is None:
        import cv2 as _c
        _cv2 = _c
    if _np is None:
        import numpy as _n
        _np = _n
    if _mss is None:
        import mss as _m
        _mss = _m


# v0.2 (optim perf) : cache MSS thread-local.
# Avant : `with _mss.mss() as sct:` etait dans capture_region(), recree a
# chaque appel (-> 10-20 fois/s en jeu). Recreer le contexte GDI Windows
# coute ~5-10ms a chaque fois.
# Maintenant : un instance MSS par thread (mss n'est pas thread-safe :
# .grab() partage un buffer interne, donc instance par thread). On utilise
# threading.local() qui isole automatiquement les attributs par thread.
import threading as _threading_mss
_mss_tls = _threading_mss.local()

def _get_mss_instance():
    """Retourne un instance mss.mss() unique pour le thread appelant.
    Cree au 1er appel par thread, reutilise ensuite. Reste vivant jusqu'a
    la fin du thread (mss.mss() libere ses ressources GDI au gc)."""
    sct = getattr(_mss_tls, "sct", None)
    if sct is None:
        sct = _mss.mss()
        _mss_tls.sct = sct
    return sct

import time as _dbg_time

# ----------------------------------------------------------------------
# Callbacks pre/post capture (v0.2 alpha 009)
# ----------------------------------------------------------------------
# Permettent au client d'agir juste avant et juste apres CHAQUE capture
# MSS faite par capture_region(). Use case : cacher le masque DisplayInfo
# pendant la capture pour que MSS voie l'image SC pure (sinon le masque
# pollue l'image). Reactiver immediatement apres.
#
# Les callbacks sont optionnels. Si None, capture_region marche comme
# avant. Le client les set via set_capture_callbacks(pre_cb, post_cb).
#
# IMPORTANT : ces callbacks tournent dans le thread qui capture (pas le
# thread Qt). Si le callback doit toucher a l'UI Qt, il doit utiliser
# QMetaObject.invokeMethod avec BlockingQueuedConnection pour synchroniser
# avec le thread Qt principal. Le client gere ce detail dans son
# implementation. Ici on appelle juste le callback en sync.
#
# Tout est en try/except : si un callback plante, on continue la capture
# normalement (la capture ne doit JAMAIS etre cassee par une feature
# secondaire comme le masque).
_pre_capture_cb = None   # callable() ou None
_post_capture_cb = None  # callable() ou None


def set_capture_callbacks(pre_cb, post_cb):
    """Branche des callbacks appeles autour de chaque capture_region().
    Passer (None, None) pour les debrancher."""
    global _pre_capture_cb, _post_capture_cb
    _pre_capture_cb = pre_cb
    _post_capture_cb = post_cb


def capture_region(region):
    # Hook pre-capture (v0.2). Typiquement : cacher le masque DisplayInfo
    # le temps de la capture pour que MSS voie l'image SC sans pollution.
    # En cas d'echec du callback, on log mais on continue : la capture
    # doit avoir lieu, quitte a etre polluee.
    pre_cb = _pre_capture_cb
    if pre_cb is not None:
        try:
            pre_cb()
        except Exception as e:
            try:
                _logger(f"[CAPTURE] pre_cb KO (ignore) : {e}")
            except Exception:
                pass
    try:
        # Personne n'initialise plus cv2/numpy/mss avant nous (c'etait le
        # lecteur l'OCR) : sans cet appel, la premiere capture plantait.
        _ensure_imaging()
        # v0.2 (optim perf) : MSS reutilise via thread-local cache au lieu
        # d'etre recree a chaque appel. Voir _get_mss_instance() plus haut.
        sct = _get_mss_instance()
        raw = sct.grab(region)
        img = _np.frombuffer(raw.bgra, dtype=_np.uint8).reshape(raw.height, raw.width, 4)
        return _cv2.cvtColor(img, _cv2.COLOR_BGRA2BGR)
    finally:
        # Hook post-capture : reactiver le masque, MEME si grab a leve.
        # Le finally garantit qu'on ne laisse jamais le masque cache si
        # une exception survient pendant la capture.
        post_cb = _post_capture_cb
        if post_cb is not None:
            try:
                post_cb()
            except Exception as e:
                try:
                    _logger(f"[CAPTURE] post_cb KO (ignore) : {e}")
                except Exception:
                    pass


# ----------------------------------------------------------------------
# Capture impossible (BitBlt: Acces refuse, etc.) : etat + backoff
# ----------------------------------------------------------------------
# Quand Windows refuse la capture d'ecran, mss leve une ScreenShotError
# ("...BitBlt...Acces refuse..."). Cause exacte non identifiee en
# production (vu en test : Skywat 10 098 erreurs en 2 min, TheMaster
# 2 814 en 1 min). Hypotheses possibles non confirmees : Fullscreen
# Exclusive, session Windows verrouillee, anti-cheat, autre logiciel de
# capture. Sans backoff, la boucle OCR retentait en continu et generait :
#   - 302 tentatives/sec mesurees en test
#   - ~10 000 lignes "[COORDS ERR] BitBlt: Acces refuse" en 2 minutes
# Cet etat module-level gere :
#   - Detection des erreurs de capture repetees (mot-cle "BitBlt" ou
#     "screenshot" dans le message d'exception)
#   - Sleep adaptatif : 100ms apres 1er echec, 500ms apres 3, 1s apres 10,
#     2s apres 30 (cap a 2s pour reprendre rapidement quand la capture
#     redevient disponible)
#   - Log dedup : un seul message "[CAPTURE INDISPONIBLE]" au debut, un
#     seul "[CAPTURE OK]" a la reprise, plus un rappel toutes les 30s
#     pendant l'incident pour ne pas perdre la trace
_capture_fail_streak = 0     # nombre d'echecs consecutifs
_capture_fail_logged = False # True quand le 1er log d'echec a ete emis
_capture_fail_t0 = 0.0       # timestamp du 1er echec de la serie
_capture_fail_last_reminder = 0.0  # timestamp du dernier rappel periodique

def _is_capture_unavailable_error(exc: Exception) -> bool:
    """Detecte les erreurs typiques de 'capture refusee' Windows :
    BitBlt (mss/gdi32), screenshot, GetDC, etc. Insensible a la casse,
    insensible aux variantes de message (FR/EN, '...refuse', '...denied')."""
    msg = str(exc).lower()
    # Mots-cle qui apparaissent dans les erreurs mss/Windows quand la
    # capture echoue pour raison d'acces : on est tolerant aux variantes
    # de wording entre versions de mss et locales Windows.
    keywords = ("bitblt", "screenshot", "getdc", "createcompatible")
    return any(k in msg for k in keywords)

def _capture_with_backoff(region):
    """Wrapper sur capture_region avec gestion des echecs Windows
    (BitBlt: Acces refuse, etc.). Sleep adaptatif et log dedup.
    Reste compatible : retourne l'image en cas de succes, leve l'exception
    en cas d'echec NON lie a la capture (pour ne pas masquer d'autres bugs)."""
    global _capture_fail_streak, _capture_fail_logged, _capture_fail_t0
    global _capture_fail_last_reminder

    try:
        img = capture_region(region)
    except Exception as e:
        if not _is_capture_unavailable_error(e):
            # Erreur differente (region invalide, mss casse, etc.) : on ne
            # silence pas, on laisse remonter pour ne pas cacher un vrai bug.
            raise

        # Erreur de capture identifiee : applique le backoff
        _capture_fail_streak += 1
        now = _dbg_time.time()
        if _capture_fail_streak == 1:
            _capture_fail_t0 = now
            _capture_fail_last_reminder = now

        # Log : 1x au 1er echec, puis rappel toutes les 30s d'incident
        if not _capture_fail_logged:
            _capture_fail_logged = True
            _logger(
                f"[CAPTURE INDISPONIBLE] {e} - backoff actif, "
                f"retentatives a cadence reduite."
            )
        elif now - _capture_fail_last_reminder >= 30.0:
            _capture_fail_last_reminder = now
            elapsed = int(now - _capture_fail_t0)
            _logger(
                f"[CAPTURE INDISPONIBLE] toujours bloque depuis {elapsed}s "
                f"({_capture_fail_streak} echecs)"
            )

        # Sleep adaptatif : monte progressivement pour ne pas bouffer le CPU
        # mais reste reactif quand l'utilisateur repasse en Borderless.
        if _capture_fail_streak < 3:
            sleep_s = 0.1
        elif _capture_fail_streak < 10:
            sleep_s = 0.5
        elif _capture_fail_streak < 30:
            sleep_s = 1.0
        else:
            sleep_s = 2.0
        _dbg_time.sleep(sleep_s)
        raise  # laisse l'appelant savoir que la capture a echoue
    else:
        # Succes : reset la machine d'etat si on etait en panne
        if _capture_fail_logged:
            now = _dbg_time.time()
            elapsed = now - _capture_fail_t0
            _logger(
                f"[CAPTURE OK] capture restauree apres {elapsed:.0f}s "
                f"({_capture_fail_streak} echecs cumules)"
            )
            _capture_fail_logged = False
            _capture_fail_t0 = 0.0
            _capture_fail_last_reminder = 0.0
        _capture_fail_streak = 0
        return img



_INTERIOR_KEYWORDS = [
    "hangar", "reststop", "station", "ship", "interior",
    "solarsystem", "solar_system", "spaceport", "platform",
]


# Completez au fur et a mesure des tests
_ZONE_MAP = {
    #    Stanton                               
    "stanton":    ("Stanton", "",          ""),

    # Hurston   aliases numeriques SC
    "hurston":    ("Stanton", "Hurston",   "Hurston"),
    "stanton1":   ("Stanton", "Hurston",   "Hurston"),
    "arial":      ("Stanton", "Hurston",   "Arial"),
    "stanton1a":  ("Stanton", "Hurston",   "Arial"),
    "aberdeen":   ("Stanton", "Hurston",   "Aberdeen"),
    "stanton1b":  ("Stanton", "Hurston",   "Aberdeen"),
    "magda":      ("Stanton", "Hurston",   "Magda"),
    "stanton1c":  ("Stanton", "Hurston",   "Magda"),
    "ita":        ("Stanton", "Hurston",   "Ita"),
    "stanton1d":  ("Stanton", "Hurston",   "Ita"),
    # Crusader   aliases numeriques SC
    "crusader":   ("Stanton", "Crusader",  "Crusader"),
    "stanton2":   ("Stanton", "Crusader",  "Crusader"),
    "cellin":     ("Stanton", "Crusader",  "Cellin"),
    "stanton2a":  ("Stanton", "Crusader",  "Cellin"),
    "daymar":     ("Stanton", "Crusader",  "Daymar"),
    "stanton2b":  ("Stanton", "Crusader",  "Daymar"),
    "yela":       ("Stanton", "Crusader",  "Yela"),
    "stanton2c":  ("Stanton", "Crusader",  "Yela"),
    # ArcCorp   aliases numeriques SC
    "arccorp":    ("Stanton", "ArcCorp",   "ArcCorp"),
    "stanton3":   ("Stanton", "ArcCorp",   "ArcCorp"),
    "lyria":      ("Stanton", "ArcCorp",   "Lyria"),
    "stanton3a":  ("Stanton", "ArcCorp",   "Lyria"),
    "wala":       ("Stanton", "ArcCorp",   "Wala"),
    "stanton3b":  ("Stanton", "ArcCorp",   "Wala"),
    # MicroTech   aliases numeriques SC (stanton4, stanton4a, etc.)
    "microtech":  ("Stanton", "MicroTech", "MicroTech"),
    "stanton4":   ("Stanton", "MicroTech", "MicroTech"),
    "calliope":   ("Stanton", "MicroTech", "Calliope"),
    "stanton4a":  ("Stanton", "MicroTech", "Calliope"),
    "clio":       ("Stanton", "MicroTech", "Clio"),
    "stanton4b":  ("Stanton", "MicroTech", "Clio"),
    "euterpe":    ("Stanton", "MicroTech", "Euterpe"),
    "stanton4c":  ("Stanton", "MicroTech", "Euterpe"),
    #    Pyro                                  
    # Noms techniques SC (debug overlay Zone:) :
    # pyro1 = Pyro I        pyro2 = Monox (planete)
    # pyro3 = Bloom (planete) pyro4 = Pyro IV
    # pyro5 = Pyro V (gaz)  pyro6 = Terminus (planete)
    # pyro5a=Ignis  pyro5b=Vatra  pyro5c=Adir
    # pyro5d=Fairo  pyro5e=Fuego  pyro5f=Vuur
    "pyro":       ("Pyro",    "",          ""),
    "pyro1":      ("Pyro",    "Pyro I",    "Pyro I"),
    "pyro2":      ("Pyro",    "Pyro II",   "Monox"),
    "pyro3":      ("Pyro",    "Pyro III",  "Bloom"),
    "pyro4":      ("Pyro",    "Pyro IV",   "Pyro IV"),
    "pyro5":      ("Pyro",    "Pyro V",    "Pyro V"),
    "pyro6":      ("Pyro",    "Pyro VI",   "Terminus"),
    # Lunes Pyro V
    "pyro5a":     ("Pyro",    "Pyro V",    "Ignis"),
    "pyro5b":     ("Pyro",    "Pyro V",    "Vatra"),
    "pyro5c":     ("Pyro",    "Pyro V",    "Adir"),
    "pyro5d":     ("Pyro",    "Pyro V",    "Fairo"),
    "pyro5e":     ("Pyro",    "Pyro V",    "Fuego"),
    "pyro5f":     ("Pyro",    "Pyro V",    "Vuur"),
    # Alias noms litteraux (retrocompatibilite)
    "monox":      ("Pyro",    "Pyro II",   "Monox"),
    "bloom":      ("Pyro",    "Pyro III",  "Bloom"),
    "terminus":   ("Pyro",    "Pyro VI",   "Terminus"),
    "ignis":      ("Pyro",    "Pyro V",    "Ignis"),
    "vatra":      ("Pyro",    "Pyro V",    "Vatra"),
    "adir":       ("Pyro",    "Pyro V",    "Adir"),
    "fairo":      ("Pyro",    "Pyro V",    "Fairo"),
    "fuego":      ("Pyro",    "Pyro V",    "Fuego"),
    "vuur":       ("Pyro",    "Pyro V",    "Vuur"),
    #    Nyx                                   
    "nyx":        ("Nyx",     "",          ""),
    "delamar":    ("Nyx",     "Delamar",   "Delamar"),
}


# ======================================================================
# Noms publics
# ======================================================================
# Memes objets que les fonctions privees ci-dessus, sans le prefixe _.
# Les noms prives restent utilisables.
are_containers_similar = _are_containers_similar
is_cave_container      = _is_cave_container
is_big_hangar          = _is_big_hangar
is_echo_container      = _is_echo_container
capture_with_backoff   = _capture_with_backoff
parse_coords           = _parse_coords
normalize_numbers      = _normalize_numbers
pretty_container_name  = _pretty_container_name

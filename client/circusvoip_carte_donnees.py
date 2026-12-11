# -*- coding: utf-8 -*-
"""
circusvoip_carte_donnees
========================

Donnees et calculs de l'app Carte du CircusPhone, sans Qt ni OpenGL : ce
module sert aussi bien au dessin (OpenGL) qu'au partage des marqueurs et aux
tests.

Contenu :
  - ASTRES : Stanton et Pyro (positions et rayons reels, tag du HUD, carte),
    et l'etoile de Nyx ;
  - LIEUX_SYSTEME / lieux_systeme() : lieux rattaches a l'etoile (Stanton :
    stations de Lagrange, gateways, bases minieres ; Nyx : Levski,
    gateways, stations, points de transit) ;
  - astre_de_zone() : nom de zone lu sur le HUD -> astre ;
  - lat_lon_alt() : coordonnees locales a l'astre -> latitude, longitude,
    altitude ;
  - position_carte() : chaine de lignes Zone/Pos du HUD -> ce que la carte
    doit montrer (astre et point, espace du systeme, ou position inconnue) ;
  - disposition_systeme / disposition_region / disposition_astre : placement
    des astres dans les trois vues (distances comprimees pour l'affichage) ;
  - fichier_carte() : carte d'un astre (reduite 512 px ou d'origine).

Sources : positions et rayons de scunpacked-data (starmap_positions.json,
starmap.json) ; cartes de Kainan (celles d'OreMap). Plan :
claude/PLAN_PROTO_CARTE_3D.md (projet CircusVOIP).

A VERIFIER EN JEU (etape 3 du plan) : le sens des axes. Les constantes
POLE_LOCAL et AXES_SYSTEME portent les hypotheses ; elles se corrigent ici
sans toucher au reste.
"""

from __future__ import annotations

import math
import os
import re

# ----------------------------------------------------------------------
#  Les astres
# ----------------------------------------------------------------------
# (nom, systeme, genre, parent, x en Gm, y en Gm, rayon en km, tag du HUD)
# 2.38 : positions au metre (9 decimales en Gm), sans arrondi : avec
# l'arrondi a 100 km, les releves tombaient a 40-55 km ; a pleine precision,
# a moins d'un metre. Rayons au metre (Size de scunpacked ; avant : arrondis a
# 100 m, jusqu'a 35 m d'ecart sur l'altitude).
# genre : "etoile", "planete" (orbite l'etoile), "lune" (orbite une planete).
# Pyro IV est rangee par les donnees du jeu sous Pyro V : traitee en lune.
# Lunes de microTech (01/12) : scunpacked les place a l'oppose exact de
# microTech (meme distance, direction a 180 degres) ; Kainan confirme en jeu
# qu'elles etaient mal placees. Positions de Valalol (2023), d'accord avec
# une extraction de la 4.10. Les lieux de leur surface ne changent pas (memes
# coordonnees locales dans les deux sources).
_ASTRES = [
    ("Stanton",   "Stanton", "etoile",  None,        0.0,      0.0,     696000.000, "Stanton"),
    ("Hurston",   "Stanton", "planete", "Stanton",   12.850457093,    0.000000000,     1000.000, "Stanton1"),
    ("Arial",     "Stanton", "lune",    "Hurston",   12.892673309,   -0.031476129,       344.500, "Stanton1a"),
    ("Aberdeen",  "Stanton", "lune",    "Hurston",   12.905757636,    0.040955551,       274.000, "Stanton1b"),
    ("Magda",     "Stanton", "lune",    "Hurston",   12.792686359,   -0.074464581,       340.833, "Stanton1c"),
    ("Ita",       "Stanton", "lune",    "Hurston",   12.830194716,    0.114913609,       325.000, "Stanton1d"),
    ("Crusader",  "Stanton", "planete", "Stanton",  -18.962176000,   -2.664960000,     7450.000, "Stanton2"),
    ("Cellin",    "Stanton", "lune",    "Crusader",  -18.987611119,   -2.709009661,       260.333, "Stanton2a"),
    ("Daymar",    "Stanton", "lune",    "Crusader",  -18.930539540,   -2.610158765,       295.167, "Stanton2b"),
    ("Yela",      "Stanton", "lune",    "Crusader",  -19.022916799,   -2.613996152,       313.000, "Stanton2c"),
    ("ArcCorp",   "Stanton", "planete", "Stanton",   18.587664740,  -22.151916920,       800.000, "Stanton3"),
    ("Lyria",     "Stanton", "lune",    "ArcCorp",   18.703607172,  -22.121650134,       223.000, "Stanton3a"),
    ("Wala",      "Stanton", "lune",    "ArcCorp",   18.379649310,  -22.000466768,       283.833, "Stanton3b"),
    ("microTech", "Stanton", "planete", "Stanton",   22.462085252,   37.185744965,     1000.000, "Stanton4"),
    ("Calliope",  "Stanton", "lune",    "microTech",   22.398369308,   37.168840679,       240.333, "Stanton4a"),   # Valalol
    ("Clio",      "Stanton", "lune",    "microTech",   22.476728221,   37.091020074,       337.167, "Stanton4b"),   # Valalol
    ("Euterpe",   "Stanton", "lune",    "microTech",   22.488109736,   37.081123565,       212.833, "Stanton4c"),   # Valalol
    # Pyro (2.35) : releve de Kainan a l'OM-1 de Terminus (02/12, ligne
    # SolarSystem du HUD) : meme distance a l'etoile que scunpacked (33 km
    # pres) mais direction tournee de -85,23 degres ; la carte du jeu montre
    # le meme ordre des astres autour de l'etoile (pas de miroir). Tout Pyro
    # est donc tourne de -85,23 degres autour de l'etoile ; Terminus a sa
    # position relevee. Confirme par le releve a l'OM-1 de Pyro V (02/12) :
    # 42 km d'ecart (arrondi de la table), angle identique ; Pyro V a sa
    # position relevee.
    ("Pyro",      "Pyro",    "etoile",  None,        0.0,      0.0,       57072.000, "Pyro"),
    ("Pyro I",    "Pyro",    "planete", "Pyro",   -7.920920778,   -2.386976521,       411.700, "Pyro1"),
    ("Monox",     "Pyro",    "planete", "Pyro",    6.057267193,   -8.724931007,       529.500, "Pyro2"),
    ("Bloom",     "Pyro",    "planete", "Pyro",  -16.103894524,    7.587938620,       413.900, "Pyro3"),
    ("Pyro V",    "Pyro",    "planete", "Pyro",   -3.912426375,  -42.758732323,     7812.300, "Pyro5"),   # releve OM-1 (02/12)
    ("Pyro IV",   "Pyro",    "lune",    "Pyro V",   -3.704137184,  -43.071659033,       321.400, "Pyro4"),   # releve OM-1 (02/12)
    ("Ignis",     "Pyro",    "lune",    "Pyro V",   -3.965335045,  -42.774798471,       393.170, "Pyro5a"),
    ("Vatra",     "Pyro",    "lune",    "Pyro V",   -3.889836836,  -42.688068138,       365.810, "Pyro5b"),
    ("Adir",      "Pyro",    "lune",    "Pyro V",   -3.815640953,  -42.729093289,       431.000, "Pyro5c"),
    ("Fairo",     "Pyro",    "lune",    "Pyro V",   -3.946434687,  -42.879838445,       392.240, "Pyro5d"),
    ("Fuego",     "Pyro",    "lune",    "Pyro V",   -3.780112011,  -42.827195789,       465.670, "Pyro5e"),
    ("Vuur",      "Pyro",    "lune",    "Pyro V",   -4.049991904,  -42.648947030,       452.830, "Pyro5f"),
    ("Terminus",  "Pyro",    "planete", "Pyro",  -48.118273977,   48.503131052,       285.000, "Pyro6"),   # releve OM-1 (02/12)
    # Nyx (02/12, demande de Kainan) : l'etoile seule. Nyx I, II et III sont
    # marquees « [NOT CURRENTLY ACCESSIBLE] » dans les donnees du jeu (Kainan :
    # Nyx II et III pas encore en jeu, Nyx I a la prochaine version Live) ;
    # Delamar n'existe plus en tant que tel (Kainan) : seul Levski reste, dans
    # LIEUX_SYSTEME. Rayon de l'etoile : celui des donnees (57 072 km, le meme
    # que Pyro).
    ("Nyx",       "Nyx",     "etoile",  None,        0.0,      0.0,       57072.000, "Nyx"),
    # Nyx I (2.45) : en jeu (releves de Kainan du 03/12). Position : OM-1
    # (SolarSystem, au metre) ; rayon : 1 000 km des donnees, confirme par un
    # releve au niveau de la mer (centre a ~1 000 km). Carte de surface (2.46) :
    # essai perso, decoupe de la carte equirectangulaire d'une fiche VerseGuide
    # (316 x 158 px agrandie), exclue de la version autonome partagee.
    ("Nyx I",     "Nyx",     "planete", "Nyx",       6.469339220,  -3.794425469,   1000.000, "Nyx1"),
]

ASTRES = {
    a[0]: {"nom": a[0], "systeme": a[1], "genre": a[2], "parent": a[3],
           "x_gm": a[4], "y_gm": a[5], "rayon_km": a[6], "tag": a[7],
           "carte": "surface_" + a[0].replace(" ", "_") + ".jpg"}
    for a in _ASTRES
}
SYSTEMES = ("Stanton", "Pyro", "Nyx")

# Lieux rattaches directement a l'etoile (pas a un astre), vus dans la vue
# systeme : (nom, categorie, x, y, z en Gm au metre, libelle). Generes depuis
# scunpacked-data (starmap_positions.json) : enfants visibles de l'etoile,
# hors planetes. z compte : les gateways de Stanton sont hors du plan (Nyx
# Gateway a 20 Gm au-dessus). Categorie (couleur de la carte) et libelle
# d'apres le nom et l'icone de CIG : base miniere -> site ; station de
# Lagrange, gateway, Wikelo Emporium, autre station -> orbite ; zone
# d'atterrissage -> ville ; point de transit, point de Lagrange -> om.
# Stanton (2.31, Kainan : « tout affiche, je ferai un tri apres »), Nyx
# (2.29) et Pyro (2.42, Kainan : « les elements de Pyro qui ne sont pas les
# astres » ; plus les 6 amas rattaches a Pyro V ; libelles d'apres les
# descriptions de CIG : RMB = remote mining base, RAB = remote asteroid base,
# hors service). 2.43 (Kainan : « certaines stations sont des points
# Lagrange ») : 11 stations de Pyro sont sur un point de Lagrange (sur
# l'orbite de leur planete, ou a 0,9 / 1,1 fois son rayon d'orbite, comme les
# reperes PYRx Ly ; aux points sans repere) -> « Station de Lagrange » :
# Checkmate (L4 de Pyro II, description), Starlight Service Station (L1 de
# Pyro III, description), PYAM-SUPVISR-3-4 et 3-5 (L4 et L5 de Pyro III),
# Patch City (L3 de Pyro III), Gaslight (L2 de Pyro V), Rod's Fuel 'N
# Supplies et Rat's Nest (L4 / L5 de Pyro V), Endgame (L3 de Pyro VI),
# Megumi Refueling et Dudley & Daughters (L4 / L5 de Pyro VI).
LIEUX_SYSTEME = {
    "Stanton": [   # 77 lieux
        ("HUR-L1 Green Glade Station", "orbite", 11.561412556, -0.000262923, -0.000484614, "Station de Lagrange"),
        ("Mining Base #WUO-ZRU", "site", 12.727892066, 0.001775512, 0.000000000, "Base minière"),
        ("Mining Base #365-YNZ", "site", 12.735183870, 0.053246262, 0.000000000, "Base minière"),
        ("Mining Base #7LI-0OA", "site", 12.763485601, 0.019272554, 0.000000000, "Base minière"),
        ("Mining Base #R08-Y3K", "site", 12.789641532, -0.032506970, 0.000000000, "Base minière"),
        ("Mining Base #ODD-E9B", "site", 12.794917153, -0.104890263, 0.000000000, "Base minière"),
        ("Mining Base #IGB-FXW", "site", 12.829935928, 0.104236437, 0.000000000, "Base minière"),
        ("HUR-L3 Thundering Express Station", "orbite", -12.844743551, -0.001554387, 0.001335043, "Station de Lagrange"),
        ("HUR-L4 Melodic Fields Station", "orbite", 6.427627577, 11.124766832, 0.000666284, "Station de Lagrange"),
        ("Mining Base #YTO-GLQ", "site", 12.848638026, 0.149978643, 0.000000000, "Base minière"),
        ("HUR-L5 High Course Station", "orbite", 6.425723013, -11.128362131, -0.000842035, "Station de Lagrange"),
        ("Mining Base #6IN-P02", "site", 12.895948465, -0.043797235, 0.000000000, "Base minière"),
        ("Mining Base #01K-I43", "site", 12.909246447, 0.056043920, 0.000000000, "Base minière"),
        ("Mining Base #BBR-4JQ", "site", 12.930123734, 0.077404668, 0.000000000, "Base minière"),
        ("Mining Base #LBP-UN5", "site", 12.934823758, -0.062785185, 0.000000000, "Base minière"),
        ("HUR-L2 Faithful Dream Station", "orbite", 14.139635583, -0.001967278, -0.000527794, "Station de Lagrange"),
        ("Wikelo Emporium Dasi Station", "orbite", 14.333387187, 2.001161589, 0.000000000, "Station (Wikelo Emporium)"),
        ("CRU-L1 Ambitious Dream Station", "orbite", -17.068753721, -2.399482273, -0.000020044, "Station de Lagrange"),
        ("Mining Base #IO3-H1F", "site", -18.897651719, -2.702682270, 0.000000000, "Base minière"),
        ("Mining Base #E38-S5G", "site", -18.923213181, -2.600272747, 0.000000000, "Base minière"),
        ("Mining Base #W79-2H7", "site", -18.945494288, -2.628153629, 0.000000000, "Base minière"),
        ("CRU-L4 Shallow Fields Station", "orbite", -7.173768307, -17.750056492, -0.002174784, "Station de Lagrange"),
        ("CRU-L5 Beautiful Glen Station", "orbite", -11.785012209, 15.091235756, -0.002796441, "Station de Lagrange"),
        ("CRU L3", "om", 18.962164826, 2.664965041, 0.000000000, "Point de Lagrange"),
        ("Mining Base #4PI-3YY", "site", -18.979932376, -2.694302488, 0.000000000, "Base minière"),
        ("Mining Base #R75-5PZ", "site", -18.991802599, -2.649093385, 0.000000000, "Base minière"),
        ("Mining Base #QXS-NBS", "site", -18.985224002, -2.716387579, 0.000000000, "Base minière"),
        ("Mining Base #Q4U-I20", "site", -19.021733509, -2.594109037, 0.000000000, "Base minière"),
        ("Mining Base #UU6-1EI", "site", -19.018843032, -2.621903228, 0.000000000, "Base minière"),
        ("Mining Base #URB-H3V", "site", -19.018076601, -2.711814687, 0.000000000, "Base minière"),
        ("Mining Base #51F-OGH", "site", -19.030902737, -2.676614665, 0.000000000, "Base minière"),
        ("Mining Base #Z48-013", "site", -19.045942067, -2.625428330, 0.000000000, "Base minière"),
        ("Wikelo Emporium Selo Station", "orbite", -20.156591641, -1.263139664, 0.000000000, "Station (Wikelo Emporium)"),
        ("CRU L2", "om", -20.858376485, -2.931474402, 0.000000000, "Point de Lagrange"),
        ("ARC-L1 Wide Forest Station", "orbite", 16.729220035, -19.942048186, 0.002239765, "Station de Lagrange"),
        ("Pyro Gateway", "orbite", 3.310495680, -27.979395048, -2.676322341, "Station (gateway)"),
        ("Mining Base #RSV-8HL", "site", 18.348845006, -21.978903431, 0.000000000, "Base minière"),
        ("Mining Base #8CG-OSA", "site", 18.382699700, -22.020591983, 0.000000000, "Base minière"),
        ("Mining Base #OYV-JKE", "site", 18.427706793, -21.989379638, 0.000000000, "Base minière"),
        ("Mining Base #4R0-NVX", "site", 18.525030677, -21.929302708, 0.000000000, "Base minière"),
        ("Mining Base #7YH-JX7", "site", 18.373849949, -22.187174107, 0.000000000, "Base minière"),
        ("Mining Base #0YX-O7Z", "site", 18.674230446, -21.975738292, 0.000000000, "Base minière"),
        ("Mining Base #BRE-582", "site", 18.585489065, -22.065174345, 0.000000000, "Base minière"),
        ("Mining Base #74H-2DO", "site", 18.585007346, -22.103858276, 0.000000000, "Base minière"),
        ("Mining Base #A73-HTJ", "site", 18.553789938, -22.154782503, 0.000000000, "Base minière"),
        ("ARC-L4 Faint Glen Station", "orbite", 28.476140156, 5.018904179, 0.000959732, "Station de Lagrange"),
        ("ARC-L5 Yellow Core Station", "orbite", -9.895751577, -27.175156672, 0.000882465, "Station de Lagrange"),
        ("ARC-L3 Modern Express Station", "orbite", -25.045525487, 14.463255233, -0.001892763, "Station de Lagrange"),
        ("Mining Base #7IQ-29Q", "site", 18.663837365, -22.105146903, 0.000000000, "Base minière"),
        ("Mining Base #BSK-IJ5", "site", 18.611264407, -22.189276494, 0.000000000, "Base minière"),
        ("Mining Base #N6J-XKH", "site", 18.693852005, -22.125405386, 0.000000000, "Base minière"),
        ("Mining Base #CZW-RRY", "site", 18.732124414, -22.100485169, 0.000000000, "Base minière"),
        ("Mining Base #8PV-WNE", "site", 18.455201090, -22.361843440, 0.000000000, "Base minière"),
        ("Mining Base #XJZ-JR2", "site", 18.638013964, -22.319970034, 0.000000000, "Base minière"),
        ("ARC-L2 Lively Pathway Station", "orbite", 20.451005908, -24.368053521, -0.000293845, "Station de Lagrange"),
        ("MIC-L1 Shallow Frontier Station", "orbite", 20.215827269, 33.467069518, -0.000000943, "Station de Lagrange"),
        ("Mining Base #5U5-TLC", "site", 22.399046107, 37.122196398, 0.000000000, "Base minière"),
        ("Mining Base #SAG-2UN", "site", 22.474392383, 37.100698100, 0.000000000, "Base minière"),
        ("Mining Base #Q9Q-090", "site", 22.421372351, 37.154931449, 0.000000000, "Base minière"),
        ("Mining Base #RCD-OB3", "site", 22.485037906, 37.141092403, 0.000000000, "Base minière"),
        ("MIC-L3 Endless Odyssey Station", "orbite", -22.452218252, -37.179923023, -0.010590411, "Station de Lagrange"),
        ("MIC-L4 Red Crossroads Station", "orbite", -20.968720663, 38.056058357, -0.011799275, "Station de Lagrange"),
        ("Mining Base #R7J-WJ7", "site", 22.449079181, 37.208594261, 0.000000000, "Base minière"),
        ("MIC-L5 Modern Icarus Station", "orbite", 43.448559857, -0.857708037, -0.007824371, "Station de Lagrange"),
        ("Mining Base #1XA-3GI", "site", 22.516326770, 37.186055458, 0.000000000, "Base minière"),
        ("Mining Base #GO4-CH0", "site", 22.528638085, 37.205535168, 0.000000000, "Base minière"),
        ("Mining Base #UDK-IJX", "site", 22.412620901, 37.276151742, 0.000000000, "Base minière"),
        ("Mining Base #CVF-T6H", "site", 22.498977114, 37.229263179, 0.000000000, "Base minière"),
        ("Mining Base #AL5-XPD", "site", 22.557617129, 37.206454325, 0.000000000, "Base minière"),
        ("Mining Base #U5X-NGQ", "site", 22.432889097, 37.282192834, 0.000000000, "Base minière"),
        ("Mining Base #X92-IVA", "site", 22.442845535, 37.279193015, 0.000000000, "Base minière"),
        ("Mining Base #JUG-0KZ", "site", 22.456068511, 37.298979039, 0.000000000, "Base minière"),
        ("Mining Base #XJZ-JR2", "site", 22.466323143, 37.297459947, 0.000000000, "Base minière"),
        ("Wikelo Emporium Kinga Station", "orbite", 23.761435429, 39.225377300, 0.000000000, "Station (Wikelo Emporium)"),
        ("MIC-L2 Long Forest Station", "orbite", 24.713774898, 40.912934444, -0.010634827, "Station de Lagrange"),
        ("Terra Gateway", "orbite", 51.118210045, -5.270029474, -4.339552359, "Station (gateway)"),
        ("Nyx Gateway", "orbite", -62.284323874, 23.467575726, 20.198379369, "Station (gateway)"),
    ],
    "Pyro": [   # 160 lieux ; tourne de -85,229934 deg (releves de Terminus, Pyro V, Pyro IV)
        ("PYAM-EXHANG-0-1", "orbite", -2.125019177, -1.195699075, 0.802187349, "Station hors service (Pyrotechnic Amalgamated)"),
        ("RMB-PURI", "site", -6.210634539, -2.068831277, -0.015720636, "Base minière abandonnée"),
        ("RMB-SURD", "site", -7.414528839, -0.623928230, -0.014913728, "Base minière abandonnée"),
        ("PYR1 L1", "om", -7.090224641, -2.272462115, 0.000000000, "Point de Lagrange"),
        ("RMB-BALM", "site", -6.407570834, -3.839235748, -0.015720636, "Base minière abandonnée"),
        ("RMB-CEDI", "site", -5.975085870, 4.763165801, -0.015720636, "Base minière abandonnée"),
        ("RAB-ALPHA", "site", 7.042819038, 2.993307464, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-DREG", "site", -2.458599509, -7.273470160, -0.015720636, "Base minière abandonnée"),
        ("RMB-VOES", "site", -0.859758641, -8.171832368, -0.015720636, "Base minière abandonnée"),
        ("PYR1 L5", "om", -6.027626604, 5.666241186, 0.000000000, "Point de Lagrange"),
        ("PYR1 L4", "om", -1.893296307, -8.053202224, 0.000000000, "Point de Lagrange"),
        ("RMB-ZARF", "site", 5.030736191, -6.916005084, -0.015720636, "Base minière abandonnée"),
        ("PYR1 L3", "om", 8.274711429, 2.229680502, 0.000000000, "Point de Lagrange"),
        ("RMB-NIGH", "site", 5.792164090, -6.347703027, -0.014913728, "Base minière abandonnée"),
        ("RMB-RIGG", "site", -5.841023272, 6.524704729, -0.015720636, "Base minière abandonnée"),
        ("RMB-BALE", "site", -6.885717421, 5.418176119, -0.015720636, "Base minière abandonnée"),
        ("RMB-ONER", "site", -8.810166626, -1.505607343, -0.015720636, "Base minière abandonnée"),
        ("RMB-MYAL", "site", -8.083562133, -4.104762156, -0.015720636, "Base minière abandonnée"),
        ("PYR1 L2", "om", -8.713009567, -2.625677594, 0.000000000, "Point de Lagrange"),
        ("RMB-GREX", "site", 4.354603106, -8.018599839, -0.015720636, "Base minière abandonnée"),
        ("RAB-TUNG", "site", 8.380397419, 3.880161161, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-IKAN", "site", -1.949473256, -9.176753864, -0.015720636, "Base minière abandonnée"),
        ("PYR2 L1", "om", 5.587580833, -7.754529276, 0.000000000, "Point de Lagrange"),
        ("RMB-SHEW", "site", 6.595719625, -6.997291424, -0.015720636, "Base minière abandonnée"),
        ("RMB-KAIN", "site", -9.555020744, -2.776892089, -0.015720636, "Base minière abandonnée"),
        ("RMB-LIRE", "site", -6.048479729, -7.933451664, -0.015720636, "Base minière abandonnée"),
        ("RAB-NOVEMBER", "site", -5.478426850, -8.763862853, 0.000000000, "Base sur astéroïde abandonnée"),
        ("Checkmate", "orbite", 10.550859978, -0.959304799, 0.002570931, "Station de Lagrange"),
        ("PYR2 L3", "om", -2.707846756, 10.270479196, 0.000000000, "Point de Lagrange"),
        ("PYR2 L5", "om", -6.127061393, -8.676078908, 0.000000000, "Point de Lagrange"),
        ("RMB-HOWE", "site", -6.852487890, -8.396494297, -0.015720636, "Base minière abandonnée"),
        ("RMB-TIAN", "site", -6.002983856, -9.628376255, -0.014913728, "Base minière abandonnée"),
        ("PYR2 L2", "om", 6.662973691, -9.597452994, 0.000000000, "Point de Lagrange"),
        ("RMB-NAIN", "site", 7.883125099, -8.919159259, -0.015720636, "Base minière abandonnée"),
        ("RMB-ELMS", "site", 5.838989867, -10.781678656, -0.015720636, "Base minière abandonnée"),
        ("RMB-LAZO", "site", 7.439603656, -10.249427163, -0.015720636, "Base minière abandonnée"),
        ("RMB-EVEN", "site", 6.869973308, -10.689136497, -0.014913728, "Base minière abandonnée"),
        ("RAB-YORK", "site", -13.732765722, -2.092306574, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-JONG", "site", -13.805357443, 6.169452230, -0.015720636, "Base minière abandonnée"),
        ("RMB-KNAP", "site", -14.473715123, 5.553130694, -0.015720636, "Base minière abandonnée"),
        ("RMB-LEST", "site", -13.714009026, 7.624913173, -0.015720636, "Base minière abandonnée"),
        ("Starlight Service Station", "orbite", -14.605363909, 6.564832309, 0.001357701, "Station de Lagrange"),
        ("RAB-CHARLIE", "site", -16.207303515, 0.720733528, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-OXID", "site", -15.351780107, 5.765979446, -0.015720636, "Base minière abandonnée"),
        ("RMB-TACK", "site", -14.427189684, 7.825273451, -0.014913728, "Base minière abandonnée"),
        ("RAB-BRAVO", "site", 0.550357082, 16.771591539, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-KILO", "site", 14.907563742, -9.617700065, 0.000000000, "Base sur astéroïde abandonnée"),
        ("PYAM-SUPVISR-3-5", "orbite", 12.612846383, 12.539014382, 0.010407351, "Station de Lagrange hors service (Pyrotechnic Amalgamated)"),
        ("PYAM-SUPVISR-3-4", "orbite", -14.606614920, -10.150451352, 0.013011159, "Station de Lagrange hors service (Pyrotechnic Amalgamated)"),
        ("Patch City", "orbite", 14.526917383, -10.272845343, 0.002752554, "Station de Lagrange"),
        ("PYR3 L5", "om", 12.638431365, 12.537403422, 0.000000000, "Point de Lagrange"),
        ("PYR3 L4", "om", -14.623507680, -10.152318592, 0.000000000, "Point de Lagrange"),
        ("RAB-IGNITION", "site", 11.941611812, 13.213100702, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-GRAY", "site", -13.600298518, 12.718112235, -0.015720636, "Base minière abandonnée"),
        ("RMB-LUNE", "site", -13.535061679, 12.791442722, -0.015720636, "Base minière abandonnée"),
        ("RMB-DARI", "site", -13.521418391, 12.915975860, -0.014913728, "Base minière abandonnée"),
        ("Cluster BGR-560", "om", -13.584661156, 12.865630908, -0.700000000, "Amas d'astéroïdes"),
        ("RMB-MAGE", "site", -13.639864369, 12.814456609, -0.015720636, "Base minière abandonnée"),
        ("RMB-WARB", "site", -13.577913264, 12.992256698, -0.015720636, "Base minière abandonnée"),
        ("RMB-GADE", "site", -13.633195096, 12.937661577, -0.015720636, "Base minière abandonnée"),
        ("RMB-AXIL", "site", -17.247047681, 7.999384415, -0.014913728, "Base minière abandonnée"),
        ("RMB-BUCK", "site", -16.988962875, 9.152183940, -0.015720636, "Base minière abandonnée"),
        ("RMB-PALL", "site", -17.907786174, 7.512365474, -0.015720636, "Base minière abandonnée"),
        ("RAB-WHISKEY", "site", -18.333258687, 6.880572346, 0.000000000, "Base sur astéroïde abandonnée"),
        ("PYR3 L2", "om", -17.714300526, 8.346987704, 0.000000000, "Point de Lagrange"),
        ("RMB-BASK", "site", -17.887477367, 9.357232729, -0.015720636, "Base minière abandonnée"),
        ("RMB-HELM", "site", -18.394040463, 8.595832904, -0.015720636, "Base minière abandonnée"),
        ("Cluster NBD-102", "om", 16.481986069, -12.482403215, -0.077598676, "Amas d'astéroïdes"),
        ("RMB-YEAD", "site", -21.672311302, 3.612240924, -0.014913728, "Base minière abandonnée"),
        ("RMB-KIFF", "site", -21.754582851, 3.965126571, -0.015720636, "Base minière abandonnée"),
        ("RMB-HORN", "site", -21.902452013, 3.148927845, -0.015720636, "Base minière abandonnée"),
        ("Cluster CAJ-445", "om", -21.872594497, 3.675537025, -0.397575997, "Amas d'astéroïdes"),
        ("RMB-MUGG", "site", -21.981304558, 4.014562497, -0.015720636, "Base minière abandonnée"),
        ("RMB-PEKE", "site", -22.113452570, 3.615772642, -0.015720636, "Base minière abandonnée"),
        ("RAB-GULF", "site", -25.094126040, 11.121800042, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-ROTH", "site", -10.300469746, -25.846993741, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-FOXTROT", "site", 3.252766280, -28.504213210, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-XENO", "site", -21.309168887, -29.573070988, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-NARY", "site", -3.746142453, -37.997836401, -0.015720636, "Base minière abandonnée"),
        ("RMB-TYRO", "site", -3.184248583, -38.178674518, -0.015720636, "Base minière abandonnée"),
        ("PYR5 L1", "om", -3.522320107, -38.482740098, 0.000000000, "Point de Lagrange"),
        ("Cluster JWY-925", "om", -38.686397386, -2.151992467, -0.727088911, "Amas d'astéroïdes"),
        ("RAB-POINT", "site", -3.969034485, -38.677890293, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-JUTE", "site", -3.163016062, -38.881071435, -0.015720636, "Base minière abandonnée"),
        ("Cluster WDH-387", "om", -3.535818175, -39.205389162, 0.050000000, "Amas d'astéroïdes"),
        ("RMB-KYUS", "site", -1.985402642, -40.986037487, -0.015720636, "Base minière abandonnée"),
        ("RMB-DORY", "site", -2.611033047, -41.337382687, -0.015720636, "Base minière abandonnée"),
        ("Cluster RSC-340", "om", -2.287529443, -41.412197309, 0.376521068, "Amas d'astéroïdes"),
        ("RMB-RODE", "site", -1.906098637, -41.874245808, -0.015720636, "Base minière abandonnée"),
        ("RAB-HELIO", "site", 0.713586275, -42.289692510, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-DELTA", "site", -3.992874914, -42.593554134, 0.000000000, "Base sur astéroïde abandonnée"),
        ("Rod's Fuel 'N Supplies", "orbite", 41.418353142, -11.259077394, -0.009518769, "Station de Lagrange"),
        ("Rat's Nest", "orbite", -42.308391412, -7.276095096, 0.018513515, "Station de Lagrange"),
        ("RMB-RINE", "site", -4.049749688, -42.739693418, -0.015720636, "Base minière abandonnée"),
        ("PYR5 L3", "om", 18.302065528, 38.841341773, 0.000000000, "Point de Lagrange"),
        ("RMB-OAKS", "site", -3.658952655, -42.804576868, -0.015720636, "Base minière abandonnée"),
        ("Cluster YKA-011", "om", -4.071053741, -42.775983242, -0.715878000, "Amas d'astéroïdes"),
        ("RMB-LYES", "site", -4.107636449, -42.774550867, -0.014913728, "Base minière abandonnée"),
        ("RMB-ALME", "site", -4.059832966, -42.824799426, -0.015720636, "Base minière abandonnée"),
        ("RMB-HADE", "site", -3.603364140, -42.920385966, -0.014913728, "Base minière abandonnée"),
        ("Cluster GRP-839", "om", -3.740106599, -42.953752961, -0.525692200, "Amas d'astéroïdes"),
        ("RAB-LAMDA", "site", -3.697113125, -43.018812460, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-NONG", "site", -3.870148425, -43.005520772, -0.015720636, "Base minière abandonnée"),
        ("RAB-OVER", "site", -3.630639419, -43.054284730, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-ECHO", "site", -3.761712053, -43.100948693, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-ARID", "site", -3.559067607, -43.136308499, -0.015720636, "Base minière abandonnée"),
        ("Cluster FSN-704", "om", -3.663644138, -43.199314533, 0.818102000, "Amas d'astéroïdes"),
        ("RMB-LANX", "site", -3.768967539, -43.304560359, -0.015720636, "Base minière abandonnée"),
        ("RMB-SIJO", "site", -3.564358333, -43.328754282, -0.015720636, "Base minière abandonnée"),
        ("RAB-ULTRA", "site", -35.624629391, 25.331229437, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RAB-MAT", "site", -24.499721367, 37.607851431, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-BORS", "site", -2.018645113, -46.147142375, -0.014913728, "Base minière abandonnée"),
        ("RAB-VICTORY", "site", -0.897138600, -46.432367412, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-SPAW", "site", -4.046410816, -46.346733506, -0.015720636, "Base minière abandonnée"),
        ("RAB-ZETA", "site", -7.685507452, -45.996764795, 0.000000000, "Base sur astéroïde abandonnée"),
        ("Cluster KKE-717", "om", -2.307915269, -46.782363112, -0.579237421, "Amas d'astéroïdes"),
        ("RMB-VERD", "site", -2.656688458, -46.828174186, -0.015720636, "Base minière abandonnée"),
        ("RMB-FLAG", "site", -2.061268784, -47.165321364, -0.015720636, "Base minière abandonnée"),
        ("Gaslight", "orbite", -4.296207259, -47.014547303, 0.017665446, "Station de Lagrange"),
        ("RAB-SIERRA", "site", -4.988549619, -46.968365452, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-MURK", "site", -4.635906671, -47.499778810, -0.015720636, "Base minière abandonnée"),
        ("RMB-OLLA", "site", -4.036594765, -47.678952658, -0.015720636, "Base minière abandonnée"),
        ("Nyx Gateway", "orbite", -35.275901366, -36.052297654, 0.000006728, "Station (gateway)"),
        ("RAB-JAK", "site", 4.625823496, -51.469445303, 0.000000000, "Base sur astéroïde abandonnée"),
        ("Stanton Gateway", "orbite", 34.178604177, 40.592014083, 0.000006728, "Station (gateway)"),
        ("Cluster MNK-833", "om", -41.385531075, 35.305902235, 0.608395020, "Amas d'astéroïdes"),
        ("RAB-QUAGMIRE", "site", -9.867668618, -55.089654984, 0.000000000, "Base sur astéroïde abandonnée"),
        ("Cluster LHB-976", "om", -29.544311146, 55.454086659, 0.557357000, "Amas d'astéroïdes"),
        ("RMB-SAIC", "site", -58.157523884, 26.967945944, -0.014913728, "Base minière abandonnée"),
        ("Cluster DLO-486", "om", -58.278069532, 27.146066991, 0.919788503, "Amas d'astéroïdes"),
        ("RMB-DIRK", "site", -58.213897879, 27.418649608, -0.015720636, "Base minière abandonnée"),
        ("RMB-TIGS", "site", -58.473277230, 27.035707664, -0.015720636, "Base minière abandonnée"),
        ("RMB-UMUS", "site", -46.400234250, 44.739375382, -0.015720636, "Base minière abandonnée"),
        ("RMB-PLEX", "site", -58.426724830, 27.357844815, -0.015720636, "Base minière abandonnée"),
        ("RMB-MEFF", "site", -47.940811615, 43.358377849, -0.015720636, "Base minière abandonnée"),
        ("RMB-HARK", "site", -45.774967106, 47.215566439, -0.014913728, "Base minière abandonnée"),
        ("PYR6 L1", "om", -47.417385819, 46.159163048, 0.000000000, "Point de Lagrange"),
        ("RMB-SOWL", "site", -49.430831109, 45.050406892, -0.015720636, "Base minière abandonnée"),
        ("RAB-LYNX", "site", -43.705114617, 50.805491517, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-CRUE", "site", -46.034591796, 49.496207450, -0.015720636, "Base minière abandonnée"),
        ("Megumi Refueling", "orbite", 29.108876324, 61.780163225, 0.012705743, "Station de Lagrange"),
        ("Endgame", "orbite", 52.140940959, -44.113649123, 0.002735552, "Station de Lagrange"),
        ("RMB-LOWN", "site", -45.253872556, 51.202958282, -0.015720636, "Base minière abandonnée"),
        ("Dudley & Daughters", "orbite", -62.062406068, -28.602579875, -0.010765064, "Station de Lagrange"),
        ("RMB-PIZE", "site", -49.757653813, 47.752558002, -0.015720636, "Base minière abandonnée"),
        ("Cluster EMM-567", "om", -46.830092892, 50.782421883, -0.370709270, "Amas d'astéroïdes"),
        ("RAB-ION", "site", -52.762317561, 45.054058007, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-CHAM", "site", -45.524602938, 52.883817874, -0.015720636, "Base minière abandonnée"),
        ("RMB-MARA", "site", -47.978044511, 51.292190423, -0.015720636, "Base minière abandonnée"),
        ("RMB-SEER", "site", -46.808680098, 53.169752755, -0.014913728, "Base minière abandonnée"),
        ("PYR6 L2", "om", -49.918482986, 50.320251448, 0.000000000, "Point de Lagrange"),
        ("RMB-QINS", "site", -51.347896637, 49.211693592, -0.015720636, "Base minière abandonnée"),
        ("RMB-MOSK", "site", -53.372306416, 47.535489000, -0.015720636, "Base minière abandonnée"),
        ("RMB-RAWN", "site", -48.933214967, 53.389018547, -0.015720636, "Base minière abandonnée"),
        ("RMB-RAIK", "site", -54.546444008, 48.921308897, -0.015720636, "Base minière abandonnée"),
        ("Cluster HJS-232", "om", -52.302112287, 51.447892015, -0.468366028, "Amas d'astéroïdes"),
        ("RAB-COOK", "site", -48.600255028, 56.851010121, 0.000000000, "Base sur astéroïde abandonnée"),
        ("RMB-NENE", "site", -50.302878384, 55.631180017, -0.015720636, "Base minière abandonnée"),
        ("RMB-KELT", "site", -54.811277590, 51.473097838, -0.015720636, "Base minière abandonnée"),
        ("RMB-JADE", "site", -52.374473321, 55.510443129, -0.015720636, "Base minière abandonnée"),
    ],
    "Nyx": [   # 15 lieux
        ("Transit Point Glaciem Bravo", "om", 9.640228784, -11.488779774, 0.000000000, "Point de transit"),
        ("Transit Point Glaciem Alpha", "om", -13.592383232, 6.338233621, 0.000000000, "Point de transit"),
        ("Transit Point Glaciem Charlie", "om", 9.640231386, 11.488779851, 0.000000000, "Point de transit"),
        # Levski : releve de Kainan (02/12) ; scunpacked le placait a 21 km
        ("Levski", "ville", -9.641675715, -11.490740301, -0.000113972, "Zone d'atterrissage"),
        ("Pyro Gateway", "orbite", -12.000044530, 20.784580529, -0.000038674, "Station (gateway)"),
        ("Stanton Gateway", "orbite", -13.499931610, -23.382701964, -0.000036662, "Station (gateway)"),
        ("QV Breaker Station BRK-425", "orbite", 27.531031539, -39.318355602, 0.000000000, "Station"),
        ("QV Breaker Station BRK-320", "orbite", -27.531183169, 39.318601164, 0.000000000, "Station"),
        ("QV Breaker Station BRK-127", "orbite", 47.270353273, -8.335028392, 0.000000000, "Station"),
        ("QV Breaker Station BRK-204", "orbite", -45.105001775, 16.416857971, 0.000000000, "Station"),
        ("QV Breaker Station BRK-546", "orbite", 16.416937214, 45.105181259, 0.000000000, "Station"),
        ("People's Service Station Alpha", "orbite", -45.804312834, -14.351346424, 0.000029570, "Station"),
        ("People's Service Station Lambda", "orbite", 43.327758024, 20.656812086, 0.000025671, "Station"),
        # Delta : releve de Kainan (10/12, 5.0, HUD SolarSystem, fixe sur deux
        # captures) ; scunpacked la placait sur la Keeger Belt (48 Gm), elle est
        # maintenant a 28 430 km du centre de Nyx I
        ("People's Service Station Delta", "orbite", 6.448257011, -3.813503014, 0.000005650, "Station"),
        ("People's Service Station Theta", "orbite", 40.472690249, -25.806259376, 0.000040590, "Station"),
    ],
}


def lieux_systeme(systeme: str) -> list:
    """[{nom, categorie, x_gm, y_gm, z_gm, libelle}] des lieux rattaches a
    l'etoile."""
    return [{"nom": n, "categorie": c, "x_gm": x, "y_gm": y, "z_gm": z, "libelle": lib}
            for n, c, x, y, z, lib in LIEUX_SYSTEME.get(systeme, [])]


# Anneaux et ceintures d'asteroides (2.44, Kainan) : champ AsteroidRing de
# scunpacked (starmap.json), seuls objets qui en ont un : (nom, astre au
# centre, rayon interieur km, rayon exterieur km, epaisseur km). Plan de
# l'anneau = plan du systeme (aucun astre incline). Aaron Halo : nom du jeu
# (Stanton Belt Alpha). Pyro : aucun dans les donnees. Nyx (Kainan : « Nyx a
# 2 ceintures ») : Glaciem Ring et Keeger Belt nommees sans dimensions ; leurs
# 123 et 212 objets (amas, lieux de mission) et leurs stations sont tous sur un
# cercle de 15,00 et 48,00 Gm : rayon connu, largeur inconnue -> rayon
# interieur = exterieur (dessinees en trait fin), epaisseur None.
ANNEAUX = [
    ("Aaron Halo", "Stanton", 19000000.0, 20500000.0, 29600.0),
    ("Anneau de Yela", "Yela", 482.0, 782.0, 2.0),
    ("Glaciem Ring", "Nyx", 15000000.0, 15000000.0, None),
    ("Keeger Belt", "Nyx", 48000000.0, 48000000.0, None),
]


def anneaux(systeme: str) -> list:
    """[{nom, centre, r_int_km, r_ext_km, epaisseur_km}] des anneaux d'un systeme."""
    return [{"nom": n, "centre": c, "r_int_km": ri, "r_ext_km": re_, "epaisseur_km": e}
            for n, c, ri, re_, e in ANNEAUX if ASTRES[c]["systeme"] == systeme]


# Planetes pas encore en jeu (marquees « [NOT CURRENTLY ACCESSIBLE] » dans les
# donnees ; Kainan : Nyx I a la prochaine version Live, Nyx II et III plus
# tard) : (nom, x en Gm, y en Gm), positions de scunpacked-data. Servent
# seulement au dessin du bouton du systeme (2.30, demande de Kainan : « que
# les planetes comme logo »), pas a la carte.
PLANETES_A_VENIR = {
    # Nyx II et III : scunpacked. (Nyx I, en jeu depuis, est dans ASTRES : 2.45.)
    "Nyx": [("Nyx II", -3.591210931, 9.866771447),
            ("Nyx III", -29.109694336, -24.425930756)],
}



# Index des tags du HUD : "stanton2b" -> "Daymar", "pyro5" -> "Pyro V"...
_PAR_TAG = {a["tag"].lower(): n for n, a in ASTRES.items() if a["genre"] != "etoile"}


def astre(nom: str) -> dict:
    return ASTRES[nom]


def etoile(systeme: str) -> str:
    return next(n for n, a in ASTRES.items() if a["systeme"] == systeme and a["genre"] == "etoile")


def planetes(systeme: str) -> list:
    """Astres en orbite de l'etoile, dans l'ordre de la table."""
    e = etoile(systeme)
    return [n for n, a in ASTRES.items() if a["parent"] == e]


def satellites(nom: str) -> list:
    return [n for n, a in ASTRES.items() if a["parent"] == nom]


def planete_de(nom: str) -> str:
    """La planete dont depend l'astre (lui-meme si c'est une planete)."""
    a = ASTRES[nom]
    return nom if a["genre"] in ("planete", "etoile") else a["parent"]


# ----------------------------------------------------------------------
#  Zone du HUD -> astre
# ----------------------------------------------------------------------
# Formes connues (projet, sessions de juillet a novembre 2026) :
#   "OOC_Stanton_2b_Daymar", "OOC Stanton 2 Crusader" (OCR : _ lu espace),
#   "pyro3" (surface de Pyro III), cles "pyro4", "pyro5" ;
#   points de Lagrange "ooc_stanton1_l1" : ce ne sont PAS des astres.
_RE_TAG = re.compile(r"(stanton|pyro|nyx)[ _\-]?([1-9])")          # 2.45 : nyx1
_RE_LAGRANGE = re.compile(r"(stanton|pyro|nyx)[ _\-]?[1-9][ _\-]?l[1-5](?![a-z0-9])")
# Noms d'astres reconnus seuls (repli si le tag est mal lu). Pas "pyro"
# (le systeme) ni les noms trop courts pour etre surs.
_NOMS_SURS = {n.lower().replace(" ", "_"): n for n, a in ASTRES.items()
              if a["genre"] != "etoile" and " " not in n and len(n) >= 4}


def astre_de_zone(zone: str):
    """Nom de l'astre designe par un nom de zone du HUD, ou None (batiment,
    vaisseau, station, point de Lagrange, systeme...)."""
    return _astre_de_zone(zone)[0]


def _astre_de_zone(zone: str):
    """(nom ou None, reconnu par son tag ?). Le tag (stanton2b, pyro5) est
    sur ; le nom seul (daymar) est un repli, moins sur : un batiment peut
    porter le nom de sa planete."""
    if not zone:
        return None, False
    z = zone.strip().lower()
    if _RE_LAGRANGE.search(z):
        return None, False
    meilleur = None
    for m in _RE_TAG.finditer(z):
        debut = m.start()
        if debut > 0 and z[debut - 1].isalpha() and not z[:debut].endswith("ooc"):
            continue
        cle = m.group(1) + m.group(2)
        # Lettre de lune eventuelle : "2b_daymar", "2b daymar", "2bdaymar".
        # "2_crusader" : le 'c' est le debut du nom, pas la lune c (Yela).
        reste = z[m.end():]
        if reste[:1] in (" ", "_", "-"):
            reste = reste[1:]
        lettre = reste[:1]
        if lettre and lettre in "abcdefgh" and (cle + lettre) in _PAR_TAG:
            apres = reste[1:]
            nom_lune = _PAR_TAG[cle + lettre].lower().replace(" ", "_")
            if (not apres or not apres[0].isalnum()
                    or apres.startswith(nom_lune)):
                cle = cle + lettre
        if cle in _PAR_TAG:
            # le plus precis (lune) l'emporte sur la planete
            if meilleur is None or len(cle) > len(meilleur):
                meilleur = cle
    if meilleur:
        return _PAR_TAG[meilleur], True
    jetons = [j for j in re.split(r"[^a-z0-9]+", z) if j]
    for j in jetons:
        if j in _NOMS_SURS:
            return _NOMS_SURS[j], False
    return None, False


# ----------------------------------------------------------------------
#  Coordonnees locales -> latitude, longitude, altitude
# ----------------------------------------------------------------------
# Hypothese (OreMap, a verifier en jeu) : l'axe des poles est z.
POLE_LOCAL = "z"


def lat_lon_alt(x: float, y: float, z: float, rayon_m: float):
    """(latitude, longitude en degres, altitude en metres) d'un point en
    coordonnees locales a l'astre (metres). Longitude -180..180, 0 sur +x."""
    r = math.sqrt(x * x + y * y + z * z)
    if r == 0.0:
        return 0.0, 0.0, -rayon_m
    lat = math.degrees(math.asin(max(-1.0, min(1.0, z / r))))
    lon = math.degrees(math.atan2(y, x))
    return lat, lon, r - rayon_m


def vecteur(lat: float, lon: float, r: float = 1.0):
    """Inverse de lat_lon_alt (rayon donne)."""
    la, lo = math.radians(lat), math.radians(lon)
    return (r * math.cos(la) * math.cos(lo), r * math.cos(la) * math.sin(lo), r * math.sin(la))


# ----------------------------------------------------------------------
#  Chaine du HUD -> ce que la carte montre
# ----------------------------------------------------------------------
# Une position locale plus basse que 80 % du rayon, ou plus loin que
# 60 rayons, est signalee comme douteuse (lecture fausse probable).
_BAS_DOUTEUX = 0.8
_HAUT_DOUTEUX = 60.0


def position_carte(chaine, systeme_xyz=None, systeme_courant=None) -> dict:
    """Ce que la carte doit montrer pour une lecture du HUD.

    chaine : niveaux du plus PROCHE au plus LARGE, SolarSystem exclu ;
             chacun {"name": str, "x": m, "y": m, "z": m} (meme forme que
             la chaine de /hierarchy, Circus OCR). Les coordonnees
             peuvent manquer (None).
    systeme_xyz : coordonnees SolarSystem (m), si lues.
    systeme_courant : dernier systeme connu ("Stanton", "Pyro"), utile dans
             l'espace : la ligne SolarSystem ne donne pas le nom du systeme.

    Retour (dict) :
      {"vue": "astre", "astre", "systeme", "lat", "lon", "alt_m", "douteuse"}
      {"vue": "systeme", "systeme", "x", "y", "z"}
      {"vue": "inconnue", "raison"}
    Jamais de point invente : sans coordonnees sures, "inconnue".
    """
    for niveau in chaine or []:
        nom, par_tag = _astre_de_zone(str(niveau.get("name") or ""))
        if nom is None:
            continue
        x, y, z = niveau.get("x"), niveau.get("y"), niveau.get("z")
        if x is None or y is None or z is None:
            if par_tag:
                return {"vue": "inconnue", "raison": f"{nom} lu sans coordonnees"}
            continue
        rayon = ASTRES[nom]["rayon_km"] * 1000.0
        lat, lon, alt = lat_lon_alt(float(x), float(y), float(z), rayon)
        r = alt + rayon
        douteuse = r < _BAS_DOUTEUX * rayon or r > _HAUT_DOUTEUX * rayon
        if douteuse and not par_tag:
            # Reconnu par le nom seul et coordonnees invraisemblables :
            # sans doute un batiment qui porte le nom de sa planete.
            continue
        return {"vue": "astre", "astre": nom, "systeme": ASTRES[nom]["systeme"],
                "lat": lat, "lon": lon, "alt_m": alt, "douteuse": douteuse}
    if systeme_xyz is not None and None not in tuple(systeme_xyz):
        return {"vue": "systeme", "systeme": systeme_courant,
                "x": float(systeme_xyz[0]), "y": float(systeme_xyz[1]),
                "z": float(systeme_xyz[2])}
    return {"vue": "inconnue", "raison": "aucun astre ni coordonnees du systeme"}


# ----------------------------------------------------------------------
#  Disposition des trois vues (repere d'affichage)
# ----------------------------------------------------------------------
# Repere d'affichage : y vers le haut, plan du systeme = XZ.
# Hypothese (a verifier en jeu) : x et y du HUD dans le plan du systeme,
# comme dans les donnees du jeu (z = 0 pour tous les astres).
AXES_SYSTEME = (1.0, 1.0, 1.0)   # signes appliques a x, y, z du HUD

# Distances comprimees : racine carree (Pyro : Terminus a 68 Gm et Pyro I a
# 8 Gm passent d'un rapport 8 a un rapport 3).
ECHELLE_SYSTEME = 0.55


def _comprimer(d_gm: float) -> float:
    return ECHELLE_SYSTEME * math.sqrt(max(0.0, d_gm))


def rayon_affiche(nom: str) -> float:
    a = ASTRES[nom]
    if a["genre"] == "etoile":
        return 0.32
    return max(0.06, min(0.18, 0.05 + 0.045 * math.log10(a["rayon_km"] / 100.0)))


def systeme_vers_affichage(x_m: float, y_m: float, z_m: float = 0.0):
    """Point en coordonnees SolarSystem (m) -> repere de la vue systeme,
    avec la meme compression que les planetes (joueur dans l'espace)."""
    sx, sy, sz = AXES_SYSTEME
    x, y = sx * x_m / 1e9, sy * y_m / 1e9
    d = math.hypot(x, y)
    if d == 0.0:
        return 0.0, 0.0, 0.0
    k = _comprimer(d) / d
    return x * k, sz * z_m / 1e9 * k, -y * k


def disposition_systeme(systeme: str):
    """[(nom, (x, y, z), rayon affiche, etoile?)] : etoile et planetes."""
    e = etoile(systeme)
    out = [(e, (0.0, 0.0, 0.0), rayon_affiche(e), True)]
    for n in planetes(systeme):
        a = ASTRES[n]
        out.append((n, systeme_vers_affichage(a["x_gm"] * 1e9, a["y_gm"] * 1e9),
                    rayon_affiche(n), False))
    return out


def disposition_region(planete: str):
    """[(nom, (x, y, z), rayon affiche, False)] : la planete au centre, ses
    lunes dans leur vraie direction, ecarts comprimes et ordonnes."""
    p = ASTRES[planete]
    rp = 0.45
    out = [(planete, (0.0, 0.0, 0.0), rp, False)]
    lunes = sorted(satellites(planete),
                   key=lambda n: math.hypot(ASTRES[n]["x_gm"] - p["x_gm"],
                                            ASTRES[n]["y_gm"] - p["y_gm"]))
    for k, n in enumerate(lunes):
        a = ASTRES[n]
        dx, dy = a["x_gm"] - p["x_gm"], a["y_gm"] - p["y_gm"]
        d = math.hypot(dx, dy) or 1.0
        ecart = rp + 0.35 + 0.22 * k
        rl = 0.09 + 0.05 * min(1.0, a["rayon_km"] / 500.0)
        out.append((n, (dx / d * ecart, 0.0, -dy / d * ecart), rl, False))
    return out


def disposition_astre(nom: str):
    return [(nom, (0.0, 0.0, 0.0), 1.0, False)]


def direction_soleil(nom: str):
    """Direction de l'etoile vue depuis l'astre, dans le repere d'affichage
    (pour l'eclairage des vues region et astre)."""
    a = ASTRES[planete_de(nom)]
    return (-a["x_gm"], 0.0, a["y_gm"])


# ----------------------------------------------------------------------
#  Cartes
# ----------------------------------------------------------------------
TAILLE_REDUITE = 512


def fichier_carte(nom: str, dossier_cartes: str, reduite: bool) -> str:
    """Chemin de la carte d'un astre : <dossier>/512/ (reduite) ou
    <dossier>/origine/. Chaine vide si absente."""
    sous = "512" if reduite else "origine"
    chemin = os.path.join(dossier_cartes, sous, ASTRES[nom]["carte"])
    if os.path.exists(chemin):
        return chemin
    # Tolerance sur la casse (surface_Microtech.jpg / microTech).
    try:
        cible = ASTRES[nom]["carte"].lower()
        for f in os.listdir(os.path.join(dossier_cartes, sous)):
            if f.lower() == cible:
                return os.path.join(dossier_cartes, sous, f)
    except OSError:
        pass
    return ""

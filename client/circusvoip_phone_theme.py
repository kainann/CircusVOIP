# -*- coding: utf-8 -*-
"""Mode sombre du CircusPhone (0.5, decision de Kainan du 04/12/2026).

Un bouton « Mode sombre » dans l'app Parametres fait passer en sombre les
ecrans qui sont blancs (Appels, Contacts, Messagerie et l'ecran de
conversation, puis les autres apps a fond blanc). Clair par defaut.
L'accueil, le dossier Jeux, Parametres, l'appareil photo et les jeux sont
deja sombres : ils ne passent pas par ici.

Principe
--------
Chaque module garde ses couleurs en variables globales (_BG, _TXT...) et
les lit au moment ou il construit ses widgets (f-strings evaluees a
l'appel). Il declare ici ses deux palettes :

    from circusvoip_phone_theme import palette
    palette(globals(), {"_BG": "#ffffff", ...}, {"_BG": "#0d1117", ...})

A chaque bascule, les globales du module sont remplacees par la palette
du mode choisi. Les widgets construits ENSUITE prennent les nouvelles
couleurs ; ceux qui existent deja ne changent pas. L'overlay reconstruit
donc ses ecrans concernes a la bascule, et les apps a leur prochaine
ouverture (generation() a change depuis leur construction).

La palette claire d'un module reprend exactement ses couleurs d'avant :
en mode clair, rien ne change au pixel pres.

Sans ce module (fichier absent), chaque module garde ses couleurs claires.
"""

from __future__ import annotations

_sombre = False
_generation = 0
_appliquer: list = []          # une fonction par module enregistre
_modules: set = set()          # noms des modules qui suivent le theme


def sombre() -> bool:
    """Vrai en mode sombre."""
    return _sombre


def generation() -> int:
    """Numero du theme en cours : change a chaque bascule. Une app
    construite sous un autre numero doit etre reconstruite."""
    return _generation


def suit_le_theme(nom_module: str) -> bool:
    """Vrai si ce module a declare ses palettes."""
    return nom_module in _modules


def definir(sombre: bool) -> bool:
    """Passe en sombre (True) ou en clair (False). Rend True si le mode a
    change. Les palettes des modules sont appliquees tout de suite."""
    global _sombre, _generation
    sombre = bool(sombre)
    if sombre == _sombre:
        return False
    _sombre = sombre
    _generation += 1
    for fn in list(_appliquer):
        try:
            fn()
        except Exception:
            pass
    return True


def palette(espace: dict, clair: dict, sombre: dict) -> None:
    """Enregistre les deux palettes d'un module (`espace` = ses globals())
    et applique celle du mode en cours. Une couleur absente de la palette
    sombre garde sa valeur claire."""
    claire = dict(clair)
    foncee = dict(claire)
    foncee.update(sombre)

    def appliquer():
        espace.update(foncee if _sombre else claire)

    nom = espace.get("__name__")
    if nom:
        _modules.add(nom)
    _appliquer.append(appliquer)
    appliquer()

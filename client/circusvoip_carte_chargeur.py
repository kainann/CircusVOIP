# -*- coding: utf-8 -*-
"""
circusvoip_carte_chargeur
=========================

Chargement des cartes des astres en arriere-plan, pour l'app Carte.

Decoder une image (surtout une 2048 x 1024) prend plusieurs dizaines de ms,
davantage sur un PC modeste : fait dans le fil de l'interface, cela fige la
carte a chaque entree dans une vue. Ici, le decodage se fait dans UN fil de
fond, de basse priorite (le jeu passe avant) ; l'interface dessine l'astre
sans texture, puis la carte apparait des qu'elle est prete (signal
carte_prete).

QImage peut etre cree hors du fil principal (pas QPixmap). L'envoi a la carte
graphique (QOpenGLTexture) reste dans le fil OpenGL : c'est l'appelant qui le
fait, puis qui appelle oublier() pour rendre la memoire de l'image.

Une carte decodee est deposee sous verrou avant le signal : image() la rend
des qu'elle est prete, meme si le fil principal n'a pas encore traite le
signal. Utile a l'ouverture : precharger() avant de creer la fenetre OpenGL
(~250 ms chez Kainan), et les cartes sont la des la premiere image.

    chargeur = ChargeurCartes(dossier_cartes)
    chargeur.carte_prete.connect(lambda nom, reduite: widget.update())
    img = chargeur.image("Daymar", reduite=True)   # None tant que pas prete
"""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, QRunnable, QThread, QThreadPool, Qt, Signal
from PySide6.QtGui import QImage

import circusvoip_carte_donnees as cd


class _Relais(QObject):
    # Le resultat est dans depot[(nom, reduite)] = (QImage ou None, erreur).
    fini = Signal(str, bool)

    def __init__(self):
        super().__init__()
        self.verrou = threading.Lock()
        self.depot = {}


class _Decodage(QRunnable):
    def __init__(self, nom, reduite, dossier, relais):
        super().__init__()
        self.nom, self.reduite, self.dossier, self.relais = nom, reduite, dossier, relais
        self.setAutoDelete(True)

    def run(self):
        try:
            QThread.currentThread().setPriority(QThread.LowPriority)
        except Exception:
            pass
        img, erreur = None, ""
        try:
            chemin = cd.fichier_carte(self.nom, self.dossier, self.reduite)
            a_reduire = False
            if not chemin and self.reduite:
                # Pas de version reduite livree : on reduit l'origine.
                chemin = cd.fichier_carte(self.nom, self.dossier, False)
                a_reduire = True
            if not chemin:
                erreur = "carte absente"
            else:
                img = QImage(chemin)
                if img.isNull():
                    img, erreur = None, f"carte illisible : {os.path.basename(chemin)}"
                elif a_reduire and img.width() > cd.TAILLE_REDUITE:
                    img = img.scaled(cd.TAILLE_REDUITE, cd.TAILLE_REDUITE // 2,
                                     Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        except Exception as e:
            img, erreur = None, f"{type(e).__name__}: {e}"
        with self.relais.verrou:
            self.relais.depot[(self.nom, self.reduite)] = (img, erreur)
        try:
            self.relais.fini.emit(self.nom, self.reduite)
        except RuntimeError:
            pass        # chargeur detruit pendant le decodage (fermeture)


class ChargeurCartes(QObject):
    """Cartes decodees en arriere-plan, gardees jusqu'a oublier()."""

    # nom, reduite. Pas emis pour une carte deja rendue par image().
    carte_prete = Signal(str, bool)

    def __init__(self, dossier_cartes: str, parent=None):
        super().__init__(parent)
        self.dossier = dossier_cartes
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)  # un seul fil : peu de CPU a la fois
        self._images = {}                # (nom, reduite) -> QImage
        self._en_cours = set()
        self.erreurs = {}                # (nom, reduite) -> message
        self._relais = _Relais()
        self._relais.fini.connect(self._recu, Qt.QueuedConnection)

    def image(self, nom: str, reduite: bool):
        """L'image si elle est prete, sinon None (et le decodage est lance)."""
        cle = (nom, bool(reduite))
        img = self._images.get(cle)
        if img is not None:
            return img
        if cle in self._en_cours:
            # Peut-etre deja decodee, signal pas encore traite.
            return self._images.get(cle) if self._prendre(cle) else None
        if cle not in self.erreurs:
            self._en_cours.add(cle)
            self._pool.start(_Decodage(nom, bool(reduite), self.dossier, self._relais))
        return None

    def precharger(self, noms, reduite: bool):
        for n in noms:
            self.image(n, reduite)

    def en_attente(self) -> int:
        return len(self._en_cours)

    def oublier(self, nom=None, reduite=None):
        """Rend la memoire des images decodees (apres envoi a la carte
        graphique, ou a la fermeture de la carte)."""
        if nom is None:
            self._images.clear()
            return
        self._images.pop((nom, bool(reduite)), None)

    def arreter(self, attente_ms: int = 2000):
        """Annule les decodages en file, attend celui en cours ; les
        resultats encore en route sont jetes."""
        self._pool.clear()
        self._pool.waitForDone(attente_ms)
        with self._relais.verrou:
            self._relais.depot.clear()
        self._en_cours.clear()

    def _prendre(self, cle) -> bool:
        with self._relais.verrou:
            res = self._relais.depot.pop(cle, None)
        if res is None:
            return False
        img, erreur = res
        self._en_cours.discard(cle)
        if img is None:
            self.erreurs[cle] = erreur or "echec"
        else:
            self._images[cle] = img
        return True

    def _recu(self, nom, reduite):
        if self._prendre((nom, reduite)):     # sinon deja pris par image()
            self.carte_prete.emit(nom, reduite)

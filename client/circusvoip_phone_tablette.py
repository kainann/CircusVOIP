#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
circusvoip_phone_tablette -- mode tablette du CircusPhone (0.5)
===============================================================

Un seul appareil, deux modes (decisions du 01/12/2026, PROTO_TABLETTE_0.5) :
le telephone et la tablette montrent LES MEMES applications, dans le meme
etat. F6 ouvre toujours le telephone (jamais la tablette en premier) ;
telephone ouvert, Alt+F6 passe de l'un a l'autre (Kainan, 04/12).

La tablette est l'overlay du telephone (PhoneOverlayWindow) qui change de
forme : son ecran (le widget qui porte toutes les pages) est pose dans une
scene graphique et agrandi d'un bloc, comme dans le prototype de la carte
(proto_carte_starmap, classe Tablette) :

  - paysage, l'ecran fait 64,8 % de la hauteur d'ecran (16:9 au plus, 66 %
    de la largeur au plus), centre, fixe (choix de Kainan, 03/12) ;
  - cadre arrondi #1a1a1a, « CircusPhone » en haut a gauche ;
  - l'ecran garde la HAUTEUR LOGIQUE du telephone : tout est agrandi du
    meme facteur (x1,25 en 1080p, x1,46 en 1440p), une application portrait
    a donc la meme taille logique dans les deux modes ;
  - accueil et dossier Jeux : la grille du telephone sur 6 colonnes, icones
    et libelles a la taille du telephone (toute page qui a set_grille()) ;
  - Messagerie : l'ecran de conversation de l'overlay est pose a droite de
    la liste (ancrer_conversation) ; Retour rend la main a la liste ;
  - application avec version tablette (attribut de classe TABLETTE = True) :
    toute la largeur ; sans : en portrait, a la largeur du telephone,
    centree, marges sombres de chaque cote.

Les applications ne savent rien de tout ca. Seul point d'attention : dans
la scene, self.window() rend le porteur de l'ecran et non l'overlay ; le
porteur recoit donc entrer_dans_champ(), seule methode que les apps y
cherchent.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen, QTransform
from PySide6.QtWidgets import QFrame, QGraphicsScene, QGraphicsView, QWidget

# Cadre (proto_carte_starmap 2.46).
CORPS = "#1a1a1a"
BORD = "#30363d"
FOND = QColor(5, 7, 13)               # marges autour d'une app portrait
GRIS = "#888888"                      # « Circus »
BLANC = "#ffffff"                     # « Phone »
COLONNES = 6                          # accueil en tablette

HAUTEUR_ECRAN = 0.648                 # part de la hauteur d'ecran
LARGEUR_MAX = 0.66                    # part de la largeur d'ecran
RATIO_MAX = 16 / 9


def geometrie(ecran_w, ecran_h, logique_h):
    """Tailles de la tablette pour un ecran de ecran_w x ecran_h pixels et un
    ecran de telephone haut de logique_h pixels « telephone ».

    Rend {facteur, logique (l, h), ecran (l, h), marge, haut, fenetre (l, h)}.
    """
    facteur = round(HAUTEUR_ECRAN * ecran_h / max(1, logique_h), 3)
    lh = int(logique_h)
    lw = int(min(ecran_w * LARGEUR_MAX, lh * facteur * RATIO_MAX) / facteur)
    pw, ph = int(round(lw * facteur)), int(round(lh * facteur))
    marge = int(14 * facteur)
    haut = int(40 * facteur)                  # bordure du haut, avec « CircusPhone »
    return {"facteur": facteur, "logique": (lw, lh), "ecran": (pw, ph),
            "marge": marge, "haut": haut,
            "fenetre": (pw + 2 * marge, ph + haut + marge)}


class _Vue(QGraphicsView):
    """Vue de l'ecran agrandi : pas de defilement, jamais."""

    def __init__(self, scene, parent):
        super().__init__(scene, parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                            | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(FOND)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setFocusPolicy(Qt.StrongFocus)

    def scrollContentsBy(self, dx, dy):     # fleches, molette : rien ne defile
        pass


class Tablette(QObject):
    """Mode tablette greffe sur l'overlay du telephone (ov).

    entrer() / sortir() deplacent l'ecran du telephone entre la fenetre et
    la scene ; ajuster() met l'ecran a la largeur de la page affichee."""

    def __init__(self, ov):
        super().__init__(ov)
        self.ov = ov
        ecran = QGuiApplication.primaryScreen()
        try:
            g = ecran.geometry()
            ecran_w, ecran_h = g.width(), g.height()
        except Exception:
            ecran_w, ecran_h = 1920, 1080
        self.geo = geometrie(ecran_w, ecran_h, ov._screen_h)
        self.scene = QGraphicsScene(self)
        self.vue = _Vue(self.scene, ov)
        self.vue.hide()
        f = self.geo["facteur"]
        lw, lh = self.geo["logique"]
        pw, ph = self.geo["ecran"]
        self.scene.setSceneRect(0, 0, lw, lh)
        self.vue.setTransform(QTransform.fromScale(f, f))
        self.vue.setGeometry(self.geo["marge"], self.geo["haut"], pw, ph)
        self.scene.focusItemChanged.connect(self._focus)
        # Porteur : fenetre transparente posee une fois pour toutes dans la
        # scene. L'ecran du telephone y entre en enfant, sans devenir une
        # fenetre : son fond blanc a coins arrondis (feuille de style) reste
        # peint comme dans l'overlay, et rien n'est peint autour.
        self.porteur = QWidget()
        self.porteur.setAttribute(Qt.WA_TranslucentBackground, True)
        self.porteur.setFixedSize(lw, lh)
        self.proxy = self.scene.addWidget(self.porteur)
        # Dans la scene, window() rend le porteur : il relaie la seule
        # methode que les apps demandent a l'overlay.
        self.porteur.entrer_dans_champ = self.entrer_dans_champ
        # Agrandissement de la scene, pour les apps qui preparent leurs
        # images a la densite reelle (vignettes de Photos).
        self.porteur.facteur = f
        self.active = False
        # Messagerie (04/12) : conversation ancree a droite de la liste.
        # ancre = l'app Messagerie qui l'accueille ; focus_conv = les touches
        # vont a la conversation (sinon a la liste).
        self.ancre = None
        self.focus_conv = False
        self.vue.viewport().installEventFilter(self)
        try:
            ov.sig_back_contacts.connect(self._retour_liste)
        except Exception:
            pass

    # ------------------------------------------------------------------
    def entrer(self):
        if self.active:
            return
        ov = self.ov
        ecran = ov._screen
        ecran.setParent(self.porteur)
        self.active = True
        ov._stack.currentChanged.connect(self.ajuster)
        ov.setFixedSize(*self.geo["fenetre"])
        self.ajuster()
        ecran.show()
        self.vue.show()
        ov.update()
        # Conversation ouverte en plein ecran sur le telephone : elle passe
        # a droite de la Messagerie.
        if ov._stack.currentWidget() is ov._page_convo:
            self.ancrer_conversation()

    def sortir(self):
        if not self.active:
            return
        ov = self.ov
        ecran = ov._screen
        # Conversation ancree : elle retourne dans la pile du telephone,
        # en plein ecran si c'est elle qui avait la main.
        self.desancrer(montrer=self.conv_active(ov._stack.currentWidget()))
        try:
            ov._stack.currentChanged.disconnect(self.ajuster)
        except (RuntimeError, TypeError):
            pass
        self.vue.hide()
        self.active = False
        ecran.setParent(ov)
        ecran.setGeometry(ov._screen_x, ov._screen_y, ov._screen_w, ov._screen_h)
        self._voile(ov._screen_w, ov._screen_h)
        # Grilles (accueil, dossier Jeux) remises a 3 colonnes.
        for i in range(ov._stack.count()):
            page = ov._stack.widget(i)
            if hasattr(page, "set_grille"):
                try:
                    page.set_grille(None, None)
                except Exception:
                    pass
        ov.setFixedSize(ov._body_w, ov._body_h)
        ecran.show()
        ov.update()

    def ajuster(self, *_):
        """Accueil et apps TABLETTE : toute la largeur ; le reste en portrait,
        a la largeur du telephone, centre."""
        if not self.active:
            return
        ov = self.ov
        lw, lh = self.geo["logique"]
        page = ov._stack.currentWidget()
        # Messagerie quittee (accueil, appel...) : la conversation ancree
        # est refermee, comme sur le telephone. Sauf pour choisir une
        # capture (trombone), qui y revient.
        if (self.ancre is not None and page is not self.ancre
                and page is not getattr(ov, "_page_shots", None)):
            self.desancrer()
        large = page is not None and (page is getattr(ov, "_page_home", None)
                                      or bool(getattr(page, "TABLETTE", False)))
        w = lw if large else min(lw, ov._screen_w)
        # Une grille d'icones (accueil, dossier Jeux) passe a 6 colonnes,
        # icones et libelles a la taille du telephone.
        if large and hasattr(page, "set_grille"):
            try:
                page.set_grille(COLONNES, ov._screen_w)
            except Exception:
                pass
        ov._screen.setGeometry((lw - w) // 2, 0, w, lh)
        self._voile(w, lh)
        self._placer_conv()

    # ------------------------------------------------------------------
    # Messagerie : conversation ancree a droite (04/12)
    # ------------------------------------------------------------------
    def _messagerie(self, creer=False):
        ov = self.ov
        app = getattr(ov, "_app_cache", {}).get("messagerie")
        if app is None and creer:
            try:
                from circusvoip_phone_annuaire import MessagerieApp
                ov._launch_app(MessagerieApp)
            except Exception:
                return None
            app = getattr(ov, "_app_cache", {}).get("messagerie")
        return app

    def ancrer_conversation(self):
        """Affiche l'ecran de conversation de l'overlay a droite de la
        Messagerie, qui devient l'app affichee. False si ce n'est pas
        possible : la conversation s'ouvre alors en plein ecran."""
        if not self.active:
            return False
        ov = self.ov
        app = self._messagerie(creer=True)
        if app is None or not hasattr(app, "panneau_conversation"):
            return False
        if ov._stack.currentWidget() is not app:
            try:
                ov._launch_app(type(app))
            except Exception:
                ov._stack.setCurrentWidget(app)
            # Mode sombre : _launch_app a pu reconstruire la Messagerie
            # (construite sous l'autre theme) ; c'est la nouvelle qui compte.
            app = self._messagerie() or app
        ov._current_app = app
        panneau = app.panneau_conversation()
        if panneau is None:
            return False
        conv = ov._page_convo
        if self.ancre is None:
            # Sortie de la pile, posee sur l'ecran (pas dans l'app : elle
            # garde ses styles, ceux de l'ecran du telephone).
            ov._stack.removeWidget(conv)
            conv.setParent(ov._screen)
            panneau.installEventFilter(self)
            # Fleche Retour inutile ici : la liste est a cote (Echap ou un
            # clic y rend la main). Remise en sortant (desancrer).
            try:
                ov._convo_back.hide()
            except Exception:
                pass
        self.ancre = app
        self.focus_conv = True
        try:
            app.marquer_conversation(getattr(ov, "_convo_pseudo", "") or "")
        except Exception:
            pass
        self._placer_conv()
        return True

    def desancrer(self, montrer=False):
        """Remet la conversation dans la pile du telephone (montrer :
        l'afficher en plein ecran)."""
        app = self.ancre
        if app is None:
            return
        ov = self.ov
        conv = ov._page_convo
        try:
            app._panneau_conv.removeEventFilter(self)
        except Exception:
            pass
        self.ancre = None
        self.focus_conv = False
        conv.hide()
        try:
            ov._convo_back.show()
        except Exception:
            pass
        self._attente(app, True)
        ov._stack.insertWidget(min(4, ov._stack.count()), conv)
        if montrer and ov._stack.currentWidget() is app:
            ov._current_app = None
            ov._stack.setCurrentWidget(conv)
        else:
            self._sortir_du_champ()

    def _placer_conv(self):
        """La conversation ancree suit la place que la Messagerie lui
        reserve ; elle est cachee quand la Messagerie ne l'est pas."""
        app = self.ancre
        if app is None:
            return
        ov = self.ov
        conv = ov._page_convo
        panneau = getattr(app, "_panneau_conv", None)
        if (not self.active or ov._stack.currentWidget() is not app
                or panneau is None or not panneau.isVisibleTo(app)):
            conv.hide()
            return
        hg = panneau.mapTo(ov._screen, QPoint(0, 0))
        conv.setGeometry(hg.x(), hg.y(), panneau.width(), panneau.height())
        self._attente(app, False)       # fond de la conversation transparent
        conv.show()
        conv.raise_()
        voile = getattr(ov, "_voile_reseau", None)
        if voile is not None and voile.isVisible():
            voile.raise_()

    @staticmethod
    def _attente(app, visible):
        att = getattr(app, "_attente", None)
        if att is not None:
            att.setVisible(visible)

    def conv_affichee(self):
        """La conversation ancree est a l'ecran (Messagerie affichee)."""
        return bool(self.active and self.ancre is not None
                    and self.ov._stack.currentWidget() is self.ancre)

    def conv_active(self, page):
        """Les touches vont a la conversation ancree."""
        return bool(self.active and self.ancre is not None
                    and page is self.ancre and self.focus_conv)

    def _retour_liste(self):
        """Retour depuis la conversation ancree : la main revient a la
        liste, la conversation reste affichee a droite."""
        if self.ancre is None or not self.active:
            return
        self.focus_conv = False
        try:
            self.ov._apply_convo_nav_highlight()
        except Exception:
            pass
        self._placer_conv()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if self.ancre is not None and obj is getattr(self.ancre, "_panneau_conv", None):
            if t in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide):
                self._placer_conv()
        elif (t == QEvent.MouseButtonPress and self.ancre is not None
              and self.conv_affichee()):
            # Un clic dit qui a la main : la conversation ou la liste.
            try:
                pos = ev.position().toPoint()
            except AttributeError:
                pos = ev.pos()
            s = self.vue.mapToScene(pos)
            ecran = self.ov._screen
            p = QPoint(int(s.x()) - ecran.x(), int(s.y()) - ecran.y())
            avant = self.focus_conv
            self.focus_conv = self.ov._page_convo.geometry().contains(p)
            if avant != self.focus_conv:
                if not self.focus_conv:
                    self._sortir_du_champ()
                try:
                    self.ov._apply_convo_nav_highlight()
                except Exception:
                    pass
        return False

    def _sortir_du_champ(self):
        """La main quitte la conversation : on ne tape plus dans son champ
        (sinon le D-pad resterait laisse au champ, voir is_text_field)."""
        ov = self.ov
        ov._convo_in_field = False
        try:
            ov._convo_input.clearFocus()
        except Exception:
            pass

    def _voile(self, w, h):
        v = getattr(self.ov, "_voile_reseau", None)
        if v is not None:
            v.setGeometry(0, 0, w, h)

    def entrer_dans_champ(self, widget):
        """Comme l'overlay (premier plan Windows, puis focus du champ), en
        donnant d'abord le focus a la vue : sans lui, la scene ne transmet
        pas les touches au champ."""
        self.ov.entrer_dans_champ(widget)
        if self.active:
            try:
                self.vue.setFocus(Qt.OtherFocusReason)
                widget.setFocus(Qt.OtherFocusReason)
            except Exception:
                pass

    def _focus(self, nouveau, _ancien, _raison):
        """Un champ de l'ecran prend le focus (saisie, jeu) : la vue doit
        l'avoir dans la fenetre pour que les touches lui arrivent."""
        if nouveau is not None and not self.vue.hasFocus():
            self.vue.setFocus(Qt.OtherFocusReason)

    # ------------------------------------------------------------------
    def position(self):
        """Centree dans la zone utile de l'ecran principal (fixe, 03/12)."""
        try:
            d = QGuiApplication.primaryScreen().availableGeometry()
        except Exception:
            return QPoint(100, 100)
        w, h = self.geo["fenetre"]
        return QPoint(d.x() + (d.width() - w) // 2, d.y() + max(0, (d.height() - h) // 2))

    def dessiner(self, p):
        """Le cadre : corps arrondi et « CircusPhone » en haut a gauche."""
        f = self.geo["facteur"]
        haut = self.geo["haut"]
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(BORD), 1.5))
        p.setBrush(QColor(CORPS))
        p.drawRoundedRect(QRectF(self.ov.rect()).adjusted(1, 1, -1, -1), 28 * f, 28 * f)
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
        p.setPen(QColor(GRIS))
        p.drawText(QPointF(x, ligne), "Circus")
        p.setFont(grand)
        p.setPen(QColor(BLANC))
        p.drawText(QPointF(x + fm_p.horizontalAdvance("Circus"), ligne), "Phone")

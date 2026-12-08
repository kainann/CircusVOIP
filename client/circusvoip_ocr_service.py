#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
circusvoip_ocr_service -- acces du client au service OCR (0.5)
================================================================

Trouve le service OCR, le lance si besoin, garde l'abonnement en vie et
rend la derniere lecture. Ne parle qu'avec les appels communs a Circus OCR
(firesstones) et au service EasyOCR de CircusVOIP (circusvoip_ocr_server).

Quel service :
  - CIRCUS_OCR_URL definie (launcher de firesstones) : ce service-la ;
  - sinon Circus OCR s'il est installe (cle de registre ou dossier par
    defaut) : http://127.0.0.1:8765, lance depuis son installation ;
  - sinon le service EasyOCR de CircusVOIP, http://127.0.0.1:8766, lance
    depuis le dossier du client. CIRCUSVOIP_OCR=easyocr le force (essais).

Circus OCR n'est pas modifie : c'est ce module qui s'adapte a ses reponses
(build 15 : texte lu en liste, journal de la hierarchie sous "log").

Le client n'a pas a savoir quel moteur lit l'ecran. Seule exception, qui
disparaitra avec EasyOCR : la calibration manuelle, a ne montrer que si
est_easyocr() est vrai.

Usage :
    ocr = ServiceOcr(journal=_dbg_log)
    ocr.start()                       # au lancement du client
    etat, lignes = ocr.lire()         # a chaque tour de boucle
    ocr.stop()                        # a la fermeture

Bibliotheque standard uniquement.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_PORT = 8766            # service EasyOCR de CircusVOIP
CIRCUS_OCR_PORT = 8765         # Circus OCR (firesstones)
_ENV_URL = (os.environ.get("CIRCUS_OCR_URL") or "").strip()
# "easyocr" : service EasyOCR meme si Circus OCR est installe ; "circus" :
# Circus OCR meme s'il n'est pas trouve (essais).
_CHOIX = (os.environ.get("CIRCUSVOIP_OCR") or "").strip().lower()

# Unique par processus : deux clients du meme nom s'ecraseraient.
CLIENT_ID = f"circusvoip-{os.getpid()}"
# line-1 = la zone la plus proche du joueur, celle de la proximite. La
# chaine des zones parentes (app Urgence) passe par hierarchie().
LIGNES = ["line-1"]

_ICI = os.path.dirname(os.path.abspath(__file__))
# Pas de proxy vers 127.0.0.1, meme si le PC en declare un.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _call(method, path, body=None, timeout=2.0):
    """(code HTTP, JSON) ; (None, None) si le service ne repond pas."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(URL + path, data=data, method=method,
                                 headers=headers)
    try:
        with _opener.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            contenu = json.loads(e.read() or b"{}")
        except Exception:
            contenu = None
        return e.code, contenu
    except (OSError, ValueError):
        return None, None


# ----------------------------------------------------------------------
#  Lancement
# ----------------------------------------------------------------------

# Options ajoutees quand le client lance le service EasyOCR lui-meme.
OPTIONS_SERVICE = []


def demander_images_debogage(dossier=None):
    """--debug-ocr du client : c'est le service qui lit l'ecran, c'est donc
    lui qui sauve les images. Sans effet sur un service deja lance (par une
    session precedente, ou Circus OCR)."""
    OPTIONS_SERVICE[:] = ["--debug-ocr",
                          dossier or os.path.join(_ICI, "circusvoip_debug")]


def _environnement_service():
    """Environnement du client, plus les dossiers que son lanceur a ajoutes
    a sys.path (torch_runtime\\ par exemple) : le service doit trouver les
    memes modules que le client, que le lanceur les ait donnes par
    PYTHONPATH ou en modifiant sys.path."""
    env = dict(os.environ)
    prefixes = tuple(os.path.normcase(os.path.abspath(p))
                     for p in {sys.prefix, sys.base_prefix, sys.exec_prefix} if p)
    ici = os.path.normcase(_ICI)
    extra = []
    for p in sys.path:
        if not p or not os.path.isdir(p):
            continue
        n = os.path.normcase(os.path.abspath(p))
        if (n == ici or p in extra
                or any(n == x or n.startswith(x + os.sep) for x in prefixes)):
            continue
        extra.append(p)
    if extra:
        avant = env.get("PYTHONPATH")
        env["PYTHONPATH"] = os.pathsep.join(extra + ([avant] if avant else []))
    return env


def _lancer_service_circusvoip():
    """Lance circusvoip_ocr_server.py avec le Python du client, sans
    fenetre, et les memes chemins de modules (torch compris). Il s'arrete
    seul 60 s apres le depart du dernier abonne."""
    script = os.path.join(_ICI, "circusvoip_ocr_server.py")
    if not os.path.isfile(script):
        return False
    port = urllib.parse.urlsplit(URL).port or DEFAULT_PORT
    try:
        subprocess.Popen(
            [sys.executable, "-B", script, "--port", str(port)] + OPTIONS_SERVICE,
            cwd=_ICI, env=_environnement_service(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True)
    except OSError:
        return False
    return True


def _dossier_circus_ocr():
    """Dossier de Circus OCR : cle ecrite par son installateur
    (InstallLocation ; build 15 : C:\\Users\\<nom>\\AppData\\Local\\Programs\\
    CircusOCR), sinon chemin par defaut."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Circus\Tools\circus-ocr") as key:
            dossier = winreg.QueryValueEx(key, "InstallLocation")[0]
        if os.path.isdir(dossier):
            return dossier
    except (ImportError, OSError):
        pass
    dossier = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs",
                           "CircusOCR")
    return dossier if os.path.isdir(dossier) else None


def _commande_circus_ocr(dossier, port):
    """Commande de lancement de Circus OCR, selon sa version installee.

    Build 15 et suivantes (Rust) : bin\\circus-ocr.exe. On lui demande de
    s'arreter 60 s apres le depart de son dernier abonne, comme le service
    EasyOCR : lance par nous, il ne doit pas survivre au client. Lance par
    un autre outil, il garde son propre reglage.
    Build 14 et avant (Python) : runtime\\python.exe -m circus_ocr."""
    if not dossier:
        return None, None
    for nom in ("circus-ocr.exe", "circus-ocr"):
        exe = os.path.join(dossier, "bin", nom)
        if os.path.isfile(exe):
            return [exe, "--host", "127.0.0.1", "--port", str(port),
                    "--background", "--idle-shutdown-seconds", "60"], os.path.dirname(exe)
    python = os.path.join(dossier, "runtime", "python.exe")
    if os.path.isfile(python):
        return [python, "-B", "-m", "circus_ocr", "--background"], dossier
    return None, None


def _lancer_circus_ocr():
    """Lance Circus OCR detache (sans fenetre). Port pris par un autre
    programme : il s'arrete aussitot, et on reessaie 30 s plus tard."""
    port = urllib.parse.urlsplit(URL).port or CIRCUS_OCR_PORT
    commande, dossier = _commande_circus_ocr(_dossier_circus_ocr(), port)
    if not commande:
        return False
    try:
        subprocess.Popen(
            commande, cwd=dossier,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True)
    except OSError:
        return False
    return True


def _choisir_service():
    """(URL, EXTERNE) : EXTERNE = Circus OCR plutot que le service EasyOCR."""
    if _ENV_URL:
        return _ENV_URL.rstrip("/"), True
    circus = f"http://127.0.0.1:{CIRCUS_OCR_PORT}"
    if _CHOIX == "circus":
        return circus, True
    if _CHOIX != "easyocr" and _commande_circus_ocr(_dossier_circus_ocr(),
                                                    CIRCUS_OCR_PORT)[0]:
        return circus, True
    return f"http://127.0.0.1:{DEFAULT_PORT}", False


URL, EXTERNE = _choisir_service()


def lancer_service():
    """Lance le service attendu a URL. False s'il n'y a rien a lancer."""
    return _lancer_circus_ocr() if EXTERNE else _lancer_service_circusvoip()


# ----------------------------------------------------------------------
#  Reponses de Circus OCR ramenees a la forme attendue par le client
# ----------------------------------------------------------------------

_RX_HUD = re.compile(r"(?i)\bpos\b")


def _normaliser_lecture(res):
    """Build 15 : le texte lu arrive en liste ("texts") et non plus en
    chaine ("text"). Le core re-parse "text" avec notre parseur ; on le
    reconstitue, mais seulement s'il ressemble a une ligne du HUD : sinon
    le core garde la position comprise par Circus OCR."""
    if not isinstance(res, dict) or res.get("text") is not None:
        return res
    textes = res.get("texts")
    if not isinstance(textes, list):
        return res
    morceaux = []
    for t in textes:
        if isinstance(t, dict):
            t = t.get("text")
        if isinstance(t, str) and t.strip():
            morceaux.append(t.strip())
    texte = "\n".join(morceaux)
    return dict(res, text=texte) if _RX_HUD.search(texte) else res


def _normaliser_hierarchie(data):
    """Build 15 : journal sous "log" (et non "journal") ; un niveau de la
    chaine peut n'avoir que container_name ou displayinfo_name."""
    if not isinstance(data, dict):
        return data
    data = dict(data)
    if "journal" not in data and isinstance(data.get("log"), list):
        data["journal"] = list(data["log"])
    h = data.get("hierarchy")
    if isinstance(h, dict) and isinstance(h.get("chain"), list):
        chaine = []
        for d in h["chain"]:
            if isinstance(d, dict) and not d.get("name"):
                d = dict(d, name=(d.get("container_name") or d.get("displayinfo_name")
                                  or d.get("zone")))
            chaine.append(d)
        data["hierarchy"] = dict(h, chain=chaine)
    return data


# ----------------------------------------------------------------------
#  Abonnement et lecture
# ----------------------------------------------------------------------

class ServiceOcr:
    """Garde l'abonnement en vie dans un thread et rend la derniere lecture.

    etat  : absent | demarrage | pret
    modele: "easyocr" pour le service de CircusVOIP ; autre chose pour
            Circus OCR (son modele, par exemple displayinfo-27)."""

    def __init__(self, max_hz=3.0, battement_s=10.0, lignes=None, journal=None):
        self.max_hz = max_hz            # lectures par seconde demandees
        self.battement_s = battement_s  # l'abonnement expire apres 30 s sans battement
        self.lignes = list(lignes or LIGNES)
        self.etat = "absent"
        self.modele = None
        self._reabonner = False
        self._journal = journal or (lambda _m: None)
        self._dernier_ts = None
        self._lecture_montree = False
        self._stop = threading.Event()
        self._fil = None

    def start(self):
        if self._fil is not None and self._fil.is_alive():
            return
        self._stop.clear()
        self._fil = threading.Thread(target=self._entretien, name="ocr-service",
                                     daemon=True)
        self._fil.start()

    def stop(self):
        self._stop.set()
        # Le service s'arrete seul 60 s plus tard s'il n'a plus d'abonne.
        # Ne jamais appeler /shutdown : d'autres outils peuvent l'utiliser.
        _call("DELETE", f"/subscriptions/{CLIENT_ID}", timeout=1.0)

    def _entretien(self):
        prochain_lancement = 0.0
        while not self._stop.is_set():
            code, sante = _call("GET", "/health", timeout=1.0)
            if code != 200:
                if self.etat == "pret":
                    self._journal(f"[OCR SERVICE] service perdu ({URL})")
                maintenant = time.monotonic()
                if maintenant >= prochain_lancement:   # une tentative toutes les 30 s
                    lance = lancer_service()
                    self.etat = "demarrage" if lance else "absent"
                    self._journal(f"[OCR SERVICE] service absent ({URL}) : "
                                  + ("lancement" if lance else "rien a lancer"))
                    prochain_lancement = maintenant + 30.0
                self._stop.wait(2.0)
                continue
            sante = sante if isinstance(sante, dict) else {}
            self.modele = sante.get("model") or sante.get("service")
            reabonner = self._reabonner
            self._reabonner = False
            if (reabonner
                    or _call("POST", f"/subscriptions/{CLIENT_ID}/heartbeat")[0] != 200):
                # 404 : service relance ou abonnement perime -> on se reabonne.
                corps = {"clientId": CLIENT_ID, "lineIds": self.lignes,
                         "maxHz": self.max_hz}
                if _call("POST", "/subscriptions", corps)[0] != 200:
                    self._reabonner = self._reabonner or reabonner
                    self._stop.wait(2.0)
                    continue
                self._journal(f"[OCR SERVICE] abonne a {URL} "
                              f"(moteur {self.modele}, {self.max_hz:g} lectures/s)")
            self.etat = "pret"
            self._stop.wait(self.battement_s)

    def lire(self):
        """(etat, lignes). lignes = {"line-1": lecture, ...}, seulement si la
        capture est NOUVELLE ; None sinon. Un None n'est donc pas une
        lecture vide : c'est la meme capture qu'au tour precedent, a ne pas
        compter comme un echec.

        etat : celui du service ("detected", "waiting-for-displayinfo",
        "waiting-for-game"...), ou "absent" / "demarrage" cote client."""
        code, data = _call("GET", "/broker/latest?lineIds=" + ",".join(self.lignes),
                           timeout=1.0)
        if code != 200 or not isinstance(data, dict):
            return "absent", None
        lignes = {it.get("lineId"): _normaliser_lecture(it.get("result"))
                  for it in (data.get("latest") or [])
                  if isinstance(it, dict) and it.get("result")}
        premiere = lignes.get("line-1")
        if premiere is None:            # capture pas encore lancee
            return "demarrage", None
        if premiere.get("ts") == self._dernier_ts:
            return premiere.get("state"), None
        self._dernier_ts = premiere.get("ts")
        if premiere.get("state") == "detected" and not self._lecture_montree:
            # Une fois par session : la forme exacte d'une lecture, pour
            # suivre les changements de Circus OCR sans outil a part.
            self._lecture_montree = True
            try:
                brut = json.dumps(premiere, ensure_ascii=False, default=str)
            except (TypeError, ValueError):
                brut = repr(premiere)
            self._journal(f"[OCR SERVICE] 1re lecture ({self.modele}) : {brut[:900]}")
        return premiere.get("state"), lignes

    def regler_cadence(self, max_hz):
        """Lectures par seconde demandees. Pris en compte au battement
        suivant (10 s au plus). Le client demande moins quand SC est ferme,
        comme le build 80 qui dormait alors 2 s entre deux lectures."""
        if max_hz != self.max_hz:
            self.max_hz = max_hz
            self._reabonner = True

    def est_easyocr(self):
        """Vrai avec le service EasyOCR de CircusVOIP : seul cas ou montrer
        la calibration manuelle."""
        return self.modele == "easyocr"

    def rectangles(self):
        """Rectangles des lignes lues, en pixels d'ecran (masque, casque)."""
        code, data = _call("GET", "/lines", timeout=1.0)
        return (data or {}).get("lines") if code == 200 else None

    def hierarchie(self, double_lecture=False, timeout=40.0):
        """Chaine des zones (app Urgence). Peut prendre plusieurs secondes
        avec EasyOCR : a appeler hors du thread de l'interface."""
        code, data = _call("POST", "/hierarchy",
                           {"doubleRead": bool(double_lecture)}, timeout=timeout)
        return _normaliser_hierarchie(data) if code == 200 else None

    # -- calibration : service EasyOCR seulement -------------------------

    def zone(self):
        code, data = _call("GET", "/displayinfo", timeout=1.0)
        return data if code == 200 else None

    def zone_auto(self):
        return _call("PUT", "/displayinfo", {"mode": "auto"})[0] == 200

    def zone_manuelle(self, region):
        return _call("PUT", "/displayinfo",
                     {"mode": "manual", "region": dict(region)})[0] == 200

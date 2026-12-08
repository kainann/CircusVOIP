#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
circusvoip_ocr_server -- service OCR de CircusVOIP (0.5)
=========================================================

Lit la position du joueur dans un PROCESSUS A PART et la sert en HTTP
local, avec les memes appels que Circus OCR (firesstones). Le client ne
connait que ces appels : le jour ou le nouvel OCR remplace EasyOCR, il
change d'adresse, pas de code.

Tout ce qui n'existe que pour EasyOCR vit ICI et partira avec ce fichier :
cadence qui menage le GPU, memoire de signe, vidage de la VRAM, detection
et calibration de la zone, images de debogage. Le client ne garde que ce
qui servira encore avec le nouvel OCR (filtres de saut, zones, volume...).

Appels (sous-ensemble de Circus OCR, meme semantique) :
    GET    /health
    GET    /subscriptions
    POST   /subscriptions                  {clientId, lineIds, maxHz}
    POST   /subscriptions/<id>/heartbeat   404 = abonnement perdu
    DELETE /subscriptions/<id>
    GET    /broker/latest?lineIds=line-1
    POST   /hierarchy                      {doubleRead}
    GET    /lines
    GET    /displayinfo
    PUT    /displayinfo                    {mode: "auto"}
                                           {mode: "manual", region: {...}}

Seule line-1 est lue en continu : EasyOCR coute 200 a 500 ms par ligne.
La chaine des zones parentes s'obtient par /hierarchy, a la demande.

Formes PROVISOIRES, a aligner sur Circus OCR quand on aura son archive :
la reponse de /hierarchy et celle de /displayinfo.

Lancement (par le client, sans console) :
    pythonw -B circusvoip_ocr_server.py [--port 8766] [--debug-ocr DIR]
    python  -B circusvoip_ocr_server.py --engine demo --echo   (sans EasyOCR)

Securite : n'ecoute que sur 127.0.0.1 ; refuse toute requete portant un
en-tete Origin (une page web) ou un Host etranger (rebinding DNS) ; pas
d'arret a distance, pas de capture d'un rectangle quelconque. Le service
s'arrete seul 60 s apres le depart du dernier abonne.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import socket
import socketserver
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

VERSION = "0.5.0-dev"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8766          # Circus OCR ecoute sur 8765 : pas de conflit
LINE_IDS = ("line-1", "line-2", "line-3", "line-4")
MAX_BODY = 64 * 1024

_ICI = Path(__file__).resolve().parent
# Meme dossier que les journaux du client (circusvoip_core._DEBUG_DIR) :
# le journal du service pourra etre joint a leur envoi au serveur.
DEFAULT_LOG_DIR = _ICI / "circusvoip_debug"
CLIENT_CONFIG = _ICI / "circusvoip_client_config.json"
# Derniere zone trouvee par le detecteur : propre au service EasyOCR.
ZONE_MEMORY = _ICI / "circusvoip_ocr_zone.json"


@dataclass
class Timing:
    """Durees du service, en secondes. Reglables pour les tests."""
    min_period: float = 0.35         # cadence du core build 80 (OCR_TARGET_PERIOD_S)
    stable_period: float = 0.5       # joueur immobile (OCR_STABLE_PERIOD_S)
    stable_threshold: int = 3        # lectures identiques avant de ralentir
    # Lectures vides d'affilee -> pause en plus (OCR_EMPTY_BACKOFF_STAGES),
    # du seuil le plus haut au plus bas.
    empty_backoff: tuple = ((60, 0.5), (30, 0.3), (10, 0.1))
    sub_ttl: float = 30.0            # abonnement perime sans battement
    idle_exit: float = 60.0          # arret seul sans abonne
    watchdog: float = 60.0           # lecture figee -> sortie, le client relance
    first_read_watchdog: float = 600.0  # 1re lecture : chargement d'EasyOCR et des modeles
    housekeeping: float = 30.0       # stats, metriques, vidage de la VRAM
    redetect_after_empty: int = 20   # lectures vides avant de chercher la zone
    redetect_every: float = 60.0     # pas plus d'une recherche par minute
    guard_tick: float = 1.0          # frequence du fil de garde


# ======================================================================
# Journal
# ======================================================================

class ServiceLog:
    """Journal du service : un fichier par lancement.

    capture() collecte EN PLUS les lignes ecrites par le thread courant :
    /hierarchy rend ainsi le journal de SA lecture, sans les lignes de la
    boucle temps reel. Dans le client, la capture d'urgence remplacait le
    logger du module OCR pendant sa lecture (revue du 28/11, point 12)."""

    KEEP = 10

    def __init__(self, directory=None, echo=False):
        self._lock = threading.Lock()
        self._local = threading.local()
        self._echo = echo
        self.path = None
        if directory is not None:
            try:
                d = Path(directory)
                d.mkdir(parents=True, exist_ok=True)
                self._rotate(d)
                self.path = d / time.strftime("ocr_service_%d%m%Y_%H%M%S.log")
            except OSError:
                self.path = None

    def _rotate(self, d):
        try:
            anciens = sorted(d.glob("ocr_service_*.log"),
                             key=lambda p: p.stat().st_mtime)
            for p in anciens[:max(0, len(anciens) - (self.KEEP - 1))]:
                try:
                    p.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    def write(self, msg):
        msg = str(msg)
        buf = getattr(self._local, "buffer", None)
        if buf is not None:
            buf.append(msg)
        now = time.time()
        line = (f"[{time.strftime('%H:%M:%S', time.localtime(now))}"
                f".{int(now * 1000) % 1000:03d}] {msg}\n")
        with self._lock:
            if self.path is not None:
                try:
                    with open(self.path, "a", encoding="utf-8") as f:
                        f.write(line)
                except OSError:
                    pass
            # pythonw : sys.stdout vaut None.
            if self._echo and sys.stdout is not None:
                try:
                    sys.stdout.write(line)
                    sys.stdout.flush()
                except Exception:
                    pass

    @contextmanager
    def capture(self):
        precedent = getattr(self._local, "buffer", None)
        buf = []
        self._local.buffer = buf
        try:
            yield buf
        finally:
            self._local.buffer = precedent


# ======================================================================
# Metriques (version courte de circusvoip_core._log_system_metrics)
# ======================================================================

_METRICS = {"proc": None, "nvml": None}


def _metrics_line():
    """CPU et RAM du service, GPU et VRAM (dont celle du service). None tant
    que psutil s'amorce (son 1er cpu_percent rend toujours 0)."""
    parts = []
    try:
        import psutil
        if _METRICS["proc"] is None:
            _METRICS["proc"] = psutil.Process()
            _METRICS["proc"].cpu_percent(None)
            return None
        p = _METRICS["proc"]
        ncpu = psutil.cpu_count() or 1
        parts.append(f"Service={p.cpu_percent(None) / ncpu:.0f}%/"
                     f"{p.memory_info().rss / 2**20:.0f}MB")
    except Exception:
        pass
    try:
        if _METRICS["nvml"] is None:
            import pynvml
            pynvml.nvmlInit()
            _METRICS["nvml"] = (pynvml.nvmlDeviceGetHandleByIndex(0)
                                if pynvml.nvmlDeviceGetCount() > 0 else False)
        h = _METRICS["nvml"]
        if h:
            import pynvml
            util = pynvml.nvmlDeviceGetUtilizationRates(h)
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            mien = 0.0
            try:
                for pr in pynvml.nvmlDeviceGetComputeRunningProcesses(h):
                    if pr.pid == os.getpid() and pr.usedGpuMemory:
                        mien = pr.usedGpuMemory / 2**20
            except Exception:
                pass
            parts.append(f"GPU={util.gpu}% VRAM={mem.used / 2**30:.1f}/"
                         f"{mem.total / 2**30:.1f}GB dont service={mien:.0f}MB")
    except Exception:
        _METRICS["nvml"] = False
    return " | ".join(parts) or None


# ======================================================================
# Abonnes
# ======================================================================

class Subscriptions:
    """Comme dans Circus OCR : un abonnement vit tant qu'il bat, et le
    service s'arrete seul quand il n'en reste aucun."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._subs = {}
        self._empty_since = clock()

    def put(self, client_id, line_ids, max_hz):
        now = self._clock()
        with self._lock:
            sub = {"clientId": client_id, "lineIds": list(line_ids),
                   "maxHz": float(max_hz), "since": now, "seen": now}
            self._subs[client_id] = sub
            return self._public(sub, now)

    def beat(self, client_id):
        with self._lock:
            sub = self._subs.get(client_id)
            if sub is None:
                return False
            sub["seen"] = self._clock()
            return True

    def remove(self, client_id):
        with self._lock:
            removed = self._subs.pop(client_id, None) is not None
            if removed and not self._subs:
                self._empty_since = self._clock()
            return removed

    def expire(self, ttl):
        now = self._clock()
        with self._lock:
            morts = [k for k, s in self._subs.items() if now - s["seen"] > ttl]
            for k in morts:
                del self._subs[k]
            if morts and not self._subs:
                self._empty_since = now
            return morts

    def max_hz(self):
        with self._lock:
            return max((s["maxHz"] for s in self._subs.values()), default=None)

    def count(self):
        with self._lock:
            return len(self._subs)

    def idle_for(self):
        with self._lock:
            if self._subs:
                return 0.0
            return self._clock() - self._empty_since

    def snapshot(self):
        now = self._clock()
        with self._lock:
            return [self._public(s, now) for s in self._subs.values()]

    @staticmethod
    def _public(sub, now):
        return {"clientId": sub["clientId"], "lineIds": list(sub["lineIds"]),
                "maxHz": sub["maxHz"], "ageS": round(now - sub["since"], 1)}


# ======================================================================
# Zone de lecture (propre a EasyOCR)
# ======================================================================

def _region(value):
    """Rectangle d'ecran valide (pixels physiques, gamma) ou None.
    left/top peuvent etre negatifs : ecran a gauche ou au-dessus du
    principal."""
    if not isinstance(value, dict):
        return None
    try:
        r = {k: int(round(float(value[k])))
             for k in ("left", "top", "width", "height")}
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < r["width"] <= 16384 and 0 < r["height"] <= 1024):
        return None
    if abs(r["left"]) > 65536 or abs(r["top"]) > 65536:
        return None
    try:
        gamma = float(value.get("gamma", 0.5))
    except (TypeError, ValueError):
        gamma = 0.5
    r["gamma"] = gamma if 0.1 <= gamma <= 2.0 else 0.5
    return r


def _fmt(r):
    return (f"{r['width']}x{r['height']} a ({r['left']},{r['top']}) "
            f"gamma={r.get('gamma')}")


def _sur_un_ecran(r, ecrans):
    """Vrai si le rectangle tient dans un ecran branche (ou si la liste des
    ecrans est inconnue). Meme controle que le client du build 80 sur la
    zone sauvee : un ecran debranche ne doit pas laisser une zone morte."""
    if not ecrans:
        return True
    for m in ecrans:
        try:
            if (m["left"] <= r["left"]
                    and r["left"] + r["width"] <= m["left"] + m["width"]
                    and m["top"] <= r["top"]
                    and r["top"] + r["height"] <= m["top"] + m["height"]):
                return True
        except (KeyError, TypeError):
            continue
    return False


def _lire_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


class ZoneManager:
    """Ou lire la ligne Zone. Propre a EasyOCR : Circus OCR trouve seul le
    bloc, et la calibration manuelle disparaitra avec ce service.

      manuel : le rectangle trace par le joueur, repris de la config du
               client (zone_source == "manuel") au lancement, ou recu par
               PUT /displayinfo quand il recalibre ;
      auto   : au lancement, la derniere zone trouvee par le detecteur,
               sinon celle sauvee par le client, sinon l'heuristique
               historique (auto_ocr_zone) ; puis le detecteur du 28/11 si
               elle ne lit rien : SC pas encore en jeu, ligne Client: du
               PTU, SC sur un autre ecran. Le detecteur ne rend jamais une
               zone fausse ; s'il echoue, on garde la zone courante et on
               reessaie plus tard.
    """

    def __init__(self, engine, log, timing, clock=time.monotonic):
        self._engine, self._log = engine, log
        self._t, self._clock = timing, clock
        self._lock = threading.Lock()
        self.mode = "auto"
        self.source = None
        self.region = None
        self._empty = 0
        self._last_detect = None
        self._detect_now = False
        self._memory = None

    def load_client_config(self, path, ecrans=None):
        """Reprend une zone manuelle sauvee par le client (build 80)."""
        cfg = _lire_json(path)
        if cfg is None or cfg.get("zone_source") != "manuel":
            return False
        r = _region(cfg.get("zone_coords"))
        if r is None:
            return False
        if not _sur_un_ecran(r, ecrans):
            self._log.write(f"[ZONE] zone manuelle hors des ecrans branches, "
                            f"ignoree : {_fmt(r)}")
            return False
        self.set_manual(r, why="config du client")
        return True

    def load_start(self, client_config, memory, ecrans=None):
        """Zone de depart. Le client du build 81 partait de la zone sauvee
        dans sa config, quelle que soit sa source ; partir de l'heuristique
        (ecran principal) laissait le joueur sans position jusqu'a ce que
        le detecteur trouve la ligne (2 min 30 le 30/11, SC sur l'ecran 2).

        Ordre : zone manuelle du client ; zone sauvee par le client (build
        81, auto) ; derniere zone trouvee par le detecteur ; sinon
        l'heuristique, au premier besoin. Hors manuel, le mode reste auto :
        si la zone ne lit rien, le detecteur prend le relais.

        La zone du client passe AVANT celle du detecteur : le 30/11, au meme
        endroit, la zone du client lisait 42 lignes sur 42 et celle du
        detecteur (857x15, plus serree) 2 sur 28. Une detection ne doit pas
        remplacer, au lancement suivant, une zone qui marchait."""
        self._memory = memory
        if self.load_client_config(client_config, ecrans):
            return "manuel"
        for path, cle, source, quoi in (
                (client_config, "zone_coords", "config", "zone sauvee par le client"),
                (memory, "region", "memoire", "derniere zone du detecteur")):
            if path is None:
                continue
            r = _region((_lire_json(path) or {}).get(cle))
            if r is None:
                continue
            if not _sur_un_ecran(r, ecrans):
                self._log.write(f"[ZONE] {quoi} hors des ecrans branches, "
                                f"ignoree : {_fmt(r)}")
                continue
            with self._lock:
                self.region, self.source = r, source
            self._log.write(f"[ZONE] depart : {quoi} : {_fmt(r)}")
            return source
        return None

    def _retenir(self, r):
        """Garde la zone trouvee par le detecteur pour le prochain lancement."""
        if self._memory is None:
            return
        try:
            tmp = Path(str(self._memory) + ".tmp")
            tmp.write_text(json.dumps({"region": r, "ts": int(time.time())}),
                           encoding="utf-8")
            os.replace(tmp, self._memory)
        except OSError as e:
            self._log.write(f"[ZONE] zone non retenue : {e!r}")

    def set_manual(self, region, why="PUT /displayinfo"):
        with self._lock:
            self.mode, self.source, self.region = "manual", "manuel", dict(region)
            self._empty, self._detect_now = 0, False
        self._log.write(f"[ZONE] manuelle ({why}) : {_fmt(region)}")

    def set_auto(self):
        with self._lock:
            self.mode = "auto"
            self._empty = 0
            self._detect_now = True
        self._log.write("[ZONE] mode auto : recherche de la zone demandee")

    def current(self):
        with self._lock:
            if self.region is None and self.mode == "auto":
                try:
                    r = _region(self._engine.default_zone())
                except Exception as e:
                    r = None
                    self._log.write(f"[ZONE] heuristique KO : {e!r}")
                if r is not None:
                    self.region, self.source = r, "heuristique"
                    self._log.write(f"[ZONE] heuristique : {_fmt(r)}")
            return dict(self.region) if self.region else None

    def after_read(self, ok):
        """True si la boucle doit lancer le detecteur maintenant."""
        with self._lock:
            if self.mode != "auto":
                return False
            if self._detect_now:
                return True
            if ok:
                self._empty = 0
                return False
            self._empty += 1
            if self._empty < self._t.redetect_after_empty:
                return False
            last = self._last_detect
            return last is None or self._clock() - last >= self._t.redetect_every

    def detect(self):
        """Lance le detecteur. Appele par la boucle, verrou du moteur tenu."""
        with self._lock:
            self._detect_now = False
            self._last_detect = self._clock()
        t0 = time.perf_counter()
        try:
            zone, why = self._engine.detect_zone()
        except Exception as e:
            zone, why = None, repr(e)
        ms = (time.perf_counter() - t0) * 1000.0
        r = _region(zone) if zone else None
        with self._lock:
            if self.mode != "auto":
                # Recalibre pendant la recherche : le joueur a raison.
                return False
            if r is None:
                ok = False
            else:
                self.region, self.source, self._empty = r, "detecteur", 0
                ok = True
        if ok:
            self._log.write(f"[ZONE] detecteur : {_fmt(r)} en {ms:.0f} ms ({why})")
            self._retenir(r)
        else:
            self._log.write(f"[ZONE] detecteur : rien en {ms:.0f} ms ({why}), "
                            f"zone courante gardee")
        return ok

    def state(self):
        with self._lock:
            return {"mode": self.mode, "source": self.source,
                    "region": dict(self.region) if self.region else None}


# ======================================================================
# Signe moins (propre a EasyOCR)
# ======================================================================

class SignStage:
    """Tout le traitement du signe moins, propre a EasyOCR (qui ne lit
    jamais le '-' : ils viennent tous de la restauration visuelle). Sorti
    de la boucle du core, build 80/81, _ocr_loop_inner, dans le meme ordre :

      1. memoire de signe (etape proactive) ;
      2. vote de bascule : une lecture qui retourne un signe est ecartee
         (SIGN FLIP IGNORE), sauf si trois lectures de suite concordent
         (SIGN FLIP BASCULE : la memoire etait fausse, on la recale) ;
      3. tiret restaure visuellement : accepte (SIGN FLIP ACCEPT), sauf
         s'il contredit une memoire tres sure (SIGN FLIP REJECT) ;
      4. garde du filtre de saut : le core n'acceptait jamais un saut de
         plus de 35 m qui n'est qu'un signe retourne (AXIS JUMP CONVERGE
         BLOCKED). Le client garde le filtre de saut, sans ce cas : c'est
         ici qu'on ecarte ces lectures.

    La reference est la derniere position PUBLIEE par le service, la ou le
    core prenait la derniere acceptee par tous ses filtres.

    Appelee sous le verrou du moteur, juste apres la lecture : le drapeau
    de tiret restaure est donc celui de CETTE lecture. Dans le client, une
    capture d'urgence pouvait l'ecraser entre les deux (revue du 28/11,
    point 11).

    process() rend la position, ou None si elle est ecartee."""

    LOG_EVERY = 30.0       # SIGN_APPLY_LOG_INTERVAL du core
    VOTE_TARGET = 3        # SIGN_FLIP_VOTE_TARGET du core
    AXIS_MAX_JUMP = 35.0   # AXIS_MAX_JUMP du core (filtre de saut du client)
    STABLE_MIN_ABS = 50.0  # seuil de SIGN FLIP REJECT dans le core

    def __init__(self, engine, log, clock=time.monotonic):
        self._apply = getattr(engine, "apply_sign_memory", None)
        self._flip = getattr(engine, "is_sign_flip", None)
        self._state = getattr(engine, "sign_state", None)
        self._log, self._clock = log, clock
        self._last_log = {}
        self.last = None
        self._pending, self._consec = None, 0
        self.rejected = 0

    @staticmethod
    def _xyz(p):
        return (f"{p.get('x')},{p.get('y')},{p.get('z')}")

    def process(self, pos, minus_restored=False):
        if not pos:
            return pos
        pos = self._memory(pos)
        last = self.last
        if self._flip is None or last is None:
            self.last = pos
            return pos

        flip = self._is_flip(last, pos)
        accepte = False
        if flip and not minus_restored:
            p = self._pending
            if (p is not None
                    and not self._is_flip(p, pos, tolerance_flipped=3.0,
                                          tolerance_unflipped=8.0)
                    and pos.get("container_id") == p.get("container_id")
                    and all(abs((pos.get(k) or 0) - (p.get(k) or 0)) < 3.0
                            for k in ("x", "y", "z"))):
                self._consec += 1
            else:
                self._pending, self._consec = pos, 1
            if self._consec < self.VOTE_TARGET:
                self._log.write(f"[SIGN FLIP IGNORE] last={self._xyz(last)} "
                                f"nouveau={self._xyz(pos)} "
                                f"(vote {self._consec}/{self.VOTE_TARGET})")
                self.rejected += 1
                return None
            self._log.write(f"[SIGN FLIP BASCULE] apres {self._consec} votes "
                            f"consecutifs, on accepte : last={self._xyz(last)} "
                            f"-> nouveau={self._xyz(pos)}")
            self._relearn(pos)
            self._pending, self._consec = None, 0
            accepte = True
        else:
            self._pending, self._consec = None, 0

        if flip and minus_restored:
            if self._contradicts_stable_memory(pos):
                self.rejected += 1
                return None
            self._log.write(f"[SIGN FLIP ACCEPT] tiret restaure visuellement, "
                            f"on bascule : last={self._xyz(last)} "
                            f"-> nouveau={self._xyz(pos)}")
            accepte = True

        if not accepte and self._flip_beyond_jump(last, pos):
            self._log.write(f"[SIGN FLIP GARDE] saut de plus de "
                            f"{self.AXIS_MAX_JUMP:.0f} m qui n'est qu'un signe "
                            f"retourne : last={self._xyz(last)} "
                            f"nouveau={self._xyz(pos)}")
            self.rejected += 1
            return None
        self.last = pos
        return pos

    def _is_flip(self, a, b, **kw):
        try:
            return bool(self._flip(a, b, **kw))
        except Exception:
            return False

    def _relearn(self, pos):
        """Vote a bascule : la memoire etait fausse, on la recale."""
        cid = pos.get("container_id")
        if not cid or self._state is None:
            return
        mem_all, streak, hist, near_zero, _trust = self._state()
        mem = mem_all.setdefault(cid, {})
        for ax in ("x", "y", "z"):
            v = pos.get(ax)
            if v is not None and abs(v) >= near_zero:
                mem[ax] = -1 if v < 0 else +1
            streak.pop((cid, ax), None)
            hist.pop((cid, ax), None)
        self._log.write(f"[SIGN MEMORY UPDATE] memoire mise a jour suite au "
                        f"vote pour {cid}")

    def _contradicts_stable_memory(self, pos):
        cid = pos.get("container_id")
        if not cid or self._state is None:
            return False
        mem_all, streak, _hist, _near, trust = self._state()
        mem = mem_all.get(cid, {})
        for axis in ("x", "y", "z"):
            signe = mem.get(axis)
            if not signe:
                continue
            n = streak.get((cid, axis), 0)
            if n < trust:
                continue
            val = pos.get(axis, 0) or 0
            if abs(val) < self.STABLE_MIN_ABS:
                continue
            if (-1 if val < 0 else +1) != signe:
                self._log.write(f"[SIGN FLIP REJECT] sign-flip detecte mais "
                                f"memoire stable contredit sur {axis} "
                                f"(streak={n}, val={val}, memorized={signe})")
                return True
        return False

    def _flip_beyond_jump(self, last, pos):
        cid = pos.get("container_id")
        if cid is None or cid != last.get("container_id"):
            return False
        if not any(abs((pos.get(k) or 0) - (last.get(k) or 0)) > self.AXIS_MAX_JUMP
                   for k in ("x", "y", "z")):
            return False
        for k in ("x", "y", "z"):
            va, vb = last.get(k, 0) or 0, pos.get(k, 0) or 0
            if (va * vb < 0 and abs(abs(va) - abs(vb)) < 5.0
                    and max(abs(va), abs(vb)) >= 2.0):
                return True
        return False

    def _memory(self, pos):
        if self._apply is None:
            return pos
        try:
            pos, corrections = self._apply(pos)
        except Exception as e:
            self._log.write(f"[SIGN MEMORY] erreur : {e!r}")
            return pos
        if corrections:
            sig = "|".join(f"{ax}:{round(old)}->{round(new)}"
                           for ax, old, new in corrections)
            now = self._clock()
            last = self._last_log.get(sig)
            if last is None or now - last >= self.LOG_EVERY:
                if len(self._last_log) > 500:
                    self._last_log.clear()
                self._last_log[sig] = now
                details = ", ".join(f"{ax}: {old:+.2f} -> {new:+.2f}"
                                    for ax, old, new in corrections)
                self._log.write(f"[SIGN MEMORY APPLY] correction {details}")
        return pos


# ======================================================================
# Service
# ======================================================================

class OcrService:
    """Une seule boucle de lecture pour tous les abonnes, a la cadence du
    plus exigeant, freinee comme dans le core quand le joueur est immobile
    ou que rien ne se lit."""

    def __init__(self, engine, log, timing=None, exit_fn=None,
                 clock=time.monotonic, wall=time.time):
        self.engine, self.log = engine, log
        self.t = timing or Timing()
        self._clock, self._wall = clock, wall
        self._exit_fn = exit_fn or (lambda code: os._exit(code))
        self.subs = Subscriptions(clock)
        self.zones = ZoneManager(engine, log, self.t, clock)
        self.signs = SignStage(engine, log, clock)
        # Lecture + drapeau de tiret atomiques ; hierarchie et detection
        # serialisees avec la boucle, comme dans le client aujourd'hui.
        self.engine_lock = threading.Lock()
        self._latest = None
        self._latest_lock = threading.Lock()
        self._stop = threading.Event()
        self._tick = clock()
        self._first_read_done = False
        self._exiting = False
        self._stable_key, self._stable = None, 0
        self._empty_run = 0
        self._stats = {"tries": 0, "ok": 0}
        self._stats_t0 = clock()
        self._err_logged = 0.0

    # -- cycle de vie ---------------------------------------------------

    def start(self):
        for cible, nom in ((self._capture_loop, "ocr-lecture"),
                           (self._guard_loop, "ocr-garde")):
            threading.Thread(target=cible, name=nom, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _exit(self, code, why):
        if self._exiting:
            return
        self._exiting = True
        self.log.write(f"[ARRET] {why} (code {code})")
        self._stop.set()
        self._exit_fn(code)

    # -- etat -----------------------------------------------------------

    def pipeline(self):
        try:
            return self.engine.pipeline()
        except Exception:
            return getattr(self.engine, "name", "?")

    def health(self):
        return {"status": "ok", "service": "circusvoip-ocr",
                "version": VERSION, "model": getattr(self.engine, "name", "?"),
                "pipeline": self.pipeline(), "subscribers": self.subs.count()}

    def latest(self):
        with self._latest_lock:
            return dict(self._latest) if self._latest else None

    def lines(self):
        r = self.zones.current()
        if not r:
            return {"lines": []}
        manuel = self.zones.state()["mode"] == "manual"
        return {"lines": [{"id": "line-1", "label": "Zone", "left": r["left"],
                           "top": r["top"], "width": r["width"],
                           "height": r["height"], "calibrated": manuel}]}

    # -- boucle de lecture ----------------------------------------------

    def _period(self):
        hz = self.subs.max_hz() or 1.0
        p = max(self.t.min_period, 1.0 / max(hz, 1e-3))
        if self._stable >= self.t.stable_threshold:
            p = max(p, self.t.stable_period)
        return p

    def _empty_pause(self):
        for seuil, pause in self.t.empty_backoff:
            if self._empty_run >= seuil:
                return pause
        return 0.0

    def _capture_loop(self):
        prochain = 0.0
        menage = self._clock()
        while not self._stop.is_set():
            self._tick = self._clock()
            if self.subs.count() == 0:
                self._stop.wait(0.25)
                prochain = 0.0
                continue
            now = self._clock()
            if now < prochain:
                self._stop.wait(min(prochain - now, 0.25))
                continue
            prochain = now + self._period()
            try:
                self._read_once()
            except Exception as e:
                # Jamais de boucle morte : on journalise et on continue.
                self.log.write(f"[OCR LOOP] erreur : {e!r}")
            self._tick = self._clock()
            prochain += self._empty_pause()
            if self._clock() - menage >= self.t.housekeeping:
                menage = self._clock()
                self._housekeeping()

    def _read_once(self):
        region = self.zones.current()
        ts = self._wall()
        t0 = time.perf_counter()
        pos, err, text, ecartee = None, None, None, False
        if region is not None:
            with self.engine_lock:
                try:
                    pos = self.engine.read(region)
                except Exception as e:
                    err = e
                if pos:
                    tiret = getattr(self.engine, "minus_restored", None)
                    try:
                        restaure = bool(tiret()) if tiret else False
                    except Exception:
                        restaure = False
                    lu = pos
                    pos = self.signs.process(pos, restaure)
                    # Lecture ecartee pour son signe : le HUD a bien ete lu.
                    # Publiee comme Circus OCR publie une ligne refusee :
                    # etat detected, parsed null.
                    ecartee = pos is None and lu is not None
                last_text = getattr(self.engine, "last_text", None)
                if last_text is not None:
                    try:
                        text = last_text()
                    except Exception:
                        text = None
            self._first_read_done = True
        ms = (time.perf_counter() - t0) * 1000.0
        if err is not None:
            state = "capture-error"
            if self._clock() - self._err_logged > 30.0:
                self._err_logged = self._clock()
                self.log.write(f"[OCR] lecture impossible : {err!r}")
        elif pos or ecartee:
            state = "detected"
        else:
            state = "waiting-for-displayinfo"
        result = {"lineId": "line-1", "state": state, "text": text,
                  "confidence": None, "readable": None,
                  "parsed": dict(pos) if pos else None,
                  "ts": ts, "ms": round(ms, 1), "pipeline": self.pipeline()}
        with self._latest_lock:
            self._latest = result
        self._stats["tries"] += 1
        if pos:
            self._stats["ok"] += 1
            self._empty_run = 0
            cle = (pos.get("container_id"), round(pos.get("x") or 0),
                   round(pos.get("y") or 0), round(pos.get("z") or 0))
            self._stable = self._stable + 1 if cle == self._stable_key else 1
            self._stable_key = cle
        elif not ecartee:
            self._empty_run += 1
        # Sans zone (heuristique indisponible), les lectures vides se
        # comptent aussi : la recherche reste bornee a une par minute.
        if self.zones.after_read(bool(pos) or ecartee):
            with self.engine_lock:
                self.zones.detect()

    def _housekeeping(self):
        now = self._clock()
        dur = max(1e-6, now - self._stats_t0)
        essais, ok = self._stats["tries"], self._stats["ok"]
        z = self.zones.state()
        signe = self.signs.rejected
        self.signs.rejected = 0
        self.log.write(
            f"[STATS {dur:.0f}s] tentes={essais} parses_ok={ok} "
            f"rejetes_signe={signe} "
            f"taux={100 * ok / max(essais, 1):.0f}% cadence={essais / dur:.1f}/s "
            f"zone={z['source']} abonnes={self.subs.count()} "
            f"moteur={self.pipeline()}")
        self._stats = {"tries": 0, "ok": 0}
        self._stats_t0 = now
        ligne = _metrics_line()
        if ligne:
            self.log.write(f"[METRICS] {ligne}")
        menage = getattr(self.engine, "housekeeping", None)
        if menage is not None:
            with self.engine_lock:
                try:
                    menage()
                except Exception as e:
                    self.log.write(f"[VRAM] vidage KO : {e!r}")

    # -- garde ------------------------------------------------------------

    def _guard_loop(self):
        """Ne prend JAMAIS le verrou du moteur : un moteur fige ne doit pas
        bloquer la garde qui doit justement le detecter."""
        while not self._stop.wait(self.t.guard_tick):
            for cid in self.subs.expire(self.t.sub_ttl):
                self.log.write(f"[ABONNES] {cid} perime (aucun battement "
                               f"depuis {self.t.sub_ttl:.0f} s)")
            idle = self.subs.idle_for()
            if idle >= self.t.idle_exit:
                self._exit(0, f"aucun abonne depuis {idle:.0f} s")
                return
            if self.subs.count():
                silence = self._clock() - self._tick
                limite = (self.t.watchdog if self._first_read_done
                          else self.t.first_read_watchdog)
                if silence > limite:
                    self._exit(3, f"lecture figee depuis {silence:.0f} s "
                                  f"(gel EasyOCR / CUDA ?) : sortie, le client "
                                  f"relancera le service")
                    return

    # -- hierarchie -------------------------------------------------------

    def hierarchy(self, double_read):
        region = self.zones.current()
        if region is None:
            return None
        with self.log.capture() as journal:
            t0 = time.perf_counter()
            self.log.write(f"[HIERARCHIE] lecture "
                           f"{'double' if double_read else 'simple'}, "
                           f"zone {_fmt(region)}")
            with self.engine_lock:
                try:
                    hier = self.engine.hierarchy(region, bool(double_read))
                except Exception as e:
                    hier = None
                    self.log.write(f"[HIERARCHIE] erreur : {e!r}")
            ms = (time.perf_counter() - t0) * 1000.0
            self.log.write(f"[HIERARCHIE] {'acceptee' if hier else 'refusee'} "
                           f"en {ms / 1000:.1f} s")
        return {"ok": True, "hierarchy": hier, "doubleRead": bool(double_read),
                "region": region, "ms": round(ms, 1), "journal": journal}


# ======================================================================
# HTTP
# ======================================================================

class _HttpError(Exception):
    def __init__(self, code, err):
        super().__init__(err)
        self.code, self.err = code, err


def _json_default(o):
    """Scalaires numpy (np.float32...) en nombres, pas en chaines : le
    client calcule des distances avec x, y, z."""
    item = getattr(o, "item", None)
    if callable(item):
        try:
            return item()
        except Exception:
            pass
    return str(o)


_RX_CLIENT = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_RX_SUB = re.compile(r"^/subscriptions/([^/]+)$")
_RX_BEAT = re.compile(r"^/subscriptions/([^/]+)/heartbeat$")
_ROUTES = {
    "/health": {"GET"},
    "/subscriptions": {"GET", "POST"},
    "/broker/latest": {"GET"},
    "/hierarchy": {"POST"},
    "/lines": {"GET"},
    "/displayinfo": {"GET", "PUT"},
}


class _Handler(BaseHTTPRequestHandler):
    server_version = "circusvoip-ocr"
    sys_version = ""

    def log_message(self, fmt, *args):
        # Rien sur stderr : sous pythonw, sys.stderr vaut None et la
        # methode d'origine planterait a chaque requete.
        pass

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False,
                          default=_json_default).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, code, err):
        self._send(code, {"error": err})

    def _guard(self):
        # Une page web envoie toujours Origin sur une requete hors de son
        # site ; un logiciel local (client, launcher) jamais.
        if self.headers.get("Origin") is not None:
            self._error(403, "origin-refused")
            return False
        # Rebinding DNS : un nom etranger qui pointe vers 127.0.0.1.
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in self.server.allowed_hosts:
            self._error(403, "host-refused")
            return False
        return True

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise _HttpError(400, "bad-length")
        if n <= 0:
            return {}
        if n > MAX_BODY:
            raise _HttpError(413, "body-too-large")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0]
        if ctype.strip().lower() != "application/json":
            raise _HttpError(415, "json-required")
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise _HttpError(400, "invalid-json")
        if not isinstance(data, dict):
            raise _HttpError(400, "object-required")
        return data

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        if not self._guard():
            return
        url = urlsplit(self.path)
        path = url.path.rstrip("/") or "/"
        svc = self.server.service
        try:
            self._route(svc, method, path, url.query)
        except _HttpError as e:
            self._error(e.code, e.err)
        except Exception as e:
            svc.log.write(f"[HTTP] {method} {path} : {e!r}")
            self._error(500, "internal-error")

    def _route(self, svc, method, path, query):
        m = _RX_BEAT.match(path)
        if m:
            if method != "POST":
                raise _HttpError(405, "method-not-allowed")
            if svc.subs.beat(m.group(1)):
                return self._send(200, {"ok": True})
            raise _HttpError(404, "unknown-subscription")
        m = _RX_SUB.match(path)
        if m:
            if method != "DELETE":
                raise _HttpError(405, "method-not-allowed")
            removed = svc.subs.remove(m.group(1))
            if removed:
                svc.log.write(f"[ABONNES] - {m.group(1)}")
            return self._send(200, {"ok": True, "removed": removed})
        if path not in _ROUTES:
            raise _HttpError(404, "not-found")
        if method not in _ROUTES[path]:
            raise _HttpError(405, "method-not-allowed")

        if path == "/health":
            return self._send(200, svc.health())

        if path == "/subscriptions" and method == "GET":
            subs = svc.subs.snapshot()
            return self._send(200, {"subscriptions": subs, "count": len(subs)})

        if path == "/subscriptions":
            body = self._body()
            cid = body.get("clientId")
            if not isinstance(cid, str) or not _RX_CLIENT.match(cid):
                raise _HttpError(400, "bad-client-id")
            lignes = body.get("lineIds") or ["line-1"]
            if (not isinstance(lignes, list)
                    or not all(isinstance(x, str) and x in LINE_IDS for x in lignes)):
                raise _HttpError(400, "bad-line-ids")
            try:
                hz = float(body.get("maxHz", 3.0))
            except (TypeError, ValueError):
                raise _HttpError(400, "bad-max-hz")
            if not math.isfinite(hz):
                raise _HttpError(400, "bad-max-hz")
            hz = min(10.0, max(0.2, hz))
            sub = svc.subs.put(cid, lignes, hz)
            svc.log.write(f"[ABONNES] + {cid} lignes={','.join(lignes)} "
                          f"maxHz={hz:g}")
            return self._send(200, {"ok": True, "subscription": sub})

        if path == "/broker/latest":
            demande = parse_qs(query).get("lineIds", [""])[0]
            ids = [x for x in demande.split(",") if x] or ["line-1"]
            derniere = svc.latest()
            return self._send(200, {"latest": [
                {"lineId": lid, "result": derniere if lid == "line-1" else None}
                for lid in ids]})

        if path == "/hierarchy":
            body = self._body()
            rep = svc.hierarchy(bool(body.get("doubleRead", False)))
            if rep is None:
                raise _HttpError(409, "no-zone")
            return self._send(200, rep)

        if path == "/lines":
            return self._send(200, svc.lines())

        if path == "/displayinfo" and method == "GET":
            svc.zones.current()
            return self._send(200, svc.zones.state())

        if path == "/displayinfo":
            body = self._body()
            mode = body.get("mode")
            if mode == "auto":
                svc.zones.set_auto()
            elif mode == "manual":
                r = _region(body.get("region") or body.get("rect"))
                if r is None:
                    raise _HttpError(400, "bad-region")
                svc.zones.set_manual(r)
            else:
                raise _HttpError(400, "bad-mode")
            return self._send(200, svc.zones.state())

        raise _HttpError(404, "not-found")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Sous Windows, SO_REUSEADDR laisserait un 2e service se lier au meme
    # port. Un seul service par port : le 2e echoue et s'arrete.
    allow_reuse_address = False

    def __init__(self, address, service):
        self.service = service
        super().__init__(address, _Handler)
        port = self.server_address[1]
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):          # Windows
            self.socket.setsockopt(socket.SOL_SOCKET,
                                   socket.SO_EXCLUSIVEADDRUSE, 1)
        # Pas HTTPServer.server_bind : son getfqdn() peut prendre plusieurs
        # secondes sur un PC au DNS mal regle.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = host, port

    def handle_error(self, request, client_address):
        try:
            derniere = traceback.format_exc().strip().splitlines()[-1]
            self.service.log.write(f"[HTTP] erreur : {derniere}")
        except Exception:
            pass


def make_server(service, host=DEFAULT_HOST, port=DEFAULT_PORT):
    return _Server((host, port), service)


# ======================================================================
# Moteurs
# ======================================================================

class EasyOcrEngine:
    """Le moteur actuel, circusvoip_sc_ocr, appele par son API publique et
    sans rien y changer : la lecture est celle du client, au caractere pres."""

    name = "easyocr"

    def __init__(self, log, debug_dir=None):
        import circusvoip_sc_ocr as sco
        self._sco = sco
        sco.set_logger(log.write)
        if hasattr(sco, "set_log_system_metrics"):
            # BASELINE / POST-OCR autour du chargement d'EasyOCR.
            sco.set_log_system_metrics(
                lambda label="": log.write(f"[METRICS {label}] "
                                           f"{_metrics_line() or '-'}"))
        if debug_dir:
            sco.enable_debug_screens(debug_dir)

    def pipeline(self):
        reader = getattr(self._sco, "_easy_ocr", None)
        if not reader:
            return "easyocr"
        dev = str(getattr(reader, "device", "") or "")
        return "easyocr-gpu" if dev.startswith("cuda") else "easyocr-cpu"

    def read(self, region):
        return self._sco.read_coords(region)

    def apply_sign_memory(self, pos):
        return self._sco.apply_sign_memory(pos)

    def minus_restored(self):
        """Tiret restaure sur la DERNIERE lecture (lu sous le verrou)."""
        return self._sco.get_minus_was_restored()

    def is_sign_flip(self, a, b, **kw):
        return self._sco.is_sign_flip(a, b, **kw)

    def sign_state(self):
        s = self._sco
        return (s._sign_memory_per_container, s._sign_correction_streak,
                s._sign_correction_history, s.SIGN_NEAR_ZERO,
                s.SIGN_RESTORE_TRUST_MIN_STREAK)

    def default_zone(self):
        return self._sco.auto_ocr_zone()

    def monitors(self):
        try:
            return self._sco.list_monitors()
        except Exception:
            return None

    def hierarchy(self, region, double_read):
        return self._sco.capture_hierarchy(region, lines=8, attempts=3,
                                           double_lecture=double_read)

    def detect_zone(self):
        """Detecteur du 28/11 (circusvoip_zone_auto) sur chaque ecran ; la
        premiere zone qui se lit gagne."""
        try:
            import circusvoip_zone_auto as za
        except ImportError:
            return None, "circusvoip_zone_auto.py absent"
        s = self._sco
        s._ensure_imaging()
        reader = s._get_easy_ocr()
        if reader is None:
            return None, "EasyOCR indisponible"
        import mss
        raisons = []
        with mss.mss() as sct:          # ferme a la sortie : pas de fuite GDI
            for i, mon in enumerate(sct.monitors[1:], 1):
                img = s._cv2.cvtColor(s._np.array(sct.grab(mon)),
                                      s._cv2.COLOR_BGRA2BGR)
                zone, diag = za.detecter_dans_image(
                    s, reader, img, (mon["left"], mon["top"]))
                if zone:
                    return zone, f"ecran {i}, ligne {diag.get('ligne')!r}"
                raisons.append(f"ecran {i} : {diag.get('raison')}")
        return None, " ; ".join(raisons) or "aucun ecran"

    def housekeeping(self):
        torch = sys.modules.get("torch")
        if torch is None:
            return
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


class DemoEngine:
    """Sans EasyOCR ni capture : une position qui tourne lentement dans un
    conteneur fictif. Pour brancher et essayer le client sans Star Citizen."""

    name = "demo"

    def __init__(self, log=None):
        self._t0 = time.monotonic()

    def pipeline(self):
        return "demo"

    def read(self, region):
        a = (time.monotonic() - self._t0) / 10.0
        return {"zone": "demo_container", "container_id": "100000000001",
                "container_name": "Demo_Container",
                "x": round(5 * math.cos(a), 2), "y": round(5 * math.sin(a), 2),
                "z": 0.0, "location": None, "surface": False,
                "server_id": None, "altitude": None}

    def default_zone(self):
        return {"left": 0, "top": 0, "width": 800, "height": 20, "gamma": 0.5}

    def detect_zone(self):
        return None, "moteur de demonstration"

    def hierarchy(self, region, double_read):
        return {"chain": [{"name": "Demo_Container",
                           "container_id": "100000000001",
                           "x": 1.0, "y": 2.0, "z": 3.0}],
                "system": {"container_id": "900000000009",
                           "x": 1.0e9, "y": 2.0e9, "z": 3.0e9}}


# ======================================================================
# Lancement
# ======================================================================

def _dpi_physique():
    """Pixels physiques, comme le client : il fixe la meme sensibilite au
    DPI avant tout le reste. Sans elle, sur un ecran mis a l'echelle
    (150 %, 200 %), service et client ne parleraient pas des memes
    coordonnees : zone calibree, masque et capture seraient decales. mss
    la fixe aussi, mais seulement a sa premiere capture."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(
                ctypes.c_void_p(-4))            # PER_MONITOR_AWARE_V2
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def main(argv=None):
    _dpi_physique()
    p = argparse.ArgumentParser(description="Service OCR de CircusVOIP")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--engine", choices=("easyocr", "demo"), default="easyocr")
    p.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR))
    p.add_argument("--debug-ocr", default=None, metavar="DOSSIER",
                   help="images de debogage du pipeline EasyOCR")
    p.add_argument("--echo", action="store_true",
                   help="recopier le journal dans la console")
    p.add_argument("--idle", type=float, default=None, help=argparse.SUPPRESS)
    a = p.parse_args(argv)

    log = ServiceLog(a.log_dir, echo=a.echo)
    log.write(f"[DEMARRAGE] service OCR {VERSION}, moteur {a.engine}, "
              f"port {a.port}, Python {sys.version.split()[0]}, pid {os.getpid()}")
    try:
        engine = (DemoEngine(log) if a.engine == "demo"
                  else EasyOcrEngine(log, a.debug_ocr))
    except Exception as e:
        log.write(f"[DEMARRAGE] moteur indisponible : {e!r}")
        return 1
    timing = Timing() if a.idle is None else Timing(idle_exit=a.idle)
    service = OcrService(engine, log, timing)
    if a.engine == "easyocr":
        service.zones.load_start(CLIENT_CONFIG, ZONE_MEMORY, engine.monitors())
    try:
        httpd = make_server(service, DEFAULT_HOST, a.port)
    except OSError as e:
        log.write(f"[DEMARRAGE] port {a.port} indisponible ({e}) : "
                  f"un service tourne deja ?")
        return 2
    service.start()
    log.write(f"[DEMARRAGE] pret sur http://{DEFAULT_HOST}:"
              f"{httpd.server_address[1]}")
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
CircusVOIP Server (PATCHE SECURITE)
====================================
Serveur de partage de positions pour CircusVOIP.
Un joueur héberge, les autres s'y connectent via IP locale.

Lancement :
  py -3.13 circusvoip_server.py

Dépendances :
  pip install websockets

PATCHES SECURITE appliques :
  [P1] compare_digest sur tokens (joueur + admin) - anti-timing-attack
  [P2] Cap MAX_CLIENTS sur le nombre de joueurs simultanes
  [P3] Lockout brute force par IP (5 echecs en 60s -> ban 10 min)
  [P4] Validation typee des positions (anti-crash UI sur payload malforme)
  [P5] Tokens masques dans les logs et hors de admin_welcome
"""

import asyncio
import json
import os
import secrets
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# Tkinter n'est pas necessaire en mode headless. Import conditionnel
# pour permettre le deploiement sur des VPS Linux sans tkinter installe.
if "--headless" not in sys.argv:
    # DPI awareness avant tkinter (ecrans haute resolution)
    try:
        import circusvoip_dpi
        circusvoip_dpi.enable_dpi_awareness()
    except Exception:
        pass
    import tkinter as tk
    from tkinter import font as tkfont
else:
    tk = None
    tkfont = None

import websockets

from circusvoip_server_config import get_token, set_password

# [SECURITE] Module commun (lockout, rate limiting, registre de tickets,
# helper TLS). Doit etre present dans le meme dossier que ce fichier.
# Note : l'anti-bruteforce IP est deja gere par _record_auth_failure /
# _auth_failures / _auth_banned plus bas (legacy mais fonctionnel), donc
# on n'utilise PAS AuthLockout ici - juste AuthRegistry (auth partagee
# avec le serveur audio) et RateLimiter (anti-flood messages).
from circusvoip_security import AuthRegistry, RateLimiter

# ─────────────────────────────────────────────
#  Config
# ─────────────────────────────────────────────

# [P1 - TLS] HOST reste en 0.0.0.0 pour un usage LAN classique.
# Si tu mets un reverse proxy (Caddy/nginx) devant pour le TLS, passe
# cette valeur a "127.0.0.1" pour que SEUL le proxy local puisse parler
# au serveur (voir le bloc TLS dans _server_main()).
HOST = "0.0.0.0"
# [PORTS CONFIGURABLES 26/07/2026] Les ports viennent desormais de
# circusvoip_server_config.json (memes valeurs par defaut qu'avant, donc
# rien ne change tant que l'admin n'y touche pas).
# PORT est le point de RENDEZ-VOUS : le seul que le client doit connaitre
# a l'avance, saisi sous la forme ip:port. AUDIO_PORT lui est annonce
# dans le message welcome, il n'a donc plus a le deviner.
try:
    from circusvoip_server_config import get_ports as _get_ports
    _PORTS = _get_ports()
except Exception:
    _PORTS = {"port_positions": 8888, "port_audio": 8889, "port_update": 8080}
PORT = _PORTS["port_positions"]
AUDIO_PORT = _PORTS["port_audio"]
CLIENT_TIMEOUT = 30.0
SERVER_TOKEN = get_token()  # charge ou cree le token joueur

# [DISCORD 30/07/2026] Comptes / annuaire. Le store est le proprietaire
# de l'identite : discord_id -> {pseudo, numero}. Il tolere l'absence de
# configuration Discord (le serveur demarre, seule la liaison repond
# "non configuree"), mais PAS un fichier de comptes corrompu -- effacer
# l'annuaire de tout le monde en silence serait pire que de refuser de
# demarrer.
# [QUEUE 03/08/2026] Messagerie differee + anti-spam. Import GARDE, comme
# les comptes : un deploiement ou le module manque doit continuer a tourner
# exactement comme avant (message perdu si la cible est hors ligne), pas
# refuser de demarrer. C'est ce qui permet de deployer les fichiers en deux
# temps sans coupure.
_QUEUE_ENABLED = False
_queue_store = None
_rate_limiter = None
try:
    from circusvoip_phone_queue import (
        QueueStore as _QueueStore,
        RateLimiter as _RateLimiter,
        KIND_MSG as _K_MSG, KIND_IMG as _K_IMG, KIND_MISSED as _K_MISSED,
        V_OK as _V_OK, V_REFUS as _V_REFUS, V_SILENCE as _V_SILENCE,
        V_KICK as _V_KICK, V_BLOCAGE as _V_BLOCAGE,
    )
    _queue_store = _QueueStore()
    _rate_limiter = _RateLimiter()
    _QUEUE_ENABLED = True
except Exception as _e_q:
    pass

# [TRAVAIL 10/08/2026] Tableau d'annonces entre joueurs.
#
# Import garde comme celui de phone_queue, et BRUYANT pour les memes
# raisons : une app Travail absente ne doit pas empecher la VOIP de
# tourner, mais son absence ne doit pas non plus etre silencieuse -- les
# joueurs verraient une app qui ne repond jamais, sans que rien ne le
# signale cote serveur.
# [URGENCE 15/08/2026] Meme dispositif que Travail : un drapeau, un
# bandeau bruyant si le module manque. Une app d'urgence qui ne repond
# pas doit se voir cote serveur -- sinon un joueur declenche un signal
# qui ne part nulle part, et personne ne sait pourquoi.
_URGENCE_ENABLED = False
_urgence_store = None

_TRAVAIL_ENABLED = False
_travail_store = None
try:
    import circusvoip_phone_travail as _TR
    from circusvoip_travail_store import MissionStore as _MissionStore, \
        destinataires as _travail_destinataires
    _travail_store = _MissionStore()
    _TRAVAIL_ENABLED = True
except Exception as _e_tr:
    import sys as _sys_tr
    for _st in (_sys_tr.stderr, _sys_tr.stdout):
        try:
            print("=" * 68, file=_st)
            print("[TRAVAIL] *** APP TRAVAIL DESACTIVEE ***", file=_st)
            print(f"[TRAVAIL] Module indisponible : {_e_tr!r}", file=_st)
            print("[TRAVAIL] Consequence : les joueurs voient l'app mais",
                  file=_st)
            print("[TRAVAIL] aucune mission ne circulera.", file=_st)
            print("=" * 68, file=_st, flush=True)
        except Exception:
            pass


# [ANNONCES 21/09/2026] Petites annonces publiques (recrutement,
# evenement, vente). Meme dispositif que Travail : import garde, et
# BRUYANT s'il manque -- une app qui ne repond jamais doit se voir cote
# serveur.
_ANNONCES_ENABLED = False
_annonces_store = None
try:
    import circusvoip_phone_annonces as _AN
    from circusvoip_annonces_store import AnnonceStore as _AnnonceStore
    _annonces_store = _AnnonceStore()
    _ANNONCES_ENABLED = True
except Exception as _e_an:
    import sys as _sys_an
    for _st in (_sys_an.stderr, _sys_an.stdout):
        try:
            print("=" * 68, file=_st)
            print("[ANNONCES] *** APP ANNONCES DESACTIVEE ***", file=_st)
            print(f"[ANNONCES] Module indisponible : {_e_an!r}", file=_st)
            print("[ANNONCES] Consequence : les joueurs voient l'app mais",
                  file=_st)
            print("[ANNONCES] aucune annonce ne circulera.", file=_st)
            print("=" * 68, file=_st, flush=True)
        except Exception:
            pass


try:
    import circusvoip_phone_urgence as _UR
    from circusvoip_urgence_store import UrgenceStore as _UrgenceStore
    _urgence_store = _UrgenceStore()
    _URGENCE_ENABLED = True
except Exception as _e_ur:
    import sys as _sys_ur
    for _st in (_sys_ur.stderr, _sys_ur.stdout):
        try:
            print("=" * 68, file=_st)
            print("[URGENCE] *** APP URGENCE DESACTIVEE ***", file=_st)
            print(f"[URGENCE] Module indisponible : {_e_ur!r}", file=_st)
            print("[URGENCE] Consequence : les joueurs voient l'app mais",
                  file=_st)
            print("[URGENCE] aucun signal ne partira.", file=_st)
            print("=" * 68, file=_st)
            _st.flush()
        except Exception:
            pass


_GROUPES_ENABLED = False
_groupes_store = None
try:
    import circusvoip_phone_groupes as _GR
    from circusvoip_groupes_store import GroupeStore as _GroupeStore
    _groupes_store = _GroupeStore()
    _GROUPES_ENABLED = True
except Exception as _e_gr:
    import sys as _sys_gr
    for _st in (_sys_gr.stderr, _sys_gr.stdout):
        try:
            print("=" * 68, file=_st)
            print("[GROUPES] *** GROUPES DESACTIVES ***", file=_st)
            print(f"[GROUPES] Module indisponible : {_e_gr!r}", file=_st)
            print("[GROUPES] Consequence : les joueurs peuvent ouvrir",
                  file=_st)
            print("[GROUPES] l'ecran mais aucun groupe ne sera cree, et",
                  file=_st)
            print("[GROUPES] les groupes existants seront INVISIBLES.",
                  file=_st)
            print("=" * 68, file=_st)
            _st.flush()
        except Exception:
            pass


# [ADMIN 07/09/2026] Preavis avant un redemarrage demande depuis
# l'interface admin. Assez pour que l'avis parvienne aux joueurs et
# que la reponse admin parte, assez court pour ne pas donner
# l'impression que la commande a ete ignoree.
_RESTART_DELAI_S = 3

_ACCOUNTS_ENABLED = False
_accounts_ctx = None


def _diffuser_annuaire_admins():
    """Repousse l'annuaire complet a tous les admins connectes.

    [ANNUAIRE 07/09/2026] Branchee sur AccountStore.on_change, donc
    appelee apres CHAQUE ecriture de l'annuaire : liaison Discord,
    renommage, attribution de numero, rotation de jeton, blocage,
    designation de chef, suppression. Avant, seule la suppression
    poussait -- et seulement vers l'admin qui l'avait demandee. Un joueur
    qui se liait pendant qu'un admin regardait l'annuaire n'apparaissait
    jamais.

    Definie AVANT la construction du store : celui-ci recoit le callback
    des son __init__, et _load() ne declenche pas _save(), mais une
    migration de schema le pourrait.

    Silencieuse et non bloquante : elle s'execute dans le thread qui a
    modifie l'annuaire, pas dans la boucle asyncio.
    _broadcast_admins_threadsafe est faite pour ca -- elle pose la
    coroutine sur la loop et rend la main. Sans admin connecte, elle ne
    fait rien.
    """
    try:
        if not _accounts_ctx or not admins:
            return
        _broadcast_admins_threadsafe(json.dumps({
            "type": "annuaire_list",
            "entries": _accounts_ctx.store.list_accounts(),
        }))
    except Exception:
        # Une diffusion ratee ne doit jamais faire echouer la sauvegarde
        # de l'annuaire qui l'a declenchee.
        pass

try:
    from circusvoip_accounts import AccountStore as _AccountStore
    from circusvoip_accounts_ws import (
        ACCOUNT_TYPES as _ACCOUNT_TYPES,
        AccountsContext as _AccountsContext,
        handle as _accounts_handle,
        authenticate_join as _accounts_auth_join,
    )
    try:
        from circusvoip_server_config import get_discord as _get_discord
        _DISCORD_CFG = _get_discord()
    except Exception:
        _DISCORD_CFG = {"client_id": "", "client_secret": ""}
    _accounts_ctx = _AccountsContext(
        _AccountStore(on_change=lambda: _diffuser_annuaire_admins()),
        _DISCORD_CFG.get("client_id", ""),
        _DISCORD_CFG.get("client_secret", ""),
        SERVER_TOKEN,
        log=lambda m: _log(m, BLUE),
        # Comptes de service (mannequin, tests de charge) : actives par
        # "allow_service_accounts": true dans circusvoip_server_config.json.
        # Absent = desactive, donc un serveur de jeu n'expose rien.
        allow_service=bool(_DISCORD_CFG.get("allow_service_accounts", False)),
        service_secret=str(_DISCORD_CFG.get("service_secret", "") or ""),
    )
    _ACCOUNTS_ENABLED = True
except Exception as _e_acc:
    # Modules absents (ancien deploiement) : le serveur tourne comme
    # avant, sans comptes. C'est ce qui permet de deployer les fichiers
    # en deux temps sans coupure.
    _ACCOUNT_TYPES = ()
    print(f"[COMPTES] desactives : {_e_acc}", flush=True)

# Exiger un compte pour se connecter (decision du 30/07 : liaison
# Discord obligatoire). Mis a False, le serveur accepte les clients sans
# compte comme avant -- indispensable tant que le mannequin et les tests
# de charge n'ont pas de compte de service.
REQUIRE_ACCOUNT = True

# [P2] Limite le nombre de joueurs simultanes (DoS guard).
MAX_CLIENTS = 64

# [P3] Parametres du lockout brute force sur l'authentification.
# Une IP qui rate l'auth AUTH_MAX_FAILURES fois dans AUTH_WINDOW_SEC
# secondes est bannie pendant AUTH_BAN_SEC secondes.
AUTH_MAX_FAILURES = 5
AUTH_WINDOW_SEC   = 60
AUTH_BAN_SEC      = 600

# Log debug serveur (meme dossier que le client)
_BASE_DIR       = Path(__file__).resolve().parent
_DEBUG_DIR      = _BASE_DIR / "circusvoip_debug"
DEBUG_LOG_FILE  = _DEBUG_DIR / "circusvoip_server_debug.log"

# === Log debug enrichi (ajout 25/05/2026) ===
# Pour debug crackling audio / stats serveur positions, on prefere un
# fichier par session dans /var/log/circusvoip-positions/positions_<TS>.log
# (cohabite avec /var/log/circusvoip-audio/). Si le dossier n'est pas
# accessible (pas root, droits manquants), on garde le comportement
# historique (DEBUG_LOG_FILE ecrase a chaque demarrage).
_POS_LOG_DIR = Path("/var/log/circusvoip-positions")

# === [LOGS JOUEURS 24/08/2026] Remontee des journaux de debogage ===
#
# Un joueur envoie son journal a la FERMETURE du client. Le but est de
# diagnostiquer ce qui ne se voit que chez lui : la proximite se calcule
# des DEUX cotes, et le journal de l'un ne dit rien du volume entendu par
# l'autre. Sans ca, tout diagnostic reste une hypothese.
#
# ⚠ Ces fichiers contiennent les POSITIONS EN JEU du joueur, les zones
# qu'il traverse et les pseudos qu'il croise. Ils sont personnels : dossier
# non servi par HTTP, et jamais publies.
_JOUEUR_LOG_DIR = Path("/home/circusvoip/logs_joueurs")

# Plafond par envoi, sur les octets COMPRESSES recus.
#
# Mesures reelles : 12 min de jeu = 200 Ko brut ; 3 h = 2200 Ko brut. Le
# gzip ramene a ~13 %, soit ~290 Ko pour 3 h.
#
# 800 Ko couvrent donc une session de plus de 8 h. Au-dela, ce n'est plus
# une session de jeu : c'est un client modifie ou un journal parti en
# boucle, et le refus est le bon comportement.
#
# ⚠ Ce plafond porte sur le COMPRESSE, pas sur le brut. La vraie borne
# est ailleurs : la trame WebSocket est limitee a 1 Mo par defaut, ce qui
# correspond a ~5,9 Mo bruts apres gzip et base64. C'est le CLIENT qui
# tronque avant d'envoyer (cf. _remonter_journal_debug) -- un plafond
# serveur seul aurait juste transforme un envoi trop gros en echec
# silencieux, exactement pour les sessions les plus longues.
_JOUEUR_LOG_MAX_OCTETS = 800 * 1024

# Envois bornes PAR CONNEXION. Sans ce garde-fou, un client boucle
# remplirait le disque du VPS -- et un disque plein arrete le serveur VOIP
# lui-meme, pas seulement la collecte.
#
# [22/09/2026] Etait « un seul par connexion ». Le client offre desormais
# un envoi MANUEL en cours de session, en plus de celui de la fermeture
# et du renvoi d'un journal en attente : trois envois legitimes sur une
# meme connexion. 4 au plus -- soit 3,2 Mo par connexion dans le pire
# cas, un client boucle ne va pas plus loin.
#
# Pas d'ecart minimal impose ICI : un envoi manuel suivi d'une fermeture
# dans la foulee serait refuse, et c'est justement le journal COMPLET
# qu'on perdrait -- sans que le client le sache, puisqu'il n'y a pas
# d'accuse de reception. La cadence des envois manuels est bornee cote
# client (60 s).
_JOUEUR_LOG_MAX_PAR_CONNEXION = 4
_JOUEUR_LOG_RECU: dict = {}     # ws -> nombre d'envois acceptes
_debug_log_actual_path = None  # chemin reellement utilise (rempli par _debug_log_init)
_debug_log_fp   = None
_last_pos_time: dict = {}  # dernier timestamp par joueur (pour dt)

# [P4 - auth partagee] Registre de tickets partage avec le serveur audio.
# A chaque joueur authentifie, le serveur positions emet un ticket court
# (TTL 120s) ecrit dans circusvoip_auth_tickets.json. Le serveur audio lit
# ce fichier pour verifier qu'un client est bien passe par ici d'abord.
_AUTH_REGISTRY_FILE = _BASE_DIR / "circusvoip_auth_tickets.json"
_auth_registry = AuthRegistry(_AUTH_REGISTRY_FILE, ttl_sec=120.0)

# [BUILD 81 14/11/2026] Bug #16 : "invalid_ticket" apres une coupure audio.
#
# Le ticket etait emis UNE fois, dans le welcome, pour 120 s, et jamais
# prolonge. Or le client relance sa connexion audio avec ce MEME ticket
# (toutes les 3 s) tant que sa connexion positions tient. Si l'audio
# tombait plus de 120 s apres le welcome, le serveur audio refusait le
# ticket, perime, et le client arretait definitivement son fil audio
# ("Reconnecte-toi au serveur principal") -- alors qu'il etait toujours
# connecte et authentifie ici. Chaque refus comptait en plus comme un
# echec d'authentification pour son IP.
#
# Correctif : tant que le joueur est connecte ici, son ticket est
# prolonge. Le client envoie un ping toutes les 10 s ; on reecrit le
# ticket au plus toutes les _TICKET_RENOUVELLEMENT_S secondes, ce qui
# laisse une marge de 90 s sur les 120 et limite les ecritures du
# fichier partage (une par joueur toutes les 30 s).
#
# Le ticket reste a duree courte : il meurt 120 s apres le dernier ping,
# et il est toujours revoque a la deconnexion.
_TICKET_RENOUVELLEMENT_S = 30.0


def _renouveler_ticket_audio(info: dict) -> bool:
    """Prolonge le ticket audio d'un joueur connecte. True si reecrit.

    On ne prolonge qu'un ticket ENCORE VALIDE dans le registre. C'est ce
    qui protege une reconnexion : issue() retire les anciens tickets du
    meme pseudo, donc si ce joueur s'est reconnecte entre-temps, le
    ticket de l'ancienne connexion n'y est plus. Le reecrire sans
    verifier retirerait a son tour le ticket NEUF, et c'est la nouvelle
    connexion qui se ferait refuser par le serveur audio.
    """
    try:
        ticket = info.get("audio_ticket")
        nom = info.get("name")
        if not ticket or not nom:
            return False
        maintenant = time.time()
        if (maintenant - info.get("ticket_renouvele_ts", 0.0)
                < _TICKET_RENOUVELLEMENT_S):
            return False
        info["ticket_renouvele_ts"] = maintenant
        if _auth_registry.verify(ticket) != nom:
            return False
        _auth_registry.issue(nom, ticket)
        return True
    except Exception:
        # Best-effort : un ping ne doit jamais faire tomber la connexion.
        return False

# [P5 - rate limiting] Quota de messages par client deja authentifie.
# 50 messages/s en regime permanent, 100 de reserve pour les rafales.
# Protege contre un membre malveillant qui flood pos/ping/etc.
_msg_rate = RateLimiter(rate=50.0, burst=100.0)

# [D5] Photos de profil : le serveur stocke un JPEG par pseudo + un index
# JSON {pseudo: {hash, ts}}. Distribution a la demande (request avec hash
# if-none-match pour epargner la bande passante). Limite stricte sur la
# taille du JPEG pour eviter qu'un client malveillant ne sature le disque
# ou la bande passante. Pas de broadcast au login : un client demande la
# photo d'un pair uniquement quand il a besoin de l'afficher (ouverture
# MP, sonnerie d'appel, ecran contacts).
_PROFILE_PHOTOS_DIR        = _BASE_DIR / "circusvoip_profile_photos"
_PROFILE_PHOTOS_INDEX_FILE = _BASE_DIR / "circusvoip_profiles.json"
# 200 Ko de bytes JPEG. Cote client on compresse en 200x200 q80, ce qui
# donne typiquement 15-30 Ko. 200 Ko laisse de la marge pour des photos
# riches en details. Le base64 transmis pese ~4/3 de cette taille.
_PROFILE_PHOTO_MAX_BYTES   = 200_000
# Cap defensif sur le pseudo (evite path traversal via clients malveillants
# avant validation par _is_safe_pseudo).
_PROFILE_PSEUDO_MAX_LEN    = 64

# Token admin (distinct du token joueur, pour qu'un joueur ne puisse pas
# devenir admin avec son seul mdp). Stocke dans un fichier separe.
_ADMIN_TOKEN_FILE = _BASE_DIR / "circusvoip_admin_token.json"


def _generate_admin_token() -> str:
    """Genere un token admin aleatoire (16 chars hex = 64 bits)."""
    return secrets.token_hex(16)


def _load_admin_token() -> str:
    """Charge le token admin depuis le fichier JSON. Si absent, en genere
    un nouveau et le sauvegarde. Retourne le token (string)."""
    try:
        if _ADMIN_TOKEN_FILE.exists():
            with open(_ADMIN_TOKEN_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            t = data.get("token")
            if isinstance(t, str) and t.strip():
                return t.strip()
    except Exception as e:
        print(f"[ADMIN TOKEN] Echec lecture {_ADMIN_TOKEN_FILE.name} : {e}")
    # Generer + sauvegarder
    new_token = _generate_admin_token()
    try:
        with open(_ADMIN_TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump({"token": new_token}, f, indent=2)
    except Exception as e:
        print(f"[ADMIN TOKEN] Echec sauvegarde : {e}")
    return new_token


def _save_admin_token(new_token: str) -> bool:
    """Sauvegarde un nouveau token admin (utilise par la commande set_admin_token).
    Met aussi a jour la variable globale ADMIN_TOKEN."""
    global ADMIN_TOKEN
    new_token = (new_token or "").strip()
    if not new_token:
        return False
    try:
        with open(_ADMIN_TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump({"token": new_token}, f, indent=2)
        ADMIN_TOKEN = new_token
        return True
    except Exception as e:
        print(f"[ADMIN TOKEN] Echec sauvegarde : {e}")
        return False


# Charger au demarrage (genere si inexistant)
ADMIN_TOKEN: str = _load_admin_token()


# ─────────────────────────────────────────────
#  [P5] Helper de masquage des tokens dans les logs
# ─────────────────────────────────────────────

def _masked(token: str) -> str:
    """Retourne les 4 premiers caracteres + '***' pour log.
    Le token complet reste visible dans l'UI et dans le fichier de config,
    mais on evite qu'il finisse dans journalctl ou dans le push admin."""
    if not token or len(token) < 4:
        return "***"
    return token[:4] + "***"


# ─────────────────────────────────────────────
#  [P3] Lockout brute force
# ─────────────────────────────────────────────

_auth_failures: dict = {}   # ip -> [timestamp1, timestamp2, ...]
_auth_banned:   dict = {}   # ip -> timestamp_unban


def _check_auth_ban(ip: str) -> bool:
    """Retourne True si l'IP est actuellement bannie."""
    until = _auth_banned.get(ip)
    if until is None:
        return False
    if time.time() >= until:
        _auth_banned.pop(ip, None)
        _auth_failures.pop(ip, None)
        return False
    return True


def _record_auth_failure(ip: str):
    """Enregistre un echec d'auth pour cette IP. Bannit si seuil atteint."""
    now = time.time()
    fails = _auth_failures.get(ip, [])
    # Ne garder que les echecs dans la fenetre glissante
    fails = [t for t in fails if now - t < AUTH_WINDOW_SEC]
    fails.append(now)
    _auth_failures[ip] = fails
    if len(fails) >= AUTH_MAX_FAILURES:
        _auth_banned[ip] = now + AUTH_BAN_SEC
        _log(f"BAN auth : {ip} pour {AUTH_BAN_SEC}s "
             f"({len(fails)} echecs en {AUTH_WINDOW_SEC}s)", RED)


def _record_auth_success(ip: str):
    """Reset les compteurs apres une auth reussie."""
    _auth_failures.pop(ip, None)


# ─────────────────────────────────────────────
#  [P4] Validation typee des positions
# ─────────────────────────────────────────────

def _validate_pos(pos) -> bool:
    """Valide qu'une position contient bien des nombres pour x, y, z.
    Rejette aussi NaN et Inf qui feraient crasher l'UI quand elle
    fait pos.get('x', 0) / 1000."""
    if not isinstance(pos, dict):
        return False
    for k in ("x", "y", "z"):
        v = pos.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return False
        # NaN != NaN, donc v != v detecte NaN
        if v != v or v in (float("inf"), float("-inf")):
            return False
    return True


def _debug_log_init():
    """Ouvre/reinitialise le fichier de log debug serveur.

    Modif 25/05/2026 : tente d'abord d'ouvrir un fichier par session dans
    /var/log/circusvoip-positions/positions_YYYYMMDD_HHMMSS.log (cohabite
    avec /var/log/circusvoip-audio/, permet de garder l'historique entre
    redemarrages). Si le dossier n'est pas accessible (pas root / droits
    manquants), fallback sur le DEBUG_LOG_FILE historique (ecrase a chaque
    demarrage)."""
    global _debug_log_fp, _debug_log_actual_path
    # 1) Tentative /var/log/circusvoip-positions/positions_<TS>.log
    try:
        _POS_LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        target_path = _POS_LOG_DIR / f"positions_{ts}.log"
        _debug_log_fp = open(target_path, "w", encoding="utf-8", buffering=1)
        _debug_log_fp.write(
            f"=== Session demarree : {datetime.now():%Y-%m-%d %H:%M:%S} ===\n"
        )
        _debug_log_actual_path = target_path
        print(f"[DEBUG LOG] Fichier : {target_path}", flush=True)
        return
    except Exception as e_varlog:
        # /var/log inaccessible (pas root, FS readonly, etc.) : on tombe sur
        # le chemin historique.
        print(f"[DEBUG LOG] /var/log indisponible ({type(e_varlog).__name__}: "
              f"{e_varlog}), fallback {DEBUG_LOG_FILE}", flush=True)

    # 2) Fallback historique (DEBUG_LOG_FILE unique, ecrase a chaque demarrage)
    try:
        _DEBUG_DIR.mkdir(exist_ok=True)
        _debug_log_fp = open(DEBUG_LOG_FILE, "w", encoding="utf-8", buffering=1)
        _debug_log_fp.write(
            f"=== Session demarree : {datetime.now():%Y-%m-%d %H:%M:%S} ===\n"
        )
        _debug_log_actual_path = DEBUG_LOG_FILE
    except Exception as e:
        print(f"[DEBUG LOG] Echec ouverture fichier : {e}")
        _debug_log_fp = None
        _debug_log_actual_path = None


def _debug_log(msg: str):
    """Ecrit une ligne dans le fichier de log debug serveur."""
    if _debug_log_fp is None:
        return
    try:
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        _debug_log_fp.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def _debug_log_pos(name: str, pos: dict, ts_capture: float = None):
    """Log d'une position recue avec le delta depuis la derniere pos de ce joueur.
    Si ts_capture est fourni, calcule aussi le dt_net (latence reseau client->serveur)."""
    if _debug_log_fp is None:
        return
    try:
        now = time.time()
        prev_t = _last_pos_time.get(name)
        _last_pos_time[name] = now
        x = pos.get("x", 0)
        y = pos.get("y", 0)
        z = pos.get("z", 0)
        zone = pos.get("zone", "?")
        # Latence reseau (si ts_capture fourni)
        net_str = ""
        if ts_capture:
            try:
                dt_net = int((now - float(ts_capture)) * 1000)
                net_str = f" dt_net={dt_net}ms"
            except Exception:
                pass
        if prev_t:
            dt_ms = int((now - prev_t) * 1000)
            _debug_log(f"[POS] {name} x={x} y={y} z={z} zone={zone} (dt={dt_ms}ms{net_str})")
        else:
            _debug_log(f"[POS] {name} x={x} y={y} z={z} zone={zone} (dt=first{net_str})")
    except Exception:
        pass


# ─────────────────────────────────────────────
#  Couleurs
# ─────────────────────────────────────────────

BG       = "#0d1117"
BG_PANEL = "#161b22"
BG_ROW   = "#21262d"
BORDER   = "#30363d"
TEXT     = "#c9d1d9"
MUTED    = "#6e7681"
GREEN    = "#3fb950"
ORANGE   = "#d29922"
BLUE     = "#58a6ff"
RED      = "#f85149"
PURPLE   = "#bc8cff"

# ─────────────────────────────────────────────
#  État global
# ─────────────────────────────────────────────

clients: dict = {}
# Liste des connexions admin authentifiees. dict {ws: {"connected_at": ts}}
# Les admins recoivent les push events (logs, joueurs join/leave/move, etc.)
# et peuvent envoyer des commandes (add_channel, assign_profile, etc.).
admins: dict = {}
_ui: "ServerUI | None" = None
_server_task = None
_server_running = False
# Mode anonyme : quand actif, demande aux clients de masquer dans leur UI
# la zone, les coordonnees X Y Z, et la distance des autres joueurs.
# Le serveur continue de broadcaster les positions normalement (la VOIP
# positionnelle continue de fonctionner) ; c'est juste l'affichage cote
# client qui est filtre. Pour du jeu de role.
_anonymous_mode: bool = False

# === Stats debug crackling (ajout 25/05/2026) ===
# Compteurs cumulatifs par nom de client. Lus toutes les 30s par
# _cleanup_loop pour produire [POS STATS DEBUG]. Niveau B : throttle 30s
# pour log "premier drop" / "premier dead broadcast" par client.
#
# Pourquoi le serveur positions est utile pour le debug audio :
# - Il route les volumes / autorisations HP (haut-parleur CircusPhone),
#   les channels radio, les profils. Un client qui floode peut etre
#   shoote ici (rate limiter pos), ce qui perturbe le calcul des
#   autorisations VOIP cote autres clients.
# - Les broadcasts pos vers clients morts permettent de detecter qu'un
#   joueur a une WS pos qui lache (peut-etre correle a sa WS audio).
_pos_rate_limit_drops_by_name: dict = {}   # {pseudo: count}
_pos_rate_limit_first_drop_logged: dict = {}  # {pseudo: monotonic_ts}
_pos_broadcast_dead_by_name: dict = {}     # {pseudo: count} - cumule sur les
                                            # 4 fonctions _broadcast_* (sauf admins)
_pos_broadcast_dead_first_logged: dict = {}  # {pseudo: monotonic_ts}

# ─────────────────────────────────────────────
#  CircusPhone - Feature 4 (D1 : table d'appels serveur)
# ─────────────────────────────────────────────
# Table des appels en cours. Cle = call_id (hex 8 chars genere a la
# demande d'appel). Valeur = dict :
#   {
#     "caller":      str,            # pseudo de l'appelant
#     "callee":      str,            # pseudo de l'appele
#     "state":       str,            # "ringing" | "active"
#     "created_at":  float,          # time.time() a la creation
#     "accepted_at": float | None,   # time.time() quand l'appel a ete decroche
#     "ring_task":   asyncio.Task | None,  # timer 45s (annule au decroche)
#   }
# Vit uniquement en RAM : un restart serveur purge tout (les clients
# encore en appel verront leur WS se couper -> appel coupe cote client).
# En parallele, chaque transition d'etat est journalisee dans
# phone_calls.log (un objet JSON par ligne) pour le debug post-mortem.
active_calls: dict = {}

# Duree maximale de sonnerie avant "appel non abouti" (spec : 45 s).
PHONE_RING_TIMEOUT_S = 45.0

# [MISSED 06/08/2026] Duree minimale d'une sonnerie pour qu'un appel
# abandonne laisse une trace.
#
# Jusqu'ici seule l'expiration des 45 s produisait un appel manque.
# L'appelant qui raccrochait avant -- le cas le plus frequent -- ne
# gardait rien dans son historique, et l'appele ne recevait aucun appel
# manque. Un appel de 40 s disparaissait aussi surement qu'une faute de
# frappe au clavier.
#
# 5 s : assez pour ecarter le numero compose de travers et corrige
# aussitot, assez bas pour couvrir un abandon normal. En dessous, on
# considere qu'il n'y a pas eu d'intention d'appeler.
PHONE_MISSED_MIN_S = 5.0

# Log debug dedie aux appels (separe du log serveur generique).
PHONE_LOG_FILE = _DEBUG_DIR / "phone_calls.log"
_phone_log_fp = None

# ─────────────────────────────────────────────
#  Canaux radio
# ─────────────────────────────────────────────
# Liste de canaux radio nommes (ex: ["General", "Pont", "Tourelles"]).
# Chaque joueur connecte choisit UN canal (stocke dans clients[ws]["channel"]).
# La radio (PTT) ne sera audible que par les joueurs sur le MEME canal.
# La voix de proximite n'est PAS affectee par les canaux.

_CHANNELS_FILE  = _BASE_DIR / "circusvoip_channels.json"
_DEFAULT_CHANNEL = "General"
_channels: list = []

# Liste de profils (factions/tags). Assignes par l'admin via assign_profile,
# le client ne peut PAS se les attribuer lui-meme. Independants des canaux.
_PROFILES_FILE = _BASE_DIR / "circusvoip_profiles.json"
_profiles: list = []


def _load_channels() -> list:
    """Charge la liste des canaux depuis le fichier JSON (liste de strings).
    Retourne au moins ['General'] si le fichier est absent/invalide."""
    try:
        if _CHANNELS_FILE.exists():
            with open(_CHANNELS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                cleaned = []
                seen = set()
                for item in data:
                    # Retro-compat : ancien format dict avec is_profile=true
                    # est ignore ici (les profils sont dans _profiles maintenant).
                    if isinstance(item, str):
                        n = item.strip()
                        if n and n not in seen:
                            cleaned.append(n)
                            seen.add(n)
                    elif isinstance(item, dict) and isinstance(item.get("name"), str):
                        if not item.get("is_profile", False):
                            n = item["name"].strip()
                            if n and n not in seen:
                                cleaned.append(n)
                                seen.add(n)
                if cleaned:
                    return cleaned
    except Exception as e:
        print(f"[CHANNELS] Echec chargement {_CHANNELS_FILE.name} : {e}")
    return [_DEFAULT_CHANNEL]


def _save_channels():
    """Persiste la liste des canaux dans le fichier JSON (liste de strings)."""
    try:
        with open(_CHANNELS_FILE, "w", encoding="utf-8") as f:
            json.dump(_channels, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[CHANNELS] Echec sauvegarde {_CHANNELS_FILE.name} : {e}")


# Cle des permissions supportees sur un profil. Pour ajouter une
# nouvelle permission, ajouter ici sa cle ET sa valeur par defaut.
# Toutes les permissions sont des booleens. False = pas autorise.
_PROFILE_PERM_DEFAULTS = {
    "soundboard_allowed": False,
    # Futurs : "phone_allowed": False, etc.
}


def _profile_default_dict(name: str) -> dict:
    """Cree un dict profil avec les permissions par defaut (toutes a False)."""
    d = {"name": name}
    d.update(_PROFILE_PERM_DEFAULTS)
    return d


def _profile_normalize(item) -> dict | None:
    """Convertit une entree de fichier en dict profil normalise. Accepte
    deux formats :
      - str "Nom" : ancien format, on cree un dict avec permissions
        par defaut (toutes a False).
      - dict {"name": "Nom", "soundboard_allowed": bool, ...} : format
        actuel, on garde et on complete les permissions manquantes
        avec leur defaut.
    Retourne None si l'entree est invalide (vide, mal formee)."""
    if isinstance(item, str):
        n = item.strip()
        if not n:
            return None
        return _profile_default_dict(n)
    if isinstance(item, dict):
        n = (item.get("name") or "").strip()
        if not n:
            return None
        d = {"name": n}
        # Pour chaque permission connue : prendre la valeur du fichier
        # si presente et valide, sinon le defaut.
        for perm_key, default in _PROFILE_PERM_DEFAULTS.items():
            v = item.get(perm_key, default)
            d[perm_key] = bool(v)
        return d
    return None


def _load_profiles() -> list:
    """Charge la liste des profils depuis circusvoip_profiles.json.
    Format actuel (v0.2 alpha 035) : liste de dicts avec permissions.
    Format ancien (pre-0.2) : liste de strings -> converti auto au boot.
    Retourne [] si absent (les profils sont optionnels).
    Migration : si l'ancien fichier circusvoip_channels.json contenait
    des entries avec is_profile=true, on les recupere aussi."""
    profiles = []
    seen = set()
    needs_resave = False
    try:
        if _PROFILES_FILE.exists():
            with open(_PROFILES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, str):
                        # Ancien format detecte : sera resauvegarde en
                        # format dict ci-dessous.
                        needs_resave = True
                    norm = _profile_normalize(item)
                    if norm is None:
                        continue
                    if norm["name"] in seen:
                        continue
                    profiles.append(norm)
                    seen.add(norm["name"])
    except Exception as e:
        print(f"[PROFILES] Echec chargement {_PROFILES_FILE.name} : {e}")
    # Migration depuis l'ancien format channels (is_profile=true)
    try:
        if _CHANNELS_FILE.exists():
            with open(_CHANNELS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                migrated = []
                for item in data:
                    if isinstance(item, dict) and item.get("is_profile", False):
                        n = (item.get("name") or "").strip()
                        if n and n not in seen:
                            profiles.append(_profile_default_dict(n))
                            seen.add(n)
                            migrated.append(n)
                            needs_resave = True
                if migrated:
                    print(f"[PROFILES] Migration auto depuis channels.json : {migrated}")
    except Exception:
        pass
    # Si on a converti l'ancien format string -> dict, on resauve
    # pour persister la migration (sinon on referait la conversion
    # a chaque boot).
    if needs_resave:
        try:
            with open(_PROFILES_FILE, "w", encoding="utf-8") as f:
                json.dump(profiles, f, ensure_ascii=False, indent=2)
            print(f"[PROFILES] Migration auto vers format dict effectuee dans {_PROFILES_FILE.name}")
        except Exception as e:
            print(f"[PROFILES] Migration auto KO (sauvegarde) : {e}")
    return profiles


def _save_profiles():
    """Persiste la liste des profils dans circusvoip_profiles.json
    (format dict avec permissions)."""
    try:
        with open(_PROFILES_FILE, "w", encoding="utf-8") as f:
            json.dump(_profiles, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[PROFILES] Echec sauvegarde {_PROFILES_FILE.name} : {e}")


def _profile_names() -> list:
    """Retourne la liste des noms de profils (pour les anciens callers
    qui s'attendent a une list[str]). _profiles est maintenant list[dict]."""
    return [p["name"] for p in _profiles if isinstance(p, dict) and p.get("name")]


def _profile_find(name: str) -> dict | None:
    """Retourne le dict profil pour le nom donne, ou None si non trouve."""
    if not name:
        return None
    for p in _profiles:
        if isinstance(p, dict) and p.get("name") == name:
            return p
    return None


def _profile_has_perm(name: str, perm_key: str) -> bool:
    """Verifie si un profil a une permission donnee. Retourne False
    si le profil n'existe pas, n'a pas la permission, ou si la permission
    n'est pas dans la liste connue."""
    p = _profile_find(name)
    if p is None:
        return False
    return bool(p.get(perm_key, False))


def _build_my_profile_msg(profile_name) -> dict:
    """Construit le payload du message my_profile envoye a un client.
    Inclut :
      - profile : nom du profil (ou None si pas assigne).
      - une cle par permission (ex: soundboard_allowed=bool).
    Si profile_name est None, toutes les permissions sont False
    (= pas de profil = aucune permission, cf. spec Q1)."""
    msg = {"type": "my_profile", "profile": profile_name}
    for perm_key in _PROFILE_PERM_DEFAULTS.keys():
        if profile_name is None:
            msg[perm_key] = False
        else:
            msg[perm_key] = _profile_has_perm(profile_name, perm_key)
    return msg


# Initialisation : charger au demarrage du module
_channels = _load_channels()
_profiles = _load_profiles()
if _profiles and not _PROFILES_FILE.exists():
    _save_profiles()


def _now():
    return datetime.now().strftime("%H:%M:%S.") + f"{int(time.time() * 1000) % 1000:03d}"


def _log(msg: str, color: str = TEXT):
    ts = _now()
    print(f"[{ts}] {msg}")
    if _ui:
        _ui.add_log(f"[{ts}] {msg}", color)
    # Aussi dans le fichier debug
    _debug_log(msg)
    # Push aux admins connectes (via WS)
    _broadcast_admins_threadsafe(json.dumps({
        "type": "log",
        "msg": msg,
        "color": color,
        "ts": ts,
    }))


# ─────────────────────────────────────────────
#  [OBS1] Instrumentation debit (25/07/2026)
# ─────────────────────────────────────────────
# Meme demarche que cote serveur audio : on veut le sortant REEL, pas
# seulement l'entrant. Le flux positions est en N^2 lui aussi (chaque
# position recue est rediffusee a tous les autres), et il devient le
# premier poste de bande passante des que l'audio est compresse.
# Ces compteurs servent de mesure de reference AVANT la diffusion par
# zone (todo 8) : le fanout doit ensuite chuter de ~N-1 vers ~2-3.

class _PosStats:
    bytes_in     = 0     # octets recus des joueurs (tous types de messages)
    msgs_in      = 0
    bytes_in_pos = 0     # dont messages "pos" seuls
    msgs_in_pos  = 0
    bytes_out    = 0     # octets emis, comptes PAR DESTINATAIRE
    msgs_out     = 0
    bytes_out_by_name: dict = {}   # {pseudo: octets emis vers lui}

_pstats = _PosStats()


def _count_out(ws, size: int):
    """Comptabilise un envoi reussi vers un joueur. Appele par les
    fonctions _broadcast_* ; les envois echoues ne sont pas comptes."""
    _pstats.bytes_out += size
    _pstats.msgs_out  += 1
    info = clients.get(ws)
    if info:
        n = info.get("name")
        if n:
            _pstats.bytes_out_by_name[n] = (
                _pstats.bytes_out_by_name.get(n, 0) + size
            )


_AUDIO_STATS_FILE = Path(__file__).resolve().parent / "circusvoip_audio_stats.json"


def _read_audio_stats() -> dict:
    """Relit le fichier de stats ecrit par le serveur audio (process
    separe, port 8889). Retourne {} si absent, illisible ou perime :
    la console admin affichera alors "audio: n/a" plutot que des
    chiffres faux."""
    try:
        raw = json.loads(_AUDIO_STATS_FILE.read_text(encoding="utf-8"))
        if time.time() - float(raw.get("ts", 0)) > 30.0:
            return {}
        return raw
    except Exception:
        return {}


async def _report_pos_stats():
    """[OBS1] Boucle de mesure du flux positions. Pousse un message
    "stats" aux admins toutes les 5s et logge une ligne toutes les 30s
    pour pouvoir tracer une courbe de charge apres un test groupe."""
    tick = 0
    acc_out, acc_elapsed = {}, 0.0
    acc_bin = acc_bout = 0
    # [OBS1] Accumules sur la meme fenetre 30s que acc_bin/acc_bout,
    # sinon le fanout de la ligne 30s serait celui du dernier tick 5s.
    acc_min = acc_mout = 0
    # [OBS1] Echantillons audio relus toutes les 5s via le pont fichier.
    # On les moyenne sur 30s : le fichier ne contient que le dernier
    # tick de 5s, l'additionner tel quel a un total positions sur 30s
    # donnerait une ligne incoherente.
    aud_in_s, aud_out_s = [], []
    last_ts = time.monotonic()
    while True:
        await asyncio.sleep(5)
        now_ts       = time.monotonic()
        elapsed      = max(0.001, now_ts - last_ts)
        last_ts      = now_ts
        acc_elapsed += elapsed

        kbps_in  = _pstats.bytes_in  * 8 / 1000.0 / elapsed
        kbps_out = _pstats.bytes_out * 8 / 1000.0 / elapsed
        fanout   = (_pstats.msgs_out / _pstats.msgs_in) if _pstats.msgs_in else 0.0
        audio    = _read_audio_stats()

        try:
            await _broadcast_admins(json.dumps({
                "type": "stats",
                "pos": {
                    "clients":  len(clients),
                    "kbps_in":  round(kbps_in, 1),
                    "kbps_out": round(kbps_out, 1),
                    "msgs_in":  round(_pstats.msgs_in / elapsed, 1),
                    "msgs_out": round(_pstats.msgs_out / elapsed, 1),
                    "fanout":   round(fanout, 2),
                },
                "audio": audio,
            }))
        except Exception:
            pass

        acc_bin  += _pstats.bytes_in
        acc_bout += _pstats.bytes_out
        acc_min  += _pstats.msgs_in
        acc_mout += _pstats.msgs_out
        if audio:
            aud_in_s.append(float(audio.get("kbps_in", 0.0)))
            aud_out_s.append(float(audio.get("kbps_out", 0.0)))
        for n, v in _pstats.bytes_out_by_name.items():
            acc_out[n] = acc_out.get(n, 0) + v

        _pstats.bytes_in  = _pstats.msgs_in  = 0
        _pstats.bytes_out = _pstats.msgs_out = 0
        _pstats.bytes_in_pos = _pstats.msgs_in_pos = 0
        _pstats.bytes_out_by_name.clear()

        tick += 1
        if tick >= 6:
            tick = 0
            w = max(0.001, acc_elapsed)
            w_fanout = (acc_mout / acc_min) if acc_min else 0.0
            _log(f"[OBS1 DEBIT] 30s positions | joueurs={len(clients)} | "
                 f"IN {acc_bin * 8 / 1000.0 / w:.1f} kbit/s | "
                 f"OUT {acc_bout * 8 / 1000.0 / w:.1f} kbit/s | "
                 f"fanout x{w_fanout:.1f}", MUTED)
            if acc_out:
                # Tronque au top 5 (cf. meme logique cote serveur audio).
                ranked = sorted(acc_out.items(), key=lambda kv: -kv[1])
                top    = ranked[:5]
                detail = " ".join(f"{n}={v * 8 / 1000.0 / w:.0f}" for n, v in top)
                rest   = ranked[5:]
                if rest:
                    r_tot = sum(v for _, v in rest) * 8 / 1000.0 / w
                    detail += f" | +{len(rest)} autres = {r_tot:.0f}"
                _log(f"[OBS1 DEBIT] OUT/joueur kbit/s (top5/"
                     f"{len(ranked)}) : {detail}", MUTED)
            # [OBS1] Ligne de synthese : c'est le seul endroit ou les
            # deux flux sont additionnes. La console admin l'affiche en
            # direct, mais rien ne l'ecrivait sur disque -- or c'est ce
            # total qui se compare au debit du VPS et qui sert de
            # reference avant/apres Opus.
            def _fmt(kbps):
                return (f"{kbps / 1000.0:.2f} Mbit/s" if kbps >= 10000
                        else f"{kbps:.1f} kbit/s")

            p_in  = acc_bin  * 8 / 1000.0 / w
            p_out = acc_bout * 8 / 1000.0 / w
            if aud_in_s:
                a_in  = sum(aud_in_s)  / len(aud_in_s)
                a_out = sum(aud_out_s) / len(aud_out_s)
                _log(f"[OBS1 TOTAL] 30s | joueurs={len(clients)} | "
                     f"IN {_fmt(p_in + a_in)} | OUT {_fmt(p_out + a_out)} | "
                     f"(pos {_fmt(p_out)} + audio {_fmt(a_out)} en sortie)",
                     ORANGE)
            else:
                _log(f"[OBS1 TOTAL] 30s | joueurs={len(clients)} | "
                     f"IN {_fmt(p_in)} | OUT {_fmt(p_out)} | "
                     f"audio indisponible (positions seules)", ORANGE)

            acc_out, acc_elapsed = {}, 0.0
            acc_bin = acc_bout = 0
            acc_min = acc_mout = 0
            aud_in_s, aud_out_s = [], []


# ─────────────────────────────────────────────
#  WebSocket
# ─────────────────────────────────────────────

async def _broadcast(sender_ws, message: str):
    """Envoie un message a tous les joueurs sauf l'emetteur, et a tous
    les admins (les admins recoivent toujours, ils ne sont pas dans clients)."""
    dead = []
    size = len(message.encode("utf-8"))   # [OBS1] octets reels sur le fil
    for ws in list(clients.keys()):
        if ws is sender_ws:
            continue
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
            continue
        _count_out(ws, size)
    for ws in dead:
        _track_dead_broadcast(ws, "_broadcast")
        clients.pop(ws, None)
    # Broadcast aussi aux admins (push event)
    await _broadcast_admins(message)


async def _broadcast_all(message: str):
    """Envoie un message a tous les joueurs ET tous les admins."""
    dead = []
    size = len(message.encode("utf-8"))   # [OBS1]
    for ws in list(clients.keys()):
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
            continue
        _count_out(ws, size)
    for ws in dead:
        _track_dead_broadcast(ws, "_broadcast_all")
        clients.pop(ws, None)
    await _broadcast_admins(message)


async def _broadcast_clients_only(message: str):
    """Envoie un message a tous les joueurs (pas aux admins).
    Utile quand on veut envoyer un format different aux admins (qui
    peuvent recevoir plus d'infos), comme pour profiles_list ou les
    permissions de profils."""
    dead = []
    size = len(message.encode("utf-8"))   # [OBS1]
    for ws in list(clients.keys()):
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
            continue
        _count_out(ws, size)
    for ws in dead:
        _track_dead_broadcast(ws, "_broadcast_clients_only")
        clients.pop(ws, None)


async def _broadcast_channel(channel, message: str):
    """Envoie un message a tous les joueurs du canal donne (et seulement
    eux). L'emetteur recoit aussi : utile pour le soundboard ou
    l'emetteur veut s'entendre. Les admins recoivent aussi via
    _broadcast_admins (push event).

    channel = None ou un id de canal. Si None, on broadcast aux joueurs
    qui n'ont pas de canal (rare cas)."""
    dead = []
    size = len(message.encode("utf-8"))   # [OBS1]
    for ws, info in list(clients.items()):
        if info.get("channel") != channel:
            continue
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
            continue
        _count_out(ws, size)
    for ws in dead:
        _track_dead_broadcast(ws, "_broadcast_channel")
        clients.pop(ws, None)
    await _broadcast_admins(message)


def _track_dead_broadcast(ws, fn_name: str):
    """Helper : incremente le compteur de morts en broadcast pour le
    client donne et logge "premier dead" avec throttle 30s. Appele
    par les 4 fonctions _broadcast_* (pas _broadcast_admins, moins
    critique pour le bug audio). Ajout 25/05/2026.

    Note : ws peut etre une socket pas (ou plus) dans clients{}, dans
    quel cas on enregistre sous "<unknown>". C'est rare (race condition
    cleanup vs broadcast) mais possible."""
    try:
        info = clients.get(ws, {}) or {}
        name = info.get("name") or "<unknown>"
        _pos_broadcast_dead_by_name[name] = (
            _pos_broadcast_dead_by_name.get(name, 0) + 1
        )
        now_log = time.monotonic()
        last_logged = _pos_broadcast_dead_first_logged.get(name, 0.0)
        if (now_log - last_logged) >= 30.0:
            _debug_log(
                f"[BROADCAST DEAD] client {name!r} deconnecte pendant "
                f"un broadcast (fonction: {fn_name}, total: "
                f"{_pos_broadcast_dead_by_name[name]})"
            )
            _pos_broadcast_dead_first_logged[name] = now_log
    except Exception:
        # Robustesse : si pour une raison X le log echoue, on ne casse
        # pas la chaine de cleanup. Le clients.pop() qui suit DOIT marcher.
        pass


# [BUILD 81 21/11/2026] Biometrie partagee au canal radio.
#
# Un client qui a coche "Partager ma biometrie" envoie {"type": "bio",
# "vie", "bpm"} (au plus deux fois par seconde) lu dans la
# telemetrie locale de Star Citizen. Le serveur le relaie aux SEULS
# joueurs du meme canal radio, sans l'emetteur.
#
# Ce n'est PAS _broadcast_channel : celui-ci recopie aussi chaque message
# aux consoles d'administration. Des donnees de sante n'ont rien a y faire.
# Rien n'est stocke ni journalise ici. Un joueur sans canal ne partage
# avec personne. {"stop": true} demande aux autres d'effacer la ligne
# (partage decoche).
def _bio_borne(v, mini, maxi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return None
    return round(float(max(mini, min(maxi, v))), 1)


async def _relayer_bio(sender_ws, data: dict):
    info = clients.get(sender_ws)
    if not info:
        return
    canal = info.get("channel")
    if not canal:
        return
    nom = info.get("name")
    if data.get("stop"):
        payload = {"type": "bio", "name": nom, "stop": True}
    else:
        vie = _bio_borne(data.get("vie"), 0.0, 100.0)
        bpm = _bio_borne(data.get("bpm"), 0.0, 300.0)
        if vie is None and bpm is None:
            return
        payload = {"type": "bio", "name": nom, "vie": vie, "bpm": bpm}
    message = json.dumps(payload)
    size = len(message.encode("utf-8"))
    dead = []
    for ws, autre in list(clients.items()):
        if ws is sender_ws or autre.get("channel") != canal:
            continue
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
            continue
        _count_out(ws, size)
    for ws in dead:
        _track_dead_broadcast(ws, "_relayer_bio")
        clients.pop(ws, None)


async def _broadcast_admins(message: str):
    """Envoie un message a tous les admins authentifies."""
    dead = []
    for ws in list(admins.keys()):
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
    for ws in dead:
        admins.pop(ws, None)


def _broadcast_admins_threadsafe(message: str):
    """Version thread-safe pour appeler _broadcast_admins depuis un thread
    qui n'est pas la loop asyncio (UI Tkinter, fonctions admin synchrones)."""
    if _loop and _server_running:
        try:
            asyncio.run_coroutine_threadsafe(_broadcast_admins(message), _loop)
        except Exception:
            pass


async def _cleanup_loop():
    # === Stats debug crackling (25/05/2026) ===
    # Compteur de ticks 5s pour produire un log [POS STATS DEBUG] toutes
    # les 30s (6 ticks). Snapshots pour calculer les deltas.
    _stats_tick = 0
    _prev_rl_drops: dict = {}
    _prev_bc_dead:  dict = {}
    while True:
        await asyncio.sleep(5)
        now = time.time()
        dead = [ws for ws, info in list(clients.items())
                if now - info.get("last_seen", 0) > CLIENT_TIMEOUT]
        for ws in dead:
            info = clients.pop(ws, {})
            # [LOGS JOUEURS 24/08/2026] Sans ce retrait, l'ensemble
            # grossirait d'une entree par connexion pour toute la duree de
            # vie du serveur -- une fuite lente, invisible, qui ne se
            # verrait qu'apres des semaines de fonctionnement.
            _JOUEUR_LOG_RECU.pop(ws, None)
            name = info.get("name", "?")
            _log(f"Timeout : {name}", ORANGE)
            if _ui:
                _ui.remove_player(name)
            # CircusPhone : un joueur qui timeout en plein appel doit
            # voir ses appels coupes proprement (sinon appel zombie).
            # Le cleanup_loop fait clients.pop() directement sans passer
            # par le finally du handler, d'ou cet appel explicite.
            await _phone_drop_calls_for(name, reason="peer_timeout")
            # Multijoueur : comme pour une deconnexion propre, retirer le
            # joueur de ses lobbies (sinon il reste FANTOME : compteur faux,
            # lobby non dissous s'il etait hote, membres non prevenus, partie
            # figee sur son tour). Le cleanup_loop ne passant pas par le
            # 'finally' du handler, l'appel doit etre explicite ici aussi.
            if _mp_server is not None:
                try:
                    await _mp_emit(_mp_server.on_disconnect(name))
                except Exception:
                    pass
            await _broadcast_all(json.dumps({"type": "leave", "name": name}))

        # Stats agregees toutes les 30s (= 6 ticks de 5s). Affichees dans
        # le fichier debug serveur (pas dans le log UI qui serait trop
        # spamme pour rien). Niveau A : si tout est OK, ligne "RAS" pour
        # confirmer que le mecanisme tourne. Si anomalies, deltas affiches.
        _stats_tick += 1
        if _stats_tick >= 6:
            _stats_tick = 0
            try:
                # Calcul des deltas rate limit drops
                rl_delta = {}
                for name, total in _pos_rate_limit_drops_by_name.items():
                    delta = total - _prev_rl_drops.get(name, 0)
                    if delta > 0:
                        rl_delta[name] = delta
                    _prev_rl_drops[name] = total
                # Calcul des deltas broadcast dead
                bc_delta = {}
                for name, total in _pos_broadcast_dead_by_name.items():
                    delta = total - _prev_bc_dead.get(name, 0)
                    if delta > 0:
                        bc_delta[name] = delta
                    _prev_bc_dead[name] = total

                n_clients = len(clients)
                client_names = ",".join(
                    sorted(info.get("name", "?")
                           for info in clients.values())
                ) or "(aucun)"
                if rl_delta or bc_delta:
                    parts = []
                    if rl_delta:
                        parts.append("rate_drops=" + ",".join(
                            f"{n}:{c}" for n, c in sorted(rl_delta.items())
                        ))
                    if bc_delta:
                        parts.append("broadcast_dead=" + ",".join(
                            f"{n}:{c}" for n, c in sorted(bc_delta.items())
                        ))
                    _debug_log(
                        f"[POS STATS DEBUG] clients={n_clients} "
                        f"({client_names}) | " + " | ".join(parts)
                    )
                else:
                    _debug_log(
                        f"[POS STATS DEBUG] clients={n_clients} "
                        f"({client_names}) | rate_drops=0 | "
                        f"broadcast_dead=0 | RAS"
                    )
            except Exception as e:
                # Robustesse : le log stats ne doit jamais casser la
                # boucle cleanup (qui detecte les timeouts joueurs).
                try:
                    _debug_log(
                        f"[POS STATS DEBUG] erreur snapshot : "
                        f"{type(e).__name__}: {e}"
                    )
                except Exception:
                    pass


# ─────────────────────────────────────────────
#  CircusPhone - helpers (Feature 4, D1)
# ─────────────────────────────────────────────

def _phone_log_init():
    """Ouvre (append) le fichier de log dedie aux appels CircusPhone.
    Best-effort : si l'ouverture echoue, _phone_log_event devient un
    no-op silencieux, le serveur continue de tourner normalement."""
    global _phone_log_fp
    try:
        _DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        _phone_log_fp = open(PHONE_LOG_FILE, "a", encoding="utf-8")
        _phone_log_event("log_init", call_id=None,
                         note="phone_calls.log ouvert")
    except Exception as e:
        _phone_log_fp = None
        print(f"[PHONE] Echec ouverture {PHONE_LOG_FILE.name} : {e}")


def _phone_log_event(event: str, call_id, **fields):
    """Journalise un evenement d'appel : un objet JSON par ligne.
    event   : nom de l'evenement (request, ringing, accept, decline,
              hangup, missed, busy, ended, drop_disconnect, ...).
    call_id : id de l'appel concerne (ou None pour les events globaux).
    fields  : champs additionnels (caller, callee, reason, ...).
    Best-effort : jamais d'exception remontee a l'appelant."""
    if _phone_log_fp is None:
        return
    try:
        rec = {
            "ts": datetime.now().isoformat(timespec="milliseconds"),
            "event": event,
            "call_id": call_id,
        }
        rec.update(fields)
        _phone_log_fp.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _phone_log_fp.flush()
    except Exception:
        # On n'interrompt jamais la logique d'appel pour un souci de log.
        pass


# ─────────────────────────────────────────────
#  [D5] Photos de profil : stockage + index
# ─────────────────────────────────────────────
#
# Modele :
#   - Un fichier <pseudo>.jpg par photo dans _PROFILE_PHOTOS_DIR.
#   - Un index JSON {pseudo: {"hash": "...", "ts": float}} dans
#     _PROFILE_PHOTOS_INDEX_FILE. Le hash est un SHA-256 hex calcule
#     cote client sur le JPEG (bytes finals apres compression), retransmis
#     dans l'upload et utilise par tous les clients pour le if-none-match.
#   - Pas de notification automatique : les pairs decouvrent la nouvelle
#     photo au prochain request (a l'affichage). C'est volontaire :
#     evite le broadcast au login et le tempete de trafic.

_profile_photos_index: dict = {}     # {pseudo: {"hash": str, "ts": float}}


def _is_safe_pseudo_for_file(name) -> bool:
    """Filtre defensif sur les pseudos avant tout acces disque a base de
    leur nom (path traversal, caracteres reserves Windows, longueur)."""
    if not isinstance(name, str) or not name:
        return False
    if len(name) > _PROFILE_PSEUDO_MAX_LEN:
        return False
    # Pas de separateur, pas de '..', pas de NUL ni autres caracteres bizarres
    bad = set('\\/:*?"<>|\x00')
    for ch in name:
        if ch in bad or ord(ch) < 32:
            return False
    if name in (".", "..") or name.startswith("."):
        return False
    return True


def _profile_photos_load_index():
    """Charge l'index des photos de profil depuis le disque. Recree le
    dossier de stockage si absent. Best-effort : un index manquant ou
    corrompu repart d'un dict vide."""
    global _profile_photos_index
    try:
        _PROFILE_PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"[PROFILE] Echec mkdir {_PROFILE_PHOTOS_DIR} : {e}")
    if not _PROFILE_PHOTOS_INDEX_FILE.exists():
        _profile_photos_index = {}
        return
    try:
        with open(_PROFILE_PHOTOS_INDEX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            # Nettoyage defensif : on vire les entrees malformees.
            cleaned = {}
            for pseudo, entry in data.items():
                if (isinstance(pseudo, str)
                        and isinstance(entry, dict)
                        and isinstance(entry.get("hash"), str)):
                    cleaned[pseudo] = {
                        "hash": entry["hash"],
                        "ts": float(entry.get("ts") or 0.0),
                    }
            _profile_photos_index = cleaned
        else:
            _profile_photos_index = {}
    except Exception as e:
        print(f"[PROFILE] Index corrompu, reset : {e}")
        _profile_photos_index = {}


def _profile_photos_save_index():
    """Sauvegarde l'index sur disque. Best-effort, jamais bloquant."""
    try:
        with open(_PROFILE_PHOTOS_INDEX_FILE, "w", encoding="utf-8") as f:
            json.dump(_profile_photos_index, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[PROFILE] Echec sauvegarde index : {e}")


def _profile_photo_path(pseudo: str):
    """Chemin disque du JPEG pour ce pseudo (ne valide PAS le pseudo : a
    appeler uniquement apres _is_safe_pseudo_for_file)."""
    return _PROFILE_PHOTOS_DIR / f"{pseudo}.jpg"


def _find_ws_by_name(name: str):
    """Retourne le ws du joueur portant ce pseudo, ou None s'il n'est pas
    connecte. Les pseudos sont uniques cote serveur (un joueur = un ws)."""
    if not name:
        return None
    for ws, info in clients.items():
        if info.get("name") == name:
            return ws
    return None


def _find_active_call_for(name: str):
    """Cherche un appel en cours (ringing OU active) impliquant ce joueur,
    qu'il soit caller ou callee. Retourne (call_id, call_dict) ou None.
    Sert a la regle 'occupe' : un joueur deja dans un appel ne peut pas
    en recevoir/passer un autre."""
    for call_id, call in active_calls.items():
        if call["caller"] == name or call["callee"] == name:
            return call_id, call
    return None


async def _send_to_name(name: str, payload: dict) -> bool:
    """Envoie un message JSON cible a un joueur designe par son pseudo.
    Retourne True si l'envoi a reussi, False si le joueur est introuvable
    ou si l'envoi a echoue (socket morte)."""
    ws = _find_ws_by_name(name)
    if ws is None:
        return False
    try:
        await ws.send(json.dumps(payload))
        return True
    except Exception:
        return False


# ======================================================================
#  Multijoueur (lobbies) : delegue a circusvoip_mp_server (logique pure).
#  Le serveur fournit position/joueurs ; les handlers renvoient une liste
#  de (dest_name, message) que _mp_emit envoie via _send_to_name.
# ======================================================================
try:
    import circusvoip_mp_server as _mpmod
    _mp_server = _mpmod.MpServer(
        pos_of=lambda n: (clients.get(_find_ws_by_name(n)) or {}).get("pos"),
        online_names=lambda: [i["name"] for i in clients.values()
                              if i.get("name")],
    )
except Exception as _e:   # module absent ou erreur d'init -> MP desactive
    _mpmod = None
    _mp_server = None


_MP_TYPES = ("mp_create", "mp_list", "mp_join", "mp_ready",
             "mp_start", "mp_leave", "mp_game")

# ---------------------------------------------------------------------------
# Meilleurs scores PARTAGES (classement serveur, tous joueurs confondus).
#   hs_submit {game, score}  -> enregistre si c'est le meilleur perso du joueur
#   hs_get    {game}         -> {type:"hs_list", game, scores:[{name,score,date}]}
# Stockage : circusvoip_highscores.json (top _HS_MAX par jeu, une entree par
# joueur = son meilleur score).
# ---------------------------------------------------------------------------
_HS_FILE = _BASE_DIR / "circusvoip_highscores.json"
_HS_MAX = 20
_HS_TYPES = ("hs_submit", "hs_get")
_highscores = None      # {game: [{"name","score","date"}]}, charge au 1er acces


def _hs_load():
    global _highscores
    if _highscores is not None:
        return _highscores
    _highscores = {}
    try:
        if _HS_FILE.exists():
            with open(_HS_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for g, lst in raw.items():
                    if isinstance(lst, list):
                        _highscores[str(g)] = [
                            {"name": str(e.get("name", "?")),
                             "score": int(e.get("score", 0)),
                             "date": str(e.get("date", ""))}
                            for e in lst if isinstance(e, dict)]
    except Exception as e:
        print(f"[HS] chargement KO : {e}")
    return _highscores


def _hs_save():
    try:
        with open(_HS_FILE, "w", encoding="utf-8") as f:
            json.dump(_hs_load(), f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[HS] sauvegarde KO : {e}")


def _hs_handle(name: str, t: str, data: dict):
    """Aiguille un message hs_*. Retourne [(dest, msg)] comme les handlers MP."""
    hs = _hs_load()
    game = str(data.get("game") or "")
    if not game:
        return []
    if t == "hs_submit":
        try:
            score = int(data.get("score", 0))
        except Exception:
            return []
        if score <= 0:
            return []
        lst = hs.setdefault(game, [])
        mine = next((e for e in lst if e["name"] == name), None)
        changed = False
        if mine is None:
            lst.append({"name": name, "score": score,
                        "date": time.strftime("%d/%m/%y")})
            changed = True
        elif score > mine["score"]:
            mine["score"] = score
            mine["date"] = time.strftime("%d/%m/%y")
            changed = True
        if changed:
            lst.sort(key=lambda e: e["score"], reverse=True)
            hs[game] = lst[:_HS_MAX]
            _hs_save()
        # Toujours renvoyer le classement a jour a l'emetteur (feedback).
        return [(name, {"type": "hs_list", "game": game,
                        "scores": hs.get(game, [])})]
    if t == "hs_get":
        return [(name, {"type": "hs_list", "game": game,
                        "scores": hs.get(game, [])})]
    return []


def _mp_handle(name: str, t: str, data: dict):
    """Aiguille un message mp_* vers MpServer. Retourne [(dest, msg)]."""
    if _mp_server is None:
        return []
    if t == "mp_create":
        return _mp_server.on_create(name, data.get("game"),
                                    data.get("scope"), data.get("params"))
    if t == "mp_list":
        return _mp_server.on_list(name, data.get("game"), data.get("scope"))
    if t == "mp_join":
        return _mp_server.on_join(name, data.get("lobby_id"))
    if t == "mp_ready":
        return _mp_server.on_ready(name, data.get("lobby_id"),
                                   data.get("ready"))
    if t == "mp_start":
        return _mp_server.on_start(name, data.get("lobby_id"))
    if t == "mp_leave":
        return _mp_server.on_leave(name, data.get("lobby_id"))
    if t == "mp_game":
        return _mp_server.on_game(name, data.get("lobby_id"),
                                  data.get("payload"))
    return []


async def _mp_emit(out):
    """Envoie chaque (dest_name, payload) renvoye par un handler MP."""
    for dest, payload in (out or []):
        try:
            await _send_to_name(dest, payload)
        except Exception:
            pass


def _phone_clear_call(call_id: str):
    """Retire un appel de la table et annule son timer de sonnerie s'il
    est encore actif. Idempotent : appeler 2x ne pose pas de probleme.

    D4b : notifie aussi tous les voisins HP courants que le HP est OFF
    (pour qu'ils nettoient leur etat 'autorise a entendre' cote client),
    et notifie le peer que la liste de voisins HP devient vide. Ainsi on
    n'a aucun cas de leak d'autorisation HP cote client meme si le call
    se termine brutalement (timeout, deco, etc.).

    Note technique : la fonction est sync (appelee depuis _ring_timeout
    qui n'est plus async, ainsi que depuis des handlers async). On utilise
    asyncio.get_running_loop() pour detecter si on est dans un contexte
    async ; si oui on schedule les notifs via create_task, sinon on les
    skippe silencieusement (cas exceptionnel, normalement le call_id n'a
    pas de HP a ce moment-la)."""
    call = active_calls.pop(call_id, None)
    if call is None:
        return
    task = call.get("ring_task")
    if task is not None and not task.done():
        task.cancel()
    # D4b : cleanup HP si actif sur cet appel.
    hp = call.get("hp") or {}
    hp_owner = hp.get("owner")             # le joueur qui avait active son HP
    hp_neighbors = hp.get("neighbors") or set()
    caller, callee = call.get("caller"), call.get("callee")
    if not hp_owner or not (caller or callee):
        return
    # Determiner si on peut scheduler des notifs async (on doit etre dans
    # une loop asyncio active : _phone_clear_call est presque toujours
    # appele depuis un context async, sauf _ring_timeout qui n'a pas de HP
    # de toute facon - pas de HP pendant le ringing).
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # Hors loop : pas de notif (rare, et le client gere son cleanup
        # via call_ended/peer_disconnect en parallele).
        return
    # Le peer de l'owner du HP est l'autre partie de l'appel.
    hp_peer = callee if hp_owner == caller else caller
    # Notifier les anciens voisins (ils n'entendent plus le peer en HP)
    for nb in hp_neighbors:
        asyncio.create_task(_send_to_name(nb, {
            "type": "phone_hp_inactive",
            "call_id": call_id,
            "owner": hp_owner,
            "peer": hp_peer,
        }))
    # Notifier le peer (sa liste de voisins entendables tombe a vide)
    if hp_peer:
        asyncio.create_task(_send_to_name(hp_peer, {
            "type": "phone_hp_neighbors_update",
            "call_id": call_id,
            "owner": hp_owner,
            "neighbors": [],
        }))


async def _phone_hp_apply_state(call_id: str, owner_name: str,
                                new_neighbors: set) -> None:
    """D4b : applique un nouvel etat HP pour un appel.

    owner_name : pseudo du joueur qui a active son HP (cote A dans la spec).
                 Ses voisins =5m vont pouvoir entendre le peer en 0x03 et
                 leur prox 0x00 sera entendue par le peer.
    new_neighbors : ensemble des pseudos voisins =5m fournis par le client.
                    Set vide = HP desactive (raccroche / toggle OFF).

    La fonction calcule les diffs avec l'ancienne liste stockee dans
    active_calls[call_id]["hp"] :
      - 'arrives' : nouveaux voisins -> phone_hp_active
      - 'partis'  : anciens voisins qui ne sont plus la -> phone_hp_inactive
    Et notifie le peer (l'autre partie de l'appel) avec la liste complete
    mise a jour via phone_hp_neighbors_update.

    Si call_id n'existe pas ou si owner_name n'est pas partie de l'appel,
    on ignore silencieusement (best-effort, le serveur reste autoritaire).
    """
    call = active_calls.get(call_id)
    if call is None:
        return
    if owner_name not in (call.get("caller"), call.get("callee")):
        return
    if call.get("state") != "active":
        # Pas de HP pendant la sonnerie : seulement quand l'appel est decroche.
        return

    # Le peer est l'autre partie de l'appel
    peer = call["callee"] if owner_name == call["caller"] else call["caller"]

    # On ne s'autorise pas soi-meme ni le peer dans la liste des voisins
    # (cas tordus : le peer est trop loin par definition, et soi-meme c'est
    # une absurdite). Tres important pour la securite/coherence cote serveur.
    new_neighbors = set(new_neighbors) - {owner_name, peer}

    old = call.get("hp") or {}
    old_owner = old.get("owner")
    old_neighbors = old.get("neighbors") or set()

    # Si un autre owner avait deja active son HP sur cet appel (cas tordu :
    # les 2 parties activent leur HP en meme temps), on rejette : un seul
    # HP a la fois par appel. Le 2eme owner ne peut pas s'imposer sans que
    # le 1er ne raccroche d'abord.
    if old_owner and old_owner != owner_name and new_neighbors:
        _log(f"[PHONE] {owner_name} : phone_speaker_state ignore "
             f"(HP deja actif par {old_owner})", ORANGE)
        return

    arrives = new_neighbors - old_neighbors
    partis = old_neighbors - new_neighbors

    # Mettre a jour l'etat dans active_calls
    if new_neighbors:
        call["hp"] = {"owner": owner_name, "neighbors": set(new_neighbors)}
    else:
        # HP eteint : on retire l'entree (et on garde owner=None implicitement)
        call.pop("hp", None)

    # Notifier les nouveaux voisins
    for nb in arrives:
        await _send_to_name(nb, {
            "type": "phone_hp_active",
            "call_id": call_id,
            "owner": owner_name,
            "peer": peer,
        })

    # Notifier les voisins partis
    for nb in partis:
        await _send_to_name(nb, {
            "type": "phone_hp_inactive",
            "call_id": call_id,
            "owner": owner_name,
            "peer": peer,
        })

    # Notifier le peer avec la liste complete mise a jour
    await _send_to_name(peer, {
        "type": "phone_hp_neighbors_update",
        "call_id": call_id,
        "owner": owner_name,
        "neighbors": sorted(new_neighbors),
    })

    _log(f"[PHONE] HP {owner_name} (peer={peer}) : "
         f"+{len(arrives)} -{len(partis)} (total {len(new_neighbors)})",
         PURPLE)


def _numero_to_pseudo(numero) -> str | None:
    """[CONTACTS 31/07/2026] Resout un numero de telephone en pseudo.

    Retourne None si le numero n'est attribue a personne. La resolution
    reste STRICTEMENT interne au serveur : le pseudo obtenu sert a router
    et a retrouver un fichier, il n'est jamais renvoye au client. Sinon
    l'annuaire, reserve a l'admin, fuirait par le telephone.
    """
    if not _ACCOUNTS_ENABLED:
        return None
    try:
        n = int(str(numero).strip())
    except Exception:
        return None
    try:
        acc = _accounts_ctx.store.get_by_numero(n)
    except Exception:
        return None
    return acc.get("pseudo") if acc else None


def _pseudo_to_numero(pseudo: str):
    """Numero d'un pseudo, ou None. Sert a annoncer l'appelant par son
    numero et non par son nom."""
    if not _ACCOUNTS_ENABLED or not pseudo:
        return None
    try:
        for a in _accounts_ctx.store.list_accounts():
            if a.get("pseudo") == pseudo:
                return a.get("numero")
    except Exception:
        pass
    return None


def _numero_of_name(name: str):
    """Numero d'un joueur CONNECTE, lu sur sa fiche (pas de parcours).

    Repli sur _pseudo_to_numero() pour un joueur hors ligne, ou pour une
    fiche anterieure a ce champ.
    """
    for _ws, info in clients.items():
        if info.get("name") == name:
            n = info.get("numero")
            if n is not None:
                return n
            break
    return _pseudo_to_numero(name)


def _queue_exempt(numero) -> bool:
    """Comptes de service (mannequin, test de charge) : exemptes de quota.

    Ils emettent a un rythme non humain PAR NATURE. Sans exemption ils se
    font bloquer par leur propre serveur, et on perd du temps a comprendre
    pourquoi.
    """
    if not _ACCOUNTS_ENABLED or numero is None:
        return False
    try:
        acc = _accounts_ctx.store.get_by_numero(int(numero))
    except Exception:
        return False
    # Un compte de service porte un discord_id prefixe "local:" (cf.
    # SERVICE_PREFIX dans circusvoip_accounts_ws) : c'est le seul marqueur,
    # il n'y a pas de champ dedie sur la fiche.
    return bool(acc and str(acc.get("discord_id", "")).startswith("local:"))


async def _queue_verdict(ws, sender: str, octets: int) -> bool:
    """Applique l'anti-spam AVANT routage. True = laisser passer.

    Le quota vaut pour TOUS les envois, pas seulement pour ceux qui
    partent en differe : envoyer trente images a un joueur CONNECTE ne
    consomme aucun disque, mais reste du harcelement. La regle vise le
    comportement, pas seulement la machine.

    Le client peut afficher un compte a rebours de son cote, mais c'est un
    confort d'interface : quelqu'un qui veut saturer n'utilisera pas notre
    client. La decision est ici.
    """
    if not _QUEUE_ENABLED:
        return True
    num = _numero_of_name(sender)
    if num is None:
        return True
    if _queue_exempt(num):
        return True
    verdict, duree = _rate_limiter.check(num, octets)
    if verdict == _V_OK:
        return True

    # Un refus SILENCIEUX laisserait l'emetteur croire qu'il a ete
    # delivre. On previent, meme si un client ancien ignorera le type.
    try:
        await ws.send(json.dumps({
            "type":    "phone_message_refused",
            "reason":  verdict,
            "retry_in": int(duree),
        }))
    except Exception:
        pass

    if verdict in (_V_KICK, _V_BLOCAGE):
        if verdict == _V_BLOCAGE and _ACCOUNTS_ENABLED:
            # Le blocage doit survivre a un systemctl restart : il va sur
            # la fiche de compte (deja persistee), pas dans un fichier de
            # plus. Borne dans le temps -- un faux positif ne doit JAMAIS
            # exclure quelqu'un definitivement sans decision humaine.
            try:
                _accounts_ctx.store.block_numero(int(num), duree)
            except Exception:
                pass
        _log(f"[PHONE-SPAM] {sender} (#{num}) : {verdict}", ORANGE)
        _phone_log_event("spam", call_id=None, sender=sender,
                         numero=num, verdict=verdict)
        try:
            # Un script qui recoit un refus recommence en boucle, et chaque
            # refus coute du traitement. On coupe.
            await ws.close()
        except Exception:
            pass
    else:
        _log(f"[PHONE-SPAM] {sender} (#{num}) : {verdict} "
             f"({int(duree)}s)", ORANGE)
        _phone_log_event("spam", call_id=None, sender=sender,
                         numero=num, verdict=verdict)
    return False


def _queue_depot(dest_numero, kind: str, from_name: str, body: str = "") -> str:
    """Depose un evenement dans la file d'un destinataire hors ligne.

    Rend l'etat rendu par QueueStore.enqueue(), ou "off" si le module
    n'est pas charge. Le numero de l'EMETTEUR est resolu ici : la file est
    classee par numero de bout en bout, jamais par pseudo.
    """
    if not _QUEUE_ENABLED:
        return "off"
    src = _numero_of_name(from_name)
    if src is None or dest_numero is None:
        return "invalide"
    etat, _ev = _queue_store.enqueue(dest_numero, kind, src, body)
    return etat


async def _queue_purge_loop():
    """Purge la retention. Au demarrage PUIS toutes les 24 h.

    Le passage au demarrage rattrape les arrets prolonges : sans lui, un
    serveur eteint six semaines redemarrerait avec six semaines d'arriere
    qu'aucun tour de boucle n'aurait encore traite.

    La purge LOGUE ce qu'elle supprime -- sans trace, on ne saura jamais
    si elle tourne.
    """
    while True:
        try:
            supprimes = _queue_store.purge()
            if supprimes:
                total_ev = sum(n for (_num, n, _o) in supprimes)
                total_o = sum(o for (_num, _n, o) in supprimes)
                _log(f"[QUEUE] Purge retention : {total_ev} evenements, "
                     f"{total_o // 1024} Ko, {len(supprimes)} file(s)", BLUE)
            # Meme passage : les fiches d'anti-spam inactives, sinon le
            # dictionnaire grossit indefiniment.
            n = _rate_limiter.entretien()
            if n:
                _log(f"[QUEUE] Entretien anti-spam : {n} fiche(s)", BLUE)
            # [TRAVAIL 10/08/2026] Meme boucle, meme rythme : les missions
            # expirees a 30 jours et les closes de plus de 7 jours. Une
            # boucle a part ne rendrait rien de plus et ferait un
            # deuxieme endroit ou oublier de journaliser.
            if _TRAVAIL_ENABLED:
                nm = _travail_store.purger()
                if nm:
                    _log(f"[TRAVAIL] Purge : {nm} mission(s) retiree(s)",
                         BLUE)
            # [ANNONCES 21/09/2026] Meme boucle. Les expirees sont deja
            # masquees a la lecture (AnnonceStore.toutes) : cette purge
            # ne fait que vider le fichier.
            if _ANNONCES_ENABLED:
                na = _annonces_store.purger()
                if na:
                    _log(f"[ANNONCES] Purge : {na} annonce(s) expiree(s)",
                         BLUE)
        except Exception as exc:
            _log(f"[QUEUE] Purge en echec : {exc}", ORANGE)
        await asyncio.sleep(24 * 3600)


async def _urgence_purge_loop():
    """Purge des signaux expires, toutes les minutes.

    [URGENCE 15/08/2026] Boucle SEPAREE de l'entretien quotidien, et ce
    n'est pas de la duplication : un signal expire a 1 h. Le purger une
    fois par jour laisserait des demandes mortes visibles pendant 23
    heures, et leurs victimes devant un ecran qui promet des secours.

    La minute est un compromis : assez fin pour que l'expiration se voie,
    assez lache pour ne rien couter -- la purge ne parcourt que les
    signaux actifs, qui se comptent sur les doigts.
    """
    while True:
        await asyncio.sleep(60)
        if not _URGENCE_ENABLED:
            continue
        try:
            expires = _urgence_store.purger()
            for sig in expires:
                # Prevenir la victime ET ceux qui etaient en route. Sans
                # ca, l'ecran de la victime resterait sur une demande que
                # le serveur ne connait plus.
                cibles = [sig.get("auteur")] + list(sig.get("preneurs")
                                                    or [])
                await _urgence_pousser_etat([c for c in cibles if c])
            if expires:
                _log(f"[URGENCE] Purge : {len(expires)} signal(aux) "
                     f"expire(s)", BLUE)
        except Exception as exc:
            _log(f"[URGENCE] Purge en echec : {exc!r}", ORANGE)


async def _queue_rejouer(ws, name: str, numero):
    """Rejoue la file d'un joueur qui vient de se connecter.

    CONVERSATION PAR CONVERSATION, chacune vidée entierement avant la
    suivante (§6 octies) : un fil melange serait illisible a l'arrivee.

    Etalement au VOLUME, pas au nombre : les textes s'enchainent sans
    pause, les images en marquent une. Une image par seconde saturerait
    plus que l'audio complet.

    Les types envoyes sont ceux du temps reel (phone_message_received,
    phone_image_received, phone_call_missed) : un client ancien les
    affiche donc SANS RIEN SAVOIR du differe. Il n'acquittera pas, et
    c'est marquer_envoye() qui finit par abandonner l'evenement.
    """
    if not _QUEUE_ENABLED or numero is None:
        return
    try:
        groupes = _queue_store.conversations(numero)
    except Exception:
        return
    if not groupes:
        return

    total = sum(len(g) for g in groupes)
    _log(f"[QUEUE] Rejeu pour {name} (#{numero}) : {total} evenement(s), "
         f"{len(groupes)} conversation(s)", BLUE)

    envoyes = []
    for groupe in groupes:
        for ev in groupe:
            kind = ev.get("kind")
            src = ev.get("from")
            # Le pseudo est resolu MAINTENANT, pas au stockage : c'est
            # tout l'interet d'avoir classe la file par numero. Un
            # emetteur renomme entre-temps est annonce sous son nom
            # actuel, et un compte supprime ne casse rien.
            # [RP 04/08/2026] Numero seul. La file est classee par numero
            # de bout en bout : il n'y a plus rien a resoudre au rejeu, ce
            # qui supprime aussi le cas du compte supprime entre-temps.
            if kind == _K_MSG:
                msg = {"type": "phone_message_received",
                       "sender_numero": src,
                       "body": ev.get("body", ""), "ts": ev.get("ts"),
                       "queued": True, "queued_id": ev.get("id")}
            elif kind == _K_IMG:
                msg = {"type": "phone_image_received",
                       "sender_numero": src,
                       "data": ev.get("body", ""), "ts": ev.get("ts"),
                       "queued": True, "queued_id": ev.get("id")}
            elif kind == _K_MISSED:
                msg = {"type": "phone_call_missed", "call_id": None,
                       "caller_numero": src,
                       "callee_numero": numero, "ts": ev.get("ts"),
                       "queued": True, "queued_id": ev.get("id")}
            else:
                continue
            try:
                await ws.send(json.dumps(msg))
            except Exception:
                # Deconnexion en plein rejeu : on s'arrete la. Rien n'a
                # ete retire de la file, la reprise se fera a la
                # prochaine connexion.
                _log(f"[QUEUE] Rejeu interrompu pour {name}", ORANGE)
                break
            envoyes.append(ev.get("id"))
            if kind == _K_IMG:
                await asyncio.sleep(0.5)
        else:
            continue
        break

    _phone_log_event("queue_replayed", call_id=None, target=name,
                     numero=numero, count=len(envoyes))
    try:
        abandonnes = _queue_store.marquer_envoye(numero, envoyes)
        if abandonnes:
            # Client ancien qui n'acquitte pas : on a resservi trois fois,
            # on abandonne plutot que de le faire indefiniment.
            _log(f"[QUEUE] {name} : {len(abandonnes)} evenement(s) "
                 f"abandonne(s) faute d'acquittement", ORANGE)
    except Exception:
        pass


def _travail_destinataires_de(mission):
    """Numeros dont la LISTE change quand cette mission change d'etat.

    Ceux qui exercent le metier recherche, plus l'auteur -- sa page
    « Mes missions » bouge aussi.

    Enveloppe _travail_destinataires() pour lui epargner la lecture de
    l'annuaire a chaque appelant, et pour ne jamais lever : une poussee
    d'etat est un confort, elle ne doit pas faire echouer l'action qui
    vient de reussir.
    """
    if not (_ACCOUNTS_ENABLED and _accounts_ctx is not None):
        return []
    try:
        table = _accounts_ctx.store.metiers_par_numero()
    except Exception:
        return []
    out = list(_travail_destinataires(mission, table))
    auteur = mission.get("auteur")
    if auteur:
        out.append(auteur)
    return out


async def _travail_pousser_etat(numeros, sauf_ws=None):
    """Pousse leur etat Travail aux joueurs CONNECTES, sans qu'ils demandent.

    [TRAVAIL 28/08/2026] Comble un principe applique a moitie.

    L'app annonce "le serveur decide, le client dessine" : chaque action
    renvoie un etat COMPLET qui redessine la page. Mais cet etat ne
    partait qu'a l'AUTEUR de l'action. Les autres joueurs concernes ne
    recevaient au mieux qu'un texte de notification, jamais de donnees --
    donc leur ecran restait faux jusqu'a ce qu'ils rouvrent l'app.

    Quatre consequences observees le 28/08 :
      - une mission prise ne prevenait pas son auteur ;
      - une publication affichait "Nouvelle mission mecanicien : ..."
        sans faire apparaitre la mission dans la liste ;
      - une mission close ou retiree laissait le preneur avec un bandeau
        de mission en cours qui n'existait plus ;
      - seul l'abandon prevenait l'auteur -- la preuve que le besoin
        etait connu, mais traite une fois sur quatre.

    Calque sur _groupes_pousser_etat, y compris `sauf_ws` : celui qui a
    agi recoit deja sa reponse par _travail_envoyer_etat, et lui pousser
    un second etat lui ferait reconstruire son ecran deux fois.

    Les joueurs hors ligne sont ignores : ils liront l'etat a jour a leur
    prochaine ouverture d'app, puisqu'il est recalcule a chaque fois.
    """
    vus = set()
    for num in numeros or []:
        num = str(num or "")
        if not num or num in vus:
            continue
        vus.add(num)
        nom = _numero_to_pseudo(num)
        if nom is None:
            continue
        for ws_m, info in list(clients.items()):
            if ws_m is sauf_ws or info.get("name") != nom:
                continue
            await _travail_envoyer_etat(ws_m, num)


async def _travail_envoyer_etat(ws, numero, erreur=""):
    """Renvoie au demandeur TOUT ce que son ecran doit afficher.

    Un seul message plutot que trois : missions visibles, missions
    publiees, mission en cours et metiers arrivent ensemble. Le client
    n'a donc jamais un ecran a moitie a jour -- et il n'a aucun etat a
    reconstituer par recoupement, ce qui est la porte ouverte aux
    divergences entre ce qu'il croit et ce que le serveur sait.
    """
    mets = []
    notifs = True
    if _ACCOUNTS_ENABLED and _accounts_ctx is not None:
        try:
            acc = _accounts_ctx.store.get_by_numero(numero)
            if acc:
                mets = list(acc.get("metiers") or [])
                notifs = bool(acc.get("travail_notifs", True))
        except Exception:
            pass
    try:
        await ws.send(json.dumps({
            "type": "travail_etat",
            "metiers": mets,
            "notifs": notifs,
            "missions": _travail_store.visibles(mets),
            "miennes": _travail_store.de_auteur(numero),
            "en_cours": _travail_store.en_cours(numero),
            "erreur": erreur,
        }))
    except Exception:
        pass


async def _travail_notifier(mission):
    """Previent les joueurs CONNECTES qui exercent le metier recherche.

    Cible plutot que diffuse : sur 100 joueurs dont 10 mecaniciens, c'est
    10 messages au lieu de 100. Meme principe que la diffusion des
    positions par zone.

    Les joueurs hors ligne ne sont PAS notifies et ne recoivent rien en
    differe : une annonce n'est pas un message personnel, et elle sera
    toujours la a leur retour -- la retrouver dans l'onglet suffit.
    """
    if not (_ACCOUNTS_ENABLED and _accounts_ctx is not None):
        return
    try:
        table = _accounts_ctx.store.metiers_par_numero()
    except Exception:
        return
    for num in _travail_destinataires(mission, table):
        nom = _numero_to_pseudo(num)
        if nom is None:
            continue
        try:
            acc = _accounts_ctx.store.get_by_numero(num)
            if acc and not acc.get("travail_notifs", True):
                continue
        except Exception:
            pass
        await _send_to_name(nom, {
            "type": "travail_nouvelle",
            "metier": mission.get("metier"),
            "titre": mission.get("titre"),
        })


# ----------------------------------------------------------------------
#  [MODERATION 21/09/2026] Travail : vue et retrait ADMIN
# ----------------------------------------------------------------------

_TRAVAIL_ACTIONS_MODIFIANTES = frozenset((
    "travail_publier", "travail_prendre", "travail_abandonner",
    "travail_clore", "travail_retirer",
))


def _travail_liste_admin():
    """Missions ouvertes et prises, avec les pseudos. Jamais aux joueurs.

    Les closes sont ecartees : elles ne sont plus visibles de personne
    (gardees 7 jours pour l'historique), il n'y a rien a moderer.
    Les expirees aussi, pour la meme raison -- la purge quotidienne ne
    les a peut-etre pas encore retirees du fichier.
    """
    out = []
    with _travail_store._lock:
        brutes = [dict(m) for m in _travail_store._missions.values()]
    for m in brutes:
        if m.get("etat") == _TR.ETAT_CLOSE or _TR.est_expiree(m):
            continue
        m["pseudo_auteur"] = _numero_to_pseudo(m.get("auteur")) or ""
        m["pseudo_executant"] = (_numero_to_pseudo(m.get("executant")) or ""
                                 if m.get("executant") else "")
        out.append(m)
    out.sort(key=lambda m: m.get("cree_le") or 0, reverse=True)
    return out


def _travail_retirer_admin(mid):
    """Supprime une mission, quel que soit son etat. None si absente.

    Passe par les internes du store (_lock, _missions, _sauver) plutot
    que par une methode ajoutee a circusvoip_travail_store.py : la
    moderation ne touche ainsi QUE ce fichier-ci, et le store deploye
    sur le VPS n'a pas a etre repousse. A deplacer dans le store le jour
    ou on le retouche pour autre chose.

    Supprimee, pas close : une mission close apparaitrait encore 7 jours
    dans l'historique des deux parties, ce qu'on veut justement eviter
    pour un contenu modere.
    """
    with _travail_store._lock:
        m = _travail_store._missions.pop(str(mid), None)
        if m is not None:
            _travail_store._sauver()
    return dict(m) if m else None


async def _travail_pousser_admins():
    if not admins or not _TRAVAIL_ENABLED:
        return
    try:
        await _broadcast_admins(json.dumps({
            "type": "travail_admin",
            "missions": _travail_liste_admin(),
        }))
    except Exception:
        pass


async def _travail_handle(ws, msg_type, data):
    """Point d'entree unique des trames travail_*."""
    if not _TRAVAIL_ENABLED:
        try:
            await ws.send(json.dumps({
                "type": "travail_etat", "metiers": [], "missions": [],
                "miennes": [], "en_cours": None,
                "erreur": "Le tableau d'annonces est indisponible sur ce "
                          "serveur."}))
        except Exception:
            pass
        return

    numero = clients[ws].get("numero")
    if numero is None:
        # Sans numero, aucune identite : ni publier ni prendre.
        await _travail_envoyer_etat(
            ws, "", "Compte non relié : reliez votre compte Discord.")
        return
    numero = str(numero)
    mid = str(data.get("id") or "")
    erreur = ""
    publiee = None
    a_pousser = []

    try:
        if msg_type == "travail_liste":
            pass                                    # l'etat suffit
        elif msg_type == "travail_publier":
            publiee = _travail_store.publier(
                numero, data.get("metier"), data.get("titre"),
                data.get("paiement"), data.get("description") or "")
        elif msg_type == "travail_prendre":
            m = _travail_store.prendre(mid, numero)
            # L'auteur doit savoir que quelqu'un vient, et QUI : c'est
            # tout l'interet d'avoir publie. Symetrique de l'abandon,
            # juste en dessous, qui le prevenait deja.
            a_pousser.append(m.get("auteur"))
        elif msg_type == "travail_abandonner":
            m = _travail_store.abandonner(mid, numero)
            # L'auteur attend quelqu'un qui ne viendra pas : il doit le
            # savoir pour republier ou chercher ailleurs.
            nom = _numero_to_pseudo(m.get("auteur"))
            if nom:
                await _send_to_name(nom, {
                    "type": "travail_abandon",
                    "titre": m.get("titre")})
            # La mission redevient ouverte : elle doit reapparaitre chez
            # tous ceux qui exercent le metier recherche.
            a_pousser.append(m.get("auteur"))
            a_pousser += _travail_destinataires_de(m)
        elif msg_type == "travail_clore":
            m = _travail_store.clore(mid, numero)
            # Le preneur garderait sinon un bandeau de mission en cours
            # sur une mission terminee, sans aucun moyen de s'en defaire.
            a_pousser.append(m.get("executant"))
        elif msg_type == "travail_retirer":
            m = _travail_store.retirer(mid, numero)
            # Retirer n'est possible que sur une mission OUVERTE, donc
            # personne ne l'avait prise : ce sont les lecteurs de la
            # liste qu'il faut rafraichir, pour qu'une annonce disparue
            # ne reste pas cliquable.
            a_pousser += _travail_destinataires_de(m)
        elif msg_type == "travail_metiers":
            if _ACCOUNTS_ENABLED and _accounts_ctx is not None:
                acc = _accounts_ctx.store.get_by_numero(numero)
                if acc:
                    _accounts_ctx.store.set_metiers(
                        acc["discord_id"], data.get("metiers"),
                        data.get("notifs"))
        else:
            erreur = "Action inconnue."
    except _TR.TravailError as e:
        # Erreur METIER : montrable telle quelle au joueur.
        erreur = str(e)
    except Exception as e:
        # Erreur technique : on ne montre pas l'exception au joueur, mais
        # on la journalise -- sinon elle disparait sans trace.
        _log(f"[TRAVAIL] {msg_type} KO ({numero}) : {e!r}", ORANGE)
        erreur = "Action impossible pour le moment."

    await _travail_envoyer_etat(ws, numero, erreur)

    # [TRAVAIL 28/08/2026] Journaliser TOUTES les actions, pas la seule
    # publication. Sur les quatre journaux de la session du 28/08, l'app
    # n'avait produit qu'UNE ligne : impossible de savoir si une mission
    # avait ete prise, par qui, ni si la liste s'etait rafraichie. Le
    # premier symptome remonte ("savoir qui a pris ma mission") est reste
    # indiagnosticable faute de trace.
    if erreur:
        _log(f"[TRAVAIL] {msg_type} refuse ({numero}) : {erreur}", ORANGE)
    elif msg_type != "travail_liste":
        _log(f"[TRAVAIL] {numero} {msg_type}"
             + (f" mission={mid}" if mid else "")
             + (f" -> prevenir {len(set(a_pousser))}" if a_pousser else ""),
             BLUE)

    if publiee is not None:
        _log(f"[TRAVAIL] {numero} publie « {publiee.get('titre')} » "
             f"-> {publiee.get('metier')}", BLUE)
        await _travail_notifier(publiee)
        # La notification seule affichait "Nouvelle mission mecanicien"
        # sans que la mission apparaisse dans la liste : le joueur
        # cherchait une annonce invisible jusqu'a reouverture de l'app.
        a_pousser += _travail_destinataires_de(publiee)

    # Apres la reponse a l'auteur de l'action, et hors du try : une
    # poussee qui echoue ne doit pas transformer une action REUSSIE en
    # erreur affichee. sauf_ws l'ecarte, il vient d'etre servi.
    if a_pousser:
        try:
            await _travail_pousser_etat(a_pousser, sauf_ws=ws)
        except Exception as e:
            _log(f"[TRAVAIL] poussee d'etat KO : {e!r}", ORANGE)

    # [MODERATION 21/09/2026] L'onglet MISSIONS de l'admin suit chaque
    # changement, comme celui des annonces.
    if not erreur and msg_type in _TRAVAIL_ACTIONS_MODIFIANTES:
        try:
            await _travail_pousser_admins()
        except Exception as e:
            _log(f"[TRAVAIL] poussee admin KO : {e!r}", ORANGE)


# ======================================================================
#  [ANNONCES 21/09/2026] App Annonces
# ======================================================================
#
# Tableau PUBLIC : tout joueur connecte voit toutes les annonces. Trois
# trames joueur (annonces_liste / _publier / _retirer), un seul format
# de reponse (annonces_etat), et deux commandes admin pour la
# moderation.
#
# Le serveur n'envoie JAMAIS l'auteur d'une annonce a un joueur : il
# passe par _AN.vue_publique(), qui ne revele le numero que si l'auteur
# a coche "inclure mon numero". Seule la vue ADMIN porte l'auteur.


def _annonces_chefs_par_numero():
    """{numero: role} des chefs en place. {} si indisponible.

    Lu a CHAQUE envoi et non stocke dans l'annonce : un chef destitue
    doit perdre son badge tout de suite, pas a l'expiration de ses
    annonces sept jours plus tard.
    """
    if not (_ACCOUNTS_ENABLED and _accounts_ctx is not None):
        return {}
    try:
        return {str(f.get("numero")): role
                for role, f in _accounts_ctx.store.chefs().items()
                if f.get("numero") is not None}
    except Exception:
        return {}


def _annonces_libelles_chef():
    if _URGENCE_ENABLED:
        try:
            return dict(_UR.LIBELLES_CHEF)
        except Exception:
            pass
    return {"medecin": "Chef médical", "securite": "Chef de la sécurité"}


def _annonces_vues(numero, chefs=None, libelles=None):
    """Toutes les annonces en cours, au format joueur, pour ce numero."""
    chefs = _annonces_chefs_par_numero() if chefs is None else chefs
    libelles = _annonces_libelles_chef() if libelles is None else libelles
    out = []
    for a in _annonces_store.toutes():
        off = _AN.badge_officiel(a, chefs.get(str(a.get("auteur"))),
                                 libelles)
        out.append(_AN.vue_publique(a, numero, off))
    return out


async def _annonces_envoyer_etat(ws, numero, erreur="", reponse=True,
                                 chefs=None, libelles=None):
    """Envoie a un joueur TOUT ce que son ecran doit afficher.

    `reponse` distingue la reponse a SA demande d'une poussee causee par
    un autre joueur. Le client s'en sert pour ne pas reconstruire un
    formulaire en cours de saisie sous les doigts du joueur -- c'est le
    defaut constate sur l'app Travail, ou un rafraichissement efface ce
    qui etait tape.
    """
    try:
        await ws.send(json.dumps({
            "type": "annonces_etat",
            "annonces": (_annonces_vues(numero, chefs, libelles)
                         if numero else []),
            "erreur": erreur,
            "reponse": bool(reponse),
        }))
    except Exception:
        pass


async def _annonces_pousser_tous(sauf_ws=None):
    """Pousse la liste a jour a TOUS les joueurs connectes.

    Tableau public : toute publication ou tout retrait concerne tout le
    monde. Le cout est d'un message par joueur connecte, a chaque
    changement -- c'est l'intervalle de publication qui borne la
    frequence.

    Les chefs sont lus UNE fois pour toute la tournee, pas par joueur.
    Les joueurs sans numero (compte non relie) sont ignores.
    """
    chefs = _annonces_chefs_par_numero()
    libelles = _annonces_libelles_chef()
    for ws_m, info in list(clients.items()):
        if ws_m is sauf_ws:
            continue
        num = info.get("numero")
        if num is None:
            continue
        await _annonces_envoyer_etat(ws_m, str(num), reponse=False,
                                     chefs=chefs, libelles=libelles)


def _annonces_liste_admin():
    """Vue ADMIN : l'auteur et son pseudo en plus. Jamais aux joueurs."""
    out = []
    for a in _annonces_store.toutes():
        d = dict(a)
        d["pseudo"] = _numero_to_pseudo(a.get("auteur")) or ""
        out.append(d)
    return out


async def _annonces_pousser_admins():
    """Repousse la liste de moderation a tous les admins connectes."""
    if not admins or not _ANNONCES_ENABLED:
        return
    try:
        await _broadcast_admins(json.dumps({
            "type": "annonces_admin",
            "annonces": _annonces_liste_admin(),
        }))
    except Exception:
        pass


async def _annonces_handle(ws, msg_type, data):
    """Point d'entree unique des trames annonces_*.

    Meme raison que pour travail_* : une action ajoutee plus tard dans
    une branche a part oublierait la verification du numero ou le renvoi
    de l'etat.
    """
    if not _ANNONCES_ENABLED:
        try:
            await ws.send(json.dumps({
                "type": "annonces_etat", "annonces": [], "reponse": True,
                "erreur": "Les annonces sont indisponibles sur ce "
                          "serveur."}))
        except Exception:
            pass
        return

    numero = clients[ws].get("numero")
    if numero is None:
        await _annonces_envoyer_etat(
            ws, "", "Compte non relié : reliez votre compte Discord.")
        return
    numero = str(numero)
    aid = str(data.get("id") or "")
    erreur = ""
    change = None

    try:
        if msg_type == "annonces_liste":
            pass
        elif msg_type == "annonces_publier":
            change = _annonces_store.publier(
                numero, data.get("categorie"), data.get("description"),
                bool(data.get("avec_numero", True)))
        elif msg_type == "annonces_retirer":
            change = _annonces_store.retirer(aid, numero)
        else:
            erreur = "Action inconnue."
    except _AN.AnnonceError as e:
        erreur = str(e)
    except Exception as e:
        _log(f"[ANNONCES] {msg_type} KO ({numero}) : {e!r}", ORANGE)
        erreur = "Action impossible pour le moment."

    await _annonces_envoyer_etat(ws, numero, erreur)

    if erreur:
        _log(f"[ANNONCES] {msg_type} refuse ({numero}) : {erreur}", ORANGE)
    elif change is not None:
        if msg_type == "annonces_publier":
            _log(f"[ANNONCES] {numero} publie {change.get('id')} "
                 f"({change.get('categorie')}"
                 f"{', sans numero' if not change.get('avec_numero') else ''})",
                 BLUE)
        else:
            _log(f"[ANNONCES] {numero} retire {change.get('id')}", BLUE)

    # Hors du try et apres la reponse : une poussee ratee ne doit pas
    # transformer une action reussie en erreur affichee.
    if change is not None:
        try:
            await _annonces_pousser_tous(sauf_ws=ws)
            await _annonces_pousser_admins()
        except Exception as e:
            _log(f"[ANNONCES] poussee d'etat KO : {e!r}", ORANGE)


async def _groupes_envoyer_etat(ws, numero, erreur=""):
    """Renvoie au demandeur TOUS ses groupes.

    Un seul message, comme travail_etat : le client n'a jamais un ecran a
    moitie a jour, et n'a aucun etat a reconstituer par recoupement.

    Il n'y a volontairement PAS de liste publique a cote : un groupe ne
    se decouvre pas, on en est membre ou on ignore son existence.
    """
    try:
        await ws.send(json.dumps({
            "type": "groupe_etat",
            "groupes": _groupes_store.de_joueur(numero),
            "erreur": erreur,
        }))
    except Exception:
        pass


async def _groupes_pousser_etat(numeros, sauf_ws=None):
    """Pousse leur etat aux membres CONNECTES, sans qu'ils demandent.

    Necessaire a la creation : les autres membres doivent voir le groupe
    apparaitre sans avoir a rouvrir l'app. Sans cette poussee, ils ne le
    decouvriraient qu'au premier message -- qui arriverait alors dans une
    conversation dont ils ignorent le nom.

    `sauf_ws` ecarte l'auteur de l'action : il recoit deja sa reponse par
    _groupes_envoyer_etat, et lui pousser un second etat le ferait
    reconstruire son ecran deux fois.
    """
    for num in numeros:
        nom = _numero_to_pseudo(num)
        if nom is None:
            continue                       # hors ligne : il verra a sa
                                           # prochaine ouverture d'app
        for ws_m, info in list(clients.items()):
            if ws_m is sauf_ws or info.get("name") != nom:
                continue
            await _groupes_envoyer_etat(ws_m, num)


async def _groupes_router_message(groupe_id, emetteur_numero, texte):
    """Distribue un message de groupe. Rend le nombre de destinataires.

    L'emetteur est ecarte : son client a deja affiche le message.

    Le corps est REENCODE ici a partir de l'identifiant que le serveur a
    lui-meme verifie -- jamais a partir de ce que le client a envoye. Un
    joueur qui taperait "[grp]autre-groupe" dans son texte n'ecrit donc
    nulle part ailleurs.

    Les membres hors ligne sont mis en DIFFERE, contrairement aux
    annonces de Travail : un message de groupe est un message personnel,
    et le perdre en silence est exactement le mode de panne qu'on evite
    partout ailleurs.
    """
    membres = _groupes_store.membres_de(groupe_id, emetteur_numero)
    if membres is None:
        return 0                           # pas membre, ou inexistant
    if len(membres) < 2:
        # [GROUPES 19/08/2026] Seul dans le groupe : lecture seule. Il n'y
        # a personne a qui router, et laisser partir le message le ferait
        # disparaitre en silence.
        return 0
    body = _GR.encode_message(groupe_id, texte)
    ts = time.time()
    envoyes = 0
    for num in membres:
        if num == emetteur_numero:
            continue
        nom = _numero_to_pseudo(num)
        if nom is None:
            # Hors ligne : depot dans sa file. L'emetteur n'est PAS
            # prevenu du refus eventuel -- le lui dire revelerait qui du
            # groupe est absent, et depuis combien de temps.
            _queue_depot(num, _K_MSG, _numero_to_pseudo(emetteur_numero)
                         or "", body)
            continue
        if await _send_to_name(nom, {
                "type": "phone_message_received",
                "sender_numero": emetteur_numero,
                "body": body,
                "ts": ts}):
            envoyes += 1
    return envoyes


def _journal_joueur_ecrire(pseudo, nom_fichier, donnees_b64) -> str:
    """Ecrit le journal remonte par un joueur. Rend le chemin, ou "".

    Synchrone et courte : appelee depuis la boucle asyncio, elle ne doit
    pas la bloquer. 26 Ko decompresses en memoire, c'est negligeable --
    inutile de sortir un thread pour ca.

    Rend "" sur refus, avec un motif journalise cote serveur uniquement :
    le client n'a pas a savoir POURQUOI c'est refuse, il n'y peut rien et
    le detail renseignerait un client modifie sur les limites a contourner.
    """
    import base64 as _b64, gzip as _gz, re as _re

    # Le nom vient du CLIENT : il ne doit jamais servir tel quel a
    # construire un chemin. "../../etc/cron.d/x" ecrirait hors du dossier.
    # On ne garde que des caracteres inoffensifs et on impose le prefixe.
    nom_sur = _re.sub(r"[^A-Za-z0-9._-]", "_", str(nom_fichier or ""))
    # Les points consecutifs sont ecrases APRES la substitution : les "/"
    # sont deja devenus "_", donc le fichier ne peut plus sortir du
    # dossier, mais "../../x" laisserait ".._.._x" -- un nom que certains
    # outils d'archivage ou de synchronisation traitent encore de travers.
    nom_sur = _re.sub(r"\.{2,}", ".", nom_sur)[:80]
    if not nom_sur:
        nom_sur = "sans_nom.log"
    pseudo_sur = _re.sub(r"[^A-Za-z0-9._-]", "_", str(pseudo or "?"))[:40]

    try:
        brut = _b64.b64decode(donnees_b64 or "", validate=True)
    except Exception as e:
        print(f"[LOGS JOUEURS] {pseudo_sur} : base64 invalide ({e})",
              flush=True)
        return ""
    if not brut:
        return ""
    if len(brut) > _JOUEUR_LOG_MAX_OCTETS:
        print(f"[LOGS JOUEURS] {pseudo_sur} : {len(brut)} octets > plafond, "
              f"refuse", flush=True)
        return ""

    # Verifier que c'est bien du gzip AVANT d'ecrire : un fichier
    # d'extension .gz qui n'en est pas se decouvrirait des mois plus tard,
    # au moment ou on en a besoin.
    try:
        _gz.decompress(brut)
    except Exception as e:
        print(f"[LOGS JOUEURS] {pseudo_sur} : gzip invalide ({e})",
              flush=True)
        return ""

    try:
        _JOUEUR_LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        chemin = _JOUEUR_LOG_DIR / f"{pseudo_sur}_{ts}_{nom_sur}.gz"
        # Collision a la SECONDE : un joueur qui se reconnecte vite peut
        # deposer deux fois dans la meme seconde. Sans ce suffixe, le
        # second ecraserait le premier -- et c'est justement la session
        # ecourtee, souvent la plus interessante, qui disparaitrait.
        _n = 1
        while chemin.exists() and _n < 100:
            chemin = (_JOUEUR_LOG_DIR
                      / f"{pseudo_sur}_{ts}_{_n}_{nom_sur}.gz")
            _n += 1
        chemin.write_bytes(brut)
        # Lisible par le seul proprietaire : ces fichiers portent les
        # positions en jeu du joueur.
        try:
            # Path.chmod plutot que os.chmod : `os` n'est pas importe en
            # tete de ce fichier, et l'ajouter pour une ligne creerait un
            # import global de plus a maintenir.
            chemin.chmod(0o600)
        except Exception:
            pass
        return str(chemin)
    except Exception as e:
        print(f"[LOGS JOUEURS] ecriture KO : {e!r}", flush=True)
        return ""


async def _groupes_annoncer(groupe_id, sujet_numero, destinataires, texte):
    """Envoie une annonce systeme aux membres restants.

    `sujet_numero` est CELUI DONT ON PARLE -- le partant -- et voyage en
    tant qu'emetteur : le client prefixe l'auteur a l'affichage, ce qui
    donne « <numero> a quitté le groupe » sans traitement particulier.

    Le NUMERO, jamais le pseudo : c'est la regle du projet, et le client
    substituera un nom s'il l'a dans son carnet.

    Les absents recoivent l'annonce en differe, comme un message
    ordinaire. Un joueur qui se reconnecte doit savoir qui est parti
    pendant son absence -- sinon l'en-tete du groupe aura change sans
    qu'aucune trace n'explique pourquoi.
    """
    body = _GR.encode_systeme(groupe_id, texte)
    ts = time.time()
    for num in destinataires:
        nom = _numero_to_pseudo(num)
        if nom is None:
            _queue_depot(num, _K_MSG,
                         _numero_to_pseudo(sujet_numero) or "", body)
            continue
        await _send_to_name(nom, {
            "type": "phone_message_received",
            "sender_numero": sujet_numero,
            "body": body,
            "ts": ts})


async def _groupes_handle(ws, msg_type, data):
    """Point d'entree unique des trames groupe_*.

    Meme raison que pour travail_* et urgence_* : repartir ces actions en
    branches separees garantirait qu'une action ajoutee plus tard oublie
    la verification du numero ou le renvoi de l'etat -- et un oubli de ce
    genre ne casse rien de visible, il laisse juste un joueur avec un
    ecran perime.
    """
    if not _GROUPES_ENABLED:
        try:
            await ws.send(json.dumps({
                "type": "groupe_etat", "groupes": [],
                "erreur": "Les groupes sont indisponibles sur ce "
                          "serveur."}))
        except Exception:
            pass
        return

    numero = clients[ws].get("numero")
    if numero is None:
        await _groupes_envoyer_etat(
            ws, "", "Compte non relié : reliez votre compte Discord.")
        return
    numero = str(numero)
    erreur = ""
    creee = None
    partants = []

    try:
        if msg_type == "groupe_liste":
            pass                                    # l'etat suffit

        elif msg_type == "groupe_creer":
            creee = _groupes_store.creer(
                numero, data.get("nom"), data.get("membres"))

        elif msg_type == "groupe_quitter":
            gid = str(data.get("id") or "")
            # Les membres sont lus AVANT le depart : apres, l'appelant
            # n'en fait plus partie et ne pourrait plus les obtenir.
            avant = _groupes_store.membres_de(gid, numero) or []
            _groupes_store.quitter(gid, numero)
            partants = [m for m in avant if m != numero]
            # [GROUPES 19/08/2026] Annonce du depart a CEUX QUI RESTENT.
            # Sans elle, le partant disparaitrait de l'en-tete sans un
            # mot, et ceux qui restent croiraient a un bug -- ou pire,
            # continueraient a lui ecrire en pensant qu'il lit.
            #
            # L'annonce est fabriquee par le SERVEUR : un client ne peut
            # pas en forger une, le marqueur systeme etant ajoute ici.
            if partants:
                await _groupes_annoncer(gid, numero, partants,
                                        _GR.SYS_DEPART)

        elif msg_type == "groupe_envoyer":
            gid = str(data.get("id") or "")
            texte = data.get("body")
            texte = texte if isinstance(texte, str) else ""
            if not texte.strip():
                erreur = "Message vide."
            else:
                n = await _groupes_router_message(gid, numero, texte)
                _m = _groupes_store.membres_de(gid, numero)
                if _m is not None and len(_m) < 2:
                    # Message EXPLICITE : le joueur doit comprendre que
                    # rien n'est parti, sinon il croira avoir ecrit.
                    erreur = ("Vous êtes seul dans ce groupe : "
                              "plus personne ne peut recevoir vos "
                              "messages.")
                elif n == 0 and _m is None:
                    # Message NEUTRE : ne distingue pas "ce groupe
                    # n'existe pas" de "vous n'en etes pas membre". Cf.
                    # GroupeStore.membres_de().
                    erreur = "Ce groupe n'existe pas."

        else:
            erreur = "Action inconnue."

    except _GR.GroupeError as e:
        # Erreur METIER : montrable telle quelle au joueur.
        erreur = str(e)
    except Exception as e:
        # Erreur technique : on ne montre pas l'exception au joueur, mais
        # on la journalise -- sinon elle disparait sans trace.
        _log(f"[GROUPES] {msg_type} KO ({numero}) : {e!r}", ORANGE)
        erreur = "Action impossible pour le moment."

    await _groupes_envoyer_etat(ws, numero, erreur)

    if creee is not None:
        _log(f"[GROUPES] {numero} cree « {creee.get('nom')} » "
             f"({len(creee.get('membres') or [])} membres)", BLUE)
        # Les autres membres doivent voir le groupe apparaitre tout de
        # suite : ils n'ont rien demande et n'ont aucune raison de
        # rouvrir l'app.
        await _groupes_pousser_etat(
            [m for m in creee.get("membres") or [] if m != numero],
            sauf_ws=ws)

    if partants:
        # Ceux qui restent voient le depart. Sans cette poussee, le
        # partant resterait affiche dans leur en-tete jusqu'a la
        # prochaine ouverture de l'app.
        _log(f"[GROUPES] {numero} quitte un groupe "
             f"({len(partants)} restant(s))", BLUE)
        await _groupes_pousser_etat(partants, sauf_ws=ws)


# ======================================================================
#  App Urgence
# ======================================================================
#
# [URGENCE 15/08/2026] Meme architecture que Travail : un point d'entree
# unique, et l'etat COMPLET renvoye apres chaque action.
#
# Ce qui differe, et pourquoi :
#
#   - le cloisonnement par role. Un medecin ne voit RIEN de la securite,
#     ni les signaux ni les collegues. Le filtrage se fait au serveur, pas
#     a l'affichage : un client bricole ne doit pas pouvoir demander la
#     liste d'en face.
#   - la prise de service. Elle vit en RAM et meurt avec la connexion. Un
#     detenteur de role connecte n'est PAS de garde tant qu'il n'a pas
#     pointe -- sans ca, "aucun secouriste disponible" serait faux des
#     qu'un medecin joue a autre chose.
#   - le chef est en service de fait, des sa connexion. Il est le filet
#     de securite du dispositif.


def _urgence_fiche(numero):
    """Fiche du joueur, ou None. Role et drapeau chef s'y lisent."""
    if not (_ACCOUNTS_ENABLED and _accounts_ctx is not None):
        return None
    try:
        return _accounts_ctx.store.get_by_numero(int(numero))
    except Exception:
        return None


def _urgence_role(numero):
    acc = _urgence_fiche(numero)
    return (acc or {}).get("role")


def _urgence_est_chef(numero):
    acc = _urgence_fiche(numero)
    return bool((acc or {}).get("chef"))


def _urgence_collegues(role, moi):
    """Numeros des collegues EN SERVICE, hors soi.

    Un detenteur ordinaire ne voit que ceux qui ont pointe. Le chef, lui,
    voit toute son equipe -- c'est _urgence_equipe qui la rend.
    """
    if not _URGENCE_ENABLED:
        return []
    return [n for n in _urgence_store.numeros_en_service(role)
            if str(n) != str(moi)]


def _urgence_equipe(role):
    """Toute l'equipe d'un role, en service ou non. RESERVE AU CHEF.

    Le chef doit voir ceux qui ne sont pas de garde : sinon il ne peut ni
    les retirer, ni savoir qui il a deja nomme.
    """
    if not (_ACCOUNTS_ENABLED and _accounts_ctx is not None):
        return []
    out = []
    for acc in _accounts_ctx.store.equipe(role):
        num = acc.get("numero")
        if not num:
            continue
        out.append({
            "numero": str(num),
            "chef": bool(acc.get("chef")),
            "en_service": _urgence_store.est_en_service(num)
                          if _URGENCE_ENABLED else False,
        })
    return out


async def _urgence_envoyer_etat(ws, numero, erreur=""):
    """Renvoie TOUT ce que l'ecran du joueur doit afficher.

    Un seul message plutot que quatre : role, service, demande en cours,
    signaux visibles et equipe arrivent ensemble. Le client n'a donc
    jamais un ecran a moitie a jour, et rien a reconstituer par
    recoupement -- ce qui est la porte ouverte aux divergences entre ce
    qu'il croit et ce que le serveur sait.
    """
    role = _urgence_role(numero)
    chef = _urgence_est_chef(numero)
    en_service = (_urgence_store.est_en_service(numero)
                  if _URGENCE_ENABLED else False)
    charge = {
        "type": "urgence_etat",
        "role": role,
        "chef": chef,
        "en_service": bool(en_service or (chef and role)),
        "ma_demande": (_urgence_store.ma_demande(numero)
                       if _URGENCE_ENABLED else None),
        "signaux": [],
        "collegues": [],
        "equipe": [],
        "erreur": erreur,
    }
    if role and _URGENCE_ENABLED:
        charge["signaux"] = _urgence_store.visibles(role, numero)
        charge["collegues"] = _urgence_collegues(role, numero)
        if chef:
            charge["equipe"] = _urgence_equipe(role)
    try:
        await ws.send(json.dumps(charge))
    except Exception:
        pass


async def _urgence_notifier(signal):
    """Previent les detenteurs EN SERVICE du role vise.

    Cible, jamais diffuse : un signal medical ne part pas aux agents de
    securite. Et il ne part pas non plus aux medecins hors service --
    c'est tout l'interet du pointage : voir sans etre derange.

    Aucun depot en differe : un joueur absent n'a rien a recevoir a son
    retour, le signal aura expire ou ete traite.
    """
    if not _URGENCE_ENABLED:
        return
    voulu = _UR.ROLE_DESTINATAIRE.get(signal.get("type"))
    for num in _urgence_store.numeros_en_service(voulu):
        nom = _numero_to_pseudo(num)
        if nom is None:
            continue
        await _send_to_name(nom, {
            "type": "urgence_nouvelle",
            "urgence_type": signal.get("type"),
        })


async def _urgence_pousser_etat(numeros):
    """Renvoie l'etat a des joueurs qui n'ont rien demande.

    Necessaire parce que l'etat d'un signal change SANS action de leur
    part : la victime abandonne, un autre secouriste prend la demande, le
    signal expire. Sans cette poussee, leur ecran resterait sur une
    situation qui n'existe plus -- et un secouriste continuerait de voler
    vers un signal mort.
    """
    for num in set(str(n) for n in (numeros or [])):
        nom = _numero_to_pseudo(num)
        if nom is None:
            continue
        for ws_c, info in list(clients.items()):
            if str(info.get("numero")) == num:
                await _urgence_envoyer_etat(ws_c, num)
                break


async def _urgence_handle(ws, msg_type, data):
    """Point d'entree unique des trames urgence_*.

    Comme pour Travail : repartir en branches elif au niveau du routeur
    garantirait qu'une action ajoutee plus tard oublie la verification du
    numero ou le renvoi de l'etat -- un oubli qui ne casse rien de
    visible, il laisse juste un joueur avec un ecran perime.
    """
    if not _URGENCE_ENABLED:
        try:
            await ws.send(json.dumps({
                "type": "urgence_etat", "role": None, "chef": False,
                "en_service": False, "ma_demande": None, "signaux": [],
                "collegues": [], "equipe": [],
                "erreur": "Les urgences sont indisponibles sur ce "
                          "serveur."}))
        except Exception:
            pass
        return

    info = clients.get(ws) or {}
    numero = info.get("numero")
    if not numero:
        await _urgence_envoyer_etat(
            ws, 0, "Votre compte n'est pas relié : action impossible.")
        return
    numero = str(numero)

    erreur = ""
    creee = None
    a_prevenir = []
    role = _urgence_role(numero)
    chef = _urgence_est_chef(numero)
    sid = data.get("id")

    try:
        if msg_type == "urgence_etat":
            pass

        elif msg_type == "urgence_creer":
            creee = _urgence_store.creer(
                numero, data.get("urgence_type"), data.get("position"),
                data.get("texte") or "")

        elif msg_type == "urgence_position":
            sig = _urgence_store.actualiser_position(
                numero, data.get("position"))
            a_prevenir += list(sig.get("preneurs") or [])

        elif msg_type == "urgence_abandonner":
            sig = _urgence_store.abandonner(numero)
            if sig:
                # Prevenir ceux qui etaient en route : sans ca, ils
                # continueraient de voler vers un signal mort.
                a_prevenir += list(sig.get("preneurs") or [])

        elif msg_type == "urgence_service":
            if not role:
                raise _UR.UrgenceError("Vous n'avez pas de rôle d'urgence.")
            if data.get("actif"):
                _UR.valide_prise_service(role, chef)
                _urgence_store.prendre_service(numero, role, chef)
            else:
                if chef:
                    raise _UR.UrgenceError(
                        "Un chef est de service dès qu'il est connecté.")
                # [28/08/2026] Les victimes viennent de quitter_service,
                # qui est le seul a savoir quels signaux il relache.
                # Avant, la liste etait reconstituee depuis visibles() et
                # une cle "auteur" que cette vue ne rend pas : elle ne
                # contenait que des None, et aucune victime n'etait
                # prevenue -- son ecran continuait d'annoncer que
                # quelqu'un venait.
                a_prevenir += _urgence_store.quitter_service(numero)
            # Les collegues voient la liste des presents changer.
            a_prevenir += _urgence_collegues(role, numero)

        elif msg_type == "urgence_prendre":
            sig = _urgence_store.prendre(sid, numero, role)
            a_prevenir.append(sig.get("auteur"))
            a_prevenir += _urgence_collegues(role, numero)

        elif msg_type == "urgence_relacher":
            sig = _urgence_store.relacher(sid, numero)
            a_prevenir.append(sig.get("auteur"))
            a_prevenir += _urgence_collegues(role, numero)

        elif msg_type == "urgence_terminer":
            sig = _urgence_store.clore(sid, numero)
            a_prevenir.append(sig.get("auteur"))
            a_prevenir += list(sig.get("preneurs") or [])

        elif msg_type == "urgence_attribuer":
            a_prevenir += _urgence_attribuer(
                numero, role, chef, data.get("numero"),
                retirer=bool(data.get("retirer")))
            a_prevenir.append(str(data.get("numero") or ""))

        else:
            erreur = "Action inconnue."

    except _UR.UrgenceError as e:
        # Erreur METIER : montrable telle quelle au joueur.
        erreur = str(e)
    except Exception as e:
        # Erreur technique : jamais montree, toujours journalisee.
        _log(f"[URGENCE] {msg_type} KO ({numero}) : {e!r}", ORANGE)
        erreur = "Action impossible pour le moment."

    await _urgence_envoyer_etat(ws, numero, erreur)

    if creee is not None:
        _log(f"[URGENCE] {numero} déclenche « {creee.get('type')} »", BLUE)
        await _urgence_notifier(creee)
    if a_prevenir:
        await _urgence_pousser_etat(a_prevenir)


def _urgence_attribuer(numero_chef, role, chef, numero_cible, retirer=False):
    """Un chef donne ou retire SON role a un joueur, par numero.

    Il n'y a pas de parametre "role a donner" : un chef medical ne fait
    que des medecins. L'introduire lui permettrait de nommer dans l'autre
    corps.

    L'attribution est IMMEDIATE, sans acceptation du destinataire. Ca
    ouvre un oracle d'existence -- un chef peut enumerer les numeros et
    savoir lesquels sont attribues -- mais il n'est ouvert qu'aux deux
    comptes designes a la main par un administrateur. C'est un choix
    assume, ecrit ici pour qu'il ne ressorte pas dans six mois comme une
    faille qu'on croirait avoir manquee.
    """
    if not (_ACCOUNTS_ENABLED and _accounts_ctx is not None):
        raise _UR.UrgenceError("Les comptes sont indisponibles.")
    cible = _UR.valide_numero(numero_cible)
    acc = _accounts_ctx.store.get_by_numero(int(cible))
    if acc is None:
        # Retour franc : sans lui, le chef croirait avoir nomme quelqu'un
        # et son equipe aurait un membre fantome.
        raise _UR.UrgenceError("Aucun joueur ne porte ce numéro.")
    actuel = acc.get("role")
    if retirer:
        _UR.valide_retrait(role, chef, actuel)
        if acc.get("chef"):
            raise _UR.UrgenceError("Un chef ne peut pas être retiré ici.")
        _accounts_ctx.store.set_role(acc["discord_id"], None)
        if _URGENCE_ENABLED:
            # Les victimes dont il relachait le signal doivent etre
            # prevenues : sans ca, leur ecran annonce encore que
            # quelqu'un vient alors que plus personne n'est en route.
            return _urgence_store.quitter_service(cible)
    else:
        _UR.valide_attribution(role, chef, actuel)
        acc_chef = _urgence_fiche(numero_chef) or {}
        _accounts_ctx.store.set_role(
            acc["discord_id"], role, par=acc_chef.get("discord_id"))
    return []


async def _phone_declare_missed(call_id, caller, callee, cause):
    """Declare un appel non abouti : notifie les deux parties et depose
    l'appel manque en differe si l'appele est hors ligne.

    [MISSED 06/08/2026] Entonnoir UNIQUE, appele par _ring_timeout (les
    45 s sont ecoulees) ET par phone_call_hangup (l'appelant abandonne
    apres au moins PHONE_MISSED_MIN_S). Ecrire cette logique deux fois,
    c'est se garantir qu'un troisieme chemin ajoute plus tard oubliera le
    depot differe -- sans que rien ne casse de visible : l'appele ne
    saurait simplement jamais qu'on l'a appele.

    'cause' distingue "timeout" (personne n'a decroche) de "abandon"
    (l'appelant a raccroche). Les deux ne racontent pas la meme chose a
    l'ecran, et sans ce champ l'historique melangerait les deux.
    """
    _phone_log_event("missed", call_id, caller=caller, callee=callee,
                     cause=cause)
    _phone_clear_call(call_id)
    # [RP 04/08/2026] Numeros seuls, plus de pseudos.
    missed_msg = {"type": "phone_call_missed", "call_id": call_id,
                  "caller_numero": _numero_of_name(caller),
                  "callee_numero": _numero_of_name(callee),
                  "cause": cause}
    await _send_to_name(caller, missed_msg)
    await _send_to_name(callee, missed_msg)
    # [QUEUE 03/08/2026] Appele HORS LIGNE : il n'a rien recu, la trace
    # n'existerait nulle part. On la depose en differe. ~100 octets : les
    # appels ne consomment pas de quota. Un appele CONNECTE a deja recu
    # missed_msg, donc rien a deposer -- sinon il aurait la ligne en double.
    if _QUEUE_ENABLED and _find_ws_by_name(callee) is None:
        num_callee = _pseudo_to_numero(callee)
        if num_callee is not None:
            _queue_depot(num_callee, _K_MISSED, caller, "")


async def _ring_timeout(call_id: str):
    """Timer de sonnerie : attend PHONE_RING_TIMEOUT_S secondes ; si
    l'appel est toujours en 'ringing' a l'expiration, il devient un
    appel non abouti. On notifie les deux parties (phone_call_missed)
    puis on purge la table.

    Annule par _phone_clear_call() des que l'appel est decroche, refuse
    ou raccroche -> dans ce cas la CancelledError sort proprement."""
    try:
        await asyncio.sleep(PHONE_RING_TIMEOUT_S)
    except asyncio.CancelledError:
        # Appel decroche / refuse / raccroche avant la fin : rien a faire.
        return
    call = active_calls.get(call_id)
    if call is None or call["state"] != "ringing":
        return
    caller, callee = call["caller"], call["callee"]
    _log(f"[PHONE] Appel non abouti : {caller} -> {callee} "
         f"(pas de reponse en {int(PHONE_RING_TIMEOUT_S)}s)", ORANGE)
    await _phone_declare_missed(call_id, caller, callee, "timeout")


async def _phone_drop_calls_for(name: str, reason: str):
    """Coupe tous les appels (ringing ou active) impliquant ce joueur.
    Appele quand le joueur se deconnecte ou timeout : l'autre partie
    recoit phone_call_ended pour revenir a l'etat repos.
    reason : 'peer_disconnect' (WS ferme) ou 'peer_timeout' (silence)."""
    # Copie de la liste : on modifie active_calls pendant l'iteration.
    concerned = [
        (cid, call) for cid, call in list(active_calls.items())
        if call["caller"] == name or call["callee"] == name
    ]
    for call_id, call in concerned:
        caller, callee = call["caller"], call["callee"]
        # L'autre partie = celle qui n'est pas 'name'.
        other = callee if caller == name else caller
        _log(f"[PHONE] Appel coupe ({reason}) : {caller} <-> {callee} "
             f"(declencheur : {name})", ORANGE)
        _phone_log_event("ended", call_id, caller=caller, callee=callee,
                         reason=reason, trigger=name)
        _phone_clear_call(call_id)
        await _send_to_name(other, {
            "type": "phone_call_ended",
            "call_id": call_id,
            "reason": reason,
        })


# ─────────────────────────────────────────────
#  Session admin (port 8888 + auth_admin)
# ─────────────────────────────────────────────

async def _admin_session(ws):
    """Boucle de session admin (apres auth_admin reussi)."""
    admins[ws] = {"connected_at": time.time()}
    _log(f"ADMIN : connexion ({len(admins)} admin(s) connecte(s))", GREEN)
    try:
        # Welcome admin : etat complet
        players_state = []
        for w, info in clients.items():
            players_state.append({
                "name": info["name"],
                "pos": info.get("pos"),
                "channel": info.get("channel"),
                "profile": info.get("assigned_profile"),
                "helmet_on": info.get("helmet_on", False),
                "prox_short": info.get("prox_short", False),
                "sc_online": info.get("sc_online", True),
            })
        # [P5 / 07/09/2026] Le token serveur est de nouveau envoye ici.
        #
        # Il avait ete retire pour ne pas le faire circuler dans chaque
        # poussee admin, et le commentaire renvoyait a une commande
        # `get_server_token` "a ajouter si besoin" -- jamais ecrite.
        # Resultat : l'interface affichait "(non recu)" en permanence,
        # ce qui ressemblait a une panne de transmission alors que
        # c'etait un choix.
        #
        # Le risque etait surestime. L'admin est deja authentifie par son
        # propre jeton, il peut deja MODIFIER ce mot de passe (donc en
        # imposer un qu'il connait), et le canal est le meme wss:// qui
        # transporte son jeton a la connexion. Le lire ne lui donne rien
        # de plus que ce qu'il pouvait deja faire.
        #
        # Ce qui reste vrai de l'intention : le secret n'a pas a
        # s'afficher en clair par defaut. C'est traite cote admin, par le
        # meme oeil que l'IP et le jeton -- pas en amputant la donnee.
        await ws.send(json.dumps({
            "type": "admin_welcome",
            "channels": list(_channels),
            # Envoie les dicts complets aux admins (avec permissions).
            # Les clients normaux recoivent juste les noms via welcome.
            "profiles": [dict(p) for p in _profiles if isinstance(p, dict)],
            "players": players_state,
            "anonymous_mode": _anonymous_mode,
            "server_token": SERVER_TOKEN,
        }))

        # Boucle commandes
        async for raw in ws:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            cmd = data.get("cmd")
            req_id = data.get("req_id")  # optionnel, echo dans la reponse
            ok, reason = await _admin_handle_cmd(ws, cmd, data)
            try:
                await ws.send(json.dumps({
                    "type": "admin_response",
                    "req_id": req_id,
                    "cmd": cmd,
                    "ok": ok,
                    "reason": reason,
                }))
            except Exception:
                pass

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        admins.pop(ws, None)
        _logs_verrous.pop(ws, None)
        _log(f"ADMIN : deconnexion ({len(admins)} admin(s) connecte(s))", ORANGE)


# ======================================================================
#  [LOGS ADMIN 21/09/2026] Telechargement des journaux depuis l'admin
# ======================================================================
#
# Remplace le va-et-vient scp / recuperer_logs_joueurs.ps1 : l'admin liste
# les fichiers de trois dossiers et les rapatrie par sa propre connexion.
# Utile surtout a un hebergeur tiers, qui n'a ni scp ni le script.
#
# Securite : l'admin designe un fichier par (source, nom). Le nom n'est
# JAMAIS utilise pour construire un chemin arbitraire : il doit figurer
# tel quel dans le listing du dossier de cette source. Pas de "..", pas
# de sous-dossier, pas de lien qui sortirait du dossier.

# Taille d'un morceau, en octets BRUTS. Encode en base64 (+33 %) dans du
# JSON, il doit tenir sous le max_size par defaut de websockets (1 Mio)
# cote admin. 256 Kio laissent une marge confortable.
_LOGS_MORCEAU = 256 * 1024
# Au-dela, on ne liste plus : l'admin veut les journaux RECENTS, et un
# dossier de plusieurs mois ferait une liste illisible.
_LOGS_MAX_PAR_SOURCE = 150


def _logs_sources() -> dict:
    """{source: (dossier, motif)}. Recalcule a chaque appel.

    Le dossier des journaux positions est celui ou CE processus ecrit
    reellement : /var/log/... sur le VPS, le repli local chez un
    hebergeur Windows qui n'a pas de /var/log.
    """
    pos_dir = _POS_LOG_DIR
    try:
        if _debug_log_actual_path is not None:
            pos_dir = Path(_debug_log_actual_path).parent
    except Exception:
        pass
    return {
        "joueurs":   (_JOUEUR_LOG_DIR, "*.gz"),
        "positions": (pos_dir, "*.log"),
        "audio":     (Path("/var/log/circusvoip-audio"), "*.log"),
    }


def _logs_lister() -> list:
    """Fichiers disponibles, du plus recent au plus ancien, par source."""
    out = []
    for source, (dossier, motif) in _logs_sources().items():
        try:
            fichiers = [f for f in dossier.glob(motif) if f.is_file()]
        except Exception:
            fichiers = []
        fichiers.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        for f in fichiers[:_LOGS_MAX_PAR_SOURCE]:
            try:
                st = f.stat()
                out.append({"source": source, "nom": f.name,
                            "taille": st.st_size, "mtime": st.st_mtime})
            except Exception:
                pass
    return out


def _logs_resoudre(source, nom):
    """Chemin du fichier demande, ou None s'il n'est pas legitime."""
    src = _logs_sources().get(str(source or ""))
    nom = str(nom or "")
    if src is None or not nom or "/" in nom or "\\" in nom or nom in (".", ".."):
        return None
    dossier, motif = src
    chemin = dossier / nom
    try:
        if (chemin.is_file() and not chemin.is_symlink()
                and chemin.resolve().parent == dossier.resolve()
                and chemin.match(motif)):
            return chemin
    except Exception:
        pass
    return None


def _logs_lire_morceau(chemin, debut, taille):
    with open(chemin, "rb") as f:
        f.seek(debut)
        return f.read(taille)


async def _logs_envoyer(ws, req, source, nom):
    """Envoie un fichier par morceaux. Tache de fond : l'admin garde la
    main pendant le transfert, et la boucle n'est jamais bloquee -- la
    lecture disque passe par un thread.

    Un verrou par admin serialise ses telechargements : demander dix
    fichiers d'un coup ne lance pas dix lectures paralleles qui se
    disputeraient le disque et la bande passante de la VOIP.
    """
    import base64 as _b64
    verrou = _logs_verrous.setdefault(ws, asyncio.Lock())
    async with verrou:
        chemin = _logs_resoudre(source, nom)
        if chemin is None:
            try:
                await ws.send(json.dumps({
                    "type": "logs_fin", "req": req, "ok": False,
                    "raison": "fichier introuvable ou refuse"}))
            except Exception:
                pass
            return
        try:
            # Taille FIGEE au depart : le journal positions en cours
            # d'ecriture grossit pendant le transfert, et un total qui
            # bouge ferait une barre de progression fausse.
            taille = chemin.stat().st_size
            total = max(1, -(-taille // _LOGS_MORCEAU))
            for i in range(total):
                data = await asyncio.to_thread(
                    _logs_lire_morceau, chemin, i * _LOGS_MORCEAU,
                    min(_LOGS_MORCEAU, taille - i * _LOGS_MORCEAU))
                await ws.send(json.dumps({
                    "type": "logs_morceau", "req": req, "index": i,
                    "total": total,
                    "data": _b64.b64encode(data).decode("ascii")}))
            await ws.send(json.dumps({
                "type": "logs_fin", "req": req, "ok": True,
                "taille": taille}))
            _log(f"ADMIN : journal telecharge {source}/{nom} "
                 f"({taille // 1024} Ko)", BLUE)
        except Exception as e:
            try:
                await ws.send(json.dumps({
                    "type": "logs_fin", "req": req, "ok": False,
                    "raison": f"{type(e).__name__}"}))
            except Exception:
                pass


_logs_verrous: dict = {}


async def _admin_handle_cmd(ws, cmd: str, data: dict) -> tuple:
    """Dispatch une commande admin. Retourne (ok: bool, reason: str)."""
    try:
        # [DISCORD 30/07/2026] Annuaire -- ADMIN UNIQUEMENT. On n'arrive
        # ici qu'apres auth_admin reussi (cf _admin_session), donc pas de
        # controle supplementaire a faire. C'est la SEULE facon de
        # consulter l'annuaire : aucun equivalent n'existe cote joueur.
        if cmd == "annuaire_list":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            try:
                entries = _accounts_ctx.store.list_accounts()
            except Exception as e:
                return (False, f"lecture annuaire : {e}")
            # Envoi separe : admin_response ne transporte que (ok, reason).
            await ws.send(json.dumps({
                "type": "annuaire_list",
                "entries": entries,
            }))
            return (True, "")

        if cmd == "annuaire_delete":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            did = str(data.get("discord_id", ""))
            if not did:
                return (False, "identifiant manquant")
            try:
                supprime = _accounts_ctx.store.delete(did)
            except Exception as e:
                return (False, f"suppression : {e}")
            if not supprime:
                return (False, "fiche introuvable")
            _log(f"ADMIN : fiche annuaire supprimee ({did})", ORANGE)
            # On repousse la liste : l'admin voit le resultat sans avoir
            # a recliquer, et sa vue ne peut pas diverger du serveur.
            try:
                await ws.send(json.dumps({
                    "type": "annuaire_list",
                    "entries": _accounts_ctx.store.list_accounts(),
                }))
            except Exception:
                pass
            return (True, "")

        # --- Bannissements (compte Discord) --------------------------
        #
        # [BANS 22/09/2026] Le ban est porte par AccountStore (persiste,
        # survit a la suppression de la fiche) et verifie a la liaison ET
        # a chaque connexion (circusvoip_accounts_ws). Ici : poser, lever,
        # lister -- et expulser tout de suite un banni connecte, sinon il
        # resterait en jeu jusqu'a sa prochaine deconnexion.
        if cmd == "bans_list":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            await ws.send(json.dumps({"type": "bans_list",
                                      "bans": _accounts_ctx.store.bans()}))
            return (True, "")

        if cmd == "ban_account":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            did = str(data.get("discord_id", ""))
            if not did:
                return (False, "identifiant manquant")
            entree = _accounts_ctx.store.ban(did, data.get("raison", ""))
            if entree is None:
                return (False, "compte introuvable")
            _log(f"ADMIN : ban {entree.get('pseudo') or '?'} "
                 f"({entree.get('numero')}, discord {did})"
                 + (f" motif : {entree['raison']}" if entree.get("raison")
                    else ""), ORANGE)
            num = entree.get("numero")
            for ws_c, info in list(clients.items()):
                if num is not None and info.get("numero") == num:
                    try:
                        from circusvoip_accounts_ws import _message_ban
                        await ws_c.send(json.dumps({
                            "type": "account_error", "reason": "account_banned",
                            "message": _message_ban(entree)}))
                    except Exception:
                        pass
                    try:
                        await ws_c.close(code=1008, reason="account_banned")
                    except Exception:
                        pass
                    _log(f"ADMIN : {info.get('name')} expulse (banni)",
                         ORANGE)
            await _broadcast_admins(json.dumps({
                "type": "bans_list", "bans": _accounts_ctx.store.bans()}))
            return (True, "")

        if cmd == "unban_account":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            did = str(data.get("discord_id", ""))
            if not _accounts_ctx.store.unban(did):
                return (False, "ce compte n'est pas banni")
            _log(f"ADMIN : ban leve (discord {did})", ORANGE)
            await _broadcast_admins(json.dumps({
                "type": "bans_list", "bans": _accounts_ctx.store.bans()}))
            return (True, "")

        # --- Travail : moderation -----------------------------------
        #
        # [MODERATION 21/09/2026] Meme dispositif que les annonces. Une
        # mission PRISE peut aussi etre retiree : l'executant perd son
        # bandeau de mission en cours a la poussee d'etat qui suit.
        if cmd == "travail_admin_list":
            if not _TRAVAIL_ENABLED:
                return (False, "app Travail desactivee sur ce serveur")
            await ws.send(json.dumps({
                "type": "travail_admin",
                "missions": _travail_liste_admin(),
            }))
            return (True, "")

        if cmd == "travail_admin_retirer":
            if not _TRAVAIL_ENABLED:
                return (False, "app Travail desactivee sur ce serveur")
            mid = str(data.get("id", ""))
            if not mid:
                return (False, "identifiant manquant")
            m = _travail_retirer_admin(mid)
            if m is None:
                return (False, "mission introuvable (deja retiree ?)")
            _log(f"ADMIN : mission {mid} retiree (auteur {m.get('auteur')}"
                 + (f", prise par {m.get('executant')}"
                    if m.get("executant") else "") + ")", ORANGE)
            # Tous ceux dont l'ecran montrait la mission : le metier
            # recherche, l'auteur, et l'executant s'il y en avait un.
            cibles = _travail_destinataires_de(m)
            if m.get("executant"):
                cibles.append(m["executant"])
            try:
                await _travail_pousser_etat(cibles)
            except Exception as e:
                _log(f"[TRAVAIL] poussee d'etat KO : {e!r}", ORANGE)
            await _travail_pousser_admins()
            return (True, "")

        # --- Annonces : moderation ----------------------------------
        #
        # [ANNONCES 21/09/2026] Premier espace public en texte libre du
        # projet : il faut pouvoir retirer une annonce sans attendre son
        # expiration. L'admin voit l'AUTEUR (numero + pseudo), y compris
        # d'une annonce publiee sans numero -- c'est tout l'objet de la
        # moderation.
        if cmd == "annonces_admin_list":
            if not _ANNONCES_ENABLED:
                return (False, "annonces desactivees sur ce serveur")
            await ws.send(json.dumps({
                "type": "annonces_admin",
                "annonces": _annonces_liste_admin(),
            }))
            return (True, "")

        if cmd == "annonces_admin_retirer":
            if not _ANNONCES_ENABLED:
                return (False, "annonces desactivees sur ce serveur")
            aid = str(data.get("id", ""))
            if not aid:
                return (False, "identifiant manquant")
            a = _annonces_store.retirer_admin(aid)
            if a is None:
                return (False, "annonce introuvable (deja retiree ?)")
            _log(f"ADMIN : annonce {aid} retiree (auteur {a.get('auteur')})",
                 ORANGE)
            await _annonces_pousser_tous()
            await _annonces_pousser_admins()
            return (True, "")

        # --- Urgence : designation des chefs -------------------------
        #
        # [URGENCE 15/08/2026] Les chefs sont nommes ICI, et nulle part
        # ailleurs. Un chef peut distribuer son role, mais pas en creer
        # un autre : sinon le controle se perdrait en deux sauts.
        #
        # C'est aussi le chemin critique du dispositif. Sans premier
        # chef, personne ne peut distribuer de role, donc personne n'est
        # en service, donc toute demande est refusee.

        if cmd == "urgence_chefs":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            if not _URGENCE_ENABLED:
                return (False, "urgences desactivees sur ce serveur")
            try:
                chefs = _accounts_ctx.store.chefs()
            except Exception as e:
                return (False, f"lecture chefs : {e}")
            # Envoi separe, comme annuaire_list : admin_response ne
            # transporte que (ok, reason).
            await ws.send(json.dumps({
                "type": "urgence_chefs",
                "chefs": {
                    role: {
                        "discord_id": acc.get("discord_id"),
                        "pseudo": acc.get("pseudo"),
                        "numero": acc.get("numero"),
                    } for role, acc in chefs.items()
                },
                "roles": list(_UR.ROLES),
                "libelles": dict(_UR.LIBELLES_CHEF),
            }))
            return (True, "")

        if cmd == "urgence_set_chef":
            if not _ACCOUNTS_ENABLED:
                return (False, "comptes desactives sur ce serveur")
            if not _URGENCE_ENABLED:
                return (False, "urgences desactivees sur ce serveur")
            role = str(data.get("role", ""))
            did = data.get("discord_id")
            # discord_id vide = destitution sans remplacement. Sans cette
            # possibilite, le seul moyen de retirer un chef serait d'en
            # nommer un autre.
            did = str(did) if did else None
            try:
                _UR.valide_role(role)
            except Exception as e:
                return (False, str(e))
            try:
                _res_chef = _accounts_ctx.store.set_chef(did, role)
            except Exception as e:
                return (False, f"designation : {e}")

            # [28/08/2026] L'ANCIEN chef quitte le service.
            #
            # set_chef lui a deja retire son role dans l'annuaire, qui est
            # sur disque. Mais le registre de service vit en RAM : sans ce
            # retrait, il resterait compte parmi les disponibles, et
            # quelqu_un_dispo() autoriserait une victime a declencher une
            # balise que plus personne ne recevrait.
            #
            # Trois populations sont a prevenir, pas une :
            #   - l'ancien chef, dont l'ecran garde ses onglets de chef
            #     jusqu'a ce qu'un etat lui arrive ;
            #   - les victimes dont il relachait le signal, sinon leur
            #     ecran annonce encore que quelqu'un vient ;
            #   - rien pour un ancien chef DECONNECTE : il n'est ni en
            #     service ni joignable, et il reviendra sans role ni
            #     drapeau puisque l'annuaire est deja a jour.
            try:
                if _URGENCE_ENABLED:
                    _a_prevenir_chef = []
                    for _anc in (_res_chef or {}).get("_anciens") or []:
                        _num_anc = _anc.get("numero")
                        if not _num_anc:
                            continue
                        _a_prevenir_chef += _urgence_store.quitter_service(
                            _num_anc)
                        _a_prevenir_chef.append(str(_num_anc))
                        # Les collegues restes en service, sinon la
                        # demande que l'ancien chef vient de relacher
                        # resterait affichee comme PRISE dans leur liste
                        # et personne ne la reprendrait. Meme raison que
                        # dans le chemin "je quitte mon service".
                        _a_prevenir_chef += _urgence_collegues(
                            role, _num_anc)
                    if _a_prevenir_chef:
                        await _urgence_pousser_etat(_a_prevenir_chef)
            except Exception as e:
                _log(f"[URGENCE] retrait de l'ancien chef KO : {e!r}",
                     ORANGE)

            # Le nouveau chef est en service DE FAIT, mais seulement s'il
            # est connecte : le registre de service vit en RAM et suit la
            # connexion.
            try:
                if did and _URGENCE_ENABLED:
                    acc = _accounts_ctx.store.get_by_discord_id(did)
                    num = (acc or {}).get("numero")
                    if num and any(str(i.get("numero")) == str(num)
                                   for i in clients.values()):
                        _urgence_store.prendre_service(num, role, True)
                        await _urgence_pousser_etat([num])
            except Exception as e:
                _log(f"[URGENCE] mise en service du chef KO : {e!r}",
                     ORANGE)

            _log(f"ADMIN : chef {role} = {did or '(aucun)'}", ORANGE)
            try:
                chefs = _accounts_ctx.store.chefs()
                await ws.send(json.dumps({
                    "type": "urgence_chefs",
                    "chefs": {
                        r: {
                            "discord_id": a.get("discord_id"),
                            "pseudo": a.get("pseudo"),
                            "numero": a.get("numero"),
                        } for r, a in chefs.items()
                    },
                    "roles": list(_UR.ROLES),
                    "libelles": dict(_UR.LIBELLES_CHEF),
                }))
            except Exception:
                pass
            return (True, "")

        if cmd == "add_channel":
            ok = add_channel(data.get("name", ""))
            return (ok, "" if ok else "nom invalide ou deja existant")
        if cmd == "rename_channel":
            ok = rename_channel(data.get("old", ""), data.get("new", ""))
            return (ok, "" if ok else "renommage refuse")
        if cmd == "remove_channel":
            ok = remove_channel(data.get("name", ""))
            return (ok, "" if ok else "canal introuvable")
        if cmd == "add_profile":
            ok = add_profile(data.get("name", ""))
            return (ok, "" if ok else "nom invalide ou deja existant")
        if cmd == "rename_profile":
            ok = rename_profile(data.get("old", ""), data.get("new", ""))
            return (ok, "" if ok else "renommage refuse")
        if cmd == "remove_profile":
            ok = remove_profile(data.get("name", ""))
            return (ok, "" if ok else "profil introuvable")
        if cmd == "assign_profile":
            ok = assign_profile(data.get("player", ""),
                                data.get("profile"))
            return (ok, "" if ok else "joueur introuvable ou profil invalide")
        if cmd == "set_profile_permission":
            # v0.2 alpha 035 : admin modifie une permission d'un profil.
            # Payload : {profile: str, perm_key: str, value: bool}.
            # Verifie que la perm est connue, met a jour, sauve,
            # broadcast aux admins (profiles_list complet) et push
            # my_profile aux clients qui ont ce profil (pour effet
            # immediat cote UI).
            profile_name = (data.get("profile") or "").strip()
            perm_key     = (data.get("perm_key") or "").strip()
            value        = bool(data.get("value", False))
            if perm_key not in _PROFILE_PERM_DEFAULTS:
                return (False, f"permission inconnue : {perm_key}")
            p = _profile_find(profile_name)
            if p is None:
                return (False, "profil introuvable")
            p[perm_key] = value
            _save_profiles()
            _log(
                f"Profil '{profile_name}' : {perm_key} = {value}",
                BLUE
            )
            # Broadcast profiles_list (admins recoivent full dict, clients
            # juste les noms qu'ils avaient deja)
            _broadcast_profiles_list_threadsafe()
            # Push my_profile aux clients qui ont ce profil assigne, pour
            # qu'ils mettent leur UI a jour immediatement (afficher/cacher
            # le bouton soundboard sans attendre une reconnexion).
            async def _push_my_profile_updates():
                for ws_, info_ in list(clients.items()):
                    if info_.get("assigned_profile") == profile_name:
                        try:
                            await ws_.send(json.dumps(
                                _build_my_profile_msg(profile_name)
                            ))
                        except Exception:
                            pass
            try:
                await _push_my_profile_updates()
            except Exception:
                pass
            return (True, "")
        if cmd == "set_anonymous_mode":
            target = bool(data.get("active", False))
            global _anonymous_mode
            if _anonymous_mode != target:
                toggle_anonymous_mode()
            return (True, "")
        if cmd == "kick_player":
            pname = data.get("name", "")
            target_ws = None
            for w, info in clients.items():
                if info.get("name") == pname:
                    target_ws = w
                    break
            if target_ws is None:
                return (False, "joueur introuvable")
            try:
                await target_ws.close(code=1008, reason="kicked_by_admin")
            except Exception:
                pass
            _log(f"ADMIN : kick {pname}", ORANGE)
            return (True, "")
        # --- Journaux : liste et telechargement ----------------------
        if cmd == "logs_list":
            await ws.send(json.dumps({"type": "logs_list",
                                      "fichiers": _logs_lister()}))
            return (True, "")

        if cmd == "logs_get":
            req = str(data.get("req") or "")
            if not req:
                return (False, "identifiant de demande manquant")
            asyncio.create_task(_logs_envoyer(
                ws, req, data.get("source"), data.get("nom")))
            return (True, "")

        if cmd == "restart_server":
            # [ADMIN 07/09/2026] Redemarrage demande depuis l'interface.
            #
            # Le serveur ne se relance pas lui-meme : il SORT, et
            # systemd le relance -- l'unite porte Restart=always et
            # RestartSec=5 (cf. INSTALL_SERVEUR.md). C'est ce qui permet
            # d'offrir "redemarrer" sans agent supplementaire sur le VPS,
            # sans regle sudoers et sans port ouvert de plus.
            #
            # Consequence a assumer : on ne peut PAS offrir "arreter"
            # par ce chemin, systemd relancerait aussitot. Et
            # "demarrer" est impossible par construction -- l'admin
            # parle au serveur VIA le serveur.
            #
            # Delai avant la sortie : le temps que l'avis parvienne aux
            # joueurs ET que la reponse admin parte. Couper d'abord
            # laisserait tout le monde devant une deconnexion sans
            # explication.
            if not _loop:
                return (False, "boucle indisponible")
            _log("ADMIN : redemarrage demande", ORANGE)
            try:
                await _broadcast_all(json.dumps({
                    "type": "server_restart",
                    "delai": _RESTART_DELAI_S,
                }))
            except Exception:
                pass

            async def _sortir():
                await asyncio.sleep(_RESTART_DELAI_S)
                _log("ADMIN : redemarrage, sortie du processus", ORANGE)
                try:
                    global _debug_log_fp
                    if _debug_log_fp:
                        _debug_log_fp.flush()
                        _debug_log_fp.close()
                        _debug_log_fp = None
                except Exception:
                    pass
                # os._exit et non sys.exit : on veut sortir MEME si un
                # thread non-daemon traine, sinon systemd attendrait son
                # timeout avant de relancer. Le journal est deja ferme
                # au-dessus, rien n'est perdu.
                os._exit(0)

            asyncio.ensure_future(_sortir())
            return (True, "")
        if cmd == "set_server_token":
            new_t = data.get("token", "").strip()
            if not new_t:
                return (False, "token vide")
            global SERVER_TOKEN
            try:
                set_password(new_t)
                SERVER_TOKEN = new_t
                # [CORRECTIF 08/09/2026] _AccountsContext garde SA PROPRE
                # copie du token, recue une fois a la construction. Sans
                # cette ligne, changer le mot de passe depuis l'admin
                # laissait la liaison Discord comparer a l'ANCIENNE
                # valeur : le nouveau mot de passe etait refuse avec
                # "Token serveur invalide", et l'ancien -- qu'on croyait
                # revoque -- continuait de marcher.
                #
                # Une donnee en double dont une seule copie bougeait. La
                # remettre a jour ici est le minimum ; a terme, le
                # contexte devrait lire le token plutot que le copier.
                try:
                    if _accounts_ctx is not None:
                        _accounts_ctx.server_token = new_t
                except Exception as e:
                    _log(f"ADMIN : contexte comptes non synchronise : {e!r}",
                         ORANGE)
                # [P5] On log uniquement le fait qu'il a change, pas la valeur.
                _log(f"ADMIN : token serveur change ({_masked(new_t)})", BLUE)
                # [08/09/2026] Repousser la NOUVELLE valeur aux admins.
                # Sans ca, le token n'etait envoye que dans admin_welcome :
                # apres une modification, l'interface continuait d'afficher
                # l'ancienne valeur jusqu'a la reconnexion -- on croyait la
                # modification perdue alors qu'elle avait bien eu lieu.
                await _broadcast_admins(json.dumps({
                    "type": "server_token",
                    "server_token": SERVER_TOKEN,
                }))
                return (True, "")
            except Exception as e:
                return (False, f"echec : {e}")
        if cmd == "set_admin_token":
            new_t = data.get("token", "").strip()
            if not new_t:
                return (False, "token vide")
            ok = _save_admin_token(new_t)
            if ok:
                _log(f"ADMIN : token admin change ({_masked(new_t)})", BLUE)
            return (ok, "" if ok else "echec sauvegarde")
        return (False, f"commande inconnue : {cmd}")
    except Exception as e:
        return (False, f"exception : {e}")


async def handler(ws):
    name = "?"

    # [P3] Recuperer l'IP pour le suivi des echecs d'auth et le ban.
    peer_ip = "?"
    try:
        peer_ip = ws.remote_address[0] if ws.remote_address else "?"
    except Exception:
        pass
    # Refus immediat si l'IP est dans le ban-list
    if _check_auth_ban(peer_ip):
        _log(f"REFUSE : IP {peer_ip} bannie temporairement", ORANGE)
        try:
            await ws.close(code=1008, reason="banned")
        except Exception:
            pass
        return

    try:
        async for raw in ws:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = data.get("type")

            # [OBS1] Entrant : tous les messages joueurs, avec le detail
            # des "pos" (le flux dominant : plusieurs envois par seconde
            # et par joueur, contre quelques evenements pour le reste).
            try:
                _sz = len(raw.encode("utf-8")) if isinstance(raw, str) else len(raw)
            except Exception:
                _sz = 0
            _pstats.bytes_in += _sz
            _pstats.msgs_in  += 1
            if msg_type == "pos":
                _pstats.bytes_in_pos += _sz
                _pstats.msgs_in_pos  += 1

            # [P5 - rate limiting] Pour les clients DEJA authentifies, on
            # applique un quota de messages. Le tout premier message
            # (join/auth_admin) n'est pas limite ici : il est deja couvert
            # par le lockout brute-force par IP plus bas.
            # === Stats debug crackling (25/05/2026) ===
            # Avant : drop silencieux. Maintenant : compteur + log "premier
            # drop" avec throttle 30s par client. Permet de detecter qu'un
            # client floode et que le serveur jette ses messages (typique
            # OCR a haute frequence si client mal configure).
            if ws in clients:
                if not _msg_rate.allow(ws):
                    # Quota depasse : on jette ce message. On ne FERME PAS
                    # la connexion - un pic ponctuel ne doit pas kicker un
                    # joueur legitime, juste ignorer le surplus.
                    client_name = clients.get(ws, {}).get("name", "?")
                    _pos_rate_limit_drops_by_name[client_name] = (
                        _pos_rate_limit_drops_by_name.get(client_name, 0) + 1
                    )
                    now_log = time.monotonic()
                    last_logged = _pos_rate_limit_first_drop_logged.get(
                        client_name, 0.0
                    )
                    if (now_log - last_logged) >= 30.0:
                        _debug_log(
                            f"[RATE LIMIT POS] message jete de {client_name!r} "
                            f"(total drops: "
                            f"{_pos_rate_limit_drops_by_name[client_name]}, "
                            f"rate={_msg_rate.rate}, burst={_msg_rate.burst})"
                        )
                        _pos_rate_limit_first_drop_logged[client_name] = now_log
                    continue

            # Premier message : on distingue connexion admin vs joueur.
            if msg_type == "auth_admin":
                token = data.get("token", "")
                # [P1] compare_digest = comparaison en temps constant.
                if not secrets.compare_digest(token, ADMIN_TOKEN):
                    _record_auth_failure(peer_ip)
                    _log(f"REFUSE admin : token invalide (ip: {peer_ip})", RED)
                    try:
                        await ws.send(json.dumps({
                            "type": "error",
                            "reason": "invalid_admin_token",
                            "message": "Token admin invalide"
                        }))
                    except Exception:
                        pass
                    await ws.close(code=1008, reason="invalid_admin_token")
                    return
                _record_auth_success(peer_ip)
                # Auth OK : delegue a la boucle admin et termine le handler
                # apres deconnexion (l'admin n'est pas un joueur).
                await _admin_session(ws)
                return

            # [DISCORD 30/07/2026] Messages de compte : traites AVANT le
            # join, puisque c'est ainsi qu'on obtient le jeton local qu'il
            # faudra presenter au join. Le token serveur est verifie a
            # l'interieur du handler (cf circusvoip_accounts_ws).
            if _ACCOUNTS_ENABLED and msg_type in _ACCOUNT_TYPES:
                _out = _accounts_handle(msg_type, data, _accounts_ctx, peer_ip)
                if _out is not None:
                    try:
                        await ws.send(json.dumps(_out))
                    except Exception:
                        pass
                continue

            if msg_type == "join":
                # [P1] Verifier le token en temps constant
                token = data.get("token", "")
                if not secrets.compare_digest(token, SERVER_TOKEN):
                    _record_auth_failure(peer_ip)
                    _log(f"REFUSE : token invalide "
                         f"(client: {data.get('name', '?')}, ip: {peer_ip})", RED)
                    try:
                        await ws.send(json.dumps({
                            "type": "error",
                            "reason": "invalid_token",
                            "message": "Token invalide"
                        }))
                    except Exception:
                        pass
                    await ws.close(code=1008, reason="invalid_token")
                    return

                # [P2] Cap du nombre de clients. On refuse avec un code
                # WebSocket explicite si le serveur est plein.
                if len(clients) >= MAX_CLIENTS:
                    _log(f"REFUSE : serveur plein ({MAX_CLIENTS} clients) - "
                         f"ip {peer_ip}", ORANGE)
                    try:
                        await ws.send(json.dumps({
                            "type": "error",
                            "reason": "server_full",
                            "message": "Serveur plein"
                        }))
                    except Exception:
                        pass
                    await ws.close(code=1013, reason="server_full")
                    return

                _record_auth_success(peer_ip)

                # [DISCORD 30/07/2026] Identite par le jeton local. Le
                # pseudo retenu est celui de la FICHE, jamais celui
                # annonce par le client : sinon il suffirait d'editer sa
                # config locale pour se presenter sous le nom d'un autre.
                _account = None
                if _ACCOUNTS_ENABLED:
                    _account, _acc_err = _accounts_auth_join(data, _accounts_ctx)
                    if _account is None and REQUIRE_ACCOUNT:
                        _log(f"REFUSE : {_acc_err['reason']} (ip: {peer_ip})", RED)
                        try:
                            await ws.send(json.dumps(_acc_err))
                        except Exception:
                            pass
                        await ws.close(code=1008, reason=_acc_err["reason"])
                        return

                if _account:
                    name = _account["pseudo"]
                else:
                    name = data.get("name", f"Player_{len(clients)+1}")

                # [P4 - auth partagee] Genere un ticket court pour ce
                # joueur. Le client le recevra dans le welcome et devra le
                # presenter au serveur audio. Sans ce ticket, le serveur
                # audio refusera la connexion.
                audio_ticket = secrets.token_hex(16)

                # Canal initial : celui demande par le client si valide, sinon None.
                requested_ch = data.get("channel")
                if requested_ch in _channels:
                    initial_channel = requested_ch
                else:
                    initial_channel = None
                clients[ws] = {
                    "name": name,
                    # [QUEUE 03/08/2026] Numero memorise a la connexion.
                    # _pseudo_to_numero() parcourt TOUT l'annuaire a chaque
                    # appel ; il etait deja invoque a chaque message et a
                    # chaque appel entrant, et la file differee l'aurait
                    # sollicite davantage. Le numero ne change pas en cours
                    # de session : on le lit une fois.
                    "numero": (_account or {}).get("numero"),
                    "pos": None,
                    "last_seen": time.time(),
                    "helmet_on": False,
                    "channel": initial_channel,
                    "assigned_profile": None,
                    "prox_short": False,
                    "audio_ticket": audio_ticket,
                }
                # [P4] Enregistre le ticket dans le fichier partage avec
                # le serveur audio. Le serveur audio relira ce fichier au
                # moment du join audio pour valider le ticket presente.
                _auth_registry.issue(name, audio_ticket)
                _log(f"JOIN : {name}  ({len(clients)} connecté(s))", GREEN)
                if _ui:
                    _ui.add_player(name)

                # [URGENCE 15/08/2026] Le CHEF est en service des sa
                # connexion : il est le filet de securite du dispositif,
                # et valide_prise_service() lui refuse le bouton.
                #
                # Les autres detenteurs arrivent HORS service : un etat de
                # garde repris de la veille voudrait dire qu'on est de
                # garde sans l'avoir decide.
                if _URGENCE_ENABLED:
                    try:
                        _num_j = clients[ws].get("numero")
                        _acc_j = _urgence_fiche(_num_j) if _num_j else None
                        if _acc_j and _acc_j.get("chef"):
                            _urgence_store.prendre_service(
                                _num_j, _acc_j["chef"], True)
                    except Exception as _e_uj:
                        _log(f"[URGENCE] mise en service KO : {_e_uj!r}",
                             ORANGE)

                # Envoyer la liste complete des autres joueurs.
                existing = [
                    {
                        "name": info["name"],
                        "pos": info["pos"],
                        "helmet_on": info.get("helmet_on", False),
                        "channel": info.get("channel"),
                        "profile": info.get("assigned_profile"),
                        "prox_short": info.get("prox_short", False),
                    }
                    for other_ws, info in clients.items()
                    if other_ws is not ws
                ]
                # Au welcome, le joueur n'a pas encore de profil assigne
                # (None). Les permissions sont donc toutes a False. C'est
                # l'admin qui assignera un profil ensuite et qui pushera
                # my_profile separement.
                welcome_msg = {
                    "type": "welcome",
                    "players": existing,
                    "anonymous_mode": _anonymous_mode,
                    "channels": list(_channels),
                    "profiles": _profile_names(),
                    "my_channel": initial_channel,
                    "my_profile": None,
                    # [P4] Ticket a renvoyer au serveur audio lors du join audio.
                    "audio_ticket": audio_ticket,
                    # [PORTS CONFIGURABLES 26/07/2026] Le client n'a plus a
                    # deviner le port audio : on le lui annonce ici. Il ne
                    # connait a l'avance que le point de rendez-vous
                    # (ip:port du serveur de positions), qu'il a saisi.
                    # Un client v0.3 ignore simplement cette cle.
                    "audio_port": AUDIO_PORT,
                    # [DISCORD 30/07/2026] Le joueur recoit SON numero, et
                    # rien d'autre : l'annuaire est reserve a l'admin.
                    # None si le serveur tourne sans comptes.
                    "my_numero": (_account or {}).get("numero"),
                }
                # Ajout des permissions a False (cf. _build_my_profile_msg
                # qui renvoie False pour profile=None).
                for perm_key in _PROFILE_PERM_DEFAULTS.keys():
                    welcome_msg[perm_key] = False
                await ws.send(json.dumps(welcome_msg))
                # Annoncer aux autres l'arrivee du nouveau
                await _broadcast(ws, json.dumps({
                    "type": "join",
                    "name": name,
                    "channel": initial_channel,
                    "profile": None,
                    "prox_short": False,
                }))
                # [QUEUE 03/08/2026] Rejeu du differe. APRES le welcome :
                # le client doit avoir son propre numero et son etat avant
                # de recevoir des messages, sinon il les traite dans un
                # ecran pas encore construit. Tache separee pour ne pas
                # retarder l'entree en jeu -- le rejeu peut durer plusieurs
                # secondes si des images l'etalent.
                if _QUEUE_ENABLED:
                    asyncio.create_task(_queue_rejouer(
                        ws, name, (_account or {}).get("numero")))

            elif msg_type == "pos":
                if ws not in clients:
                    continue
                pos = data.get("pos")
                # [P4] Validation typee : rejette les payloads malformes
                # (x non-numerique, NaN, Inf, etc.) qui faisaient crasher
                # l'UI dans pos.get("x", 0) / 1000.
                if not _validate_pos(pos):
                    continue
                ts_capture = data.get("ts_capture")
                clients[ws]["pos"] = pos
                clients[ws]["last_seen"] = time.time()
                _debug_log_pos(clients[ws]["name"], pos, ts_capture)
                if _ui:
                    _ui.update_player(clients[ws]["name"], pos)
                await _broadcast(ws, json.dumps({
                    "type": "pos",
                    "name": clients[ws]["name"],
                    "pos": pos,
                    "ts_capture": ts_capture,
                }))

            elif msg_type == "ping":
                if ws in clients:
                    clients[ws]["last_seen"] = time.time()
                    # [BUILD 81 14/11/2026] Bug #16 : le ticket audio vit
                    # tant que le joueur est connecte.
                    _renouveler_ticket_audio(clients[ws])
                await ws.send(json.dumps({"type": "pong"}))

            elif msg_type == "sc_offline":
                if ws in clients:
                    clients[ws]["sc_online"] = False
                    _log(f"{clients[ws]['name']} : SC ferme (OCR inactif)", ORANGE)
                    await _broadcast(ws, json.dumps({
                        "type": "sc_offline",
                        "name": clients[ws]["name"]
                    }))

            elif msg_type == "sc_online":
                if ws in clients:
                    clients[ws]["sc_online"] = True
                    _log(f"{clients[ws]['name']} : SC actif (OCR ok)", GREEN)
                    await _broadcast(ws, json.dumps({
                        "type": "sc_online",
                        "name": clients[ws]["name"]
                    }))

            elif msg_type == "helmet":
                if ws in clients:
                    helmet_on = bool(data.get("helmet_on", False))
                    clients[ws]["helmet_on"] = helmet_on
                    cname = clients[ws]["name"]
                    status = "ON" if helmet_on else "OFF"
                    _log(f"{cname} : casque {status}", BLUE)
                    await _broadcast(ws, json.dumps({
                        "type": "helmet",
                        "name": cname,
                        "helmet_on": helmet_on,
                    }))

            elif msg_type == "bio":
                # [BUILD 81 21/11/2026] cf. _relayer_bio.
                if ws in clients:
                    await _relayer_bio(ws, data)

            elif msg_type == "set_channel":
                if ws in clients:
                    new_ch = data.get("channel")
                    if new_ch is None or new_ch in _channels:
                        clients[ws]["channel"] = new_ch
                        cname = clients[ws]["name"]
                        _log(f"{cname} : canal -> {new_ch or '(aucun)'}", BLUE)
                        await _broadcast_all(json.dumps({
                            "type": "player_channel",
                            "name": cname,
                            "channel": new_ch,
                        }))
                        if _ui:
                            _ui.refresh_player_channel(cname)

            elif msg_type == "prox_short":
                if ws in clients:
                    active = bool(data.get("active", False))
                    clients[ws]["prox_short"] = active
                    cname = clients[ws]["name"]
                    _log(f"{cname} : proximity_short -> {'5m' if active else '30m'}", BLUE)
                    await _broadcast_all(json.dumps({
                        "type": "player_prox_short",
                        "name": cname,
                        "active": active,
                    }))

            elif msg_type == "soundboard_play":
                # v0.2 alpha 029/035 : un client declenche un son du
                # soundboard. Verification de la permission profil
                # `soundboard_allowed` (alpha 035) :
                #   - Si le joueur n'a pas de profil assigne -> refus.
                #   - Si son profil n'a pas la perm soundboard_allowed
                #     -> refus.
                # En cas de refus : ignore silencieusement + log cote
                # serveur. On ne renvoie pas d'erreur au client (pas la
                # peine d'alourdir le protocole, le client n'aurait pas
                # du afficher le bouton de toutes facons).
                if ws in clients:
                    sound_id  = data.get("sound_id")
                    cname     = clients[ws]["name"]
                    cchan     = clients[ws].get("channel")
                    cprofile  = clients[ws].get("assigned_profile")
                    # Verifier permission
                    if not cprofile:
                        _log(
                            f"{cname} : soundboard_play '{sound_id}' "
                            f"REFUSE (pas de profil assigne)",
                            ORANGE
                        )
                    elif not _profile_has_perm(cprofile, "soundboard_allowed"):
                        _log(
                            f"{cname} : soundboard_play '{sound_id}' "
                            f"REFUSE (profil '{cprofile}' n'a pas la perm "
                            f"soundboard_allowed)",
                            ORANGE
                        )
                    elif isinstance(sound_id, str) and sound_id:
                        _log(
                            f"{cname} : soundboard_play '{sound_id}' "
                            f"canal={cchan or '(aucun)'}",
                            BLUE
                        )
                        await _broadcast_channel(cchan, json.dumps({
                            "type":     "soundboard_play",
                            "name":     cname,
                            "sound_id": sound_id,
                        }))

            # ─────────────────────────────────────────────
            #  CircusPhone (Feature 4, D1) : cycle de vie d'appel
            # ─────────────────────────────────────────────
            elif msg_type == "phone_call_request":
                # L'appelant veut joindre 'target' (pseudo).
                if ws in clients:
                    caller = clients[ws]["name"]
                    target = data.get("target")

                    # [CONTACTS 31/07/2026] Appel par NUMERO. Le client
                    # n'envoie plus de pseudo : il ne le connait pas.
                    # "target" reste accepte pour les clients anterieurs.
                    _num = data.get("target_numero")
                    _numero_appele = None
                    if _num is not None:
                        _numero_appele = str(_num).strip()
                        target = _numero_to_pseudo(_numero_appele)
                        if target is None:
                            # Numero inattribue : on fait SONNER DANS LE
                            # VIDE au lieu de repondre "inexistant".
                            # Sans ca, le clavier deviendrait un outil de
                            # recensement : 10 000 numeros, un script, et
                            # on saurait lesquels existent. Un numero
                            # inattribue et un joueur hors ligne doivent
                            # etre indistinguables.
                            target = f"#{_numero_appele}"

                    # Garde-fous basiques. Le client ne devrait pas
                    # envoyer ces requetes invalides, mais le serveur
                    # reste autoritaire et ne fait jamais confiance.
                    if not isinstance(target, str) or not target:
                        _log(f"[PHONE] {caller} : phone_call_request "
                             f"ignore (target invalide)", ORANGE)
                    elif target == caller:
                        # S'appeler soi-meme : on ignore.
                        _log(f"[PHONE] {caller} : phone_call_request "
                             f"ignore (auto-appel)", ORANGE)
                    elif _find_active_call_for(caller) is not None:
                        # L'appelant est deja dans un appel : on ignore
                        # (le client n'aurait pas du proposer le bouton).
                        _log(f"[PHONE] {caller} : phone_call_request "
                             f"ignore (deja en appel)", ORANGE)
                    elif (_find_ws_by_name(target) is None
                          and _numero_appele is None):
                        # Appel par pseudo (client ancien) : comportement
                        # historique, 'occupe' immediat.
                        _log(f"[PHONE] {caller} -> {target} : cible hors "
                             f"ligne", ORANGE)
                        _phone_log_event("busy", call_id=None,
                                         caller=caller, callee=target,
                                         cause="offline")
                        await ws.send(json.dumps({
                            "type": "phone_call_busy",
                            "target_numero": _numero_of_name(target),
                            "cause": "offline",
                        }))
                    elif _find_active_call_for(target) is not None:
                        # Cible deja en appel -> 'occupe'.
                        _log(f"[PHONE] {caller} -> {target} : occupe "
                             f"(deja en appel)", ORANGE)
                        _phone_log_event("busy", call_id=None,
                                         caller=caller, callee=target,
                                         cause="in_call")
                        await ws.send(json.dumps({
                            "type": "phone_call_busy",
                            "target_numero": _numero_of_name(target),
                            "cause": "in_call",
                        }))
                    else:
                        # OK : on cree l'appel et on lance la sonnerie.
                        call_id = secrets.token_hex(4)
                        ring_task = asyncio.create_task(
                            _ring_timeout(call_id)
                        )
                        active_calls[call_id] = {
                            "caller":      caller,
                            "callee":      target,
                            "state":       "ringing",
                            "created_at":  time.time(),
                            "accepted_at": None,
                            "ring_task":   ring_task,
                        }
                        _log(f"[PHONE] Appel : {caller} -> {target} "
                             f"(call_id={call_id})", PURPLE)
                        _phone_log_event("request", call_id,
                                         caller=caller, callee=target)
                        # Accuse de reception a l'appelant (ca sonne).
                        await ws.send(json.dumps({
                            "type": "phone_call_ringing",
                            "call_id": call_id,
                            "target_numero": _numero_of_name(target),
                        }))
                        # Notification d'appel entrant a l'appele.
                        # [RP 04/08/2026] Le NUMERO, et RIEN QUE le numero.
                        # Le pseudo etait encore envoye "pour les clients
                        # anterieurs" : le client avait donc DEUX sources
                        # pour la meme information, et la reconstruction
                        # d'ecran depuis l'etat prenait la mauvaise -> le
                        # pseudo s'affichait des que l'overlay etait ouvert
                        # apres le debut de la sonnerie. Cf. §5 ter du
                        # PROJET.md : pas de compatibilite non demandee.
                        # C'est le client qui substitue le nom, a partir de
                        # SES contacts locaux.
                        await _send_to_name(target, {
                            "type": "phone_call_incoming",
                            "call_id": call_id,
                            "caller_numero": _numero_of_name(caller),
                        })

            elif msg_type == "phone_call_accept":
                # L'appele decroche.
                if ws in clients:
                    cname = clients[ws]["name"]
                    call_id = data.get("call_id")
                    call = active_calls.get(call_id)
                    if call is None:
                        _log(f"[PHONE] {cname} : phone_call_accept "
                             f"ignore (call_id inconnu : {call_id})", ORANGE)
                    elif call["callee"] != cname:
                        # Seul l'appele peut decrocher.
                        _log(f"[PHONE] {cname} : phone_call_accept "
                             f"REFUSE (pas l'appele de {call_id})", ORANGE)
                    elif call["state"] != "ringing":
                        # Deja decroche / etat incoherent : on ignore.
                        _log(f"[PHONE] {cname} : phone_call_accept "
                             f"ignore (etat={call['state']})", ORANGE)
                    else:
                        # Decroche valide : on annule le timer de sonnerie
                        # et on passe l'appel en 'active'.
                        rt = call.get("ring_task")
                        if rt is not None and not rt.done():
                            rt.cancel()
                        call["ring_task"] = None
                        call["state"] = "active"
                        call["accepted_at"] = time.time()
                        caller, callee = call["caller"], call["callee"]
                        _log(f"[PHONE] Decroche : {caller} <-> {callee} "
                             f"(call_id={call_id})", GREEN)
                        _phone_log_event("accept", call_id,
                                         caller=caller, callee=callee)
                        # Les DEUX parties recoivent phone_call_accepted :
                        # l'appelant passe de 'sonne' a 'en appel',
                        # l'appele confirme son propre passage en appel.
                        # [RP 04/08/2026] Numeros pour l'AFFICHAGE.
                        #
                        # Les deux champs *_audio_id portent encore le
                        # pseudo, et c'est volontaire : le core filtre les
                        # trames 0x03 de l'appel sur le pseudo emetteur
                        # (sender != state.phone_peer). Sans lui, plus de
                        # son en appel.
                        #
                        # Ils sont NOMMES pour ca, pour qu'aucun ecran ne
                        # puisse les afficher par megarde -- cf. §5 ter,
                        # point 3, du PROJET.md. Le jour ou le filtrage
                        # audio passera par le call_id, ils disparaitront.
                        accepted_msg = {
                            "type": "phone_call_accepted",
                            "call_id": call_id,
                            "caller_numero": _numero_of_name(caller),
                            "callee_numero": _numero_of_name(callee),
                            "caller_audio_id": caller,
                            "callee_audio_id": callee,
                        }
                        await _send_to_name(caller, accepted_msg)
                        await _send_to_name(callee, accepted_msg)

            elif msg_type == "phone_call_decline":
                # L'appele refuse l'appel entrant.
                if ws in clients:
                    cname = clients[ws]["name"]
                    call_id = data.get("call_id")
                    call = active_calls.get(call_id)
                    if call is None:
                        _log(f"[PHONE] {cname} : phone_call_decline "
                             f"ignore (call_id inconnu : {call_id})", ORANGE)
                    elif call["callee"] != cname:
                        _log(f"[PHONE] {cname} : phone_call_decline "
                             f"REFUSE (pas l'appele de {call_id})", ORANGE)
                    elif call["state"] != "ringing":
                        # On ne peut refuser qu'un appel qui sonne encore.
                        _log(f"[PHONE] {cname} : phone_call_decline "
                             f"ignore (etat={call['state']})", ORANGE)
                    else:
                        caller, callee = call["caller"], call["callee"]
                        _log(f"[PHONE] Refuse : {callee} a refuse l'appel "
                             f"de {caller} (call_id={call_id})", ORANGE)
                        _phone_log_event("decline", call_id,
                                         caller=caller, callee=callee)
                        _phone_clear_call(call_id)
                        # Seul l'appelant a besoin d'etre notifie (l'appele
                        # sait qu'il vient de refuser).
                        await _send_to_name(caller, {
                            "type": "phone_call_declined",
                            "call_id": call_id,
                        })

            elif msg_type == "phone_call_hangup":
                # Une des deux parties raccroche. Valable pendant la
                # sonnerie (l'appelant annule) OU pendant l'appel actif
                # (l'un des deux met fin a la conversation).
                if ws in clients:
                    cname = clients[ws]["name"]
                    call_id = data.get("call_id")
                    call = active_calls.get(call_id)
                    if call is None:
                        _log(f"[PHONE] {cname} : phone_call_hangup "
                             f"ignore (call_id inconnu : {call_id})", ORANGE)
                    elif cname not in (call["caller"], call["callee"]):
                        # Le raccrocheur doit faire partie de l'appel.
                        _log(f"[PHONE] {cname} : phone_call_hangup "
                             f"REFUSE (pas partie de {call_id})", ORANGE)
                    else:
                        caller, callee = call["caller"], call["callee"]
                        other = callee if cname == caller else caller
                        _log(f"[PHONE] Raccroche par {cname} : "
                             f"{caller} <-> {callee} (call_id={call_id}, "
                             f"etat={call['state']})", ORANGE)

                        # [MISSED 06/08/2026] Abandon pendant la sonnerie :
                        # l'appel devient un appel MANQUE s'il a dure au
                        # moins PHONE_MISSED_MIN_S.
                        #
                        # Conditions cumulees, chacune pour une raison :
                        #   - etat "ringing" : un appel decroche puis
                        #     raccroche est une conversation, pas un manque ;
                        #   - raccroche par l'APPELANT : si c'est l'appele
                        #     qui raccroche, il a vu l'appel -- lui deposer
                        #     un "manque" serait faux ;
                        #   - duree >= 5 s : en dessous, c'est un numero
                        #     compose de travers et corrige aussitot.
                        _duree = 0.0
                        try:
                            _duree = time.time() - float(
                                call.get("created_at") or 0.0)
                        except Exception:
                            _duree = 0.0
                        if (call["state"] == "ringing"
                                and cname == caller
                                and _duree >= PHONE_MISSED_MIN_S):
                            _log(f"[PHONE] Abandon apres {_duree:.1f}s -> "
                                 f"appel manque : {caller} -> {callee}",
                                 ORANGE)
                            _phone_log_event("hangup", call_id,
                                             caller=caller, callee=callee,
                                             by=cname,
                                             prev_state=call["state"],
                                             duree=round(_duree, 1))
                            await _phone_declare_missed(
                                call_id, caller, callee, "abandon")
                            continue

                        _phone_log_event("hangup", call_id,
                                         caller=caller, callee=callee,
                                         by=cname, prev_state=call["state"],
                                         duree=round(_duree, 1))
                        _phone_clear_call(call_id)
                        # L'autre partie est notifiee de la fin d'appel.
                        await _send_to_name(other, {
                            "type": "phone_call_ended",
                            "call_id": call_id,
                            "reason": "hangup",
                        })

            elif msg_type == "phone_speaker_state":
                # D4b : un joueur en appel active/maintient/desactive son HP.
                # Charge utile : {call_id, neighbors: [pseudo1, pseudo2, ...]}
                # neighbors = liste vide -> HP eteint (ou raccroche).
                # Le serveur calcule la diff avec l'etat precedent et notifie
                # les voisins concernes + le peer. Voir _phone_hp_apply_state.
                if ws in clients:
                    cname = clients[ws]["name"]
                    call_id = data.get("call_id")
                    raw_neighbors = data.get("neighbors") or []
                    # Filtrer : que des chaines non vides
                    new_neighbors = {
                        n for n in raw_neighbors
                        if isinstance(n, str) and n
                    }
                    await _phone_hp_apply_state(call_id, cname, new_neighbors)

            # ─────────────────────────────────────────────
            #  CircusPhone (Feature 4, D4 etape 3) : messagerie privee
            # ─────────────────────────────────────────────
            elif msg_type == "phone_message_send":
                # Un joueur veut envoyer un MP texte a un autre. Le serveur
                # se contente de router : aucun stockage cote serveur, le
                # stockage est local cote client (10 envoyes + 10 recus par
                # contact, max 500c par message). Si le destinataire est
                # hors ligne, le message est perdu (la spec ne prevoit pas
                # de boite differee). Aucun controle de profil : la
                # messagerie est universelle.
                if ws in clients:
                    sender = clients[ws]["name"]
                    target = data.get("target")
                    body   = data.get("body")

                    # [CONTACTS 31/07/2026] Envoi par NUMERO. Le client
                    # ne connait plus le pseudo du destinataire : il n'a
                    # que le numero, donne en jeu ou lu dans son
                    # historique. "target" reste accepte pour les clients
                    # anterieurs.
                    _num_msg = data.get("target_numero")
                    _numero_dest = None
                    if _num_msg is not None:
                        _numero_dest = str(_num_msg).strip()
                        target = _numero_to_pseudo(_numero_dest)
                        if target is None:
                            # Numero inattribue : traite comme une cible
                            # hors ligne (message perdu, silencieusement).
                            # Repondre "ce numero n'existe pas" ferait de
                            # la messagerie un outil de recensement.
                            _log(f"[PHONE-MSG] {sender} -> #{_numero_dest} : "
                                 f"numero inattribue, message perdu", ORANGE)
                            target = None

                    # Garde-fous : champs valides + longueur + auto-msg.
                    if not isinstance(target, str) or not target:
                        _log(f"[PHONE-MSG] {sender} : ignore "
                             f"(target invalide)", ORANGE)
                    elif target == sender:
                        _log(f"[PHONE-MSG] {sender} : ignore (auto-msg)",
                             ORANGE)
                    elif not isinstance(body, str) or not body:
                        _log(f"[PHONE-MSG] {sender} : ignore (body vide)",
                             ORANGE)
                    elif len(body) > 500:
                        # Le serveur valide la limite cote serveur aussi
                        # (defense en profondeur, le client la valide deja).
                        _log(f"[PHONE-MSG] {sender} -> {target} : ignore "
                             f"(body > 500 char : {len(body)})", ORANGE)
                    elif not await _queue_verdict(ws, sender, len(body)):
                        # Anti-spam : deja logue et notifie a l'emetteur.
                        pass
                    elif _find_ws_by_name(target) is None:
                        # [QUEUE 03/08/2026] Cible hors ligne : au lieu de
                        # perdre le message, on le depose dans sa file.
                        # Un numero INATTRIBUE ne passe pas ici (target
                        # vaut None et part en "target invalide") : on ne
                        # materialise jamais sur disque un numero qui
                        # n'existe pas.
                        _dest = (_numero_dest if _numero_dest is not None
                                 else _pseudo_to_numero(target))
                        etat = _queue_depot(_dest, _K_MSG, sender, body)
                        if etat == "ok":
                            _log(f"[PHONE-MSG] {sender} -> {target} : hors "
                                 f"ligne, mis en differe", BLUE)
                            _phone_log_event("msg_queued", call_id=None,
                                             sender=sender, target=target,
                                             len=len(body))
                        else:
                            # "plein" : l'emetteur DOIT etre prevenu, un
                            # refus silencieux lui laisse croire qu'il a
                            # ete delivre. Libelle NEUTRE : dire "la file
                            # de ce joueur est pleine" confirmerait que le
                            # numero existe et que la personne est absente
                            # depuis longtemps.
                            _log(f"[PHONE-MSG] {sender} -> {target} : "
                                 f"differe refuse ({etat})", ORANGE)
                            _phone_log_event("msg_lost", call_id=None,
                                             sender=sender, target=target,
                                             len=len(body), cause=etat)
                            try:
                                await ws.send(json.dumps({
                                    "type": "phone_message_refused",
                                    "reason": "undelivered",
                                    "retry_in": 0,
                                }))
                            except Exception:
                                pass
                    else:
                        # Route au destinataire. Timestamp serveur (source
                        # de verite : evite les triches d'horloge client).
                        ts = time.time()
                        _log(f"[PHONE-MSG] {sender} -> {target} ({len(body)} "
                             f"char)", PURPLE)
                        _phone_log_event("msg_sent", call_id=None,
                                         sender=sender, target=target,
                                         len=len(body))
                        # [RP 04/08/2026] Le NUMERO seul. Le destinataire
                        # l'affiche tel quel, substitue par un nom
                        # uniquement s'il l'a dans SON carnet.
                        await _send_to_name(target, {
                            "type":   "phone_message_received",
                            "sender_numero": _numero_of_name(sender),
                            "body":   body,
                            "ts":     ts,
                        })

            elif msg_type == "debug_log":
                # [LOGS JOUEURS 24/08/2026] Journal remonte a la fermeture
                # du client, ou envoye a la demande (bouton, 22/09/2026).
                # Nombre et cadence bornes : cf. _JOUEUR_LOG_RECU.
                #
                # Pas d'accuse de reception : le client ferme, il n'ecoute
                # deja plus. Lui repondre ferait une trame perdue et
                # laisserait croire, en lisant le code, qu'il attend
                # quelque chose.
                _n_lg = _JOUEUR_LOG_RECU.get(ws, 0)
                _ok_lg = (ws in clients
                          and _n_lg < _JOUEUR_LOG_MAX_PAR_CONNEXION)
                if ws in clients and not _ok_lg:
                    _log(f"[LOGS JOUEURS] {clients[ws].get('name') or '?'} : "
                         f"envoi refuse ({_n_lg} deja recu(s) sur cette "
                         f"connexion)", ORANGE)
                if _ok_lg:
                    _JOUEUR_LOG_RECU[ws] = _n_lg + 1
                    _pseudo_lg = clients[ws].get("name") or "?"
                    _chemin_lg = _journal_joueur_ecrire(
                        _pseudo_lg,
                        data.get("fichier"),
                        data.get("donnees"))
                    if _chemin_lg:
                        _log(f"[LOGS JOUEURS] {_pseudo_lg} -> "
                             f"{_chemin_lg}", BLUE)

            elif msg_type and msg_type.startswith("groupe_"):
                # [GROUPES 19/08/2026] Point d'entree unique, meme raison
                # que pour travail_* et urgence_*.
                if ws in clients:
                    await _groupes_handle(ws, msg_type, data)

            elif msg_type and msg_type.startswith("urgence_"):
                # [URGENCE 15/08/2026] Point d'entree unique, meme raison
                # que pour travail_* : une action ajoutee plus tard dans
                # une branche a part oublierait la verification du numero
                # ou le renvoi de l'etat, et laisserait un joueur avec un
                # ecran perime sans que rien ne casse de visible.
                if ws in clients:
                    await _urgence_handle(ws, msg_type, data)

            elif msg_type and msg_type.startswith("annonces_"):
                # [ANNONCES 21/09/2026] Point d'entree unique, meme raison
                # que pour travail_*.
                if ws in clients:
                    await _annonces_handle(ws, msg_type, data)

            elif msg_type and msg_type.startswith("travail_"):
                # [TRAVAIL 10/08/2026] Toutes les trames de l'app Travail
                # passent par un point d'entree UNIQUE.
                #
                # Les repartir en six branches elif garantirait qu'une
                # septieme, ajoutee plus tard, oublie la verification du
                # numero ou l'envoi de la liste a jour -- et un oubli de
                # ce genre ne casse rien de visible : il laisse juste un
                # joueur avec un ecran perime.
                if ws in clients:
                    await _travail_handle(ws, msg_type, data)

            elif msg_type == "phone_queue_ack":
                # [QUEUE 03/08/2026] Le client confirme avoir ENREGISTRE
                # les evenements rejoues. Rien n'est retire avant : une
                # deconnexion en cours de rejeu doit pouvoir reprendre.
                if ws in clients and _QUEUE_ENABLED:
                    _num_ack = clients[ws].get("numero")
                    _ids = data.get("ids")
                    if _num_ack is not None and isinstance(_ids, list):
                        try:
                            n = _queue_store.ack(_num_ack, _ids)
                        except Exception:
                            n = 0
                        if n:
                            _log(f"[QUEUE] {clients[ws]['name']} : "
                                 f"{n} evenement(s) acquitte(s)", BLUE)

            elif msg_type == "phone_image_send":
                # Un joueur envoie un SCREENSHOT (JPEG base64) a un autre.
                # Meme philosophie que les MP texte : le serveur ROUTE sans
                # stocker ; destinataire hors ligne = image perdue. Garde-fous :
                # cible valide, pas d'auto-envoi, base64 non vide et sous la
                # limite de frame WS (~1 Mo par defaut websockets).
                if ws in clients:
                    sender = clients[ws]["name"]
                    target = data.get("target")
                    b64    = data.get("data")
                    # [CONTACTS 31/07/2026] Meme routage par numero que
                    # les messages texte.
                    _num_img = data.get("target_numero")
                    if _num_img is not None:
                        _n = str(_num_img).strip()
                        target = _numero_to_pseudo(_n)
                        if target is None:
                            _log(f"[PHONE-IMG] {sender} -> #{_n} : numero "
                                 f"inattribue, image perdue", ORANGE)
                    if not isinstance(target, str) or not target:
                        _log(f"[PHONE-IMG] {sender} : ignore "
                             f"(target invalide)", ORANGE)
                    elif target == sender:
                        _log(f"[PHONE-IMG] {sender} : ignore (auto-envoi)",
                             ORANGE)
                    elif not isinstance(b64, str) or not b64:
                        _log(f"[PHONE-IMG] {sender} : ignore (data vide)",
                             ORANGE)
                    elif len(b64) > 900_000:
                        _log(f"[PHONE-IMG] {sender} -> {target} : ignore "
                             f"(image trop lourde : {len(b64)} b64)", ORANGE)
                    elif not await _queue_verdict(ws, sender, len(b64)):
                        # Anti-spam : deja logue et notifie a l'emetteur.
                        pass
                    elif _find_ws_by_name(target) is None:
                        # [QUEUE 03/08/2026] Image stockee en base64 TEL
                        # QUEL, sans re-encodage : a cette echelle la place
                        # ne coute rien, et le re-encodage reste une
                        # decision interne au serveur, ajoutable plus tard
                        # sans toucher au protocole ni aux clients.
                        _dest_i = (str(_num_img).strip()
                                   if _num_img is not None
                                   else _pseudo_to_numero(target))
                        etat = _queue_depot(_dest_i, _K_IMG, sender, b64)
                        if etat == "ok":
                            _log(f"[PHONE-IMG] {sender} -> {target} : hors "
                                 f"ligne, mise en differe "
                                 f"({len(b64)} b64)", BLUE)
                            _phone_log_event("img_queued", call_id=None,
                                             sender=sender, target=target,
                                             len=len(b64))
                        else:
                            _log(f"[PHONE-IMG] {sender} -> {target} : "
                                 f"differe refuse ({etat})", ORANGE)
                            _phone_log_event("img_lost", call_id=None,
                                             sender=sender, target=target,
                                             len=len(b64), cause=etat)
                            try:
                                await ws.send(json.dumps({
                                    "type": "phone_message_refused",
                                    "reason": "undelivered",
                                    "retry_in": 0,
                                }))
                            except Exception:
                                pass
                    else:
                        ts = time.time()
                        _log(f"[PHONE-IMG] {sender} -> {target} "
                             f"({len(b64)} b64)", PURPLE)
                        _phone_log_event("img_sent", call_id=None,
                                         sender=sender, target=target,
                                         len=len(b64))
                        await _send_to_name(target, {
                            "type":   "phone_image_received",
                            "sender_numero": _numero_of_name(sender),
                            "data":   b64,
                            "ts":     ts,
                        })

            # ─────────────────────────────────────────────
            #  [D5] Photos de profil : upload + request
            # ─────────────────────────────────────────────
            elif msg_type == "profile_photo_upload":
                # Un joueur envoie sa photo de profil (JPEG compresse cote
                # client). Champs attendus :
                #   - data_b64 : str, base64 du JPEG
                #   - hash     : str, SHA-256 hex du JPEG (calcule par le
                #                client, sera renvoye aux pairs pour le
                #                if-none-match). Pas de validation forte
                #                cote serveur : on stocke ce qu'on recoit.
                # Aucune reponse particuliere n'est renvoyee : si l'upload
                # passe les garde-fous, c'est qu'il est OK. Le client n'a
                # pas besoin de confirmation pour fonctionner. En cas de
                # rejet, on log et on ignore.
                if ws in clients:
                    sender = clients[ws]["name"]
                    data_b64 = data.get("data_b64")
                    new_hash = data.get("hash")
                    if not _is_safe_pseudo_for_file(sender):
                        # Ne devrait pas arriver (pseudo deja filtre au join),
                        # garde-fou supplementaire.
                        _log(f"[PROFILE] {sender} : upload ignore (pseudo "
                             f"non sur pour fichier)", ORANGE)
                    elif (not isinstance(data_b64, str)
                          or not isinstance(new_hash, str)
                          or not data_b64 or not new_hash):
                        _log(f"[PROFILE] {sender} : upload ignore (champs "
                             f"manquants ou invalides)", ORANGE)
                    else:
                        # Cap defensif sur la taille base64 avant decodage.
                        # 200 Ko bytes => ~270 Ko base64. On tolere 280 Ko.
                        if len(data_b64) > 280_000:
                            _log(f"[PROFILE] {sender} : upload rejete "
                                 f"(base64 trop volumineux : {len(data_b64)} "
                                 f"chars)", ORANGE)
                        else:
                            try:
                                import base64 as _b64
                                jpeg_bytes = _b64.b64decode(
                                    data_b64, validate=True
                                )
                            except Exception as e:
                                jpeg_bytes = None
                                _log(f"[PROFILE] {sender} : upload rejete "
                                     f"(base64 invalide : {e})", ORANGE)
                            if jpeg_bytes is not None:
                                if len(jpeg_bytes) > _PROFILE_PHOTO_MAX_BYTES:
                                    _log(f"[PROFILE] {sender} : upload "
                                         f"rejete (JPEG > {_PROFILE_PHOTO_MAX_BYTES} "
                                         f"bytes : {len(jpeg_bytes)})", ORANGE)
                                else:
                                    # Sanity check : signature JPEG (FFD8FF).
                                    if (len(jpeg_bytes) >= 3
                                            and jpeg_bytes[0] == 0xFF
                                            and jpeg_bytes[1] == 0xD8
                                            and jpeg_bytes[2] == 0xFF):
                                        try:
                                            path = _profile_photo_path(sender)
                                            with open(path, "wb") as f:
                                                f.write(jpeg_bytes)
                                            _profile_photos_index[sender] = {
                                                "hash": new_hash,
                                                "ts": time.time(),
                                            }
                                            _profile_photos_save_index()
                                            _log(f"[PROFILE] {sender} : photo "
                                                 f"mise a jour "
                                                 f"({len(jpeg_bytes)} bytes, "
                                                 f"hash {new_hash[:8]}...)",
                                                 PURPLE)
                                        except Exception as e:
                                            _log(f"[PROFILE] {sender} : "
                                                 f"echec ecriture disque "
                                                 f"({e})", RED)
                                    else:
                                        _log(f"[PROFILE] {sender} : upload "
                                             f"rejete (pas une signature "
                                             f"JPEG)", ORANGE)

            elif msg_type == "profile_photo_request":
                # Un client demande la photo d'un pair. Champs attendus :
                #   - target         : str, pseudo du proprietaire vise
                #   - if_none_match  : str|None, hash deja en cache cote
                #                      demandeur (pour eviter de retransmettre
                #                      si rien n'a change).
                # Reponse : profile_photo_response avec un de ces statuts :
                #   - status="none"      : aucune photo connue pour ce pseudo
                #   - status="unchanged" : meme hash, garde ton cache
                #   - status="ok"        : data_b64 + hash a jour
                if ws in clients:
                    requester     = clients[ws]["name"]
                    target        = data.get("target")
                    if_none_match = data.get("if_none_match")

                    # [CONTACTS 31/07/2026] Demande par NUMERO. Le client
                    # affiche une photo pour tout appel, y compris d'un
                    # numero inconnu de ses contacts -- il ne connait donc
                    # pas le pseudo. Le serveur resout en interne et
                    # repond avec le NUMERO en cle : le pseudo ne sort
                    # pas, l'annuaire ne fuit pas.
                    _cle_reponse = None
                    _num_photo = data.get("numero")
                    if _num_photo is not None:
                        _cle_reponse = str(_num_photo).strip()
                        target = _numero_to_pseudo(_cle_reponse)
                        if target is None:
                            # Numero inattribue : "none", comme un joueur
                            # sans photo. Indistinguable, volontairement.
                            await ws.send(json.dumps({
                                "type": "profile_photo_response",
                                "target": _cle_reponse,
                                "numero": _cle_reponse,
                                "status": "none",
                            }))
                            continue

                    if not isinstance(target, str) or not target:
                        # Reponse minimale "none" pour debloquer le client
                        # sans causer d'erreur.
                        await ws.send(json.dumps({
                            "type": "profile_photo_response",
                            "target": target if isinstance(target, str) else "",
                            "status": "none",
                        }))
                    elif not _is_safe_pseudo_for_file(target):
                        await ws.send(json.dumps({
                            "type": "profile_photo_response",
                            "target": (_cle_reponse or target),
                            "numero": _cle_reponse,
                            "status": "none",
                        }))
                    else:
                        entry = _profile_photos_index.get(target)
                        if not entry:
                            await ws.send(json.dumps({
                                "type": "profile_photo_response",
                                "target": (_cle_reponse or target),
                                "numero": _cle_reponse,
                                "status": "none",
                            }))
                        else:
                            stored_hash = entry.get("hash") or ""
                            if (isinstance(if_none_match, str)
                                    and if_none_match
                                    and if_none_match == stored_hash):
                                # Le demandeur a deja la bonne version.
                                await ws.send(json.dumps({
                                    "type": "profile_photo_response",
                                    "target": (_cle_reponse or target),
                                    "numero": _cle_reponse,
                                    "status": "unchanged",
                                    "hash": stored_hash,
                                }))
                            else:
                                # Relire le JPEG depuis le disque. Si le
                                # fichier a disparu (cas pathologique), on
                                # nettoie l'entree et on repond "none".
                                path = _profile_photo_path(target)
                                jpeg_bytes = None
                                try:
                                    with open(path, "rb") as f:
                                        jpeg_bytes = f.read()
                                except Exception:
                                    jpeg_bytes = None
                                if jpeg_bytes is None:
                                    _profile_photos_index.pop(target, None)
                                    _profile_photos_save_index()
                                    await ws.send(json.dumps({
                                        "type": "profile_photo_response",
                                        "target": (_cle_reponse or target),
                                        "numero": _cle_reponse,
                                        "status": "none",
                                    }))
                                else:
                                    import base64 as _b64
                                    data_b64 = _b64.b64encode(
                                        jpeg_bytes
                                    ).decode("ascii")
                                    await ws.send(json.dumps({
                                        "type": "profile_photo_response",
                                        "target": (_cle_reponse or target),
                                        "numero": _cle_reponse,
                                        "status": "ok",
                                        "hash": stored_hash,
                                        "data_b64": data_b64,
                                    }))
                                    # Log discret (les requests sont
                                    # frequentes, on evite le bruit).
                                    _log(f"[PROFILE] {requester} <- {target} "
                                         f"({len(jpeg_bytes)} bytes)", MUTED)

            elif msg_type in _MP_TYPES:
                # Multijoueur (lobbies). Le joueur est identifie par son
                # pseudo serveur ; MpServer valide proximite/capacite et
                # renvoie les messages a diffuser.
                if ws in clients and _mp_server is not None:
                    pname = clients[ws]["name"]
                    try:
                        out = _mp_handle(pname, msg_type, data)
                    except Exception as e:
                        out = []
                        _log(f"[MP] {pname} {msg_type} KO : {e}", ORANGE)
                    await _mp_emit(out)

            elif msg_type in _HS_TYPES:
                # Meilleurs scores partages (classement serveur par jeu).
                if ws in clients:
                    pname = clients[ws]["name"]
                    try:
                        out = _hs_handle(pname, msg_type, data)
                    except Exception as e:
                        out = []
                        _log(f"[HS] {pname} {msg_type} KO : {e}", ORANGE)
                    await _mp_emit(out)

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        # [P5] Libere le bucket de rate limiting (que le ws soit un joueur
        # authentifie ou non - forget est sans effet si la cle est absente).
        _msg_rate.forget(ws)
        if ws in clients:
            # [P4] Revoque le ticket audio du joueur qui part, pour qu'il
            # ne puisse plus etre utilise sur le serveur audio.
            _leaving = clients.get(ws)
            if _leaving and _leaving.get("audio_ticket"):
                _auth_registry.revoke(_leaving["audio_ticket"])
            clients.pop(ws)
            _JOUEUR_LOG_RECU.pop(ws, None)   # [LOGS JOUEURS 24/08/2026]
            _log(f"LEAVE : {name}  ({len(clients)} connecté(s))", ORANGE)
            if _ui:
                _ui.remove_player(name)
            # [URGENCE 15/08/2026] Deconnecte = signal abandonne. La
            # demande meurt, le service tombe, et les prises que ce
            # joueur avait sur d'autres signaux sont relachees.
            #
            # Prevenir les preneurs est indispensable : sans ca, un
            # secouriste continuerait de voler vers un signal dont la
            # victime a quitte le jeu. Et la victime dont le secouriste
            # part doit revoir "en attente" -- laisser "les secours
            # arrivent" alors que plus personne n'est en route est le
            # pire affichage possible, elle cesserait de chercher une
            # autre solution.
            if _URGENCE_ENABLED:
                try:
                    _num_urg = (_leaving or {}).get("numero")
                    if _num_urg:
                        _sig_mort = _urgence_store.deconnecter(_num_urg)
                        _a_prev = list((_sig_mort or {}).get("preneurs")
                                       or [])
                        _role_urg = _urgence_role(_num_urg)
                        if _role_urg:
                            _a_prev += _urgence_collegues(_role_urg,
                                                          _num_urg)
                        if _a_prev:
                            await _urgence_pousser_etat(_a_prev)
                except Exception as _e_urg:
                    _log(f"[URGENCE] deconnexion KO : {_e_urg!r}", ORANGE)

            # CircusPhone : couper les appels en cours de ce joueur
            # AVANT d'annoncer son leave. L'autre partie recevra
            # phone_call_ended (reason=peer_disconnect).
            await _phone_drop_calls_for(name, reason="peer_disconnect")
            # Multijoueur : retirer le joueur de ses lobbies (dissout le
            # lobby s'il en etait l'hote ; previent les membres restants).
            if _mp_server is not None:
                try:
                    await _mp_emit(_mp_server.on_disconnect(name))
                except Exception:
                    pass
            # D4b : si ce joueur faisait partie de listes HP d'autres appels
            # (en tant que voisin d'un owner), le retirer pour eviter que le
            # peer croie pouvoir l'entendre encore. On parcourt les calls
            # ayant un HP actif, on retire 'name' de leur set 'neighbors'
            # s'il y est, et on resynchronise via _phone_hp_apply_state.
            for cid, call in list(active_calls.items()):
                hp = call.get("hp") or {}
                neighbors = hp.get("neighbors") or set()
                if name in neighbors:
                    owner = hp.get("owner")
                    if owner:
                        new_set = set(neighbors) - {name}
                        await _phone_hp_apply_state(cid, owner, new_set)
            await _broadcast_all(json.dumps({"type": "leave", "name": name}))


_loop: asyncio.AbstractEventLoop | None = None
_stop_event: asyncio.Event | None = None

async def _server_main():
    global _stop_event, _server_running
    _stop_event = asyncio.Event()
    _server_running = True
    _debug_log_init()
    _phone_log_init()
    # [D5] Charge l'index des photos de profil (cree le dossier si absent).
    _profile_photos_load_index()
    _log(f"Serveur démarré sur port {PORT}", BLUE)
    # [P5] Les tokens ne sont plus affiches en clair dans les logs.
    # Ils restent visibles dans l'UI Tkinter (saisis par l'admin) et
    # dans les fichiers de config.
    _log(f"TOKEN JOUEUR : {_masked(SERVER_TOKEN)} "
         f"(visible complet dans l'UI)", BLUE)
    _log(f"TOKEN ADMIN  : {_masked(ADMIN_TOKEN)} "
         f"(visible dans circusvoip_admin_token.json)", PURPLE)
    _log(f"Cap clients  : {MAX_CLIENTS} simultanes", MUTED)
    _log(f"Lockout auth : {AUTH_MAX_FAILURES} echecs / {AUTH_WINDOW_SEC}s "
         f"-> ban {AUTH_BAN_SEC}s", MUTED)
    _log(f"Log debug : circusvoip_debug/{DEBUG_LOG_FILE.name}", MUTED)
    try:
        ip = socket.gethostbyname(socket.gethostname())
        _log(f"IP locale : {ip}:{PORT}", BLUE)
        if _ui:
            _ui.set_ip(f"{ip}:{PORT}")
            _ui.set_status(True)
    except Exception:
        pass
    cleanup_task = asyncio.create_task(_cleanup_loop())
    # [QUEUE 03/08/2026] Purge de la retention (au demarrage puis /24 h).
    if _QUEUE_ENABLED:
        asyncio.create_task(_queue_purge_loop())
    # [URGENCE 15/08/2026] Purge des signaux expires, toutes les minutes.
    # Rythme propre : un signal vit 1 h, la boucle quotidienne le
    # laisserait mort et visible pendant 23 heures.
    if _URGENCE_ENABLED:
        asyncio.create_task(_urgence_purge_loop())
    # [OBS1] Boucle de mesure du debit (push admin 5s, log 30s).
    stats_task = asyncio.create_task(_report_pos_stats())

    # ─────────────────────────────────────────────
    #  [P1 - TLS] Chiffrement de la connexion (auto)
    # ─────────────────────────────────────────────
    # Le serveur ecoute en wss:// (chiffre). Au premier demarrage,
    # ensure_self_signed_cert() genere automatiquement cert.pem et key.pem
    # a cote du fichier server.py. Aux demarrages suivants, ces fichiers
    # sont reutilises.
    #
    # Le certificat est auto-signe, donc les clients ne verifient pas
    # l'identite du serveur (impossible sans CA publique). Mais la
    # connexion est CHIFFREE : un attaquant qui ecoute le reseau ne peut
    # plus lire le token ni les positions.
    #
    # En cas d'echec de generation (lib cryptography absente, disque
    # plein, droits insuffisants), le serveur REFUSE de demarrer plutot
    # que de tomber en clair (ws://) silencieusement.
    #
    # Pour utiliser un VRAI certificat valide CA (Let's Encrypt) :
    # remplace cert.pem et key.pem par les tiens dans le dossier du
    # serveur. Idealement avec un reverse proxy Caddy/nginx devant qui
    # gere les renouvellements.
    from circusvoip_security import ensure_self_signed_cert, build_ssl_context
    _cert_file = _BASE_DIR / "cert.pem"
    _key_file  = _BASE_DIR / "key.pem"
    _ok, _detail = ensure_self_signed_cert(
        _cert_file, _key_file, common_name="circusvoip-server"
    )
    if not _ok:
        _log(f"[FATAL] Impossible de generer le certificat TLS. "
             f"Detail : {_detail}", RED)
        _server_running = False
        return
    _ssl_ctx = build_ssl_context(str(_cert_file), str(_key_file))
    _log(f"TLS active : serveur en wss:// (cert {_detail})", GREEN)

    async with websockets.serve(handler, HOST, PORT, ssl=_ssl_ctx):
        await _stop_event.wait()
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass
    # Déconnecter tous les clients
    for ws in list(clients.keys()):
        try:
            await ws.close()
        except Exception:
            pass
    clients.clear()
    _server_running = False
    _log("Serveur arrêté", ORANGE)
    if _ui:
        _ui.set_status(False)
        _ui.clear_players()

def _run_server():
    global _loop, _server_running
    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)
    try:
        _loop.run_until_complete(_server_main())
    finally:
        _loop.close()
        _server_running = False

def start_server():
    if not _server_running:
        threading.Thread(target=_run_server, daemon=True).start()

def stop_server():
    if _loop and _stop_event:
        _loop.call_soon_threadsafe(_stop_event.set)


def toggle_anonymous_mode():
    """Bascule le mode anonyme et notifie tous les clients connectes."""
    global _anonymous_mode
    _anonymous_mode = not _anonymous_mode
    new_state = _anonymous_mode
    if _loop and _server_running:
        async def _broadcast_anon():
            await _broadcast_all(json.dumps({
                "type": "anonymous_mode",
                "active": new_state,
            }))
        try:
            asyncio.run_coroutine_threadsafe(_broadcast_anon(), _loop)
        except Exception:
            pass
    _log(f"Mode anonyme : {'ON' if new_state else 'OFF'}",
         BLUE if new_state else MUTED)
    return new_state


# ---- Canaux : fonctions thread-safe appelees depuis l'UI ----

def _broadcast_channels_list_threadsafe():
    """Broadcast la liste des canaux a tous les clients connectes."""
    if _loop and _server_running:
        async def _do():
            await _broadcast_all(json.dumps({
                "type": "channels_list",
                "channels": list(_channels),
            }))
        try:
            asyncio.run_coroutine_threadsafe(_do(), _loop)
        except Exception:
            pass


def add_channel(name: str) -> bool:
    """Ajoute un canal radio (libre, choisi par les clients)."""
    name = (name or "").strip()
    if not name or name in _channels:
        return False
    _channels.append(name)
    _save_channels()
    _broadcast_channels_list_threadsafe()
    _log(f"Canal ajoute : {name}", GREEN)
    return True


def rename_channel(old: str, new: str) -> bool:
    """Renomme un canal. Met a jour les clients qui etaient sur l'ancien nom."""
    new = (new or "").strip()
    if not new or old == new or new in _channels or old not in _channels:
        return False
    idx = _channels.index(old)
    _channels[idx] = new
    _save_channels()
    affected = []
    for ws, info in clients.items():
        if info.get("channel") == old:
            info["channel"] = new
            affected.append(info["name"])
    _broadcast_channels_list_threadsafe()
    if _ui:
        for n in affected:
            _ui.refresh_player_channel(n)
    if _loop and _server_running:
        async def _broadcast_player_changes():
            for info in clients.values():
                if info.get("channel") == new:
                    await _broadcast_all(json.dumps({
                        "type": "player_channel",
                        "name": info["name"],
                        "channel": new,
                    }))
        try:
            asyncio.run_coroutine_threadsafe(_broadcast_player_changes(), _loop)
        except Exception:
            pass
    _log(f"Canal renomme : {old} -> {new}", BLUE)
    return True


def remove_channel(name: str) -> bool:
    """Supprime un canal. Les clients qui y etaient repassent a None."""
    if name not in _channels:
        return False
    _channels.remove(name)
    _save_channels()
    fallback = None
    affected = []
    for ws, info in clients.items():
        if info.get("channel") == name:
            info["channel"] = fallback
            affected.append(info["name"])
    _broadcast_channels_list_threadsafe()
    if affected and _loop and _server_running:
        async def _broadcast_reassigned():
            for n in affected:
                await _broadcast_all(json.dumps({
                    "type": "player_channel",
                    "name": n,
                    "channel": fallback,
                }))
        try:
            asyncio.run_coroutine_threadsafe(_broadcast_reassigned(), _loop)
        except Exception:
            pass
    if _ui:
        for n in affected:
            _ui.refresh_player_channel(n)
    _log(f"Canal supprime : {name} (joueurs reassignes : {len(affected)})", ORANGE)
    return True


# ---- Profils : fonctions thread-safe appelees depuis l'UI admin ----

def _broadcast_profiles_list_threadsafe():
    """Broadcast la liste des profils.
    - Aux clients normaux : juste les noms (compat, pas besoin des
      permissions cote client autre que celle qui le concerne, envoyee
      via my_profile).
    - Aux admins : la liste complete avec permissions (pour le panneau
      d'edition des profils)."""
    if _loop and _server_running:
        async def _do():
            # Clients : noms uniquement
            await _broadcast_clients_only(json.dumps({
                "type": "profiles_list",
                "profiles": _profile_names(),
            }))
            # Admins : full dicts avec permissions
            await _broadcast_admins(json.dumps({
                "type": "profiles_list",
                "profiles": [dict(p) for p in _profiles if isinstance(p, dict)],
            }))
        try:
            asyncio.run_coroutine_threadsafe(_do(), _loop)
        except Exception:
            pass


def add_profile(name: str) -> bool:
    """Ajoute un profil (tag de faction). Le profil est cree avec
    toutes ses permissions a False par defaut."""
    name = (name or "").strip()
    if not name or _profile_find(name) is not None:
        return False
    _profiles.append(_profile_default_dict(name))
    _save_profiles()
    _broadcast_profiles_list_threadsafe()
    _log(f"Profil ajoute : {name}", GREEN)
    return True


def rename_profile(old: str, new: str) -> bool:
    """Renomme un profil. Met a jour les joueurs qui l'avaient assigne.
    Les permissions du profil sont conservees (on modifie juste le nom)."""
    new = (new or "").strip()
    if not new or old == new:
        return False
    if _profile_find(new) is not None:
        return False
    p = _profile_find(old)
    if p is None:
        return False
    p["name"] = new
    _save_profiles()
    for ws, info in clients.items():
        if info.get("assigned_profile") == old:
            info["assigned_profile"] = new
    _broadcast_profiles_list_threadsafe()
    if _loop and _server_running:
        async def _do():
            for info in clients.values():
                if info.get("assigned_profile") == new:
                    await _broadcast_all(json.dumps({
                        "type": "player_profile",
                        "name": info["name"],
                        "profile": new,
                    }))
            for ws_, info_ in clients.items():
                if info_.get("assigned_profile") == new:
                    try:
                        await ws_.send(json.dumps(_build_my_profile_msg(new)))
                    except Exception:
                        pass
        try:
            asyncio.run_coroutine_threadsafe(_do(), _loop)
        except Exception:
            pass
    _log(f"Profil renomme : {old} -> {new}", BLUE)
    return True


def remove_profile(name: str) -> bool:
    """Supprime un profil. Les joueurs qui l'avaient n'en ont plus."""
    p = _profile_find(name)
    if p is None:
        return False
    _profiles.remove(p)
    _save_profiles()
    fallback = None
    affected = []
    for ws, info in clients.items():
        if info.get("assigned_profile") == name:
            info["assigned_profile"] = fallback
            affected.append(info["name"])
    _broadcast_profiles_list_threadsafe()
    if affected and _loop and _server_running:
        async def _do():
            for n in affected:
                await _broadcast_all(json.dumps({
                    "type": "player_profile",
                    "name": n,
                    "profile": fallback,
                }))
            for ws_, info_ in clients.items():
                if info_.get("name") in affected:
                    try:
                        await ws_.send(json.dumps(_build_my_profile_msg(fallback)))
                    except Exception:
                        pass
        try:
            asyncio.run_coroutine_threadsafe(_do(), _loop)
        except Exception:
            pass
    _log(f"Profil supprime : {name} (joueurs concernes : {len(affected)})", ORANGE)
    return True


def assign_profile(player_name: str, profile_name) -> bool:
    """Assigne un profil a un joueur connecte (admin uniquement)."""
    if profile_name is not None and _profile_find(profile_name) is None:
        return False
    target_ws = None
    for ws, info in clients.items():
        if info.get("name") == player_name:
            target_ws = ws
            break
    if target_ws is None:
        return False
    clients[target_ws]["assigned_profile"] = profile_name
    _log(f"Profil assigne : {player_name} -> {profile_name or '(aucun)'}", BLUE)
    if _loop and _server_running:
        async def _do():
            await _broadcast_all(json.dumps({
                "type": "player_profile",
                "name": player_name,
                "profile": profile_name,
            }))
            for ws, info in clients.items():
                if info.get("name") == player_name:
                    try:
                        await ws.send(json.dumps(_build_my_profile_msg(profile_name)))
                    except Exception:
                        pass
                    break
        try:
            asyncio.run_coroutine_threadsafe(_do(), _loop)
        except Exception:
            pass
    return True


# ─────────────────────────────────────────────
#  Interface tkinter
# ─────────────────────────────────────────────

class ServerUI:
    def __init__(self):
        global _ui
        _ui = self

        # Forcer un AppUserModelID distinct sur Windows AVANT tk.Tk().
        # Sans ca, Windows groupe toutes les fenetres Python sous la meme
        # icone (icone Python generique dans la taskbar). Avec un ID
        # explicite, notre icone StarCircus_Server.ico sera utilisee
        # pour la barre des taches au lieu de l'icone Python par defaut.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "CircusVOIP.Server.0.3"
            )
        except Exception:
            pass

        self.root = tk.Tk()
        self.root.title("CircusVOIP — Serveur 0.3")
        self.root.configure(bg=BG)
        # Icone de la fenetre + barre des taches : StarCircus_Server.ico
        # qui est dans le meme dossier que le script. Fallback silencieux
        # si le fichier est absent (pas critique).
        try:
            from pathlib import Path as _Path
            _ico_path = _Path(__file__).resolve().parent / "StarCircus_Server.ico"
            if _ico_path.exists():
                self.root.iconbitmap(default=str(_ico_path))
                self.root.wm_iconbitmap(str(_ico_path))
        except Exception:
            pass
        try:
            import circusvoip_dpi
            circusvoip_dpi.apply_tk_scaling(self.root)
        except Exception:
            pass
        self.root.geometry("900x600")
        self.root.minsize(700, 400)

        self._players: dict[str, dict] = {}
        self._closing = False
        self._build_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()

    def _on_close(self):
        """Arret propre du serveur quand l'utilisateur ferme la fenetre."""
        self._closing = True
        try:
            global _server_running, _stop_event, _loop
            _server_running = False
            if _stop_event is not None and _loop is not None:
                _loop.call_soon_threadsafe(_stop_event.set)
        except Exception:
            pass
        try:
            global _debug_log_fp
            if _debug_log_fp:
                _debug_log_fp.close()
                _debug_log_fp = None
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        import os
        os._exit(0)

    def _safe_after(self, callback):
        if getattr(self, "_closing", False):
            return
        try:
            self.root.after(0, callback)
        except (RuntimeError, tk.TclError):
            pass

    def _build_ui(self):
        # ── Titre ──
        header = tk.Frame(self.root, bg=BG, pady=8)
        header.pack(fill="x", padx=12)

        tk.Label(header, text="◉  CircusVOIP Server", bg=BG, fg=BLUE,
                 font=("Courier", 14, "bold")).pack(side="left")

        self._lbl_ip = tk.Label(header, text="démarrage…", bg=BG, fg=MUTED,
                                font=("Courier", 10))
        self._lbl_ip.pack(side="right")

        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")

        # ── Corps : log + joueurs ──
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        # Panel gauche — logs
        left = tk.Frame(body, bg=BG_PANEL, bd=0, relief="flat")
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))

        tk.Label(left, text="LOGS", bg=BG_PANEL, fg=MUTED,
                 font=("Courier", 9, "bold"), anchor="w", padx=8, pady=4).pack(fill="x")
        tk.Frame(left, bg=BORDER, height=1).pack(fill="x")

        log_frame = tk.Frame(left, bg=BG_PANEL)
        log_frame.pack(fill="both", expand=True)

        self._log_text = tk.Text(log_frame, bg=BG_PANEL, fg=TEXT,
                                 font=("Courier", 9), state="disabled",
                                 wrap="word", bd=0, padx=8, pady=6,
                                 insertbackground=TEXT)
        sb = tk.Scrollbar(log_frame, command=self._log_text.yview)
        self._log_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._log_text.pack(fill="both", expand=True)

        # Tags couleur
        for tag, color in [("green", GREEN), ("orange", ORANGE),
                            ("blue", BLUE), ("red", RED), ("muted", MUTED)]:
            self._log_text.tag_configure(tag, foreground=color)

        # Panel droit — joueurs
        right = tk.Frame(body, bg=BG_PANEL, bd=0, width=260)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        tk.Label(right, text="JOUEURS CONNECTÉS", bg=BG_PANEL, fg=MUTED,
                 font=("Courier", 9, "bold"), anchor="w", padx=8, pady=4).pack(fill="x")
        tk.Frame(right, bg=BORDER, height=1).pack(fill="x")

        self._player_list = tk.Frame(right, bg=BG_PANEL)
        self._player_list.pack(fill="both", expand=True, padx=6, pady=6)

        self._lbl_empty = tk.Label(self._player_list, text="Aucun joueur connecté",
                                   bg=BG_PANEL, fg=MUTED, font=("Courier", 9),
                                   anchor="w")
        self._lbl_empty.pack(fill="x", pady=4)

        # Compteur
        self._lbl_count = tk.Label(right, text="0 connecté(s)", bg=BG_PANEL,
                                   fg=MUTED, font=("Courier", 9), pady=4)
        self._lbl_count.pack(fill="x", padx=8)

        # Champ mot de passe serveur
        tk.Label(right, text="MOT DE PASSE SERVEUR", bg=BG_PANEL, fg=MUTED,
                 font=("Courier", 9, "bold"), anchor="w", padx=8, pady=4).pack(fill="x", pady=(8, 2))
        pwd_frame = tk.Frame(right, bg=BG_PANEL, padx=6)
        pwd_frame.pack(fill="x")
        self._entry_pwd = tk.Entry(pwd_frame, bg=BG_ROW, fg=TEXT,
                                   font=("Courier", 10), insertbackground=TEXT,
                                   relief="flat", bd=4, show="*")
        self._entry_pwd.insert(0, SERVER_TOKEN)
        self._entry_pwd.pack(side="left", fill="x", expand=True)
        self._pwd_visible = False
        self._btn_show_pwd = tk.Label(
            pwd_frame, text="👁", bg=BORDER, fg=TEXT,
            font=("Courier", 10), padx=8, pady=2, cursor="hand2",
        )
        self._btn_show_pwd.pack(side="right", padx=(4, 0))
        self._btn_show_pwd.bind("<Button-1>", lambda e: self._toggle_pwd_visibility())

        tk.Label(right, text="Modifier avant de demarrer", bg=BG_PANEL,
                 fg=MUTED, font=("Courier", 8), padx=8).pack(fill="x")

        # Boutons start/stop
        btn_frame = tk.Frame(right, bg=BG_PANEL, pady=6)
        btn_frame.pack(fill="x", padx=6)

        self._btn_start = tk.Label(btn_frame, text="▶  DÉMARRER", bg=GREEN,
                                   fg=BG, font=("Courier", 10, "bold"),
                                   pady=8, cursor="hand2")
        self._btn_start.pack(fill="x", pady=2)
        self._btn_start.bind("<Button-1>", lambda e: self._on_start())

        self._btn_stop = tk.Label(btn_frame, text="■  ARRÊTER", bg=BORDER,
                                  fg=MUTED, font=("Courier", 10, "bold"),
                                  pady=8, cursor="hand2")
        self._btn_stop.pack(fill="x", pady=2)
        self._btn_stop.bind("<Button-1>", lambda e: self._on_stop())

        self._btn_anon = tk.Label(btn_frame, text="🎭  Mode anonyme : OFF",
                                  bg=BORDER, fg=MUTED,
                                  font=("Courier", 10, "bold"),
                                  pady=8, cursor="hand2")
        self._btn_anon.pack(fill="x", pady=2)
        self._btn_anon.bind("<Button-1>", lambda e: self._on_toggle_anon())

        self._lbl_status = tk.Label(right, text="⬤  Arrêté", bg=BG_PANEL,
                                    fg=RED, font=("Courier", 9), pady=4)
        self._lbl_status.pack(fill="x", padx=8)

        # ─────────── CANAUX RADIO ───────────
        ch_section = tk.Label(right, text="CANAUX RADIO",
                              bg=BG_PANEL, fg=MUTED,
                              font=("Courier", 8, "bold"), padx=8)
        ch_section.pack(fill="x", pady=(12, 0))

        ch_container = tk.Frame(right, bg=BG_PANEL)
        ch_container.pack(fill="both", expand=True)

        self._btn_add_channel = tk.Label(
            ch_container, text="+  Ajouter canal", bg=BORDER, fg=TEXT,
            font=("Courier", 9, "bold"), pady=6, padx=8,
            cursor="hand2",
        )
        self._btn_add_channel.pack(side="bottom", fill="x", padx=8, pady=2)
        self._btn_add_channel.bind("<Button-1>", lambda e: self._on_add_channel())

        ch_list_outer = tk.Frame(ch_container, bg=BG_PANEL, height=180)
        ch_list_outer.pack(fill="both", expand=True)
        ch_list_outer.pack_propagate(False)

        self._ch_canvas = tk.Canvas(ch_list_outer, bg=BG_PANEL, bd=0,
                                    highlightthickness=0)
        ch_scroll = tk.Scrollbar(ch_list_outer, orient="vertical",
                                 command=self._ch_canvas.yview,
                                 bg=BORDER, troughcolor=BG_PANEL,
                                 activebackground=BLUE,
                                 width=12)
        self._ch_canvas.configure(yscrollcommand=ch_scroll.set)
        ch_scroll.pack(side="right", fill="y")
        self._ch_canvas.pack(side="left", fill="both", expand=True)

        self._channels_list_frame = tk.Frame(self._ch_canvas, bg=BG_PANEL)
        self._ch_window = self._ch_canvas.create_window(
            (0, 0), window=self._channels_list_frame, anchor="nw"
        )

        def _on_canvas_resize(event):
            self._ch_canvas.itemconfig(self._ch_window, width=event.width)
        self._ch_canvas.bind("<Configure>", _on_canvas_resize)

        def _on_inner_resize(_event):
            self._ch_canvas.configure(scrollregion=self._ch_canvas.bbox("all"))
        self._channels_list_frame.bind("<Configure>", _on_inner_resize)

        def _on_mousewheel(event):
            self._ch_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self._ch_canvas.bind("<Enter>",
            lambda e: self._ch_canvas.bind_all("<MouseWheel>", _on_mousewheel))
        self._ch_canvas.bind("<Leave>",
            lambda e: self._ch_canvas.unbind_all("<MouseWheel>"))

        self._refresh_channels_ui()

        # ─────────── PROFILS ───────────
        prof_section = tk.Label(right, text="PROFILS",
                                bg=BG_PANEL, fg=MUTED,
                                font=("Courier", 8, "bold"), padx=8)
        prof_section.pack(fill="x", pady=(12, 0))

        prof_container = tk.Frame(right, bg=BG_PANEL, height=160)
        prof_container.pack(fill="x")
        prof_container.pack_propagate(False)

        self._btn_add_profile = tk.Label(
            prof_container, text="+  Ajouter profil", bg=BORDER, fg="#bc8cff",
            font=("Courier", 9, "bold"), pady=6, padx=8,
            cursor="hand2",
        )
        self._btn_add_profile.pack(side="bottom", fill="x", padx=8, pady=2)
        self._btn_add_profile.bind("<Button-1>", lambda e: self._on_add_profile())

        prof_list_outer = tk.Frame(prof_container, bg=BG_PANEL)
        prof_list_outer.pack(fill="both", expand=True)
        prof_list_outer.pack_propagate(False)

        self._prof_canvas = tk.Canvas(prof_list_outer, bg=BG_PANEL, bd=0,
                                      highlightthickness=0)
        prof_scroll = tk.Scrollbar(prof_list_outer, orient="vertical",
                                   command=self._prof_canvas.yview,
                                   bg=BORDER, troughcolor=BG_PANEL,
                                   activebackground=BLUE,
                                   width=12)
        self._prof_canvas.configure(yscrollcommand=prof_scroll.set)
        prof_scroll.pack(side="right", fill="y")
        self._prof_canvas.pack(side="left", fill="both", expand=True)

        self._profiles_list_frame = tk.Frame(self._prof_canvas, bg=BG_PANEL)
        self._prof_window = self._prof_canvas.create_window(
            (0, 0), window=self._profiles_list_frame, anchor="nw"
        )

        def _on_prof_canvas_resize(event):
            self._prof_canvas.itemconfig(self._prof_window, width=event.width)
        self._prof_canvas.bind("<Configure>", _on_prof_canvas_resize)

        def _on_prof_inner_resize(_event):
            self._prof_canvas.configure(scrollregion=self._prof_canvas.bbox("all"))
        self._profiles_list_frame.bind("<Configure>", _on_prof_inner_resize)

        def _on_prof_mousewheel(event):
            self._prof_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self._prof_canvas.bind("<Enter>",
            lambda e: self._prof_canvas.bind_all("<MouseWheel>", _on_prof_mousewheel))
        self._prof_canvas.bind("<Leave>",
            lambda e: self._prof_canvas.unbind_all("<MouseWheel>"))

        self._refresh_profiles_ui()

    def _refresh_profiles_ui(self):
        """Reconstruit la liste des profils + rafraichit les selecteurs joueurs."""
        for w in self._profiles_list_frame.winfo_children():
            w.destroy()
        if not _profiles:
            tk.Label(self._profiles_list_frame,
                     text="(aucun profil)\nAjoutez-en pour pouvoir les\nassigner aux joueurs.",
                     bg=BG_PANEL, fg=MUTED, font=("Courier", 8),
                     anchor="w", justify="left").pack(fill="x", padx=4)
            self._refresh_all_players_profile_select()
            return
        for prof_name in _profile_names():
            # v0.2 alpha 036 : un bloc englobant par profil pour grouper
            # le nom et ses cases de permission. Permet d'afficher la
            # case "Soundboard autorise" directement dans l'UI serveur,
            # sans passer par l'admin (utile quand le serveur tourne en
            # local et qu'on n'utilise pas l'admin distant).
            block = tk.Frame(self._profiles_list_frame, bg=BG_ROW, pady=2, padx=6)
            block.pack(fill="x", pady=1, padx=6)
            # Ligne 1 : nom + boutons rename/delete
            row = tk.Frame(block, bg=BG_ROW)
            row.pack(fill="x")
            tk.Label(row, text=prof_name, bg=BG_ROW, fg="#bc8cff",
                     font=("Courier", 9, "bold"), anchor="w"
                     ).pack(side="left", fill="x", expand=True)
            btn_ren = tk.Label(row, text="✎", bg=BG_ROW, fg=BLUE,
                               font=("Courier", 9, "bold"), cursor="hand2",
                               padx=4)
            btn_ren.pack(side="left")
            btn_ren.bind("<Button-1>",
                         lambda e, n=prof_name: self._on_rename_profile(n))
            btn_del = tk.Label(row, text="✕", bg=BG_ROW, fg=RED,
                               font=("Courier", 9, "bold"), cursor="hand2",
                               padx=4)
            btn_del.pack(side="left")
            btn_del.bind("<Button-1>",
                         lambda e, n=prof_name: self._on_delete_profile(n))
            # Ligne 2 : case a cocher "Soundboard autorise". L'etat est
            # lu directement du dict _profiles via _profile_has_perm.
            # Au toggle, on appelle _set_profile_perm_local qui :
            #   - met a jour le dict
            #   - sauvegarde _profiles -> JSON
            #   - broadcast aux admins (profiles_list)
            #   - push my_profile aux clients ayant ce profil
            perm_row = tk.Frame(block, bg=BG_ROW)
            perm_row.pack(fill="x", pady=(2, 0))
            sb_var = tk.BooleanVar(
                value=_profile_has_perm(prof_name, "soundboard_allowed")
            )
            cb = tk.Checkbutton(
                perm_row,
                text="🔊 Soundboard autorise",
                variable=sb_var,
                bg=BG_ROW, fg=TEXT, font=("Courier", 8),
                activebackground=BG_ROW, activeforeground=TEXT,
                selectcolor=BG_PANEL,
                relief="flat", bd=0, highlightthickness=0,
                cursor="hand2", anchor="w",
                command=lambda n=prof_name, v=sb_var:
                    self._on_toggle_profile_perm_local(n, "soundboard_allowed", v.get()),
            )
            cb.pack(side="left", padx=(12, 0))
        self._refresh_all_players_profile_select()

    def _on_toggle_profile_perm_local(self, profile_name: str, perm_key: str, value: bool):
        """Toggle d'une permission profil depuis l'UI serveur directe
        (v0.2 alpha 036). Equivalent local du dispatch admin
        set_profile_permission, sans passer par le reseau.

        Met a jour le dict _profiles, persiste, broadcast aux admins
        (s'il y en a), et push my_profile aux clients ayant ce profil
        pour effet immediat cote UI."""
        if perm_key not in _PROFILE_PERM_DEFAULTS:
            _log(f"_on_toggle_profile_perm_local : perm inconnue {perm_key}", ORANGE)
            return
        p = _profile_find(profile_name)
        if p is None:
            _log(f"_on_toggle_profile_perm_local : profil introuvable {profile_name}", ORANGE)
            return
        p[perm_key] = bool(value)
        _save_profiles()
        _log(
            f"Profil '{profile_name}' : {perm_key} = {value} (UI serveur)",
            BLUE
        )
        # Broadcast aux admins + clients (deja gere par
        # _broadcast_profiles_list_threadsafe qui envoie 2 messages
        # distincts)
        _broadcast_profiles_list_threadsafe()
        # Push my_profile aux clients qui ont ce profil assigne, pour
        # mise a jour immediate de leur UI (afficher/cacher le bouton
        # soundboard).
        if _loop and _server_running:
            async def _do():
                for ws_, info_ in list(clients.items()):
                    if info_.get("assigned_profile") == profile_name:
                        try:
                            await ws_.send(json.dumps(
                                _build_my_profile_msg(profile_name)
                            ))
                        except Exception:
                            pass
            try:
                asyncio.run_coroutine_threadsafe(_do(), _loop)
            except Exception:
                pass

    def _on_add_profile(self):
        from tkinter import simpledialog, messagebox
        new_name = simpledialog.askstring(
            "Ajouter profil",
            "Nom du nouveau profil :",
            parent=self.root,
        )
        if new_name:
            ok = add_profile(new_name)
            if ok:
                self._refresh_profiles_ui()
            else:
                messagebox.showwarning(
                    "CircusVOIP",
                    "Profil invalide ou deja existant",
                    parent=self.root,
                )

    def _on_rename_profile(self, old_name: str):
        from tkinter import simpledialog, messagebox
        new_name = simpledialog.askstring(
            "Renommer profil",
            f"Nouveau nom pour '{old_name}' :",
            initialvalue=old_name,
            parent=self.root,
        )
        if new_name and new_name != old_name:
            ok = rename_profile(old_name, new_name)
            if ok:
                self._refresh_profiles_ui()
            else:
                messagebox.showwarning(
                    "CircusVOIP",
                    "Renommage refuse (nom invalide ou deja pris)",
                    parent=self.root,
                )

    def _on_delete_profile(self, name: str):
        from tkinter import messagebox
        if messagebox.askyesno(
            "Supprimer profil",
            f"Supprimer le profil '{name}' ?\n\n"
            f"Les joueurs assignes a ce profil n'en auront plus.",
            parent=self.root,
        ):
            ok = remove_profile(name)
            if ok:
                self._refresh_profiles_ui()

    def _refresh_channels_ui(self):
        """Reconstruit la liste des canaux dans l'UI."""
        for w in self._channels_list_frame.winfo_children():
            w.destroy()
        if not _channels:
            tk.Label(self._channels_list_frame, text="(aucun canal)",
                     bg=BG_PANEL, fg=MUTED, font=("Courier", 8),
                     anchor="w").pack(fill="x")
            return
        for ch_name in _channels:
            row = tk.Frame(self._channels_list_frame, bg=BG_ROW, pady=2, padx=6)
            row.pack(fill="x", pady=1, padx=6)
            tk.Label(row, text=ch_name, bg=BG_ROW, fg=TEXT,
                     font=("Courier", 9), anchor="w"
                     ).pack(side="left", fill="x", expand=True)
            btn_ren = tk.Label(row, text="✎", bg=BG_ROW, fg=BLUE,
                               font=("Courier", 9, "bold"), cursor="hand2",
                               padx=4)
            btn_ren.pack(side="left")
            btn_ren.bind("<Button-1>",
                         lambda e, n=ch_name: self._on_rename_channel(n))
            btn_del = tk.Label(row, text="✕", bg=BG_ROW, fg=RED,
                               font=("Courier", 9, "bold"), cursor="hand2",
                               padx=4)
            btn_del.pack(side="left")
            btn_del.bind("<Button-1>",
                         lambda e, n=ch_name: self._on_delete_channel(n))

    def _on_add_channel(self):
        from tkinter import simpledialog, messagebox
        new_name = simpledialog.askstring(
            "Ajouter canal",
            "Nom du nouveau canal :",
            parent=self.root,
        )
        if new_name:
            ok = add_channel(new_name)
            if ok:
                self._refresh_channels_ui()
            else:
                messagebox.showwarning(
                    "CircusVOIP",
                    "Canal invalide ou deja existant",
                    parent=self.root,
                )

    def _on_rename_channel(self, old_name: str):
        from tkinter import simpledialog, messagebox
        new_name = simpledialog.askstring(
            "Renommer canal",
            f"Nouveau nom pour '{old_name}' :",
            initialvalue=old_name,
            parent=self.root,
        )
        if new_name and new_name != old_name:
            ok = rename_channel(old_name, new_name)
            if ok:
                self._refresh_channels_ui()
            else:
                messagebox.showwarning(
                    "CircusVOIP",
                    "Renommage refuse (nom invalide ou deja pris)",
                    parent=self.root,
                )

    def _on_delete_channel(self, name: str):
        from tkinter import messagebox
        if messagebox.askyesno(
            "Supprimer canal",
            f"Supprimer le canal '{name}' ?\n\n"
            f"Les joueurs connectes sur ce canal seront reassignes.",
            parent=self.root,
        ):
            ok = remove_channel(name)
            if ok:
                self._refresh_channels_ui()

    def _toggle_pwd_visibility(self):
        self._pwd_visible = not self._pwd_visible
        self._entry_pwd.config(show="" if self._pwd_visible else "*")

    def _on_start(self):
        if not _server_running:
            global SERVER_TOKEN
            new_pwd = self._entry_pwd.get().strip()
            if new_pwd and new_pwd != SERVER_TOKEN:
                set_password(new_pwd)
                SERVER_TOKEN = new_pwd
                # [P5] log du changement, pas de la valeur
                _log(f"Mot de passe mis a jour ({_masked(new_pwd)})", BLUE)
            elif not new_pwd:
                set_password("")
                SERVER_TOKEN = get_token()
                self._entry_pwd.delete(0, "end")
                self._entry_pwd.insert(0, SERVER_TOKEN)
                _log(f"Mot de passe regenere ({_masked(SERVER_TOKEN)})", BLUE)
            start_server()

    def _on_stop(self):
        if _server_running:
            stop_server()

    def _on_toggle_anon(self):
        new_state = toggle_anonymous_mode()
        if new_state:
            self._btn_anon.config(text="🎭  Mode anonyme : ON",
                                  bg=BLUE, fg=BG)
        else:
            self._btn_anon.config(text="🎭  Mode anonyme : OFF",
                                  bg=BORDER, fg=MUTED)

    def set_status(self, running: bool):
        def _do():
            if running:
                self._lbl_status.config(text="⬤  En ligne", fg=GREEN)
                self._btn_start.config(bg=BORDER, fg=MUTED)
                self._btn_stop.config(bg=RED, fg="white")
            else:
                self._lbl_status.config(text="⬤  Arrêté", fg=RED)
                self._btn_start.config(bg=GREEN, fg=BG)
                self._btn_stop.config(bg=BORDER, fg=MUTED)
                self._lbl_ip.config(text="—", fg=MUTED)
        self._safe_after(_do)

    def clear_players(self):
        def _do():
            for name in list(self._players.keys()):
                self._players[name]["frame"].destroy()
            self._players.clear()
            self._lbl_empty.pack(fill="x", pady=4)
            self._update_count()
        self._safe_after(_do)

    def set_ip(self, ip_str: str):
        self._safe_after(lambda: self._lbl_ip.config(text=f"🌐  {ip_str}", fg=GREEN))

    def add_log(self, msg: str, color: str = TEXT):
        tag = {GREEN: "green", ORANGE: "orange", BLUE: "blue",
               RED: "red", MUTED: "muted"}.get(color, None)

        def _do():
            self._log_text.configure(state="normal")
            if tag:
                self._log_text.insert("end", msg + "\n", tag)
            else:
                self._log_text.insert("end", msg + "\n")
            self._log_text.see("end")
            self._log_text.configure(state="disabled")

        self._safe_after(_do)

    def add_player(self, name: str):
        def _do():
            if name in self._players:
                return
            self._lbl_empty.pack_forget()

            frame = tk.Frame(self._player_list, bg=BG_ROW, pady=4, padx=8)
            frame.pack(fill="x", pady=2)

            tk.Label(frame, text=f"● {name}", bg=BG_ROW, fg=GREEN,
                     font=("Courier", 10, "bold"), anchor="w").pack(fill="x")

            lbl_pos = tk.Label(frame, text="position en attente…",
                               bg=BG_ROW, fg=MUTED,
                               font=("Courier", 8), anchor="w")
            lbl_pos.pack(fill="x")

            lbl_channel = tk.Label(frame, text="Canal : (aucun)",
                                   bg=BG_ROW, fg=MUTED,
                                   font=("Courier", 8), anchor="w")
            lbl_channel.pack(fill="x")

            prof_frame = tk.Frame(frame, bg=BG_ROW)
            prof_frame.pack(fill="x", pady=(2, 0))

            self._players[name] = {
                "frame": frame,
                "lbl_pos": lbl_pos,
                "lbl_channel": lbl_channel,
                "prof_frame": prof_frame,
            }
            self._update_count()
            self._build_player_profile_selector(name)
            self._refresh_player_channel(name)

        self._safe_after(_do)

    def _build_player_profile_selector(self, name: str):
        info = self._players.get(name)
        if not info:
            return
        prof_frame = info["prof_frame"]
        for w in prof_frame.winfo_children():
            w.destroy()
        profile_names = _profile_names()
        if not profile_names:
            return
        current = None
        for ws_, cinfo in clients.items():
            if cinfo.get("name") == name:
                current = cinfo.get("assigned_profile")
                break
        NO_PROF = "(aucun)"
        var = tk.StringVar(value=current if current else NO_PROF)
        tk.Label(prof_frame, text="Profil :", bg=BG_ROW, fg=MUTED,
                 font=("Courier", 8)).pack(side="left", padx=(0, 4))
        menu = tk.OptionMenu(prof_frame, var, NO_PROF, *profile_names)
        menu.config(bg=BG_PANEL, fg="#bc8cff", font=("Courier", 8),
                    activebackground=BORDER, activeforeground=TEXT,
                    relief="flat", bd=0, padx=4, pady=0,
                    highlightthickness=0)
        menu["menu"].config(bg=BG_PANEL, fg=TEXT, font=("Courier", 8),
                            activebackground=BORDER, activeforeground=TEXT)
        menu.pack(side="left", fill="x", expand=True)

        info["_prof_setting_initial"] = True

        def _on_change(*_):
            if info.get("_prof_setting_initial"):
                info["_prof_setting_initial"] = False
                return
            sel = var.get()
            new_prof = None if sel == NO_PROF else sel
            ok = assign_profile(name, new_prof)
            if not ok:
                info["_prof_setting_initial"] = True
                var.set(current if current else NO_PROF)
        var.trace_add("write", _on_change)
        info["_prof_setting_initial"] = False

    def _refresh_all_players_profile_select(self):
        for name in list(self._players.keys()):
            self._build_player_profile_selector(name)

    def _refresh_player_channel(self, name: str):
        info = self._players.get(name)
        if not info:
            return
        ch = None
        for ws_, cinfo in clients.items():
            if cinfo.get("name") == name:
                ch = cinfo.get("channel")
                break
        text = f"Canal : {ch}" if ch else "Canal : (aucun)"
        color = TEXT if ch else MUTED
        info["lbl_channel"].config(text=text, fg=color)

    def refresh_player_channel(self, name: str):
        self._safe_after(lambda: self._refresh_player_channel(name))

    def remove_player(self, name: str):
        def _do():
            if name not in self._players:
                return
            self._players[name]["frame"].destroy()
            del self._players[name]
            if not self._players:
                self._lbl_empty.pack(fill="x", pady=4)
            self._update_count()

        self._safe_after(_do)

    def update_player(self, name: str, pos: dict):
        def _do():
            if name not in self._players:
                return
            x = pos.get("x", 0) / 1000
            y = pos.get("y", 0) / 1000
            z = pos.get("z", 0) / 1000
            self._players[name]["lbl_pos"].config(
                text=f"X:{x:.3f}  Y:{y:.3f}  Z:{z:.3f} km",
                fg=TEXT
            )

        self._safe_after(_do)

    def _update_count(self):
        n = len(self._players)
        self._lbl_count.config(text=f"{n} connecté(s)")


# ─────────────────────────────────────────────
#  Point d'entrée
# ─────────────────────────────────────────────

def _run_headless():
    """Lance le serveur sans UI Tkinter."""
    print("=" * 60)
    print("CircusVOIP Server - mode headless")
    print(f"Port positions : {PORT}")
    print(f"Token serveur  : {_masked(SERVER_TOKEN)}  "
          f"(valeur complete dans circusvoip_server_config.json)")
    print(f"Token admin    : {_masked(ADMIN_TOKEN)}  "
          f"(valeur complete dans circusvoip_admin_token.json)")
    print(f"Cap clients    : {MAX_CLIENTS} simultanes")
    print(f"Lockout auth   : {AUTH_MAX_FAILURES} echecs / {AUTH_WINDOW_SEC}s "
          f"-> ban {AUTH_BAN_SEC}s")
    print(f"Canaux         : {_channels}")
    print(f"Profils        : {_profile_names()}")
    print(f"Mode anonyme   : {'ON' if _anonymous_mode else 'OFF'}")
    print("=" * 60)
    print("Logs (Ctrl+C pour arreter) :")
    print()
    try:
        _debug_log_init()
        _run_server()
    except KeyboardInterrupt:
        print("\n[INFO] Arret demande par l'utilisateur (Ctrl+C)")
    finally:
        global _debug_log_fp, _phone_log_fp
        if _debug_log_fp:
            try:
                _debug_log_fp.close()
            except Exception:
                pass
            _debug_log_fp = None
        if _phone_log_fp:
            try:
                _phone_log_fp.close()
            except Exception:
                pass
            _phone_log_fp = None


if __name__ == "__main__":
    import sys
    if "--headless" in sys.argv:
        _run_headless()
    else:
        ServerUI()

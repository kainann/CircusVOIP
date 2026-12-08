# CircusVOIP — build 81 (préparé le 14/11/2026)

Correctifs issus de la relecture du 14/11. Base : build 80 (client
`bbafc0eb…`, `sc_ocr` `afc58d86…`, serveur `c739ff73…`).

**Rien n'a été testé en jeu.** Les tests ont porté sur du texte et des
captures simulées ; voir « À valider » en bas.

## Fichiers livrés

| Fichier | Forme | Empreinte md5 | Où |
|---|---|---|---|
| `circusvoip_client.py` | fichier complet | `c4f7307b2719b740a4419179f62a8209` | client |
| `circusvoip_sc_ocr.py` | fichier complet | `7073421a3d78d5fe65ef80e059470461` | client |
| `circusvoip_server.py` | fichier complet | `625d5d03c0ec6bbfec05b04b2cec15bb` | **serveur (VPS)** |
| `circusvoip_telemetrie.py` | **nouveau** | `c01a4fac2b110a7fa76e5d08ca07ff24` | client (à ajouter à `RELEASE_FILES`) |
| `appliquer_correctifs_b81.py` | script | `e6f3ea024ebaf8f15cd674a656ea8caa` | à lancer dans `a_synchroniser\` |

Le script modifie sur place `circusvoip_phone_poker.py`,
`circusvoip_phone_billard.py` (client) et `circusvoip_mp_server.py`
(**serveur, à déployer sur le VPS**). Ces trois fichiers n'existaient que
comme texte dans le projet Claude ; les recopier aurait été moins sûr que
de modifier les originaux. Le script refuse un fichier dont un passage
attendu manque, garde une copie `.avant_b81` et compile le résultat.

`circusvoip_sc_ocr.py` remplace toutes les versions livrées
précédemment, y compris `5854865e…` : il contient les deux zones de
vaisseau que celle-ci ajoutait.

## 1. Ligne `Client:` du HUD (`sc_ocr`)

Le HUD affiche `Client: <pseudo> Id: <n>` au-dessus de la première ligne
`Zone:`. La zone de capture, haute d'une ligne, tombait dessus et ne
lisait plus aucune position.

- La zone (`state.zone_coords`) **n'est pas modifiée** : le masque
  DisplayInfo (hauteur × 19) et `capture_hierarchy` (hauteur × 8) s'en
  servent comme référence.
- C'est la **lecture** qui descend d'une hauteur de ligne quand la
  première ligne est `Client:` (deux lectures de suite sans position, avec
  `Client:` et sans `Zone:`).
- Retour à la première ligne après 8 lectures vides, ou dès qu'un contrôle
  (une lecture sur dix) y retrouve une ligne `Zone:`. Sans ce contrôle, la
  lecture décalée tomberait sur la deuxième ligne `Zone:` — le container
  parent — et donnerait une position fausse mais plausible.
- Un recalibrage de la zone remet le décalage à zéro.
- Journal : lignes `[HUD]`.

Limite : le décalage vaut la hauteur de la zone. Une zone manuelle plus
haute qu'une ligne descendra trop bas ; la recalibrer sur la ligne `Zone:`.

## 2. Zones connues (`sc_ocr`)

Ajoutées le 14/11 d'après le doc de reprise :
`rsi_constellation_mk5_centaurus`, `rsi_galaxy`.

Ajoutées le 16/11 d'après des relevés du HUD à l'IAE 2026 :

| Zone | Liste | Relevé |
|---|---|---|
| `ht_iae_2026_hall` | intérieurs | `ht_iae_2026_hall`, sans numéro d'instance |
| `rsi_skylark` | vaisseaux | `RSI_Skylark_929988319050` |
| `rsi_aurora_mk2` | vaisseaux | `RSI_Aurora_Mk2_929988319332` |
| `rsi_ursa_medivac` | vaisseaux | `RSI_Ursa_Medivac_929988319787` |
| `rsi_zeus_cl` | vaisseaux | `RSI_Zeus_CL_929988330266` |
| `rsi_salvation` | vaisseaux | `RSI_Salvation_929988318646` |
| `rsi_hermes` | vaisseaux | `RSI_Hermes_929988331287` |
| `transportcarriage_vehicleelevators_galaxy` | intérieurs | trois instances : `…333217`, `…333220`, `…333265` |
| `misc_starlite` | vaisseaux | `MISC_Starlite_931636322383` |
| `misc_fortune` | vaisseaux | `MISC_Fortune_931636324095` |
| `argo_moth` | vaisseaux | `ARGO_MOTH_931636322186` (était lu `argo_mole`) |
| `grin_utv` | vaisseaux | `GRIN_UTV_931636322836` (était lu `grin_ptv`) |
| `anvl_liberator` | vaisseaux | `ANVL_Liberator_931636322382` |

Confirmées par un relevé, déjà connues : `argo_srv`, `grin_mdc`,
`grin_stv`.

Le Centaurus a été confirmé par un relevé
(`RSI_Constellation_Mk5_Centaurus_929988330747`).

Effets de bord connus, sur le nom affiché seulement (le numéro
d'instance fait foi pour la proximité) :

- tant que le CL est le seul Zeus de la liste, un autre Zeus serait lu
  `rsi_zeus_cl` ;
- un Aurora Mk I dont le nom porterait un suffixe proche de `Mk2`
  serait lu `rsi_aurora_mk2` ;
- `ht_iae_2027_hall` serait lu comme le hall 2026.

## 2 bis. Nom de zone mémorisé par numéro d'instance (`sc_ocr`)

Certains noms connus ne diffèrent que d'une lettre (`argo_mole` /
`argo_moth`, `grin_ptv` / `grin_utv` / `grin_stv`). Une lecture abîmée
(`MOTN`, `OTV`) était à égale distance des deux, et le premier de la
liste gagnait.

Un numéro d'instance désigne un seul objet, qui ne change pas de modèle.
`read_coords` retient donc, par numéro, les zones lues **proprement** (sans
correction floue), et s'en sert pour les lectures suivantes du même
numéro :

- lecture abîmée : la zone majoritaire du numéro remplace celle devinée ;
- lecture propre d'une autre zone (ex. `GRIN_PTV` lu sur un UTV) :
  remplacée seulement si la zone retenue a au moins 3 lectures propres
  et trois fois plus que celle lue ;
- garde-fou : la zone retenue n'est reprise que si le nom lu lui
  ressemble (distance OCR sous le seuil, ou nom tronqué comme `rsi` pour
  `rsi_skylark`). Un numéro mal lu qui tomberait sur celui d'un autre
  vaisseau ne le rebaptise donc pas ;
- égalité de lectures : pas de correction.

Seul le champ `zone` change ; `container_id` et la position ne sont
jamais touchés, donc la proximité non plus. Ce qui en profite : le nom
affiché, la reconnaissance « vaisseau » (atténuation verticale) et la
détection des billards. Les lieux sans numéro (`name:…`) ne sont pas
concernés. Mémoire en RAM, 256 numéros au plus, vidée au redémarrage.
Journal : lignes `[ZONE MEMO]`.

Corrige aussi les noms tronqués par l'OCR quand le numéro est connu :
`RSI_5kylark` → `rsi_skylark`, `MISC_5tarlite` → `misc_starlite`.

L'étape « retrait de l'identifiant » de `_correct_ocr_zone_impl` est
sortie telle quelle dans `_zone_sans_id()` ; vérifié sur 4 906 noms
(toutes les zones connues, avec suffixes et lectures bruitées) : aucun
résultat de correction ne change.

## 3. Les jeux ne sont plus interrompus par un rafraîchissement (client)

`_phone_refresh_overlay_contacts()` et `update_avatar_for()` rappelaient
`on_show()` sur l'app affichée. Pour un jeu, `on_show()` ramène au menu
et quitte le salon : un message reçu, une photo de profil ou un joueur
quittant le serveur faisaient abandonner la partie en cours (et la
fermaient pour tous si c'était l'hôte).

Les apps `CAPTURES_KEYBOARD` sont maintenant ignorées, sauf à l'ouverture
du téléphone, où le comportement est inchangé.

## 4. Poker (`phone_poker`, via le script)

- Retour pendant une partie réseau : le salon est quitté et le jeu
  repasse en mode local (`_quitter_partie_reseau`).
- Fermeture du salon par le serveur : idem, et les deux minuteries sont
  arrêtées.
- Une partie solo force le mode local.

Avant : après une partie réseau quittée au clavier, une partie solo se
figeait (les bots ne jouaient pas) et le serveur refusait tout nouveau
salon (« Déjà dans une partie »).

## 5. Billard (`phone_billard`, via le script)

- La faute « blanche empochée » est enfin appliquée en partie réseau
  (main à l'adversaire, « noire + blanche » = défaite). `_tick` replaçait
  la blanche avant le contrôle, qui ne la voyait donc jamais tombée.
- Après une faute, la blanche est replacée sur un emplacement libre.
- Table du Constellation Centaurus ajoutée (`-0.61, 10.24, 0.21`).
- Message « l'adversaire est parti » aussi quand c'est l'invité qui part.

## 6. Serveur multijoueur (`mp_server`, via le script — VPS)

Une partie **en cours** tombée sous le minimum de joueurs est dissoute
(`mp_closed`, raison `not_enough`). Avant, au Billard, l'hôte restait
devant une table où le tour de l'adversaire ne venait jamais. Un salon en
attente n'est pas concerné.

Compatible avec un client du build 80 : il affiche « Partie fermée. ».

## 7. Bug #16 `invalid_ticket` après une coupure audio (`server` — VPS)

Le ticket audio était émis une fois, dans le `welcome`, pour 120 s, et
jamais prolongé, alors que le client relance l'audio avec ce même ticket.
Une coupure audio plus de 120 s après la connexion donnait donc
`invalid_ticket` et l'arrêt définitif du fil audio.

Le serveur de positions prolonge maintenant le ticket à chaque `ping`
(au plus une réécriture toutes les 30 s par joueur) tant que le joueur
est connecté. Le ticket meurt toujours 120 s après le dernier ping et
reste révoqué à la déconnexion. Seul un ticket encore valide est
prolongé : après une reconnexion, l'ancienne connexion ne peut pas
écraser le ticket neuf.

Aucun changement côté client ni côté serveur audio. Testé sur la fonction
isolée avec un registre simulé ; pas sur le VPS.

## 8. Biométrie partagée au canal radio (21/11 — client, serveur, nouveau module)

Les joueurs d'un même canal radio voient la vie et le rythme cardiaque
des autres membres du canal, lus dans la
télémétrie locale de Star Citizen (PTU 5.0, cf. `claude/TELEMETRIE_SC.md`).

**Choix retenus (21/11)** : vie et rythme seulement — **pas d'état**
« à terre » / « mort », la jauge de vie suffit ; partage **désactivé par
défaut** (case à cocher) ; l'overlay ne montre **que les autres** ; les Paramètres
n'écrivent **que `user.cfg`**, la variable Windows
`GRPC_CLIENT_SERVER_ENABLED` est seulement affichée (on ne sait pas encore
si elle est indispensable).

### Nouveau module `circusvoip_telemetrie.py` (sans Qt)
- `LecteurTelemetrie` : fil de lecture du flux gRPC
  `127.0.0.1:2942`, reconnexion avec attente croissante, statut
  (`indisponible` / `arrete` / `attente` / `connecte` / `actif`), dernière
  mesure `{vie, bpm}` périmée au bout de 3 s.
- Décodage protobuf par numéros de champ (6.1.1.1 vie, 6.1.7 rythme). Le
  jeu omet les valeurs nulles : un champ absent vaut 0 (après un suicide,
  la vie disparaît des trames → 0 %). Les événements ne sont pas lus.
- `Envoi` : un message au plus toutes les 0,5 s, au moins toutes les 2 s,
  sinon seulement si la vie bouge d'1 point ou le rythme de 3.
- `RegistreDistants` (verrouillé) : ce qui est reçu des autres ; une ligne
  disparaît 5 s après son dernier message ou sur `stop`.
- `user.cfg` : `etat_user_cfg`, `activer_user_cfg` (copie
  `user.cfg.avant_circusvoip` une seule fois, garde fins de ligne et
  encodage, remplacement atomique), `retirer_user_cfg` (supprime le fichier
  s'il ne reste rien), `etat_variable_windows` (lecture seule).
- `grpcio` est **facultatif** : sans lui la case est grisée, mais l'overlay
  affiche quand même les autres.

### Serveur (`_relayer_bio`)
- Nouveau message `{"type": "bio", "vie", "bpm"}` ou
  `{"type": "bio", "stop": true}` ; valeurs bornées (vie 0–100, rythme
  0–300) ; message ignoré s'il n'a ni vie ni rythme exploitable. Un champ
  `etat` envoyé par une version de test antérieure est ignoré.
- Relayé **aux seuls membres du canal** de l'émetteur, jamais à lui-même
  ni aux consoles d'administration ; rien n'est stocké ni journalisé.
  Un joueur sans canal n'émet rien.
- Anciens clients : ils ignorent le type `bio` (aucun changement de
  comportement). Ancien serveur : il ignore le message, l'overlay reste vide.

### Client
- Overlay **« biometrie »** dans le catalogue existant (OVERLAY EDITION,
  tailles 1 à 3) : une ligne par membre, courbe d'ECG qui défile au
  rythme reçu, barre de vie verticale et pourcentage ; à 0 % la ligne
  passe en gris et la courbe s'aplatit. Sans personne : invisible en jeu, libellé en édition.
  Dessin repris du prototype `circusvoip_overlay_biometrie.py`, mais les
  données sont lues par le minuteur de l'overlay (thread graphique) : le
  prototype modifiait des widgets depuis le fil réseau.
- Minuteur 500 ms (`_bio_tick`) : lecteur démarré seulement si la case
  est cochée ; arrêt + `stop` envoyé quand on décoche ou quand le jeu ne
  donne plus rien. L'envoi part dans un fil à part (`_ws_send_safe`
  attend jusqu'à 1 s).
- Paramètres, groupe « Biométrie » : case « Partager ma biométrie avec mon
  canal radio » (clé `bio_partage`, défaut faux), dossier du canal de jeu
  et état de son `user.cfg`, boutons « Activer dans user.cfg » / « Retirer
  de user.cfg », état de la variable Windows, statut de la télémétrie.
  Dossier du jeu : chemin forcé de Game.log, sinon `StarCitizen.exe` en
  cours, sinon Game.log aux chemins habituels, sinon (jeu installé mais
  jamais lancé) `<canal>\Bin64\StarCitizen.exe` aux mêmes chemins, LIVE
  d'abord. La recherche est refaite à chaque ouverture des Paramètres
  (client lancé avant le jeu).

### Tests (hors jeu)
- Module : décodage de trames construites (vie absente = 0), cadence d'envoi,
  registre, `user.cfg` (absent, CRLF, ligne à 0, retrait).
- Serveur : relais au même canal seulement, pas d'écho, pas aux admins,
  `stop`, bornes.
- Client : overlay rendu par Qt hors écran (filtrage canal, exclusion de
  soi, changement de canal, redimensionnement, mode édition) ; logique
  d'envoi avec un faux lecteur.

### Déploiement
1. Serveur d'abord (`circusvoip_server.py`, redémarrer `circusvoip-server`).
2. Ajouter `circusvoip_telemetrie.py` à `RELEASE_FILES` de `build_update.py`.
3. `grpcio` : ajouter la roue `win_amd64` correspondant au Python embarqué
   dans `pip_packages/` (sinon la case reste grisée chez les joueurs).

## À valider en jeu

1. Ligne `Client:` : la position est lue sur un écran où elle est
   affichée ; le masque couvre toujours la ligne `Client:` ; la balise
   d'urgence lit toujours la chaîne. À faire en 1080p, 1440p et 4K, zone
   automatique.
2. Coût : une passe OCR de plus sur dix quand le décalage est actif.
3. Poker et Billard en réseau : recevoir un message et voir un joueur
   quitter le serveur pendant une partie ; quitter au clavier puis lancer
   une partie solo.
4. Billard : empocher la blanche ; faire partir l'invité en cours de
   partie (serveur du build 81).
5. Centaurus : l'icône Billard apparaît-elle près de la table ?
6. Bug #16 : plus de 2 min après la connexion, couper l'audio
   (redémarrer le serveur audio) et vérifier qu'il se rétablit seul.
7. Biométrie : « Activer dans user.cfg » sur le PTU, relancer le jeu, puis
   vérifier si la télémétrie arrive **sans** la variable Windows.
8. Biométrie à deux dans le même canal : courbe, blessure, mort (0 %),
   respawn ; changement de canal ; décocher la case.

## Piste notée : la deuxième ligne du HUD (16/11)

Le Galaxy a plusieurs ascenseurs qui portent tous le nom
`TransportCarriage_VehicleElevators_Galaxy`. Leurs numéros d'instance ne
diffèrent que d'un ou deux chiffres et leurs positions locales sont
presque identiques, si bien que l'anti-bruit du client
(`_are_containers_similar`) les juge « similaires ».

La deuxième ligne du HUD permet de ne pas se tromper : sur l'ascenseur
`…333217` elle donnait `Zone: RSI_Galaxy_931636324667 Pos: 10.71m
-34.35m 5.55m`, c'est-à-dire la position du joueur dans le repère du
vaisseau. Elle permettrait :

- de distinguer les ascenseurs entre eux ;
- de calculer une distance entre un joueur dans l'ascenseur et un joueur
  dans le vaisseau, qui aujourd'hui ne s'entendent pas puisque ce sont
  deux lieux différents.

Rien n'est codé. La lecture temps réel ne lit qu'une ligne ; le parseur
de hiérarchie sait déjà lire la deuxième (vérifié sur ce texte), mais
`capture_hierarchy()` est prévue pour un déclenchement ponctuel.

## Non traité

- Poker réseau : action d'un joueur et expiration du chrono au même
  instant → clients désynchronisés, sans resynchronisation.
- Poker réseau : tous les clients partagent la graine, donc un client
  modifié voit toutes les mains.
- Fermer puis rouvrir le téléphone quitte toujours la partie réseau
  (comportement d'origine de `on_show()`).
- Les autres jeux (`solvsterra`, `valakkar`, `games`) n'ont pas été relus.
- Constats mineurs du doc de reprise (§5).

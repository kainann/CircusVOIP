# CircusVOIP — build 83

Star Map : guidage vers un astre, système reconnu par le nom de zone,
22 + 2 POI relevés sur Nyx I, filtres des stations de Nyx.

## 1. Guidage vers un astre (`circusvoip_carte_gps.py`, `circusvoip_phone_carte.py`)

- Un astre peut être une destination. En arrivant sur un astre (vue astre),
  sa fiche s'ouvre : nom, « Planète · Nyx », distance au joueur (ou « tu es
  dessus »), bouton **➤ Guider**.
- Étapes : gateway et saut si besoin, « Quantum vers <planète> » pour une
  lune, puis « Quantum vers <astre> ». Le guidage s'arrête dans la zone de
  l'astre (sa ligne au HUD) : « ✓ Arrivé », sans distance ni boussole.
- Pas de halo autour du globe (retiré à la demande de Kainan).
- Le bouton ➤ de la barre, ajouté puis remplacé par la fiche, n'existe plus.

## 2. Lecture du HUD (`circusvoip_carte_gps.py`)

- Une ligne Zone que Circus OCR ne décode pas (nom avec parenthèse :
  `sector_ht_a_desert_001 (Planters Claim)`) est relue depuis son texte :
  parenthèse et numéro d'instance retirés, km convertis en mètres.
- Une chaîne coupée avant l'astre et la ligne SolarSystem n'est plus
  utilisée : la lecture complète (`/hierarchy`) prend le relais. Avant, le
  joueur n'était pas placé du tout (vu sur Nyx I, dans un Cutlass).

## 3. Système reconnu par le nom de zone (`circusvoip_carte_position.py`)

- Noms de lieux propres à un système ajoutés : `keeger`, `glaciem` → Nyx ;
  `ruin_station`, `checkmate`, `orbituary`, `patch_city`, `gaslight`,
  `starlight` → Pyro.
- Corrige « Système inconnu » à People's Service Station Theta
  (`rs_int_layout_keeger_03`) après un changement de shard.

## 4. Journal (`circusvoip_phone_carte.py`)

- Ligne `[STAR MAP] position : …` à chaque changement d'état (pas à chaque
  lecture) : position lue ou non et pourquoi, système et comment il est
  connu, état du lecteur des lignes 1 à 4.

## 5. Filtres des stations de Nyx (`circusvoip_phone_carte.py`)

- Deux filtres, **QV Breaker** et **People's Service**, visibles seulement
  dans une vue qui a de ces stations (Nyx). Cochés au départ.
- `circusvoip_carte_vue.py` n'est pas modifié : les deux familles sont
  ajoutées au chargement de la carte.

## 6. Données

- `circusvoip_carte_donnees.py` : People's Service Station Delta déplacée
  (relevé HUD du 10/12 ; scunpacked la plaçait sur la Keeger Belt), à
  28 430 km de Nyx I.
- `lieux_astres.json` : 24 POI au sol sur Nyx I, relevés le 10/12 avec
  CamDir, la ligne `nyx1`, l'heure et la distance du marqueur en jeu.
  Précision de ±0,3 km (Devera's Square) à ±12 km (POI à ~1 000 km).
  Shubin Complex FOE-759 manque (distance affichée en Mm, trop imprécise).
- Rotation de Nyx I mesurée (2 h 28 min 45 s) : jour/nuit et boussole
  disponibles sur Nyx I. Mesure locale (`circusphone_rotations.json`),
  pas dans la release.

## Fichiers

| Fichier | MD5 |
|---|---|
| `circusvoip_carte_gps.py` | `af614d019d4b2a88b75325bc510059a8` |
| `circusvoip_phone_carte.py` | `50b10726c7ba99c99ba3f6f58e91b742` |
| `circusvoip_carte_position.py` | `8a867787afb686e235047a0ca925adcc` |
| `circusvoip_carte_donnees.py` | `f1dcad327fdd08db70239dd04feb982b` |
| `lieux_astres.json` | `1c329fe1e960401b3cf655a43b133ba4` |

Tous dans `RELEASE_FILES`. Aucun n'est partagé avec le serveur : rien à
copier dans `/home/circusvoip/app/`.

## Connu, non traité

- `circusvoip_phone_urgence.py` importe encore `are_containers_similar`
  depuis `circusvoip_sc_ocr`, retiré (fichier partagé avec le serveur).
- Pyro : pas de jour/nuit tant que les rotations n'y sont pas mesurées.

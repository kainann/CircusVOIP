# CircusVOIP — build 82 (publié le 09/12/2026)

> **Statut** : **publié** — VPS (`updates/`, manifeste en build 82), 09/12/2026

Correctifs du GPS de la Star Map, retouches de la Star Map, et GPS dans
l'app Urgence. Base : build 81 (`circusvoip_carte_gps.py` `a696415d…`,
`circusvoip_phone_carte.py` `2cec9b53…`, `circusvoip_phone_urgence_app.py`
`60c92c7f…`).

Tout est **côté client** : rien à déployer dans `/home/circusvoip/app/`.
`circusvoip_phone_urgence.py`, partagé avec le serveur, n'a **pas** changé.

## Fichiers livrés

| Fichier | Forme | Empreinte md5 | Où |
|---|---|---|---|
| `circusvoip_carte_gps.py` | fichier complet | `03092e0608d3a49b96a40345978244c9` | client |
| `circusvoip_phone_carte.py` | fichier complet | `4a4a25caf8a7bb7300724f8d9150d3df` | client |
| `circusvoip_phone_urgence_app.py` | fichier complet | `0bf04d08fe23295bc23b8de44008853e` | client |
| `circusvoip_mannequin.py` | fichier complet | `9627017d15e5dd199f77f07ddc70131f` | outil de test (hors release) |

Empreintes contrôlées sur le VPS après le `scp` (`updates/files/`).

## 1. Boussole du GPS : rotation de l'astre (`carte_gps`, `phone_carte`)

Sur Yela, le regard calculé depuis CamDir était faux, parfois de 180°.

- CamDir donne ses angles dans le repère du **système solaire** (fixe), pas
  dans celui de l'astre, qui tourne. Le regard est maintenant tourné de la
  rotation de l'astre au même instant : `c - rotation`.
- Seule la rotation **mesurée** sur le HUD est utilisée (la table de
  Valalol se trompe d'environ 140° pour Yela). Tant qu'elle n'est pas
  mesurée, le bandeau affiche « rotation de l'astre en cours de mesure
  (lecture du HUD) ».
- Les « demi-tours » venaient de là : Yela tourne d'environ 3,3°/min
  (journée de 1,82 h).
- Retirés : la correction fixe de −14° et le calage par le déplacement
  (un joueur n'avance pas forcément en ligne droite).

## 2. Boussole du GPS : formule de CamDir (`carte_gps`)

Après le point 1, il restait jusqu'à 19° d'erreur.

- L'ancienne formule (`Rz(-c) · Ry(-b) · Rx(a)`, est inversé) n'était
  juste qu'aux longitudes −90° et +90°, là où avaient été faits les relevés
  de Yela. Ailleurs, l'erreur grandissait avec l'écart de longitude.
- Nouvelle formule : `Rz(c - rotation) · Ry(b) · Rx(a) · (0, 1, 0)`, cap lu
  avec l'est vrai, comme le cap vers la cible.
- Vérifiée sur le journal CAMDIR du 09/12 (57 lectures en ligne droite) et
  2 captures du HUD : 141,2° pour 141°, 160,8° pour 161° ; écart de −0,4 à
  +2,1° sur l'ensemble. L'élévation tombe à −2,5° et −0,1° en vol à plat.

## 3. GPS : saut vers la balise (`carte_gps`)

Arrivé en orbite d'Arial, le GPS envoyait le joueur sur Coven (à 264 km
de la cible) alors qu'il en était peut-être plus près. En quittant Coven
vers la cible, « Quantum vers Coven » revenait dès 100 km dépassés.

- Le saut vers la balise est fait (ou inutile) dès que le joueur est à
  moins de (balise → cible) + 100 km de la cible.
- Cette règle contient l'ancienne (à moins de 100 km de la balise) et ne
  fait plus revenir l'étape en s'approchant de la cible.

## 4. Star Map (`phone_carte`)

- **Hexagone du joueur** : il s'ouvre aussi quand le joueur est immobile
  (apparition à Lorville).
- **Point derrière le globe** : la cible reste visible quand elle passe de
  l'autre côté de l'astre, avec un cercle pointillé, un point au centre,
  l'étiquette « derrière » et un trait plus pâle.
- **Journal** : une ligne `[STAR MAP] CAMDIR …` par seconde pendant le
  guidage (angles, astre, position, regard, cap vers la cible, rotation et
  sa source, âge de la lecture).
- **Interface** : texte gris de la bulle de survol du globe retiré ; textes
  de la recherche et du bandeau du GPS agrandis (×1,25) sur le téléphone.

## 5. App Urgence : GPS vers la victime (`phone_urgence_app`)

- Bouton **« ➤ Guider vers la victime »** dans l'écran de suivi du
  secouriste. La position de la victime devient un marqueur **provisoire**
  de la Star Map (« Urgence médicale » / « Urgence sécurité », « Reçu de
  l'app Urgence ») et le GPS s'y lance. Sur un astre, la cible est prise
  dans le repère de l'astre : elle ne vieillit pas tant que la victime ne
  bouge pas. Dans l'espace : coordonnées du système, seulement si le
  système du secouriste est connu et est celui de la victime.
- La cible est **figée au clic** (choix du 09/12) : si la victime actualise
  sa position, il faut recliquer.
- Le marqueur passe par le décodeur du partage : mêmes contrôles qu'un
  marqueur reçu par la messagerie.
- **Position continue du secouriste** : sur l'écran de suivi, les lignes 1
  à 4 du HUD sont lues en continu (même abonnement Circus OCR que la Star
  Map) ; distance recalculée chaque seconde, tendance sur 5 s. Avant :
  relecture de toute la chaîne toutes les 10 à 30 s. Repli sur ces lectures
  si les lignes ne viennent pas au bout de 8 s. Arrêt quand l'app est
  cachée, reprise au retour sur le suivi.
- Le message « Pas de distance » renvoie vers le bouton Guider.

## 6. Mannequin (outil de test, hors release)

Choix de l'astre du marqueur de test (16 astres de Stanton, mémorisé dans
`circusvoip_mannequin_config.json`), nom « Test <astre> #n ».

## À valider

- Boussole et saut de balise : **validés en jeu** le 09/12 (Kainan).
- App Urgence : testée en simulation seulement (distance continue, Guider,
  repli, arrêt). **À tester en jeu** avec le mannequin : balise, prise en
  charge, Guider.
- Station en orbite et points de Lagrange comme cible du GPS d'urgence :
  repère non vérifié.

## Connu, non traité dans ce build

- `circusvoip_phone_urgence.py` importe encore `are_containers_similar`
  depuis `circusvoip_sc_ocr`, retiré au build 81 : l'appariement des
  containers retombe sur une égalité stricte des noms. Fichier partagé
  client/serveur (VPS).
- L'installeur `CircusVOIP-Release` embarque encore EasyOCR et torch.

# Texte en voix

Colle un texte, choisis une voix française, écoute et télécharge le MP3 ou le WAV.
Tout tourne sur ton ordinateur : ton texte n'est envoyé nulle part et il n'y a ni compte ni clé API.

## Télécharger

Les versions prêtes à l'emploi contiennent tout, voix comprises (700 à 900 Mo) : ni Python ni connexion Internet
ne sont nécessaires ensuite. Au lancement, elle demande seulement à GitHub le numéro de la dernière version.

| Système | Téléchargement | Installation |
|---|---|---|
| **Mac** (Apple Silicon) | [texte-en-voix-macos-apple-silicon.dmg](https://github.com/Royalpeps/texte-en-voix-telechargements/releases/latest/download/texte-en-voix-macos-apple-silicon.dmg) | Ouvre le fichier et glisse l'application dans Applications |
| **Windows** (64 bits) | [texte-en-voix-windows.zip](https://github.com/Royalpeps/texte-en-voix-telechargements/releases/latest/download/texte-en-voix-windows.zip) | Décompresse le dossier et lance `Texte en voix.exe` |
| **Linux** (x86_64) | [texte-en-voix-linux-x86_64.tar.gz](https://github.com/Royalpeps/texte-en-voix-telechargements/releases/latest/download/texte-en-voix-linux-x86_64.tar.gz) | Décompresse le dossier et lance `./texte-en-voix` : l'application s'ouvre dans le navigateur |

Ces liens donnent toujours la dernière version. Ensuite, l'application propose elle-même les mises à jour : un clic
suffit, et tes prononciations et tes musiques sont conservées. Toutes les versions sont dans les [Releases](https://github.com/Royalpeps/texte-en-voix-telechargements/releases).

L'application n'est pas signée, d'où un avertissement au premier lancement :

- **Mac** : Réglages Système > Confidentialité et sécurité > « Ouvrir quand même ».
- **Windows** : « Informations complémentaires » > « Exécuter quand même ».

Les Mac Intel ne sont pas pris en charge.

## Créer les annonces d'un serveur vocal

« Importer un Word » lit un document `.docx` et prépare un fichier audio par annonce. Dans le document, chaque annonce
commence par une ligne avec son nom de fichier, suivie de son texte entre guillemets. Le reste est ignoré :

```text
ROB_001.wav    Choix de la prestation    MODIFIÉ
« Pour consulter votre pension, tapez 1. »
Consigne qui ne sera pas lue.
```

Vérifie la liste, clique sur « Générer », puis télécharge le ZIP. Les fichiers sont en WAV 8 kHz mono 16 bits, le format
téléphonique de XiVO et Asterisk. Un champ entre crochets, comme `[montant]`, peut être complété dans l'application ;
laissé vide, l'annonce est découpée en parties fixes : `ROB_005_1.wav`, `ROB_005_2.wav`…

Une musique de fond peut accompagner un texte libre ou les annonces cochées « Musique » : deux secondes seule, un fond discret sous la voix,
puis une fin en fondu. Une case ajoute au ZIP `MUSIQUE_ATTENTE.wav`, à diffuser en boucle si le serveur vocal n'a pas déjà
sa musique d'attente. Les vingt musiques (jazz lounge, bossa, entreprise, classique) sont de vrais
enregistrements libres de droits : voir `musiques/SOURCES.md`. Une annonce découpée n'a jamais de musique.

« Ajouter une musique » importe tes propres fichiers MP3, WAV, FLAC ou OGG, téléchargés par exemple sur
[Pixabay](https://pixabay.com/fr/music/search/attente/). L'application garde au plus 110 secondes, au format du téléphone.
Ces musiques restent sur ton ordinateur, hors du projet. Vérifie que leur licence permet ton usage.

## Corriger une prononciation

Le bouton « Prononciations » permet d'indiquer comment lire un nom, une marque ou un sigle : par exemple « Peugeot » se
lit « peujo ». Un mot tout en majuscules ne remplace que les majuscules. Ces corrections restent sur ton ordinateur et
sont conservées d'une version à l'autre.

## Lancer depuis le code

Il faut [Python 3.9 ou plus récent](https://www.python.org/downloads/). Depuis ce dossier :

```bash
python3 lancer.py
```

Sous Windows : `py lancer.py`.

Sur Mac, tu peux aussi double-cliquer sur `Lancer sur Mac.command`. Si macOS le bloque parce qu'il vient
d'Internet : Réglages Système > Confidentialité et sécurité > « Ouvrir quand même ».

La première fois, le script installe un Python dédié et les dépendances dans ce dossier, puis télécharge les voix (environ 500 Mo ; compte 1,5 Go d'espace disque en tout).
Ensuite, l'application fonctionne sans connexion.

## Fichiers

- `lancer.py` : installation et démarrage
- `app.py` : serveur local
- `moteur.py` : voix et synthèse ; les voix se déclarent dans `MODELES` et `VOIX`
- `sigles.py` : lecture des sigles (« EDF » épelé, « NASA » lu comme un mot), avec les listes d'exceptions à compléter
- `nombres.py` : nombres, dates, heures et montants écrits en toutes lettres avant la lecture
- `adresses.py` : lecture des adresses web et e-mail
- `annonces.py` : annonces d'un fichier Word et format téléphonique
- `maj.py` : mise à jour de l'application empaquetée
- `musique.py` : mixage des musiques de fond, rangées dans `musiques/`
- `prononciations.py` : dictionnaire personnel de prononciation
- `static/index.html` : l'interface

## Tests

```bash
.outils/bin/python -m uv pip install --python .venv -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest
```

Pour les tests rapides, sans faire parler les voix, ajoute `-m "not voix"`. GitHub Actions les lance à chaque envoi de
code (`.github/workflows/tests.yml`) ; les tests complets tournent à la construction des paquets.

## Construire les paquets

Un paquet se construit sur le système visé. GitHub Actions s'en charge (`.github/workflows/paquets.yml`) : envoyer un
tag, par exemple `v1.2.0`, construit et vérifie les trois versions, puis les publie avec une copie du code dans le dépôt
public `texte-en-voix-telechargements`. Le numéro doit être le même que `VERSION` dans `maj.py`. Le secret
`TELECHARGEMENTS_TOKEN` donne le droit d'y écrire. Sur place :

```bash
pyinstaller paquet/texte-en-voix.spec
```

## Licences

L'application est distribuée sous licence GPL-3.0-or-later (voir `LICENSE`), car elle contient Piper. La voix Jean est
réservée à un usage non commercial.

- Moteur [Piper](https://pypi.org/project/piper-tts/) : GPL-3.0-or-later. À prendre en compte si tu distribues l'application.
- Moteur [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) : Apache-2.0.
- Voix Supertonic 3 : modèle sous licence OpenRAIL-M, qui interdit certains usages (par exemple imiter quelqu'un sans son accord).
- Moteur [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) de Kyutai : code sous licence MIT, modèle sous CC BY 4.0. Il est interdit d'imiter quelqu'un sans son accord.
- Voix Estelle : CC0. Voix Jean : tirée d'[EARS](https://sp-uhh.github.io/ears_dataset/), CC BY-NC 4.0, **usage non commercial uniquement**.
- Voix Siwis : données sous CC BY 4.0 (<https://datashare.is.ed.ac.uk/handle/10283/2353>).
- Voix Jessica et Pierre : données sous CC BY-SA 4.0 (<https://github.com/marytts/upmc-pierre-data>).

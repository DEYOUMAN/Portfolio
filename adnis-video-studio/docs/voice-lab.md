# Voice Lab — clonage de voix local et gratuit

Voice Lab ajoute au studio des voix clonées naturelles, en français et en anglais, à partir
d'enregistrements **autorisés**. Tout tourne sur votre ordinateur : aucune API payante, aucun abonnement.

- **OpenVoice V2** (MyShell, licence MIT) : extrait l'« empreinte » d'une voix et l'applique à une parole.
- **MeloTTS** (MyShell, licence MIT) : produit la parole de base en français et en anglais.
- Les deux licences MIT autorisent l'usage commercial gratuit (vidéos monétisées comprises).

Une seule empreinte suffit pour les deux langues : MeloTTS lit le texte (FR ou EN), puis OpenVoice
lui donne le timbre de la voix choisie.

## 1. Installation

Voice Lab vit dans **son propre environnement Python**, séparé de l'application. Ses dépendances
(PyTorch, transformers 4.27, numpy 1.23…) ne peuvent donc pas casser le studio, espeak-ng ou Piper.

Prérequis :

| | Windows | macOS | Linux |
|---|---|---|---|
| Python 3.10 ou 3.11 (en plus de celui du studio) | python.org, cocher « py launcher » | `brew install python@3.11` | `apt install python3.11 python3.11-venv` |
| FFmpeg | déjà requis par le studio | idem | idem |
| Espace disque | ≈ 4 Go (CPU) / ≈ 8 Go (GPU) | ≈ 4 Go | ≈ 4 Go (CPU) / ≈ 8 Go (GPU) |
| Mémoire | 8 Go de RAM conseillés | idem | idem |

Si vous avez [uv](https://docs.astral.sh/uv/), Python 3.10 est installé automatiquement.

```bash
adnis-studio voicelab install          # processeur (CPU), fonctionne partout
adnis-studio voicelab install --gpu    # carte NVIDIA : PyTorch CUDA 12.1
adnis-studio voicelab status           # charge les modèles et affiche CPU/GPU
```

L'installation :

1. crée `studio-data/voicelab/env` (Python 3.10/3.11) ;
2. installe PyTorch 2.2.2 (CPU ou CUDA), puis les dépendances figées de MeloTTS et OpenVoice ;
3. installe MeloTTS et OpenVoice à des versions (commits) figées ;
4. télécharge une seule fois les modèles (≈ 1,4 Go) depuis Hugging Face : convertisseur OpenVoice V2,
   MeloTTS anglais et français, modèles BERT et tokenizers dont MeloTTS a besoin au démarrage ;
5. vérifie que tout se charge **hors ligne**.

Ensuite, Voice Lab fonctionne sans Internet (`HF_HUB_OFFLINE=1`). En cas de coupure,
relancez la même commande : les étapes terminées sont sautées. `--force` refait tout.

Options : `--python CHEMIN` (choisir l'interpréteur), `--torch-index pypi` (PyTorch depuis PyPI),
`--skip-models` (installer sans télécharger).

Réglages `.env` (facultatifs) :

```
VOICELAB_DEVICE=auto      # auto | cpu | cuda
VOICELAB_PYTHON=          # autre environnement déjà prêt
VOICELAB_MODELS=          # autre dossier de modèles
VOICELAB_TIMEOUT=600      # secondes max pour une génération
```

`auto` utilise la carte NVIDIA si PyTorch CUDA la voit, sinon le processeur.
Sur Mac (Apple Silicon), le calcul se fait sur le processeur.

Mesuré en CPU (4 cœurs, sans GPU) : extraction d'empreinte ≈ 4 s ; une phrase de 3–4 s ≈ 3 à 6 s de calcul ;
vidéo de test de 52 s narrée et rendue en ≈ 110 s.
Le premier appel est plus long (chargement des modèles, ≈ 20–60 s) ; le moteur reste ensuite
chargé tant que le studio tourne.

## 2. Créer une voix

Menu **Voice Lab → Nouvelle voix**, ou :

```bash
adnis-studio voicelab create "Narratrice Brio" -r ma-voix.m4a \
  --consent self --speaker "Aïssata" --confirmed-by "Aïssata" --i-have-consent --alias Narrator
```

- **Autorisation obligatoire** : votre propre voix, consentement écrit de la personne (joindre le
  document ou indiquer où il est conservé), ou voix sous licence. L'autorisation est enregistrée avec
  la voix et incluse dans les sauvegardes. N'imitez jamais une personne sans son accord.
- **Enregistrement** : 20 à 60 s de parole naturelle, une seule personne, pièce calme, sans musique
  ni écho. Minimum accepté : 6 s. Formats : WAV, MP3, M4A, OGG, FLAC, WEBM. Plusieurs fichiers possibles.
- Les silences sont retirés automatiquement avant l'extraction de l'empreinte.

Chaque voix a une fiche personnage : rôle, autres noms utilisés dans les scripts, notes de jeu,
couleur, vitesse par défaut et langues autorisées.

## 3. Générer

**Tester une voix** (page de la voix) : texte, langue, vitesse, WAV ou MP3, écoute immédiate.

```bash
adnis-studio voicelab say narratrice-brio "Bienvenue sur Brio Career." -l fr --format mp3 -o intro.mp3
```

**Dialogues** (Voice Lab → Éditeur de dialogues) :

```
# une réplique par ligne
NARRATRICE [fr]: Abidjan, un lundi matin.
AWA [fr]: Tu as reçu la lettre ?
KOFI [fr] (speed 0.9, pause 0.8): Oui. Je ne l'ai pas encore ouverte.
(pause 1.5)
NARRATRICE [en]: Two weeks earlier, everything had changed.
```

- Les personnages sont associés aux voix par leur nom ou leurs « autres noms » ; « Vérifier et
  distribuer les rôles » permet de choisir à la main.
- Sorties : `dialogue.wav`, `dialogue.mp3`, `dialogue.srt` (sous-titres) et `dialogue.json` (minutage).
- En ligne de commande : `adnis-studio voicelab dialogue episode1.txt -o sortie --cast AWA=awa`.

**Lot** (Voice Lab → Génération par lot) : CSV ou JSON avec les colonnes
`id, voice, language, text, speed, format`. Toutes les lignes sont vérifiées avant de commencer ;
une ligne en échec n'arrête pas les autres. Résultat : un ZIP + `report.json`.

Les exports sont normalisés à −16 LUFS (niveau conseillé pour YouTube), WAV 44,1 kHz ou MP3 192 kbit/s.

## 4. Dans les vidéos

Sur la page d'un projet, **Voix off du projet** propose espeak-ng, Piper et toutes les voix Voice
Lab prêtes. Dans le script, chaque scène peut aussi recevoir une voix (personnage) différente.

- Changer de voix ne refait que la narration (cache par scène) puis le rendu ; la validation humaine
  est retirée, comme pour toute modification.
- Re-extraire l'empreinte d'une voix invalide automatiquement les narrations faites avec l'ancienne.
- Voix par défaut de tous les projets : `TTS_ENGINE=voicelab:<identifiant>` dans `.env` (ex. `voicelab:narratrice-brio`).
- espeak-ng (voix robotique) reste disponible pour les essais, mais une vidéo narrée avec espeak ne peut pas être validée.
- Sans Voice Lab installé, rien ne change : espeak-ng, Piper et le mode silencieux fonctionnent comme avant.
- Le champ YouTube « contenu synthétique ou modifié » reste coché par le studio : une voix clonée
  doit être déclarée comme telle.

## 5. Sauvegarde et restauration

- **Voice Lab → Télécharger une sauvegarde** ou `adnis-studio voicelab backup voix.zip`.
- Le ZIP contient, pour chaque voix : fiche, enregistrements de référence, autorisation, empreinte,
  avec une somme de contrôle SHA-256 par fichier.
- **Restaurer** : `adnis-studio voicelab restore voix.zip --on-conflict skip|rename|overwrite`.
  Un fichier modifié ou corrompu est refusé ; aucun chemin ne peut sortir du dossier des voix.
- Les modèles ne sont pas dans la sauvegarde : sur un autre PC, lancez d'abord `voicelab install`.

## 6. Expression et émotions : ce qui est proposé

| Réglage | Statut | Pourquoi |
|---|---|---|
| Vitesse (0,5–2,0), par voix, par réplique et globale | **Exposé** | Fiable en FR et EN, n'altère pas le timbre. |
| Pauses entre répliques | **Exposé** | Silence exact inséré à l'assemblage. |
| Styles émotionnels (joyeux, triste, chuchoté…) | Non exposé | OpenVoice **V1** les proposait, seulement en anglais et avec sa propre voix de base ; **V2 n'en a plus**. Ils ne fonctionnent pas en français. |
| `sdp_ratio`, `noise_scale`, `noise_scale_w` de MeloTTS | Non exposé | Modifient la variabilité du rythme et de l'intonation, pas une émotion contrôlable ; au-delà des valeurs par défaut, artefacts et prononciation instable. |
| `tau` d'OpenVoice (force du transfert de timbre) | Non exposé (0,3 fixe) | Valeur recommandée par MyShell ; plus bas : moins ressemblant, plus haut : voix plus métallique. |

Pour une intention différente (plus énergique, plus posée), le moyen fiable est d'**enregistrer une
référence dans le ton voulu** et d'en faire une voix distincte (ex. « Awa — énergique »).

## 7. Dépannage

| Message | Solution |
|---|---|
| « Voice Lab n'est pas installé » | `adnis-studio voicelab install` |
| « Python 3.10 ou 3.11 est requis » | Installez Python 3.11 (python.org) ou uv, ou `--python CHEMIN` |
| « Modèles manquants » | Relancez `voicelab install` avec Internet (accès à huggingface.co) |
| « CUDA requested but no compatible GPU » | `VOICELAB_DEVICE=auto` ou `cpu`, ou réinstallez avec `--gpu --force` après mise à jour du pilote NVIDIA |
| « Délai dépassé » | Texte très long sur CPU : découpez-le ou augmentez `VOICELAB_TIMEOUT` |
| « Only … s of speech detected » | Référence trop courte ou trop bruitée : réenregistrez 20 à 60 s |
| Le processus s'est arrêté | Voir `studio-data/voicelab/worker.log` ; il redémarre seul au prochain appel |

Désinstaller : supprimer `studio-data/voicelab/env` et `studio-data/voicelab/models`
(garder `profiles/`, ou faire une sauvegarde avant).

## 8. Architecture

```
Studio (Python 3.10+)                       Environnement Voice Lab (Python 3.10/3.11)
adnis_studio/voicelab/                      adnis_studio/voicelab/worker/voicelab_worker.py
  service.py   génération, exports            torch, MeloTTS, OpenVoice V2
  library.py   voix + autorisation            modèles chargés une fois, CPU ou CUDA
  dialogue.py  scripts, assemblage   ⇄ JSON  ops : ping, info, extract, synth
  batch.py     CSV/JSON              lignes
  backup.py    ZIP vérifié         stdin/stdout
  client.py    processus, délais, redémarrage
tts.py  moteur « voicelab:<voix> » utilisé par pipeline.narrate()
```

Les tests utilisent un moteur factice (`VOICELAB_BACKEND=fake`) qui parle exactement le même
protocole, sans PyTorch : `python -m pytest`.

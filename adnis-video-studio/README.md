# ADNIS Video Studio

Pipeline **article → vidéo → publication** pour lancer **Brio Career** (EN + FR) sans abonnement nouveau.

Un article possédé ou sous licence (texte, URL, PDF, DOCX) devient automatiquement :

1. un **script + storyboard modifiable** (Gemini gratuit et plafonné, ou constructeur hors ligne) ;
2. des **visuels par scène** (votre médiathèque → cache → Pixabay / Pexels → carte de marque) avec provenance et licence ;
3. une **voix off** gratuite hors ligne (espeak-ng, ou Piper pour une voix naturelle) ;
4. une **vidéo MP4 16:9 1080p** avec sous-titres incrustés + un **short vertical 9:16** ;
5. une **miniature 1280×720**, les **métadonnées YouTube** (titre, description avec chapitres, sources, crédits médias, mentions IA/affiliation) et un fichier **SRT** ;
6. après **validation humaine obligatoire**, un **brouillon WordPress** (site LWS) via l'API REST : jamais publié automatiquement.

Chaque appel externe est journalisé, les API payantes sont bloquées (`ALLOW_PAID_APIS=false`) et Gemini a un plafond quotidien local.

---

## Installation (Windows, macOS, Linux)

Prérequis : **Python 3.10+**, **FFmpeg**, **espeak-ng**.

| Système | FFmpeg + espeak-ng |
|---|---|
| Windows | `winget install Gyan.FFmpeg` puis installer espeak-ng (`.msi` sur github.com/espeak-ng/espeak-ng/releases) et ajouter `C:\Program Files\eSpeak NG` au PATH |
| macOS | `brew install ffmpeg espeak-ng` |
| Ubuntu/Debian | `sudo apt install ffmpeg espeak-ng` |

```bash
cd adnis-video-studio
python -m venv .venv
# Windows : .venv\Scripts\activate    macOS/Linux : source .venv/bin/activate
pip install -e .
cp .env.example .env        # puis remplir les clés (toutes facultatives)
adnis-studio doctor         # vérifie outils, clés et garde-fous
adnis-studio serve          # http://127.0.0.1:8765
```

### Clés (toutes facultatives, toutes gratuites)

| Variable | Rôle | Sans elle |
|---|---|---|
| `GEMINI_API_KEY` | Script réécrit par Gemini (aistudio.google.com) | Constructeur hors ligne (reprend les phrases de l'article) |
| `PIXABAY_API_KEY` | Vidéos + photos libres (pixabay.com/api/docs) | Médiathèque perso + cartes de marque |
| `PEXELS_API_KEY` | Uniquement une clé existante | — |
| `WP_URL`, `WP_USER`, `WP_APP_PASSWORD` | Brouillons WordPress. Mot de passe d'application : *Comptes > Profil > Mots de passe d'application* | Le HTML de l'article est généré, à coller à la main |
| `MUSIC_FILE` | Musique de fond libre de droits, mixée à faible volume | Pas de musique |
| `TTS_ENGINE=piper` + `PIPER_MODEL_EN/FR` | Voix naturelle hors ligne (vérifier la licence du modèle de voix) | espeak-ng (voix robotique) |

Le fichier `.env` n'est jamais versionné.

---

## Utilisation

### Interface web (recommandé)

`adnis-studio serve`, puis :

1. **Nouveau projet** : choisir *Brio Career (English)* ou *Brio Career Français*, coller le texte / l'URL / le fichier, confirmer les droits, cocher « Tout générer ».
2. **Script** : relire et modifier narration, texte à l'écran, recherches de visuels, chapitres ; traiter la liste « À vérifier » (tout chiffre absent de l'article source y est signalé).
3. **Visuels** : remplacer un visuel inadapté (nouvelle recherche, fichier perso ajouté à la médiathèque, ou élément de la médiathèque).
4. **Reconstruire** : seules les scènes modifiées sont réencodées.
5. **Validation** : regarder la vidéo, cocher les 5 points de contrôle, valider.
6. Mettre en ligne sur YouTube **à la main en privé / non répertorié** (fichiers `video.mp4`, `subtitles.srt`, `thumbnail.jpg`, `youtube-description.txt`), coller le lien YouTube, puis **Créer le brouillon WordPress**. La publication finale se fait dans WordPress.

### Ligne de commande

```bash
adnis-studio new --file article.docx --preset brio-career-en --confirmed-by "Aissata" --run
adnis-studio new --url https://... --preset brio-career-fr --confirmed-by "Aissata" --run --low-res
adnis-studio status                       # liste des projets
adnis-studio approve JOB_ID --by "Aissata"
adnis-studio wordpress JOB_ID --youtube-url https://youtu.be/XXXX
adnis-studio batch a.docx b.docx c.docx --confirmed-by "Aissata"   # 3 max, pause entre articles
adnis-studio retry                        # relance les projets en attente de quota Gemini
adnis-studio library-add photo.jpg --tags "cv, entretien, bureau"
```

Un rendu interrompu reprend où il s'est arrêté : relancer la même commande.

`--low-res` (ou la case « PC modeste ») : rendu 720p sans effet de zoom, pour un Core i5.

---

### Voice Lab : voix clonées FR/EN (facultatif)

Voix naturelles clonées à partir d'enregistrements **autorisés** (OpenVoice V2 + MeloTTS, licences MIT, gratuit, local).
Installées dans un environnement séparé : le studio, espeak-ng et Piper ne sont pas touchés.

```bash
adnis-studio voicelab install        # ajouter --gpu pour une carte NVIDIA
```

Puis menu **Voice Lab** : créer une voix (avec son autorisation), la tester, écrire des dialogues à plusieurs
personnages, générer par lot, exporter en WAV/MP3, sauvegarder/restaurer la bibliothèque. Dans un projet,
choisir la voix off (ou une voix par scène). Guide complet : [docs/voice-lab.md](docs/voice-lab.md).

## Lancer Brio Career : la vague de 20 sujets ★

Le plan de contenu (Google Doc « Brio Career ») prévoit 50 sujets, dont 20 ★ à produire en premier, chacun en vidéo longue + short, en anglais et en français.

Pour chaque sujet ★ :

1. **Écrire l'article source** (c'est aussi l'article du blog). Pour une vidéo de 4 à 5 min, viser **650 à 800 mots**, avec 3 à 5 intertitres `##` (une étape chacun) et, si pertinent, un paragraphe sur un outil **réellement testé**. Le constructeur hors ligne n'invente rien : une vidéo trop courte signifie un article trop court (un avertissement s'affiche).
2. Respecter les notes « VERIFY » du plan (PMI, bourses, tarifs, frais…) : sources officielles et actuelles.
3. Créer le projet EN, relire, valider ; idem en FR à partir de la version française de l'article.
4. Ajouter le **lien produit Adnis** dans la description (le texte `[ADD PRODUCT LINK…]` est signalé tant qu'il n'est pas remplacé) et les liens d'affiliation éventuels, déjà déclarés par la mention automatique.
5. Pilote (Sprint 5) : produire d'abord **4 vidéos**, noter cohérence, visuels, voix, durée, temps de rendu (affiché sur la page) et coût (`cost-report.json`, 0 $ attendu), puis décider go / no-go.

Un exemple d'article est fourni : `samples/tailor-your-cv-with-ai.md` (EN) et `samples/adapter-son-cv-avec-ia.md` (FR).

---

## Règles intégrées (plan Brio Career + brief Video Studio v2)

- **Droits** : aucun projet sans confirmation des droits sur l'article (nom de la personne + base : possédé, sous licence, domaine public).
- **Faits** : Gemini reçoit l'interdiction d'inventer chiffres, outils ou sources ; tout nombre de la narration absent de l'article est listé « À vérifier ».
- **Structure** : accroche ~5 s → problème et promesse ~20 s → 3 à 5 étapes → outil (seulement s'il est dans l'article) → appel à l'action vers le produit Adnis.
- **Transparence** : mentions IA et affiliation dans la description YouTube et l'article WordPress ; `contains_synthetic_media: true` dans les métadonnées.
- **Médias** : uniquement des banques sous licence documentée (Pixabay Content License, Pexels License) ou vos fichiers ; aucun moissonnage du web ; provenance enregistrée (`provenance.json`) et crédits dans la description.
- **Publication** : validation humaine obligatoire ; WordPress en **brouillon uniquement** ; le studio refuse de modifier un article déjà publié ; aucun envoi YouTube automatique.
- **Coûts** : journal de tous les appels (page *Système & coûts*), API payantes bloquées, plafond Gemini quotidien ; en cas de quota épuisé, le projet passe « en attente » ou utilise le mode hors ligne, jamais une API payante.

---

## Architecture

```
adnis_studio/
  ingest.py      texte, URL, PDF, DOCX, HTML → article normalisé
  scriptgen.py   Gemini (gratuit, plafonné) / hors ligne / script manuel → storyboard validé
  media.py       médiathèque, cache, Pixabay, Pexels, cartes de marque, provenance
  tts.py         espeak-ng / Piper / silencieux / voicelab:<voix>
  voicelab/      voix clonées : bibliothèque, dialogues, lots, sauvegardes, client du moteur isolé
  render.py      segments FFmpeg par scène (cache par empreinte), concaténation, sous-titres, musique
  graphics.py    cartes de marque, miniature
  metadata.py    métadonnées YouTube (chapitres), HTML WordPress
  wordpress.py   client REST, brouillons uniquement
  pipeline.py    projets, étapes, validation, rapport de coûts
  batch.py       file de 3 articles max, pause, reprise sur quota
  web/           interface FastAPI
  cli.py         ligne de commande
```

Données : `studio-data/` (projets, cache, médiathèque, journal d'utilisation).

Tests : `pip install -e ".[dev]" && pytest` (Gemini, Pixabay et WordPress simulés ; rendu FFmpeg réel en miniature).

### Choix techniques

- **MoneyPrinterTurbo n'est pas embarqué.** Le brief demandait de le réutiliser ; il est pensé pour des shorts générés par LLM avec MoviePy. Le studio en reprend les idées (banques Pexels/Pixabay, médias perso, cache) dans un moteur FFmpeg direct, plus léger sur un Core i5, qui sait reprendre un rendu interrompu et ne réencoder que les scènes modifiées. À réévaluer si besoin.
- **Durée** : 4 à 5 min (brief Video Studio v2, 22 oct. 2026). Le plan Brio Career évoque 6 à 8 min : modifier `target_seconds`, `min_seconds`, `max_seconds` dans `presets.py`.

---

## Pas encore fait / à faire par Aissata

- Tester en conditions réelles avec **vos** clés Gemini et Pixabay, et votre WordPress LWS (le code est testé avec des réponses simulées).
- Choisir la **voix** : une voix clonée Voice Lab (recommandé, cf. docs/voice-lab.md) ou Piper. espeak-ng est robotique : tests uniquement, la validation d'une vidéo narrée avec espeak est bloquée et éventuellement une **musique** libre de droits.
- Envoi YouTube automatique (privé) : volontairement non fait, à n'ajouter qu'après accord explicite (OAuth Google).
- Mesurer le temps de rendu sur le Core i5 (affiché après chaque rendu). Référence : 2,6 min de vidéo 1080p rendues en ~70 s sur 4 cœurs de serveur.

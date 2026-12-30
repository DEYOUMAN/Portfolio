# Voice Lab: implementation plan

Status: increments 1–6 done. Verified for real on CPU (Linux, Python 3.11, torch 2.2.2): install, offline
self-test, embedding extraction, FR + EN generation from one profile, speed control, dialogue render and a
full video job narrated with a cloned voice. GPU path is implemented but untested here (no GPU).

Upstream issue found: `ToneColorConverter(..., enable_watermark=False)` raises TypeError (the kwarg is
forwarded to the base class). The worker builds the converter without the watermarker instead, so the
`wavmark` dependency is not needed.

## 1. Current architecture (inspected 2026-12-30)

- `adnis_studio/tts.py`: `synthesize(text, wav, language, preset, settings, engine)` with engines
  `espeak` (default), `piper`, `none`. Output is normalized to 48 kHz stereo WAV.
- `pipeline.py` `Job.narrate()`: one WAV per scene, cached by
  `sha1(engine | preset voice | narration)`; renders read `state["audio"][scene_id]`.
- Engine choice: `TTS_ENGINE` in `.env`, or `state["tts_engine"]` per job.
- **There is no Kokoro engine in this repository** (searched every branch). Nothing to preserve
  there; the engine registry below keeps any future or local Kokoro adapter working untouched.
- Main app runs on Python 3.10+ (tested 3.13) with light dependencies (FastAPI, httpx, Pillow).

## 2. Constraints from upstream

| Item | Finding |
|---|---|
| Licences | OpenVoice (V1 + V2) and MeloTTS: MIT, free commercial use. |
| Dependencies | MeloTTS pins `transformers==4.27.4`, Japanese/Chinese/Korean text stacks (imported at load even for FR/EN). OpenVoice pins `numpy==1.22`, `librosa==0.9.1`, `faster-whisper`, `whisper-timestamped`. These conflict with the main app and with Python 3.13. |
| Weights | The old S3 links return 404. OpenVoice V2 converter + base-speaker embeddings: Hugging Face `myshell-ai/OpenVoiceV2`. MeloTTS: `myshell-ai/MeloTTS-English-v3`, `myshell-ai/MeloTTS-French`, plus BERT tokenizers/models (`bert-base-uncased`, `dbmdz/bert-base-french-europeana-cased`). |
| Emotion | V2 has **no** emotion/style control (V1 had 8 English-only styles with its own base speaker). MeloTTS exposes `speed`, `sdp_ratio`, `noise_scale(_w)`: these change variability, not a controllable emotion. |

## 3. Design

### Isolation
- A separate virtual environment `studio-data/voicelab/env` (Python 3.10/3.11), created by
  `adnis-studio voicelab install [--gpu]`. Main app never imports torch/OpenVoice/MeloTTS.
- `voicelab/worker/voicelab_worker.py` runs **inside** that env, long-lived, JSON-lines over
  stdin/stdout. Ops: `ping`, `info`, `extract`, `synth`, `shutdown`.
- OpenVoice is installed `--no-deps`; we do our own reference-audio segmentation (silence split
  with librosa) so faster-whisper / whisper-timestamped / wavmark are not needed.
- A `fake` backend in the same worker (no torch) lets tests run the real protocol in CI.

### Devices
- `--device auto|cpu|cuda`: auto picks CUDA when `torch.cuda.is_available()`.
- Installer: CPU wheels by default, `--gpu` uses the CUDA wheel index.

### Voice profiles (`studio-data/voicelab/profiles/<slug>/`)
- `profile.json`: name, description, character fields (role, notes, colour), default speed,
  languages, consent record, reference files with SHA-256, embedding file, timestamps.
- `references/*.wav` (normalized copies), `embedding.pth` (tone-colour embedding).
- **Consent required**: speaker name, consent basis (self / written consent / licensed),
  confirmed-by, optional consent document. No profile without it.
- One embedding is used for both FR and EN: MeloTTS FR/EN base speaker → tone-colour conversion.

### Features
- Character voice library (profiles + role metadata), profile test page with preview.
- Dialogue editor: `NAME [fr|en] (speed 1.1): text` lines, `(pause 0.8)` lines; renders per-line
  WAV then assembles with pauses; exports WAV/MP3 + line timing JSON + SRT.
- Batch generation: CSV/JSON (`id,voice,language,text,speed`) → folder + ZIP.
- Export WAV and MP3 (FFmpeg, loudness-normalized).
- Expression controls exposed: **speed** and **pauses** only (reliable). Others documented,
  not exposed.
- Backup/restore: ZIP with manifest + SHA-256, version check, path-traversal protection,
  conflict policy (skip / overwrite / rename).

### Video pipeline integration
- New TTS engine `voicelab`: job narration voice = a profile (`tts_engine = "voicelab:<slug>"`).
- Optional per-scene `voice` field in the storyboard (multi-character videos).
- Narration cache key includes the profile embedding hash, so changing a voice re-narrates.
- espeak / piper / none behave exactly as before.

## 4. Increments
1. Library, consent, backup/restore, audio helpers, fake worker + client, tests.
2. Dialogue, batch, exports, tests.
3. Pipeline integration (engine + per-scene voice), tests; existing suite must stay green.
4. Web UI + CLI, tests.
5. Installer + real OpenVoice/MeloTTS worker; real CPU run of extract + FR/EN synth
   (needs network access to huggingface.co; PyPI CPU torch works, download.pytorch.org preferred).
6. Docs (install Windows/macOS/Linux, GPU, troubleshooting, emotion findings).

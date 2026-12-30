#!/usr/bin/env python3
"""Download Voice Lab weights (runs inside the Voice Lab environment, needs huggingface.co once).

Everything lands under --models (checkpoints) and HF_HOME / NLTK_DATA (tokenizers, BERT, NLTK data),
so that the worker can run with HF_HUB_OFFLINE=1 afterwards.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

CHECKPOINTS = {
    # local folder: (repo, allow_patterns)
    "OpenVoiceV2": ("myshell-ai/OpenVoiceV2", ["converter/*", "base_speakers/ses/en-newest.pth",
                                               "base_speakers/ses/fr.pth"]),
    "MeloTTS-English-v3": ("myshell-ai/MeloTTS-English-v3", ["config.json", "checkpoint.pth"]),
    "MeloTTS-French": ("myshell-ai/MeloTTS-French", ["config.json", "checkpoint.pth"]),
}
# BERT models MeloTTS runs for EN and FR prosody (weights + tokenizer)
BERT_FULL = ["bert-base-uncased", "dbmdz/bert-base-french-europeana-cased"]
# MeloTTS imports every language at start-up and loads these tokenizers immediately (small files)
TOKENIZERS_ONLY = ["bert-base-multilingual-uncased", "tohoku-nlp/bert-base-japanese-v3", "kykim/bert-kor-base",
                   "dccuchile/bert-base-spanish-wwm-uncased"]
NLTK = ["averaged_perceptron_tagger", "cmudict"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    args = ap.parse_args()
    from huggingface_hub import snapshot_download

    models = Path(args.models)
    models.mkdir(parents=True, exist_ok=True)
    for folder, (repo, patterns) in CHECKPOINTS.items():
        print(f"[models] {repo} -> {models / folder}", flush=True)
        snapshot_download(repo, local_dir=str(models / folder), allow_patterns=patterns)
    for repo in BERT_FULL:
        print(f"[bert] {repo}", flush=True)
        snapshot_download(repo, allow_patterns=["*.json", "*.txt", "pytorch_model.bin"])
    for repo in TOKENIZERS_ONLY:
        print(f"[tokenizer] {repo}", flush=True)
        snapshot_download(repo, allow_patterns=["*.json", "*.txt", "*.model"])
    import nltk

    for pkg in NLTK:
        print(f"[nltk] {pkg}", flush=True)
        if not nltk.download(pkg, quiet=True):
            print(f"failed to download NLTK data {pkg}", file=sys.stderr)
            return 1
    print("[done]", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

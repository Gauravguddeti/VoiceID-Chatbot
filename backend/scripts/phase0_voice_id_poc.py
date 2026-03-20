from __future__ import annotations

import argparse

import numpy as np

from app.config import get_settings
from app.services.voice_stack import VoiceIdentifier


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 0 voice ID proof of concept")
    parser.add_argument("--voice-a", help="Debug voice token or speaker label for person A", required=True)
    parser.add_argument("--voice-b", help="Debug voice token or speaker label for person B", required=True)
    parser.add_argument("--probe", help="Debug voice token to compare against A and B", required=True)
    args = parser.parse_args()

    settings = get_settings()
    identifier = VoiceIdentifier(settings)

    emb_a = identifier.extract_embedding(voice_token=args.voice_a)
    emb_b = identifier.extract_embedding(voice_token=args.voice_b)
    emb_probe = identifier.extract_embedding(voice_token=args.probe)

    same_score = cosine(emb_a, emb_probe)
    other_score = cosine(emb_b, emb_probe)
    winner = args.voice_a if same_score >= other_score else args.voice_b

    print(f"A vs probe: {same_score:.3f}")
    print(f"B vs probe: {other_score:.3f}")
    print(f"Closest speaker: {winner}")
    if not identifier.available():
        print(
            "Resemblyzer/audio decoding is not installed yet, so this script used deterministic debug voice tokens. "
            "Once dependencies are installed, replace the tokens with real microphone capture in the Phase 1 pipeline."
        )


def cosine(left: list[float], right: list[float]) -> float:
    left_vector = np.array(left)
    right_vector = np.array(right)
    denom = np.linalg.norm(left_vector) * np.linalg.norm(right_vector)
    if denom == 0:
        return 0.0
    return float(np.dot(left_vector, right_vector) / denom)


if __name__ == "__main__":
    main()

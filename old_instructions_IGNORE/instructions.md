Here’s a tiny but fully functional FastAPI microservice that:

Accepts a single word and a short audio clip (base64-encoded WAV, 16 kHz mono).

Uses torchaudio’s CTC forced alignment with the MMS_FA bundle to align the word’s characters to the audio and compute per-“phoneme” scores (here: per character token, as a practical MVP proxy). 

Returns a word-level pronunciation score and a verdict (correct/retry/struggle) plus token spans.

It’s not perfectly phoneme-level (we’re using graphemes via MMS_FA’s label dictionary), but it’s a very close, real-time-capable MVP that you can drop into your system. Later, you can swap in a phoneme-level FA bundle (e.g. Wav2Vec2FABundle) with a language-specific phone dictionary.

1. Requirements

requirements.txt:

fastapi
uvicorn[standard]
torch
torchaudio
pydantic


Note: torchaudio.pipelines.MMS_FA is ~1.1 GB when downloaded the first time (see docs). 
PyTorch Documentation

You’ll also need system deps for PyTorch/torchaudio (CUDA optional).


2. FastAPI microservice (main.py)

This file defines:

Startup: loads the MMS_FA model, labels, and dictionary.

POST /score_word: takes { word, audio_base64 }, performs forced alignment, computes scores, returns JSON.

# main.py
import base64
import io
import os
from typing import List

import torch
import torchaudio
import torchaudio.functional as F
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

# -------------------------
# Config / model loading
# -------------------------

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
TARGET_SR = 16_000  # MMS_FA is trained at 16 kHz

# Load MMS_FA forced-alignment bundle
# See torchaudio CTC forced alignment tutorial. :contentReference[oaicite:3]{index=3}
bundle = torchaudio.pipelines.MMS_FA
model = bundle.get_model(with_star=False).to(DEVICE).eval()
LABELS = bundle.get_labels(star=None)   # index -> label (chars + '-')
DICT = bundle.get_dict(star=None)       # label -> index

# -------------------------
# Pydantic models
# -------------------------

class ScoreRequest(BaseModel):
    word: str
    # base64-encoded WAV bytes (mono, any sample rate, will be resampled to 16 kHz)
    audio_base64: str


class TokenScore(BaseModel):
    token: str      # character token (proxy for phoneme)
    start_frame: int
    end_frame: int
    score: float    # 0..1 (probability)


class ScoreResponse(BaseModel):
    word: str
    word_score: float    # 0..1
    verdict: str         # "correct", "retry", "struggle"
    tokens: List[TokenScore]


# -------------------------
# Helper functions
# -------------------------

def decode_audio_from_base64(b64: str) -> torch.Tensor:
    """
    Decode base64-encoded WAV -> mono float32 tensor at TARGET_SR.
    Returns tensor shape: [1, num_samples].
    """
    try:
        audio_bytes = base64.b64decode(b64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid base64 audio: {e}")

    try:
        waveform, sr = torchaudio.load(io.BytesIO(audio_bytes))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not read audio: {e}")

    # convert to mono
    if waveform.shape[0] > 1:
        waveform = waveform.mean(dim=0, keepdim=True)

    # resample if needed
    if sr != TARGET_SR:
        waveform = torchaudio.functional.resample(waveform, sr, TARGET_SR)

    return waveform


def tokenize_word(word: str):
    """
    Tokenize a word into MMS_FA label indices (grapheme-level).
    Characters not in the dictionary are skipped.
    """
    tokens = []
    for c in word.lower():
        if c in DICT:
            tokens.append(DICT[c])
    if not tokens:
        raise HTTPException(status_code=400, detail=f"No valid tokens for word '{word}' with MMS_FA dictionary.")
    return tokens


def emissions_from_waveform(waveform: torch.Tensor) -> torch.Tensor:
    """
    Run MMS_FA model to obtain emission logits (log-probs).
    Output: [1, T, C] log probabilities.
    """
    waveform = waveform.to(DEVICE)
    with torch.inference_mode():
        emission, _ = model(waveform)
    # forced_align expects log-probs; MMS_FA already returns logits; apply log_softmax for safety
    log_probs = torch.nn.functional.log_softmax(emission, dim=-1)
    return log_probs


def align_and_score_word(word: str, waveform: torch.Tensor):
    """
    Align the given word (grapheme tokens) to the waveform using CTC forced alignment,
    then compute per-token scores and a word-level pronunciation score.

    Returns: (word_score (float), list[TokenScore])
    """
    # 1. Get emission log-probs
    log_probs = emissions_from_waveform(waveform)  # [1, T, C]
    T = log_probs.shape[1]

    # 2. Tokenize transcript -> targets
    # For this MVP, transcript is just the single word (sequence of characters).
    token_ids = tokenize_word(word)
    targets = torch.tensor([token_ids], dtype=torch.int32, device=DEVICE)  # [1, L]

    # 3. Run forced alignment: returns frame-level alignment tokens + scores
    # See docs: F.forced_align(emission, targets, blank=0) :contentReference[oaicite:4]{index=4}
    alignments, scores = F.forced_align(log_probs, targets, blank=0)
    alignments = alignments[0]  # [T]
    scores = scores[0]          # [T] (log-probabilities per frame)

    # 4. Merge tokens to get TokenSpan objects with averaged scores
    token_spans = F.merge_tokens(alignments, scores, blank=0)  # list[TokenSpan] :contentReference[oaicite:5]{index=5}

    # 5. Convert spans to token scores (filter out blanks '-')
    token_scores: List[TokenScore] = []
    probs_for_word = []

    for span in token_spans:
        label_idx = span.token  # int
        if label_idx < 0 or label_idx >= len(LABELS):
            continue
        label = LABELS[label_idx]
        if label == "-":
            continue  # CTC blank

        # span.score is log-prob by default in the tutorial; we exponentiate to get probability
        prob = float(torch.exp(torch.tensor(span.score)))
        probs_for_word.append(prob)

        token_scores.append(
            TokenScore(
                token=label,
                start_frame=span.start,
                end_frame=span.end,
                score=prob,
            )
        )

    if not probs_for_word:
        # If alignment totally failed, treat as very low score
        return 0.0, token_scores

    # 6. Word-level pronunciation score (mean token probability)
    word_score = float(sum(probs_for_word) / len(probs_for_word))
    return word_score, token_scores


def verdict_from_score(score: float) -> str:
    """
    Simple heuristic thresholds for MVP.
    score ~ average token probability (0..1).
    """
    if score >= 0.85:
        return "correct"
    if score >= 0.65:
        return "retry"
    return "struggle"


# -------------------------
# FastAPI app + endpoint
# -------------------------

app = FastAPI(title="Pronunciation Scoring Service (MVP)",
              description="CTC forced alignment-based pronunciation scorer for a single word.",
              version="0.1.0")


@app.post("/score_word", response_model=ScoreResponse)
def score_word(req: ScoreRequest):
    """
    Score pronunciation for a single word from a short audio clip.

    Request:
    {
      "word": "cat",
      "audio_base64": "<base64 of 16kHz mono WAV>"
    }

    Response:
    {
      "word": "cat",
      "word_score": 0.92,
      "verdict": "correct",
      "tokens": [
        {"token": "c", "start_frame": 10, "end_frame": 15, "score": 0.95},
        {"token": "a", "start_frame": 16, "end_frame": 25, "score": 0.90},
        {"token": "t", "start_frame": 26, "end_frame": 32, "score": 0.92}
      ]
    }
    """
    if not req.word or not req.audio_base64:
        raise HTTPException(status_code=400, detail="Both 'word' and 'audio_base64' are required.")

    waveform = decode_audio_from_base64(req.audio_base64)

    # For MVP assume audio chunk roughly covers this single word.
    word_score, token_scores = align_and_score_word(req.word, waveform)
    verdict = verdict_from_score(word_score)

    return ScoreResponse(
        word=req.word,
        word_score=word_score,
        verdict=verdict,
        tokens=token_scores,
    )


# Run the service
uvicorn main:app --host 0.0.0.0 --port 8000


4. Example client call (Python)

This shows how your front-end or gateway can call the service for one word:

import base64
import requests
import soundfile as sf  # pip install soundfile

# 1) Load a short WAV (just the user saying "cat")
data, sr = sf.read("cat_word.wav")
# convert to mono/16k if needed
import numpy as np
if data.ndim > 1:
    data = data.mean(axis=1)
if sr != 16000:
    import librosa
    data = librosa.resample(data, orig_sr=sr, target_sr=16000)
    sr = 16000

# 2) Re-encode to WAV bytes
import io
buf = io.BytesIO()
sf.write(buf, data, sr, format="WAV")
wav_bytes = buf.getvalue()
b64 = base64.b64encode(wav_bytes).decode("ascii")

payload = {
    "word": "cat",
    "audio_base64": b64
}

resp = requests.post("http://localhost:8000/score_word", json=payload)
print(resp.json())


You’ll get something like:

{
  "word": "cat",
  "word_score": 0.91,
  "verdict": "correct",
  "tokens": [
    {"token":"c","start_frame":12,"end_frame":18,"score":0.94},
    {"token":"a","start_frame":19,"end_frame":27,"score":0.89},
    {"token":"t","start_frame":28,"end_frame":35,"score":0.92}
  ]
}

5. How this plugs into your app

For your reading tutor:

For each current word, your middle-layer (gateway) can:

Buffer ~0.6–1.0 s of audio for that word.

Call POST /score_word with word + base64 audio chunk.

Use verdict to decide:

correct → advance highlight.

retry → ask child to try again or slow down.

struggle → trigger tutor tools (TTS pronunciation, syllable breakdown, etc).

The LLM tutor brain is only called when verdict != correct (or after repeated struggles), so it stays out of the hot path.

If you’d like, next step I can:

Add a WebSocket variant so you can stream raw PCM frames and get scores back continuously, or

Extend this to multi-word excerpts (current word + context) while still scoring the current word first.
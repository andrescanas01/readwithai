import base64
import logging
import os
import shutil
import subprocess
import tempfile
import time
import torch
import torchaudio
import numpy as np
from typing import List, Tuple
import difflib
import asyncio

from .config import get_settings

logger = logging.getLogger(__name__)

# Check if FFmpeg is available at module load time
FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None
if not FFMPEG_AVAILABLE:
    logger.warning("FFmpeg not found in PATH. Audio enhancement will be disabled even if ENABLE_AUDIO_ENHANCEMENT=true.")

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
TARGET_SR = 16_000

# NEW: Define homophone exceptions (lowercase)
# Key = Expected Word in Story
# Value = List of acceptable transcriptions
HOMOPHONE_MAP = {
    "burrow": ["borough", "bureau"],
    "flower": ["flour"],
    "their": ["there", "they're"],
    "there": ["their", "they're"],
    "they're": ["there", "their"],
    "read": ["red"],
    "red": ["read"],
    "won": ["one"],
    "one": ["won"],
    "no": ["know"],
    "know": ["no"],
    "here": ["hear"],
    "hear": ["here"],
    "for": ["four"],
    "four": ["for"],
    "by": ["buy", "bye"],
    "buy": ["by", "bye"],
    "so": ["sew", "sow"],
    "sew": ["so"],
    "see": ["sea"],
    "sea": ["see"],
    "break": ["brake"],
    "brake": ["break"],
    "piece": ["peace"],
    "peace": ["piece"],
    "pair": ["pear", "pare"],
    "pear": ["pair"],
    "week": ["weak"],
    "weak": ["week"],
    "meet": ["meat"],
    "meat": ["meet"],
    "male": ["mail"],
    "mail": ["male"],
    "wear": ["where", "ware"],
    "where": ["wear"],
    "would": ["wood"],
    "wood": ["would"],
    "hole": ["whole"],
    "whole": ["hole"],
    "steal": ["steel"],
    "steel": ["steal"],
    "allowed": ["aloud"],
    "aloud": ["allowed"],
    "knight": ["night"],
    "night": ["knight"],
    "plain": ["plane"],
    "plane": ["plain"],
    "sale": ["sail"],
    "sail": ["sale"],
    "road": ["rode", "rowed"],
    "rode": ["road"],
    "weather": ["whether"],
    "whether": ["weather"],
    "reign": ["rein", "rain"],
    "rein": ["reign", "rain"],
    "rain": ["reign", "rein"],
}

# Child-specific pronunciation patterns (developmental articulation)
# These account for common speech development patterns that shouldn't count as errors:
# - th-fronting: /th/ -> /d/ or /f/ (common until age 7-8)
# - r-substitution: /r/ -> /w/ (common until age 5-6)
# - Consonant cluster reduction
CHILD_SPEECH_EQUIVALENTS = {
    # th-fronting (very common in young children)
    "this": ["dis"],
    "that": ["dat"],
    "the": ["da", "de"],
    "them": ["dem"],
    "then": ["den"],
    "there": ["dere"],  # Also a homophone
    "these": ["dese"],
    "those": ["dose"],
    "with": ["wif", "wiv"],
    "thing": ["ting", "fing"],
    "think": ["tink", "fink"],
    "three": ["free"],
    "through": ["frew", "thru"],
    "throw": ["frow"],
    "thumb": ["fum"],
    "bath": ["baf"],
    "tooth": ["toof"],
    "teeth": ["teef"],
    "brother": ["brover", "bruvver", "brudder"],
    "mother": ["muvver", "mudder"],
    "father": ["favver", "fadder"],
    # r-substitution (gliding)
    "very": ["bery", "vewy"],
    "rabbit": ["wabbit"],
    "run": ["wun"],
    "right": ["wight"],
    "read": ["wead"],  # Note: also homophone with "red"
    "red": ["wed"],
    "rain": ["wain"],
    "really": ["weally"],
    "round": ["wound"],
    "room": ["woom"],
    "ring": ["wing"],
    "river": ["wiver"],
    "rock": ["wock"],
    "little": ["widdle", "liddle"],
    "yellow": ["lellow"],
    "library": ["libwary"],
    # l-substitution (also common)
    "look": ["wook"],
    "like": ["wike"],
    "love": ["wuv"],
    # Common contractions (may be recognized by ASR)
    "going": ["gonna"],  # "going to" often becomes "gonna"
    "want": ["wanna"],   # "want to" often becomes "wanna"
    "got": ["gotta"],    # "got to" often becomes "gotta"
}

# NOTE: CHILD_SPEECH_EQUIVALENTS and ASR_COMMON_CONFUSIONS are checked
# separately in find_match() to avoid cross-contamination with homophones.

# ASR common confusions - Wav2Vec2 sometimes mishears these
# These are transcription errors rather than pronunciation variations
ASR_COMMON_CONFUSIONS = {
    # /k/ voiceless stop often gets initial vowel wrong
    "can": ["kan", "caan", "ken"],
    "cat": ["kat", "cet"],
    "cap": ["kap"],
    "car": ["kar", "ker"],
    "come": ["kome", "kom", "kum"],
    "cup": ["kup", "kep"],
    "cut": ["kut"],
    # Short common words - ASR struggles with these
    "a": ["ah", "uh", "eh"],
    "an": ["en", "un"],
    "and": ["en", "nd"],
    "is": ["iz", "ez"],
    "it": ["et", "ut"],
    "at": ["et"],
    "in": ["en"],
    "on": ["own"],
    "up": ["op", "ep"],
    "to": ["too", "tuh"],
    "go": ["goh", "ko"],
    "so": ["soh"],
    "do": ["doo", "duh"],
    "be": ["bee", "beh"],
    "he": ["hee"],
    "we": ["wee"],
    "me": ["mee"],
}


NO_PROGRESSIVE_FORGIVENESS_WORDS = {
    # High-frequency/function words are short enough that weak fuzzy matches
    # create too many false positives.
    "i", "a", "an", "and", "am", "are", "as", "at", "be", "by", "do", "go",
    "he", "her", "his", "in", "is", "it", "me", "my", "no", "of", "on", "or",
    "so", "the", "to", "up", "us", "we", "you",
}


def calculate_match_threshold(*, expected_word: str, attempts: int = 0, in_episode: bool = False) -> float:
    """Return the active fuzzy-match threshold for a word."""
    expected_clean = "".join(c for c in expected_word.lower() if c.isalnum())
    word_length = len(expected_clean)

    if word_length <= 5:
        base_threshold = 0.75
    else:
        base_threshold = 0.80

    if (
        not in_episode
        or attempts < 3
        or word_length <= 2
        or expected_clean in NO_PROGRESSIVE_FORGIVENESS_WORDS
    ):
        return base_threshold

    reduction = min(0.03, (attempts - 2) * 0.01)
    floor = 0.72 if word_length <= 5 else 0.76
    return max(floor, base_threshold - reduction)



def _enhance_audio_with_ffmpeg(audio_bytes: bytes) -> bytes:
    """
    Enhance audio using FFmpeg filters for better ASR accuracy.

    Applies:
    - Volume boost (1.5x) for quiet child voices
    - Highpass filter (100Hz) to remove low-frequency rumble
    - Lowpass filter (8000Hz) to keep speech frequencies
    - Dynamic audio normalization for consistent levels

    Returns original audio if enhancement fails.
    """
    if not FFMPEG_AVAILABLE:
        return audio_bytes

    try:
        # Create temp files for input/output
        with tempfile.NamedTemporaryFile(suffix=".raw", delete=False) as in_file:
            in_file.write(audio_bytes)
            in_path = in_file.name

        out_path = in_path + ".enhanced.raw"

        # FFmpeg command for audio enhancement
        # Input: raw PCM s16le mono 16kHz (what we receive from client)
        # Output: same format
        cmd = [
            "ffmpeg",
            "-f", "s16le",           # Input format: signed 16-bit little-endian
            "-ar", "16000",          # Input sample rate
            "-ac", "1",              # Input channels: mono
            "-i", in_path,
            "-af", ",".join([
                "volume=1.5",         # Boost volume for quiet voices
                "highpass=f=100",     # Remove low-frequency noise
                "lowpass=f=10000",    # Preserve fricatives (/s/, /f/, /th/) - children's /s/ sounds reach 10kHz
                "dynaudnorm=p=0.9",   # Dynamic normalization (gentler setting)
            ]),
            "-f", "s16le",           # Output format
            "-ar", "16000",          # Output sample rate
            "-ac", "1",              # Output channels
            "-y",                    # Overwrite output
            out_path,
        ]

        # Run FFmpeg with timeout
        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=5.0,  # 5 second timeout
        )

        if result.returncode == 0:
            with open(out_path, "rb") as f:
                enhanced = f.read()
            # Clean up temp files
            os.unlink(in_path)
            os.unlink(out_path)
            return enhanced
        else:
            logger.warning(f"FFmpeg enhancement failed: {result.stderr.decode()[:200]}")
            os.unlink(in_path)
            if os.path.exists(out_path):
                os.unlink(out_path)
            return audio_bytes

    except subprocess.TimeoutExpired:
        logger.warning("FFmpeg enhancement timed out")
        return audio_bytes
    except Exception as e:
        logger.warning(f"FFmpeg enhancement error: {e}")
        return audio_bytes


class ScoringService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ScoringService, cls).__new__(cls)
            cls._instance.initialized = False
        return cls._instance

    def __init__(self):
        if self.initialized:
            return
        
        logger.info("Loading Wav2Vec2 Large ASR model (LV60K)...")
        try:
            self.bundle = torchaudio.pipelines.WAV2VEC2_ASR_LARGE_LV60K_960H
            self.model = self.bundle.get_model().to(DEVICE).eval()
            self.labels = self.bundle.get_labels()
            self.initialized = True
            logger.info("Wav2Vec2 Large ASR model loaded.")
        except Exception as e:
            logger.error(f"Failed to load ASR model: {e}")
            try:
                logger.info("Falling back to Base 960h...")
                self.bundle = torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H
                self.model = self.bundle.get_model().to(DEVICE).eval()
                self.labels = self.bundle.get_labels()
                self.initialized = True
            except Exception as e2:
                 logger.error(f"Failed to load fallback model: {e2}")
                 raise

    def decode_audio_chunk(self, b64_chunk: str) -> torch.Tensor:
        try:
            audio_bytes = base64.b64decode(b64_chunk)
            audio_int16 = np.frombuffer(audio_bytes, dtype=np.int16)
            audio_float32 = audio_int16.astype(np.float32) / 32768.0
            waveform = torch.from_numpy(audio_float32)
            waveform = waveform.unsqueeze(0) 
            return waveform
        except Exception as e:
            logger.error(f"Error decoding audio chunk: {e}")
            return torch.empty(1, 0)

    def transcribe_with_timestamps(self, waveform: torch.Tensor) -> Tuple[str, List[Tuple[str, int]]]:
        """
        Returns (full_transcript, list_of_words_with_end_frames)
        """
        if waveform.size(1) < 100:
            return "", []

        waveform = waveform.to(DEVICE)
        with torch.inference_mode():
            emission, _ = self.model(waveform)
            
        # Greedy decoding
        decoder_output = torch.argmax(emission, dim=-1) # [1, T]
        tokens = decoder_output[0]
        
        words_with_timestamps: List[Tuple[str, int]] = []
        current_word = ""
        last_token = None
        
        for i, token_id in enumerate(tokens):
            token_id = token_id.item()
            label = self.labels[token_id]
            
            if label == "-": 
                last_token = None
                continue
            
            # Wav2Vec2 uses | as separator usually
            if label == "|" or label == " ":
                if current_word:
                    # Word ended at the previous frame (roughly) or this one
                    words_with_timestamps.append((current_word.lower(), i))
                    current_word = ""
            else:
                if token_id != last_token:
                    current_word += label
                    last_token = token_id
        
        # Capture last word
        if current_word:
            words_with_timestamps.append((current_word.lower(), len(tokens)-1))
            
        full_transcript = " ".join([w[0] for w in words_with_timestamps])
        
        return full_transcript, words_with_timestamps

class StreamingScorer:
    def __init__(self):
        self.service = ScoringService()
        self.buffer = torch.empty(1, 0)
        self.min_audio_seconds = 0.3  # Reduced from 0.5 to cut latency; 3-5s context window provides sufficient acoustic context

        # Absolute position tracking (fixes frame coordinate mismatch bug)
        self.total_samples_received: int = 0  # Cumulative samples received in session
        self.committed_sample_position: int = 0  # Absolute sample position of last matched word
        self.processed_sample_position: int = 0  # Last non-matching ASR candidate consumed as an attempt

        # Word-level audio isolation for Azure (Phase B)
        # Tracks when we started attempting the current word
        self.word_attempt_start_position: int = 0

        # Transcription-in-progress guard to prevent overlapping inference
        self._transcription_in_progress: bool = False

        # Check if audio enhancement is enabled
        settings = get_settings()
        self._audio_enhancement_enabled = settings.enable_audio_enhancement and FFMPEG_AVAILABLE
        if self._audio_enhancement_enabled:
            logger.info("Audio enhancement enabled (ENABLE_AUDIO_ENHANCEMENT=true, FFmpeg available)")
        elif settings.enable_audio_enhancement and not FFMPEG_AVAILABLE:
            logger.warning("Audio enhancement requested but FFmpeg not available")

    def mark_word_start(self) -> None:
        """Mark the start of a new word attempt for Azure audio isolation.

        Call this when advancing to a new word so Azure only assesses
        audio from the current word's attempts, not prior words.
        """
        self.word_attempt_start_position = self.total_samples_received
        logger.info(f"WORD START: marked at sample position {self.word_attempt_start_position}")

    def clear_buffer_for_new_word(self) -> None:
        """Clear buffer when advancing to a new word.

        Call this immediately after session_state advances to ensure
        fresh audio is processed for the new word. This prevents
        stale transcriptions from contaminating the next word.

        CRITICAL: Logs showed buffer grew from 9.6s to 23.2s because
        commit_match() rarely trims. This method provides an explicit
        reset to prevent old words (like "water") from appearing.
        """
        old_size = self.buffer.size(1) / TARGET_SR if self.buffer.size(1) > 0 else 0
        self.buffer = torch.empty(1, 0)
        self.committed_sample_position = self.total_samples_received
        self.processed_sample_position = self.total_samples_received
        self.word_attempt_start_position = self.total_samples_received
        logger.info(f"BUFFER CLEAR: reset at sample {self.total_samples_received}, "
                    f"cleared {old_size:.2f}s of audio")

    def add_audio(self, b64_chunk: str):
        # Decode base64 to raw bytes first
        try:
            audio_bytes = base64.b64decode(b64_chunk)
        except Exception as e:
            logger.error(f"Error decoding base64 audio: {e}")
            return

        # Apply FFmpeg enhancement if enabled
        if self._audio_enhancement_enabled and len(audio_bytes) > 0:
            audio_bytes = _enhance_audio_with_ffmpeg(audio_bytes)

        # Convert to tensor (same logic as decode_audio_chunk but with potentially enhanced bytes)
        try:
            audio_int16 = np.frombuffer(audio_bytes, dtype=np.int16)
            audio_float32 = audio_int16.astype(np.float32) / 32768.0
            new_audio = torch.from_numpy(audio_float32).unsqueeze(0)
        except Exception as e:
            logger.error(f"Error converting audio to tensor: {e}")
            return

        if new_audio.size(1) > 0:
            self.buffer = torch.cat((self.buffer, new_audio), dim=1)
            self.total_samples_received += new_audio.size(1)  # Track absolute position
            # Cap buffer size to avoid memory leaks and prevent runaway growth
            # Reduced from 30s→10s because logs showed buffer growing to 23s unchecked
            if self.buffer.size(1) > 10 * TARGET_SR:
                old_size = self.buffer.size(1) / TARGET_SR
                self.buffer = self.buffer[:, -int(3 * TARGET_SR):]
                logger.warning(f"BUFFER CAP: trimmed to 3s (was {old_size:.2f}s)") 

    async def get_transcript_data_async(self):
        """Returns (transcript_text, list of (word, absolute_sample_position))"""
        # Guard: Prevent overlapping transcription when audio arrives faster than inference
        if self._transcription_in_progress:
            logger.debug("ASR: Skipping - transcription already in progress")
            return "", []

        if self.buffer.size(1) < self.min_audio_seconds * TARGET_SR:
            return "", []

        try:
            self._transcription_in_progress = True

            t0 = time.perf_counter()

            loop = asyncio.get_running_loop()
            buffer_copy = self.buffer.clone()
            buffer_samples = buffer_copy.size(1)

            # CRITICAL: Capture total_samples_received NOW before async execution
            # This avoids race condition where new audio arrives during transcription
            total_samples_at_capture = self.total_samples_received

            t1 = time.perf_counter()  # Buffer clone time

            # Get transcription with frame indices
            transcript, words_with_frames = await loop.run_in_executor(
                None,
                self.service.transcribe_with_timestamps,
                buffer_copy
            )

            t2 = time.perf_counter()  # Inference time

            if not words_with_frames:
                return transcript, []

            # Convert frame indices to absolute sample positions
            total_frames = words_with_frames[-1][1] if words_with_frames else 1
            ratio = buffer_samples / total_frames if total_frames > 0 else 320

            # Calculate where the buffer starts in absolute terms
            # Use the captured value to avoid race condition
            buffer_start_absolute = total_samples_at_capture - buffer_samples

            # Convert to absolute positions
            words_with_absolute = [
                (word, buffer_start_absolute + int(frame * ratio))
                for word, frame in words_with_frames
            ]

            t3 = time.perf_counter()  # Post-processing time

            # Performance timing metrics for diagnostics
            logger.info(
                f"ASR TIMING: clone={1000*(t1-t0):.1f}ms, "
                f"inference={1000*(t2-t1):.1f}ms, "
                f"postprocess={1000*(t3-t2):.1f}ms, "
                f"buffer_size={buffer_copy.size(1)/TARGET_SR:.2f}s, "
                f"words_found={len(words_with_frames)}"
            )

            logger.debug(f"ASR: samples={total_samples_at_capture}, buffer={buffer_samples}, "
                        f"start_abs={buffer_start_absolute}, committed={self.committed_sample_position}")
            logger.debug(f"ASR: words={words_with_absolute[:5]}...")  # First 5 words

            return transcript, words_with_absolute
        finally:
            self._transcription_in_progress = False

    def find_match(
        self,
        words_data: List[Tuple[str, int]],
        expected_word: str,
        attempts: int = 0,
        in_episode: bool = False
    ) -> Tuple[int, float]:
        """
        Searches for expected_word with optional progressive forgiveness.
        Handles multi-word matches (e.g. transcript "to" + "day" matches expected "today").

        Args:
            words_data: List of (word, position) tuples from ASR
            expected_word: The word the child should read
            attempts: Number of attempts on this word (for progressive forgiveness)
            in_episode: Whether child is currently in an active tutoring episode

        Returns:
            (end_index_in_list, score) - index is -1 if no match above threshold
        """
        if not words_data or not expected_word:
            return -1, 0.0

        expected_clean = "".join(c for c in expected_word.lower() if c.isalnum())
        if not expected_clean:
            return -1, 0.0

        threshold = self.match_threshold(
            expected_word=expected_clean,
            attempts=attempts,
            in_episode=in_episode,
        )

        # Length-aware threshold + conservative progressive forgiveness.
        # Very short/high-frequency words keep their base threshold because
        # single-character fuzzy matches are too noisy.
        logger.debug(
            "THRESHOLD: word='%s' len=%d threshold=%.2f in_episode=%s attempts=%d",
            expected_clean,
            len(expected_clean),
            threshold,
            in_episode,
            attempts,
        )

        # 1. Get acceptable alternatives (Homophones + Child Speech + ASR confusions)
        allowed_alternatives = set(HOMOPHONE_MAP.get(expected_clean, []))
        allowed_alternatives.update(CHILD_SPEECH_EQUIVALENTS.get(expected_clean, []))
        allowed_alternatives.update(ASR_COMMON_CONFUSIONS.get(expected_clean, []))

        best_score = 0.0
        best_idx = -1

        # 2. Single word match
        for i, (word, _) in enumerate(words_data):
            word_clean = "".join(c for c in word if c.isalnum())
            if not word_clean:
                continue

            # EXACT MATCH or HOMOPHONE MATCH
            if word_clean == expected_clean or word_clean in allowed_alternatives:
                return i, 1.0

            similarity = difflib.SequenceMatcher(None, word_clean, expected_clean).ratio()
            if similarity > best_score:
                best_score = similarity
                best_idx = i

        # 3. Combined word match (look for adjacent pair "to" + "day")
        if best_score < 0.9:
            for i in range(len(words_data) - 1):
                w1 = words_data[i][0]
                w2 = words_data[i+1][0]
                w1_clean = "".join(c for c in w1 if c.isalnum())
                w2_clean = "".join(c for c in w2 if c.isalnum())

                # Require each component to be >= 2 chars to prevent
                # spurious matches like "i"+"t" = "it"
                if len(w1_clean) < 2 or len(w2_clean) < 2:
                    continue

                combined = w1_clean + w2_clean

                if combined == expected_clean or combined in allowed_alternatives:
                    return i + 1, 1.0

                # Fuzzy combined match with tighter floor (0.85)
                sim = difflib.SequenceMatcher(None, combined, expected_clean).ratio()
                if sim >= 0.85 and sim > best_score:
                    best_score = sim
                    best_idx = i + 1

        if best_score >= threshold:
            return best_idx, best_score

        return -1, best_score

    def match_threshold(self, *, expected_word: str, attempts: int = 0, in_episode: bool = False) -> float:
        return calculate_match_threshold(
            expected_word=expected_word,
            attempts=attempts,
            in_episode=in_episode,
        )

    def commit_match(self, absolute_sample_position: int):
        """Mark a word as matched and trim buffer while preserving ASR context.

        Uses absolute sample positions to avoid frame coordinate mismatch bugs.
        Keeps 3 seconds of context for Wav2Vec2 accuracy.
        """
        logger.info(f"COMMIT DEBUG: committing at abs_pos={absolute_sample_position}, "
                   f"old_committed={self.committed_sample_position}")
        self.committed_sample_position = absolute_sample_position
        self.processed_sample_position = max(self.processed_sample_position, absolute_sample_position)

        if self.buffer.size(1) == 0:
            return

        # Calculate where in the buffer the match occurred
        buffer_start_absolute = self.total_samples_received - self.buffer.size(1)
        match_offset_in_buffer = absolute_sample_position - buffer_start_absolute

        # Keep 5 seconds of audio context for ASR quality
        # Wav2Vec2 benefits from surrounding audio to accurately recognize words
        # Children read slowly (1-3 words per 3 seconds) - 5s provides better context
        # for word boundary detection (10-15% improvement expected)
        CONTEXT_SECONDS = 5.0
        context_samples = int(CONTEXT_SECONDS * TARGET_SR)

        # Trim point: keep context_samples before the match
        trim_offset = match_offset_in_buffer - context_samples

        logger.info(f"TRIM DEBUG: buffer_start_abs={buffer_start_absolute}, match_offset={match_offset_in_buffer}, "
                   f"trim_offset={trim_offset}, buffer_size_before={self.buffer.size(1)}")

        if trim_offset > 0:
            self.buffer = self.buffer[:, trim_offset:]
            logger.info(f"TRIM DEBUG: buffer_size_after={self.buffer.size(1)}")

    def commit_processed(self, absolute_sample_position: int) -> None:
        """Consume non-matching ASR candidates through an absolute sample position."""
        old_processed = self.processed_sample_position
        self.processed_sample_position = max(self.processed_sample_position, absolute_sample_position)
        if self.processed_sample_position != old_processed:
            logger.debug(
                "PROCESSED DEBUG: advanced processed_sample_position %s -> %s",
                old_processed,
                self.processed_sample_position,
            )

    def get_recent_audio_bytes(self, seconds: float = 3.0) -> bytes:
        """Export recent audio from buffer as raw PCM bytes for Azure.

        Returns 16-bit signed little-endian mono PCM at 16kHz.
        This format is compatible with Azure Pronunciation Assessment.

        Args:
            seconds: Number of seconds of audio to export (default: 3.0)

        Returns:
            Raw PCM bytes, or empty bytes if buffer is empty
        """
        if self.buffer.size(1) == 0:
            return b""

        samples_needed = int(seconds * TARGET_SR)

        # Get last N seconds (or all if less available)
        if self.buffer.size(1) <= samples_needed:
            audio_slice = self.buffer
        else:
            audio_slice = self.buffer[:, -samples_needed:]

        # Convert float32 [-1, 1] to int16 PCM
        audio_np = audio_slice.squeeze(0).numpy()
        audio_int16 = (audio_np * 32767).astype(np.int16)

        return audio_int16.tobytes()

    def get_word_audio_bytes(self, max_seconds: float = 5.0) -> bytes:
        """Export audio ONLY from current word attempt for Azure.

        This isolates audio to just the current word's attempts,
        avoiding contamination from prior words or tutor speech.

        Returns 16-bit signed little-endian mono PCM at 16kHz.

        Args:
            max_seconds: Maximum audio duration to return (default: 5.0)

        Returns:
            Raw PCM bytes from word_attempt_start_position to now,
            or empty bytes if no audio available.
        """
        if self.buffer.size(1) == 0:
            return b""

        # Calculate where in the buffer the word attempt started
        buffer_start_absolute = self.total_samples_received - self.buffer.size(1)
        word_start_offset = self.word_attempt_start_position - buffer_start_absolute

        # If word started before current buffer, use start of buffer
        if word_start_offset < 0:
            word_start_offset = 0

        # Slice from word start to end of buffer
        if word_start_offset >= self.buffer.size(1):
            # Word started after buffer - shouldn't happen but handle gracefully
            return b""

        audio_slice = self.buffer[:, word_start_offset:]

        # Cap at max_seconds
        max_samples = int(max_seconds * TARGET_SR)
        if audio_slice.size(1) > max_samples:
            # Take most recent max_seconds
            audio_slice = audio_slice[:, -max_samples:]

        # Convert float32 [-1, 1] to int16 PCM
        audio_np = audio_slice.squeeze(0).numpy()
        audio_int16 = (audio_np * 32767).astype(np.int16)

        duration_ms = len(audio_int16) / TARGET_SR * 1000
        logger.info(f"WORD AUDIO: extracted {len(audio_int16)} samples ({duration_ms:.0f}ms) "
                   f"from position {self.word_attempt_start_position}")

        return audio_int16.tobytes()

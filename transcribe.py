#!/usr/bin/env python3
"""
Voice Shield — Batch transcription for Community Shield voice feedback.

Pulls audio files from Supabase storage, transcribes with Vosk,
stores transcripts back in the voice_feedback metadata.

Usage:
    python3 transcribe.py              # Process all 'new' entries
    python3 transcribe.py --all        # Reprocess everything
    python3 transcribe.py --id <uuid>  # Process a single entry
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import wave
from datetime import datetime, timezone

from dotenv import load_dotenv
from vosk import Model, KaldiRecognizer

from model_manager import get_model_path, get_active_model_id, verify_model
from transcript_router import route_transcript

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
SAMPLE_RATE = 16000


def get_supabase():
    from supabase import create_client
    return create_client(SUPABASE_URL, SUPABASE_KEY)


def convert_to_wav(audio_bytes, mime_type):
    """Convert audio bytes to 16kHz mono WAV using ffmpeg."""
    suffix = ".webm" if "webm" in (mime_type or "") else ".m4a"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as src:
        src.write(audio_bytes)
        src_path = src.name

    wav_path = src_path + ".wav"
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-y", "-i", src_path,
                "-ar", str(SAMPLE_RATE),
                "-ac", "1",
                "-f", "wav",
                "-loglevel", "error",
                wav_path,
            ],
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            print(f"  ffmpeg error: {result.stderr.decode()[:200]}")
            return None
        return wav_path
    finally:
        os.unlink(src_path)


def transcribe_wav(wav_path, model):
    """Run Vosk on a WAV file, return transcript text and word-level detail."""
    rec = KaldiRecognizer(model, SAMPLE_RATE)
    rec.SetWords(True)

    with wave.open(wav_path, "rb") as wf:
        while True:
            data = wf.readframes(4000)
            if len(data) == 0:
                break
            rec.AcceptWaveform(data)

    result = json.loads(rec.FinalResult())
    text = result.get("text", "").strip()
    words = result.get("result", [])
    confidence = 0.0
    if words:
        confidence = sum(w.get("conf", 0) for w in words) / len(words)

    return {
        "text": text,
        "confidence": round(confidence, 3),
        "word_count": len(words),
    }


def process_entries(supabase, entries, model, model_id):
    """Transcribe a list of voice_feedback entries."""
    success = 0
    for entry in entries:
        entry_id = entry["id"]
        site = entry["site_slug"]
        page = entry.get("page_slug", "home")
        audio_path = entry["audio_path"]
        mime = entry.get("mime_type", "audio/webm")
        duration = entry.get("duration_seconds")

        print(f"\n  [{site}/{page}] {entry_id[:8]}... ({duration or '?'}s)")

        # Download audio from storage
        try:
            res = supabase.storage.from_("voice-feedback").download(audio_path)
        except Exception as e:
            print(f"    Download failed: {e}")
            continue

        # Convert to WAV
        wav_path = convert_to_wav(res, mime)
        if not wav_path:
            print("    Conversion failed, skipping")
            continue

        # Transcribe
        try:
            result = transcribe_wav(wav_path, model)
        finally:
            if os.path.exists(wav_path):
                os.unlink(wav_path)

        transcript = result["text"]
        if not transcript:
            print("    No speech detected")
            transcript = "(no speech detected)"

        print(f"    Transcript: {transcript[:100]}{'...' if len(transcript) > 100 else ''}")
        print(f"    Confidence: {result['confidence']:.1%} ({result['word_count']} words)")

        # Update metadata with transcript
        metadata = entry.get("metadata") or {}
        metadata["transcript"] = transcript
        metadata["transcript_confidence"] = result["confidence"]
        metadata["transcript_word_count"] = result["word_count"]
        metadata["transcribed_by"] = "voice-shield/vosk"
        metadata["vosk_model"] = model_id
        metadata["transcribed_at"] = datetime.now(timezone.utc).isoformat()

        supabase.table("voice_feedback").update({
            "metadata": metadata,
            "status": "transcribed",
        }).eq("id", entry_id).execute()

        # Route transcript to ecosystem
        routing = route_transcript(entry_id, site, transcript, result["confidence"], model_id)
        if routing["registered"]:
            print("    Registered with compliance-inspector")
        if routing["routed_to"]:
            print(f"    Routed to: {', '.join(routing['routed_to'])}")

        success += 1
        print("    Saved.")

    return success


def main():
    parser = argparse.ArgumentParser(description="Transcribe voice feedback with Vosk")
    parser.add_argument("--all", action="store_true", help="Reprocess all entries")
    parser.add_argument("--id", type=str, help="Process a single entry by UUID")
    args = parser.parse_args()

    # Check ffmpeg
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
    except FileNotFoundError:
        print("Error: ffmpeg is required but not installed.")
        print("Install it: sudo apt install -y ffmpeg")
        sys.exit(1)

    print("Voice Shield — Batch Transcription")
    print("=" * 40)

    # Verify and load model
    model_id = get_active_model_id()
    ok, msg = verify_model(model_id)
    if not ok:
        print(f"Model verification failed: {msg}")
        sys.exit(1)
    print(f"Model verified: {model_id} ({msg})")

    model_path = get_model_path(model_id)
    model = Model(model_path)

    # Connect to Supabase
    supabase = get_supabase()

    # Query entries
    if args.id:
        result = supabase.table("voice_feedback").select("*").eq("id", args.id).execute()
    elif args.all:
        result = supabase.table("voice_feedback").select("*").order("created_at", desc=True).execute()
    else:
        result = supabase.table("voice_feedback").select("*").eq("status", "new").order("created_at", desc=True).execute()

    entries = result.data or []
    status_label = f"id={args.id}" if args.id else ("all" if args.all else "new")
    print(f"Found {len(entries)} entries ({status_label})")

    if not entries:
        print("Nothing to transcribe.")
        return

    success = process_entries(supabase, entries, model, model_id)
    print(f"\n{'=' * 40}")
    print(f"Transcribed {success}/{len(entries)} entries.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Voice Shield: transcribe Community Shield voice feedback with Vosk, offline, on this machine.

It runs when told, never on a timer (Rule A in community-shield docs/supabase-call-rules.md).
One run finds every recording waiting, transcribes each one, writes each transcript back, and exits.

What one run sends to Supabase:
    1 read to find the waiting recordings (named columns, at most LIMIT rows)
    per recording: 1 storage download and 1 row update
Nothing waiting means 1 read and exit; the speech model is not even loaded.
Every request is also printed to transcribe.log as it is sent (the "HTTP Request:" lines).

Usage:
    ./trigger.sh                       # what a hook calls: one run in the background, output in transcribe.log
    python3 transcribe.py              # by hand: the 'new' entries (newest LIMIT)
    python3 transcribe.py --id <uuid>  # one entry
    python3 transcribe.py --all        # redo the newest LIMIT entries, whatever their status

One copy at a time: a run that finds another one going exits at once and sends nothing.
A run started by a hook (--hook) waits out the back-off after a failed Supabase call
(10 minutes, doubling up to 6 hours, cleared by the next success). A run by hand always goes.
"""

import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK_FILE = os.path.join(HERE, ".transcribe.lock")
BACKOFF_FILE = os.path.join(HERE, ".transcribe-backoff.json")
SAMPLE_RATE = 16000
COLUMNS = "id,site_slug,page_slug,audio_path,mime_type,duration_seconds,metadata"
LIMIT = 20  # recordings per run; any more stay 'new' for the next run
HTTP_TIMEOUT_S = 30  # each Supabase request
HARD_TIMEOUT_S = 900  # the whole run (Rule E)
BACKOFF_FIRST_S, BACKOFF_CAP_S = 600, 6 * 3600  # Rule D

# What this run has sent to Supabase; printed on the last line of every run.
calls = {"read": 0, "download": 0, "write": 0}


def stamp():
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def get_supabase():
    from dotenv import load_dotenv
    from supabase import ClientOptions, create_client

    load_dotenv(os.path.join(HERE, ".env"))
    return create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_ROLE_KEY"],
        options=ClientOptions(
            postgrest_client_timeout=HTTP_TIMEOUT_S,
            storage_client_timeout=HTTP_TIMEOUT_S,
            auto_refresh_token=False,
            persist_session=False,
        ),
    )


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
    from vosk import KaldiRecognizer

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
    """Transcribe a list of voice_feedback entries: per entry, 1 download and 1 update."""
    from transcript_router import route_transcript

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
        calls["download"] += 1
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

        calls["write"] += 1
        supabase.table("voice_feedback").update({
            "metadata": metadata,
            "status": "transcribed",
        }).eq("id", entry_id).execute()

        # Route transcript to ecosystem (local mailbox, not Supabase)
        routing = route_transcript(entry_id, site, transcript, result["confidence"], model_id)
        if routing["registered"]:
            print("    Registered with compliance-inspector")
        if routing["routed_to"]:
            print(f"    Routed to: {', '.join(routing['routed_to'])}")

        success += 1
        print("    Saved.")

    return success


def find_waiting(supabase, args):
    """The run's one read: what to transcribe, newest first, at most LIMIT rows."""
    query = supabase.table("voice_feedback").select(COLUMNS)
    if args.id:
        query = query.eq("id", args.id)
    elif not args.all:
        query = query.eq("status", "new")
    calls["read"] += 1
    return query.order("created_at", desc=True).limit(LIMIT).execute().data or []


def main(args):
    # Check ffmpeg before anything is sent anywhere
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
    except FileNotFoundError:
        print("Error: ffmpeg is required but not on PATH (trigger.sh adds ~/bin).")
        sys.exit(1)

    supabase = get_supabase()
    entries = find_waiting(supabase, args)
    label = f"id={args.id}" if args.id else ("any status" if args.all else "new")
    print(f"Found {len(entries)} entries ({label}, limit {LIMIT})")
    if not entries:
        print("Nothing to transcribe.")
        return

    # Only now load the model: a run with nothing waiting never pays for it
    from model_manager import get_active_model_id, get_model_path, verify_model
    from vosk import Model

    model_id = get_active_model_id()
    ok, msg = verify_model(model_id)
    if not ok:
        raise RuntimeError(f"Model verification failed: {msg}")
    print(f"Model verified: {model_id} ({msg})")
    model = Model(get_model_path(model_id))

    success = process_entries(supabase, entries, model, model_id)
    print(f"\nTranscribed {success}/{len(entries)} entries.")


def _backoff():
    try:
        with open(BACKOFF_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _backoff_left():
    """Seconds a hook-started run must still wait after a failure; 0 when clear."""
    st = _backoff()
    return 0 if st.get("ok", True) else max(0, st.get("next", 0) - time.time())


def _record(ok):
    """Rule D: a failure doubles the wait (10 min to 6 h); a success clears it."""
    if ok:
        st = {"ok": True, "wait": 0, "next": 0}
    else:
        wait = min(BACKOFF_CAP_S, max(BACKOFF_FIRST_S, _backoff().get("wait", 0) * 2))
        st = {"ok": False, "wait": wait, "next": time.time() + wait}
    with open(BACKOFF_FILE, "w") as f:
        json.dump(st, f)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description="Transcribe voice feedback with Vosk")
    parser.add_argument("--all", action="store_true", help="redo the newest entries, whatever their status")
    parser.add_argument("--id", type=str, help="process a single entry by UUID")
    parser.add_argument("--hook", action="store_true", help="started by trigger.sh: honours the failure back-off")
    args = parser.parse_args()

    # The lock comes before any heavy import, so a second trigger costs almost nothing.
    lock = open(LOCK_FILE, "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f"[{stamp()}] another run is going; this one does nothing and sends nothing")
        sys.exit(0)
    if args.hook and _backoff_left():
        print(f"[{stamp()}] backing off after a failed run, {_backoff_left() / 60:.0f} min left; nothing sent (a run by hand goes now)")
        sys.exit(0)

    print(f"[{stamp()}] voice-shield transcription run ({'hook' if args.hook else 'by hand'})")
    import logging

    logging.basicConfig(stream=sys.stdout, level=logging.WARNING, format="  %(message)s")
    logging.getLogger("httpx").setLevel(logging.INFO)  # one line per request sent to Supabase

    def _hard_timeout(signum, frame):
        raise TimeoutError(f"hard timeout: the run passed {HARD_TIMEOUT_S} s")

    signal.signal(signal.SIGALRM, _hard_timeout)
    signal.alarm(HARD_TIMEOUT_S)
    started = time.monotonic()
    ok = False
    try:
        main(args)
        ok = True
    finally:
        signal.alarm(0)
        if ok or any(calls.values()):
            _record(ok)
        print(
            f"[{stamp()}] run {'finished' if ok else 'FAILED'} in {time.monotonic() - started:.1f} s; "
            f"Supabase calls: {calls['read']} read, {calls['download']} download, {calls['write']} write"
        )

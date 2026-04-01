#!/usr/bin/env python3
"""
Voice Shield — DJ Session Processor

Two modes for building your DJ feedback loop:
  voice   — Transcribe voice notes from events (Vosk)
  analyze — Extract tempo, key, energy from recorded sets (librosa)

Session logs saved to sessions/ as structured JSON with an
llm_prompt_context field ready for LLM music generation.

Usage:
    python3 dj_session.py voice recording.m4a --event denver-open-deck --tags house,transitions
    python3 dj_session.py analyze set.mp3 --event denver-open-deck --tags techno
"""

import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone

from model_manager import get_model_path, get_active_model_id, verify_model

SESSIONS_DIR = os.path.join(os.path.dirname(__file__), "sessions")
EVENTS_PATH = os.path.join(os.path.dirname(__file__), "dj_events.json")

EXTENSION_TO_MIME = {
    ".webm": "audio/webm",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
}


def load_events():
    """Load DJ events config. Returns empty dict if file missing."""
    if not os.path.exists(EVENTS_PATH):
        return {}
    with open(EVENTS_PATH, "r") as f:
        return json.load(f)


def get_event_info(event_id, events):
    """Look up an event by ID. Returns (event_dict, error_msg)."""
    if not events or "events" not in events:
        return None, "No events config loaded"
    for ev in events["events"]:
        if ev["id"] == event_id:
            return ev, None
    return None, f"Event '{event_id}' not found in dj_events.json"


def generate_session_id(event_id, date, mode):
    """Generate a unique session filename."""
    short_hash = uuid.uuid4().hex[:6]
    prefix = event_id or "session"
    return f"{prefix}_{date}_{mode}_{short_hash}"


def mime_from_extension(filepath):
    """Infer MIME type from file extension."""
    ext = os.path.splitext(filepath)[1].lower()
    return EXTENSION_TO_MIME.get(ext, "audio/mp4")


def transcribe_voice_note(audio_file):
    """Transcribe a local audio file using Vosk. Returns transcript dict."""
    from vosk import Model
    from transcribe import convert_to_wav, transcribe_wav

    # Load model
    model_id = get_active_model_id()
    ok, msg = verify_model(model_id)
    if not ok:
        print(f"Model verification failed: {msg}")
        sys.exit(1)
    print(f"Model: {model_id} ({msg})")

    model_path = get_model_path(model_id)
    model = Model(model_path)

    # Read file and convert
    mime = mime_from_extension(audio_file)
    with open(audio_file, "rb") as f:
        audio_bytes = f.read()

    wav_path = convert_to_wav(audio_bytes, mime)
    if not wav_path:
        print("Audio conversion failed.")
        sys.exit(1)

    try:
        result = transcribe_wav(wav_path, model)
    finally:
        if os.path.exists(wav_path):
            os.unlink(wav_path)

    return result, model_id


def analyze_music(audio_file):
    """Extract musical features from an audio file using librosa."""
    try:
        import librosa
        import numpy as np
    except ImportError:
        print("Error: librosa is required for music analysis.")
        print("Install it: pip install librosa numpy")
        sys.exit(1)

    print(f"Loading audio: {audio_file}")
    y, sr = librosa.load(audio_file, sr=None)
    duration = librosa.get_duration(y=y, sr=sr)
    print(f"Duration: {duration:.1f}s, Sample rate: {sr}Hz")

    # Tempo / BPM
    print("Estimating tempo...")
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    if hasattr(tempo, '__len__'):
        tempo = float(tempo[0])
    else:
        tempo = float(tempo)
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)

    # Key estimation via chroma
    print("Estimating key...")
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    chroma_mean = chroma.mean(axis=1)
    pitch_classes = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    key_index = int(np.argmax(chroma_mean))
    # Simple major/minor guess based on relative minor offset
    major_profile = chroma_mean[key_index]
    minor_index = (key_index + 9) % 12  # relative minor
    minor_profile = chroma_mean[minor_index]
    if minor_profile > major_profile * 0.9:
        estimated_key = f"{pitch_classes[minor_index]} minor"
    else:
        estimated_key = f"{pitch_classes[key_index]} major"

    # Spectral centroid (brightness)
    print("Computing spectral features...")
    centroid = librosa.feature.spectral_centroid(y=y, sr=sr)[0]

    # RMS energy
    rms = librosa.feature.rms(y=y)[0]

    return {
        "duration_seconds": round(duration, 1),
        "tempo_bpm": round(tempo, 1),
        "beat_count": len(beat_times),
        "estimated_key": estimated_key,
        "spectral_centroid_mean": round(float(np.mean(centroid)), 1),
        "rms_energy_mean": round(float(np.mean(rms)), 4),
        "rms_energy_max": round(float(np.max(rms)), 4),
    }


def build_voice_session(transcript, audio_file, event_info, event_id, date, tags, energy, mood, model_id):
    """Build a voice note session log."""
    session_id = generate_session_id(event_id, date, "voice")

    text = transcript["text"] or "(no speech detected)"

    # Build LLM context
    parts = [f"DJ session voice note"]
    if event_info:
        parts[0] += f" from {event_info['name']}"
    parts[0] += f" ({date})."
    if energy:
        parts.append(f"Crowd energy: {energy}/10.")
    if mood:
        parts.append(f"Mood: {mood}.")
    if tags:
        parts.append(f"Tags: {', '.join(tags)}.")
    parts.append(f"Transcript: {text}")

    log = {
        "session_id": session_id,
        "mode": "voice",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "date": date,
        "audio_file": os.path.abspath(audio_file),
        "transcript": {
            "text": text,
            "confidence": transcript["confidence"],
            "word_count": transcript["word_count"],
        },
        "transcription": {
            "engine": "voice-shield/vosk",
            "model": model_id,
        },
        "tags": tags,
        "llm_prompt_context": " ".join(parts),
    }

    if event_info:
        log["event"] = {"id": event_id, "name": event_info["name"]}
    if energy:
        log["crowd_energy"] = energy
    if mood:
        log["mood"] = mood

    return session_id, log


def build_analyze_session(analysis, audio_file, event_info, event_id, date, tags):
    """Build a music analysis session log."""
    session_id = generate_session_id(event_id, date, "analyze")

    # Build LLM context
    parts = [f"Music analysis"]
    if event_info:
        parts[0] += f" from {event_info['name']}"
    parts[0] += f" ({date})."
    parts.append(f"Tempo: {analysis['tempo_bpm']} BPM.")
    parts.append(f"Key: {analysis['estimated_key']}.")
    parts.append(f"Duration: {analysis['duration_seconds']}s, {analysis['beat_count']} beats.")
    parts.append(f"Brightness (spectral centroid): {analysis['spectral_centroid_mean']}Hz.")
    parts.append(f"Energy (RMS): mean {analysis['rms_energy_mean']}, peak {analysis['rms_energy_max']}.")
    if tags:
        parts.append(f"Tags: {', '.join(tags)}.")

    log = {
        "session_id": session_id,
        "mode": "analyze",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "date": date,
        "audio_file": os.path.abspath(audio_file),
        "analysis": analysis,
        "tags": tags,
        "llm_prompt_context": " ".join(parts),
    }

    if event_info:
        log["event"] = {"id": event_id, "name": event_info["name"]}

    return session_id, log


def save_session(session_id, log):
    """Write session log to sessions/ directory."""
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
    with open(path, "w") as f:
        json.dump(log, f, indent=2)
        f.write("\n")
    return path


def main():
    parser = argparse.ArgumentParser(
        description="DJ Session Processor — voice notes & music analysis"
    )
    sub = parser.add_subparsers(dest="mode", help="Processing mode")

    # Voice subcommand
    voice_p = sub.add_parser("voice", help="Transcribe a voice note from a DJ session")
    voice_p.add_argument("audio_file", help="Path to audio file")
    voice_p.add_argument("--event", type=str, help="Event ID from dj_events.json")
    voice_p.add_argument("--date", type=str, default=datetime.now().strftime("%Y-%m-%d"), help="Session date (YYYY-MM-DD)")
    voice_p.add_argument("--tags", type=str, help="Comma-separated tags")
    voice_p.add_argument("--energy", type=int, choices=range(1, 11), metavar="1-10", help="Crowd energy level")
    voice_p.add_argument("--mood", type=str, help="Mood descriptor (e.g., hype, mellow)")

    # Analyze subcommand
    analyze_p = sub.add_parser("analyze", help="Extract musical features from a recording")
    analyze_p.add_argument("audio_file", help="Path to audio file")
    analyze_p.add_argument("--event", type=str, help="Event ID from dj_events.json")
    analyze_p.add_argument("--date", type=str, default=datetime.now().strftime("%Y-%m-%d"), help="Session date (YYYY-MM-DD)")
    analyze_p.add_argument("--tags", type=str, help="Comma-separated tags")

    args = parser.parse_args()

    if not args.mode:
        parser.print_help()
        sys.exit(1)

    # Validate audio file
    if not os.path.isfile(args.audio_file):
        print(f"Error: File not found: {args.audio_file}")
        sys.exit(1)

    # Parse tags
    tags = [t.strip() for t in args.tags.split(",")] if args.tags else []

    # Load event info
    events = load_events()
    event_info = None
    if args.event:
        event_info, err = get_event_info(args.event, events)
        if err:
            print(f"Warning: {err}")

    print(f"DJ Session — {args.mode} mode")
    print("=" * 40)

    if args.mode == "voice":
        # Check ffmpeg
        try:
            subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
        except FileNotFoundError:
            print("Error: ffmpeg is required. Install: sudo apt install -y ffmpeg")
            sys.exit(1)

        transcript, model_id = transcribe_voice_note(args.audio_file)
        print(f"\nTranscript: {transcript['text'][:150]}{'...' if len(transcript['text']) > 150 else ''}")
        print(f"Confidence: {transcript['confidence']:.1%} ({transcript['word_count']} words)")

        session_id, log = build_voice_session(
            transcript, args.audio_file, event_info, args.event,
            args.date, tags, args.energy, args.mood, model_id,
        )

    elif args.mode == "analyze":
        analysis = analyze_music(args.audio_file)
        print(f"\nTempo: {analysis['tempo_bpm']} BPM")
        print(f"Key: {analysis['estimated_key']}")
        print(f"Beats: {analysis['beat_count']}")
        print(f"Energy: mean={analysis['rms_energy_mean']}, peak={analysis['rms_energy_max']}")
        print(f"Brightness: {analysis['spectral_centroid_mean']}Hz")

        session_id, log = build_analyze_session(
            analysis, args.audio_file, event_info, args.event, args.date, tags,
        )

    path = save_session(session_id, log)
    print(f"\n{'=' * 40}")
    print(f"Session saved: {path}")
    print(f"\nLLM context:\n  {log['llm_prompt_context']}")


if __name__ == "__main__":
    main()

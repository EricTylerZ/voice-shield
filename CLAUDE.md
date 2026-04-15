# Voice Shield

> **Ecosystem role:** Infrastructure service. Provides voice transcription to all ecosystem projects.

## Mission
Server-side voice transcription engine. Batch processing today, real-time streaming safety monitoring tomorrow.

## Stack
- **Python 3.12** with venv
- **Vosk** — offline speech recognition (Apache 2.0)
- **ffmpeg** — audio format conversion
- **Supabase** — reads/writes voice data from Community Shield's database

## Architecture
- **Vosk for everything.** Vosk does both batch file transcription AND real-time WebSocket streaming from the same engine. This is why we chose it over faster-whisper (batch only).
- **Community Shield is the first consumer.** Voice feedback recordings from all 16 tenant sites get transcribed here. Community Shield stores the audio; Voice Shield reads it, transcribes it, writes the transcript back.
- **Future: real-time streaming.** Vosk supports a WebSocket server mode where live audio feeds in and transcripts come back in real-time. This is the foundation for safety monitoring (e.g., a realtor with an always-on audio safety net).

## Key Files
- `transcribe.py` — batch transcription script for Community Shield voice feedback
- `audio_tools.py` — CLI for managing voice feedback audio (list, download, play, stats, waveform, export)
- `frequency_recorder.py` — real-time audio recording with live frequency analysis
- `model_manager.py` — Vosk model download, verification, and activation
- `models/` — Vosk model directory (gitignored, auto-downloaded on first run)
- `transcript_router.py` — post-transcription categorization and routing to ecosystem projects
- `compliance/requirements.py` — compliance requirements (tracked by compliance-inspector)
- `.env` — Supabase credentials (gitignored)
- `venv/` — Python virtual environment (gitignored)

## Usage
```bash
# Activate venv
source venv/bin/activate

# Transcribe new voice feedback entries
python3 transcribe.py

# Reprocess all entries
python3 transcribe.py --all

# Process a single entry
python3 transcribe.py --id <uuid>

# Audio tools
python3 audio_tools.py list                  # List voice feedback entries
python3 audio_tools.py stats                 # Transcription statistics
python3 audio_tools.py info <uuid>           # Full detail on one entry
python3 audio_tools.py download <uuid>       # Download audio file
python3 audio_tools.py play <uuid>           # Play audio via ffplay
python3 audio_tools.py waveform <uuid>       # ASCII waveform
python3 audio_tools.py export                # Export all transcripts to JSON
python3 audio_tools.py analyze <file>        # Analyze local audio file

# Real-time frequency recording
python3 frequency_recorder.py record         # Record with live frequency display
python3 frequency_recorder.py record -o out.wav -d 30  # Record 30s to file
python3 frequency_recorder.py analyze out.wav          # Analyze saved recording
python3 frequency_recorder.py monitor        # Monitor mic frequencies (no save)
```

## Prerequisites
- `sudo apt install -y ffmpeg`
- Python venv with: `pip install vosk supabase python-dotenv numpy sounddevice`
- First run downloads ~40MB Vosk English model (one-time)

## Cross-Product Integration
Community Shield calls Voice Shield as an ecosystem service. The voice_feedback table in Supabase is the integration point:
- Community Shield writes: audio file to storage, metadata row to voice_feedback table
- Voice Shield reads: audio from storage, transcribes, writes transcript to metadata.transcript
- Dashboard reads: transcript displayed below audio player

### Transcript Routing
After each transcription, `transcript_router.py` automatically:
1. **Registers** every transcript with compliance-inspector's document registry (source attribution)
2. **Categorizes** content by keyword matching against ecosystem project domains
3. **Routes** relevant transcripts to matched project outboxes via auto-agent mailbox API (`POST /api/mailbox/receive`)

## Future Roadmap
1. **Real-time WebSocket streaming** — Vosk server mode for live audio transcription
2. **Safety monitoring** — keyword/pattern classifier on live transcripts, real-time alerts
3. **Multi-language** — Vosk has models for 20+ languages
4. **Speaker diarization** — identify different speakers in a recording

## Resource Governance (Effective 2026-04-14)
Per Commander's Directive (compliance-inspector/COMMANDER_DIRECTIVE.md):
- **80% Context Rule:** After 80% context usage, no parallel Agent calls — sequential only.
- **Quadratic Merit Priority:** priority = sqrt(merit_balance). Silver Shield is ledger of record.
- Read the full directive before doing work.

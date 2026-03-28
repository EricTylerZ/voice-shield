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
- `models/` — Vosk model directory (gitignored, auto-downloaded on first run)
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
```

## Prerequisites
- `sudo apt install -y ffmpeg`
- Python venv with: `pip install vosk supabase python-dotenv`
- First run downloads ~40MB Vosk English model (one-time)

## Cross-Product Integration
Community Shield calls Voice Shield as an ecosystem service. The voice_feedback table in Supabase is the integration point:
- Community Shield writes: audio file to storage, metadata row to voice_feedback table
- Voice Shield reads: audio from storage, transcribes, writes transcript to metadata.transcript
- Dashboard reads: transcript displayed below audio player

## Future Roadmap
1. **Real-time WebSocket streaming** — Vosk server mode for live audio transcription
2. **Safety monitoring** — keyword/pattern classifier on live transcripts, real-time alerts
3. **Multi-language** — Vosk has models for 20+ languages
4. **Speaker diarization** — identify different speakers in a recording

#!/bin/sh
# What a hook calls when it is told a voice note arrived: start one transcription run in the
# background and return at once. This is not a timer and nothing here runs on a schedule
# (Rule A in community-shield docs/supabase-call-rules.md). transcribe.py takes its own lock,
# so a trigger that lands while a run is going does nothing and sends nothing.
# Output is appended to transcribe.log; ffmpeg lives in ~/bin.
HERE=$(cd "$(dirname "$0")" && pwd) || exit 1
cd "$HERE" || exit 1
PATH="$HOME/bin:$PATH" setsid -f "$HERE/venv/bin/python3" "$HERE/transcribe.py" --hook \
  >> "$HERE/transcribe.log" 2>&1 < /dev/null

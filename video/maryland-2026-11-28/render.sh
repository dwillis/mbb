#!/bin/bash
# Render all scenes and join them. Usage: ./render.sh [quality flag, default -qh]
# Needs manim (pip install manim) and ffmpeg on PATH.
set -euo pipefail
cd "$(dirname "$0")"
Q="${1:--qh}"
MEDIA="${MEDIA_DIR:-./media}"
SCENES="S1Intro S2OffDef S3Scorecard S4Threes S5Margin S6Players S7Summary"
manim "$Q" --fps 30 --media_dir "$MEDIA" maryland_video.py $SCENES
: > "$MEDIA/concat.txt"
for s in $SCENES; do
  f=$(find "$MEDIA/videos/maryland_video" -name "$s.mp4" -newer maryland_video.py | head -1)
  echo "file '$(cd "$(dirname "$f")" && pwd)/$s.mp4'" >> "$MEDIA/concat.txt"
done
ffmpeg -y -loglevel error -f concat -safe 0 -i "$MEDIA/concat.txt" -c copy maryland-struggles.mp4
echo "wrote maryland-struggles.mp4"

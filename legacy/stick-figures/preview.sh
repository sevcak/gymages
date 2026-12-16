#!/usr/bin/env bash
# Render all SVGs to a labelled contact sheet: tools/preview.sh <out.png>
set -e
dir="$(dirname "$0")/svg"; tmp=$(mktemp -d)
for f in "$dir"/*.svg; do rsvg-convert -w 384 -b white "$f" -o "$tmp/$(basename "$f" .svg).png"; done
magick montage "$tmp"/*.png -tile 5x -geometry +6+6 -label '%t' -pointsize 14 "${1:-preview.png}"

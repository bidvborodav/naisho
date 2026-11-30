#!/bin/zsh
# Live mind map: microphone -> speech recognition -> notes -> map, in the browser.
#
#   experiments/mindmap/live.sh [INPUT]     # INPUT: avfoundation audio index, default input if omitted
#   experiments/mindmap/live.sh rec.m4a     # a recording, played in real time (demo, test)
#
# Ctrl-C ends the meeting: the last words are transcribed and the map gets a
# final update. Everything stays in ~/naisho-live/<date_time>/ (override with
# NAISHO_LIVE); audio itself is never saved.
# Settings: MODEL (gemma4:12b), FALLBACK (qwen3.5:4b), EVERY (4 windows of ~45 s
# per map update), PORT (8767), PYTHON (the repo's .venv, which has naisho),
# NAISHO_ASR_DEVICE (cpu), LIMIT (minutes of a recording to play), NOTES_MODEL (an Ollama model for notes
# instead of on-device, e.g. gemma4:12b when memory is short).
set -e
here=${0:A:h}
out=${NAISHO_LIVE:-$HOME/naisho-live}/$(date +%Y-%m-%d_%H%M)
python=${PYTHON:-$here/../../.venv/bin/python}
port=${PORT:-8767}
mkdir -p $out
cp $here/viewer.html $out/
: > $out/feed.jsonl
echo "building the note-taker…"
xcrun swiftc -O $here/notes.swift -o $out/notes

# Background jobs ignore Ctrl-C, so the map can finish after the meeting ends.
/usr/bin/python3 -m http.server $port --bind 127.0.0.1 -d $out > /dev/null 2>&1 &
server=$!
/usr/bin/python3 $here/replan.py $out/feed.jsonl --follow --every ${EVERY:-4} \
  --model ${MODEL:-gemma4:12b} --notes-bin $out/notes --fallback ${FALLBACK:-qwen3.5:4b} \
  ${NOTES_MODEL:+--notes-model} $NOTES_MODEL \
  --ledger $out/ledger.json --notes-out $out/notes.jsonl \
  > $out/snapshots.jsonl 2> $out/map.log &
mapper=$!

url="http://127.0.0.1:$port/viewer.html?src=snapshots.jsonl"
echo "map:  $url   (first update after ~${EVERY:-4} windows)"
echo "logs: $out/map.log"
[[ -n $NO_OPEN ]] || open $url
trap 'true' INT  # Ctrl-C stops the recorder, not this script
if [[ -f $1 ]]; then input=($1 --realtime ${LIMIT:+--limit} $LIMIT); else input=(--mic ${1:-default}); fi
# Parakeet on the CPU: sharing the GPU with the map model made it fall behind
# (42-83 s per 45 s window); on the CPU it takes 21-28 s live.
NAISHO_ASR_DEVICE=${NAISHO_ASR_DEVICE:-cpu} $python $here/feed.py $input >> $out/feed.jsonl || true
echo '{"end": true}' >> $out/feed.jsonl  # also when the recorder failed: the map finishes
trap - INT
echo "meeting ended; final map update…"
wait $mapper
echo "done: $out"
kill $server 2> /dev/null

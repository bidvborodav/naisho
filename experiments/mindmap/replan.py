"""Slow loop: file the newest notes into the mind map every few minutes.

The fast loop (notes.swift) only takes notes. Here a larger local model sees the
whole current map and the notes since the last update, each window with its
original Ukrainian text, and says where each note goes: which theme and which
idea (existing or new); small talk is skipped. Code applies that, so every note
is accounted for and the answer stays small however big the map grows. (Asking
the model to rewrite the whole map made it copy the old map once it held ~50
ideas.)

After each update, one more call refreshes the topic ledger (ledger.json): what
each theme is about and its key terms, the subject now, and one spelling per
recurring name with how speech recognition heard it. The map model sees the
theme summaries; the note-taker reads the ledger before every window, so the
same subject keeps the same words.

When a theme grows past its limit, one small call merges that theme's ideas;
when there are too many themes, one call merges themes.

Test mode runs both loops in turns, as they would run live: notes for N windows
with the current ledger, then a map update.
  python replan.py feed.jsonl --notes-bin ./notes [--fallback gemma3:4b] > snaps.jsonl
Replay mode files a finished notes log (no ledger feedback to the notes):
  python replan.py notes.jsonl > snapshots.jsonl
"""

from __future__ import annotations  # runs on the system Python 3.9 too

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request

MAX_THEMES, MAX_IDEAS = 10, 8
MAX_TERMS, MAX_GLOSSARY = 6, 30
EXCERPT = 700  # characters of original text per window
TIMEOUT = 240  # seconds per request

# Skipping is written as theme "-": a separate yes/no "skip" field was answered
# "true" for every note while the placement itself was filled in correctly.
PLACE_RULES = f"""You keep the mind map of a live meetup that is still going on.
You get the current map (themes with what they are about, and numbered ideas
under them) and the new numbered notes. The notes are short English summaries
written by a small model; each window also has its original Ukrainian speech
recognition text, which is more reliable when a note seems odd.
For every new note say where it goes:
- the theme: an existing theme name, written exactly, or a new theme of 1-4 words
  when no theme fits (there can be at most {MAX_THEMES} themes);
- the idea: the number of an existing idea the note adds to, or 0 for a new idea;
- for a new idea, its label: a short, specific phrase of at most 8 words.
Only for pure small talk, write "-" as the theme. Everything of substance goes on
the map.
People come back to subjects: a note may belong to a theme that started long ago.
A window marked "continues" is still on the subject of the window before it.
Write themes and labels in Ukrainian."""

LEDGER_RULES = f"""You keep the topic ledger of a live meetup: a short memory
that helps the note-taker describe the same subject the same way every time.
You get the current mind map, the current ledger and the newest notes with their
original Ukrainian speech recognition text. Return the updated ledger:
- for every theme on the map, written exactly as on the map: 1-2 English
  sentences on what has been said so far, and up to {MAX_TERMS} key terms (tools,
  products, methods, names) in their correct spelling;
- now: the subject being discussed at the end of the newest notes, in a few
  English words;
- glossary: recurring names in their correct spelling, each with the garbled
  forms speech recognition produced for it in the Ukrainian text. Keep earlier
  entries; correct them when you know better. At most {MAX_GLOSSARY}."""

COMPACT_RULES = """You tidy one theme of a mind map in Ukrainian. It has too many
ideas. Merge ideas that are about the same point, so that at most {n} remain.
Return the ideas to keep: a short specific label (at most 8 words) and the numbers
of the old ideas each one replaces. Every old idea must be in exactly one."""

THEME_RULES = """You tidy the themes of a mind map in Ukrainian. There are too many.
Merge themes about the same subject so that at most {n} remain. Return the themes
to keep: a name of 1-4 words and the numbers of the old themes each one replaces.
Every old theme must be in exactly one."""


def obj(**props) -> dict:
    return {"type": "object", "required": list(props), "properties": props}


def arr(items: dict) -> dict:
    return {"type": "array", "items": items}


STR, INT = {"type": "string"}, {"type": "integer"}
PLACE_SCHEMA = obj(placements=arr(obj(note=INT, theme=STR, idea=INT, label=STR)))
GROUP_SCHEMA = obj(groups=arr(obj(label=STR, replaces=arr(INT))))
LEDGER_SCHEMA = obj(
    now=STR,
    themes=arr(obj(name=STR, summary=STR, terms=arr(STR))),
    glossary=arr(obj(term=STR, heard_as=arr(STR))),
)
EMPTY_LEDGER = {"now": "", "themes": [], "glossary": []}


def ask(model: str, rules: str, prompt: str, schema: dict) -> dict:
    body = {
        "model": model,
        "stream": False,
        "think": False,
        "format": schema,
        # Prompts stay under ~3k tokens. A small context and keeping the model
        # loaded avoid unload/reload stalls on a 16 GB Mac.
        "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": rules},
            {"role": "user", "content": prompt},
        ],
    }
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(json.loads(r.read())["message"]["content"])


def clean(label: str) -> str:
    """Drop idea numbers the model sometimes copies into labels: "X (8, 9)"."""
    return re.sub(r"\s*\(\d+(?:\s*,\s*\d+)*\)", "", label).strip()


# The map: [{"name": str, "ideas": [{"label": str, "minutes": [int]}]}]


def numbered_ideas(themes: list[dict]) -> list[dict]:
    return [i for t in themes for i in t["ideas"]]


def map_text(themes: list[dict], ledger: dict = EMPTY_LEDGER) -> str:
    if not themes:
        return "(empty)"
    about = {t["name"].lower(): t["summary"] for t in ledger["themes"]}
    n, lines = 0, []
    for t in themes:
        summary = about.get(t["name"].lower())
        lines.append(f"- {t['name']}" + (f" (about: {summary})" if summary else ""))
        for i in t["ideas"]:
            n += 1
            lines.append(f"  {n}. {i['label']} ({', '.join(map(str, i['minutes']))}′)")
    return "\n".join(lines)


def minute(w: dict) -> int:
    return int(w["t0"] // 60)


def notes_text(windows: list[dict]) -> tuple[str, list[tuple[int, dict]]]:
    """Numbered notes grouped by window, each window with its original text."""
    lines, notes = [], []
    for w in windows:
        mark = ", continues" if w.get("continues") else ""
        lines.append(f"Window {minute(w)}′{mark}")
        if w.get("text"):
            lines.append(f"  Ukrainian: «{w['text'][:EXCERPT]}»")
        for n in w["notes"]:
            notes.append((minute(w), n))
            lines.append(f"  {len(notes)}. {n['label']}: {n['summary']}")
    return "\n".join(lines), notes


def placements(model: str, prompt: str, count: int) -> list[dict]:
    """Ask for exactly `count` placements: one per note."""
    schema = json.loads(json.dumps(PLACE_SCHEMA))
    schema["properties"]["placements"].update(minItems=count, maxItems=count)
    return ask(model, PLACE_RULES, prompt, schema)["placements"]


def place(model: str, themes: list[dict], ledger: dict, windows: list[dict]) -> int:
    """File each note into the map. Returns how many notes landed on it."""
    text, notes = notes_text(windows)
    prompt = f"Current map:\n{map_text(themes, ledger)}\n\nNew notes:\n{text}"
    answer = placements(model, prompt, len(notes))
    seen = {p["note"] - 1 for p in answer}
    missing = [k for k in range(len(notes)) if k not in seen]
    if missing:  # it sometimes stops after a few notes: ask once for the rest
        numbers = ", ".join(str(k + 1) for k in missing)
        answer += placements(
            model, f"{prompt}\n\nNow place notes {numbers}.", len(missing)
        )
    ideas = numbered_ideas(themes)
    placed = set()
    for p in answer:
        k = p["note"] - 1
        if p["theme"].strip() == "-" or not 0 <= k < len(notes) or k in placed:
            continue
        m = notes[k][0]
        if 1 <= p["idea"] <= len(ideas):  # adds to an existing idea
            idea = ideas[p["idea"] - 1]
            if m not in idea["minutes"]:
                idea["minutes"].append(m)
            placed.add(k)
            continue
        label, name = clean(p["label"]), p["theme"].strip()
        if not label or not name:
            continue
        theme = next((t for t in themes if t["name"].lower() == name.lower()), None)
        if theme is None:
            theme = {"name": name, "ideas": []}
            themes.append(theme)
        same = next(
            (i for i in theme["ideas"] if i["label"].lower() == label.lower()), None
        )
        if same:
            same["minutes"].append(m)
        else:
            theme["ideas"].append({"label": label, "minutes": [m]})
        placed.add(k)
    return len(placed)


def update_ledger(
    model: str, themes: list[dict], ledger: dict, windows: list[dict]
) -> dict:
    text, _ = notes_text(windows)
    prompt = (
        f"Current map:\n{map_text(themes)}\n\n"
        f"Current ledger:\n{json.dumps(ledger, ensure_ascii=False)}\n\n"
        f"Newest notes:\n{text}"
    )
    new = ask(model, LEDGER_RULES, prompt, LEDGER_SCHEMA)
    names = {t["name"].lower() for t in themes}
    new["themes"] = [
        {**t, "terms": t["terms"][:MAX_TERMS]}
        for t in new["themes"]
        if t["name"].lower() in names
    ]
    new["glossary"] = new["glossary"][:MAX_GLOSSARY]
    return new


def regroup(model: str, rules: str, items: list[str], n: int) -> list[dict]:
    """Ask the model to merge `items` into at most n groups; checked in code."""
    text = "\n".join(f"{k + 1}. {s}" for k, s in enumerate(items))
    groups = ask(model, rules.format(n=n), text, GROUP_SCHEMA)["groups"]
    seen, out = set(), []
    for g in groups:
        ids = [
            r - 1 for r in g["replaces"] if 0 < r <= len(items) and r - 1 not in seen
        ]
        if ids and clean(g["label"]):
            seen.update(ids)
            out.append({"label": clean(g["label"]), "ids": ids})
    for k in range(len(items)):  # anything the model forgot stays as it was
        if k not in seen:
            out.append({"label": None, "ids": [k]})
    return out


def compact(model: str, themes: list[dict]) -> int:
    """Bring themes and ideas back under the limits. Returns merges done."""
    merges = 0
    if len(themes) > MAX_THEMES:
        items = [
            f"{t['name']}: " + "; ".join(i["label"] for i in t["ideas"]) for t in themes
        ]
        new = []
        for g in regroup(model, THEME_RULES, items, MAX_THEMES):
            first = themes[g["ids"][0]]
            new.append(
                {
                    "name": g["label"] or first["name"],
                    "ideas": [i for k in g["ids"] for i in themes[k]["ideas"]],
                }
            )
            merges += len(g["ids"]) - 1
        themes[:] = new
    for t in themes:
        if len(t["ideas"]) <= MAX_IDEAS:
            continue
        items = [i["label"] for i in t["ideas"]]
        new = []
        for g in regroup(model, COMPACT_RULES, items, MAX_IDEAS - 2):
            old = [t["ideas"][k] for k in g["ids"]]
            minutes = sorted({m for i in old for m in i["minutes"]})
            new.append({"label": g["label"] or old[0]["label"], "minutes": minutes})
            merges += len(g["ids"]) - 1
        t["ideas"] = new
    return merges


def take_notes(
    notes_bin: str,
    ledger_path: str,
    fallback: str | None,
    windows: list[dict],
    before: dict | None,
) -> list[dict]:
    """Run the note-taker on these windows; it reads the current ledger."""
    cmd = [notes_bin, "--ledger", ledger_path] + (
        ["--fallback", fallback] if fallback else []
    )
    lines = "\n".join(json.dumps(w, ensure_ascii=False) for w in windows) + "\n"
    if before:  # the note-taker restarts per batch: give it the window before
        lines = (
            json.dumps({**before, "context_only": True}, ensure_ascii=False)
            + "\n"
            + lines
        )
    out = subprocess.run(cmd, input=lines, capture_output=True, text=True, timeout=900)
    return [json.loads(line) for line in out.stdout.splitlines() if line.strip()]


def to_nodes(themes: list[dict]) -> list[dict]:
    """The viewer's node list: root -> themes -> ideas."""
    nodes = [{"id": 0, "parent": None, "kind": "root", "label": "Зустріч", "times": []}]
    for t in themes:
        tid = len(nodes)
        minutes = sorted({m for i in t["ideas"] for m in i["minutes"]})
        nodes.append(
            {
                "id": tid,
                "parent": 0,
                "kind": "theme",
                "label": t["name"],
                "times": [m * 60 for m in minutes],
            }
        )
        for i in t["ideas"]:
            nodes.append(
                {
                    "id": len(nodes),
                    "parent": tid,
                    "kind": "idea",
                    "label": i["label"],
                    "times": [m * 60 for m in sorted(set(i["minutes"]))],
                }
            )
    return nodes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "source", type=argparse.FileType(), help="feed.jsonl, or notes.jsonl to replay"
    )
    ap.add_argument("--model", default="gemma4:12b")
    ap.add_argument("--every", type=int, default=6, help="update every N windows")
    ap.add_argument("--notes-bin", help="note-taker binary: run both loops in turns")
    ap.add_argument(
        "--fallback", help="Ollama model for notes Foundation Models refuses"
    )
    ap.add_argument("--ledger", default="ledger.json")
    ap.add_argument("--notes-out", help="also write the notes taken here")
    args = ap.parse_args()

    source = [json.loads(line) for line in args.source if line.strip()]
    notes_out = open(args.notes_out, "w") if args.notes_out else None
    themes: list[dict] = []
    ledger = dict(EMPTY_LEDGER)
    with open(args.ledger, "w") as f:
        json.dump(ledger, f)
    pending: list[dict] = []  # windows with notes not yet on the map
    start = 0
    stops = list(range(args.every, len(source), args.every)) + [len(source)]
    for k in stops:
        block, before = source[start:k], (source[start - 1] if start else None)
        start = k
        fast_s = 0.0
        if args.notes_bin:
            block = take_notes(
                args.notes_bin, args.ledger, args.fallback, block, before
            )
            fast_s = max((w["s"] for w in block), default=0.0)
            if notes_out:
                for w in block:
                    notes_out.write(json.dumps(w, ensure_ascii=False) + "\n")
                notes_out.flush()
        pending += block
        notes = sum(len(w["notes"]) for w in pending)
        tick = time.monotonic()
        placed = merges = 0
        try:
            placed = place(args.model, themes, ledger, pending)
            if notes and not placed:  # nothing filed: try once more
                placed = place(args.model, themes, ledger, pending)
            if notes and not placed:  # still nothing: keep these notes for next time
                raise RuntimeError(f"no note of {notes} was filed")
            merges = compact(args.model, themes)
            error = None
            try:
                ledger = update_ledger(args.model, themes, ledger, pending)
                with open(args.ledger, "w") as f:
                    json.dump(ledger, f, ensure_ascii=False)
            except Exception as e:  # the old ledger still helps
                error = f"ledger: {e}"
            pending = []
        except Exception as e:  # keep the map; these notes go into the next update
            error = str(e)
        took = time.monotonic() - tick
        w = source[k - 1]
        snap = {
            "t0": w["t0"],
            "t1": w["t1"],
            "fast_s": round(fast_s, 1),
            "slow_s": round(took, 1),
            "placed": placed,
            "notes": notes,
            "error": error,
            "ledger": ledger,
            "nodes": to_nodes(themes),
        }
        print(json.dumps(snap, ensure_ascii=False), flush=True)
        ideas = len(numbered_ideas(themes))
        print(
            f"[{int(w['t1'] // 60)}m] {took:.0f}s, {len(themes)} themes, {ideas} ideas,"
            f" filed {placed}/{notes} notes, {merges} merges,"
            f" glossary {len(ledger['glossary'])}, now: {ledger['now'][:50]}"
            + (f" ERR {error[:80]}" if error else ""),
            file=sys.stderr,
            flush=True,
        )
    print("\n" + map_text(themes, ledger), file=sys.stderr)


if __name__ == "__main__":
    main()

"""Slow loop: file the newest notes into the mind map every few minutes.

The fast loop (notes.swift) only takes notes. Here a larger local model sees the
whole current map and the notes since the last update, and says where each new
note goes: which theme and which idea (existing or new); small talk is skipped.
Code applies that, so every note is accounted for and the answer stays small
however big the map grows. (Asking the model to rewrite the whole map instead
made it copy the old map once it held ~50 ideas.)

When a theme grows past its limit, one small call merges that theme's ideas;
when there are too many themes, one call merges themes. Seeing the whole map is
what files a return to an earlier subject under the right theme.

Replays a finished notes log as if live, one update every N windows, and prints
viewer snapshots (one JSON line per update).
Usage: python replan.py notes.jsonl --model gemma4:12b [--every 6] > snapshots.jsonl
"""

import argparse
import json
import sys
import time
import urllib.request

MAX_THEMES, MAX_IDEAS = 10, 8
TIMEOUT = 240  # seconds per request

# Skipping is written as theme "-": a separate yes/no "skip" field was answered
# "true" for every note while the placement itself was filled in correctly.
PLACE_RULES = f"""You keep the mind map of a live meetup that is still going on.
You get the current map (themes, and numbered ideas under them) and new numbered
notes (minute, subject, what was said). For every new note say where it goes:
- the theme: an existing theme name, written exactly, or a new theme of 1-4 words
  when no theme fits (there can be at most {MAX_THEMES} themes);
- the idea: the number of an existing idea the note adds to, or 0 for a new idea;
- for a new idea, its label: a short, specific phrase of at most 8 words.
Only for pure small talk, write "-" as the theme. Everything of substance goes on
the map.
People come back to subjects: a note may belong to a theme that started long ago.
Write themes and labels in Ukrainian."""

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


def ask(model: str, rules: str, prompt: str, schema: dict) -> dict:
    body = {
        "model": model,
        "stream": False,
        "think": False,
        "format": schema,
        # Prompts stay under ~2k tokens. A small context and keeping the model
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


# The map: [{"name": str, "ideas": [{"label": str, "minutes": [int]}]}]


def numbered_ideas(themes: list[dict]) -> list[dict]:
    return [i for t in themes for i in t["ideas"]]


def map_text(themes: list[dict]) -> str:
    if not themes:
        return "(empty)"
    n, lines = 0, []
    for t in themes:
        lines.append(f"- {t['name']}")
        for i in t["ideas"]:
            n += 1
            lines.append(f"  {n}. {i['label']} ({', '.join(map(str, i['minutes']))}′)")
    return "\n".join(lines)


def notes_list(windows: list[dict]) -> list[tuple[int, dict]]:
    return [(int(w["t0"] // 60), n) for w in windows for n in w["notes"]]


def place(model: str, themes: list[dict], notes: list[tuple[int, dict]]) -> int:
    """File each note into the map. Returns how many notes landed on it."""
    text = "\n".join(
        f"{k + 1}. {m}′ {n['label']}: {n['summary']}" for k, (m, n) in enumerate(notes)
    )
    prompt = f"Current map:\n{map_text(themes)}\n\nNew notes:\n{text}"
    ideas = numbered_ideas(themes)
    placed = set()
    for p in ask(model, PLACE_RULES, prompt, PLACE_SCHEMA)["placements"]:
        k = p["note"] - 1
        if p["theme"].strip() == "-" or not 0 <= k < len(notes) or k in placed:
            continue
        minute = notes[k][0]
        if 1 <= p["idea"] <= len(ideas):  # adds to an existing idea
            idea = ideas[p["idea"] - 1]
            if minute not in idea["minutes"]:
                idea["minutes"].append(minute)
            placed.add(k)
            continue
        label, name = p["label"].strip(), p["theme"].strip()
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
            same["minutes"].append(minute)
        else:
            theme["ideas"].append({"label": label, "minutes": [minute]})
        placed.add(k)
    return len(placed)


def regroup(model: str, rules: str, items: list[str], n: int) -> list[dict]:
    """Ask the model to merge `items` into at most n groups; checked in code."""
    text = "\n".join(f"{k + 1}. {s}" for k, s in enumerate(items))
    groups = ask(model, rules.format(n=n), text, GROUP_SCHEMA)["groups"]
    seen, out = set(), []
    for g in groups:
        ids = [
            r - 1 for r in g["replaces"] if 0 < r <= len(items) and r - 1 not in seen
        ]
        if ids and g["label"].strip():
            seen.update(ids)
            out.append({"label": g["label"].strip(), "ids": ids})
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
    ap.add_argument("notes", type=argparse.FileType())
    ap.add_argument("--model", default="gemma4:12b")
    ap.add_argument("--every", type=int, default=6, help="update every N windows")
    args = ap.parse_args()

    windows = [json.loads(line) for line in args.notes if line.strip()]
    themes: list[dict] = []
    done = 0  # windows already filed
    stops = list(range(args.every, len(windows), args.every)) + [len(windows)]
    for k in stops:
        notes = notes_list(windows[done:k])
        tick = time.monotonic()
        placed = merges = 0
        try:
            placed = place(args.model, themes, notes)
            if notes and not placed:  # nothing filed: try once more
                placed = place(args.model, themes, notes)
            if notes and not placed:  # still nothing: keep these notes for next time
                raise RuntimeError(f"no note of {len(notes)} was filed")
            merges = compact(args.model, themes)
            done, error = k, None
        except Exception as e:  # keep the map; these notes go into the next update
            error = str(e)
        took = time.monotonic() - tick
        w = windows[k - 1]
        snap = {
            "t0": w["t0"],
            "t1": w["t1"],
            "fast_s": 0,
            "slow_s": round(took, 1),
            "placed": placed,
            "notes": len(notes),
            "error": error,
            "nodes": to_nodes(themes),
        }
        print(json.dumps(snap, ensure_ascii=False), flush=True)
        ideas = len(numbered_ideas(themes))
        print(
            f"[{int(w['t1'] // 60)}m] {took:.0f}s, {len(themes)} themes, {ideas} ideas,"
            f" filed {placed}/{len(notes)} notes, {merges} merges"
            + (f" ERR {error[:80]}" if error else ""),
            file=sys.stderr,
            flush=True,
        )
    print("\n" + map_text(themes), file=sys.stderr)


if __name__ == "__main__":
    main()

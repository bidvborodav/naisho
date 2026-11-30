"""Slow loop: file the newest notes into the mind map every few minutes.

The fast loop (notes.swift) only takes notes. Here a larger local model sees the
whole current map and the notes since the last update, each window with its
original Ukrainian text, and says where each note goes: which theme and which
idea (existing or new); small talk is skipped. Code applies that, so every note
is accounted for and the answer stays small however big the map grows. (Asking
the model to rewrite the whole map made it copy the old map once it held ~50
ideas.)

Each idea has a type (claim, decision, action, question, resource, person) that
the map model sets, and only takes notes of its type. Its label states what was
said; it keeps its notes' sentences for the detail panel.

After each update, one more call extends the topic ledger (ledger.json) for the
themes that update added to: what each theme is about and its key terms, and the
subject now. The glossary of names only grows, with forms found in the transcript.
The map model sees the theme summaries; the note-taker reads the ledger before
every window, so the same subject keeps the same words.

When a theme grows past its limit, one small call merges that theme's ideas;
when there are too many themes, one call merges themes.

Test mode runs both loops in turns, as they would run live: notes for N windows
with the current ledger, then a map update.
  python replan.py feed.jsonl --notes-bin ./notes [--fallback gemma4:12b] > snaps.jsonl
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
# All person ideas go to one theme, enforced in code: the model otherwise made a
# theme of each participant's name and squeezed subjects into catch-alls.
PEOPLE = "Учасники"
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
For every new note say what type it is and where it goes:
- the type, judged from the original text more than from the note's guess:
  person: a speaker says who they are, where they work or what they build;
  action: someone will do something (name who); decision: something agreed;
  question: a question left open or put to the group; resource: a repo, tool,
  link or document to look at; claim: any other opinion, fact or experience;
- the theme: an existing theme name, written exactly, or a new theme of 1-4 words
  when no theme fits (there can be at most {MAX_THEMES} themes). A theme is a
  subject, never a person's name; people go under "{PEOPLE}";
- the idea: the number of an existing idea of the same type that makes the same
  point, or 0 for a new idea; a person gets one idea for what they said about
  themselves, while their claims and proposals go under the subject;
- for a new idea, its label: a statement of what was said, at most 12 words, that
  makes sense read on its own: the specific thing and what about it (what it
  does, what worked, what failed, what was agreed). Never a topic heading and
  never only that something was discussed. For a question: the question itself.
  For a proposal or decision: what exactly. For a person: who they are and what
  they work on.
Only for pure small talk, write "-" as the theme. Everything of substance goes on
the map.
People come back to subjects: a note may belong to a theme that started long ago.
A window marked "continues" is still on the subject of the window before it.
Write themes and labels in Ukrainian."""

LEDGER_RULES = f"""You keep the topic ledger of a live meetup: a short memory
that helps the note-taker describe the same subject the same way every time.
You get the themes that were just added to, each with its current ledger entry
and its ideas, the glossary so far, and the newest notes with their original
Ukrainian speech recognition text. Return:
- for each of these themes, written exactly as given: its summary in English, at
  most 3 sentences, covering the whole theme: keep what the current summary says
  and add what is new; up to {MAX_TERMS} key terms (tools, products, methods)
  in their correct spelling; and its key point: one Ukrainian sentence with the
  most important conclusion, proposal or result in the theme, something a
  reader can use without the map; never a list of the subjects it covers;
- now: the subject being discussed at the end of the newest notes, in a few
  English words;
- glossary: only NEW names of tools, products or companies that occur in the
  Ukrainian text, in their correct spelling, each with the exact forms the text
  has for it. Never add people's first names. Do not repeat the glossary so far."""

COMPACT_RULES = """You tidy one theme of a mind map in Ukrainian. It has too many
ideas. Merge only ideas of the same type that make the same point, so that at most
{n} remain. Return the ideas to keep: a label that states what was said (at most
12 words, readable on its own) and the numbers of the old ideas each one
replaces. Every old idea must be in exactly one."""

UKRAINIAN_RULES = """Translate each theme name of a mind map into Ukrainian, 1-4
words. Keep product names as they are. Return the names in the same order."""

THEME_RULES = """You tidy the themes of a mind map in Ukrainian. There are too many.
Merge themes about the same subject so that at most {n} remain. Return the themes
to keep: a name of 1-4 words and the numbers of the old themes each one replaces.
Every old theme must be in exactly one."""


def obj(**props) -> dict:
    return {"type": "object", "required": list(props), "properties": props}


def arr(items: dict) -> dict:
    return {"type": "array", "items": items}


STR, INT = {"type": "string"}, {"type": "integer"}
KINDS = ("claim", "decision", "action", "question", "resource", "person")
PLACE_SCHEMA = obj(
    placements=arr(
        obj(note=INT, kind={"enum": list(KINDS)}, theme=STR, idea=INT, label=STR)
    )
)
GROUP_SCHEMA = obj(groups=arr(obj(label=STR, replaces=arr(INT))))
LEDGER_SCHEMA = obj(
    now=STR,
    themes=arr(obj(name=STR, summary=STR, terms=arr(STR), key=STR)),
    glossary=arr(obj(term=STR, heard_as=arr(STR))),
)
NAMES_SCHEMA = obj(names=arr(STR))
EMPTY_LEDGER = {"now": "", "themes": [], "glossary": []}
POINTS = 6  # note sentences kept per idea, for the detail panel
QUOTES = 2  # original window texts kept per idea


NUM_CTX = 8192
MAX_OUT = 2048  # output tokens per call; placements for ~15 notes take ~600
CALLS: list[dict] = []  # per model call since the last snapshot: step, tokens, seconds


def ask(model: str, rules: str, prompt: str, schema: dict, step: str = "") -> dict:
    body = {
        "model": model,
        "stream": False,
        "think": False,
        "format": schema,
        # Prompts stay around 3k tokens (CALLS tracks it). A small context and
        # keeping the model loaded avoid unload/reload stalls on a 16 GB Mac.
        "keep_alive": "30m",
        # The output cap stops a runaway generation (it repeated itself for 5 min).
        "options": {"temperature": 0, "num_ctx": NUM_CTX, "num_predict": MAX_OUT},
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
        reply = json.loads(r.read())
    # Ollama cuts a prompt longer than the context without an error: watch it.
    CALLS.append(
        {
            "step": step,
            "prompt": reply.get("prompt_eval_count", 0),
            "out": reply.get("eval_count", 0),
            "s": round(reply.get("total_duration", 0) / 1e9, 1),
        }
    )
    return json.loads(reply["message"]["content"])


def clean(label: str) -> str:
    """Drop idea numbers the model sometimes copies into labels ("X (8, 9)") and
    a final full stop."""
    return re.sub(r"\s*\(\d+(?:\s*,\s*\d+)*\)", "", label).strip().rstrip(".")


# The map: [{"name": str, "ideas": [{"label", "kind", "owner", "minutes": [int],
#                                     "points": [str]}]}]


def numbered_ideas(themes: list[dict]) -> list[dict]:
    return [i for t in themes for i in t["ideas"]]


def kind_of(note: dict) -> str:
    return note.get("kind") if note.get("kind") in KINDS else "claim"


def idea_text(n: int, i: dict) -> str:
    return f"{n}. [{i['kind']}] {i['label']} ({', '.join(map(str, i['minutes']))}′)"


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
            lines.append("  " + idea_text(n, i))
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
            notes.append((minute(w), {**n, "said": w.get("text", "")}))
            owner = f", owner {n['owner']}" if n.get("owner") else ""
            lines.append(
                f"  {len(notes)}. [{kind_of(n)}{owner}] {n['label']}: {n['summary']}"
            )
    return "\n".join(lines), notes


def placements(model: str, prompt: str, count: int) -> list[dict]:
    """Ask for exactly `count` placements: one per note."""
    schema = json.loads(json.dumps(PLACE_SCHEMA))
    schema["properties"]["placements"].update(minItems=count, maxItems=count)
    return ask(model, PLACE_RULES, prompt, schema, "place")["placements"]


def add_point(idea: dict, note: dict, m: int) -> None:
    if m not in idea["minutes"]:
        idea["minutes"].append(m)
    if note["summary"] not in idea["points"]:
        idea["points"] = (idea["points"] + [note["summary"]])[-POINTS:]
    if idea["kind"] == "action" and note.get("owner") and not idea["owner"]:
        idea["owner"] = note["owner"]
    # The original words, for when a note lost the content.
    quotes = idea.setdefault("quotes", [])
    if note.get("said") and note["said"] not in quotes:
        idea["quotes"] = (quotes + [note["said"]])[-QUOTES:]


def place(model: str, themes: list[dict], ledger: dict, windows: list[dict]) -> int:
    """File each note into the map. Returns how many notes landed on it; marks the
    themes it added to as "touched" for the ledger."""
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
    home = {id(i): t for t in themes for i in t["ideas"]}
    placed = set()
    for p in answer:
        k = p["note"] - 1
        if p["theme"].strip() == "-" or not 0 <= k < len(notes) or k in placed:
            continue
        m, note = notes[k]
        kind = p.get("kind") if p.get("kind") in KINDS else kind_of(note)
        if 1 <= p["idea"] <= len(ideas):
            idea = ideas[p["idea"] - 1]
            if idea["kind"] == kind:  # an idea only takes notes of its own type
                add_point(idea, note, m)
                placed.add(k)
                home[id(idea)]["touched"] = True
                continue
        # A new idea. Without a label of its own (it was meant for an idea of
        # another type), the note's sentence says what was said.
        label = clean(p["label"]) or clean(note["summary"])
        name = PEOPLE if kind == "person" else p["theme"].strip()
        if not name and 1 <= p["idea"] <= len(ideas):
            name = home[id(ideas[p["idea"] - 1])]["name"]
        if not name:
            continue
        theme = next((t for t in themes if t["name"].lower() == name.lower()), None)
        if theme is None:
            theme = {"name": name, "ideas": []}
            themes.append(theme)
        same = next(
            (
                i
                for i in theme["ideas"]
                if i["label"].lower() == label.lower()  # same words: one idea
            ),
            None,
        )
        if same is None:
            same = {
                "label": label,
                "kind": kind,
                "owner": "",
                "minutes": [],
                "points": [],
            }
            theme["ideas"].append(same)
        add_point(same, note, m)
        placed.add(k)
        theme["touched"] = True
    return len(placed)


CYRILLIC = re.compile("[а-яіїєґ]", re.IGNORECASE)


def ukrainian_names(model: str, themes: list[dict]) -> None:
    """Theme names must be Ukrainian; translate the ones that are not."""
    latin = [t for t in themes if not CYRILLIC.search(t["name"])]
    if not latin:
        return
    names = ask(
        model,
        UKRAINIAN_RULES,
        "\n".join(t["name"] for t in latin),
        NAMES_SCHEMA,
        "names",
    )["names"]
    taken = {t["name"].lower() for t in themes}
    for k, t in enumerate(latin[: len(names)]):  # no zip(strict=) on Python 3.9
        name = names[k].strip()
        if CYRILLIC.search(name) and name.lower() not in taken:
            t["name"] = name
            taken.add(name.lower())


def unique(items: list[str]) -> list[str]:
    seen, out = set(), []
    for x in items:
        if x.strip() and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x.strip())
    return out


def update_ledger(
    model: str, themes: list[dict], ledger: dict, windows: list[dict]
) -> dict:
    """Extend the ledger entries of the themes this update added to (not a rewrite:
    rewriting it all grew slow and drifted to the latest notes). The glossary only
    grows, and only with forms that occur in the transcript."""
    touched = [t for t in themes if t.pop("touched", False)]
    entries = {e["name"].lower(): e for e in ledger["themes"]}
    lines = []
    for t in touched:
        e = entries.get(t["name"].lower())
        lines.append(f"- {t['name']}")
        if e:
            lines.append(f"  summary so far: {e['summary']}")
        lines += [f"  [{i['kind']}] {i['label']}" for i in t["ideas"]]
    known = ", ".join(g["term"] for g in ledger["glossary"]) or "(empty)"
    text, _ = notes_text(windows)
    prompt = (
        "Themes just added to:\n" + "\n".join(lines) + f"\n\nGlossary so far: {known}"
        f"\n\nNewest notes:\n{text}"
    )
    new = ask(model, LEDGER_RULES, prompt, LEDGER_SCHEMA, "ledger")

    names = {t["name"].lower(): t["name"] for t in touched}
    for e in new["themes"]:
        name = names.get(e["name"].strip().lower())
        if name and e["summary"].strip():
            old = entries.get(name.lower(), {"terms": []})
            terms = unique(e["terms"] + old["terms"])[:MAX_TERMS]
            entries[name.lower()] = {
                "name": name,
                "summary": e["summary"],
                "terms": terms,
                "key": e["key"].strip() or old.get("key", ""),
            }
    on_map = {t["name"].lower() for t in themes}

    heard = " ".join(w.get("text", "") for w in windows).lower()
    glossary = [dict(g) for g in ledger["glossary"]]
    by_term = {g["term"].lower(): g for g in glossary}
    taken = {h.lower() for g in glossary for h in g["heard_as"]}
    for g in new["glossary"]:
        term = g["term"].strip()
        forms = [h for h in unique(g["heard_as"]) if h.lower() in heard]
        forms = [h for h in forms if h.lower() not in taken]  # never remap a form
        if not term or not (forms or term.lower() in heard):
            continue
        if term.lower() in by_term:
            by_term[term.lower()]["heard_as"] += forms
        elif len(glossary) < MAX_GLOSSARY:
            by_term[term.lower()] = {"term": term, "heard_as": forms}
            glossary.append(by_term[term.lower()])
        taken.update(h.lower() for h in forms)
    return {
        "now": new["now"] or ledger["now"],
        "themes": [e for k, e in entries.items() if k in on_map],
        "glossary": glossary,
    }


def regroup(model: str, rules: str, items: list[str], n: int) -> list[dict]:
    """Ask the model to merge `items` into at most n groups; checked in code."""
    text = "\n".join(f"{k + 1}. {s}" for k, s in enumerate(items))
    groups = ask(model, rules.format(n=n), text, GROUP_SCHEMA, "merge")["groups"]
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
                    "touched": any(themes[k].get("touched") for k in g["ids"]),
                }
            )
            merges += len(g["ids"]) - 1
        themes[:] = new
    for t in themes:
        if len(t["ideas"]) <= MAX_IDEAS:
            continue
        items = [f"[{i['kind']}] {i['label']}" for i in t["ideas"]]
        new = []
        for g in regroup(model, COMPACT_RULES, items, MAX_IDEAS - 2):
            old = [t["ideas"][k] for k in g["ids"]]
            # Merges stay within one type: a mixed group splits by type, and only
            # the first type gets the new label.
            for n, kind in enumerate(unique([i["kind"] for i in old])):
                same = [i for i in old if i["kind"] == kind]
                new.append(
                    {
                        "label": (n == 0 and g["label"]) or same[0]["label"],
                        "kind": kind,
                        "owner": next((i["owner"] for i in same if i["owner"]), ""),
                        "minutes": sorted({m for i in same for m in i["minutes"]}),
                        "points": [p for i in same for p in i["points"]][-POINTS:],
                        "quotes": [q for i in same for q in i.get("quotes", [])][
                            -QUOTES:
                        ],
                    }
                )
                merges += len(same) - 1
        t["ideas"] = new
    return merges


def take_notes(
    notes_bin: str,
    ledger_path: str,
    options: list[str],
    windows: list[dict],
    before: dict | None,
) -> list[dict]:
    """Run the note-taker on these windows; it reads the current ledger."""
    cmd = [notes_bin, "--ledger", ledger_path, *options]
    lines = "\n".join(json.dumps(w, ensure_ascii=False) for w in windows) + "\n"
    if before:  # the note-taker restarts per batch: give it the window before
        lines = (
            json.dumps({**before, "context_only": True}, ensure_ascii=False)
            + "\n"
            + lines
        )
    out = subprocess.run(cmd, input=lines, capture_output=True, text=True, timeout=900)
    for line in out.stderr.splitlines():  # why the on-device model failed
        if "fallback" in line:
            print(line, file=sys.stderr, flush=True)
    return [json.loads(line) for line in out.stdout.splitlines() if line.strip()]


def to_nodes(themes: list[dict], ledger: dict = EMPTY_LEDGER) -> list[dict]:
    """The viewer's node list: root -> themes (with key point) -> ideas."""
    key = {e["name"].lower(): e.get("key", "") for e in ledger["themes"]}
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
                "key": key.get(t["name"].lower(), ""),
                "times": [m * 60 for m in minutes],
            }
        )
        for i in t["ideas"]:
            nodes.append(
                {
                    "id": len(nodes),
                    "parent": tid,
                    "kind": "idea",
                    "type": i["kind"],
                    "owner": i["owner"],
                    "label": i["label"],
                    "points": i["points"],
                    "quotes": i.get("quotes", []),
                    "times": [m * 60 for m in sorted(set(i["minutes"]))],
                }
            )
    return nodes


def batches(path: str, every: int, follow: bool):
    """Yield (windows, the window before them) to file in one update. Following a
    live feed, an update takes every window that arrived meanwhile, so the map
    never falls behind; the feed's {"end": true} line ends it."""
    before, rows, part, done = None, [], "", False
    with open(path) as f:
        while True:
            part += f.read()
            *lines, part = part.split("\n")
            if not follow:  # a finished file: its last line may lack a newline
                lines, part, done = lines + [part], "", True
            for line in filter(str.strip, lines):
                row = json.loads(line)
                done = done or bool(row.get("end"))
                if "t0" in row:
                    rows.append(row)
            while rows and (len(rows) >= every or done):
                take = rows if follow else rows[:every]
                rows = rows[len(take) :]
                yield take, before
                before = take[-1]
            if done:
                return
            time.sleep(2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="feed.jsonl, or notes.jsonl to replay")
    ap.add_argument(
        "--follow", action="store_true", help="the feed is live: wait for new windows"
    )
    ap.add_argument("--model", default="gemma4:12b")
    ap.add_argument("--every", type=int, default=6, help="update every N windows")
    ap.add_argument("--notes-bin", help="note-taker binary: run both loops in turns")
    ap.add_argument(
        "--fallback", help="Ollama model for notes Foundation Models refuses"
    )
    ap.add_argument(
        "--notes-model", help="Ollama model for all notes, instead of on-device"
    )
    ap.add_argument("--ledger", default="ledger.json")
    ap.add_argument("--notes-out", help="also write the notes taken here")
    args = ap.parse_args()

    notes_options = (["--fallback", args.fallback] if args.fallback else []) + (
        ["--model", args.notes_model] if args.notes_model else []
    )
    notes_out = open(args.notes_out, "w") if args.notes_out else None
    themes: list[dict] = []
    ledger = dict(EMPTY_LEDGER)
    with open(args.ledger, "w") as f:
        json.dump(ledger, f)
    pending: list[dict] = []  # windows with notes not yet on the map
    for block, before in batches(args.source, args.every, args.follow):
        last = block[-1]  # its times, even if the note-taker drops windows
        fast_s = 0.0
        if args.notes_bin:
            block = take_notes(
                args.notes_bin, args.ledger, notes_options, block, before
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
        filed: list[dict] = []
        try:
            placed = place(args.model, themes, ledger, pending)
            if notes and not placed:  # nothing filed: try once more
                placed = place(args.model, themes, ledger, pending)
            if notes and not placed:  # still nothing: keep these notes for next time
                raise RuntimeError(f"no note of {notes} was filed")
            ukrainian_names(args.model, themes)
            merges = compact(args.model, themes)
            error = None
            filed, pending = pending, []
        except Exception as e:  # keep the map; these notes go into the next update
            error = str(e)
        took = time.monotonic() - tick
        snap = {
            "t0": last["t0"],
            "t1": last["t1"],
            "fast_s": round(fast_s, 1),
            "slow_s": round(took, 1),
            # Live: seconds from the newest window's text to this map (feed "at").
            "lag_s": round(time.time() - last["at"], 1) if "at" in last else None,
            "placed": placed,
            "notes": notes,
            "error": error,
            "ledger": ledger,
            "calls": CALLS[:],
            # The note-taker's largest prompt in on-device tokens, and its context.
            "notes_prompt": max((b.get("prompt_tokens", 0) for b in block), default=0),
            "notes_context": max((b.get("context", 0) for b in block), default=0),
            "nodes": to_nodes(themes, ledger),
        }
        biggest = max((c["prompt"] for c in CALLS), default=0)
        CALLS.clear()
        near = biggest > 0.8 * NUM_CTX or (
            snap["notes_prompt"] > 0.8 * snap["notes_context"] > 0
        )
        print(json.dumps(snap, ensure_ascii=False), flush=True)
        ideas = len(numbered_ideas(themes))
        print(
            f"[{int(last['t1'] // 60)}m] {took:.0f}s, {len(themes)} themes,"
            f" {ideas} ideas, lag {snap['lag_s']}s,"
            f" filed {placed}/{notes} notes, {merges} merges,"
            f" glossary {len(ledger['glossary'])},"
            f" prompt max {biggest}/{NUM_CTX} tok,"
            f" notes {snap['notes_prompt']}/{snap['notes_context']} tok"
            + (" WARN prompt near context" if near else "")
            + f", now: {ledger['now'][:40]}"
            + (f" ERR {error[:80]}" if error else ""),
            file=sys.stderr,
            flush=True,
        )
        # The ledger only serves the next round, so it is updated after the map is
        # out: it took 56-75 s of every update. Its calls count in the next snapshot.
        if filed:
            try:
                ledger = update_ledger(args.model, themes, ledger, filed)
                with open(args.ledger, "w") as f:
                    json.dump(ledger, f, ensure_ascii=False)
            except Exception as e:  # the old ledger still helps
                print(f"  ledger: {e}", file=sys.stderr, flush=True)
    print("\n" + map_text(themes, ledger), file=sys.stderr)


if __name__ == "__main__":
    main()

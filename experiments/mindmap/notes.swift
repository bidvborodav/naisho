// Fast loop: one note line per window, from feed.py JSON lines on stdin.
// Foundation Models writes short English notes (its strongest language); it
// never edits the map. replan.py files the notes into the map.
//
// With --ledger, the topic ledger that replan.py keeps (what each theme is
// about, the subject now, one spelling per recurring name) is read before every
// window, so the same subject keeps the same words across windows.
//
// Usage: python feed.py in.m4a | ./notes [--ledger ledger.json] [--fallback MODEL | --model MODEL] > notes.jsonl
// Output: {"t0", "t1", "text", "notes": [{"label", "summary", "kind", "owner"}], "continues", "s", "error",
//          "prompt_tokens", "context"}  (on-device tokens: prompt + instructions + schema)

import Foundation
import FoundationModels

let kinds = ["claim", "decision", "action", "question", "resource", "person"]

@Generable struct Note: Codable {
  @Guide(description: "specific subject, 2-5 word noun phrase")
  var label: String
  @Guide(description: "one or two sentences with the content itself: what exactly was proposed, decided, asked, claimed or shown, with the options, numbers and reasons given")
  var summary: String
  @Guide(
    description: "claim: an opinion, fact or experience; decision: something agreed; action: something someone will do; question: an open question; resource: a repo, tool, link or document to look at; person: who a speaker is and what they work on",
    .anyOf(kinds))
  var kind: String
  @Guide(description: "for an action: who will do it, else empty")
  var owner: String
}

@Generable struct Notes: Codable {
  @Guide(description: "the subjects of substance in this fragment, usually one or two", .maximumCount(3))
  var notes: [Note]
  @Guide(description: "true if the fragment is still about the same subject as the previous fragment")
  var continues: Bool
}

let rules = """
  You take notes on a live meetup, one fragment at a time, in English.
  The text is speech recognition of Ukrainian (sometimes Russian) speech: expect wrong words, guess the meaning.
  Note what the fragment is really about: a specific project, tool, problem, idea, decision, question, \
  or who a speaker is and what they work on. Name the actual thing from the fragment, never a \
  generic category.
  The summary carries the content, so a reader who missed the meetup learns something from it: \
  which formats were proposed, what the tool does, what went wrong, what the question is. \
  Never write only that something was discussed, mentioned or talked about.
  Each note is about something different; do not repeat a note in other words.
  Mark what kind of note it is. When a speaker introduces themselves or their work, that is \
  a person note.
  When the context names the subject or a term, use those exact words, so the same subject is \
  always described the same way. Write names with the glossary spelling.
  Skip greetings, filler and small talk. Return an empty list if nothing is of substance.
  """

nonisolated(unsafe) let schema: [String: Any] = [
  "type": "object", "required": ["notes", "continues"],
  "properties": [
    "notes": [
      "type": "array", "maxItems": 3,
      "items": [
        "type": "object", "required": ["label", "summary", "kind", "owner"],
        "properties": [
          "label": ["type": "string"], "summary": ["type": "string"],
          "kind": ["type": "string", "enum": kinds], "owner": ["type": "string"],
        ],
      ],
    ],
    "continues": ["type": "boolean"],
  ],
]

// MARK: Topic ledger (written by replan.py)

struct Ledger: Decodable {
  struct Theme: Decodable { let name: String; let summary: String; let terms: [String] }
  struct Term: Decodable { let term: String; let heard_as: [String] }
  let now: String
  let themes: [Theme]
  let glossary: [Term]

  /// Compact context for a 4k-token model.
  var context: String {
    var lines = ["Discussed so far:"]
    lines += themes.map { "- \($0.summary)" + ($0.terms.isEmpty ? "" : " (\($0.terms.joined(separator: ", ")))") }
    if !glossary.isEmpty {
      lines.append("Glossary (spelling, then how speech recognition may hear it):")
      lines += glossary.map { "- \($0.term)" + ($0.heard_as.isEmpty ? "" : ": \($0.heard_as.joined(separator: ", "))") }
    }
    if !now.isEmpty { lines.append("Subject right before this fragment: \(now)") }
    return lines.joined(separator: "\n")
  }
}

func readLedger(_ path: String?) -> Ledger? {
  guard let path, let data = FileManager.default.contents(atPath: path) else { return nil }
  return try? JSONDecoder().decode(Ledger.self, from: data)
}

// MARK: Models

/// Used when Foundation Models refuses (guardrail) or fails.
func ollama(_ model: String, _ prompt: String) async throws -> Notes {
  var req = URLRequest(url: URL(string: "http://127.0.0.1:11434/api/chat")!)
  req.httpMethod = "POST"
  // A runaway generation once ran 5 minutes and stalled the live map: notes are
  // short, so cap the output and give up after 90 s.
  req.timeoutInterval = 90
  req.httpBody = try JSONSerialization.data(withJSONObject: [
    "model": model, "stream": false, "format": schema, "think": false, "keep_alive": "30m",
    // Same context as replan.py, so Ollama never reloads the shared model.
    "options": ["temperature": 0, "num_ctx": 8192, "num_predict": 512],
    "messages": [["role": "system", "content": rules], ["role": "user", "content": prompt]],
  ])
  let (data, _) = try await URLSession.shared.data(for: req)
  let reply = try JSONSerialization.jsonObject(with: data) as? [String: Any]
  if let message = reply?["error"] as? String {  // e.g. no memory to load the model
    throw NSError(domain: "ollama", code: 1, userInfo: [NSLocalizedDescriptionKey: message])
  }
  let content = ((reply?["message"] as? [String: Any])?["content"] as? String) ?? "{}"
  return try JSONDecoder().decode(Notes.self, from: Data(content.utf8))
}

/// A fresh session per call keeps the 4k context empty.
func onDevice(_ prompt: String) async throws -> Notes {
  try await LanguageModelSession(instructions: rules).respond(to: prompt, generating: Notes.self).content
}

/// On-device first, once more after a pause, then the Ollama fallback. On-device
/// fails while memory is short (ModelManagerError 1013 inside its safety check),
/// e.g. live, with speech recognition and the map model loaded on 16 GB; --model
/// then uses an Ollama model for every window.
func take(_ prompt: String, fallback: String?) async throws -> Notes {
  if let model { return try await ollama(model, prompt) }
  do {
    return try await onDevice(prompt)
  } catch {
    try? await Task.sleep(for: .seconds(2))
    do {
      return try await onDevice(prompt)
    } catch {
      guard let fallback else { throw error }
      FileHandle.standardError.write("  fallback (\(error.localizedDescription.prefix(60)))\n".data(using: .utf8)!)
      return try await ollama(fallback, prompt)
    }
  }
}

// MARK: Checks

/// A summary that only says a subject came up, with nothing about what was said.
func isEmptyTalk(_ summary: String) -> Bool {
  summary.range(
    of: #"\b(is|are|was|were) (discussing|talking about|mentioning)\b|\b(discuss(es|ed)?|mention(s|ed)?|talk(s|ed)? about)\b"#,
    options: [.regularExpression, .caseInsensitive]) != nil
}

func words(_ s: String) -> Set<String> {
  Set(s.lowercased().split { !$0.isLetter && !$0.isNumber }.map(String.init))
}

/// Drops notes that repeat an earlier note of the same window in other words.
func distinct(_ notes: [Note]) -> [Note] {
  var kept: [Note] = []
  for n in notes {
    let a = words(n.summary)
    let repeats = kept.contains {
      let b = words($0.summary)
      return Double(a.intersection(b).count) / Double(max(1, a.union(b).count)) >= 0.5
    }
    if !repeats { kept.append(n) }
  }
  return kept
}

// MARK: Loop

struct Window: Decodable {
  let t0: Double, t1: Double, text: String
  let context_only: Bool?  // the window before this batch: read, but take no notes
}
struct Line: Encodable {
  let t0: Double, t1: Double, text: String
  let notes: [Note], continues: Bool
  let s: Double, error: String?
  let prompt_tokens: Int, context: Int
}

let args = CommandLine.arguments
let fallback = args.firstIndex(of: "--fallback").map { args[$0 + 1] }
let model = args.firstIndex(of: "--model").map { args[$0 + 1] }  // skip on-device
let ledgerPath = args.firstIndex(of: "--ledger").map { args[$0 + 1] }
var previous = ""
while let raw = readLine() {
  guard let w = try? JSONDecoder().decode(Window.self, from: Data(raw.utf8)) else { continue }
  if w.context_only == true {
    previous = String(w.text.suffix(300))
    continue
  }
  var prompt = readLedger(ledgerPath).map { "\($0.context)\n\n" } ?? ""
  if !previous.isEmpty { prompt += "End of the previous fragment, for context only:\n…\(previous)\n\n" }
  prompt += "New fragment:\n\(w.text)"
  // Prompt size against the on-device context (4k), to watch as the ledger grows.
  let model = SystemLanguageModel.default
  let tokens =
    (try? await model.tokenCount(for: prompt) + model.tokenCount(for: Instructions(rules))
      + model.tokenCount(for: Notes.generationSchema)) ?? 0
  let start = ContinuousClock.now
  var out = Notes(notes: [], continues: false)
  var failure: String?
  do {
    out = try await take(prompt, fallback: fallback)
    if out.notes.contains(where: { isEmptyTalk($0.summary) }) {  // ask once for the content
      let again = prompt + "\n\nSay what was actually said: the proposals, options, facts or the question itself, not only that it was discussed."
      if let retry = try? await take(again, fallback: fallback),
        !retry.notes.contains(where: { isEmptyTalk($0.summary) })
      {
        out = retry
      }
    }
    out.notes = distinct(out.notes)
  } catch { failure = "\(error)" }
  let d = ContinuousClock.now - start
  let s = Double(d.components.seconds) + Double(d.components.attoseconds) / 1e18
  previous = String(w.text.suffix(300))
  // Nothing to continue in the first window of a run.
  let continues = out.continues && w.t0 > 0
  let line = Line(t0: w.t0, t1: w.t1, text: w.text, notes: out.notes, continues: continues, s: s, error: failure,
    prompt_tokens: tokens, context: model.contextSize)
  print(String(data: try JSONEncoder().encode(line), encoding: .utf8)!)
  fflush(stdout)
  FileHandle.standardError.write(
    "[\(Int(w.t0 / 60))m] \(String(format: "%.1f", s))s \(out.continues ? "↺ " : "")\(out.notes.map(\.label).joined(separator: " | "))\n"
      .data(using: .utf8)!)
}

// Fast loop: one note line per window, from feed.py JSON lines on stdin.
// Foundation Models writes short English notes (its strongest language); it
// never edits the map. replan.py turns the whole notes log into the map.
//
// Usage: python feed.py in.m4a | ./notes [--fallback MODEL] > notes.jsonl
// Output: {"t0", "t1", "notes": [{"label", "summary"}], "s", "error"}

import Foundation
import FoundationModels

@Generable struct Note: Codable {
  @Guide(description: "specific subject, 2-5 word noun phrase")
  var label: String
  @Guide(description: "one sentence: what was said about it")
  var summary: String
}

@Generable struct Notes: Codable {
  @Guide(description: "the subjects of substance in this fragment, usually one or two", .maximumCount(3))
  var notes: [Note]
}

let rules = """
  You take notes on a live meetup, one fragment at a time, in English.
  The text is speech recognition of Ukrainian (sometimes Russian) speech: expect wrong words, guess the meaning.
  Note what the fragment is really about: a specific project, tool, problem, idea, decision, question, \
  or who a speaker is and what they work on. Be specific: "invoice parsing script", not "AI".
  Skip greetings, filler and small talk. Return an empty list if nothing is of substance.
  """

nonisolated(unsafe) let schema: [String: Any] = [
  "type": "object", "required": ["notes"],
  "properties": ["notes": [
    "type": "array", "maxItems": 3,
    "items": [
      "type": "object", "required": ["label", "summary"],
      "properties": ["label": ["type": "string"], "summary": ["type": "string"]],
    ],
  ]],
]

/// Used when Foundation Models refuses (guardrail) or fails.
func ollama(_ model: String, _ prompt: String) async throws -> Notes {
  var req = URLRequest(url: URL(string: "http://127.0.0.1:11434/api/chat")!)
  req.httpMethod = "POST"
  req.timeoutInterval = 300
  req.httpBody = try JSONSerialization.data(withJSONObject: [
    "model": model, "stream": false, "format": schema, "think": false, "options": ["temperature": 0],
    "messages": [["role": "system", "content": rules], ["role": "user", "content": prompt]],
  ])
  let (data, _) = try await URLSession.shared.data(for: req)
  let reply = try JSONSerialization.jsonObject(with: data) as? [String: Any]
  let content = ((reply?["message"] as? [String: Any])?["content"] as? String) ?? "{}"
  return try JSONDecoder().decode(Notes.self, from: Data(content.utf8))
}

func take(_ prompt: String, fallback: String?) async throws -> Notes {
  do {
    // A fresh session per call keeps the 4k context empty.
    return try await LanguageModelSession(instructions: rules).respond(to: prompt, generating: Notes.self).content
  } catch {
    guard let fallback else { throw error }
    FileHandle.standardError.write("  fallback (\(error.localizedDescription.prefix(60)))\n".data(using: .utf8)!)
    return try await ollama(fallback, prompt)
  }
}

struct Window: Decodable { let t0: Double; let t1: Double; let text: String }
struct Line: Encodable { let t0: Double; let t1: Double; let notes: [Note]; let s: Double; let error: String? }

let args = CommandLine.arguments
let fallback = args.firstIndex(of: "--fallback").map { args[$0 + 1] }
var previous = ""
while let raw = readLine() {
  guard let w = try? JSONDecoder().decode(Window.self, from: Data(raw.utf8)) else { continue }
  let context = previous.isEmpty ? "" : "End of the previous fragment, for context only:\n…\(previous)\n\n"
  let start = ContinuousClock.now
  var notes: [Note] = []
  var failure: String?
  do { notes = try await take("\(context)New fragment:\n\(w.text)", fallback: fallback).notes } catch { failure = "\(error)" }
  let d = ContinuousClock.now - start
  let s = Double(d.components.seconds) + Double(d.components.attoseconds) / 1e18
  previous = String(w.text.suffix(300))
  print(String(data: try JSONEncoder().encode(Line(t0: w.t0, t1: w.t1, notes: notes, s: s, error: failure)), encoding: .utf8)!)
  fflush(stdout)
  FileHandle.standardError.write("[\(Int(w.t0 / 60))m] \(String(format: "%.1f", s))s \(notes.map(\.label).joined(separator: " | "))\n".data(using: .utf8)!)
}

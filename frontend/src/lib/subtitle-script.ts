import { MAX_SPEECH_TEXT_LENGTH } from "@/constants"
import type { MultiVoiceScriptBlock } from "@/lib/dialogue-script"
import { formatSubtitleTime, subtitleTimingError } from "@/lib/subtitle-timing"

export const MAX_SUBTITLE_FILE_BYTES = 128_000
const LABEL = /^([\p{L}\p{N}][\p{L}\p{N}\p{M} ._'()-]{0,48}):[ \t]+(.*)$/u

/** Import a deliberately bounded, single-speaker-per-cue SRT/WebVTT subset. */
export function parseSubtitleScript(source: string, filename: string): MultiVoiceScriptBlock[] {
  const extension = filename.split(".").at(-1)?.toLowerCase()
  if (extension !== "srt" && extension !== "vtt") throw new Error("Choose an .srt or .vtt subtitle file.")
  if (new TextEncoder().encode(source).length > MAX_SUBTITLE_FILE_BYTES) throw new Error("Subtitle files must be 128 KB or smaller.")
  const normalized = source.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").trim()
  if (!normalized) throw new Error("The subtitle file is empty.")
  const sections = normalized.split(/\n(?:[ \t]*\n)+/).map(section => section.trim()).filter(Boolean)
  if (extension === "vtt") {
    const header = sections.shift()!
    if (!/^WEBVTT(?:[ \t][^\n]*)?(?:\n[^\n]*)*$/.test(header) || header.includes("-->")) {
      throw new Error("VTT files must start with a WEBVTT header followed by a blank line.")
    }
  }
  const blocks: MultiVoiceScriptBlock[] = []
  for (const section of sections) {
    if (extension === "vtt" && /^(?:NOTE(?:[ \t\n]|$)|STYLE(?:\n|$)|REGION(?:\n|$))/.test(section)) continue
    const lines = section.split("\n").map(line => line.trim())
    if (!lines[0].includes("-->")) {
      if (extension === "srt" && !/^\d+$/.test(lines[0])) throw new Error(`Cue ${blocks.length + 1} has an invalid SRT index.`)
      lines.shift() // numeric SRT index or optional VTT cue identifier
    }
    const timing = lines.shift()?.match(/^(\S+)[ \t]+-->[ \t]+(\S+)(.*)$/)
    const index = blocks.length + 1
    if (!timing || (extension === "srt" && timing[3].trim())) throw new Error(`Cue ${index} has an invalid timestamp line.`)
    const startTimeMs = timestamp(timing[1], extension, index)
    const endTimeMs = timestamp(timing[2], extension, index)
    const { text, speakerLabel } = cueText(lines.join("\n"), index)
    blocks.push({ id: `subtitle-cue-${index}`, text, speakerLabel, voiceId: null, voiceName: null, voiceSettings: null, startTimeMs, endTimeMs })
  }
  if (!blocks.length) throw new Error("The subtitle file has no speakable cues.")
  const timingError = subtitleTimingError(blocks)
  if (timingError) throw new Error(timingError)
  if (blocks.some(block => block.speakerLabel) && blocks.some(block => !block.speakerLabel)) {
    throw new Error("Label every cue with a character, or remove all labels to use one voice for the file.")
  }
  if (blocks.map(block => block.text).join("\n").length > MAX_SPEECH_TEXT_LENGTH) {
    throw new Error(`Subtitle dialogue must be ${MAX_SPEECH_TEXT_LENGTH} characters or fewer.`)
  }
  return blocks
}

function timestamp(value: string, format: "srt" | "vtt", index: number): number {
  const match = format === "srt"
    ? /^(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})$/.exec(value)
    : /^(?:(\d{2,}):)?([0-5]\d):([0-5]\d)\.(\d{3})$/.exec(value)
  if (!match) throw new Error(`Cue ${index} has an invalid ${format.toUpperCase()} timestamp.`)
  return ((Number(match[1] ?? 0) * 60 + Number(match[2])) * 60 + Number(match[3])) * 1000 + Number(match[4])
}

function cueText(payload: string, index: number) {
  const voices = [...payload.matchAll(/<v(?:\.[^\s>]+)*[ \t]+([^>]+)>/g)]
  if (voices.length > 1 || (voices.length === 1 && payload.slice(0, voices[0].index).trim())) {
    throw new Error(`Cue ${index} must contain only one character. Split it into separate cues.`)
  }
  let text = payload.replace(/<v(?:\.[^\s>]+)*[ \t]+[^>]+>/g, "")
    .replace(/<\/?(?:b|i|u|v|ruby|rt|c(?:\.[^\s>]+)*|lang(?:[ \t]+[^>]+)?)>/g, "")
    .replace(/<(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}>/g, "")
  if (/<[^>]+>/.test(text) || text.includes("-->")) throw new Error(`Cue ${index} contains unsupported markup or a missing blank line.`)
  text = decodeEntities(text).trim()
  const lines = text.split("\n")
  if (lines.slice(1).some(line => LABEL.test(line) || /^[-–—][ \t]+/.test(line))) {
    throw new Error(`Cue ${index} may contain multiple characters. Use one character per cue.`)
  }
  const label = LABEL.exec(lines[0])
  let speakerLabel = voices[0] ? decodeEntities(voices[0][1]).trim().replace(/\s+/g, " ") : null
  if (!speakerLabel && label) {
    speakerLabel = label[1].trim().replace(/\s+/g, " ")
    lines[0] = label[2]
  }
  text = lines.join(" ").replace(/\s+/g, " ").trim()
  if (!text) throw new Error(`Cue ${index} has no speakable text.`)
  return { text, speakerLabel }
}

function decodeEntities(text: string): string {
  const named: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", lrm: "", rlm: "" }
  return text.replace(/&(#x[\da-f]+|#\d+|amp|lt|gt|quot|apos|nbsp|lrm|rlm);/gi, (entity, code: string) => {
    if (!code.startsWith("#")) return named[code.toLowerCase()] ?? entity
    const point = code[1].toLowerCase() === "x" ? parseInt(code.slice(2), 16) : Number(code.slice(1))
    return point > 0 && point <= 0x10ffff && !(point >= 0xd800 && point <= 0xdfff) ? String.fromCodePoint(point) : "�"
  })
}

/** Rebuild an editable source after generation so reimport cannot discard cue timing. */
export function subtitleSource(blocks: MultiVoiceScriptBlock[]): string {
  const error = subtitleTimingError(blocks)
  if (error) throw new Error(error)
  const cues = blocks.map((block, index) => {
    const text = escapeSubtitleText(block.text)
    const payload = block.speakerLabel ? `<v ${escapeSubtitleText(block.speakerLabel)}>${text}</v>` : text
    return `${index + 1}\n${formatSubtitleTime(block.startTimeMs!)} --> ${formatSubtitleTime(block.endTimeMs!)}\n${payload}`
  })
  return `WEBVTT\n\n${cues.join("\n\n")}`
}

function escapeSubtitleText(text: string): string {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
}

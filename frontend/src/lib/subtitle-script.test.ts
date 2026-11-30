import { describe, expect, it } from "vitest"
import { parseSubtitleScript, subtitleSource } from "./subtitle-script"

const srt = (text = "Welcome.", start = "00:00:02,800", end = "00:00:08,000") => `1\n${start} --> ${end}\n${text}`

describe("subtitle import", () => {
  it("preserves leading silence, gaps, multiline text and BOM/CRLF", () => {
    const blocks = parseSubtitleScript(`\uFEFF${srt("Welcome\nto the team.")}\n\n2\n00:00:08,500 --> 00:00:13,500\nNext line.\n`.replace(/\n/g, "\r\n"), "welcome.SRT")
    expect(blocks).toMatchObject([
      { startTimeMs: 2800, endTimeMs: 8000, text: "Welcome to the team.", speakerLabel: null },
      { startTimeMs: 8500, endTimeMs: 13500, text: "Next line." },
    ])
  })
  it("imports named characters without speaking their labels", () => {
    const blocks = parseSubtitleScript(`${srt("Mia: Welcome.")}\n\n2\n00:00:09,000 --> 00:00:10,000\nMason: Thanks.`, "cast.srt")
    expect(blocks.map(b => [b.speakerLabel, b.text])).toEqual([["Mia", "Welcome."], ["Mason", "Thanks."]])
  })
  it("supports VTT identifiers, settings, voice spans, comments and display markup", () => {
    const blocks = parseSubtitleScript('WEBVTT Demo\n\nNOTE internal note\nDo not speak\n\nSTYLE\n::cue { color: lime }\n\nintro\n00:02.800 --> 00:08.000 align:start\n<v Mia><b>Hello</b> &amp; <i>welcome</i>.</v>\n\n00:08.000 --> 00:10.000\n<v Mason>&#84;hanks&#33;', "cast.vtt")
    expect(blocks.map(b => [b.speakerLabel, b.text])).toEqual([["Mia", "Hello & welcome."], ["Mason", "Thanks!"]])
    expect(blocks[1].startTimeMs).toBe(8000)
  })
  it.each([
    ["", "empty"],
    [srt(""), "speakable"],
    [srt("Hello", "00:60:01,000"), "timestamp"],
    [srt("Hello", "00:00:08,000", "00:00:02,800"), "times"],
    [`${srt()}\n\n${srt()}`, "overlaps"],
    [`${srt("Mia: Hello")}\n\n2\n00:00:09,000 --> 00:00:10,000\nUnlabeled.`, "Label every cue"],
    [srt("Mia: Hello\nMason: Hi"), "multiple characters"],
    [srt("<v Mia>Hello</v><v Mason>Hi</v>"), "one character"],
    [srt("Hello\n2\n00:00:09,000 --> 00:00:10,000\nHi"), "blank line"],
    [srt("<script>alert(1)</script>"), "unsupported markup"],
    [srt("x".repeat(5001)), "characters"],
    [srt("x".repeat(128001)), "128 KB"],
    [srt("Hello", "01:00:00,000", "01:00:01,000"), "one-hour"],
  ])("rejects invalid input without dropping cues (%#)", (text, error) => {
    expect(() => parseSubtitleScript(text, "script.srt")).toThrow(error)
  })
  it("requires a separated VTT header and accepts plain VTT cues", () => {
    expect(() => parseSubtitleScript("00:01.000 --> 00:02.000\nHi", "script.vtt")).toThrow("header")
    expect(() => parseSubtitleScript("WEBVTT\n00:01.000 --> 00:02.000\nHi", "script.vtt")).toThrow("header")
    expect(parseSubtitleScript("WEBVTT\n\n00:01.000 --> 00:02.000\nHi", "script.vtt")[0].text).toBe("Hi")
    expect(() => parseSubtitleScript(srt(), "script.txt")).toThrow(".srt or .vtt")
  })
})

it("rebuilds a timed source for archived row edits without losing cue windows", () => {
  const original = parseSubtitleScript("WEBVTT\n\n00:02.800 --> 00:08.000\n<v Mia>Hello", "script.vtt")
  const edited = [{ ...original[0], text: "Updated line." }]
  expect(parseSubtitleScript(subtitleSource(edited), "script.vtt")).toEqual(edited)
})

it.each(["\n\n\n", "\n\n\n\n", "\n \n\t\n\n"])("accepts extra blank separators in SRT and VTT", separator => {
  const second = "2\n00:00:09,000 --> 00:00:10,000\nNext."
  expect(parseSubtitleScript(srt() + separator + second, "script.srt")).toHaveLength(2)
  expect(parseSubtitleScript("WEBVTT" + separator + "00:02.800 --> 00:08.000\nHello" + separator + "00:09.000 --> 00:10.000\nNext.", "script.vtt")).toHaveLength(2)
})

it("round trips literal markup, entities, arrows, and unrestricted VTT character names", () => {
  const blocks = parseSubtitleScript("WEBVTT\n\n00:02.800 --> 00:08.000\n<v Mia &amp; Team>Say &lt;hello&gt;, &amp;lt;literal&amp;gt; or --&gt;.</v>", "script.vtt")
  const archived = subtitleSource(blocks)
  expect(parseSubtitleScript(archived, "script.vtt")).toEqual(blocks)
  expect(subtitleSource(parseSubtitleScript(archived, "script.vtt"))).toBe(archived)
})

it("rejects partially timed source reconstruction rather than dropping timing", () => {
  const cue = parseSubtitleScript(srt(), "script.srt")[0]
  expect(() => subtitleSource([{ ...cue, startTimeMs: undefined }])).toThrow("valid start and end")
  expect(() => subtitleSource([{ ...cue, startTimeMs: undefined, endTimeMs: undefined }, cue])).toThrow("valid start and end")
})

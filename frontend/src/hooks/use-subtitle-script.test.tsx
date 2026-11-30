import { act, renderHook } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { useDialogueScript } from "./use-dialogue-script"
import { buildDialogueScriptSnapshot } from "@/lib/generated-audio-script-snapshot"
import { parseDialogueDraft } from "@/lib/dialogue-draft"
import type { VoiceAsset } from "@/types"

const voice = { id: "narrator", name: "Narrator" } as VoiceAsset
const other = { id: "other", name: "Other" } as VoiceAsset
const source = "1\n00:00:02,800 --> 00:00:08,000\nHello.\n\n2\n00:00:09,000 --> 00:00:10,000\nWelcome."

describe("timed dialogue state", () => {
  it("detects pasted subtitle timestamp lines without treating arrows in dialogue as subtitles", () => {
    const { result } = renderHook(() => useDialogueScript({ defaultVoice: voice, voices: [voice] }))
    act(() => { result.current.importFromText("Narrator: Follow A --> B.") })
    expect(result.current.isTimed).toBe(false)
    expect(result.current.blocks[0].text).toBe("Follow A --> B.")
    act(() => { result.current.importFromText(source.replaceAll("\n", "\r\n")) })
    expect(result.current.isTimed).toBe(true)
    expect(result.current.blocks[0].startTimeMs).toBe(2800)
    act(() => { result.current.importFromText("WEBVTT\n\n00:00.000 --> 00:01.000\nHello.") })
    expect(result.current.isTimed).toBe(true)
    expect(result.current.blocks[0].endTimeMs).toBe(1000)
  })
  it("uses one source voice for unlabeled cues and preserves timing in edits and restores", () => {
    const { result, rerender } = renderHook(({ defaultVoice }) => useDialogueScript({ defaultVoice, voices: [voice, other] }), { initialProps: { defaultVoice: voice } })
    act(() => { result.current.importFromText(source, "hello.srt") })
    expect(result.current.isTimed).toBe(true)
    expect(result.current.segmentBuild.segments[0]).toMatchObject({ startTimeMs: 2800, endTimeMs: 8000, voiceId: voice.id })
    act(() => {
      result.current.updateBlockVoice("subtitle-cue-1", other)
      result.current.updateBlockSpeakerLabel("subtitle-cue-1", "Changed")
      result.current.setAllBlocksSelected(true)
    })
    act(() => { result.current.assignSelectedBlocks(other) })
    expect(result.current.blocks.every(block => block.voiceId === null && block.speakerLabel === null)).toBe(true)
    rerender({ defaultVoice: other })
    expect(result.current.segmentBuild.segments.every(segment => segment.voiceId === other.id)).toBe(true)
    act(() => { result.current.updateBlockText("subtitle-cue-1", "Edited.") })
    const snapshot = buildDialogueScriptSnapshot({ dialogueBlocks: result.current.blocks, speakerMappings: [], sourceVoiceId: other.id, text: source })
    act(() => { result.current.restoreState({ blocks: snapshot.dialogueBlocks, speakerMappings: [] }) })
    expect(result.current.segmentBuild.segments[0]).toMatchObject({ text: "Edited.", startTimeMs: 2800, endTimeMs: 8000 })
    const envelope = { version: 1, writerId: "test", revision: "1", draft: { identity: "script", sourceText: source, sourceExpanded: false, blocks: result.current.blocks, speakerMappings: [], sourceVoiceId: other.id, providerId: null, modelId: "", selectedUserTuningPresetId: null, naturalHandoffs: false, speech: { active: null, successful: null, resultId: null } } }
    expect(parseDialogueDraft(JSON.stringify(envelope))?.draft.blocks[0].startTimeMs).toBe(2800)
    envelope.draft.blocks[0].endTimeMs = 2
    expect(() => parseDialogueDraft(JSON.stringify(envelope))).toThrow("Invalid dialogue draft")
  })

  it("requires character mappings and leaves the prior draft intact on a failed import", () => {
    const { result } = renderHook(() => useDialogueScript({ defaultVoice: voice, voices: [voice, other] }))
    act(() => { result.current.importFromText(source.replace("Hello.", "Mia: Hello.").replace("Welcome.", "Mason: Welcome."), "cast.srt") })
    expect(result.current.segmentBuild.missingSpeakerLabels).toEqual(["Mason", "Mia"])
    act(() => { result.current.updateSpeakerMapping("Mia", voice); result.current.updateSpeakerMapping("Mason", other) })
    expect(result.current.segmentBuild.segments.map(s => s.voiceId)).toEqual([voice.id, other.id])
    const previous = result.current.blocks
    expect(() => act(() => { result.current.importFromText("", "empty.srt") })).toThrow("empty")
    expect(result.current.blocks).toBe(previous)
    act(() => { result.current.updateBlockText("subtitle-cue-1", " ") })
    expect(result.current.segmentBuild.error).toContain("Every subtitle cue")
  })
})

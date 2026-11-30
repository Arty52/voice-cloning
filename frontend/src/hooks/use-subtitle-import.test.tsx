import { act, renderHook } from "@testing-library/react"
import { useLayoutEffect } from "react"
import { describe, expect, it, vi } from "vitest"
import { useSubtitleImport } from "./use-subtitle-import"

const source = "1\n00:00:02,800 --> 00:00:08,000\nHello."
function file(name = "test.srt", text = source) {
  const result = new File([text], name)
  Object.defineProperty(result, "arrayBuffer", { value: vi.fn(async () => new TextEncoder().encode(text).buffer) })
  return result
}

describe("subtitle file reads", () => {
  it("observes the committed disabled state before passive effects run", () => {
    const onImport = vi.fn(), onError = vi.fn()
    const subtitle = file()
    const { rerender } = renderHook(({ disabled }) => {
      const importer = useSubtitleImport({ disabled, onImport, onError })
      useLayoutEffect(() => {
        if (disabled) void importer.importFile(subtitle)
      }, [disabled, importer])
    }, { initialProps: { disabled: false } })
    rerender({ disabled: true })
    expect(subtitle.arrayBuffer).not.toHaveBeenCalled()
    expect(onError).not.toHaveBeenCalled()
    expect(onImport).not.toHaveBeenCalled()
  })
  it("imports validated UTF-8 text and reports empty or oversized files", async () => {
    const onImport = vi.fn(), onError = vi.fn()
    const { result } = renderHook(() => useSubtitleImport({ disabled: false, onImport, onError }))
    await act(async () => { await result.current.importFile(file()) })
    expect(onImport).toHaveBeenCalledWith(source, "test.srt")
    await act(async () => { await result.current.importFile(file("empty.srt", "")) })
    expect(onError).toHaveBeenLastCalledWith("The subtitle file is empty.")
    const huge = file("huge.srt", "x".repeat(128001))
    await act(async () => { await result.current.importFile(huge) })
    expect(huge.arrayBuffer).not.toHaveBeenCalled()
    expect(onImport).toHaveBeenCalledTimes(1)
    expect(result.current.isReading).toBe(false)
  })
  it("discards an older read when a newer file finishes first", async () => {
    const onImport = vi.fn(), onError = vi.fn()
    let resolve!: (buffer: ArrayBuffer) => void
    const slow = { name: "slow.srt", size: 40, arrayBuffer: () => new Promise<ArrayBuffer>(r => { resolve = r }) } as File
    const { result } = renderHook(() => useSubtitleImport({ disabled: false, onImport, onError }))
    let pending!: Promise<void>
    act(() => { pending = result.current.importFile(slow) })
    await act(async () => { await result.current.importFile(file("new.srt")) })
    await act(async () => { resolve(new TextEncoder().encode(source).buffer); await pending })
    expect(onImport).toHaveBeenCalledTimes(1)
    expect(onImport).toHaveBeenCalledWith(source, "new.srt")
  })
  it("does not replace a workflow that becomes busy during a file read", async () => {
    const onImport = vi.fn(), onError = vi.fn()
    let resolve!: (buffer: ArrayBuffer) => void
    const slow = { name: "slow.srt", size: 40, arrayBuffer: () => new Promise<ArrayBuffer>(r => { resolve = r }) } as File
    const { result, rerender } = renderHook(({ disabled }) => useSubtitleImport({ disabled, onImport, onError }), { initialProps: { disabled: false } })
    let pending!: Promise<void>
    act(() => { pending = result.current.importFile(slow) })
    rerender({ disabled: true })
    await act(async () => { resolve(new TextEncoder().encode(source).buffer); await pending })
    expect(onImport).not.toHaveBeenCalled()
  })
  it("reports invalid UTF-8 without importing", async () => {
    const onImport = vi.fn(), onError = vi.fn()
    const invalid = { name: "invalid.srt", size: 2, arrayBuffer: async () => new Uint8Array([0xff, 0xfe]).buffer } as File
    const { result } = renderHook(() => useSubtitleImport({ disabled: false, onImport, onError }))
    await act(async () => { await result.current.importFile(invalid) })
    expect(onImport).not.toHaveBeenCalled()
    expect(onError).toHaveBeenLastCalledWith(expect.stringContaining("UTF-8"))
  })
})

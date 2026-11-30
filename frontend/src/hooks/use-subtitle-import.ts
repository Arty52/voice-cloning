import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { MAX_SUBTITLE_FILE_BYTES, parseSubtitleScript } from "@/lib/subtitle-script"

/** Owns local file reads and discards stale results when another file or workflow wins. */
export function useSubtitleImport({ disabled, onImport, onError }: {
  disabled: boolean
  onImport: (text: string, filename: string) => void
  onError: (message: string | null) => void
}) {
  const [isReading, setIsReading] = useState(false)
  const version = useRef(0)
  const latest = useRef({ disabled, onImport, onError })
  useLayoutEffect(() => { latest.current = { disabled, onImport, onError } })
  useEffect(() => () => { version.current += 1 }, [])

  async function importFile(file: File) {
    if (latest.current.disabled) return
    const request = ++version.current
    setIsReading(true)
    latest.current.onError(null)
    try {
      if (!/\.(srt|vtt)$/i.test(file.name)) throw new Error("Choose an .srt or .vtt subtitle file.")
      if (file.size > MAX_SUBTITLE_FILE_BYTES) throw new Error("Subtitle files must be 128 KB or smaller.")
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
      parseSubtitleScript(text, file.name) // Validate completely before replacing a draft.
      if (request === version.current && !latest.current.disabled) latest.current.onImport(text, file.name)
    } catch (caught) {
      if (request === version.current && !latest.current.disabled) {
        latest.current.onError(caught instanceof TypeError ? "Save the subtitle file as UTF-8 text and try again." : caught instanceof Error ? caught.message : "Unable to read the subtitle file.")
      }
    } finally {
      if (request === version.current) setIsReading(false)
    }
  }
  return { importFile, isReading }
}

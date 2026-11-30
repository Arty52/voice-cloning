import { ShapedPlayback } from "@/lib/voice-lab-dsp"

/** One decoded source, one audio context; cancellation also disposes late worklets. */
export function createShapedPlaybackSession(url: string, onTime: (position: number, ended: boolean) => void, onError: (error: unknown) => void) {
  const context = new AudioContext({ sampleRate: 24000 })
  const abort = new AbortController()
  let disposed = false
  let playback: ShapedPlayback | null = null
  // Called synchronously from the user's play action, before fetch/decode yields.
  const resumed = context.resume()
  const ready = (async () => {
    try {
      await resumed
      const response = await fetch(url, { signal: abort.signal })
      if (!response.ok) throw new Error("Unable to load the preview.")
      const buffer = await context.decodeAudioData(await response.arrayBuffer())
      if (disposed) throw new Error("Preview was replaced.")
      playback = await ShapedPlayback.create(context, buffer, onTime, undefined, onError)
      if (disposed) {
        playback.dispose()
        throw new Error("Preview was replaced.")
      }
      return playback
    } catch (error) {
      if (context.state !== "closed") void context.close()
      throw error
    }
  })()
  return {
    ready,
    dispose() {
      disposed = true
      abort.abort()
      playback?.dispose()
      if (context.state !== "closed") void context.close()
    },
  }
}

import type { StretchNode } from "signalsmith-stretch"
import { DEFAULT_ACOUSTICS, isAcousticBypass, limiterCurve, validAcoustics, type AcousticSettings } from "@/lib/voice-lab-acoustics"

/** Source playback position stays in input seconds, regardless of pace. */
export class ShapedPlayback {
  private settings = DEFAULT_ACOUSTICS
  private position = 0
  private startedAt = 0
  private playing = false
  private disposed = false
  private monitor: ReturnType<typeof setInterval> | null = null
  private drySource: AudioBufferSourceNode | null = null
  private playbackRate = 1
  private playRequest = 0
  private scheduleRequest = 0

  private constructor(
    private context: AudioContext,
    private buffer: AudioBuffer,
    private stretch: StretchNode,
    private shelf: BiquadFilterNode,
    private attenuation: GainNode,
    private limiter: WaveShaperNode,
    private dryGain: GainNode,
    private wetGain: GainNode,
    private onTime: (position: number, ended: boolean) => void,
    private onError: (error: unknown) => void,
  ) {}

  static async create(context: AudioContext, buffer: AudioBuffer, onTime: (position: number, ended: boolean) => void, destination: AudioNode = context.destination, onError: (error: unknown) => void = () => {}) {
    if (buffer.sampleRate !== context.sampleRate) throw new Error("Decode audio at the playback context sample rate.")
    const { default: createStretch } = await import("signalsmith-stretch")
    // Buffered playback still needs an unconnected input slot: the worklet
    // reads inputList[0] while inactive, including before play and after pause.
    const stretch = await createStretch(context, { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] })
    try {
      await stretch.configure({ preset: "default" })
      // Native rendering uses mono too. Preserve original samples when the source is mono.
      const mono = new Float32Array(buffer.length)
      for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
        const samples = buffer.getChannelData(channel)
        for (let i = 0; i < mono.length; i++) mono[i] += samples[i] / buffer.numberOfChannels
      }
      const source = context.createBuffer(1, mono.length, buffer.sampleRate)
      source.copyToChannel(mono, 0)
      await stretch.addBuffers([mono])
      const shelf = context.createBiquadFilter()
      shelf.type = "highshelf"
      shelf.frequency.value = Math.min(3000, context.sampleRate * .4)
      const attenuation = context.createGain()
      attenuation.gain.value = .25
      const limiter = context.createWaveShaper()
      limiter.curve = limiterCurve()
      const dryGain = context.createGain()
      const wetGain = context.createGain()
      wetGain.gain.value = 0
      stretch.connect(shelf).connect(attenuation).connect(limiter).connect(wetGain).connect(destination)
      dryGain.connect(destination)
      return new ShapedPlayback(context, source, stretch, shelf, attenuation, limiter, dryGain, wetGain, onTime, onError)
    } catch (error) {
      stretch.disconnect()
      stretch.port.close()
      throw error
    }
  }

  get duration() { return this.buffer.duration }
  get currentTime() {
    return Math.min(this.duration, this.position + (this.playing ? (this.context.currentTime - this.startedAt) * this.settings.pace * this.playbackRate : 0))
  }
  get isPlaying() { return this.playing }

  async play() {
    if (this.disposed || this.playing) return
    const request = ++this.playRequest
    await this.context.resume()
    if (this.disposed || request !== this.playRequest) return
    if (this.currentTime >= this.duration) this.position = 0
    this.playing = true
    this.startedAt = this.context.currentTime
    this.schedule()
    this.monitor ??= setInterval(() => {
      if (!this.playing) return
      const position = this.currentTime
      const ended = position >= this.duration
      if (ended) this.pause()
      this.onTime(position, ended)
    }, 40)
  }

  pause() {
    this.playRequest++
    this.scheduleRequest++
    this.position = this.currentTime
    this.playing = false
    this.stopDry()
    if (!this.disposed) this.stopStretch()
  }

  seek(position: number) {
    this.position = Math.max(0, Math.min(this.duration, position))
    this.startedAt = this.context.currentTime
    if (this.playing) this.schedule()
    this.onTime(this.position, false)
  }

  setSettings(settings: AcousticSettings) {
    if (!validAcoustics(settings)) throw new Error("Invalid acoustic settings.")
    this.position = this.currentTime
    this.startedAt = this.context.currentTime
    this.settings = { ...settings }
    if (this.playing) this.schedule()
  }

  setRate(rate: number) {
    this.position = this.currentTime
    this.startedAt = this.context.currentTime
    this.playbackRate = rate
    if (this.playing) this.schedule()
  }

  private stopDry() {
    if (this.drySource) {
      this.drySource.stop()
      this.drySource.disconnect()
      this.drySource = null
    }
  }

  private stopStretch() {
    // Stop can reject after the worklet port closes during replacement/disposal.
    try { void Promise.resolve(this.stretch.stop()).catch(() => {}) } catch { /* already stopped */ }
  }

  private schedule() {
    const request = ++this.scheduleRequest
    this.stopDry()
    const bypass = isAcousticBypass(this.settings) && this.playbackRate === 1
    this.dryGain.gain.setTargetAtTime(bypass ? 1 : 0, this.context.currentTime, .01)
    this.wetGain.gain.setTargetAtTime(bypass ? 0 : 1, this.context.currentTime, .01)
    this.shelf.gain.setTargetAtTime(this.settings.brightnessDb, this.context.currentTime, .01)
    if (bypass) {
      this.stopStretch()
      this.drySource = this.context.createBufferSource()
      this.drySource.buffer = this.buffer
      this.drySource.connect(this.dryGain)
      this.drySource.start(0, this.position)
    } else {
      void Promise.resolve(this.stretch.schedule({ active: true, input: this.position, output: this.context.currentTime,
        rate: this.settings.pace * this.playbackRate, semitones: this.settings.pitchSemitones,
        tonalityHz: 8000, formantSemitones: this.settings.formantSemitones, formantCompensation: true, formantBaseHz: 200 })).catch((error) => {
          if (this.disposed || request !== this.scheduleRequest) return
          this.pause()
          this.onError(error)
        })
    }
  }

  dispose() {
    this.pause()
    this.disposed = true
    if (this.monitor) clearInterval(this.monitor)
    this.stretch.disconnect()
    this.stretch.port.close()
    this.shelf.disconnect()
    this.attenuation.disconnect()
    this.limiter.disconnect()
    this.dryGain.disconnect()
    this.wetGain.disconnect()
  }
}

declare module "signalsmith-stretch" {
  export type StretchSchedule = {
    active?: boolean; input?: number; output?: number; rate?: number; semitones?: number
    tonalityHz?: number; formantSemitones?: number; formantCompensation?: boolean; formantBaseHz?: number
  }
  export type StretchNode = AudioWorkletNode & {
    inputTime: number
    configure(options: { preset: "default" }): Promise<void>
    addBuffers(buffers: Float32Array[]): Promise<number>
    dropBuffers(): Promise<unknown>
    schedule(options: StretchSchedule): Promise<unknown>
    stop(): Promise<unknown>
    latency(): Promise<number>
  }
  export default function createStretch(context: BaseAudioContext, options?: AudioWorkletNodeOptions): Promise<StretchNode>
}

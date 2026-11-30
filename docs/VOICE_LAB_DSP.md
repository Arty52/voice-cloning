# Acoustic Processing

Voice Lab uses [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch), MIT licensed, for independent pitch, formant, and pace adjustments. The native adapter pins commit `88061fd4eda56a2353c5d65c74aa3f4ccf76f9da` (1.3.2) and Signalsmith Linear `7bb1c8f36794d6980080ce817c91f8da8fe56a66` (0.6.6). The browser pins `signalsmith-stretch@1.3.2`; its released module matches the source revision's release artifact byte for byte. The application owns parameter validation, playback lifecycle, and the thin native adapter.

Build once in the optional native environment:

```sh
storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.dsp_setup
storage/voice-lab-evaluation/environments/qwen/bin/python -m voice_lab.dsp_verify
```

The explicit build downloads revision-pinned sources and their MIT license files to ignored worker storage. It requires a C++17 compiler (`CXX` and `CXXFLAGS` may override the toolchain). Compiled binaries are not committed. The worker verifies the source revisions, adapter hash, and binary hash against its build marker before loading. Restart the worker after adding DSP support. Inference does not download or compile anything.

Controls are pitch ±6 semitones, formants ±3 semitones, brightness ±6 dB, and pace 0.75–1.25×. Both paths use the default stretch preset, 8 kHz tonality limit, pitch-compensated formants with a 200 Hz analysis base, a 3 kHz high shelf, and the same soft ceiling above 0.8 amplitude. Formant correction is approximate and may introduce artifacts on some voices. It is not independent cadence or phonation transfer.

Native output uses mono 24 kHz audio, trims DSP latency, and preserves the intended output duration. Browser decoding uses the same sample rate and control values. Live parameter transitions are smoothed; offline output fixes the settings for the entire render, so transition samples are not expected to be bit identical. Zero adjustments bypass acoustic processing; API bypass preserves the original audio bytes. Processing is bounded to 10 minutes per render.

Numerical native checks verify pitch (220 Hz → 157/312.5 Hz at ±6 semitones), duration (3 seconds → 4/2.4 seconds at 0.75/1.25×), formant peak movement (600 Hz → 480/720 Hz at ±3 semitones), brightness (6 dB → 1.99× amplitude at 8 kHz), finite output, clipping protection, and exact sample bypass. Run `dsp_verify` after rebuilding or changing the adapter. The UI's ordinary playback-speed control is an audition convenience and is not saved into a recipe.

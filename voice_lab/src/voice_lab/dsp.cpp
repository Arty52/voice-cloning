// Thin offline adapter for the pinned MIT-licensed Signalsmith Stretch engine.
#include "signalsmith-stretch.h"
#include <cmath>
#include <vector>
#include <algorithm>

static float ceiling(float value) {
    float magnitude = std::abs(value);
    if (magnitude <= .8f) return value;
    return std::copysign(.8f + .18f * std::tanh((magnitude - .8f) / .18f), value);
}

extern "C" int voice_dsp_process(const float *input, int count, int sampleRate,
                                 float pitch, float formant, float brightness, float pace,
                                 float *output, int capacity) {
    if (!input || !output || count <= 0 || sampleRate < 8000 || sampleRate > 192000 ||
        !std::isfinite(pitch) || std::abs(pitch) > 6 || !std::isfinite(formant) || std::abs(formant) > 3 ||
        !std::isfinite(brightness) || std::abs(brightness) > 6 || !std::isfinite(pace) || pace < .75 || pace > 1.25) return -1;
    int length = std::lround(count / double(pace));
    if (capacity < length) return -1;
    for (int i = 0; i < count; ++i) if (!std::isfinite(input[i])) return -1;
    if (pitch == 0 && formant == 0 && brightness == 0 && pace == 1) {
        std::copy(input, input + count, output);
        return count;
    }
    try {
        signalsmith::stretch::SignalsmithStretch<float> stretch;
        stretch.presetDefault(1, sampleRate);
        stretch.setTransposeSemitones(pitch, 8000.f / sampleRate);
        stretch.setFormantSemitones(formant, true);
        stretch.setFormantBase(200.f / sampleRate);
        int inputLatency = stretch.inputLatency(), outputLatency = stretch.outputLatency();
        std::vector<float> padded(count + inputLatency + 1, 0), rendered(length + outputLatency);
        std::copy(input, input + count, padded.begin());
        const float *prefix[] = {padded.data()};
        stretch.seek(prefix, inputLatency, pace);
        const float *remaining[] = {padded.data() + inputLatency};
        float *destination[] = {rendered.data()};
        stretch.process(remaining, count, destination, length);
        float *tail[] = {rendered.data() + length};
        stretch.flush(tail, outputLatency);
        // RBJ high shelf, 3 kHz, slope 1; matches Web Audio's high-shelf filter.
        double a = std::pow(10., brightness / 40.), w = 2 * std::acos(-1.) * std::min(3000., sampleRate * .4) / sampleRate;
        double c = std::cos(w), alpha = std::sin(w) / std::sqrt(2.), beta = 2 * std::sqrt(a) * alpha;
        double a0 = (a + 1) - (a - 1) * c + beta;
        double b0 = a * ((a + 1) + (a - 1) * c + beta) / a0;
        double b1 = -2 * a * ((a - 1) + (a + 1) * c) / a0;
        double b2 = a * ((a + 1) + (a - 1) * c - beta) / a0;
        double a1 = 2 * ((a - 1) - (a + 1) * c) / a0;
        double a2 = ((a + 1) - (a - 1) * c - beta) / a0;
        double x1=0, x2=0, y1=0, y2=0;
        for (int i = 0; i < length; ++i) {
            double x = rendered[i + outputLatency], y = b0*x + b1*x1 + b2*x2 - a1*y1 - a2*y2;
            x2=x1; x1=x; y2=y1; y1=y;
            if (!std::isfinite(y)) return -1;
            output[i] = ceiling(float(y));
        }
        return length;
    } catch (...) { return -1; }
}

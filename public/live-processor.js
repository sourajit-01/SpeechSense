// Aggregate microphone-rate samples to 16 kHz and emit exact 100 ms PCM frames.
class SpeechSenseInput extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.remaining = this.ratio;
    this.sum = 0;
    this.position = 0;
    this.frame = new DataView(new ArrayBuffer(3200));
  }

  process(inputs) {
    const signal = inputs[0]?.[0];
    if (!signal) return true;
    for (const sample of signal) {
      let weight = 1;
      while (weight > 0.000001) {
        const used = Math.min(weight, this.remaining);
        this.sum += sample * used;
        this.remaining -= used;
        weight -= used;
        if (this.remaining < 0.000001) {
          const value = Math.max(-1, Math.min(1, this.sum / this.ratio));
          this.frame.setInt16(this.position++ * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
          if (this.position === 1600) {
            this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
            this.frame = new DataView(new ArrayBuffer(3200));
            this.position = 0;
          }
          this.remaining = this.ratio;
          this.sum = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor("speechsense-input", SpeechSenseInput);

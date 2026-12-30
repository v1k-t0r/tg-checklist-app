// The microphone's audio for TinyASR (worker.js): mono, 16 kHz, in blocks of 0.1 s posted to the
// page. Each output sample is the mean of the input samples in its span, which is all the
// low-pass filtering speech recognition needs here (the input is 48 or 44.1 kHz).
const RATE = 16000, BLOCK = 1600;

class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / RATE;  // input samples per output sample
    this.pos = 0;                   // into the current output sample's span
    this.sum = 0;
    this.n = 0;
    this.out = new Float32Array(BLOCK);
    this.len = 0;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    for (const s of input) {
      this.sum += s;
      this.n++;
      if (++this.pos >= this.step) {
        this.pos -= this.step;
        this.out[this.len++] = this.sum / this.n;
        this.sum = this.n = 0;
        if (this.len === BLOCK) {
          this.port.postMessage(this.out, [this.out.buffer]);
          this.out = new Float32Array(BLOCK);
          this.len = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor('capture', Capture);

// Dictation's plumbing, imported by its dialog (dialog.js) when that first opens: the worker running
// TinyASR (worker.js) and the microphone feeding it (capture.js). The worker is kept for the
// page's life, so its model loads once per visit.

let worker = null;
let listener = () => {};  // the current dictation's handler of the worker's messages

// Whether the model is on the device already, so dictation can start without asking first.
export async function cached(models) {
  try {
    const cache = await caches.open('asr-models');
    return !!(await cache.match(models + 'en-ru-uk.tzf.gz')) && !!(await cache.match(models + 'silero_vad.onnx.gz'));
  } catch {
    return false;
  }
}

// Starts listening in lang ('en', 'ru' or 'uk'); on gets {type: 'progress', got, total},
// {type: 'ready'}, {type: 'phrase', text} (final), {type: 'live', text} (not final yet) and
// {type: 'error', message}. Resolves to stop(), which resolves once the last phrase is out (at
// most 5 s later: the worker may still be loading). Throws if the microphone can't be had.
export async function listen(models, lang, on) {
  if (!worker) {
    worker = new Worker('/asr/worker.js');
    worker.onmessage = e => listener(e.data);
    // It didn't start (or died): say so, and start afresh next time.
    worker.onerror = e => {
      e.preventDefault();
      worker = null;
      listener({ type: 'error', message: e.message || 'the worker failed' });
    };
    worker.postMessage({ type: 'init', models });
  }
  const w = worker;  // this dictation's, even if it fails meanwhile
  let done = null, ended = false;
  const words = ws => ws.map(w => w.text).join(' ');
  listener = m => {
    if (m.type === 'events') {
      for (const e of m.ev) {
        if (e.type === 'commit') on({ type: 'phrase', text: words(e.words) });
        else if (e.type === 'partial' && !ended) on({ type: 'live', text: words([...e.open, ...e.tail]) });
      }
    } else if (m.type === 'stopped') {
      done?.();
    } else if (m.type === 'error') {
      done?.();
      on({ type: 'error', name: 'engine', message: m.message });
    } else {
      on(m);  // progress, ready
    }
  };
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  const ctx = new AudioContext();
  const release = () => { stream.getTracks().forEach(t => t.stop()); ctx.close().catch(() => {}); };
  try {
    await ctx.audioWorklet.addModule('/asr/capture.js');
    const node = new AudioWorkletNode(ctx, 'capture');
    node.port.onmessage = e => w.postMessage({ type: 'audio', pcm: e.data }, [e.data.buffer]);
    ctx.createMediaStreamSource(stream).connect(node);
  } catch (e) {
    release();
    throw e;
  }
  w.postMessage({ type: 'start', lang });
  return () => {
    if (ended) return Promise.resolve();
    ended = true;
    release();
    return new Promise(resolve => {
      done = () => { done = null; resolve(); };
      setTimeout(() => done?.(), 5000);
      w.postMessage({ type: 'stop' });
    });
  };
}

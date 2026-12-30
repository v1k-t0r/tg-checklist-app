// On-device dictation: TinyASR (Telegram's speech recognizer, Apache 2.0, LICENSE-tinyasr),
// its WebAssembly as built upstream at github.com/dkaraush/tinyasr commit
// c2e03f26442ab2e4b9e14c3919a85eede2f86d84 (web/tinyasr.wasm, web/tinyasr-relaxed.wasm), and
// its English/Russian/Ukrainian model with Silero VAD, from the bucket the page names (see
// .github/scripts/upload_asr_models.sh), checked against the hashes below. One thread: the
// page isn't cross-origin isolated in Telegram's in-app browser, so there's no shared memory.
//
// Messages in: {type: 'init', models: URL of the bucket's folder}, {type: 'start', lang},
// {type: 'audio', pcm: Float32Array, 16 kHz mono}, {type: 'stop'}. Out: {type: 'progress',
// got, total} (bytes downloaded), 'ready', {type: 'events', ev: TinyASR's events}, 'stopped',
// {type: 'error', message}. They're handled strictly in turn, so audio sent while the model
// loads waits for it instead of being lost.

const MODELS = {
  asr: ['en-ru-uk.tzf.gz', '5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53'],
  vad: ['silero_vad.onnx.gz', '4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13'],
};
const CACHE = 'asr-models';  // the downloaded files, kept on the device (names hold the version)

let x = null, models = 0, session = 0;
const mem = () => new Uint8Array(x.memory.buffer);
const str = p => { if (!p) return null; const m = mem(); let e = p; while (m[e]) e++; return new TextDecoder().decode(m.slice(p, e)); };
function put(bytes) { const p = x.tinyasr_alloc(bytes.length); mem().set(bytes, p); return [p, bytes.length]; }
const free = ([p, n]) => x.tinyasr_dealloc(p, n);

// fn(err, errLen) with an error buffer; throws its message if fn returns 0.
function checked(fn) {
  const err = x.tinyasr_alloc(512);
  mem()[err] = 0;
  try {
    const p = fn(err, 512);
    if (!p) throw new Error(str(err) || 'TinyASR failed');
    return p;
  } finally {
    x.tinyasr_dealloc(err, 512);
  }
}

async function hex(bytes) {
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(b => b.toString(16).padStart(2, '0')).join('');
}

// A model file's gzipped bytes: from the device's cache, else downloaded (reporting progress).
async function download(url, sha256, progress) {
  const cache = await caches.open(CACHE).catch(() => null);
  const hit = await cache?.match(url);
  if (hit) {
    const bytes = new Uint8Array(await hit.arrayBuffer());
    if (await hex(bytes) === sha256) return bytes;
    await cache.delete(url);  // damaged: download it again
  }
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  const total = +res.headers.get('Content-Length') || 0, parts = [];
  let got = 0;
  for (const reader = res.body.getReader(); ;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    got += value.length;
    progress(got, total);
  }
  const bytes = new Uint8Array(got);
  parts.reduce((at, p) => (bytes.set(p, at), at + p.length), 0);
  if (await hex(bytes) !== sha256) throw new Error(url + ': not the expected file');
  await cache?.put(url, new Response(bytes));
  return bytes;
}

const gunzip = async bytes => new Uint8Array(
  await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());

// The relaxed-SIMD build where the browser has relaxed SIMD (the same results, faster).
async function engine() {
  const get = async name => new Uint8Array(await (await fetch(name)).arrayBuffer());
  const relaxed = await get('tinyasr-relaxed.wasm');
  const bytes = WebAssembly.validate(relaxed) ? relaxed : await get('tinyasr.wasm');
  const imports = { env: { now: () => performance.now() / 1000 } };
  return (await WebAssembly.instantiate(bytes, imports)).instance.exports;
}

async function init(base) {
  if (models) return;
  // Both downloads report together: one total for the page's progress line.
  const sizes = { asr: [0, 0], vad: [0, 0] };
  const report = key => (got, total) => {
    sizes[key] = [got, total];
    postMessage({ type: 'progress', got: sizes.asr[0] + sizes.vad[0], total: sizes.asr[1] + sizes.vad[1] });
  };
  const [ex, asr, vad] = await Promise.all([engine(),
    download(base + MODELS.asr[0], MODELS.asr[1], report('asr')),
    download(base + MODELS.vad[0], MODELS.vad[1], report('vad'))]);
  x = ex;
  const a = put(await gunzip(asr)), v = put(await gunzip(vad));
  try {
    models = checked((err, n) => x.tinyasr_load(a[0], a[1], v[0], v[1], err, n));
  } finally {
    free(a);
    free(v);
  }
}

function events(p) { postMessage({ type: 'events', ev: JSON.parse(str(p) || '[]') }); }

function finish() {
  if (!session) return;
  events(x.tinyasr_session_finish(session));
  x.tinyasr_session_free(session);
  session = 0;
}

async function handle(m) {
  if (m.type === 'init') {
    await init(m.models);
    postMessage({ type: 'ready' });
  } else if (m.type === 'start') {
    finish();
    const lang = put(new TextEncoder().encode(m.lang + '\0'));
    // No clock (0): the session times itself by the audio. Beam 1: greedy, fastest in one thread.
    try {
      session = checked((err, n) => x.tinyasr_session_new(models, lang[0], 0, 1, 0, err, n));
    } finally {
      free(lang);
    }
  } else if (m.type === 'audio') {
    if (!session) return;
    const p = x.tinyasr_alloc(m.pcm.length * 4);
    new Float32Array(x.memory.buffer, p, m.pcm.length).set(m.pcm);
    try {
      events(x.tinyasr_session_push(session, p, m.pcm.length));
    } finally {
      x.tinyasr_dealloc(p, m.pcm.length * 4);
    }
  } else if (m.type === 'stop') {
    finish();
    postMessage({ type: 'stopped' });
  }
}

let turn = Promise.resolve();
onmessage = ev => {
  turn = turn.then(() => handle(ev.data)).catch(e => {
    if (x && session) { x.tinyasr_session_free(session); session = 0; }
    postMessage({ type: 'error', message: String(e?.message || e) });
  });
};

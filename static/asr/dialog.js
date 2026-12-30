// Dictating a section: the dialog, imported by the page when it first opens, so the page doesn't
// carry it. TinyASR (dictate.js) types into its box, which also takes typing; line 1 names the
// section, each line after it is an item. Nothing is saved until Add section.
import { cached, listen } from './dictate.js';

const STRINGS = {
  en: {
    dictateHint: 'The first line names the section; each line after it is an item. Pause between items.',
    dictateText: 'Section and its items',
    speechLang: 'Language you speak',
    speak: '🎤 Speak',
    stopSpeaking: '■ Stop',
    cantDictate: "Dictation isn't available here: use your keyboard's microphone.",
    noMic: 'No access to the microphone.',
    firstDictation: 'Speak downloads a 35 MB speech model once; then it all stays on this device.',
    downloading: (got, total) => `Downloading the speech model: ${got} of ${total} MB`,
    loadingModel: 'Loading the speech model…',
    listening: 'Listening…',
    dictateName: 'Name the section on the first line.',
  },
  ru: {
    dictateHint: 'Первая строка — название раздела, каждая следующая — пункт. Делайте паузу между пунктами.',
    dictateText: 'Раздел и его пункты',
    speechLang: 'Язык речи',
    speak: '🎤 Говорить',
    stopSpeaking: '■ Стоп',
    cantDictate: 'Здесь диктовка недоступна: используйте микрофон клавиатуры.',
    noMic: 'Нет доступа к микрофону.',
    firstDictation: 'Кнопка «Говорить» один раз скачает модель речи на 35 МБ; дальше всё остаётся на этом устройстве.',
    downloading: (got, total) => `Скачивается модель речи: ${got} из ${total} МБ`,
    loadingModel: 'Загружается модель речи…',
    listening: 'Слушаю…',
    dictateName: 'Назовите раздел в первой строке.',
  },
};

// The page's styles (#dictate-…) lay it out.
const HTML = `<form id="dictate-form" role="dialog" aria-modal="true" aria-labelledby="dictate-title">
  <div class="head">
    <h2 id="dictate-title"></h2>
    <div id="dictate-lang" role="radiogroup">
      <button type="button" role="radio" data-lang="en" aria-label="English">EN</button>
      <button type="button" role="radio" data-lang="ru" aria-label="Русский">RU</button>
      <button type="button" role="radio" data-lang="uk" aria-label="Українська">UA</button>
    </div>
  </div>
  <p id="dictate-hint"></p>
  <textarea id="dictate-text" autocomplete="off"></textarea>
  <div class="live">
    <p id="dictate-live" aria-live="polite"></p>
    <button id="dictate-mic" type="button"></button>
  </div>
  <div class="buttons">
    <button id="dictate-cancel" type="button"></button>
    <button id="dictate-add" class="primary"></button>
  </div>
</form>`;

const $ = id => document.getElementById(id);
const canDictate = typeof WebAssembly === 'object' && !!window.AudioWorkletNode && !!navigator.mediaDevices?.getUserMedia;
const ASR_LANGS = ['en', 'ru', 'uk'];
let page = null;     // what open() was given
let T = null;        // the page's words and these
let asrLang = null;  // one language per recording
let stopMic = null;  // while listening: stops, resolving once the last words are in the box

// page: { T (the page's words), lang (the page's), tgLang (Telegram's), models (ASR_MODELS),
// toast(message), add(name, items) }.
export async function open(p) {
  page = p;
  if (!$('dictate-dialog')) build();
  $('dictate-text').value = '';
  $('dictate-mic').hidden = $('dictate-lang').hidden = !canDictate;
  showLang();
  $('dictate-dialog').hidden = false;
  showListening();
  if (canDictate && await cached(page.models).catch(() => false)) startListening();
  else {
    if (canDictate) showLive(T.firstDictation);
    $('dictate-text').focus();
  }
}

function build() {
  T = { ...page.T, ...STRINGS[page.lang] };
  const dialog = document.createElement('div');
  dialog.id = 'dictate-dialog';
  dialog.hidden = true;
  dialog.innerHTML = HTML;
  document.body.append(dialog);
  $('dictate-title').textContent = T.dictateSection;
  $('dictate-hint').textContent = T.dictateHint;
  $('dictate-lang').setAttribute('aria-label', T.speechLang);
  $('dictate-text').setAttribute('aria-label', T.dictateText);
  $('dictate-cancel').textContent = T.cancel;
  $('dictate-add').textContent = T.addSection;
  // The switch's last choice, else Telegram's language, else English.
  try { asrLang = localStorage.getItem('dictateLang'); } catch {}
  if (!ASR_LANGS.includes(asrLang)) asrLang = /^(ru|uk)(-|$)/i.exec(page.tgLang || '')?.[1].toLowerCase() || 'en';
  $('dictate-form').onsubmit = e => { e.preventDefault(); addSection(); };
  $('dictate-mic').onclick = () => stopMic ? stopListening() : startListening();
  for (const b of $('dictate-lang').children) b.onclick = () => setLang(b.dataset.lang);
  $('dictate-cancel').onclick = close;
  dialog.onclick = e => { if (e.target === dialog) close(); };
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !dialog.hidden) close(); });
}

function close() {
  stopListening();
  $('dictate-dialog').hidden = true;
}

function showLang() {
  for (const b of $('dictate-lang').children) b.setAttribute('aria-checked', b.dataset.lang === asrLang);
}

// Ends the recording so far (its words stay) and listens on in the new language.
async function setLang(lang) {
  if (lang === asrLang) return;
  asrLang = lang;
  try { localStorage.setItem('dictateLang', lang); } catch {}
  showLang();
  if (stopMic) {
    await stopListening();
    startListening();
  }
}

const showLive = text => { $('dictate-live').textContent = text; };

// A line per piece of punctuation (not a dot inside a number), each with a capital: TinyASR
// gives one only after a sentence's end.
function addDictated(phrase) {
  const box = $('dictate-text');
  const lines = phrase.split(/[,;.!?…]+(?=\s|$)/).map(l => l.trim()).filter(Boolean)
    .map(l => l[0].toLocaleUpperCase(asrLang) + l.slice(1));
  if (!lines.length) return;
  box.value = (box.value.replace(/\s+$/, '') + '\n' + lines.join('\n')).replace(/^\n/, '') + '\n';
  box.scrollTop = box.scrollHeight;
}

async function startListening() {
  if (stopMic) return;
  stopMic = () => Promise.resolve(); // listening from here on, so a second tap waits
  showListening();
  showLive(T.loadingModel);
  try {
    const stop = await listen(page.models, asrLang, m => {
      if (m.type === 'progress' && m.total) showLive(T.downloading(Math.round(m.got / 1e6), Math.round(m.total / 1e6)));
      else if (m.type === 'ready' && stopMic) showLive(T.listening);
      else if (m.type === 'live' && stopMic) showLive(m.text || T.listening);
      else if (m.type === 'phrase') addDictated(m.text);
      else if (m.type === 'error') { stopListening(); page.toast(T.cantDictate); }
    });
    if (stopMic) stopMic = stop;
    else stop(); // closed meanwhile
  } catch (e) {
    stopMic = null;
    showListening();
    page.toast(e?.name === 'NotAllowedError' ? T.noMic : T.cantDictate);
  }
}

function stopListening() {
  const stop = stopMic;
  stopMic = null;
  showListening();
  return stop ? stop() : Promise.resolve();
}

function showListening() {
  const on = !!stopMic;
  $('dictate-mic').textContent = on ? T.stopSpeaking : T.speak;
  $('dictate-mic').classList.toggle('on', on);
  if (!on) showLive('');
}

async function addSection() {
  await stopListening();
  const lines = $('dictate-text').value.split('\n').map(l => l.trim().replace(/\s+/g, ' ').slice(0, 500)).filter(Boolean);
  if (!lines.length) return page.toast(T.dictateName);
  const [name, ...rest] = lines;
  close();
  page.add(name, rest.slice(0, 199));
}

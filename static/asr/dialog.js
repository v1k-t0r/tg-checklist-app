// Dictating a section: the dialog, imported by the page when it first opens, so the page doesn't
// carry it. The section shows as it will in the list, its name and then its items, each row a
// field: TinyASR (dictate.js) fills them, and they take typing. Nothing is saved until Add section.
import { cached, listen } from './dictate.js';

const STRINGS = {
  en: {
    dictateHint: 'Say the section’s name, then its items. Pause between items.',
    typeHint: 'Name the section, then add its items.',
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
    dictateName: 'Name the section first.',
  },
  ru: {
    dictateHint: 'Назовите раздел, затем его пункты. Делайте паузу между пунктами.',
    typeHint: 'Назовите раздел и добавьте его пункты.',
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
    dictateName: 'Сначала назовите раздел.',
  },
};

// The page's styles (#dictate-…, and its list's for the rows) lay it out.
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
  <ul id="dictate-rows"></ul>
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
let stopMic = null;  // while listening: stops, resolving once the last words are in the rows

// page: { T (the page's words), lang (the page's), tgLang (Telegram's), models (ASR_MODELS),
// toast(message), add(name, items) }.
export async function open(p) {
  page = p;
  if (!$('dictate-dialog')) build();
  $('dictate-rows').replaceChildren(row(true), row());
  $('dictate-hint').textContent = canDictate ? T.dictateHint : T.typeHint;
  $('dictate-mic').hidden = $('dictate-lang').hidden = !canDictate;
  showLang();
  $('dictate-dialog').hidden = false;
  showListening();
  if (canDictate && await cached(page.models).catch(() => false)) startListening();
  else {
    if (canDictate) showLive(T.firstDictation);
    field(name()).focus();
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
  $('dictate-lang').setAttribute('aria-label', T.speechLang);
  $('dictate-rows').setAttribute('aria-label', T.dictateText);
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

// The rows: the section's name, its items, and last an empty item row that takes the next one.
const name = () => $('dictate-rows').firstElementChild;
const field = li => li.querySelector('input');
const clean = text => text.trim().replace(/\s+/g, ' ');

function row(header = false, text = '') {
  const li = document.createElement('li');
  const input = document.createElement('input');
  input.value = text;
  input.maxLength = header ? 100 : 500;
  input.autocomplete = 'off';
  input.enterKeyHint = 'next';
  input.placeholder = header ? T.sectionName : T.addItem;
  input.setAttribute('aria-label', header ? T.sectionName : T.newItem);
  // Typing in the empty last row makes it an item, with a new empty row after it.
  input.oninput = () => { if (!header && !li.nextElementSibling && input.value) li.after(row()); };
  input.onkeydown = e => {
    // Enter goes to the next row; Backspace in an empty item takes it out.
    if (e.key === 'Enter') {
      e.preventDefault();
      if (li.nextElementSibling) field(li.nextElementSibling).focus();
    } else if (e.key === 'Backspace' && !header && !input.value && li.nextElementSibling) {
      e.preventDefault();
      const before = field(li.previousElementSibling);
      li.remove();
      before.focus();
    }
  };
  // Pasted lines become rows, from this one on, the first going into this one.
  input.onpaste = e => {
    const lines = e.clipboardData.getData('text').split(/\r?\n/).map(clean).filter(Boolean);
    if (lines.length < 2) return;
    e.preventDefault();
    input.value = clean(input.value + ' ' + lines.shift());
    let at = li;
    for (const line of lines) {
      const next = row(false, line);
      at.after(next);
      at = next;
    }
    const rows = $('dictate-rows');
    if (field(rows.lastElementChild).value) rows.append(row());
    field(rows.lastElementChild).focus();
  };
  li.append(input);
  if (header) li.className = 'section';
  else {
    const del = document.createElement('button');
    del.type = 'button';
    del.textContent = '×';
    del.setAttribute('aria-label', T.deleteItem(text));
    del.onclick = () => { if (li.nextElementSibling) li.remove(); else input.value = ''; };
    input.addEventListener('input', () => del.setAttribute('aria-label', T.deleteItem(input.value)));
    li.append(del);
  }
  return li;
}

// A row per piece of punctuation (not a dot inside a number), each with a capital: TinyASR
// gives one only after a sentence's end. The first names the section, if it has no name yet.
function addDictated(phrase) {
  const lines = phrase.split(/[,;.!?…]+(?=\s|$)/).map(clean).filter(Boolean)
    .map(l => l[0].toLocaleUpperCase(asrLang) + l.slice(1));
  const rows = $('dictate-rows');
  for (const line of lines) {
    if (!clean(field(name()).value)) field(name()).value = line;
    else rows.lastElementChild.before(row(false, line));
  }
  rows.scrollTop = rows.scrollHeight;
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
  const [text, ...items] = [...$('dictate-rows').children].map(li => clean(field(li).value));
  if (!text) {
    field(name()).focus();
    return page.toast(T.dictateName);
  }
  close();
  page.add(text, items.filter(Boolean).slice(0, 199));
}

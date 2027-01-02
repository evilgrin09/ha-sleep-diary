/*
 * Sleep diary panel for Home Assistant.
 *
 * Plain web component without build step or external dependencies. Every change is pushed by the
 * backend to all open panels. Times are shown and entered in the time zone of Home Assistant.
 */

const DOMAIN = "sleep_diary";
const LOCALE = "de-DE";
const PAGE = 14;
const AGO = [5, 10, 15, 30];
const ALARMS = [30, 45, 60, 90, 120];
const TABS = [
  ["today", "Heute"],
  ["history", "Verlauf"],
  ["stats", "Auswertung"],
];
const RANGES = [
  [7, "7 Tage"],
  [14, "14 Tage"],
  [30, "30 Tage"],
  [90, "90 Tage"],
];
const KIND_CHOICES = [
  ["", "Automatisch"],
  ["night", "Nacht"],
  ["nap", "Tag"],
];

const ERRORS = {
  already_running: () => "Es läuft bereits ein Schlaf.",
  not_running: () => "Der Schlaf wurde schon beendet.",
  not_found: () => "Der Eintrag wurde inzwischen gelöscht.",
  not_loaded: () => "Das Schlaftagebuch ist gerade nicht geladen.",
  in_future: () => "Die Zeit liegt in der Zukunft.",
  end_before_start: () => "Das Aufwachen muss nach dem Einschlafen liegen.",
  too_long: () => "Ein Schlaf kann höchstens 24 Stunden dauern.",
  alarm_in_past: () => "Diese Zeit ist schon vorbei.",
  break_without_end: () => "Bitte das Ende der Wachphase angeben.",
  break_end_before_start: () => "Eine Wachphase endet vor ihrem Beginn.",
  break_outside: () => "Eine Wachphase liegt außerhalb des Schlafs oder überschneidet sich mit einer anderen.",
  overlap: (p) => `Überschneidet sich mit einem vorhandenen Eintrag (${p?.other ?? ""}).`,
};
const errorText = (err) =>
  ERRORS[err?.code]?.(err.translation_placeholders) ?? `Das hat nicht geklappt: ${err?.message || err?.code || err}`;

/* ---------------------------------------------------------------- helpers */

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

/* 75 -> "1:15 Std.", 40 -> "40 Min." */
function dur(minutes) {
  const m = Math.max(0, Math.round(minutes));
  return m < 60 ? `${m} Min.` : `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} Std.`;
}

/* Calendar days without a time are handled in UTC, so no time zone can move them. */
const dayDate = (iso) => new Date(`${iso}T12:00:00Z`);
const fmtDay = (iso, opts) => new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", ...opts }).format(dayDate(iso));
const longDay = (iso) => fmtDay(iso, { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" });
const shortDay = (iso) => fmtDay(iso, { day: "2-digit", month: "2-digit" });
const addDays = (iso, n) => new Date(dayDate(iso).getTime() + n * 86400000).toISOString().slice(0, 10);

const svgIcon = (path) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"></path></svg>`;
const MOON = svgIcon("M20.5 14.6A8.6 8.6 0 0 1 9.4 3.5a8.6 8.6 0 1 0 11.1 11.1Z");
const SUN = svgIcon(
  "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10Zm-1-6h2v3h-2zm0 19h2v3h-2zM1 11h3v2H1zm19 0h3v2h-3zM3.5 4.9l1.4-1.4L7 5.6 5.6 7zM17 18.4l1.4-1.4 2.1 2.1-1.4 1.4zM3.5 19.1 5.6 17 7 18.4l-2.1 2.1zM17 5.6l2.1-2.1 1.4 1.4L18.4 7z"
);

/* ------------------------------------------------------------------ style */

const STYLE = `
:host {
  --night: #2a78d6; --nap: #eb6834;
  --bg: var(--primary-background-color, #fafafa);
  --surface: var(--card-background-color, #fff);
  --text: var(--primary-text-color, #212121);
  --muted: var(--secondary-text-color, #727272);
  --primary: var(--primary-color, #009ac7);
  --on-primary: var(--text-primary-color, #fff);
  --divider: var(--divider-color, rgba(127, 127, 127, 0.3));
  --error: var(--error-color, #db4437);
  display: block; min-height: 100vh; background: var(--bg); color: var(--text);
  font-family: var(--ha-font-family-body, Roboto, "Noto Sans", sans-serif);
  font-size: 16px; line-height: 1.4; -webkit-tap-highlight-color: transparent;
}
:host(.dark) { --night: #3987e5; --nap: #d95926; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button { font: inherit; color: inherit; cursor: pointer; }
button:focus-visible, input:focus-visible, textarea:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.icon { width: 1.25em; height: 1.25em; fill: currentColor; flex: none; }
.header { position: sticky; top: 0; z-index: 5; background: var(--app-header-background-color, var(--primary));
  color: var(--app-header-text-color, #fff); }
.toolbar { display: flex; align-items: center; height: 56px; padding: 0 4px; }
.main-title { font-size: 20px; margin-left: 8px; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tabs { display: flex; }
.tab { flex: 1; background: none; border: 0; border-bottom: 3px solid transparent; opacity: 0.75; font-size: 15px;
  font-weight: 500; padding: 12px 4px; }
.tab.active { opacity: 1; border-bottom-color: currentColor; }
.children { display: flex; gap: 8px; padding: 0 12px 6px; overflow-x: auto; }
.child { display: flex; align-items: center; gap: 6px; flex: none; min-height: 40px; padding: 6px 16px; border-radius: 20px;
  border: 1px solid currentColor; background: none; opacity: 0.8; }
.child.active { opacity: 1; background: color-mix(in srgb, currentColor 18%, transparent); font-weight: 600; }
.content { max-width: 720px; margin: 0 auto; padding: 16px 16px calc(32px + var(--safe-area-inset-bottom, 0px)); }
.card { background: var(--surface); border-radius: var(--ha-card-border-radius, 12px); border: 1px solid var(--divider);
  padding: 16px; margin-bottom: 12px; }
.card h2 { margin: 0; font-size: 16px; font-weight: 500; }
.muted { color: var(--muted); }
.small { font-size: 14px; }
.empty { color: var(--muted); text-align: center; padding: 24px 8px; }
.btn { display: flex; align-items: center; justify-content: center; gap: 10px; width: 100%; min-height: 52px;
  border-radius: 12px; border: 1px solid var(--divider); background: var(--surface); color: var(--text); font-size: 17px;
  font-weight: 500; padding: 10px 16px; }
.btn.primary { background: var(--primary); border-color: var(--primary); color: var(--on-primary); }
.btn.danger { color: var(--error); }
.btn:disabled { opacity: 0.5; cursor: default; }
.btn:active:not(:disabled) { filter: brightness(0.92); }
.row { display: flex; gap: 10px; }
.row > * { flex: 1; min-width: 0; }

.hero { text-align: center; padding: 22px 16px 18px; transition: background-color 0.4s, color 0.4s; }
.hero .time { font-size: clamp(44px, 14vw, 64px); font-weight: 500; line-height: 1.15; font-variant-numeric: tabular-nums; }
.hero .time small { font-size: 0.4em; font-weight: 400; }
.hero .toggle { min-height: 76px; font-size: 21px; margin: 16px 0 14px; border-radius: 38px; }
.hero.asleep { background: #232a5c; border-color: #232a5c; color: #fff; }
.hero.asleep .muted { color: #c9cdee; }
.hero.asleep .toggle { background: #ffd98a; border-color: #ffd98a; color: #2b2410; }
.hero.asleep .chip { background: transparent; border-color: #7d85bd; color: #fff; }
.hero .second { background: transparent; border-color: #7d85bd; color: #fff; margin: -4px 0 14px; }
.hero .alarm { margin: 0 0 16px; }
.hero .warn { margin-top: 14px; background: #ffd98a; color: #2b2410; border-radius: 10px; padding: 10px 12px; font-size: 14px; }
.hero .warn button { background: none; border: 0; padding: 6px; font-weight: 600; text-decoration: underline; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; }
.hero .next { margin: 12px 0 0; padding: 10px 12px; border-radius: 10px; font-size: 15px;
  background: color-mix(in srgb, var(--muted) 12%, transparent); }
.hero .chips { justify-content: center; margin-top: 6px; }
.chip { border: 1px solid var(--divider); background: var(--surface); color: var(--text); border-radius: 20px;
  padding: 8px 14px; font-size: 14px; min-height: 40px; }
.chip.active { background: var(--primary); border-color: var(--primary); color: var(--on-primary); }
.chip:disabled { opacity: 0.5; }

.tiles { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-bottom: 12px; }
@media (min-width: 560px) { .tiles { grid-template-columns: repeat(4, 1fr); } }
.tile { background: var(--surface); border: 1px solid var(--divider); border-radius: 12px; padding: 12px; min-width: 0; }
.tile .label, .tile .sub { font-size: 13px; color: var(--muted); }
.tile .value { font-size: 20px; font-weight: 500; line-height: 1.3; }

.bar { position: relative; height: 26px; border-radius: 6px; overflow: hidden;
  background: color-mix(in srgb, var(--muted) 14%, transparent); }
.bar i { position: absolute; top: 0; bottom: 0; min-width: 2px; border-radius: 3px; }
.night { background: var(--night); }
.nap { background: var(--nap); }
.hours { position: relative; height: 18px; font-size: 12px; color: var(--muted); margin-top: 4px; }
.hours span { position: absolute; transform: translateX(-50%); }
.hours span:first-child { transform: none; }
.hours span:last-child { transform: translateX(-100%); white-space: nowrap; }
.bar .next { opacity: 0.35; }
.timeline .next { display: none; }
.legend { display: flex; gap: 16px; font-size: 13px; color: var(--muted); margin-top: 10px; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; }

.head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 10px; }
.list { list-style: none; margin: 8px 0 0; padding: 0; }
.list li + li { border-top: 1px solid var(--divider); }
.entry { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 60px; padding: 10px 0; background: none;
  border: 0; text-align: left; }
.entry .dot { width: 34px; height: 34px; border-radius: 50%; color: #fff; display: flex; align-items: center;
  justify-content: center; font-size: 15px; flex: none; }
.entry .grow { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.entry .title { font-weight: 500; }
.entry .side { white-space: nowrap; }

.timeline { display: grid; grid-template-columns: auto 1fr; gap: 3px 10px; align-items: center; }
.timeline .bar { height: 16px; border-radius: 3px; }
.timeline .day { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.timeline.dense { row-gap: 1px; }
.timeline.dense .bar { height: 6px; border-radius: 2px; }
.timeline.dense .day { font-size: 10px; line-height: 6px; }
.columns { position: relative; display: flex; height: 180px; gap: 2px; margin-left: 34px; border-bottom: 1px solid var(--muted); }
.columns .grid { position: absolute; left: 0; right: 0; border-top: 1px solid var(--divider); }
.columns .grid span { position: absolute; right: calc(100% + 6px); top: -9px; white-space: nowrap; font-size: 12px; color: var(--muted); }
.columns button { position: relative; flex: 1; min-width: 0; height: 100%; padding: 0; border: 0; background: none; display: flex;
  flex-direction: column; justify-content: flex-end; align-items: center; gap: 2px; }
.columns button.active { background: color-mix(in srgb, var(--muted) 18%, transparent); }
.columns button i { width: 100%; max-width: 28px; }
.columns.dense, .columns.dense + .xaxis { gap: 0; }
.columns.dense button { padding: 0 0.5px; }
.columns button i:first-child { border-radius: 4px 4px 0 0; }
.xaxis { display: flex; gap: 2px; margin-left: 34px; font-size: 11px; color: var(--muted); height: 18px; }
.xaxis span { flex: 1; min-width: 0; display: flex; justify-content: center; white-space: nowrap; }
.picked { min-height: 44px; margin-top: 8px; font-size: 14px; }

.modal { position: fixed; inset: 0; z-index: 20; background: rgba(0, 0, 0, 0.5); display: flex; align-items: flex-end;
  justify-content: center; }
.sheet { background: var(--bg); width: 100%; max-width: 560px; max-height: calc(100% - var(--safe-area-inset-top, 0px)); overflow-y: auto;
  border-radius: 18px 18px 0 0; padding: 20px 16px calc(16px + var(--safe-area-inset-bottom, 0px)); }
@media (min-width: 600px) { .modal { align-items: center; } .sheet { border-radius: 18px; } }
.sheet h2 { margin: 0 0 4px; font-size: 22px; font-weight: 500; }
.field { display: block; margin-top: 14px; }
.field .label { display: block; font-size: 14px; color: var(--muted); margin-bottom: 4px; }
input[type=date], input[type=time], textarea { width: 100%; min-width: 0; min-height: 50px; font: inherit; font-size: 18px;
  color: var(--text); background: var(--surface); border: 1px solid var(--divider); border-radius: 10px; padding: 8px 12px;
  -webkit-appearance: none; appearance: none; color-scheme: light; }
:host(.dark) input { color-scheme: dark; }
textarea { font-size: 16px; resize: vertical; min-height: 64px; }
input:disabled { opacity: 0.4; }
.check { display: flex; align-items: center; gap: 10px; min-height: 48px; margin-top: 6px; }
.check input { width: 22px; height: 22px; accent-color: var(--primary); }
.break { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
.break input { flex: 1; }
.break button { flex: none; width: 48px; height: 48px; border: 0; background: none; font-size: 22px; color: var(--muted); }
.preview { margin-top: 10px; min-height: 22px; font-weight: 500; }
.error { color: var(--error); margin-top: 10px; }
.error:empty { display: none; }
.sheet .row.buttons { margin-top: 18px; }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
`;

/* ------------------------------------------------------------------ panel */

class SleepDiaryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "today";
    this._ov = null;
    this._history = null;
    this._stats = null;
    this._range = 7;
    this._picked = null;
    this._form = null;
    this._locked = false;
    this._children = [];
    try {
      this._child = localStorage.getItem("sleep-diary-child");
    } catch {
      this._child = null;
    }
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this.classList.toggle("dark", Boolean(hass.themes?.darkMode));
    if (this._menu) this._menu.hass = hass;
    if (first) {
      this._setup();
      this._subscribe();
    }
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  connectedCallback() {
    // Opened by a message about a certain child
    const child = new URLSearchParams(window.location.search).get("child");
    if (child) this._child = child;
    this._timer = setInterval(() => this._tick(), 5000);
    if (this._hass) this._subscribe();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._unsub?.then((unsub) => unsub()).catch(() => {});
    this._unsub = null;
  }

  _subscribe() {
    if (this._unsub || !this.isConnected) return;
    // Subscribed again by the connection itself after an interruption
    this._unsub = this._hass.connection.subscribeMessage((ov) => this._received(ov), { type: `${DOMAIN}/subscribe` });
    this._unsub.catch((err) => {
      this._unsub = null;
      this._content.innerHTML = `<div class="empty">${esc(errorText(err))}</div>`;
    });
  }

  _received({ children }) {
    this._children = children;
    const ov = children.find((c) => c.id === this._child) ?? children[0];
    const root = this.shadowRoot;
    root.querySelector(".children").hidden = children.length < 2;
    root.querySelector(".children").innerHTML = children
      .map(
        (c) => `<button class="child ${c === ov ? "active" : ""}" data-action="child" data-id="${esc(c.id)}" aria-pressed="${c === ov}">
          ${c.running ? MOON : ""}${esc(c.child)}</button>`
      )
      .join("");
    root.querySelector(".main-title").textContent = children.length === 1 ? `Schlaftagebuch ${ov.child}` : "Schlaftagebuch";
    const before = this._ov;
    this._ov = ov;
    if (!ov) {
      this._content.innerHTML = `<div class="empty">Kein Kind eingerichtet.</div>`;
      return;
    }
    if (before?.id !== ov.id) {
      this._history = this._stats = this._picked = null;
      if (this._tab !== "today") this._render();
    }
    if (this._tab === "today") this._render();
    else if (before?.id !== ov.id || before.revision !== ov.revision || before.today.date !== ov.today.date || ov.running) this._load();
  }

  _on_child({ id }) {
    this._child = id;
    try {
      localStorage.setItem("sleep-diary-child", id);
    } catch {
      /* The choice then only lasts until the page is closed. */
    }
    this._received({ children: this._children });
  }

  /* The current short waking up during a sleep */
  _break() {
    const last = this._ov.running?.breaks.at(-1);
    return last && !last.end ? last : null;
  }

  _setup() {
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <div class="header"><div class="toolbar"><div class="main-title">Schlaftagebuch</div></div><div class="children" hidden></div>
        <div class="tabs" role="tablist">${TABS.map(
          ([id, label]) => `<button class="tab" role="tab" data-action="tab" data-tab="${id}">${label}</button>`
        ).join("")}</div></div>
      <div class="content"><div class="empty">Wird geladen …</div></div><div class="dialog"></div>`;
    this._content = this.shadowRoot.querySelector(".content");
    this._dialog = this.shadowRoot.querySelector(".dialog");
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this.shadowRoot.querySelector(".toolbar").prepend(this._menu);
    this.shadowRoot.addEventListener("click", (ev) => {
      if (ev.target.classList.contains("modal")) return this._closeForm();
      const el = ev.target.closest("[data-action]");
      if (el && !el.disabled) this[`_on_${el.dataset.action}`](el.dataset);
    });
    this._dialog.addEventListener("input", (ev) => this._formInput(ev.target));
    this._dialog.addEventListener("change", (ev) => this._formInput(ev.target));
    this._dialog.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if (this._form?.alarm) this._saveAlarm();
      else if (this._form?.export) this._export();
      else this._save();
    });
    this._dialog.addEventListener("keydown", (ev) => ev.key === "Escape" && this._closeForm());
    this._markTab();
  }

  /* ------------------------------------------------------------- times */

  /* Date and time of an instant in the time zone of Home Assistant: {date: "2026-12-30", time: "13:05"} */
  _local(instant) {
    this._parts ??= new Intl.DateTimeFormat("en-CA", {
      timeZone: this._hass.config.time_zone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
    const p = Object.fromEntries(this._parts.formatToParts(new Date(instant)).map((x) => [x.type, x.value]));
    return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
  }

  _span(entry) {
    const start = this._local(entry.start);
    if (!entry.end) return `seit ${start.time}`;
    const end = this._local(entry.end);
    return `${start.time} – ${end.time}`;
  }

  _tick() {
    const el = this.shadowRoot.querySelector(".hero .time");
    if (el && this._ov?.since) el.innerHTML = this._sinceText();
  }

  _sinceText() {
    const minutes = Math.max(0, Math.floor((Date.now() - new Date(this._break()?.start ?? this._ov.since)) / 60000));
    const [value, unit] = dur(minutes).split(" ");
    return minutes >= 2880 ? `${Math.floor(minutes / 1440)} <small>Tage</small>` : `${value} <small>${unit}</small>`;
  }

  /* ------------------------------------------------------------ render */

  _markTab() {
    for (const el of this.shadowRoot.querySelectorAll(".tab")) {
      el.classList.toggle("active", el.dataset.tab === this._tab);
      el.setAttribute("aria-selected", el.dataset.tab === this._tab);
    }
  }

  _render() {
    if (!this._ov) return;
    this._content.innerHTML = { today: () => this._today(), history: () => this._historyView(), stats: () => this._statsView() }[
      this._tab
    ]();
  }

  /* From 18:00 of the evening before to midnight; the next night is pale. */
  _bar(day) {
    const pct = (m) => ((m / 1800) * 100).toFixed(2);
    return `<div class="bar">${day.segments
      .map((s) => `<i class="${s.kind} ${s.next ? "next" : ""}" style="left:${pct(s.from)}%;width:${pct(s.to - s.from)}%"></i>`)
      .join("")}</div>`;
  }

  _hours() {
    return `<div class="hours">${[18, 0, 6, 12, 18, 24]
      .map((h, i) => `<span style="left:${i * 20}%">${h}${i === 5 ? " Uhr" : ""}</span>`)
      .join("")}</div>`;
  }

  _legend() {
    return `<div class="legend"><span><i class="night"></i>Nachtschlaf</span><span><i class="nap"></i>Tagschlaf</span></div>`;
  }

  _entry(entry) {
    const who = entry.manual
      ? entry.started_by && `nachgetragen von ${entry.started_by}`
      : [entry.started_by, entry.ended_by].filter((n, i, all) => n && all.indexOf(n) === i).join(" / ");
    const awake = entry.breaks.reduce((sum, b) => sum + Math.max(0, new Date(b.end ?? Date.now()) - new Date(b.start)), 0) / 60000;
    const breaks = entry.breaks.length ? `${entry.breaks.length}× kurz wach (${dur(awake)})` : "";
    const details = [entry.is_night ? "Nacht" : "Tag", breaks, who, entry.note].filter(Boolean).map(esc).join(" · ");
    return `<li><button class="entry" data-action="edit" data-id="${esc(entry.id)}">
      <span class="dot ${entry.is_night ? "night" : "nap"}">${entry.is_night ? MOON : SUN}</span>
      <span class="grow"><span class="title">${this._span(entry)}</span><br><span class="small muted">${details}</span></span>
      <span class="side">${dur(entry.minutes)}</span></button></li>`;
  }

  /* When the next sleep and the evening are due; while asleep only a hint about long naps */
  _next() {
    const { next, running, nap_until: until } = this._ov;
    const clock = (instant) => this._local(instant).time;
    if (running) {
      if (!until) return "";
      return `<div class="next"><b>Tagschlaf möglichst bis ${clock(until)} Uhr</b><br>
        <span class="small muted">Bei Kleinkindern höchstens 2 Std. und bis 4 Std. vor der Nacht</span></div>`;
    }
    if (!next) return "";
    if (!next.kind) {
      return `<div class="next small muted">Schlafempfehlungen gibt es ab ${next.needed} vollständigen Tagen (bisher ${next.days}).</div>`;
    }
    const span = (t) => (t.from === t.to ? "" : `${clock(t.from)} – ${clock(t.to)}`);
    const now = Date.now();
    const hint =
      now > new Date(next.to) ? "übliches Zeitfenster vorbei" : now >= new Date(next.from) ? "jetzt im üblichen Zeitfenster" : "";
    const { evening } = next;
    const shift = Math.abs(evening.shift);
    const moved = shift >= 10 ? `${shift} Min. ${evening.shift > 0 ? "später" : "früher"} als sonst` : "";
    const basis = next.basis === "learned" ? `gelernt aus ${next.days} Tagen` : "Richtwert nach Alter";
    const line = (...parts) => `<br><span class="small muted">${parts.filter(Boolean).join(" · ")}</span>`;
    return next.kind === "nap"
      ? `<div class="next"><b>Nächstes Schläfchen gegen ${clock(next.at)} Uhr</b>${line(span(next), hint)}
          <br>Abendschlaf dann gegen ${clock(evening.at)} Uhr${line(moved, basis)}</div>`
      : `<div class="next"><b>Abendschlaf gegen ${clock(next.at)} Uhr</b>${line(span(next), hint)}${line(moved, basis)}</div>`;
  }

  /* Alarm of a nap; the message goes to the phones of the settings. */
  _alarm() {
    const { running, notify } = this._ov;
    if (!running || running.is_night || this._break()) return "";
    const off = this._locked ? "disabled" : "";
    const chip = (label, minutes) => `<button class="chip" data-action="alarm" data-minutes="${minutes}" ${off}>${label}</button>`;
    const other = `<button class="chip" data-action="alarmform" ${off}>Uhrzeit …</button>`;
    let text;
    let chips;
    const asleep = Math.floor((Date.now() - new Date(running.start)) / 60000);
    if (!notify) {
      text = "Wecker: In den Einstellungen der Integration zuerst ein Handy auswählen.";
      chips = "";
    } else if (running.alarm && !running.alarm_done) {
      text = `<b>Wecker um ${this._local(running.alarm).time} Uhr</b>`;
      chips = other + chip("Ausschalten", "");
    } else if (running.alarm) {
      text = `Wecker hat um ${this._local(running.alarm).time} Uhr erinnert`;
      chips = chip("In 15 Min. wieder", asleep + 15) + other;
    } else {
      text = "Nachricht aufs Handy nach";
      chips = ALARMS.filter((m) => m > asleep).map((m) => chip(dur(m).replace(":00", ""), m)).join("") + other;
    }
    return `<div class="alarm"><div class="small ${running.alarm ? "" : "muted"}">${text}</div><div class="chips">${chips}</div></div>`;
  }

  /* Shortly after waking up: one tap if the child fell asleep again or the tap was a mistake */
  _undo() {
    const last = this._ov.entries[0];
    if (this._ov.running || !last || last.end !== this._ov.since || Date.now() - new Date(last.end) > 10 * 60000) return "";
    return `<button class="chip" data-action="resume" data-id="${esc(last.id)}" ${this._locked ? "disabled" : ""}>Schläft doch noch</button>`;
  }

  _today() {
    const { running, today, last_night: night, entries, since } = this._ov;
    const off = this._locked ? "disabled" : "";
    const by = running?.started_by ? ` · gestartet von ${esc(running.started_by)}` : "";
    const pause = this._break();
    const { forgotten } = this._ov;
    const hero = `<div class="card hero ${running ? "asleep" : ""}">
      ${
        since
          ? `<div class="muted">${pause ? "Kurz wach seit" : running ? "Schläft seit" : "Wach seit"} ${this._local(pause?.start ?? since).time} Uhr${pause ? "" : by}</div>
             <div class="time">${this._sinceText()}</div>`
          : `<div class="muted">Noch kein Schlaf eingetragen</div>`
      }${this._next()}
      ${
        pause
          ? `<button class="btn primary toggle" data-action="break" data-awake="" ${off}>${MOON} Schläft wieder</button>
             <button class="btn second" data-action="toggle" ${off}>Ist aufgestanden</button>
             <div class="chips"><button class="chip" data-action="edit" data-id="${esc(running.id)}">Zeiten ändern</button></div>`
          : `<button class="btn primary toggle" data-action="toggle" ${off}>${running ? `${SUN} Aufgewacht` : `${MOON} Schlaf starten`}</button>
             ${running ? `<button class="btn second" data-action="break" data-awake="1" ${off}>Kurz wach</button>${this._alarm()}` : ""}
             <div class="small muted">${running ? "Schon früher aufgewacht?" : "Schon früher eingeschlafen?"}</div>
             <div class="chips">${AGO.filter((m) => !running || m < (Date.now() - new Date(running.start)) / 60000)
               .map((m) => `<button class="chip" data-action="toggle" data-ago="${m}" ${off}>vor ${m} Min.</button>`)
               .join("")}${running ? `<button class="chip" data-action="edit" data-id="${esc(running.id)}">Zeiten ändern</button>` : this._undo()}</div>`
      }
      ${
        forgotten
          ? `<div class="warn">Läuft ungewöhnlich lange. Stopp vergessen?
             <button data-action="edit" data-id="${esc(running.id)}">Aufwachzeit eintragen</button></div>`
          : ""
      }</div>`;
    const wake = night?.wakeups ? `${night.wakeups}× wach, ${dur(night.awake)}` : night ? "durchgeschlafen" : "";
    // The day begins with the night's sleep, usually in the evening before.
    const begin = night && this._local(night.start);
    const from = begin ? `seit ${begin.date < today.date ? "gestern " : ""}${begin.time} Uhr` : "Nacht fehlt noch";
    return `${hero}
      <button class="btn" data-action="add" style="margin-bottom:12px">Schlaf nachtragen</button>
      <div class="tiles">
        <div class="tile"><div class="label">Schlaf heute</div><div class="value">${dur(today.total)}</div><div class="sub">${from}</div></div>
        <div class="tile"><div class="label">Letzte Nacht</div><div class="value">${night ? dur(night.minutes) : "–"}</div><div class="sub">${
          night && !night.end ? "läuft noch" : wake
        }</div></div>
        <div class="tile"><div class="label">Tagschlaf</div><div class="value">${dur(today.nap)}</div><div class="sub">heute</div></div>
        <div class="tile"><div class="label">Schläfchen</div><div class="value">${today.naps}</div><div class="sub">heute</div></div>
      </div>
      <div class="card"><div class="head"><h2>Heute</h2><span class="small muted">${longDay(today.date)}</span></div>
        ${this._bar(today)}${this._hours()}${this._legend()}
        ${entries.length ? `<ul class="list">${entries.map((e) => this._entry(e)).join("")}</ul>` : `<div class="empty">Seit gestern Abend kein Schlaf erfasst.</div>`}
      </div>`;
  }

  _historyView() {
    if (!this._history) return `<div class="empty">Wird geladen …</div>`;
    const { days, tonight, first_day: first } = this._history;
    const add = `<button class="btn" data-action="add" style="margin-bottom:12px">Schlaf nachtragen</button>`;
    if (!first) return `${add}<div class="empty">Noch keine Einträge.</div>`;
    const cards = [...days, ...(tonight ? [tonight] : [])]
      .filter((d) => d.date >= first)
      .reverse()
      .map(
        (d) => `<div class="card"><div class="head"><h2>${longDay(d.date)}${d === tonight ? ' <span class="small muted">ab heute Abend</span>' : ""}</h2><span class="muted">${d.total ? dur(d.total) : "kein Eintrag"}</span></div>
        ${this._bar(d)}${this._hours()}
        ${d.entries.length ? `<ul class="list">${d.entries.map((e) => this._entry(e)).join("")}</ul>` : ""}</div>`
      );
    const more = days[0].date > first ? `<button class="btn" data-action="more">Ältere Tage laden</button>` : "";
    return `${add}${cards.join("")}${more}
      <button class="btn" data-action="exportform" style="margin-top:12px">Als CSV exportieren</button>
      <p class="small muted">Ein Tag beginnt mit dem Nachtschlaf am Vorabend. Die Tagessumme ist also die Nacht davor plus der Tagschlaf. Blass gezeigter Schlaf zählt zum nächsten Tag.</p>`;
  }

  _statsView() {
    if (!this._stats) return `<div class="empty">Wird geladen …</div>`;
    const { averages: avg, first_day: first } = this._stats;
    // A new diary does not start with empty days, but shows at least a week.
    const days = this._stats.days.filter((d, i, all) => (first && d.date >= first) || i >= all.length - 7);
    const tile = (label, value, sub = "pro Tag") =>
      `<div class="tile"><div class="label">${label}</div><div class="value">${value}</div><div class="sub">${sub}</div></div>`;
    const tiles = avg.days
      ? `<div class="tiles">${tile("Schlaf", `Ø ${dur(avg.total)}`)}${tile("Nachtschlaf", `Ø ${dur(avg.night)}`)}${tile("Tagschlaf", `Ø ${dur(avg.nap)}`)}${tile(
          "Schläfchen",
          `Ø ${avg.naps.toLocaleString(LOCALE)}`
        )}</div><p class="small muted">Durchschnitt aus ${avg.days} ${avg.days === 1 ? "vollständigen Tag" : "vollständigen Tagen"} mit erfasster Nacht, ohne heute.</p>`
      : `<div class="card empty">Durchschnittswerte erscheinen, sobald ein vollständiger Tag erfasst ist.</div>`;
    const every = Math.ceil(days.length / 7);
    const labelled = (i) => (days.length - 1 - i) % every === 0;
    const dense = days.length > 31;
    const timeline = `<div class="timeline ${dense ? "dense" : ""}">${days
      .map((d, i) => `<span class="day">${!dense || labelled(i) ? fmtDay(d.date, { weekday: "short", day: "2-digit", month: "2-digit" }) : ""}</span>${this._bar(d)}`)
      .join("")}<span></span>${this._hours()}</div>`;
    const top = Math.max(4, Math.ceil(Math.max(...days.map((d) => d.total)) / 240) * 4);
    const pct = (m) => ((m / 60 / top) * 100).toFixed(2);
    const grid = [];
    for (let h = 4; h <= top; h += 4) grid.push(`<div class="grid" style="bottom:${(h / top) * 100}%"><span>${h} h</span></div>`);
    const picked = days.find((d) => d.date === this._picked);
    return `<div class="chips" style="margin-bottom:16px">${RANGES.map(
      ([n, label]) => `<button class="chip ${n === this._range ? "active" : ""}" data-action="range" data-n="${n}">${label}</button>`
    ).join("")}</div>${tiles}
      <div class="card"><div class="head"><h2>Schlafzeiten</h2></div>${timeline}${this._legend()}</div>
      <div class="card"><div class="head"><h2>Schlaf pro Tag</h2></div>
        <div class="columns ${dense ? "dense" : ""}">${grid.join("")}${days
          .map(
            (d) => `<button data-action="pick" data-date="${d.date}" class="${d === picked ? "active" : ""}" aria-label="${longDay(d.date)}: ${dur(d.total)}">${
              d.nap ? `<i class="nap" style="height:${pct(d.nap)}%"></i>` : ""
            }${d.night ? `<i class="night" style="height:${pct(d.night)}%"></i>` : ""}</button>`
          )
          .join("")}</div>
        <div class="xaxis">${days.map((d, i) => `<span>${labelled(i) ? shortDay(d.date) : ""}</span>`).join("")}</div>
        <div class="picked">${
          picked
            ? `<b>${longDay(picked.date)}: ${dur(picked.total)}</b><br>Nacht ${dur(picked.night)} · Tag ${dur(picked.nap)} · ${picked.naps} Schläfchen`
            : `<span class="muted">Balken antippen für Einzelheiten.</span>`
        }</div>${this._legend()}</div>`;
  }

  /* ----------------------------------------------------------- actions */

  _ws(type, data = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, child: this._form?.child ?? this._ov.id, ...data });
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  async _load() {
    const tab = this._tab;
    // Only the answer to the latest request counts.
    const request = (this._request = {});
    try {
      if (tab === "history") {
        const count = this._history?.days.length || PAGE;
        const parts = [];
        for (let skip = 0; skip < count; skip += 98) parts.unshift(await this._ws("days", { count: Math.min(98, count - skip), skip }));
        if (request !== this._request) return;
        this._history = { ...parts[0], days: parts.flatMap((p) => p.days) };
      } else {
        const stats = await this._ws("days", { count: this._range });
        if (request !== this._request) return;
        this._stats = stats;
      }
      this._render();
    } catch (err) {
      if (request === this._request) this._toast(errorText(err));
    }
  }

  _on_tab({ tab }) {
    this._tab = tab;
    this._history = null;
    this._stats = null;
    this._markTab();
    this._render();
    window.scrollTo(0, 0);
    if (tab !== "today") this._load();
    else this._request = null;
  }

  _on_range({ n }) {
    this._range = Number(n);
    this._picked = null;
    this._load();
  }

  _on_pick({ date }) {
    this._picked = this._picked === date ? null : date;
    this._render();
  }

  async _on_more() {
    const skip = this._history.days.length;
    try {
      const older = await this._ws("days", { count: PAGE, skip });
      // A change by somebody else may have reloaded the list in the meantime.
      if (this._history?.days.length !== skip) return;
      this._history = { ...this._history, days: [...older.days, ...this._history.days] };
      this._render();
    } catch (err) {
      this._toast(errorText(err));
    }
  }

  _on_toggle({ ago }) {
    const stop = Boolean(this._ov.running);
    this._tap(async () => {
      const result = await this._ws(stop ? "stop" : "start", ago ? { minutes_ago: Number(ago) } : {});
      if (result?.saved === false) this._toast("Kürzer als eine Minute, nicht gespeichert.");
    });
  }

  _on_alarm({ minutes }) {
    this._tap(() => this._ws("alarm", { minutes: minutes ? Number(minutes) : null }));
  }

  _on_alarmform() {
    this._form = { child: this._ov.id, alarm: true, start: this._local(this._ov.running.start).time };
    this._dialog.innerHTML = `<div class="modal"><form class="sheet" role="dialog" aria-modal="true" aria-label="Wecker" novalidate>
      <h2>Wecker stellen</h2>
      <label class="field"><span class="label">Nachricht um</span><input type="time" name="alarm"></label>
      <div class="error" role="alert"></div>
      <div class="row buttons"><button type="button" class="btn" data-action="cancel">Abbrechen</button><button class="btn primary save">Stellen</button></div>
    </form></div>`;
  }

  _saveAlarm() {
    const value = this._field("alarm").value.slice(0, 5);
    if (!value) {
      this._dialog.querySelector(".error").textContent = "Bitte eine Uhrzeit angeben.";
      return;
    }
    const clock = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3));
    const minutes = (clock(value) - clock(this._form.start) + 1440) % 1440;
    this._submit(() => this._ws("alarm", { minutes: minutes || 1440 }));
  }

  _on_break({ awake }) {
    this._tap(() => this._ws("break", { awake: Boolean(awake) }));
  }

  async _tap(job) {
    // Locked a moment longer than the request, so a double tap does not start and stop.
    this._locked = true;
    this._render();
    try {
      await job();
    } catch (err) {
      this._toast(errorText(err));
    }
    setTimeout(() => {
      this._locked = false;
      if (this._tab === "today") this._render();
    }, 1200);
  }

  _on_resume({ id }) {
    this._tap(() => this._ws("update", { entry_id: id, end: null }));
  }

  /* -------------------------------------------------------------- form */

  _on_add() {
    this._openForm(null);
  }

  _on_edit({ id }) {
    const all = [...this._ov.entries, this._ov.running, ...(this._history?.days.flatMap((d) => d.entries) || [])];
    const entry = all.find((e) => e?.id === id);
    if (entry) this._openForm(entry);
  }

  _openForm(entry) {
    const now = this._local(Date.now());
    const start = entry ? this._local(entry.start) : { date: now.date, time: "" };
    // The day of waking up follows from the times; that is not possible for more than 24 hours.
    const tooLong = entry?.end && entry.minutes >= 1440;
    const end = entry?.end && !tooLong ? this._local(entry.end).time : "";
    const open = Boolean(entry && !entry.end);
    this._form = { child: this._ov.id, entry, kind: entry?.kind || "", dateTouched: Boolean(entry), original: { ...start, end, open } };
    const mayBeOpen = open || (!this._ov.running && (!entry || entry.end === this._ov.since));
    this._dialog.innerHTML = `<div class="modal"><form class="sheet" role="dialog" aria-modal="true" aria-label="Schlaf" novalidate>
      <h2>${entry ? "Schlaf bearbeiten" : "Schlaf nachtragen"}</h2>
      ${tooLong ? `<div class="small muted">Bisher ${dur(entry.minutes)}. Bitte die Aufwachzeit korrigieren.</div>` : ""}
      <label class="field"><span class="label">Datum (Einschlafen)</span><input type="date" name="date" value="${start.date}" max="${now.date}"></label>
      <div class="row">
        <label class="field"><span class="label">Eingeschlafen</span><input type="time" name="start" value="${start.time}"></label>
        <label class="field"><span class="label">Aufgewacht</span><input type="time" name="end" value="${end}" ${open ? "disabled" : ""}></label>
      </div>
      <label class="check" ${mayBeOpen ? "" : "hidden"}><input type="checkbox" name="open" ${open ? "checked" : ""}> schläft noch</label>
      <div class="preview" aria-live="polite"></div>
      <div class="field"><span class="label">Kurze Wachphasen</span><div class="breaks"></div>
        <button type="button" class="chip" style="margin-top:8px" data-action="addbreak">+ Wachphase</button></div>
      <div class="field"><span class="label">Art</span><div class="chips">${KIND_CHOICES.map(
        ([id, label]) => `<button type="button" class="chip" data-action="kind" data-kind="${id}">${label}</button>`
      ).join("")}</div></div>
      <label class="field"><span class="label">Notiz</span><textarea name="note" maxlength="500" rows="2">${esc(entry?.note)}</textarea></label>
      <div class="error" role="alert"></div>
      <div class="row buttons"><button type="button" class="btn" data-action="cancel">Abbrechen</button><button class="btn primary save">Speichern</button></div>
      ${entry ? `<button type="button" class="btn danger" style="margin-top:10px" data-action="delete">Eintrag löschen</button>` : ""}
    </form></div>`;
    for (const item of entry?.breaks || []) this._addBreak(item);
    this._form.breaksBefore = JSON.stringify(this._breakTexts());
    this._on_kind({ kind: this._form.kind });
    this._preview();
  }

  _on_exportform() {
    this._form = { child: this._ov.id, export: true };
    const last = this._ov.today.date;
    const field = (name, label, value) =>
      `<label class="field"><span class="label">${label}</span><input type="date" name="${name}" value="${value}" max="${last}"></label>`;
    this._dialog.innerHTML = `<div class="modal"><form class="sheet" role="dialog" aria-modal="true" aria-label="Export" novalidate>
      <h2>Als CSV exportieren</h2>
      <div class="small muted">Für Tabellenkalkulation oder Kinderarzt. Ein laufender Schlaf ist nicht enthalten.</div>
      <div class="row">${field("first", "Von", this._history.first_day)}${field("last", "Bis", last)}</div>
      <div class="error" role="alert"></div>
      <div class="row buttons"><button type="button" class="btn" data-action="cancel">Abbrechen</button><button class="btn primary save">Herunterladen</button></div>
    </form></div>`;
  }

  _export() {
    const [first, last] = [this._field("first").value, this._field("last").value];
    if (!first || !last || first > last) {
      this._dialog.querySelector(".error").textContent = "Bitte einen gültigen Zeitraum angeben.";
      return;
    }
    this._submit(async () => {
      // Short-lived link, because a download cannot send the login along
      const { path } = await this._hass.callWS({
        type: "auth/sign_path",
        path: `/api/${DOMAIN}/export?child=${this._form.child}&first=${first}&last=${last}`,
        expires: 60,
      });
      const link = document.createElement("a");
      link.href = this._hass.hassUrl ? this._hass.hassUrl(path) : path;
      link.download = `schlaftagebuch_${first}_${last}.csv`;
      document.body.append(link);
      link.click();
      link.remove();
    });
  }

  _addBreak(item) {
    const row = document.createElement("div");
    row.className = "break";
    const [start, end] = [item?.start, item?.end].map((t) => (t ? this._local(t).time : ""));
    row.innerHTML = `<input type="time" value="${start}" aria-label="Wach von"><span>bis</span>
      <input type="time" value="${end}" aria-label="Wach bis"><button type="button" data-action="delbreak" aria-label="Wachphase entfernen">×</button>`;
    // Unchanged times are sent back exactly.
    row.original = item && { ...item, text: `${start}-${end}` };
    row.querySelector("button").addEventListener("click", () => {
      row.remove();
      this._preview();
    });
    this._dialog.querySelector(".breaks").append(row);
  }

  _on_addbreak() {
    this._addBreak(null);
  }

  /* The row removes itself. */
  _on_delbreak() {}

  _breakRows() {
    return [...this._dialog.querySelectorAll(".break")]
      .map((row) => ({ original: row.original, times: [...row.querySelectorAll("input")].map((i) => i.value.slice(0, 5)) }))
      .filter(({ times }) => times[0] || times[1]);
  }

  _breakTexts() {
    return this._breakRows().map(({ times }) => times.join("-"));
  }

  /* The days follow from the times, like for the sleep itself. */
  _breakValues(v, sameDay) {
    return this._breakRows().map(({ original, times: [start, end] }) => {
      if (original && sameDay && original.text === `${start}-${end}`) return { start: original.start, end: original.end };
      const day = start >= v.start ? v.date : addDays(v.date, 1);
      return { start: `${day}T${start}:00`, end: end ? `${end >= start ? day : addDays(day, 1)}T${end}:00` : null };
    });
  }

  _field(name) {
    return this._dialog.querySelector(`[name=${name}]`);
  }

  _formInput(target) {
    if (!this._form || this._form.export || this._form.alarm) return;
    if (target.name === "open") this._field("end").disabled = target.checked;
    if (target.name === "date") this._form.dateTouched = true;
    if (target.name === "start" && !this._form.dateTouched && target.value) {
      // In the morning "20:00" means yesterday evening.
      const now = this._local(Date.now());
      this._field("date").value = target.value > now.time ? addDays(now.date, -1) : now.date;
    }
    this._dialog.querySelector(".error").textContent = "";
    this._preview();
  }

  _values() {
    const [date, start, end] = ["date", "start", "end"].map((name) => this._field(name).value.slice(0, 10));
    const open = this._field("open").checked;
    const endDate = date && start && end ? (end > start ? date : addDays(date, 1)) : null;
    return { date, start, end, open, endDate };
  }

  _preview() {
    const v = this._values();
    let text = "";
    if (!v.open && v.endDate) {
      const minutes = (Date.parse(`${v.endDate}T${v.end}Z`) - Date.parse(`${v.date}T${v.start}Z`)) / 60000;
      const awake = this._breakRows().reduce((sum, { times: [a, b] }) => {
        if (!a || !b) return sum;
        const [from, to] = [a, b].map((t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3)));
        return sum + ((to - from + 1440) % 1440);
      }, 0);
      text = `Dauer ${dur(minutes)}${awake ? `, davon ${dur(awake)} wach` : ""}${v.endDate === v.date ? "" : `, aufgewacht am ${longDay(v.endDate)}`}`;
    }
    this._dialog.querySelector(".preview").textContent = text;
  }

  _on_kind({ kind }) {
    this._form.kind = kind;
    for (const el of this._dialog.querySelectorAll("[data-kind]")) {
      el.classList.toggle("active", el.dataset.kind === kind);
      el.setAttribute("aria-pressed", el.dataset.kind === kind);
    }
  }

  _on_cancel() {
    this._closeForm();
  }

  _closeForm() {
    this._form = null;
    this._dialog.innerHTML = "";
  }

  async _submit(job) {
    const form = this._form;
    const buttons = this._dialog.querySelectorAll(".btn");
    buttons.forEach((b) => (b.disabled = true));
    try {
      await job();
      if (this._form === form) this._closeForm();
    } catch (err) {
      if (this._form !== form) return;
      buttons.forEach((b) => (b.disabled = false));
      this._dialog.querySelector(".error").textContent = errorText(err);
    }
  }

  _save() {
    const v = this._values();
    const { entry, kind, original: o } = this._form;
    if (!v.date || !v.start || (!v.open && !v.end)) {
      this._dialog.querySelector(".error").textContent = v.open
        ? "Bitte Datum und Einschlafzeit angeben."
        : "Bitte Datum, Einschlaf- und Aufwachzeit angeben.";
      return;
    }
    const data = { kind: kind || null, note: this._field("note").value };
    const moved = !entry || v.date !== o.date || v.start !== o.time;
    // Unchanged times are not sent, so they stay exact also in the hour that repeats in autumn.
    if (moved) data.start = `${v.date}T${v.start}:00`;
    if (moved || v.end !== o.end || v.open !== o.open) data.end = v.open ? null : `${v.endDate}T${v.end}:00`;
    if (this._breakRows().some(({ times }) => !times[0])) {
      this._dialog.querySelector(".error").textContent = "Bitte den Beginn der Wachphase angeben.";
      return;
    }
    if (!entry || JSON.stringify(this._breakTexts()) !== this._form.breaksBefore || v.date !== o.date) {
      data.breaks = this._breakValues(v, v.date === o.date);
    }
    this._submit(() => (entry ? this._ws("update", { entry_id: entry.id, ...data }) : this._ws("add", data)));
  }

  _on_delete() {
    const button = this._dialog.querySelector("[data-action=delete]");
    if (!this._form.confirmed) {
      this._form.confirmed = true;
      button.textContent = "Wirklich löschen? Nochmal tippen";
      return;
    }
    this._submit(() => this._ws("delete", { entry_id: this._form.entry.id }));
  }
}

// After an update, a page that stayed open still has the previous version until it is reloaded.
if (!customElements.get("sleep-diary-panel")) customElements.define("sleep-diary-panel", SleepDiaryPanel);

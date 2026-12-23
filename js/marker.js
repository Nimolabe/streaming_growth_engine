// ============================================================
//  Seite „Marker setzen“ (marker.html): Tastendruck in OBS → Stream-Marker bei Twitch.
//
//  Ablauf:
//   1. Twitch: Implicit Grant Flow mit dem Scope channel:manage:broadcast (Rückkehr auf
//      marker.html#access_token=…). Das Token wird SOFORT aus der Adresse genommen, bei
//      id.twitch.tv/oauth2/validate geprüft und nur in diesem Browser gespeichert
//      (localStorage „sge-marker-twitch“). Prüfung beim Laden und stündlich (Pflicht laut Twitch).
//   2. OBS: obs-websocket v5 (js/obs-client.js) auf ws://localhost:4455. Das in OBS eingebaute
//      Tastenkürzel „Screenshot von Ausgabe erstellen“ löst das Ereignis ScreenshotSaved aus.
//   3. Bei ScreenshotSaved (oder Klick auf „Marker setzen“): POST /helix/streams/markers mit
//      der Beschreibung „SGE“. Kurzsperre 10 s, auch über mehrere offene Tabs (Web Locks).
//
//  Nie loggen: Token, OBS-Passwort. Keine Datenbank – alles bleibt im Browser.
// ============================================================
import { twitchConfig } from "./twitch-config.js";
import * as core from "./marker-core.js";
import { ObsClient } from "./obs-client.js";

const AUTHORIZE_URL = "https://id.twitch.tv/oauth2/authorize";
const VALIDATE_URL = "https://id.twitch.tv/oauth2/validate";
const REVOKE_URL = "https://id.twitch.tv/oauth2/revoke";
const STREAMS_URL = "https://api.twitch.tv/helix/streams";
const MARKERS_URL = "https://api.twitch.tv/helix/streams/markers";
const KEY_TWITCH = "sge-marker-twitch";
const STATE_KEY = "sge-marker-state";
const KEY_OBS = "sge-marker-obs";
const KEY_LOG = "sge-marker-log";
const KEY_LENGTH = "sge-marker-length";
const STATE_MAX_AGE = 15 * 60 * 1000;
const LIVE_EVERY_MS = 60 * 1000;
const RECONNECT_MS = 10 * 1000;
const LOCK_NAME = "sge-marker";

const clientId = String(twitchConfig.clientId || "").trim();
const isConfigured = /^[a-z0-9]{10,64}$/.test(clientId);

// ---------- Rückkehr von Twitch: sofort aus der Adresse nehmen (vor allem anderen) ----------
const redirect = core.parseRedirect(location.hash, location.search);
if (redirect) {
  const clean = new URL(location.href);
  clean.hash = "";
  ["error", "error_description", "state", "scope"].forEach((k) => clean.searchParams.delete(k));
  history.replaceState(null, "", clean.pathname + clean.search);
}

// ---------- Übersetzungen (Seite meldet sie selbst an, statt die globale Map zu ändern) ----------
const EN = {
  "Marker setzen | Streaming Growth Engine": "Set markers | Streaming Growth Engine",
  "📍 Marker": "📍 Markers",
  "Marker": "Markers",
  "per Tastendruck": "with one key press",
  "Verbinde diese Seite einmal mit Twitch und OBS. Danach setzt ein Tastendruck in OBS eine Markierung in deinem Stream – auch mitten im Spiel. Der Clip Hunter findet deine besten Momente so am zuverlässigsten.":
    "Connect this page to Twitch and OBS once. After that, one key press in OBS puts a marker in your stream – even in the middle of a game. This is the most reliable way for the Clip Hunter to find your best moments.",
  "Status": "Status",
  "1. Twitch verbinden": "1. Connect Twitch",
  "Twitch erlaubt Marker nur mit der Berechtigung „channel:manage:broadcast“ (eine Berechtigung nur für Marker gibt es nicht). Diese Seite nutzt sie ausschließlich für Marker und prüft die Verbindung stündlich bei Twitch.":
    "Twitch only allows markers with the “channel:manage:broadcast” permission (there is no permission for markers alone). This page uses it for markers only and checks the connection with Twitch every hour.",
  "2. OBS verbinden": "2. Connect OBS",
  "Einmalig in OBS einrichten (2 Minuten)": "One-time setup in OBS (2 minutes)",
  "OBS Studio ab Version 29 öffnen.": "Open OBS Studio 29 or newer.",
  "Werkzeuge → WebSocket-Servereinstellungen: „WebSocket-Server aktivieren“ einschalten. Port (Standard 4455) und Serverpasswort über „Verbindungsinformationen anzeigen“ ablesen.":
    "Tools → WebSocket Server Settings: turn on “Enable WebSocket server”. Read the port (default 4455) and server password via “Show Connect Info”.",
  "Einstellungen → Hotkeys: bei „Screenshot von Ausgabe erstellen“ deine Taste festlegen, z. B. F10. Übernehmen.":
    "Settings → Hotkeys: set your key for “Screenshot Output”, e.g. F10. Apply.",
  "Port und Passwort unten eintragen und verbinden. Fertig – diese Seite im Browser offen lassen.":
    "Enter port and password below and connect. Done – keep this page open in your browser.",
  "Warum „Screenshot“? OBS-Tastenkürzel funktionieren auch, während das Spiel im Vordergrund ist. Bei diesem Kürzel meldet OBS jedem verbundenen Programm „Screenshot gespeichert“ – darauf reagiert diese Seite. Ein Skript oder Zusatzprogramm brauchst du nicht. Nebenwirkung: OBS legt bei jedem Druck ein Bild in deinem Aufnahme-Ordner ab.":
    "Why “Screenshot”? OBS hotkeys also work while your game is in the foreground. For this hotkey OBS tells every connected program “screenshot saved” – this page reacts to that. You don't need a script or extra program. Side effect: OBS saves an image to your recording folder on every press.",
  "Adresse": "Address",
  "Port": "Port",
  "Serverpasswort": "Server password",
  "Auf diesem Gerät merken und beim Öffnen automatisch verbinden": "Remember on this device and connect automatically when opened",
  "Mit OBS verbinden": "Connect to OBS",
  "Trennen": "Disconnect",
  "Adresse, Port und Passwort bleiben nur in diesem Browser. Die Verbindung läuft direkt von deinem Browser zu OBS auf deinem Rechner.":
    "Address, port and password stay in this browser only. The connection goes directly from your browser to OBS on your computer.",
  "3. Marker setzen": "3. Set markers",
  "Im Stream drückst du einfach dein Tastenkürzel in OBS. Der Knopf hier ist der Rückfall, falls OBS nicht verbunden ist. Nach jedem Marker gilt eine Sperre von 10 Sekunden gegen Doppeldrücke.":
    "On stream you simply press your hotkey in OBS. The button here is the fallback in case OBS is not connected. After each marker there is a 10-second lock against double presses.",
  "Marker setzen": "Set marker",
  "Heute gesetzt": "Set today",
  "Twitch zeigt deine Marker im Video-Produzenten an. Der Clip Hunter liest sie über „Get Stream Markers“ – Marker dieser Seite tragen die Beschreibung „SGE“ mit der Clip-Länge in Sekunden, z. B. „SGE 90“.":
    "Twitch shows your markers in the Video Producer. The Clip Hunter reads them via “Get Stream Markers” – markers from this page have the description “SGE” with the clip length in seconds, e.g. “SGE 90”.",
  "Clip-Länge": "Clip length",
  "Wie viel vor deinem Tastendruck soll in den Clip? Dazu kommen etwa 10 Sekunden danach. Gilt für jeden folgenden Marker – per Tastenkürzel und per Knopf.":
    "How much before your key press should go into the clip? About 10 seconds after it are added. Applies to every following marker – via hotkey and via button.",
  "YouTube Shorts dürfen höchstens 3 Minuten lang sein (YouTube-Hilfe, Stand Dezember 2026). Ein 5-Minuten-Clip passt nur als normales Video oder muss für Shorts gekürzt werden. Die Grenze von TikTok prüfst du am besten direkt in der App.":
    "YouTube Shorts can be at most 3 minutes long (YouTube Help, as of December 2026). A 5-minute clip only fits as a regular video or has to be trimmed for Shorts. Best check TikTok's limit directly in the app.",
  "Alle Wege, Marker zu setzen →": "All ways to set markers →",
  // dynamische Texte
  "Twitch": "Twitch",
  "OBS": "OBS",
  "Live": "Live",
  "verbunden": "connected",
  "nicht verbunden": "not connected",
  "verbinde …": "connecting …",
  "live": "live",
  "nicht live": "not live",
  "unbekannt": "unknown",
  "Bereit: Drück dein Tastenkürzel in OBS.": "Ready: press your hotkey in OBS.",
  "Verbunden. Sobald du live bist, setzt dein Tastenkürzel Marker.": "Connected. As soon as you are live, your hotkey sets markers.",
  "Noch nicht bereit: Verbinde Twitch und OBS.": "Not ready yet: connect Twitch and OBS.",
  "Noch nicht bereit: Verbinde Twitch.": "Not ready yet: connect Twitch.",
  "Noch nicht bereit: Verbinde OBS (oder nutze den Knopf).": "Not ready yet: connect OBS (or use the button).",
  "Verbunden als": "Connected as",
  "Mit Twitch verbinden": "Connect with Twitch",
  "Die Twitch-Anbindung ist auf dieser Website noch nicht eingerichtet.": "The Twitch connection is not set up on this website yet.",
  "Twitch wird geprüft …": "Checking Twitch …",
  "Du hast die Verbindung bei Twitch abgebrochen.": "You cancelled the connection at Twitch.",
  "Die Antwort von Twitch passte nicht zu dieser Anfrage. Bitte verbinde dich noch einmal.": "Twitch's answer did not match this request. Please connect again.",
  "Die Twitch-Verbindung ist abgelaufen oder wurde getrennt. Bitte verbinde Twitch neu.": "The Twitch connection has expired or was removed. Please connect Twitch again.",
  "Twitch hat die Berechtigung für Marker nicht erteilt. Bitte verbinde dich noch einmal und stimme zu.": "Twitch did not grant the permission for markers. Please connect again and agree.",
  "Twitch hat nicht wie erwartet geantwortet. Bitte versuch es gleich noch einmal.": "Twitch did not answer as expected. Please try again in a moment.",
  "Twitch ist gerade nicht erreichbar. Prüfe deine Internetverbindung.": "Twitch can't be reached right now. Check your internet connection.",
  "Bitte eine gültige Adresse angeben, z. B. localhost.": "Please enter a valid address, e.g. localhost.",
  "Bitte einen Port von 1 bis 65535 angeben.": "Please enter a port from 1 to 65535.",
  "Verbinde mit OBS …": "Connecting to OBS …",
  "Mit OBS verbunden.": "Connected to OBS.",
  "OBS ist nicht erreichbar. Läuft OBS, ist der WebSocket-Server eingeschaltet und stimmen Adresse und Port?": "OBS can't be reached. Is OBS running, is the WebSocket server switched on and are address and port correct?",
  "Das OBS-Passwort stimmt nicht.": "The OBS password is wrong.",
  "OBS verlangt ein Passwort. Trag das Serverpasswort aus OBS ein.": "OBS requires a password. Enter the server password from OBS.",
  "Diese OBS-Version wird nicht unterstützt. Bitte OBS aktualisieren.": "This OBS version is not supported. Please update OBS.",
  "Die Verbindung zu OBS wurde getrennt.": "The connection to OBS was closed.",
  "Neuer Versuch in 10 Sekunden …": "Trying again in 10 seconds …",
  "Dein OBS ist zu alt für das Tastenkürzel (obs-websocket ab 5.1.0 nötig, also OBS Studio 29 oder neuer). Der Knopf funktioniert trotzdem.": "Your OBS is too old for the hotkey (obs-websocket 5.1.0 or newer needed, i.e. OBS Studio 29 or newer). The button still works.",
  "Marker gesetzt": "Marker set",
  "Stelle": "at",
  "Wird gesetzt …": "Setting …",
  "Schon gesetzt – der nächste Marker geht in {s} s.": "Already set – the next marker works in {s} s.",
  "Verbinde zuerst Twitch (Schritt 1).": "Connect Twitch first (step 1).",
  "Du bist gerade nicht live. Marker gehen nur während eines Live-Streams.": "You are not live right now. Markers only work during a live stream.",
  "Twitch hat den Marker abgelehnt. Prüfe, ob deine vergangenen Übertragungen (VODs) gespeichert werden. In den ersten Sekunden nach dem Streamstart geht es noch nicht.": "Twitch rejected the marker. Check that your past broadcasts (VODs) are being stored. It doesn't work during the first few seconds of a stream.",
  "Twitch setzt keine Marker bei Wiederholungen und Premieren.": "Twitch doesn't set markers on reruns and premieres.",
  "Twitch erlaubt diesem Konto keine Marker für diesen Kanal.": "Twitch doesn't allow this account to set markers for this channel.",
  "Zu viele Anfragen an Twitch. Bitte kurz warten.": "Too many requests to Twitch. Please wait a moment.",
  "Per Tastenkürzel": "via hotkey",
  "Per Knopf": "via button",
  "Noch keine Marker heute.": "No markers today yet.",
  "Als Datei speichern": "Save as file",
  "Für den Clip Hunter auf deinem Rechner: Mit „make-clips --marks-file“ wird aus jedem Marker ein fertiger Clip. Die Datei enthält nur Stellen, Clip-Längen, Uhrzeiten, Spiel und Kanalnamen – keinen Zugangsschlüssel.":
    "For the Clip Hunter on your computer: “make-clips --marks-file” turns every marker into a finished clip. The file only contains positions, clip lengths, times, game and channel name – no access key.",
  "Datei gespeichert.": "File saved.",
};
const i18n = window.SGE_I18N;
i18n?.add?.(EN);
const t = (text, params) => {
  let out = i18n ? i18n.t(text) : text;
  for (const [k, v] of Object.entries(params || {})) out = out.replace(`{${k}}`, String(v));
  return out;
};

const MESSAGES = {
  denied: "Du hast die Verbindung bei Twitch abgebrochen.",
  state: "Die Antwort von Twitch passte nicht zu dieser Anfrage. Bitte verbinde dich noch einmal.",
  expired: "Die Twitch-Verbindung ist abgelaufen oder wurde getrennt. Bitte verbinde Twitch neu.",
  token: "Die Twitch-Verbindung ist abgelaufen oder wurde getrennt. Bitte verbinde Twitch neu.",
  scope: "Twitch hat die Berechtigung für Marker nicht erteilt. Bitte verbinde dich noch einmal und stimme zu.",
  invalid: "Twitch hat nicht wie erwartet geantwortet. Bitte versuch es gleich noch einmal.",
  twitch: "Twitch hat nicht wie erwartet geantwortet. Bitte versuch es gleich noch einmal.",
  network: "Twitch ist gerade nicht erreichbar. Prüfe deine Internetverbindung.",
  "no-twitch": "Verbinde zuerst Twitch (Schritt 1).",
  offline: "Du bist gerade nicht live. Marker gehen nur während eines Live-Streams.",
  "vod-or-early": "Twitch hat den Marker abgelehnt. Prüfe, ob deine vergangenen Übertragungen (VODs) gespeichert werden. In den ersten Sekunden nach dem Streamstart geht es noch nicht.",
  rerun: "Twitch setzt keine Marker bei Wiederholungen und Premieren.",
  forbidden: "Twitch erlaubt diesem Konto keine Marker für diesen Kanal.",
  rate: "Zu viele Anfragen an Twitch. Bitte kurz warten.",
  cooldown: "Schon gesetzt – der nächste Marker geht in {s} s.",
  sending: "Wird gesetzt …",
  // OBS
  unreachable: "OBS ist nicht erreichbar. Läuft OBS, ist der WebSocket-Server eingeschaltet und stimmen Adresse und Port?",
  auth: "Das OBS-Passwort stimmt nicht.",
  "password-missing": "OBS verlangt ein Passwort. Trag das Serverpasswort aus OBS ein.",
  version: "Diese OBS-Version wird nicht unterstützt. Bitte OBS aktualisieren.",
  closed: "Die Verbindung zu OBS wurde getrennt.",
  connecting: "Verbinde mit OBS …",
  connected: "Mit OBS verbunden.",
  old: "Dein OBS ist zu alt für das Tastenkürzel (obs-websocket ab 5.1.0 nötig, also OBS Studio 29 oder neuer). Der Knopf funktioniert trotzdem.",
};

// ---------- Speicher (alles nur in diesem Browser) ----------
function readJson(storage, key) {
  try { return JSON.parse(storage.getItem(key) || "null"); } catch { return null; }
}
function writeJson(storage, key, value) {
  try { storage.setItem(key, JSON.stringify(value)); } catch { /* Speicher voll oder gesperrt */ }
}
function remove(storage, key) {
  try { storage.removeItem(key); } catch { /* egal */ }
}

function storedTwitch() {
  const v = readJson(localStorage, KEY_TWITCH);
  if (!v || typeof v.token !== "string" || !v.token || !/^[0-9]{1,20}$/.test(String(v.userId))
    || !/^[a-z0-9_]{1,25}$/.test(String(v.login))) return null;
  return { token: v.token, userId: String(v.userId), login: String(v.login) };
}

function storedObs() {
  const v = readJson(localStorage, KEY_OBS);
  if (!v) return null;
  const host = core.cleanHost(v.host);
  const port = core.cleanPort(v.port);
  if (!host || !port) return null;
  return { host, port, password: typeof v.password === "string" ? v.password : "" };
}

function storedLength() {
  try { return core.cleanClipLength(localStorage.getItem(KEY_LENGTH)); } catch { return core.DEFAULT_CLIP_LENGTH; }
}

function readLog() {
  return core.todayLog(readJson(localStorage, KEY_LOG), Date.now());
}

// ---------- Zustand ----------
const state = {
  twitch: storedTwitch(),
  twitchChecking: false,
  twitchError: null,
  live: null,
  obs: "off", // off | connecting | on
  obsMessage: null, // { code, kind, retry }
  obsOld: false,
  lastAt: NaN,
  busy: false,
  feedback: null, // { kind: ok|info|error, code, params, position }
  log: readLog(),
  length: storedLength(), // gewählte Clip-Länge in Sekunden (gilt für jeden folgenden Marker)
  stream: null, // { startedAt, game } des laufenden Streams laut Get Streams
};
let obsClient = null;
let reconnectTimer = null;
let liveTimer = null;
let validateTimer = null;

// ---------- Twitch ----------
function twitchHeaders(extra = {}) {
  return { Authorization: `Bearer ${state.twitch.token}`, "Client-Id": clientId, ...extra };
}
const fetchOptions = { referrerPolicy: "no-referrer", credentials: "omit", cache: "no-store" };

function randomState() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function redirectUri() {
  return new URL("marker.html", location.href).href.split(/[?#]/)[0];
}

function startTwitch() {
  if (!isConfigured) return;
  const value = randomState();
  writeJson(sessionStorage, STATE_KEY, { state: value, at: Date.now() });
  const url = new URL(AUTHORIZE_URL);
  url.searchParams.set("response_type", "token");
  url.searchParams.set("client_id", clientId);
  url.searchParams.set("redirect_uri", redirectUri());
  url.searchParams.set("scope", core.MARKER_SCOPE);
  url.searchParams.set("state", value);
  url.searchParams.set("force_verify", "true");
  location.assign(url.href);
}

function revoke(token) {
  const body = new URLSearchParams({ client_id: clientId, token });
  Promise.resolve()
    .then(() => fetch(REVOKE_URL, { method: "POST", body, ...fetchOptions }))
    .catch(() => {});
}

/** { ok, userId, login } | { ok: false, code: expired|invalid|scope|network } */
async function validate(token) {
  let response;
  try {
    response = await fetch(VALIDATE_URL, { headers: { Authorization: `OAuth ${token}` }, ...fetchOptions });
  } catch {
    return { ok: false, code: "network" };
  }
  if (response.status === 401) return { ok: false, code: "expired" };
  if (!response.ok) return { ok: false, code: "invalid" };
  let body;
  try { body = await response.json(); } catch { return { ok: false, code: "invalid" }; }
  return core.checkValidation(body, clientId);
}

function dropTwitch(code) {
  state.twitch = null;
  state.live = null;
  state.twitchError = code;
  remove(localStorage, KEY_TWITCH);
  clearInterval(liveTimer);
  clearInterval(validateTimer);
}

async function finishRedirect() {
  if (!redirect) return;
  const saved = readJson(sessionStorage, STATE_KEY);
  remove(sessionStorage, STATE_KEY);
  const ok = saved && typeof saved.state === "string" && saved.state.length >= 16
    && saved.state === redirect.state && Date.now() - Number(saved.at) < STATE_MAX_AGE;
  if (!ok) {
    if (redirect.token) revoke(redirect.token);
    state.twitchError = "state";
    return;
  }
  if (redirect.error) { state.twitchError = "denied"; return; }
  const result = await validate(redirect.token);
  if (!result.ok) {
    if (result.code !== "network") revoke(redirect.token);
    state.twitchError = result.code;
    return;
  }
  // Ein vorher gespeichertes anderes Token wird ersetzt und widerrufen.
  const old = storedTwitch();
  if (old && old.token !== redirect.token) revoke(old.token);
  state.twitch = { token: redirect.token, userId: result.userId, login: result.login };
  state.twitchError = null;
  writeJson(localStorage, KEY_TWITCH, { ...state.twitch, checkedAt: Date.now() });
}

async function checkStoredTwitch() {
  if (!state.twitch) return;
  const result = await validate(state.twitch.token);
  if (!state.twitch) return;
  if (result.ok && result.userId === state.twitch.userId) {
    state.twitchError = null;
    writeJson(localStorage, KEY_TWITCH, { ...state.twitch, checkedAt: Date.now() });
  } else if (result.code === "network") {
    state.twitchError = "network"; // Token behalten, später erneut prüfen
  } else {
    dropTwitch(result.ok ? "invalid" : result.code);
  }
}

async function checkLive() {
  if (!state.twitch) return;
  let response;
  try {
    response = await fetch(`${STREAMS_URL}?user_id=${encodeURIComponent(state.twitch.userId)}`,
      { headers: twitchHeaders(), ...fetchOptions });
  } catch {
    state.live = null;
    render();
    return;
  }
  if (response.status === 401) { dropTwitch("expired"); render(); return; }
  if (!response.ok) { state.live = null; render(); return; }
  let body = null;
  try { body = await response.json(); } catch { body = null; }
  const data = body && Array.isArray(body.data) ? body.data : null;
  const live = data ? data.find((s) => s && s.type === "live") : null;
  state.live = data ? Boolean(live) : null;
  if (data) {
    state.stream = live ? { startedAt: core.cleanStreamStart(live.started_at), game: core.cleanGame(live.game_name) } : null;
  }
  render();
}

function startTwitchTimers() {
  clearInterval(liveTimer);
  clearInterval(validateTimer);
  if (!state.twitch) return;
  liveTimer = setInterval(checkLive, LIVE_EVERY_MS);
  validateTimer = setInterval(async () => { await checkStoredTwitch(); render(); }, core.VALIDATE_EVERY_MS);
}

function disconnectTwitch() {
  if (state.twitch) revoke(state.twitch.token);
  dropTwitch(null);
  render();
}

// ---------- Marker ----------
function lastSuccessAt() {
  const log = readLog();
  return log.length ? log[0].at : NaN;
}

function withLock(fn) {
  // Mehrere offene Tabs hören dasselbe OBS-Ereignis: nur einer darf den Marker setzen.
  if (navigator.locks?.request) {
    return navigator.locks.request(LOCK_NAME, { ifAvailable: true }, (lock) => (lock ? fn() : null));
  }
  return fn();
}

function setFeedback(kind, code, params = {}) {
  state.feedback = { kind, code, params };
  render();
}

async function setMarker(source) {
  if (!state.twitch) { setFeedback("error", "no-twitch"); return; }
  if (state.busy) { setFeedback("info", "sending"); return; }
  const started = await withLock(async () => {
    const now = Date.now();
    const last = Math.max(Number.isFinite(state.lastAt) ? state.lastAt : -Infinity, lastSuccessAt() || -Infinity);
    const left = core.cooldownLeft(Number.isFinite(last) ? last : NaN, now);
    if (left > 0) {
      setFeedback("info", "cooldown", { s: Math.ceil(left / 1000) });
      return true;
    }
    state.busy = true;
    state.lastAt = now;
    setFeedback("info", "sending");
    try {
      await sendMarker(source, now, state.length);
    } finally {
      state.busy = false;
      render();
    }
    return true;
  });
  // Lock gerade von einem anderen Tab belegt: der setzt den Marker schon.
  if (started === null) setFeedback("info", "cooldown", { s: Math.ceil(core.COOLDOWN_MS / 1000) });
}

async function sendMarker(source, now, length) {
  let response;
  try {
    response = await fetch(MARKERS_URL, {
      method: "POST",
      headers: twitchHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ user_id: state.twitch.userId, description: core.markerDescription(length) }),
      ...fetchOptions,
    });
  } catch {
    state.lastAt = NaN;
    setFeedback("error", "network");
    return;
  }
  if (!response.ok) {
    state.lastAt = NaN;
    const code = core.markerErrorCode(response.status, state.live);
    if (code === "token") dropTwitch("expired");
    if (response.status === 404) checkLive();
    setFeedback("error", code);
    return;
  }
  let body = null;
  try { body = await response.json(); } catch { body = null; }
  const item = body && Array.isArray(body.data) ? body.data[0] : null;
  const position = item && Number.isInteger(item.position_seconds) && item.position_seconds >= 0
    ? item.position_seconds : null;
  const stream = state.stream ? state.stream.startedAt : null;
  const game = state.stream ? state.stream.game : null;
  const log = core.todayLog([{ at: now, position, source, length, stream, game }, ...readLog()], Date.now());
  writeJson(localStorage, KEY_LOG, log);
  state.log = log;
  state.live = true;
  setFeedback("ok", "set", { position, length });
  flashTitle();
}

const TITLE = "Marker setzen | Streaming Growth Engine";
let titleTimer = null;
function flashTitle() {
  clearTimeout(titleTimer);
  document.title = `✓ ${t("Marker gesetzt")}`;
  titleTimer = setTimeout(() => { titleTimer = null; document.title = t(TITLE); }, 4000);
}

// ---------- OBS ----------
function obsForm() {
  return {
    host: document.getElementById("mk-host"),
    port: document.getElementById("mk-port"),
    password: document.getElementById("mk-password"),
    remember: document.getElementById("mk-remember"),
  };
}

function fieldError(input, errorEl, message) {
  input.setAttribute("aria-invalid", message ? "true" : "false");
  errorEl.hidden = !message;
  errorEl.dataset.msg = message || "";
  errorEl.textContent = message ? t(message) : "";
}

function connectObs(settings, auto = false) {
  clearTimeout(reconnectTimer);
  if (obsClient) obsClient.close();
  state.obs = "connecting";
  state.obsOld = false;
  state.obsMessage = auto && state.obsMessage?.retry ? state.obsMessage : { code: "connecting", kind: "info" };
  render();
  const client = new ObsClient(settings, {
    onReady({ websocketVersion, streaming }) {
      if (client !== obsClient) return;
      state.obs = "on";
      state.obsMessage = { code: "connected", kind: "ok" };
      state.obsOld = /^\d+\.\d+/.test(websocketVersion) && compareVersion(websocketVersion, "5.1.0") < 0;
      if (streaming === true && state.live !== true) setTimeout(checkLive, 0);
      render();
    },
    onScreenshot() {
      if (client === obsClient) setMarker("obs");
    },
    onStream(active) {
      if (client !== obsClient) return;
      // Twitch braucht nach dem Start einen Moment; dann den Live-Status frisch holen.
      setTimeout(checkLive, active ? 20_000 : 5_000);
    },
    onClose(reason) {
      if (client !== obsClient) return;
      obsClient = null;
      state.obs = "off";
      const retry = Boolean(storedObs()) && (reason === "unreachable" || reason === "closed");
      state.obsMessage = { code: reason, kind: "error", retry };
      if (retry) reconnectTimer = setTimeout(() => { const s = storedObs(); if (s) connectObs(s, true); }, RECONNECT_MS);
      render();
    },
  });
  obsClient = client;
  client.connect();
}

function compareVersion(a, b) {
  const pa = a.split(".").map((n) => parseInt(n, 10) || 0);
  const pb = b.split(".").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < 3; i++) if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) - (pb[i] || 0);
  return 0;
}

function disconnectObs() {
  clearTimeout(reconnectTimer);
  if (obsClient) { const c = obsClient; obsClient = null; c.close(); }
  state.obs = "off";
  state.obsMessage = null;
  state.obsOld = false;
  remove(localStorage, KEY_OBS);
  render();
}

function onObsSubmit(event) {
  event.preventDefault();
  const f = obsForm();
  const host = core.cleanHost(f.host.value);
  const port = core.cleanPort(f.port.value);
  fieldError(f.host, document.getElementById("mk-host-error"), host ? null : "Bitte eine gültige Adresse angeben, z. B. localhost.");
  fieldError(f.port, document.getElementById("mk-port-error"), port ? null : "Bitte einen Port von 1 bis 65535 angeben.");
  if (!host || !port) { (host ? f.port : f.host).focus(); return; }
  const settings = { host, port, password: f.password.value };
  if (f.remember.checked) writeJson(localStorage, KEY_OBS, settings);
  else remove(localStorage, KEY_OBS);
  connectObs(settings);
}

// ---------- Anzeige (alle Texte per textContent) ----------
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function pill(label, value, ok) {
  const li = el("li", `mk-pill ${ok === true ? "is-ok" : ok === false ? "is-off" : "is-wait"}`);
  li.append(el("span", "mk-pill-label", `${t(label)}: `), el("strong", null, t(value)));
  return li;
}

function renderStatus() {
  const pills = document.getElementById("mk-pills");
  const ready = document.getElementById("mk-ready");
  if (!pills || !ready) return;
  const obsText = state.obs === "on" ? "verbunden" : state.obs === "connecting" ? "verbinde …" : "nicht verbunden";
  const liveText = state.live === true ? "live" : state.live === false ? "nicht live" : "unbekannt";
  pills.replaceChildren(
    pill("Twitch", state.twitch ? "verbunden" : "nicht verbunden", Boolean(state.twitch)),
    pill("OBS", obsText, state.obs === "on" ? true : state.obs === "connecting" ? null : false),
    pill("Live", liveText, state.live === true ? true : state.live === false ? false : null),
  );
  let text;
  let kind;
  if (state.twitch && state.obs === "on") {
    text = state.live === true ? "Bereit: Drück dein Tastenkürzel in OBS." : "Verbunden. Sobald du live bist, setzt dein Tastenkürzel Marker.";
    kind = state.live === true ? "ok" : "info";
  } else if (!state.twitch && state.obs !== "on") {
    text = "Noch nicht bereit: Verbinde Twitch und OBS."; kind = "off";
  } else if (!state.twitch) {
    text = "Noch nicht bereit: Verbinde Twitch."; kind = "off";
  } else {
    text = "Noch nicht bereit: Verbinde OBS (oder nutze den Knopf)."; kind = "off";
  }
  ready.className = `mk-ready is-${kind}`;
  ready.textContent = t(text);
  ready.dataset.state = state.twitch && state.obs === "on" && state.live === true ? "ready" : "not-ready";
}

function renderTwitch() {
  const body = document.getElementById("mk-twitch-body");
  if (!body) return;
  body.replaceChildren();
  if (!isConfigured) {
    body.appendChild(el("p", "mk-message is-error", t("Die Twitch-Anbindung ist auf dieser Website noch nicht eingerichtet.")));
    return;
  }
  if (state.twitchChecking) {
    body.appendChild(el("p", "mk-message is-info", t("Twitch wird geprüft …")));
    return;
  }
  if (state.twitch) {
    const row = el("p", "mk-connected");
    row.append(document.createTextNode(`${t("Verbunden als")} `), el("strong", "mk-login", state.twitch.login));
    const off = el("button", "btn btn-ghost btn-small", t("Trennen"));
    off.type = "button";
    off.id = "mk-twitch-disconnect";
    off.addEventListener("click", disconnectTwitch);
    body.append(row, off);
  } else {
    const on = el("button", "btn", t("Mit Twitch verbinden"));
    on.type = "button";
    on.id = "mk-twitch-connect";
    on.addEventListener("click", startTwitch);
    body.appendChild(on);
  }
  if (state.twitchError) {
    const msg = el("p", "mk-message is-error", t(MESSAGES[state.twitchError] || MESSAGES.twitch));
    msg.id = "mk-twitch-message";
    msg.setAttribute("role", "alert");
    msg.dataset.code = state.twitchError;
    body.appendChild(msg);
  }
}

function renderObs() {
  const message = document.getElementById("mk-obs-message");
  const off = document.getElementById("mk-obs-disconnect");
  const connect = document.getElementById("mk-obs-connect");
  if (!message) return;
  off.hidden = state.obs === "off" && !storedObs();
  connect.disabled = state.obs === "connecting";
  const parts = [];
  if (state.obsMessage) {
    parts.push(t(MESSAGES[state.obsMessage.code] || MESSAGES.unreachable));
    if (state.obsMessage.retry) parts.push(t("Neuer Versuch in 10 Sekunden …"));
  }
  if (state.obsOld) parts.push(t(MESSAGES.old));
  message.hidden = parts.length === 0;
  message.textContent = parts.join(" ");
  message.className = `mk-message is-${state.obsOld ? "error" : state.obsMessage?.kind || "info"}`;
  message.dataset.code = state.obsOld ? "old" : state.obsMessage?.code || "";
}

function timeText(ms) {
  return new Date(ms).toLocaleTimeString(i18n?.getLanguage?.() === "en" ? "en-GB" : "de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function renderMarker() {
  const button = document.getElementById("mk-set");
  const feedback = document.getElementById("mk-feedback");
  const list = document.getElementById("mk-log");
  if (!button || !feedback || !list) return;
  button.disabled = state.busy;
  const f = state.feedback;
  if (!f) {
    feedback.textContent = "";
    feedback.className = "mk-feedback";
    feedback.dataset.code = "";
  } else {
    let text;
    if (f.code === "set") {
      text = `✓ ${t("Marker gesetzt")}`;
      if (f.params.position !== null) text += ` – ${t("Stelle")} ${core.formatPosition(f.params.position)}`;
      if (f.params.length) text += ` · ${t("Clip-Länge")} ${core.formatClipLength(f.params.length)}`;
    } else {
      text = t(MESSAGES[f.code] || MESSAGES.twitch, f.params);
    }
    feedback.textContent = text;
    feedback.className = `mk-feedback is-${f.kind}`;
    feedback.dataset.code = f.code;
  }
  const exportBox = document.getElementById("mk-export");
  if (exportBox) exportBox.hidden = !state.log.some((entry) => entry.position !== null);
  list.replaceChildren();
  if (!state.log.length) {
    list.appendChild(el("li", "mk-log-empty", t("Noch keine Marker heute.")));
    return;
  }
  state.log.forEach((entry) => {
    const li = el("li", "mk-log-item");
    li.appendChild(el("span", "mk-log-time", timeText(entry.at)));
    if (entry.position !== null) li.appendChild(el("span", "mk-log-pos", `${t("Stelle")} ${core.formatPosition(entry.position)}`));
    if (entry.length) li.appendChild(el("span", "mk-log-length", `${t("Clip-Länge")} ${core.formatClipLength(entry.length)}`));
    li.appendChild(el("span", "mk-log-source", t(entry.source === "obs" ? "Per Tastenkürzel" : "Per Knopf")));
    list.appendChild(li);
  });
}

// ---------- Als Datei speichern (für make-clips --marks-file) ----------
function exportMarkers() {
  const now = Date.now();
  const data = core.exportData(readLog(), state.twitch ? state.twitch.login : null, now);
  const blob = new Blob([JSON.stringify(data, null, 1) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = core.exportFileName(now);
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  const status = document.getElementById("mk-export-status");
  if (status) {
    status.dataset.msg = "Datei gespeichert.";
    status.textContent = t("Datei gespeichert.");
  }
}

function renderLength() {
  document.querySelectorAll('input[name="mk-length"]').forEach((input) => {
    input.checked = Number(input.value) === state.length;
  });
}

function onLengthChange(event) {
  const input = event.target;
  if (!input || input.name !== "mk-length" || !input.checked) return;
  state.length = core.cleanClipLength(input.value);
  try { localStorage.setItem(KEY_LENGTH, String(state.length)); } catch { /* Speicher gesperrt: gilt bis zum Neuladen */ }
}

function renderFieldErrors() {
  document.querySelectorAll(".mk-field-error, #mk-export-status").forEach((node) => {
    if (node.dataset.msg) node.textContent = t(node.dataset.msg);
  });
}

function render() {
  if (!titleTimer) document.title = t(TITLE);
  renderStatus();
  renderTwitch();
  renderObs();
  renderLength();
  renderMarker();
  renderFieldErrors();
}

// ---------- Start ----------
async function init() {
  const f = obsForm();
  const saved = storedObs();
  if (saved) {
    f.host.value = saved.host;
    f.port.value = String(saved.port);
    f.password.value = saved.password;
  }
  document.getElementById("mk-obs-form").addEventListener("submit", onObsSubmit);
  document.getElementById("mk-obs-disconnect").addEventListener("click", disconnectObs);
  document.getElementById("mk-set").addEventListener("click", () => setMarker("button"));
  document.getElementById("mk-length").addEventListener("change", onLengthChange);
  document.getElementById("mk-export-btn").addEventListener("click", exportMarkers);
  document.addEventListener("sge:language", render);
  window.addEventListener("storage", (event) => {
    if (event.key === KEY_LOG) { state.log = readLog(); render(); }
    if (event.key === KEY_LENGTH) { state.length = storedLength(); render(); }
  });
  if (saved) connectObs(saved);

  state.twitchChecking = Boolean(redirect || state.twitch);
  render();
  if (redirect) await finishRedirect();
  else await checkStoredTwitch();
  state.twitchChecking = false;
  render();
  if (state.twitch) {
    startTwitchTimers();
    await checkLive();
  }
}

init().catch(() => {
  state.twitchChecking = false;
  render();
});

// Für Tests: Zustand lesen, ohne Token oder Passwort preiszugeben.
window.SGE_MARKER = {
  status: () => ({ twitch: Boolean(state.twitch), obs: state.obs, live: state.live, busy: state.busy, length: state.length }),
};

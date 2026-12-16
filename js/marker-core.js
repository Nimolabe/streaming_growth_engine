// ============================================================
//  Marker per Tastenkürzel – reine Logik ohne DOM und ohne Netzwerk (für Tests leicht prüfbar).
//
//  Quellen (geprüft am 16.12.2026):
//   - Twitch „Create Stream Marker“: https://dev.twitch.tv/docs/api/reference/#create-stream-marker
//     Scope channel:manage:broadcast oder user:edit:broadcast, nur live, nur mit VODs, keine
//     Wiederholung/Premiere, Beschreibung höchstens 140 Zeichen, 404 auch in den ersten Sekunden.
//   - obs-websocket v5: https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md
//     (Authentifizierung, EventSubscription::Outputs = 1 << 6, ::Ui = 1 << 10, Ereignis
//     ScreenshotSaved ab v5.1.0, Close-Codes 4009/4010).
// ============================================================

/** Scope für Create Stream Marker. Twitch hat keinen Scope nur für Marker (siehe PR). */
export const MARKER_SCOPE = "channel:manage:broadcast";
/** Beschreibung jedes Markers – der Clip Hunter liest sie wie jeden anderen Stream-Marker. */
export const MARKER_DESCRIPTION = "SGE";
/** Kurzsperre gegen Doppeldrücke. */
export const COOLDOWN_MS = 10_000;
/** Twitch verlangt, ein gespeichertes Token beim Start und danach stündlich zu prüfen. */
export const VALIDATE_EVERY_MS = 60 * 60 * 1000;
/** Ereignisse, die die Seite von OBS braucht: Outputs (Stream an/aus) und Ui (Screenshot). */
export const OBS_EVENT_SUBSCRIPTIONS = (1 << 6) | (1 << 10);
export const OBS_DEFAULT_HOST = "localhost";
export const OBS_DEFAULT_PORT = 4455;
export const OBS_CLOSE = { AUTH_FAILED: 4009, UNSUPPORTED_RPC: 4010 };

const HOST_RE = /^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$/i;

/** Adresse für OBS: Hostname oder IPv4-Adresse, sonst null. */
export function cleanHost(value) {
  const host = String(value ?? "").trim().toLowerCase();
  return HOST_RE.test(host) ? host : null;
}

/** Port 1–65535, sonst null. */
export function cleanPort(value) {
  const text = String(value ?? "").trim();
  if (!/^\d{1,5}$/.test(text)) return null;
  const port = Number(text);
  return port >= 1 && port <= 65535 ? port : null;
}

export function obsUrl(host, port) {
  return `ws://${host}:${port}`;
}

function base64(bytes) {
  let text = "";
  new Uint8Array(bytes).forEach((b) => { text += String.fromCharCode(b); });
  return btoa(text);
}

async function sha256Base64(text, subtle) {
  return base64(await subtle.digest("SHA-256", new TextEncoder().encode(text)));
}

/**
 * Antwort auf die Anmelde-Aufgabe von obs-websocket:
 * base64(sha256(base64(sha256(passwort + salt)) + challenge)).
 */
export async function obsAuthentication(password, salt, challenge, subtle = globalThis.crypto.subtle) {
  const secret = await sha256Base64(String(password) + String(salt), subtle);
  return sha256Base64(secret + String(challenge), subtle);
}

/**
 * Fehler beim Setzen eines Markers → Code für eine freundliche Meldung.
 * live: true/false/null (null = unbekannt).
 */
export function markerErrorCode(status, live = null) {
  if (status === 401) return "token";
  if (status === 403) return "forbidden";
  if (status === 429) return "rate";
  if (status === 400) return "rerun";
  if (status === 404) return live === false ? "offline" : "vod-or-early";
  return "twitch";
}

/** Darf jetzt ein Marker gesetzt werden? (Kurzsperre) */
export function cooldownLeft(lastAt, now, ms = COOLDOWN_MS) {
  if (!Number.isFinite(lastAt)) return 0;
  return Math.max(0, lastAt + ms - now);
}

/** Lokales Datum als JJJJ-MM-TT. */
export function localDay(ms) {
  const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Nur gültige Einträge von heute (Ortszeit), neueste zuerst, höchstens 100. */
export function todayLog(entries, now) {
  const day = localDay(now);
  return (Array.isArray(entries) ? entries : [])
    .filter((e) => e && Number.isFinite(e.at) && localDay(e.at) === day
      && (e.position === null || (Number.isInteger(e.position) && e.position >= 0)))
    .map((e) => ({ at: e.at, position: e.position, source: e.source === "obs" ? "obs" : "button" }))
    .sort((a, b) => b.at - a.at)
    .slice(0, 100);
}

/** Sekunden seit Streamstart → „12:05“ bzw. „1:02:03“. */
export function formatPosition(seconds) {
  if (!Number.isInteger(seconds) || seconds < 0) return "";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const mm = h ? String(m).padStart(2, "0") : String(m);
  return `${h ? `${h}:` : ""}${mm}:${String(s).padStart(2, "0")}`;
}

/** Antwort von id.twitch.tv/oauth2/validate prüfen. */
export function checkValidation(body, clientId) {
  if (!body || typeof body !== "object") return { ok: false, code: "invalid" };
  const scopes = Array.isArray(body.scopes) ? body.scopes.map(String) : [];
  const userId = String(body.user_id ?? "");
  const login = String(body.login ?? "").toLowerCase();
  if (String(body.client_id ?? "") !== clientId) return { ok: false, code: "invalid" };
  if (!/^[0-9]{1,20}$/.test(userId) || !/^[a-z0-9_]{1,25}$/.test(login)) return { ok: false, code: "invalid" };
  if (!scopes.includes(MARKER_SCOPE)) return { ok: false, code: "scope" };
  const expiresIn = Number(body.expires_in);
  return { ok: true, userId, login, expiresIn: Number.isFinite(expiresIn) && expiresIn > 0 ? expiresIn : null };
}

/** Rückkehr von Twitch aus Hash (#access_token=…) oder Query (?error=…). */
export function parseRedirect(hash, search) {
  const h = new URLSearchParams(String(hash || "").replace(/^#/, ""));
  const q = new URLSearchParams(String(search || ""));
  if (h.has("access_token")) return { token: h.get("access_token") || "", state: h.get("state") || "" };
  if (q.has("error") && q.has("state")) return { error: q.get("error") || "error", state: q.get("state") || "" };
  return null;
}

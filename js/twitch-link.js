// ============================================================
//  „Mit Twitch verknüpfen“ – Twitch OAuth Implicit Grant Flow, ganz ohne Server
//
//  Ablauf:
//   1. Nutzer stimmt zu → Weiterleitung zu id.twitch.tv/oauth2/authorize
//      (response_type=token, leere Scopes, zufälliger state gegen CSRF, force_verify).
//   2. Twitch leitet zurück auf profil.html#access_token=…&state=…
//      Dieses Modul nimmt Token und state SOFORT aus der Adresse (vor allem anderen).
//   3. state prüfen → einmal Get Users mit dem Token → Token bei Twitch widerrufen.
//   4. Speichern: twitchLinks/<uid> = { twitchId, login, displayName, linkedAt (Serverzeit) }.
//      Das Token wird nie gespeichert.
//
//  Ehrlicher Hinweis: Ohne eigenen Server ist die Verknüpfung NICHT fälschungssicher. Wer die
//  Datenbank-API direkt anspricht, kann eine fremde Twitch-ID unter der eigenen uid speichern.
//  Darum entscheiden Admins beim „Streamer der Woche“ immer selbst.
//
//  Zahlen: twitchStats/<uid>/<ISO-Woche> schreibt nur der GitHub-Workflow
//  (agents/streaming_agents/community). „Verknüpfung lösen“ löscht Link und alle Zahlen.
// ============================================================
import { getDb } from "./social.js";
import { twitchConfig } from "./twitch-config.js";

const AUTHORIZE_URL = "https://id.twitch.tv/oauth2/authorize";
const REVOKE_URL = "https://id.twitch.tv/oauth2/revoke";
const USERS_URL = "https://api.twitch.tv/helix/users";
const STATE_KEY = "sge-twitch-state";
const STATE_MAX_AGE = 15 * 60 * 1000;
export const LOGIN_RE = /^[a-z0-9_]{1,25}$/;
const ID_RE = /^[0-9]{1,20}$/;

export const clientId = String(twitchConfig.clientId || "").trim();
export const isConfigured = /^[a-z0-9]{10,64}$/.test(clientId);

// ---------- Rückkehr von Twitch: sofort aus der Adresse nehmen ----------
function readRedirect() {
  const hash = new URLSearchParams(location.hash.replace(/^#/, ""));
  const query = new URLSearchParams(location.search);
  let result = null;
  if (hash.has("access_token")) {
    result = { token: hash.get("access_token"), state: hash.get("state") || "" };
  } else if (query.has("error") && query.has("state")) {
    result = { error: query.get("error") || "error", state: query.get("state") || "" };
  }
  if (!result) return null;
  // Token, Fehler und state aus Adresse und Verlauf entfernen
  const clean = new URL(location.href);
  clean.hash = "";
  ["error", "error_description", "state", "scope"].forEach((k) => clean.searchParams.delete(k));
  history.replaceState(null, "", clean.pathname + clean.search);
  return result;
}
let pending = readRedirect();

/** Ob gerade eine Antwort von Twitch auf Verarbeitung wartet. */
export function hasPendingRedirect() { return pending !== null; }

function randomState() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function redirectUri() {
  return new URL("profil.html", location.href).href.split(/[?#]/)[0];
}

export function authorizeUrl(state) {
  const url = new URL(AUTHORIZE_URL);
  url.searchParams.set("response_type", "token");
  url.searchParams.set("client_id", clientId);
  url.searchParams.set("redirect_uri", redirectUri());
  url.searchParams.set("scope", "");
  url.searchParams.set("state", state);
  url.searchParams.set("force_verify", "true");
  return url.href;
}

/** Schritt 1: zur Twitch-Anmeldung (nur nach Zustimmung aufrufen). */
export function startLink(uid) {
  if (!isConfigured) throw new Error("not-configured");
  const state = randomState();
  sessionStorage.setItem(STATE_KEY, JSON.stringify({ state, uid, at: Date.now() }));
  location.assign(authorizeUrl(state));
}

class LinkError extends Error {
  constructor(code) { super(code); this.code = code; }
}

/**
 * Schritt 2–4 nach der Rückkehr. Ergebnis:
 *   null (nichts zu tun) | { ok: true, link } | { ok: false, code }
 * code: "denied" | "state" | "twitch" | "invalid" | "PERMISSION_DENIED" | "network" | "error"
 */
export async function finishLink(app, user, fetchImpl = fetch) {
  if (!pending || !user) return null;
  const answer = pending;
  pending = null;
  let saved = null;
  try { saved = JSON.parse(sessionStorage.getItem(STATE_KEY) || "null"); } catch { saved = null; }
  sessionStorage.removeItem(STATE_KEY);
  const stateOk = saved && typeof saved.state === "string" && saved.state.length >= 16
    && saved.state === answer.state && saved.uid === user.uid
    && Date.now() - Number(saved.at) < STATE_MAX_AGE;
  if (!stateOk) {
    if (answer.token) revoke(answer.token, fetchImpl);
    return { ok: false, code: "state" };
  }
  if (answer.error) return { ok: false, code: "denied" };
  try {
    const link = await twitchUser(answer.token, fetchImpl);
    const { db, database } = await getDb(app);
    await db.set(db.ref(database, `twitchLinks/${user.uid}`), { ...link, linkedAt: db.serverTimestamp() });
    return { ok: true, link };
  } catch (err) {
    return { ok: false, code: errorCode(err) };
  } finally {
    revoke(answer.token, fetchImpl);
  }
}

async function twitchUser(token, fetchImpl) {
  let response;
  try {
    response = await fetchImpl(USERS_URL, {
      headers: { Authorization: `Bearer ${token}`, "Client-Id": clientId },
      referrerPolicy: "no-referrer",
      credentials: "omit",
    });
  } catch {
    throw new LinkError("network");
  }
  if (!response.ok) throw new LinkError("twitch");
  let body;
  try { body = await response.json(); } catch { throw new LinkError("twitch"); }
  const u = body && Array.isArray(body.data) ? body.data[0] : null;
  const link = u ? {
    twitchId: String(u.id || ""),
    login: String(u.login || "").toLowerCase(),
    displayName: String(u.display_name || u.login || "").trim().slice(0, 50),
  } : null;
  if (!link || !ID_RE.test(link.twitchId) || !LOGIN_RE.test(link.login) || !link.displayName) {
    throw new LinkError("invalid");
  }
  return link;
}

// Token gleich wieder ungültig machen – es wird nicht mehr gebraucht.
function revoke(token, fetchImpl) {
  const body = new URLSearchParams({ client_id: clientId, token });
  Promise.resolve()
    .then(() => fetchImpl(REVOKE_URL, { method: "POST", body, referrerPolicy: "no-referrer", credentials: "omit" }))
    .catch(() => {});
}

export function errorCode(err) {
  if (err instanceof LinkError) return err.code;
  const code = String(err?.code || err?.message || "").toUpperCase();
  if (code.includes("PERMISSION_DENIED")) return "PERMISSION_DENIED";
  if (code.includes("NETWORK") || code.includes("DISCONNECTED")) return "network";
  return "error";
}

// ---------- Datenbank ----------
export async function loadLink(app, uid) {
  const { db, database } = await getDb(app);
  const snap = await db.get(db.ref(database, `twitchLinks/${uid}`));
  const v = snap.exists() ? snap.val() : null;
  if (!v || !ID_RE.test(String(v.twitchId)) || !LOGIN_RE.test(String(v.login))) return null;
  return { twitchId: String(v.twitchId), login: String(v.login), displayName: String(v.displayName || v.login), linkedAt: Number(v.linkedAt) || 0 };
}

export async function loadStats(app, uid) {
  const { db, database } = await getDb(app);
  const snap = await db.get(db.ref(database, `twitchStats/${uid}`));
  return snap.exists() && snap.val() && typeof snap.val() === "object" ? snap.val() : {};
}

/** Löst die Verknüpfung und löscht alle gesammelten Zahlen dieses Nutzers. */
export async function unlink(app, uid) {
  const { db, database } = await getDb(app);
  await db.update(db.ref(database), { [`twitchStats/${uid}`]: null, [`twitchLinks/${uid}`]: null });
}

// ---------- ISO-Wochen in deutscher Zeit (wie agents/streaming_agents/community/weeks.py) ----------
function berlinDay(date) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Berlin", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(date).map((p) => [p.type, p.value]));
  return Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day));
}
function isoWeekOfUtcDay(ms) {
  const d = new Date(ms);
  const dow = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - dow); // Donnerstag derselben Woche
  const year = d.getUTCFullYear();
  const week = Math.ceil(((d - Date.UTC(year, 0, 1)) / 864e5 + 1) / 7);
  return `${year}-W${String(week).padStart(2, "0")}`;
}
export function weekKey(date = new Date()) { return isoWeekOfUtcDay(berlinDay(date)); }
export function shiftWeek(key, weeks) {
  const m = /^(\d{4})-W(\d{2})$/.exec(key);
  if (!m) return null;
  const jan4 = Date.UTC(Number(m[1]), 0, 4);
  const monday1 = jan4 - (((new Date(jan4).getUTCDay() || 7) - 1) * 864e5);
  return isoWeekOfUtcDay(monday1 + ((Number(m[2]) - 1 + weeks) * 7 + 3) * 864e5);
}
export function weekNumber(key) {
  const m = /^\d{4}-W(\d{2})$/.exec(key || "");
  return m ? Number(m[1]) : null;
}

// ============================================================
//  Streamer der Woche – Vorauswahl berechnen (ohne DOM, ohne Netzwerk)
//  Eingabe: Daten aus profiles, twitchLinks, twitchStats, nominations einer Woche und sotwOptIn.
//  Nur wer im Profil zugestimmt hat (sotwOptIn/<uid>/optIn === true), kommt in die Vorauswahl;
//  alle anderen zählen nur als Zahl „ohne Zustimmung“.
//  Gewichte und Normierung: js/sotw-config.js
// ============================================================
import { SOTW_CONFIG, SOTW_SELECTION } from "./sotw-config.js";

const clamp01 = (x) => Math.min(1, Math.max(0, x));
const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** Normierte Teilwerte 0 … 1 für einen Kandidaten. */
export function parts(summary, nominationCount, maxNominations, maxAvgViewers, config = SOTW_CONFIG) {
  const regularity = clamp01((num(summary.regularity) || 0) / config.regularityDays);
  const g = num(summary.growthPct);
  const growth = g === null ? 0
    : clamp01((Math.min(config.growthMax, Math.max(config.growthMin, g)) - config.growthMin) / (config.growthMax - config.growthMin));
  const nominations = maxNominations > 0 ? clamp01(nominationCount / maxNominations) : 0;
  const avg = num(summary.avgViewers) || 0;
  const viewers = maxAvgViewers > 0 ? clamp01(Math.log1p(avg) / Math.log1p(maxAvgViewers)) : 0;
  return { regularity, growth, nominations, viewers };
}

export function score(p, config = SOTW_CONFIG) {
  const w = config.weights;
  return Math.round((p.regularity * w.regularity + p.growth * w.growth + p.nominations * w.nominations + p.viewers * w.viewers) * 1000) / 10;
}

/**
 * Vorauswahl einer Woche.
 *   data = { profiles, links, stats, nominations, optIns }  (rohe Datenbank-Knoten)
 * Ergebnis: { candidates: [...] sortiert nach Punktzahl, excludedGambling, noStats, unlinkedNominees,
 *             withoutConsent (Anzahl Profile, die ohne Zustimmung infrage kämen) }
 */
export function shortlist(week, data, config = SOTW_CONFIG) {
  const profiles = obj(data.profiles);
  const links = obj(data.links);
  const stats = obj(data.stats);
  const noms = obj(data.nominations);
  const optIns = obj(data.optIns);
  const consented = (uid) => obj(optIns[uid]).optIn === true;
  const withoutConsent = new Set();

  // Vorschläge zählen (eigene Vorschläge zählen nie)
  const byTarget = new Map();
  for (const [from, n] of Object.entries(noms)) {
    if (!n || typeof n !== "object" || typeof n.profilUid !== "string" || n.profilUid === from) continue;
    if (!byTarget.has(n.profilUid)) byTarget.set(n.profilUid, []);
    byTarget.get(n.profilUid).push({ from, grund: typeof n.grund === "string" ? n.grund : "", createdAt: Number(n.createdAt) || 0 });
  }
  byTarget.forEach((list) => list.sort((a, b) => a.createdAt - b.createdAt));

  let excludedGambling = 0;
  const noStats = [];
  const pool = [];
  for (const [uid, link] of Object.entries(links)) {
    const profile = profiles[uid];
    if (!profile || !profile.username || !link || typeof link.login !== "string") continue;
    if (!consented(uid)) { withoutConsent.add(uid); continue; }
    const summary = obj(obj(stats[uid])[week]).summary;
    if (!summary || typeof summary !== "object") { noStats.push(uid); continue; }
    if (summary.gambling === true) { excludedGambling += 1; continue; }
    if (!(Number(summary.daysStreamed) > 0)) { noStats.push(uid); continue; }
    pool.push({ uid, profile, link, summary, nominations: byTarget.get(uid) || [] });
  }

  const maxNominations = Math.max(0, ...pool.map((c) => c.nominations.length));
  const maxAvg = Math.max(0, ...pool.map((c) => num(c.summary.avgViewers) || 0));
  const candidates = pool.map((c) => {
    const p = parts(c.summary, c.nominations.length, maxNominations, maxAvg, config);
    return { ...c, parts: p, score: score(p, config), complete: isComplete(c.profile) };
  }).sort((a, b) => b.score - a.score || b.nominations.length - a.nominations.length || a.profile.username.localeCompare(b.profile.username));

  const nominees = [...byTarget.entries()].filter(([uid]) => !links[uid] && profiles[uid] && profiles[uid].username);
  nominees.filter(([uid]) => !consented(uid)).forEach(([uid]) => withoutConsent.add(uid));
  const unlinkedNominees = nominees.filter(([uid]) => consented(uid))
    .map(([uid, list]) => ({ uid, profile: profiles[uid], nominations: list }));

  return { candidates, excludedGambling, noStats, unlinkedNominees, withoutConsent: withoutConsent.size };
}

/** Vollständiges Profil: Beschreibung, Plattform und Lieblingsspiele ausgefüllt. */
export function isComplete(p) {
  return Boolean(p && String(p.bio || "").trim() && p.platform && String(p.games || "").trim());
}

/** Ein Satz zur Auswahl für die Startseite (Gewichte aus der Konfiguration). */
export function weightPercents(config = SOTW_CONFIG) {
  const w = config.weights;
  const pct = (x) => Math.round(x * 100);
  return { regularity: pct(w.regularity), growth: pct(w.growth), nominations: pct(w.nominations), viewers: pct(w.viewers) };
}

function obj(v) { return v && typeof v === "object" ? v : {}; }

// ---------- Nächste Auswahl (Countdown) ----------

function zoned(date, timeZone) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).formatToParts(date).map((p) => [p.type, p.value]));
  return { year: +parts.year, month: +parts.month, day: +parts.day, hour: +parts.hour, minute: +parts.minute, second: +parts.second };
}

/** Wandelt eine Uhrzeit in `timeZone` in einen echten Zeitpunkt um (auch über Sommer-/Winterzeit). */
function zonedToDate(year, month, day, hour, minute, timeZone) {
  const wanted = Date.UTC(year, month - 1, day, hour, minute);
  let guess = wanted;
  for (let i = 0; i < 3; i += 1) {
    const p = zoned(new Date(guess), timeZone);
    const offset = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - Math.floor(guess / 1000) * 1000;
    guess = wanted - offset;
  }
  return new Date(guess);
}

/** Nächster Auswahl-Zeitpunkt nach `now` (Standard: Montag 06:00 Europe/Berlin, js/sotw-config.js). */
export function nextSelection(now = new Date(), selection = SOTW_SELECTION) {
  const today = zoned(now, selection.timeZone);
  for (let add = 0; add <= 7; add += 1) {
    const day = new Date(Date.UTC(today.year, today.month - 1, today.day + add));
    const iso = day.getUTCDay() || 7;
    if (iso !== selection.weekday) continue;
    const at = zonedToDate(day.getUTCFullYear(), day.getUTCMonth() + 1, day.getUTCDate(), selection.hour, selection.minute, selection.timeZone);
    if (at > now) return at;
  }
  return null;
}

/** Restzeit in ganzen Tagen, Stunden und Minuten (aufgerundet auf die Minute). */
export function remaining(target, now = new Date()) {
  const minutes = Math.max(0, Math.ceil((target - now) / 60000));
  return { days: Math.floor(minutes / 1440), hours: Math.floor((minutes % 1440) / 60), minutes: minutes % 60 };
}

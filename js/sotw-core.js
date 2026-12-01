// ============================================================
//  Streamer der Woche – Vorauswahl berechnen (ohne DOM, ohne Netzwerk)
//  Eingabe: Daten aus profiles, twitchLinks, twitchStats, nominations einer Woche und sotwOptIn.
//  Nur wer im Profil zugestimmt hat (sotwOptIn/<uid>/optIn === true), kommt in die Vorauswahl;
//  alle anderen zählen nur als Zahl „ohne Zustimmung“.
//  Gewichte und Normierung: js/sotw-config.js
// ============================================================
import { SOTW_CONFIG } from "./sotw-config.js";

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

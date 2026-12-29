// ============================================================
//  Community-Seite: Profile suchen und neue Streamer entdecken
// ============================================================
import { searchProfiles, latestProfiles, profileCard, profileUrl, escapeHtml, myProfile } from "./social.js";

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
const input = document.getElementById("search-input");
const form = document.getElementById("search-form");
const list = document.getElementById("results");
const status = document.getElementById("results-status");
const title = document.getElementById("results-title");
const meCta = document.getElementById("me-cta");
const empty = document.getElementById("community-empty");
const emptyJoin = empty.querySelector("[data-community-join]");
const emptyMe = empty.querySelector("[data-community-me]");
const retry = document.getElementById("results-retry");

// Bis zu so vielen Profilen sagt die Seite ehrlich, dass die Community gerade startet.
const SMALL_COMMUNITY = 6;

// So lange darf das Laden dauern, dann kommt die Meldung mit „Erneut versuchen“ (z. B. wenn ein
// Werbeblocker Firebase blockiert und die Anfrage nie antwortet).
const LOAD_TIMEOUT_MS = 8000;
const UNREACHABLE = "Die Community ist gerade nicht erreichbar. Prüfe deine Verbindung oder einen Werbeblocker und versuche es noch einmal.";

let app = null;
let latest = null;
let requestId = 0;
let failed = null; // Text der letzten Fehlermeldung (für den Sprachwechsel)

function withTimeout(promise) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("Zeitüberschreitung")), LOAD_TIMEOUT_MS);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

function showFailure(text, err) {
  if (err) console.warn("Community konnte nicht geladen werden:", err);
  failed = text;
  status.textContent = T(text);
  retry.hidden = false;
  empty.hidden = true;
}

function clearFailure() {
  failed = null;
  retry.hidden = true;
}

function render(profiles) {
  list.innerHTML = profiles.map(profileCard).join("");
}

async function showLatest() {
  const id = ++requestId;
  clearFailure();
  title.textContent = T("Neu dabei");
  title.hidden = false;
  status.textContent = T("Wird geladen …");
  empty.hidden = true;
  try {
    latest = latest || (await withTimeout(latestProfiles(app, 12)));
    if (id !== requestId) return;
    render(latest);
    status.textContent = "";
    empty.hidden = latest.length >= SMALL_COMMUNITY;
    title.hidden = latest.length === 0; // keine Überschrift „Neu dabei“ über einer leeren Liste
  } catch (err) {
    if (id !== requestId) return;
    // z. B. PERMISSION_DENIED, solange die Regeln nicht veröffentlicht sind, oder Firebase
    // blockiert: freundliche Meldung, kein Leer-Zustand (die Community ist dann nicht leer,
    // sondern gerade nicht erreichbar).
    const denied = String(err && (err.code || err.message) || "").includes("PERMISSION_DENIED");
    showFailure(denied ? "Profile konnten gerade nicht geladen werden. Lade die Seite neu." : UNREACHABLE, err);
  }
}

// Leer-Zustand: abgemeldet → „Profil anlegen“, angemeldet mit Profil → kurzer Satz statt Button.
function updateEmpty(user, profile) {
  emptyJoin.hidden = Boolean(user);
  emptyMe.hidden = !(user && profile && profile.username);
}
emptyJoin.addEventListener("click", () => {
  document.getElementById("login-btn")?.click();
  document.querySelector('.auth-tab[data-tab="register"]')?.click();
});

async function search(q) {
  const id = ++requestId;
  empty.hidden = true;
  title.hidden = false;
  title.textContent = T("Suchergebnisse");
  status.textContent = T("Suche läuft …");
  clearFailure();
  try {
    const results = await withTimeout(searchProfiles(app, q));
    if (id !== requestId) return; // eine neuere Suche ist schon unterwegs
    render(results);
    status.textContent = results.length
      ? (results.length === 1 ? T("1 Profil gefunden") : `${results.length} ${T("Profile gefunden")}`)
      : `${T("Kein Profil gefunden für")} „${q}“.`;
  } catch (err) {
    if (id !== requestId) return;
    showFailure("Die Suche hat nicht geklappt. Versuche es noch einmal.", err);
  }
}

let timer = null;
function onInput() {
  clearTimeout(timer);
  const q = input.value.trim();
  if (!app) return;
  if (!q) { requestId++; showLatest(); return; }
  timer = setTimeout(() => search(q), 250);
}
input.addEventListener("input", onInput);
form.addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(timer); const q = input.value.trim(); if (q && app) search(q); });

// Hinweis auf das eigene Profil
function updateMe(user, profile) {
  updateEmpty(user, profile);
  if (!user) {
    meCta.hidden = false;
    meCta.innerHTML = `<p>${escapeHtml(T("Erstelle dein Profil, damit andere dich finden."))}</p><button type="button" class="btn btn-small" data-open-auth="register">${escapeHtml(T("Kostenlos registrieren"))}</button>`;
    // Anmeldefenster öffnen und direkt auf "Registrieren" stellen
    meCta.querySelector("[data-open-auth]").addEventListener("click", () => {
      document.getElementById("login-btn")?.click();
      document.querySelector('.auth-tab[data-tab="register"]')?.click();
    });
  } else if (profile && profile.username) {
    meCta.hidden = false;
    meCta.innerHTML = `<p>${escapeHtml(T("Angemeldet als"))} <strong>@${escapeHtml(profile.username)}</strong></p><a class="btn btn-small btn-ghost" href="${profileUrl(profile.username)}">${escapeHtml(T("Mein Profil"))}</a>`;
  } else {
    meCta.hidden = true;
  }
}

let currentUser = null;
function start(detail) {
  if (!detail || !detail.app) return;
  currentUser = detail.user;
  const first = !app;
  app = detail.app;
  updateMe(currentUser, myProfile);
  if (first) {
    const q = new URLSearchParams(location.search).get("q");
    if (q) { input.value = q; search(q); } else showLatest();
  }
}
document.addEventListener("sge:auth", (e) => start(e.detail));
document.addEventListener("sge:profile", (e) => updateMe(currentUser, e.detail));
if (window.sgeAuth) start(window.sgeAuth);

// Erneut versuchen = Seite neu laden (eine hängende oder blockierte Firebase-Anfrage lässt sich
// im selben Seitenaufruf nicht wiederholen: Der Browser hält das halb geladene Modul fest).
// Eine laufende Suche bleibt über ?q= erhalten.
retry.addEventListener("click", () => {
  const q = input.value.trim();
  const url = new URL(location.href);
  if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
  if (url.href === location.href) location.reload(); else location.assign(url.href);
});
document.addEventListener("sge:auth-error", (e) => { if (!app) showFailure(UNREACHABLE, e.detail && e.detail.error); });
document.addEventListener("sge:language", () => { if (failed) status.textContent = T(failed); });

status.textContent = T("Wird geladen …");
if (window.sgeAuthError && !app) showFailure(UNREACHABLE);
setTimeout(() => { if (!app) showFailure(UNREACHABLE); }, LOAD_TIMEOUT_MS);

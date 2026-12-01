// ============================================================
//  Profilseite: „Konto löschen“ (nur im eigenen Profil)
//
//  Löscht nach einer Rückfrage alle eigenen Daten, soweit database.rules.json es dem Nutzer
//  erlaubt, und danach das Firebase-Auth-Konto. Reihenfolge:
//   1. Folgen: followers/<ziel>/<uid> und following/<uid>
//   2. profiles, usernames (nur der eigene Eintrag), layouts, socialIcons, users (Favoriten),
//      waitlist/clipHunter, twitchStats, twitchLinks
//   3. eigene Vorschläge nominations/<woche>/<uid> (letzte 2 Jahre, die Woche ist nicht lesbar)
//   4. sotwOptIn und eigene Auswahlen in streamerOfWeek
//   5. das Auth-Konto (deleteUser)
//  Scheitert ein Datenschritt, bleibt das Konto bestehen (sonst könnte niemand die Reste löschen).
//  Nicht löschbar (Regeln): followers/<uid>/<andere> + following/<andere>/<uid> (wer DIR folgt)
//  und Vorschläge anderer, die dich nennen. Siehe Datenschutzerklärung, Abschnitt 10.
// ============================================================
import { getDb, myProfile } from "./social.js";
import { weekKey, shiftWeek } from "./twitch-link.js";

const SDK = "https://www.gstatic.com/firebasejs/10.12.2";
const RECENT_LOGIN_MS = 5 * 60 * 1000;
const NOMINATION_WEEKS = 104;

window.SGE_I18N?.add({
  "Konto löschen": "Delete account",
  "Löscht dein Konto und deine Daten: Profil, Nutzername, wem du folgst, geteiltes Layout und Logos, Setup-Favoriten, Warteliste, Twitch-Verknüpfung und -Zahlen, deine Vorschläge und deine Zustimmung bzw. Auswahl als Streamer der Woche. Das kann nicht rückgängig gemacht werden.":
    "Deletes your account and your data: profile, username, whom you follow, shared layout and logos, setup favourites, waitlist, Twitch link and numbers, your nominations and your Streamer of the Week consent or selection. This cannot be undone.",
  "Konto löschen …": "Delete account …",
  "Wirklich löschen? Dein Konto und alle deine Daten werden endgültig entfernt.": "Really delete? Your account and all your data will be removed permanently.",
  "Ja, Konto endgültig löschen": "Yes, delete my account permanently",
  "Abbrechen": "Cancel",
  "Wird gelöscht …": "Deleting …",
  "Aus Sicherheitsgründen musst du dich kurz vorher angemeldet haben. Bitte melde dich neu an und klicke dann noch einmal auf „Konto löschen“.":
    "For security reasons you must have logged in shortly before. Please log in again and then click “Delete account” once more.",
  "Deine Daten sind gelöscht. Zum Löschen des Kontos selbst musst du dich aus Sicherheitsgründen neu anmelden und dann noch einmal auf „Konto löschen“ klicken.":
    "Your data has been deleted. To delete the account itself you need to log in again for security reasons and then click “Delete account” once more.",
  "Neu anmelden": "Log in again",
  "Ein Teil deiner Daten konnte gerade nicht gelöscht werden. Dein Konto bleibt deshalb bestehen. Bitte versuch es später noch einmal oder schreib uns (siehe Impressum).":
    "Part of your data could not be deleted right now, so your account remains. Please try again later or contact us (see legal notice).",
  "Keine Verbindung. Prüfe dein Internet.": "No connection. Check your internet.",
  "Dein Konto und deine Daten sind gelöscht.": "Your account and your data have been deleted.",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function codeOf(err) { return String(err?.code || err?.message || ""); }

// ---------- Hinweis nach dem Löschen (übersteht das Neu-Zeichnen nach dem Abmelden) ----------
let deletedNotice = false;
export function consumeDeletedNotice() {
  const v = deletedNotice;
  deletedNotice = false;
  return v ? T("Dein Konto und deine Daten sind gelöscht.") : "";
}

/** War die letzte Anmeldung zu lange her? (Firebase verlangt für deleteUser eine frische Anmeldung.) */
export function needsRecentLogin(user, now = Date.now()) {
  const last = Date.parse(user?.metadata?.lastSignInTime || "");
  return Number.isFinite(last) && now - last > RECENT_LOGIN_MS;
}

/** Alle Datenbank-Schritte (siehe Kopf). Wirft beim ersten fehlgeschlagenen Schritt. */
export async function deleteData(app, uid) {
  const { db, database } = await getDb(app);
  const read = async (path) => { const s = await db.get(db.ref(database, path)); return s.exists() ? s.val() : null; };
  const run = (updates) => (Object.keys(updates).length ? db.update(db.ref(database), updates) : Promise.resolve());

  // 1. Folgen (eigene Richtung): erst followers bei den anderen, dann die eigene Liste
  const following = read(`following/${uid}`);
  const targets = Object.keys((await following) || {});
  await run(Object.fromEntries(targets.map((t) => [`followers/${t}/${uid}`, null])));
  await run({ [`following/${uid}`]: null });

  // 2. Profil, Nutzername und alles unter der eigenen uid
  const profile = await read(`profiles/${uid}`);
  const lower = (profile && profile.usernameLower) || (myProfile && myProfile.uid === uid && myProfile.usernameLower) || "";
  const own = {
    [`profiles/${uid}`]: null,
    [`layouts/${uid}`]: null,
    [`socialIcons/${uid}`]: null,
    [`users/${uid}`]: null,
    [`waitlist/clipHunter/${uid}`]: null,
  };
  if (lower && (await read(`usernames/${lower}`)) === uid) own[`usernames/${lower}`] = null;
  await run(own);
  await run({ [`twitchStats/${uid}`]: null, [`twitchLinks/${uid}`]: null });

  // 3. Eigene Vorschläge (Wochen sind nicht auflistbar – darum gezielt die letzten zwei Jahre)
  const current = weekKey();
  const weeks = new Set([shiftWeek(current, 1)]);
  for (let i = 0; i <= NOMINATION_WEEKS; i++) weeks.add(shiftWeek(current, -i));
  await run(Object.fromEntries([...weeks].filter(Boolean).map((w) => [`nominations/${w}/${uid}`, null])));

  // 4. Zustimmung und eigene Auswahl „Streamer der Woche“
  const chosen = (await read("streamerOfWeek")) || {};
  const wins = Object.keys(chosen).filter((w) => chosen[w] && chosen[w].profilUid === uid);
  await run({ [`sotwOptIn/${uid}`]: null, ...Object.fromEntries(wins.map((w) => [`streamerOfWeek/${w}`, null])) });
}

/**
 * Konto samt Daten löschen. Ergebnis: { ok: true } | { ok: false, code }
 * code: "recent-login" (nichts gelöscht) | "recent-login-after-data" | "data" | "network"
 */
export async function deleteAccount(app, user) {
  if (needsRecentLogin(user)) return { ok: false, code: "recent-login" };
  try {
    await deleteData(app, user.uid);
  } catch (err) {
    console.warn("Daten konnten nicht vollständig gelöscht werden:", err);
    return { ok: false, code: /NETWORK|DISCONNECTED/i.test(codeOf(err)) ? "network" : "data" };
  }
  try {
    const fbAuth = await import(`${SDK}/firebase-auth.js`);
    // Vorher setzen: deleteUser meldet den Nutzer sofort ab, und die Profilseite zeichnet neu.
    deletedNotice = true;
    await fbAuth.deleteUser(user);
  } catch (err) {
    deletedNotice = false;
    console.warn("Konto konnte nicht gelöscht werden:", err);
    if (codeOf(err).includes("requires-recent-login")) return { ok: false, code: "recent-login-after-data" };
    return { ok: false, code: /network/i.test(codeOf(err)) ? "network" : "data" };
  }
  try {
    ["sge-username-asked", "sge-twitch-state"].forEach((k) => sessionStorage.removeItem(k));
  } catch { /* Speicher gesperrt – egal */ }
  return { ok: true };
}

const MESSAGES = {
  "recent-login": "Aus Sicherheitsgründen musst du dich kurz vorher angemeldet haben. Bitte melde dich neu an und klicke dann noch einmal auf „Konto löschen“.",
  "recent-login-after-data": "Deine Daten sind gelöscht. Zum Löschen des Kontos selbst musst du dich aus Sicherheitsgründen neu anmelden und dann noch einmal auf „Konto löschen“ klicken.",
  data: "Ein Teil deiner Daten konnte gerade nicht gelöscht werden. Dein Konto bleibt deshalb bestehen. Bitte versuch es später noch einmal oder schreib uns (siehe Impressum).",
  network: "Keine Verbindung. Prüfe dein Internet.",
};

let ctx = null; // { app, user, block, confirm, busy, code }

/** Bereich „Konto löschen“ vor `before` einfügen (eigenes Profil, auch ohne Nutzernamen). */
export function showAccountDelete(app, user, before) {
  const block = el("section", "profile-block account-delete");
  block.id = "account-delete";
  block.setAttribute("translate", "no");
  block.setAttribute("aria-labelledby", "account-delete-title");
  before.before(block);
  ctx = { app, user, block, confirm: false, busy: false, code: null };
  render();
}

function render() {
  if (!ctx || !ctx.block.isConnected) return;
  const { block } = ctx;
  block.replaceChildren();
  const h = el("h2", "", T("Konto löschen"));
  h.id = "account-delete-title";
  block.append(h);
  block.append(el("p", "muted", T("Löscht dein Konto und deine Daten: Profil, Nutzername, wem du folgst, geteiltes Layout und Logos, Setup-Favoriten, Warteliste, Twitch-Verknüpfung und -Zahlen, deine Vorschläge und deine Zustimmung bzw. Auswahl als Streamer der Woche. Das kann nicht rückgängig gemacht werden.")));
  if (ctx.code) {
    const m = el("p", "twitch-message is-error", T(MESSAGES[ctx.code] || MESSAGES.data));
    m.setAttribute("role", "alert");
    m.dataset.account = "message";
    block.append(m);
    if (ctx.code.startsWith("recent-login")) {
      const again = el("button", "btn btn-small", T("Neu anmelden"));
      again.type = "button";
      again.dataset.account = "relogin";
      again.addEventListener("click", () => {
        document.getElementById("logout-btn")?.click();
        setTimeout(() => document.getElementById("login-btn")?.click(), 50);
      });
      block.append(again);
      return;
    }
  }
  const actions = el("div", "twitch-actions");
  if (!ctx.confirm) {
    const b = el("button", "btn btn-small btn-danger", T("Konto löschen …"));
    b.type = "button";
    b.dataset.account = "open";
    b.addEventListener("click", () => { ctx.confirm = true; ctx.code = null; render(); block.querySelector("[data-account=confirm]")?.focus(); });
    actions.append(b);
  } else {
    block.append(el("p", "twitch-confirm", T("Wirklich löschen? Dein Konto und alle deine Daten werden endgültig entfernt.")));
    const yes = el("button", "btn btn-small btn-danger", T(ctx.busy ? "Wird gelöscht …" : "Ja, Konto endgültig löschen"));
    yes.type = "button";
    yes.dataset.account = "confirm";
    yes.disabled = ctx.busy;
    yes.addEventListener("click", async () => {
      ctx.busy = true;
      render();
      const result = await deleteAccount(ctx.app, ctx.user);
      ctx.busy = false;
      if (result.ok) {
        // Abmelden löst das Neu-Zeichnen der Profilseite aus (Hinweis über consumeDeletedNotice)
        document.getElementById("logout-btn")?.click();
        return;
      }
      ctx.confirm = false;
      ctx.code = result.code;
      render();
      block.querySelector("[data-account=message]")?.focus?.();
    });
    const no = el("button", "btn btn-small btn-ghost", T("Abbrechen"));
    no.type = "button";
    no.disabled = ctx.busy;
    no.addEventListener("click", () => { ctx.confirm = false; render(); });
    actions.append(yes, no);
  }
  block.append(actions);
}

document.addEventListener("sge:language", render);

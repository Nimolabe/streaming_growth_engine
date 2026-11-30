// ============================================================
//  Profilseite: „Streamer der Woche“
//  – Abzeichen „Streamer der Woche (KW xx)“ im Profil des Gewinners (streamerOfWeek ist öffentlich)
//  – Vorschlag: angemeldete Mitglieder schlagen pro Woche höchstens einen Streamer vor,
//    nicht sich selbst: nominations/<woche>/<eigene uid> = { profilUid, grund ≤ 200, createdAt }
//  Texte aus Daten per textContent.
// ============================================================
import { getDb, getProfile, profileUrl } from "./social.js";
import { weekKey, weekNumber } from "./twitch-link.js";

window.SGE_I18N?.add({
  "Streamer der Woche (KW {n})": "Streamer of the Week (week {n})",
  "Streamer der Woche": "Streamer of the Week",
  "Als Streamer der Woche vorschlagen": "Nominate as Streamer of the Week",
  "Du kannst pro Woche einen Streamer aus der Community vorschlagen. Die Admins sehen deinen Vorschlag und deinen Grund.": "You can nominate one streamer from the community per week. The admins see your nomination and your reason.",
  "Warum? (höchstens 200 Zeichen)": "Why? (up to 200 characters)",
  "z. B. immer gut gelaunt und hilft neuen Leuten im Chat": "e.g. always in a good mood and helps new people in chat",
  "Vorschlagen": "Nominate",
  "Abbrechen": "Cancel",
  "Bitte schreib kurz, warum.": "Please briefly say why.",
  "Danke! Dein Vorschlag für diese Woche ist gespeichert.": "Thanks! Your nomination for this week has been saved.",
  "Du hast diese Woche diesen Streamer vorgeschlagen.": "You nominated this streamer this week.",
  "Du hast diese Woche schon {name} vorgeschlagen. Pro Woche zählt ein Vorschlag.": "You already nominated {name} this week. One nomination counts per week.",
  "Stattdessen diesen Streamer vorschlagen": "Nominate this streamer instead",
  "Vorschlag zurückziehen": "Withdraw nomination",
  "Dein Vorschlag ist zurückgezogen.": "Your nomination has been withdrawn.",
  "Melde dich an, um diesen Streamer als Streamer der Woche vorzuschlagen.": "Log in to nominate this streamer as Streamer of the Week.",
  "Vorschläge werden gerade eingerichtet. Bitte versuch es später noch einmal.": "Nominations are being set up. Please try again later.",
  "Das hat nicht geklappt. Bitte versuch es noch einmal.": "That didn't work. Please try again.",
  "Anmelden": "Log in",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
export const MAX_GRUND = 200;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
const denied = (err) => String(err?.code || err?.message || "").toUpperCase().includes("PERMISSION_DENIED");

// ---------- Abzeichen ----------
export async function loadWins(app, uid) {
  const { db, database } = await getDb(app);
  const snap = await db.get(db.ref(database, "streamerOfWeek"));
  const all = snap.exists() && snap.val() && typeof snap.val() === "object" ? snap.val() : {};
  return Object.keys(all).filter((week) => /^\d{4}-W\d{2}$/.test(week) && all[week] && all[week].profilUid === uid).sort().reverse();
}

let badgeState = null; // { uid, weeks, container }
function renderBadges() {
  if (!badgeState || !badgeState.container.isConnected) return;
  const { weeks, container } = badgeState;
  container.replaceChildren();
  container.hidden = !weeks.length;
  weeks.forEach((week) => {
    const badge = el("span", "sotw-badge", `🏆 ${T("Streamer der Woche (KW {n})").replace("{n}", weekNumber(week))}`);
    badge.dataset.week = week;
    container.append(badge);
  });
}

/** Abzeichen unter dem Namen; ohne Gewinne oder ohne Regeln bleibt der Bereich leer. */
export async function showBadges(app, uid, after) {
  const container = el("p", "sotw-badges");
  container.hidden = true;
  after.after(container);
  badgeState = { uid, weeks: [], container };
  try {
    badgeState.weeks = await loadWins(app, uid);
  } catch (err) {
    console.warn("Streamer der Woche konnte nicht geladen werden:", err);
  }
  if (badgeState && badgeState.uid === uid) renderBadges();
}

// ---------- Vorschlag ----------
let nom = null; // { app, me, profile, block, mine: {profilUid, grund}|null, name, open, message, type, problem }

/** Bereich „Als Streamer der Woche vorschlagen“ auf fremden Profilen. */
export async function showNominate(app, me, profile, before) {
  const block = el("section", "profile-block sotw-nominate");
  block.id = "sotw-nominate";
  block.setAttribute("translate", "no");
  before.before(block);
  nom = { app, me, profile, block, mine: null, name: "", open: false, message: null, type: "info", problem: null, loading: Boolean(me) };
  renderNominate();
  if (!me) return;
  try {
    const { db, database } = await getDb(app);
    const snap = await db.get(db.ref(database, `nominations/${weekKey()}/${me.uid}`));
    const v = snap.exists() ? snap.val() : null;
    if (v && typeof v.profilUid === "string") {
      nom.mine = { profilUid: v.profilUid, grund: String(v.grund || "") };
      if (v.profilUid !== profile.uid) {
        const other = await getProfile(app, v.profilUid).catch(() => null);
        nom.name = other && other.username ? `@${other.username}` : "";
        nom.otherUrl = other && other.username ? profileUrl(other.username) : "";
      }
    }
  } catch (err) {
    console.warn("Vorschlag konnte nicht geladen werden:", err);
    nom.problem = denied(err) ? "Vorschläge werden gerade eingerichtet. Bitte versuch es später noch einmal." : null;
  }
  nom.loading = false;
  renderNominate();
}

function renderNominate() {
  if (!nom || !nom.block.isConnected) return;
  const { block } = nom;
  block.replaceChildren();
  const h = el("h2", "", T("Streamer der Woche"));
  h.id = "sotw-nominate-title";
  block.setAttribute("aria-labelledby", h.id);
  block.append(h);
  if (nom.message) {
    const m = el("p", `twitch-message is-${nom.type}`, T(nom.message));
    m.setAttribute("role", "status");
    block.append(m);
  }
  if (!nom.me) {
    block.append(el("p", "muted", T("Melde dich an, um diesen Streamer als Streamer der Woche vorzuschlagen.")));
    const b = el("button", "btn btn-small btn-ghost", T("Anmelden"));
    b.type = "button";
    b.addEventListener("click", () => document.getElementById("login-btn")?.click());
    block.append(b);
    return;
  }
  if (nom.loading) { block.append(el("p", "muted", "…")); return; }
  if (nom.problem) { block.append(el("p", "muted", T(nom.problem))); return; }

  const forThis = nom.mine && nom.mine.profilUid === nom.profile.uid;
  if (forThis && !nom.open) {
    block.append(el("p", "", T("Du hast diese Woche diesen Streamer vorgeschlagen.")));
    if (nom.mine.grund) block.append(el("p", "sotw-grund", `„${nom.mine.grund}“`));
    block.append(withdrawButton());
    return;
  }
  if (nom.mine && !forThis && !nom.open) {
    const p = el("p");
    const text = T("Du hast diese Woche schon {name} vorgeschlagen. Pro Woche zählt ein Vorschlag.");
    const [before, after] = text.split("{name}");
    p.append(before);
    if (nom.otherUrl) { const a = el("a", "", nom.name); a.href = nom.otherUrl; p.append(a); } else p.append(nom.name || "–");
    p.append(after || "");
    block.append(p);
    const actions = el("div", "twitch-actions");
    const swap = el("button", "btn btn-small", T("Stattdessen diesen Streamer vorschlagen"));
    swap.type = "button";
    swap.dataset.sotw = "open";
    swap.addEventListener("click", () => { nom.open = true; nom.message = null; renderNominate(); document.getElementById("sotw-grund")?.focus(); });
    actions.append(swap, withdrawButton());
    block.append(actions);
    return;
  }
  if (!nom.open) {
    block.append(el("p", "muted", T("Du kannst pro Woche einen Streamer aus der Community vorschlagen. Die Admins sehen deinen Vorschlag und deinen Grund.")));
    const b = el("button", "btn btn-small", T("Als Streamer der Woche vorschlagen"));
    b.type = "button";
    b.dataset.sotw = "open";
    b.addEventListener("click", () => { nom.open = true; nom.message = null; renderNominate(); document.getElementById("sotw-grund")?.focus(); });
    block.append(b);
    return;
  }
  block.append(nominateForm());
}

function withdrawButton() {
  const b = el("button", "btn btn-small btn-ghost", T("Vorschlag zurückziehen"));
  b.type = "button";
  b.dataset.sotw = "withdraw";
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      const { db, database } = await getDb(nom.app);
      await db.remove(db.ref(database, `nominations/${weekKey()}/${nom.me.uid}`));
      nom.mine = null;
      nom.message = "Dein Vorschlag ist zurückgezogen.";
      nom.type = "success";
    } catch (err) {
      console.warn(err);
      nom.message = denied(err) ? "Vorschläge werden gerade eingerichtet. Bitte versuch es später noch einmal." : "Das hat nicht geklappt. Bitte versuch es noch einmal.";
      nom.type = "error";
    }
    renderNominate();
  });
  return b;
}

function nominateForm() {
  const form = el("form", "sotw-form");
  form.noValidate = true;
  const label = el("label", "field");
  label.append(el("span", "", T("Warum? (höchstens 200 Zeichen)")));
  const area = el("textarea");
  area.id = "sotw-grund";
  area.maxLength = MAX_GRUND;
  area.rows = 3;
  area.placeholder = T("z. B. immer gut gelaunt und hilft neuen Leuten im Chat");
  const count = el("small", "sge-field-hint", `0/${MAX_GRUND}`);
  area.addEventListener("input", () => { count.textContent = `${area.value.length}/${MAX_GRUND}`; });
  label.append(area, count);
  const err = el("p", "twitch-message is-error");
  err.hidden = true;
  const actions = el("div", "twitch-actions");
  const send = el("button", "btn btn-small", T("Vorschlagen"));
  send.type = "submit";
  send.dataset.sotw = "send";
  const cancel = el("button", "btn btn-small btn-ghost", T("Abbrechen"));
  cancel.type = "button";
  cancel.addEventListener("click", () => { nom.open = false; renderNominate(); });
  actions.append(send, cancel);
  form.append(label, err, actions);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const grund = area.value.trim().slice(0, MAX_GRUND);
    if (!grund) { err.textContent = T("Bitte schreib kurz, warum."); err.hidden = false; return; }
    if (nom.profile.uid === nom.me.uid) return; // nie sich selbst
    send.disabled = true;
    try {
      const { db, database } = await getDb(nom.app);
      await db.set(db.ref(database, `nominations/${weekKey()}/${nom.me.uid}`), { profilUid: nom.profile.uid, grund, createdAt: db.serverTimestamp() });
      nom.mine = { profilUid: nom.profile.uid, grund };
      nom.open = false;
      nom.message = "Danke! Dein Vorschlag für diese Woche ist gespeichert.";
      nom.type = "success";
      renderNominate();
    } catch (error) {
      console.warn(error);
      err.textContent = T(denied(error) ? "Vorschläge werden gerade eingerichtet. Bitte versuch es später noch einmal." : "Das hat nicht geklappt. Bitte versuch es noch einmal.");
      err.hidden = false;
      send.disabled = false;
    }
  });
  return form;
}

document.addEventListener("sge:language", () => { renderBadges(); renderNominate(); });

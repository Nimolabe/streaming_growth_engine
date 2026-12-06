// ============================================================
//  Profilseite: Zustimmung „Streamer der Woche“ (nur im eigenen Profil)
//  sotwOptIn/<uid> = { optIn: true, updatedAt (Serverzeit) }  – schreibt nur der Nutzer selbst,
//  lesen dürfen er selbst und die Admins. Ausschalten löscht den Eintrag und entfernt eigene
//  Auswahlen aus streamerOfWeek (Startseite, Abzeichen). Standard: AUS.
//  Als auffällige Karte direkt unter der Profil-Kopfzeile, mit dem Stand der 3 Schritte
//  (Konto, Twitch verknüpft, Teilnahme bestätigt) – wie die Event-Karte auf der Startseite.
//  Alle Texte per textContent, Bereich mit translate="no" (Fallstrick 17).
// ============================================================
import { getDb } from "./social.js";
import { loadLink } from "./twitch-link.js";

window.SGE_I18N?.add({
  "Streamer der Woche": "Streamer of the Week",
  "Ich möchte als Streamer der Woche infrage kommen und bin einverstanden, dass dann Name, Twitch-Link, Kategorie und Begründung öffentlich auf der Startseite stehen – erst als aktueller Streamer der Woche, danach in der Liste „Bisherige Streamer der Woche“.":
    "I would like to be considered as Streamer of the Week and agree that my name, Twitch link, category and the reason are then shown publicly on the home page – first as the current Streamer of the Week, afterwards in the list of previous Streamers of the Week.",
  "Werde Streamer der Woche – dein Stand:": "Become Streamer of the Week – your progress:",
  "Konto anlegen": "Create an account",
  "Twitch verknüpfen": "Link Twitch",
  "Teilnahme bestätigen": "Confirm participation",
  "erledigt": "done",
  "offen": "to do",
  "Zum Twitch-Bereich": "Go to the Twitch section",
  "Mit dem Schalter unten.": "With the switch below.",
  "Du bist dabei ✓": "You're in ✓",
  "Du kommst bei der nächsten Auswahl infrage.": "You can be chosen in the next selection.",
  "Mehr zum Event auf der Startseite": "More about the event on the home page",
  "Voraussetzung ist zusätzlich ein verknüpfter Twitch-Kanal. Du kannst die Zustimmung jederzeit hier abschalten; dann entfernen wir dich auch von der Startseite.":
    "You also need a linked Twitch channel. You can switch your consent off here at any time; we then also remove you from the home page.",
  "Mehr dazu in der {link}.": "More in the {link}.",
  "Datenschutzerklärung": "privacy policy",
  "Gespeichert: Du kommst als Streamer der Woche infrage.": "Saved: you can be considered as Streamer of the Week.",
  "Gespeichert: Du kommst nicht mehr als Streamer der Woche infrage.": "Saved: you will no longer be considered as Streamer of the Week.",
  "Die Zustimmung ist abgeschaltet, aber deine bisherige Auswahl konnte nicht von der Startseite entfernt werden. Bitte versuch es noch einmal oder schreib uns.":
    "Your consent is switched off, but your previous selection could not be removed from the home page. Please try again or contact us.",
  "Diese Einstellung wird gerade eingerichtet. Bitte versuch es später noch einmal.": "This setting is being set up. Please try again later.",
  "Das hat nicht geklappt. Bitte versuch es noch einmal.": "That didn't work. Please try again.",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
const denied = (err) => String(err?.code || err?.message || "").toUpperCase().includes("PERMISSION_DENIED");

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

export async function loadOptIn(app, uid) {
  const { db, database } = await getDb(app);
  const snap = await db.get(db.ref(database, `sotwOptIn/${uid}`));
  return snap.exists() && snap.val() && snap.val().optIn === true;
}

/** Eigene Auswahlen aus streamerOfWeek entfernen (öffentlich lesbar; Löschen erlaubt die Regel). */
export async function removeOwnSelections(app, uid) {
  const { db, database } = await getDb(app);
  const snap = await db.get(db.ref(database, "streamerOfWeek"));
  const all = snap.exists() && snap.val() && typeof snap.val() === "object" ? snap.val() : {};
  const weeks = Object.keys(all).filter((w) => all[w] && all[w].profilUid === uid);
  for (const week of weeks) await db.remove(db.ref(database, `streamerOfWeek/${week}`));
  return weeks.length;
}

export async function saveOptIn(app, uid, on) {
  const { db, database } = await getDb(app);
  if (on) {
    await db.set(db.ref(database, `sotwOptIn/${uid}`), { optIn: true, updatedAt: db.serverTimestamp() });
    return { ok: true };
  }
  await db.remove(db.ref(database, `sotwOptIn/${uid}`));
  try {
    await removeOwnSelections(app, uid);
  } catch (err) {
    console.warn("Auswahl konnte nicht entfernt werden:", err);
    return { ok: true, leftover: true };
  }
  return { ok: true };
}

let ctx = null; // { app, user, block, on, linked, loading, problem, message, type, busy }

/** Bereich „Streamer der Woche“ mit Zustimmungs-Schalter vor `before` einfügen. */
export async function showOptIn(app, user, before) {
  const block = el("section", "profile-block sotw-optin sotw-optin-card");
  block.id = "sotw-optin";
  block.tabIndex = -1; // Sprungmarke profil.html#sotw-optin setzt den Fokus hierher
  block.setAttribute("translate", "no");
  block.setAttribute("aria-labelledby", "sotw-optin-title");
  before.before(block);
  ctx = { app, user, block, on: false, linked: null, loading: true, problem: null, message: null, type: "info", busy: false };
  render();
  // Stand „Twitch verknüpft“ (der Twitch-Bereich meldet Änderungen per sge:twitch-link)
  loadLink(app, user.uid).then((link) => { if (ctx && ctx.linked === null) { ctx.linked = Boolean(link); render(); } })
    .catch(() => {});
  try {
    ctx.on = await loadOptIn(app, user.uid);
  } catch (err) {
    console.warn("Zustimmung konnte nicht geladen werden (Regeln veröffentlicht?):", err);
    ctx.problem = denied(err) ? "Diese Einstellung wird gerade eingerichtet. Bitte versuch es später noch einmal." : "Das hat nicht geklappt. Bitte versuch es noch einmal.";
  }
  ctx.loading = false;
  render();
}

function render() {
  if (!ctx || !ctx.block.isConnected) return;
  const { block } = ctx;
  block.replaceChildren();
  const h = el("h2", "sotw-optin-heading");
  h.id = "sotw-optin-title";
  h.append(el("span", "", "🏆 "), el("span", "", T("Streamer der Woche")));
  h.firstChild.setAttribute("aria-hidden", "true");
  block.append(h);
  block.append(el("p", "sotw-optin-lead", T("Werde Streamer der Woche – dein Stand:")));
  block.append(stepList());
  if (ctx.on && ctx.linked) {
    const done = el("p", "sotw-optin-done", `${T("Du bist dabei ✓")} ${T("Du kommst bei der nächsten Auswahl infrage.")}`);
    done.dataset.sotwDone = "";
    block.append(done);
  }
  if (ctx.message) {
    const m = el("p", `twitch-message is-${ctx.type}`, T(ctx.message));
    m.setAttribute("role", "status");
    block.append(m);
  }
  if (ctx.loading) { block.append(el("p", "muted", "…")); return; }
  if (ctx.problem) { block.append(el("p", "muted", T(ctx.problem))); return; }

  const label = el("label", "sotw-optin-switch");
  const box = el("input");
  box.type = "checkbox";
  box.setAttribute("role", "switch");
  box.id = "sotw-optin-check";
  box.dataset.sotw = "optin";
  box.checked = ctx.on;
  box.disabled = ctx.busy;
  box.setAttribute("aria-checked", String(ctx.on));
  label.append(box, el("span", "", T("Ich möchte als Streamer der Woche infrage kommen und bin einverstanden, dass dann Name, Twitch-Link, Kategorie und Begründung öffentlich auf der Startseite stehen – erst als aktueller Streamer der Woche, danach in der Liste „Bisherige Streamer der Woche“.")));
  block.append(label);
  block.append(el("p", "muted sotw-optin-hint", T("Voraussetzung ist zusätzlich ein verknüpfter Twitch-Kanal. Du kannst die Zustimmung jederzeit hier abschalten; dann entfernen wir dich auch von der Startseite.")));
  block.append(privacyLink("sotw"));
  const event = el("a", "sotw-optin-event", T("Mehr zum Event auf der Startseite"));
  event.href = "index.html#streamer-der-woche";
  block.append(event);

  box.addEventListener("change", async () => {
    const want = box.checked;
    ctx.busy = true;
    ctx.message = null;
    render();
    try {
      const result = await saveOptIn(ctx.app, ctx.user.uid, want);
      ctx.on = want;
      if (result.leftover) {
        ctx.message = "Die Zustimmung ist abgeschaltet, aber deine bisherige Auswahl konnte nicht von der Startseite entfernt werden. Bitte versuch es noch einmal oder schreib uns.";
        ctx.type = "error";
      } else {
        ctx.message = want ? "Gespeichert: Du kommst als Streamer der Woche infrage." : "Gespeichert: Du kommst nicht mehr als Streamer der Woche infrage.";
        ctx.type = "success";
      }
    } catch (err) {
      console.warn("Zustimmung konnte nicht gespeichert werden:", err);
      ctx.message = denied(err) ? "Diese Einstellung wird gerade eingerichtet. Bitte versuch es später noch einmal." : "Das hat nicht geklappt. Bitte versuch es noch einmal.";
      ctx.type = "error";
    }
    ctx.busy = false;
    render();
    document.getElementById("sotw-optin-check")?.focus();
  });
}

/** Stand der 3 Schritte (Konto ist im eigenen Profil immer erledigt). */
function stepList() {
  const ol = el("ol", "sotw-steps sotw-steps-compact");
  const steps = [
    { key: "account", done: true, title: "Konto anlegen" },
    { key: "twitch", done: ctx.linked === true, title: "Twitch verknüpfen" },
    { key: "optin", done: ctx.on === true, title: "Teilnahme bestätigen" },
  ];
  steps.forEach((step, i) => {
    const li = el("li", `sotw-step${step.done ? " is-done" : ""}`);
    li.dataset.sotwStep = step.key;
    li.dataset.done = String(step.done);
    const mark = el("span", "sotw-step-mark", step.done ? "✓" : String(i + 1));
    mark.setAttribute("aria-hidden", "true");
    const body = el("div", "sotw-step-body");
    const title = el("p", "sotw-step-title");
    title.append(el("span", "", T(step.title)), el("span", "sr-only", ` (${T(step.done ? "erledigt" : "offen")})`));
    body.append(title);
    if (!step.done && step.key === "twitch" && ctx.linked === false) {
      const a = el("a", "sotw-step-link", T("Zum Twitch-Bereich"));
      a.href = "#twitch-block";
      body.append(a);
    }
    if (!step.done && step.key === "optin" && !ctx.loading && !ctx.problem) body.append(el("p", "sotw-step-text", T("Mit dem Schalter unten.")));
    li.append(mark, body);
    ol.append(li);
  });
  return ol;
}

/** Absatz „Mehr dazu in der Datenschutzerklärung.“ (auch für den Twitch-Bereich). */
export function privacyLink(section) {
  const p = el("p", "privacy-link");
  const href = `datenschutz.html#${document.documentElement.lang === "en" ? "en" : "de"}-${section}`;
  const [before, after] = T("Mehr dazu in der {link}.").split("{link}");
  const a = el("a", "", T("Datenschutzerklärung"));
  a.href = href;
  p.append(before || "", a, after || "");
  return p;
}

document.addEventListener("sge:language", render);
document.addEventListener("sge:twitch-link", (e) => {
  if (!ctx) return;
  ctx.linked = Boolean(e.detail && e.detail.linked);
  render();
});

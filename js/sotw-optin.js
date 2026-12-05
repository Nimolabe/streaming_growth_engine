// ============================================================
//  Profilseite: Zustimmung „Streamer der Woche“ (nur im eigenen Profil)
//  sotwOptIn/<uid> = { optIn: true, updatedAt (Serverzeit) }  – schreibt nur der Nutzer selbst,
//  lesen dürfen er selbst und die Admins. Ausschalten löscht den Eintrag und entfernt eigene
//  Auswahlen aus streamerOfWeek (Startseite, Abzeichen). Standard: AUS.
//  Alle Texte per textContent, Bereich mit translate="no" (Fallstrick 17).
// ============================================================
import { getDb } from "./social.js";

window.SGE_I18N?.add({
  "Streamer der Woche": "Streamer of the Week",
  "Ich möchte als Streamer der Woche infrage kommen und bin einverstanden, dass dann Name, Twitch-Link, Kategorie und Begründung öffentlich auf der Startseite stehen.":
    "I would like to be considered as Streamer of the Week and agree that my name, Twitch link, category and the reason are then shown publicly on the home page.",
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

let ctx = null; // { app, user, block, on, loading, problem, message, type, busy }

/** Bereich „Streamer der Woche“ mit Zustimmungs-Schalter vor `before` einfügen. */
export async function showOptIn(app, user, before) {
  const block = el("section", "profile-block sotw-optin");
  block.id = "sotw-optin";
  block.setAttribute("translate", "no");
  block.setAttribute("aria-labelledby", "sotw-optin-title");
  before.before(block);
  ctx = { app, user, block, on: false, loading: true, problem: null, message: null, type: "info", busy: false };
  render();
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
  const h = el("h2", "", T("Streamer der Woche"));
  h.id = "sotw-optin-title";
  block.append(h);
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
  label.append(box, el("span", "", T("Ich möchte als Streamer der Woche infrage kommen und bin einverstanden, dass dann Name, Twitch-Link, Kategorie und Begründung öffentlich auf der Startseite stehen.")));
  block.append(label);
  block.append(el("p", "muted sotw-optin-hint", T("Voraussetzung ist zusätzlich ein verknüpfter Twitch-Kanal. Du kannst die Zustimmung jederzeit hier abschalten; dann entfernen wir dich auch von der Startseite.")));
  block.append(privacyLink("sotw"));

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

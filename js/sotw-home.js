// ============================================================
//  Startseite: Bereich „Streamer der Woche“ (#streamer-der-woche)
//  Zeigt die neueste Auswahl aus streamerOfWeek (höchstens 2 Wochen alt).
//  Ohne Auswahl, ohne Regeln oder ohne Profil bleibt der Bereich unsichtbar.
//  Erklärt in einem Satz, wie ausgewählt wird (Gewichte aus js/sotw-config.js).
// ============================================================
import { getDb, getProfile, profileUrl, avatarStyle, initials } from "./social.js";
import { weekKey, shiftWeek, weekNumber } from "./twitch-link.js";
import { weightPercents } from "./sotw-core.js";

window.SGE_I18N?.add({
  "Streamer der Woche": "Streamer of the Week",
  "KW {n}": "Week {n}",
  "Kategorie": "Category",
  "Auf Twitch ansehen": "Watch on Twitch",
  "Zum Profil": "View profile",
  "Warum?": "Why?",
  "So wählen wir aus: Mitglieder mit verknüpftem Twitch-Kanal, die im Profil zugestimmt haben, kommen in eine Vorauswahl, gewichtet nach Regelmäßigkeit ({r} %), Wachstum der Ø Zuschauer in Prozent ({g} %), Vorschlägen aus der Community ({n} %) und Ø Zuschauern ({v} %, abgeschwächt, damit kleine Streamer faire Chancen haben). Glücksspiel-Kanäle sind ausgeschlossen, die Entscheidung treffen die Admins.":
    "How we choose: members with a linked Twitch channel who agreed in their profile enter a shortlist weighted by consistency ({r} %), growth of average viewers in percent ({g} %), community nominations ({n} %) and average viewers ({v} %, dampened so small streamers get a fair chance). Gambling channels are excluded, the admins make the final decision.",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
const section = document.getElementById("streamer-der-woche");
let shown = null; // { week, entry, profile }

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function explanation() {
  const p = weightPercents();
  return T("So wählen wir aus: Mitglieder mit verknüpftem Twitch-Kanal, die im Profil zugestimmt haben, kommen in eine Vorauswahl, gewichtet nach Regelmäßigkeit ({r} %), Wachstum der Ø Zuschauer in Prozent ({g} %), Vorschlägen aus der Community ({n} %) und Ø Zuschauern ({v} %, abgeschwächt, damit kleine Streamer faire Chancen haben). Glücksspiel-Kanäle sind ausgeschlossen, die Entscheidung treffen die Admins.")
    .replace("{r}", p.regularity).replace("{g}", p.growth).replace("{n}", p.nominations).replace("{v}", p.viewers);
}

function render() {
  if (!section || !shown) return;
  const { week, entry, profile } = shown;
  const box = section.querySelector("[data-sotw-body]");
  box.replaceChildren();

  const kicker = el("p", "sotw-kicker", `🏆 ${T("Streamer der Woche")} · ${T("KW {n}").replace("{n}", weekNumber(week))}`);
  const card = el("div", "sotw-card");
  const avatar = el("span", "avatar avatar-lg", initials(profile.name));
  avatar.setAttribute("style", avatarStyle(profile.username));
  avatar.setAttribute("aria-hidden", "true");
  const text = el("div", "sotw-text");
  const name = el("h3", "sotw-name", profile.name);
  const handle = el("p", "sotw-handle", `@${profile.username}`);
  text.append(name, handle);
  if (entry.kategorie) {
    const cat = el("p", "sotw-category");
    cat.append(el("span", "sotw-label", `${T("Kategorie")}: `), el("span", "", entry.kategorie));
    text.append(cat);
  }
  if (entry.grund) {
    const why = el("p", "sotw-why");
    why.append(el("span", "sotw-label", `${T("Warum?")} `), el("span", "", entry.grund));
    text.append(why);
  }
  const links = el("div", "sotw-links");
  const tw = el("a", "btn btn-small", T("Auf Twitch ansehen"));
  tw.href = `https://www.twitch.tv/${encodeURIComponent(entry.twitchLogin)}`;
  tw.target = "_blank";
  tw.rel = "noopener nofollow";
  tw.dataset.sotw = "twitch";
  const prof = el("a", "btn btn-small btn-ghost", T("Zum Profil"));
  prof.href = profileUrl(profile.username);
  prof.dataset.sotw = "profile";
  links.append(tw, prof);
  text.append(links);
  card.append(avatar, text);
  box.append(kicker, card);
  section.querySelector("[data-sotw-how]").textContent = explanation();
}

async function load(app) {
  try {
    const { db, database } = await getDb(app);
    const snap = await db.get(db.ref(database, "streamerOfWeek"));
    const all = snap.exists() && snap.val() && typeof snap.val() === "object" ? snap.val() : {};
    const oldest = shiftWeek(weekKey(), -2);
    const week = Object.keys(all).filter((k) => /^\d{4}-W\d{2}$/.test(k) && k >= oldest).sort().pop();
    const entry = week ? all[week] : null;
    if (!entry || typeof entry.profilUid !== "string" || typeof entry.twitchLogin !== "string" || !/^[a-z0-9_]{1,25}$/.test(entry.twitchLogin)) return;
    const profile = await getProfile(app, entry.profilUid);
    if (!profile || !profile.username) return;
    shown = {
      week,
      entry: { twitchLogin: entry.twitchLogin, grund: typeof entry.grund === "string" ? entry.grund.slice(0, 200) : "", kategorie: typeof entry.kategorie === "string" ? entry.kategorie.slice(0, 120) : "" },
      profile,
    };
    render();
    section.hidden = false;
    window.ScrollTrigger?.refresh();
  } catch (err) {
    console.warn("Streamer der Woche konnte nicht geladen werden:", err);
  }
}

let started = false;
function onAuth(detail) {
  if (started || !detail || !detail.app || !section) return;
  started = true;
  load(detail.app);
}
document.addEventListener("sge:auth", (e) => onAuth(e.detail));
document.addEventListener("sge:language", render);
if (window.sgeAuth) onAuth(window.sgeAuth);

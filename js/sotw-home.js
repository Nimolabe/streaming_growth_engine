// ============================================================
//  Startseite: Bereich „Streamer der Woche“ (#streamer-der-woche) – immer sichtbar
//  1. Gewinner der aktuellen Woche (neueste Auswahl aus streamerOfWeek, höchstens 2 Wochen alt)
//  2. Event-Karte „Werde Streamer der Woche“: was man gewinnt, wie ausgewählt wird (Gewichte aus
//     js/sotw-config.js), Countdown bis zur nächsten Auswahl, Teilnahme in 3 Schritten mit dem
//     eigenen Stand (nur im eigenen Browser aus den eigenen Daten gelesen)
//  3. „Bisherige Streamer der Woche“ (bis zu 4, nur öffentliche Daten)
//  Die Event-Karte steht sofort da – auch ohne Datenbank, ohne Regeln oder ohne Anmeldung.
//  Alle Texte per textContent, Bereich mit translate="no" (Fallstrick 17).
// ============================================================
import { getDb, getProfile, profileUrl, avatarStyle, initials, askForUsername } from "./social.js";
import { weekKey, shiftWeek, weekNumber, loadLink } from "./twitch-link.js";
import { weightPercents, nextSelection, remaining } from "./sotw-core.js";
import { SOTW_SELECTION } from "./sotw-config.js";
import { loadOptIn } from "./sotw-optin.js";

window.SGE_I18N?.add({
  "Streamer der Woche": "Streamer of the Week",
  "KW {n}": "Week {n}",
  "Kategorie": "Category",
  "Auf Twitch ansehen": "Watch on Twitch",
  "Zum Profil": "View profile",
  "Warum?": "Why?",
  "So wählen wir aus: Mitglieder mit verknüpftem Twitch-Kanal, die im Profil zugestimmt haben, kommen in eine Vorauswahl, gewichtet nach Regelmäßigkeit ({r} %), Wachstum der Ø Zuschauer in Prozent ({g} %), Vorschlägen aus der Community ({n} %) und Ø Zuschauern ({v} %, abgeschwächt, damit kleine Streamer faire Chancen haben). Glücksspiel-Kanäle sind ausgeschlossen, die Entscheidung treffen die Admins.":
    "How we choose: members with a linked Twitch channel who agreed in their profile enter a shortlist weighted by consistency ({r} %), growth of average viewers in percent ({g} %), community nominations ({n} %) and average viewers ({v} %, dampened so small streamers get a fair chance). Gambling channels are excluded, the admins make the final decision.",
  // Event-Karte
  "Jede Woche": "Every week",
  "Werde Streamer der Woche": "Become Streamer of the Week",
  "Jede Woche stellen wir einen Streamer aus unserer Community groß vor – gerade auch kleine Kanäle. Das gibt es zu gewinnen:":
    "Every week we put one streamer from our community in the spotlight – especially small channels. Here is what you win:",
  "Einen Platz ganz oben auf unserer Startseite – mit Link zu deinem Twitch-Kanal":
    "A spot at the top of our home page – with a link to your Twitch channel",
  "Ein Abzeichen „Streamer der Woche“ in deinem Profil": "A “Streamer of the Week” badge on your profile",
  "Nächste Auswahl": "Next selection",
  "noch {d} T. {h} Std. {m} Min.": "{d} d {h} h {m} min to go",
  "noch {h} Std. {m} Min.": "{h} h {m} min to go",
  "noch {m} Min.": "{m} min to go",
  "deutsche Zeit": "German time",
  "Die Wochenauswertung läuft montags früh, danach wählen die Admins aus.":
    "The weekly summary runs early on Monday, then the admins choose.",
  "So machst du mit": "How to take part",
  "Konto anlegen": "Create an account",
  "Mit Profil und Nutzernamen, damit andere dich finden.": "With a profile and username so others can find you.",
  "Twitch verknüpfen": "Link Twitch",
  "Damit wir deine öffentlichen Twitch-Zahlen der Woche kennen.": "So we know your public Twitch numbers for the week.",
  "Teilnahme bestätigen": "Confirm participation",
  "Mit dem Schalter „Streamer der Woche“ in deinem Profil.": "With the “Streamer of the Week” switch on your profile.",
  "erledigt": "done",
  "offen": "to do",
  "Registrieren": "Sign up",
  "Anmelden": "Log in",
  "Profil anlegen": "Create profile",
  "Du bist dabei ✓": "You're in ✓",
  "Du kommst bei der nächsten Auswahl infrage. Streame regelmäßig – viel Glück!":
    "You can be chosen in the next selection. Stream regularly – good luck!",
  "Dein Stand kann gerade nicht geladen werden. In deinem Profil siehst du ihn.":
    "Your progress cannot be loaded right now. You can see it on your profile.",
  "Bisherige Streamer der Woche": "Previous Streamers of the Week",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
const fill = (text, values) => Object.entries(values).reduce((out, [k, v]) => out.split(`{${k}}`).join(String(v)), text);
const LOGIN_RE = /^[a-z0-9_]{1,25}$/;
const PAST_MAX = 4;
const section = document.getElementById("streamer-der-woche");

let winner = null;   // { week, entry, profile }
let past = [];       // [{ week, profile }]
let status = { user: null, app: null, loading: false, hasProfile: false, linked: false, optIn: false, problem: false };

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function explanation() {
  const p = weightPercents();
  return fill(T("So wählen wir aus: Mitglieder mit verknüpftem Twitch-Kanal, die im Profil zugestimmt haben, kommen in eine Vorauswahl, gewichtet nach Regelmäßigkeit ({r} %), Wachstum der Ø Zuschauer in Prozent ({g} %), Vorschlägen aus der Community ({n} %) und Ø Zuschauern ({v} %, abgeschwächt, damit kleine Streamer faire Chancen haben). Glücksspiel-Kanäle sind ausgeschlossen, die Entscheidung treffen die Admins."),
    { r: p.regularity, g: p.growth, n: p.nominations, v: p.viewers });
}

// ---------- 1. Gewinner ----------
function renderWinner() {
  const box = section.querySelector("[data-sotw-body]");
  box.replaceChildren();
  box.hidden = !winner;
  if (!winner) return;
  const { week, entry, profile } = winner;
  const kicker = el("p", "sotw-kicker", `🏆 ${T("Streamer der Woche")} · ${fill(T("KW {n}"), { n: weekNumber(week) })}`);
  const card = el("div", "sotw-card");
  const avatar = el("span", "avatar avatar-lg", initials(profile.name));
  avatar.setAttribute("style", avatarStyle(profile.username));
  avatar.setAttribute("aria-hidden", "true");
  const text = el("div", "sotw-text");
  text.append(el("h3", "sotw-name", profile.name), el("p", "sotw-handle", `@${profile.username}`));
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
}

// ---------- 2. Event-Karte ----------
function countdownText(target) {
  const r = remaining(target);
  if (r.days) return fill(T("noch {d} T. {h} Std. {m} Min."), { d: r.days, h: r.hours, m: r.minutes });
  if (r.hours) return fill(T("noch {h} Std. {m} Min."), { h: r.hours, m: r.minutes });
  return fill(T("noch {m} Min."), { m: r.minutes });
}

function whenText(target) {
  const lang = document.documentElement.lang === "en" ? "en-GB" : "de-DE";
  const at = new Intl.DateTimeFormat(lang, {
    timeZone: SOTW_SELECTION.timeZone, weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit",
  }).format(target);
  return `${at} (${T("deutsche Zeit")})`;
}

function renderCountdown() {
  const box = section.querySelector("[data-sotw-countdown]");
  if (!box) return;
  const target = nextSelection(new Date());
  box.replaceChildren();
  if (!target) return;
  box.dataset.sotwNext = target.toISOString();
  const time = el("time", "sotw-countdown-left", countdownText(target));
  time.setAttribute("datetime", target.toISOString());
  box.append(el("span", "sotw-countdown-label", `⏳ ${T("Nächste Auswahl")}`), time,
    el("span", "sotw-countdown-when", whenText(target)));
}

function openAuth(register) {
  document.getElementById("login-btn")?.click();
  if (register) document.querySelector('.auth-tab[data-tab="register"]')?.click();
}

function steps() {
  const { user, hasProfile, linked, optIn } = status;
  return [
    { key: "account", done: Boolean(user && hasProfile), title: "Konto anlegen", text: "Mit Profil und Nutzernamen, damit andere dich finden." },
    { key: "twitch", done: Boolean(user && linked), title: "Twitch verknüpfen", text: "Damit wir deine öffentlichen Twitch-Zahlen der Woche kennen.", href: "profil.html#twitch-block" },
    { key: "optin", done: Boolean(user && optIn), title: "Teilnahme bestätigen", text: "Mit dem Schalter „Streamer der Woche“ in deinem Profil.", href: "profil.html#sotw-optin" },
  ];
}

function stepAction(step) {
  const wrap = el("div", "sotw-step-actions");
  if (step.key === "account") {
    if (!status.user) {
      const reg = el("button", "btn btn-small", T("Registrieren"));
      reg.type = "button";
      reg.dataset.sotwAction = "register";
      reg.addEventListener("click", () => openAuth(true));
      const login = el("button", "btn btn-small btn-ghost", T("Anmelden"));
      login.type = "button";
      login.dataset.sotwAction = "login";
      login.addEventListener("click", () => openAuth(false));
      wrap.append(reg, login);
    } else {
      const create = el("button", "btn btn-small", T("Profil anlegen"));
      create.type = "button";
      create.dataset.sotwAction = "create-profile";
      create.addEventListener("click", () => askForUsername(status.app, status.user));
      wrap.append(create);
    }
  } else {
    const link = el("a", "btn btn-small", T("Zum Profil"));
    link.href = step.href;
    link.dataset.sotwAction = step.key;
    wrap.append(link);
  }
  return wrap;
}

function renderEvent() {
  const box = section.querySelector("[data-sotw-event]");
  box.replaceChildren();
  const card = el("div", "sotw-event-card");
  card.append(el("p", "sotw-event-kicker", `🎉 ${T("Jede Woche")}`));
  card.append(el("h3", "sotw-event-title", T("Werde Streamer der Woche")));
  card.append(el("p", "sotw-event-lead", T("Jede Woche stellen wir einen Streamer aus unserer Community groß vor – gerade auch kleine Kanäle. Das gibt es zu gewinnen:")));
  const prizes = el("ul", "sotw-prizes");
  prizes.append(el("li", "", T("Einen Platz ganz oben auf unserer Startseite – mit Link zu deinem Twitch-Kanal")),
    el("li", "", T("Ein Abzeichen „Streamer der Woche“ in deinem Profil")));
  card.append(prizes);

  const countdown = el("p", "sotw-countdown");
  countdown.dataset.sotwCountdown = "";
  card.append(countdown, el("p", "sotw-countdown-note", T("Die Wochenauswertung läuft montags früh, danach wählen die Admins aus.")));

  const list = steps();
  const allDone = list.every((s) => s.done);
  if (allDone) {
    const done = el("div", "sotw-done");
    done.dataset.sotwDone = "";
    done.setAttribute("role", "status");
    done.append(el("p", "sotw-done-title", T("Du bist dabei ✓")),
      el("p", "", T("Du kommst bei der nächsten Auswahl infrage. Streame regelmäßig – viel Glück!")));
    card.append(done);
  }
  const head = el("h4", "sotw-steps-title", T("So machst du mit"));
  head.id = "sotw-steps-title";
  const ol = el("ol", "sotw-steps");
  ol.setAttribute("aria-labelledby", "sotw-steps-title");
  if (status.loading) ol.setAttribute("aria-busy", "true");
  list.forEach((step, i) => {
    const li = el("li", `sotw-step${step.done ? " is-done" : ""}`);
    li.dataset.sotwStep = step.key;
    li.dataset.done = String(step.done);
    const mark = el("span", "sotw-step-mark", step.done ? "✓" : String(i + 1));
    mark.setAttribute("aria-hidden", "true");
    const body = el("div", "sotw-step-body");
    const title = el("p", "sotw-step-title");
    title.append(el("span", "", T(step.title)), el("span", "sr-only", ` (${T(step.done ? "erledigt" : "offen")})`));
    body.append(title, el("p", "sotw-step-text", T(step.text)));
    if (!step.done && !status.loading) body.append(stepAction(step));
    li.append(mark, body);
    ol.append(li);
  });
  card.append(head, ol);
  if (status.problem) card.append(el("p", "sotw-step-problem", T("Dein Stand kann gerade nicht geladen werden. In deinem Profil siehst du ihn.")));
  box.append(card);
  renderCountdown();
}

// ---------- 3. Bisherige Streamer der Woche ----------
function renderPast() {
  const box = section.querySelector("[data-sotw-past]");
  box.replaceChildren();
  box.hidden = past.length === 0;
  if (!past.length) return;
  const title = el("h3", "sotw-past-title", T("Bisherige Streamer der Woche"));
  title.id = "sotw-past-title";
  const ul = el("ul", "sotw-past-list");
  ul.setAttribute("aria-labelledby", "sotw-past-title");
  for (const { week, profile } of past) {
    const li = el("li", "sotw-past-item");
    const a = el("a", "sotw-past-link");
    a.href = profileUrl(profile.username);
    a.dataset.sotwWeek = week;
    const avatar = el("span", "avatar avatar-sm", initials(profile.name));
    avatar.setAttribute("style", avatarStyle(profile.username));
    avatar.setAttribute("aria-hidden", "true");
    const text = el("span", "sotw-past-text");
    text.append(el("span", "sotw-past-name", profile.name), el("span", "sotw-past-meta", `@${profile.username} · ${fill(T("KW {n}"), { n: weekNumber(week) })}`));
    a.append(avatar, text);
    li.append(a);
    ul.append(li);
  }
  box.append(title, ul);
}

function render() {
  if (!section) return;
  renderWinner();
  renderEvent();
  renderPast();
  section.querySelector("[data-sotw-how]").textContent = explanation();
}

// ---------- Laden ----------
function validEntry(entry) {
  return entry && typeof entry.profilUid === "string" && typeof entry.twitchLogin === "string" && LOGIN_RE.test(entry.twitchLogin);
}

async function loadPublic(app) {
  try {
    const { db, database } = await getDb(app);
    const snap = await db.get(db.ref(database, "streamerOfWeek"));
    const all = snap.exists() && snap.val() && typeof snap.val() === "object" ? snap.val() : {};
    const weeks = Object.keys(all).filter((k) => /^\d{4}-W\d{2}$/.test(k) && validEntry(all[k])).sort().reverse();
    const oldest = shiftWeek(weekKey(), -2);
    const current = weeks[0] && weeks[0] >= oldest ? weeks[0] : null;
    const profiles = await Promise.all(weeks.slice(0, PAST_MAX + 1).map((w) => getProfile(app, all[w].profilUid).catch(() => null)));
    const byWeek = new Map(weeks.slice(0, PAST_MAX + 1).map((w, i) => [w, profiles[i]]));
    if (current && byWeek.get(current)?.username) {
      const entry = all[current];
      winner = {
        week: current,
        entry: { twitchLogin: entry.twitchLogin, grund: typeof entry.grund === "string" ? entry.grund.slice(0, 200) : "", kategorie: typeof entry.kategorie === "string" ? entry.kategorie.slice(0, 120) : "" },
        profile: byWeek.get(current),
      };
    }
    past = weeks.filter((w) => w !== winner?.week && byWeek.get(w)?.username)
      .slice(0, PAST_MAX).map((w) => ({ week: w, profile: byWeek.get(w) }));
    render();
    window.ScrollTrigger?.refresh();
  } catch (err) {
    console.warn("Streamer der Woche konnte nicht geladen werden:", err);
  }
}

let statusRun = 0;
async function loadStatus(app, user) {
  const run = ++statusRun;
  status = { user, app, loading: Boolean(user), hasProfile: false, linked: false, optIn: false, problem: false };
  render();
  if (!user) return;
  const results = await Promise.allSettled([getProfile(app, user.uid), loadLink(app, user.uid), loadOptIn(app, user.uid)]);
  if (run !== statusRun) return; // inzwischen an- oder abgemeldet
  const [profile, link, optIn] = results;
  status.hasProfile = profile.status === "fulfilled" && Boolean(profile.value?.username);
  status.linked = link.status === "fulfilled" && Boolean(link.value);
  status.optIn = optIn.status === "fulfilled" && optIn.value === true;
  status.problem = results.some((r) => r.status === "rejected");
  if (status.problem) console.warn("Stand „Streamer der Woche“ unvollständig (Regeln veröffentlicht?):", results.filter((r) => r.status === "rejected").map((r) => r.reason?.message || r.reason));
  status.loading = false;
  render();
}

let publicStarted = false;
let lastUid;
function onAuth(detail) {
  if (!detail || !detail.app || !section) return;
  if (!publicStarted) { publicStarted = true; loadPublic(detail.app); }
  const uid = detail.user ? detail.user.uid : null;
  if (uid === lastUid) return;
  lastUid = uid;
  loadStatus(detail.app, detail.user || null);
}

if (section) {
  render(); // Event-Karte sofort, auch ohne Datenbank
  setInterval(renderCountdown, 30000); // Minutenanzeige aktuell halten
  document.addEventListener("sge:auth", (e) => onAuth(e.detail));
  // Profil gerade angelegt (Schritt 1): Stand übernehmen, ohne alles neu zu laden
  document.addEventListener("sge:profile", (e) => {
    if (!status.user || status.loading) return;
    status.hasProfile = Boolean(e.detail && e.detail.username);
    render();
  });
  document.addEventListener("sge:language", render);
  if (window.sgeAuth) onAuth(window.sgeAuth);
}

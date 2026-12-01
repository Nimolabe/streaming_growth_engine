// ============================================================
//  Admin-Seite (admin.html): Vorauswahl „Streamer der Woche“
//  Nur für admins/<uid> = true (per Firebase-Konsole gesetzt). Für alle anderen nur ein Hinweis.
//  Liest: profiles, twitchLinks, sotwOptIn, nominations/<woche>, streamerOfWeek/<woche> und
//         twitchStats/<uid> NUR für Mitglieder mit Zustimmung (Datensparsamkeit).
//  Nur Kandidaten mit Zustimmung erscheinen; alle anderen höchstens als Zahl „Ohne Zustimmung“.
//  Schreibt: streamerOfWeek/<woche> = { profilUid, twitchLogin, grund, kategorie, chosenAt }
//  Alle Texte aus Daten per textContent (Bereich mit translate="no").
// ============================================================
import { getDb, profileUrl } from "./social.js";
import { weekKey, shiftWeek, weekNumber } from "./twitch-link.js";
import { shortlist } from "./sotw-core.js";
import { SOTW_CONFIG } from "./sotw-config.js";

window.SGE_I18N?.add({
  "Admin: Streamer der Woche": "Admin: Streamer of the Week",
  "Diese Seite ist nur für Admins.": "This page is for admins only.",
  "Bitte melde dich an.": "Please log in.",
  "Die Admin-Bereiche der Datenbank sind noch nicht freigeschaltet (Regeln veröffentlichen).": "The admin areas of the database are not enabled yet (publish the rules).",
  "Die Daten konnten gerade nicht geladen werden.": "The data could not be loaded right now.",
  "Woche": "Week",
  "KW {n}": "Week {n}",
  "Kandidaten": "Candidates",
  "Glücksspiel ausgeschlossen": "Excluded for gambling",
  "Ohne Zahlen für diese Woche": "Without numbers for this week",
  "Noch keine Kandidaten für diese Woche. Kandidaten brauchen eine Zustimmung im Profil, eine Twitch-Verknüpfung, ein Profil und mindestens einen Tag mit Stream in der Wochenauswertung.": "No candidates for this week yet. Candidates need consent in their profile, a Twitch link, a profile and at least one day streamed in the weekly summary.",
  "Punkte": "points",
  "Tage mit Stream": "Days streamed",
  "Streams": "Streams",
  "Stunden": "Hours",
  "Ø Zuschauer": "Avg. viewers",
  "Höchste Zuschauerzahl": "Peak viewers",
  "Wachstum Ø Zuschauer": "Growth avg. viewers",
  "Regelmäßigkeit": "Consistency",
  "{n} Tage in 4 Wochen": "{n} days in 4 weeks",
  "Kategorie": "Category",
  "Vorschläge": "Nominations",
  "Gründe aus der Community": "Reasons from the community",
  "Punkte im Detail": "Points in detail",
  "Profil vollständig": "Profile complete",
  "Profil unvollständig": "Profile incomplete",
  "Kanal-Link im Profil passt": "Channel link in profile matches",
  "Bitte prüfen: Gehört der Twitch-Kanal wirklich zu diesem Profil?": "Please check: does the Twitch channel really belong to this profile?",
  "Auswählen": "Select",
  "Als Streamer der Woche auswählen": "Select as Streamer of the Week",
  "Begründung (öffentlich, höchstens 200 Zeichen)": "Reason (public, up to 200 characters)",
  "Speichern": "Save",
  "Abbrechen": "Cancel",
  "Bitte gib eine Begründung ein.": "Please enter a reason.",
  "Gespeichert.": "Saved.",
  "Ausgewählt": "Selected",
  "Auswahl entfernen": "Remove selection",
  "Auswahl entfernt.": "Selection removed.",
  "Noch keine Auswahl für diese Woche.": "No selection for this week yet.",
  "Das hat nicht geklappt. Bitte versuch es noch einmal.": "That didn't work. Please try again.",
  "Vorschläge ohne Twitch-Verknüpfung": "Nominations without a Twitch link",
  "Diese Profile wurden vorgeschlagen, haben aber keinen Twitch-Kanal verknüpft und können darum nicht ausgewählt werden.": "These profiles were nominated but have not linked a Twitch channel, so they cannot be selected.",
  "Die Twitch-Verknüpfung ist ohne eigenen Server nicht fälschungssicher. Entscheide selbst und prüfe Kanal und Profil vor der Auswahl.": "Without our own server the Twitch link cannot be fully verified. Decide yourself and check channel and profile before selecting.",
  "Punktzahl": "Score",
  "Regelmäßigkeit {r} %, Wachstum {g} %, Vorschläge {n} %, Ø Zuschauer {v} %": "Consistency {r} %, growth {g} %, nominations {n} %, avg. viewers {v} %",
  "Ersetzt die bisherige Auswahl dieser Woche.": "Replaces this week's current selection.",
  "Ohne Zustimmung": "Without consent",
  "Ohne Zustimmung im Profil ist keine Auswahl möglich.": "Selection is not possible without consent in the profile.",
  "Es erscheinen nur Mitglieder, die im Profil zugestimmt haben, als Streamer der Woche infrage zu kommen.": "Only members who agreed in their profile to be considered as Streamer of the Week are shown.",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
const root = document.getElementById("admin-root");
const lang = () => (document.documentElement.lang === "en" ? "en-GB" : "de-DE");
const fmt = (v, d = 0) => Number(v).toLocaleString(lang(), { minimumFractionDigits: d, maximumFractionDigits: d });
const kw = (key) => T("KW {n}").replace("{n}", weekNumber(key));

let app = null;
let me = null;
let isAdmin = false;
let week = shiftWeek(weekKey(), -1);
let data = null;     // { profiles, links, stats, nominations, chosen }
let problem = null;  // Text oder null
let message = null;  // { text, type }
let openForm = null; // uid mit offenem Auswahl-Formular

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function button(text, cls, onClick) {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function isDenied(err) { return String(err?.code || err?.message || "").toUpperCase().includes("PERMISSION_DENIED"); }

async function checkAdmin() {
  const { db, database } = await getDb(app);
  const snap = await db.get(db.ref(database, `admins/${me.uid}`));
  return snap.exists() && snap.val() === true;
}

async function loadWeek() {
  const { db, database } = await getDb(app);
  const read = async (path) => { const s = await db.get(db.ref(database, path)); return s.exists() ? s.val() : null; };
  const [profiles, links, optIns, nominations, chosen] = await Promise.all([
    read("profiles"), read("twitchLinks"), read("sotwOptIn"), read(`nominations/${week}`), read(`streamerOfWeek/${week}`),
  ]);
  const withConsent = Object.keys(links || {}).filter((uid) => optIns && optIns[uid] && optIns[uid].optIn === true);
  const statList = await Promise.all(withConsent.map((uid) => read(`twitchStats/${uid}`)));
  const stats = Object.fromEntries(withConsent.map((uid, i) => [uid, statList[i] || {}]));
  return { profiles: profiles || {}, links: links || {}, optIns: optIns || {}, stats, nominations: nominations || {}, chosen };
}

async function refresh() {
  problem = null;
  if (!app) return;
  if (!me) { render(); return; }
  try {
    isAdmin = await checkAdmin();
    if (isAdmin) data = await loadWeek();
  } catch (err) {
    console.warn("Admin-Daten konnten nicht geladen werden:", err);
    problem = isDenied(err) ? "Die Admin-Bereiche der Datenbank sind noch nicht freigeschaltet (Regeln veröffentlichen)." : "Die Daten konnten gerade nicht geladen werden.";
  }
  render();
}

function render() {
  root.replaceChildren();
  const h1 = el("h1", "", T("Admin: Streamer der Woche"));
  root.append(h1);
  if (!app) { root.append(el("p", "muted", "…")); return; }
  if (!me) {
    root.append(el("p", "", `${T("Diese Seite ist nur für Admins.")} ${T("Bitte melde dich an.")}`));
    root.append(button(T("Anmelden"), "btn", () => document.getElementById("login-btn")?.click()));
    return;
  }
  if (problem) { root.append(el("p", "admin-message is-error", T(problem))); return; }
  if (!isAdmin) { root.append(el("p", "", T("Diese Seite ist nur für Admins."))); return; }
  if (!data) { root.append(el("p", "muted", "…")); return; }

  // Woche wählen
  const label = el("label", "field admin-week");
  label.append(el("span", "", T("Woche")));
  const select = el("select");
  select.id = "admin-week";
  for (let i = 0; i <= 8; i++) {
    const key = shiftWeek(weekKey(), -i);
    const opt = new Option(`${kw(key)} (${key})`, key);
    select.add(opt);
  }
  select.value = week;
  select.addEventListener("change", async () => { week = select.value; data = null; message = null; openForm = null; render(); await refresh(); });
  label.append(select);
  root.append(label);

  root.append(el("p", "admin-note", T("Es erscheinen nur Mitglieder, die im Profil zugestimmt haben, als Streamer der Woche infrage zu kommen.")));
  root.append(el("p", "admin-note", T("Die Twitch-Verknüpfung ist ohne eigenen Server nicht fälschungssicher. Entscheide selbst und prüfe Kanal und Profil vor der Auswahl.")));
  const w = SOTW_CONFIG.weights;
  const pct = (x) => String(Math.round(x * 100));
  root.append(el("p", "admin-note", `${T("Punktzahl")}: ${T("Regelmäßigkeit {r} %, Wachstum {g} %, Vorschläge {n} %, Ø Zuschauer {v} %").replace("{r}", pct(w.regularity)).replace("{g}", pct(w.growth)).replace("{n}", pct(w.nominations)).replace("{v}", pct(w.viewers))} (js/sotw-config.js)`));

  if (message) {
    const m = el("p", `admin-message is-${message.type}`, T(message.text));
    m.setAttribute("role", "status");
    root.append(m);
  }

  const result = shortlist(week, data);
  root.append(chosenBox(result));

  const facts = el("dl", "admin-facts");
  [[T("Kandidaten"), result.candidates.length], [T("Glücksspiel ausgeschlossen"), result.excludedGambling], [T("Ohne Zahlen für diese Woche"), result.noStats.length], [T("Ohne Zustimmung"), result.withoutConsent]]
    .forEach(([k, v]) => { const d = el("div"); d.append(el("dt", "", k), el("dd", "", fmt(v))); facts.append(d); });
  root.append(facts);

  if (!result.candidates.length) {
    root.append(el("p", "muted", T("Noch keine Kandidaten für diese Woche. Kandidaten brauchen eine Zustimmung im Profil, eine Twitch-Verknüpfung, ein Profil und mindestens einen Tag mit Stream in der Wochenauswertung.")));
  }
  const list = el("ol", "admin-list");
  result.candidates.forEach((c, i) => list.append(candidateCard(c, i + 1)));
  root.append(list);

  if (result.unlinkedNominees.length) {
    const box = el("section", "admin-unlinked");
    box.append(el("h2", "", T("Vorschläge ohne Twitch-Verknüpfung")));
    box.append(el("p", "muted", T("Diese Profile wurden vorgeschlagen, haben aber keinen Twitch-Kanal verknüpft und können darum nicht ausgewählt werden.")));
    const ul = el("ul");
    result.unlinkedNominees.forEach((n) => {
      const li = el("li");
      const a = el("a", "", `@${n.profile.username}`);
      a.href = profileUrl(n.profile.username);
      li.append(a, el("span", "muted", ` · ${T("Vorschläge")}: ${fmt(n.nominations.length)}`));
      const reasons = el("ul", "admin-reasons");
      n.nominations.forEach((x) => reasons.append(el("li", "", x.grund)));
      li.append(reasons);
      ul.append(li);
    });
    box.append(ul);
    root.append(box);
  }
}

function chosenBox() {
  const box = el("section", "admin-chosen");
  box.dataset.admin = "chosen";
  const chosen = data.chosen;
  if (!chosen || !chosen.profilUid) {
    box.append(el("p", "muted", T("Noch keine Auswahl für diese Woche.")));
    return box;
  }
  const p = data.profiles[chosen.profilUid];
  box.append(el("h2", "", `${T("Ausgewählt")} · ${kw(week)}`));
  const line = el("p");
  line.append(el("strong", "", p ? `${p.name} (@${p.username})` : chosen.profilUid), el("span", "", ` · twitch.tv/${chosen.twitchLogin}`));
  box.append(line, el("p", "admin-grund", chosen.grund || ""));
  box.append(button(T("Auswahl entfernen"), "btn btn-small btn-ghost", async () => {
    try {
      const { db, database } = await getDb(app);
      await db.remove(db.ref(database, `streamerOfWeek/${week}`));
      message = { text: "Auswahl entfernt.", type: "success" };
    } catch (err) {
      console.warn(err);
      message = { text: "Das hat nicht geklappt. Bitte versuch es noch einmal.", type: "error" };
    }
    await refresh();
  }));
  return box;
}

function metric(dl, label, value) {
  const d = el("div");
  d.append(el("dt", "", label), el("dd", "", value));
  dl.append(d);
}

function candidateCard(c, rank) {
  const s = c.summary;
  const li = el("li", "admin-card");
  li.dataset.uid = c.uid;
  const head = el("div", "admin-card-head");
  head.append(el("span", "admin-rank", `#${rank}`));
  const who = el("div", "admin-who");
  const name = el("a", "admin-name", c.profile.name || c.profile.username);
  name.href = profileUrl(c.profile.username);
  const tw = el("a", "admin-twitch", `twitch.tv/${c.link.login}`);
  tw.href = `https://www.twitch.tv/${encodeURIComponent(c.link.login)}`;
  tw.target = "_blank";
  tw.rel = "noopener nofollow";
  who.append(name, el("span", "muted", ` @${c.profile.username}`), el("br"), tw);
  head.append(who, el("span", "admin-score", `${fmt(c.score, 1)} ${T("Punkte")}`));
  li.append(head);

  const flags = el("p", "admin-flags");
  flags.append(el("span", c.complete ? "is-good" : "is-warn", T(c.complete ? "Profil vollständig" : "Profil unvollständig")));
  const channel = String(c.profile.channel || "").toLowerCase();
  const matches = channel.replace(/\/+$/, "").endsWith(`twitch.tv/${c.link.login}`);
  flags.append(el("span", matches ? "is-good" : "is-warn", T(matches ? "Kanal-Link im Profil passt" : "Bitte prüfen: Gehört der Twitch-Kanal wirklich zu diesem Profil?")));
  li.append(flags);

  const dl = el("dl", "admin-metrics");
  metric(dl, T("Tage mit Stream"), fmt(s.daysStreamed || 0));
  metric(dl, T("Streams"), fmt(s.streams || 0));
  metric(dl, T("Stunden"), fmt(s.hours || 0, 1));
  metric(dl, T("Ø Zuschauer"), typeof s.avgViewers === "number" ? fmt(s.avgViewers, 1) : "–");
  metric(dl, T("Höchste Zuschauerzahl"), typeof s.maxViewers === "number" ? fmt(s.maxViewers) : "–");
  metric(dl, T("Wachstum Ø Zuschauer"), typeof s.growthPct === "number" ? `${s.growthPct > 0 ? "+" : ""}${fmt(s.growthPct, 1)} %` : "–");
  metric(dl, T("Regelmäßigkeit"), T("{n} Tage in 4 Wochen").replace("{n}", fmt(s.regularity || 0)));
  metric(dl, T("Kategorie"), s.topCategory && s.topCategory.name ? String(s.topCategory.name) : "–");
  metric(dl, T("Vorschläge"), fmt(c.nominations.length));
  li.append(dl);

  const details = el("details", "admin-details");
  details.append(el("summary", "", T("Punkte im Detail")));
  const w = SOTW_CONFIG.weights;
  const ul = el("ul");
  [["Regelmäßigkeit", "regularity"], ["Wachstum Ø Zuschauer", "growth"], ["Vorschläge", "nominations"], ["Ø Zuschauer", "viewers"]].forEach(([label, key]) => {
    ul.append(el("li", "", `${T(label)}: ${fmt(c.parts[key], 2)} × ${Math.round(w[key] * 100)} % = ${fmt(c.parts[key] * w[key] * 100, 1)}`));
  });
  details.append(ul);
  li.append(details);

  if (c.nominations.length) {
    li.append(el("h3", "", T("Gründe aus der Community")));
    const reasons = el("ul", "admin-reasons");
    c.nominations.forEach((n) => {
      const from = data.profiles[n.from];
      const item = el("li", "", n.grund);
      if (from && from.username) item.append(el("span", "muted", ` – @${from.username}`));
      reasons.append(item);
    });
    li.append(reasons);
  }

  if (openForm === c.uid) li.append(selectForm(c));
  else li.append(button(T("Als Streamer der Woche auswählen"), "btn btn-small", () => { openForm = c.uid; message = null; render(); document.getElementById("admin-grund")?.focus(); }));
  return li;
}

function selectForm(c) {
  const form = el("form", "admin-form");
  form.noValidate = true;
  const g = el("label", "field");
  g.append(el("span", "", T("Begründung (öffentlich, höchstens 200 Zeichen)")));
  const grund = el("textarea");
  grund.id = "admin-grund";
  grund.maxLength = 200;
  grund.rows = 3;
  g.append(grund);
  const k = el("label", "field");
  k.append(el("span", "", T("Kategorie")));
  const kat = el("input");
  kat.id = "admin-kategorie";
  kat.maxLength = 120;
  kat.value = c.summary.topCategory && c.summary.topCategory.name ? String(c.summary.topCategory.name).slice(0, 120) : "";
  k.append(kat);
  const err = el("p", "admin-message is-error");
  err.hidden = true;
  const actions = el("div", "admin-actions");
  const save = el("button", "btn btn-small", T("Speichern"));
  save.type = "submit";
  actions.append(save, button(T("Abbrechen"), "btn btn-small btn-ghost", () => { openForm = null; render(); }));
  form.append(g, k, err);
  if (data.chosen && data.chosen.profilUid) form.append(el("p", "muted", T("Ersetzt die bisherige Auswahl dieser Woche.")));
  form.append(actions);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = grund.value.trim().slice(0, 200);
    if (!(data.optIns && data.optIns[c.uid] && data.optIns[c.uid].optIn === true)) { err.textContent = T("Ohne Zustimmung im Profil ist keine Auswahl möglich."); err.hidden = false; return; }
    if (!text) { err.textContent = T("Bitte gib eine Begründung ein."); err.hidden = false; return; }
    save.disabled = true;
    try {
      const { db, database } = await getDb(app);
      const entry = { profilUid: c.uid, twitchLogin: c.link.login, grund: text, chosenAt: db.serverTimestamp() };
      const category = kat.value.trim().slice(0, 120);
      if (category) entry.kategorie = category;
      await db.set(db.ref(database, `streamerOfWeek/${week}`), entry);
      message = { text: "Gespeichert.", type: "success" };
      openForm = null;
      await refresh();
    } catch (error) {
      console.warn(error);
      err.textContent = T("Das hat nicht geklappt. Bitte versuch es noch einmal.");
      err.hidden = false;
      save.disabled = false;
    }
  });
  return form;
}

function onAuth(detail) {
  if (!detail || !detail.app) return;
  const before = me && me.uid;
  app = detail.app;
  me = detail.user || null;
  if (before !== (me && me.uid) || !data) { isAdmin = false; data = null; refresh(); }
}
document.addEventListener("sge:auth", (e) => onAuth(e.detail));
document.addEventListener("sge:language", () => render());
if (window.sgeAuth) onAuth(window.sgeAuth);
render();

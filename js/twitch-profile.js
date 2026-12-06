// ============================================================
//  Profilseite: Bereich „Twitch“ (nur im eigenen Profil)
//  – Verknüpfen mit Einwilligung, Verknüpfung lösen
//  – Karte „Deine Woche auf Twitch“ mit den Kennzahlen aus twitchStats/<uid>
//  Alle Texte aus Daten per textContent, Bereich mit translate="no" (Fallstrick 17).
// ============================================================
import {
  isConfigured, startLink, finishLink, loadLink, loadStats, unlink, errorCode,
  hasPendingRedirect, weekKey, shiftWeek, weekNumber,
} from "./twitch-link.js";
import { privacyLink } from "./sotw-optin.js";

window.SGE_I18N?.add({
  "Twitch": "Twitch",
  "Mit Twitch verknüpfen": "Link with Twitch",
  "Verknüpfe deinen Twitch-Kanal, um jede Woche deine Zahlen zu sehen.": "Link your Twitch channel to see your numbers every week.",
  "Wenn du deinen Twitch-Kanal verknüpfst, erfassen wir automatisch öffentliche Zahlen deines Kanals:": "If you link your Twitch channel, we automatically record public numbers of your channel:",
  "alle 15 Minuten: ob du live bist, wie viele Zuschauer gerade zusehen und in welcher Kategorie du streamst": "every 15 minutes: whether you are live, how many viewers are watching and which category you stream",
  "einmal pro Woche: Anzahl, Tage und Stunden deiner Streams aus deinen öffentlichen VODs": "once a week: number, days and hours of your streams from your public VODs",
  "Daraus berechnen wir deine Wochenzahlen. Sie sind nur für dich und die Admins sichtbar. Wir nutzen sie, um dir deine Entwicklung zu zeigen und – nur wenn du dem unten eigens zustimmst – für die Vorauswahl zum „Streamer der Woche“.": "From this we calculate your weekly numbers. Only you and the admins can see them. We use them to show you how you are doing and – only if you agree separately below – for the “Streamer of the Week” shortlist.",
  "Wir speichern keine Chats, keine Videos, kein Passwort und kein Twitch-Token. Zahlen älter als 8 Wochen löschen wir.": "We store no chats, no videos, no password and no Twitch token. Numbers older than 8 weeks are deleted.",
  "Du kannst die Verknüpfung jederzeit lösen. Dann löschen wir sie und alle gesammelten Zahlen.": "You can unlink at any time. We then delete the link and all collected numbers.",
  "Ohne eigenen Server können wir nicht ganz sicher prüfen, dass der Kanal wirklich dir gehört. Admins prüfen das vor jeder Auswahl selbst.": "Without our own server we cannot fully verify that the channel really belongs to you. Admins check this themselves before every selection.",
  "Ich bin einverstanden.": "I agree.",
  "Weiter zu Twitch": "Continue to Twitch",
  "Abbrechen": "Cancel",
  "Verknüpft mit": "Linked with",
  "Verknüpfung lösen": "Unlink",
  "Wirklich lösen? Dabei werden alle gesammelten Zahlen gelöscht.": "Really unlink? All collected numbers will be deleted.",
  "Ja, lösen und löschen": "Yes, unlink and delete",
  "Die Verknüpfung ist gelöst, alle Zahlen sind gelöscht.": "Unlinked. All numbers have been deleted.",
  "Verknüpft. Die erste Stichprobe kommt in den nächsten 15 Minuten.": "Linked. The first sample will arrive within the next 15 minutes.",
  "Du hast die Verknüpfung bei Twitch abgebrochen.": "You cancelled linking on Twitch.",
  "Die Antwort von Twitch passte nicht zu deiner Anfrage. Bitte starte die Verknüpfung noch einmal.": "The answer from Twitch did not match your request. Please start linking again.",
  "Twitch hat gerade nicht geantwortet. Bitte versuch es noch einmal.": "Twitch did not respond. Please try again.",
  "Die Twitch-Verknüpfung wird gerade eingerichtet. Bitte versuch es später noch einmal.": "Twitch linking is being set up. Please try again later.",
  "Die Twitch-Verknüpfung ist noch nicht eingerichtet.": "Twitch linking has not been set up yet.",
  "Keine Verbindung. Prüfe dein Internet.": "No connection. Check your internet.",
  "Das hat nicht geklappt. Bitte versuch es noch einmal.": "That didn't work. Please try again.",
  "Deine Woche auf Twitch": "Your week on Twitch",
  "KW {n}": "Week {n}",
  "abgeschlossen": "completed",
  "Diese Woche bisher": "This week so far",
  "Tage mit Stream": "Days streamed",
  "Streams": "Streams",
  "Stunden": "Hours",
  "Ø Zuschauer": "Avg. viewers",
  "Höchste Zuschauerzahl": "Peak viewers",
  "Wachstum Ø Zuschauer": "Growth avg. viewers",
  "Regelmäßigkeit": "Consistency",
  "{n} Tage in 4 Wochen": "{n} days in 4 weeks",
  "Meistgestreamte Kategorie": "Most streamed category",
  "gegenüber den Vorwochen": "compared with previous weeks",
  "Noch keine Vorwochen zum Vergleich": "No previous weeks to compare yet",
  "Noch keine Zahlen. Die erste Stichprobe kommt innerhalb von 15 Minuten, die Wochenauswertung jeden Montag.": "No numbers yet. The first sample arrives within 15 minutes, the weekly summary every Monday.",
  "Noch keine Wochenauswertung. Sie kommt jeden Montag für die Woche davor.": "No weekly summary yet. It arrives every Monday for the previous week.",
  "Ø und höchste Zuschauer stammen aus Stichproben alle 15 Minuten. Follower-Zahlen fehlen bewusst: Twitch gibt sie nur mit zusätzlichen Berechtigungen deines Kontos heraus.": "Average and peak viewers come from samples every 15 minutes. Follower numbers are left out on purpose: Twitch only provides them with extra permissions on your account.",
  "Überwiegend Glücksspiel-Kategorien: Glücksspiel wird von der Streaming Growth Engine nicht unterstützt.": "Mostly gambling categories: gambling is not supported by the Streaming Growth Engine.",
  "Deine Zahlen können gerade nicht geladen werden.": "Your numbers cannot be loaded right now.",
});

const T = (s) => (window.SGE_I18N ? window.SGE_I18N.t(s) : s);
const lang = () => (document.documentElement.lang === "en" ? "en-GB" : "de-DE");
const num = (v, digits = 0) => Number(v).toLocaleString(lang(), { minimumFractionDigits: digits, maximumFractionDigits: digits });

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

const MESSAGES = {
  denied: "Du hast die Verknüpfung bei Twitch abgebrochen.",
  state: "Die Antwort von Twitch passte nicht zu deiner Anfrage. Bitte starte die Verknüpfung noch einmal.",
  twitch: "Twitch hat gerade nicht geantwortet. Bitte versuch es noch einmal.",
  invalid: "Twitch hat gerade nicht geantwortet. Bitte versuch es noch einmal.",
  PERMISSION_DENIED: "Die Twitch-Verknüpfung wird gerade eingerichtet. Bitte versuch es später noch einmal.",
  network: "Keine Verbindung. Prüfe dein Internet.",
  error: "Das hat nicht geklappt. Bitte versuch es noch einmal.",
};

// Zustand über Neu-Zeichnen (Sprache) hinweg
let ctx = null; // { app, user, link, stats, problem, message, messageType, consent, confirm }
let block = null;

/** Fügt den Twitch-Bereich vor `before` ein (eigenes Profil). */
export async function showTwitch(app, user, before) {
  block = el("section", "profile-block twitch-block");
  block.id = "twitch-block";
  block.setAttribute("translate", "no");
  block.setAttribute("aria-labelledby", "twitch-title");
  before.before(block);
  const keepMessage = ctx && ctx.user?.uid === user.uid ? { message: ctx.message, messageType: ctx.messageType } : {};
  ctx = { app, user, link: null, stats: null, problem: null, loading: true, ...keepMessage };
  render();

  if (hasPendingRedirect()) {
    const result = await finishLink(app, user);
    if (result) {
      ctx.message = result.ok ? "Verknüpft. Die erste Stichprobe kommt in den nächsten 15 Minuten." : MESSAGES[result.code] || MESSAGES.error;
      ctx.messageType = result.ok ? "success" : "error";
    }
  }
  try {
    ctx.link = await loadLink(app, user.uid);
    ctx.stats = ctx.link ? await loadStats(app, user.uid).catch(() => null) : null;
  } catch (err) {
    console.warn("Twitch-Verknüpfung konnte nicht geladen werden (Regeln veröffentlicht?):", err);
    ctx.problem = errorCode(err);
  }
  ctx.loading = false;
  render();
  announce();
}

/** Teilt anderen Bereichen (Karte „Streamer der Woche“) den Stand der Verknüpfung mit. */
function announce() {
  if (ctx && !ctx.problem) document.dispatchEvent(new CustomEvent("sge:twitch-link", { detail: { linked: Boolean(ctx.link) } }));
}

function render() {
  if (!block || !block.isConnected || !ctx) return;
  block.replaceChildren();
  const title = el("h2", "", T("Twitch"));
  title.id = "twitch-title";
  block.append(title);

  if (ctx.message) {
    const msg = el("p", `twitch-message is-${ctx.messageType || "info"}`, T(ctx.message));
    msg.setAttribute("role", "status");
    block.append(msg);
  }
  if (ctx.loading) {
    block.append(el("p", "muted", "…"));
    return;
  }
  if (ctx.problem) {
    block.append(el("p", "muted", T(ctx.problem === "PERMISSION_DENIED" ? MESSAGES.PERMISSION_DENIED : MESSAGES[ctx.problem] || MESSAGES.error)));
    return;
  }
  if (ctx.link) renderLinked();
  else renderUnlinked();
}

function renderUnlinked() {
  if (!isConfigured) {
    block.append(el("p", "muted", T("Die Twitch-Verknüpfung ist noch nicht eingerichtet.")));
    return;
  }
  if (!ctx.consent) {
    block.append(el("p", "muted", T("Verknüpfe deinen Twitch-Kanal, um jede Woche deine Zahlen zu sehen.")));
    const btn = el("button", "btn btn-small btn-twitch", T("Mit Twitch verknüpfen"));
    btn.type = "button";
    btn.dataset.twitch = "open-consent";
    btn.addEventListener("click", () => { ctx.consent = true; ctx.message = null; render(); block.querySelector("[data-twitch=consent-check]")?.focus(); });
    block.append(btn);
    return;
  }
  const box = el("div", "twitch-consent");
  box.append(el("p", "", T("Wenn du deinen Twitch-Kanal verknüpfst, erfassen wir automatisch öffentliche Zahlen deines Kanals:")));
  const list = el("ul");
  list.append(
    el("li", "", T("alle 15 Minuten: ob du live bist, wie viele Zuschauer gerade zusehen und in welcher Kategorie du streamst")),
    el("li", "", T("einmal pro Woche: Anzahl, Tage und Stunden deiner Streams aus deinen öffentlichen VODs")),
  );
  box.append(list);
  [
    "Daraus berechnen wir deine Wochenzahlen. Sie sind nur für dich und die Admins sichtbar. Wir nutzen sie, um dir deine Entwicklung zu zeigen und – nur wenn du dem unten eigens zustimmst – für die Vorauswahl zum „Streamer der Woche“.",
    "Wir speichern keine Chats, keine Videos, kein Passwort und kein Twitch-Token. Zahlen älter als 8 Wochen löschen wir.",
    "Du kannst die Verknüpfung jederzeit lösen. Dann löschen wir sie und alle gesammelten Zahlen.",
  ].forEach((t) => box.append(el("p", "", T(t))));
  box.append(privacyLink("twitch"));
  box.append(el("p", "twitch-honest", T("Ohne eigenen Server können wir nicht ganz sicher prüfen, dass der Kanal wirklich dir gehört. Admins prüfen das vor jeder Auswahl selbst.")));

  const label = el("label", "twitch-agree");
  const check = el("input");
  check.type = "checkbox";
  check.dataset.twitch = "consent-check";
  label.append(check, el("span", "", T("Ich bin einverstanden.")));
  box.append(label);

  const actions = el("div", "twitch-actions");
  const go = el("button", "btn btn-small btn-twitch", T("Weiter zu Twitch"));
  go.type = "button";
  go.dataset.twitch = "start";
  go.disabled = true;
  check.addEventListener("change", () => { go.disabled = !check.checked; });
  go.addEventListener("click", () => {
    if (!check.checked) return;
    go.disabled = true;
    startLink(ctx.user.uid);
  });
  const cancel = el("button", "btn btn-small btn-ghost", T("Abbrechen"));
  cancel.type = "button";
  cancel.addEventListener("click", () => { ctx.consent = false; render(); });
  actions.append(go, cancel);
  box.append(actions);
  block.append(box);
}

function renderLinked() {
  const link = ctx.link;
  const row = el("p", "twitch-linked");
  const a = el("a", "channel-link", `twitch.tv/${link.login}`);
  a.href = `https://www.twitch.tv/${encodeURIComponent(link.login)}`;
  a.target = "_blank";
  a.rel = "noopener nofollow";
  row.append(el("span", "", `${T("Verknüpft mit")} `), a);
  if (link.displayName && link.displayName.toLowerCase() !== link.login) row.append(el("span", "muted", ` (${link.displayName})`));
  block.append(row);

  block.append(statsCard(ctx.stats));

  const actions = el("div", "twitch-actions");
  if (!ctx.confirm) {
    const btn = el("button", "btn btn-small btn-ghost", T("Verknüpfung lösen"));
    btn.type = "button";
    btn.dataset.twitch = "unlink";
    btn.addEventListener("click", () => { ctx.confirm = true; ctx.message = null; render(); block.querySelector("[data-twitch=unlink-confirm]")?.focus(); });
    actions.append(btn);
  } else {
    actions.append(el("p", "twitch-confirm", T("Wirklich lösen? Dabei werden alle gesammelten Zahlen gelöscht.")));
    const yes = el("button", "btn btn-small", T("Ja, lösen und löschen"));
    yes.type = "button";
    yes.dataset.twitch = "unlink-confirm";
    yes.addEventListener("click", async () => {
      yes.disabled = true;
      try {
        await unlink(ctx.app, ctx.user.uid);
        ctx.link = null;
        announce();
        ctx.stats = null;
        ctx.message = "Die Verknüpfung ist gelöst, alle Zahlen sind gelöscht.";
        ctx.messageType = "success";
      } catch (err) {
        console.warn("Lösen fehlgeschlagen:", err);
        ctx.message = MESSAGES[errorCode(err)] || MESSAGES.error;
        ctx.messageType = "error";
      }
      ctx.confirm = false;
      render();
    });
    const no = el("button", "btn btn-small btn-ghost", T("Abbrechen"));
    no.type = "button";
    no.addEventListener("click", () => { ctx.confirm = false; render(); });
    actions.append(yes, no);
  }
  block.append(actions);
}

function tile(label, value, note) {
  const box = el("div");
  box.append(el("dt", "", label), el("dd", "", value));
  if (note) box.append(el("dd", "twitch-note", note));
  return box;
}

function statsCard(stats) {
  const card = el("div", "twitch-week");
  card.dataset.twitch = "week-card";
  card.append(el("h3", "", T("Deine Woche auf Twitch")));
  if (stats === null) {
    card.append(el("p", "muted", T("Deine Zahlen können gerade nicht geladen werden.")));
    return card;
  }
  const current = weekKey();
  const last = shiftWeek(current, -1);
  const done = stats[last] && typeof stats[last].summary === "object" ? stats[last].summary : null;
  const running = stats[current] && typeof stats[current] === "object" ? stats[current] : null;
  if (!done && !running) {
    card.append(el("p", "muted", T("Noch keine Zahlen. Die erste Stichprobe kommt innerhalb von 15 Minuten, die Wochenauswertung jeden Montag.")));
    return card;
  }
  const kw = (key) => T("KW {n}").replace("{n}", weekNumber(key));

  if (done) {
    card.append(el("h4", "", `${kw(last)} · ${T("abgeschlossen")}`));
    if (done.gambling === true) card.append(el("p", "twitch-message is-error", T("Überwiegend Glücksspiel-Kategorien: Glücksspiel wird von der Streaming Growth Engine nicht unterstützt.")));
    const dl = el("dl", "twitch-stats");
    dl.dataset.twitch = "summary";
    const growth = typeof done.growthPct === "number"
      ? `${done.growthPct > 0 ? "+" : ""}${num(done.growthPct, 1)} %` : "–";
    dl.append(
      tile(T("Tage mit Stream"), num(done.daysStreamed || 0)),
      tile(T("Streams"), num(done.streams || 0)),
      tile(T("Stunden"), num(done.hours || 0, 1)),
      tile(T("Ø Zuschauer"), typeof done.avgViewers === "number" ? num(done.avgViewers, 1) : "–"),
      tile(T("Höchste Zuschauerzahl"), typeof done.maxViewers === "number" ? num(done.maxViewers) : "–"),
      tile(T("Wachstum Ø Zuschauer"), growth, typeof done.growthPct === "number" ? T("gegenüber den Vorwochen") : T("Noch keine Vorwochen zum Vergleich")),
      tile(T("Regelmäßigkeit"), T("{n} Tage in 4 Wochen").replace("{n}", num(done.regularity || 0))),
      tile(T("Meistgestreamte Kategorie"), done.topCategory && done.topCategory.name ? String(done.topCategory.name) : "–"),
    );
    card.append(dl);
  } else {
    card.append(el("p", "muted", T("Noch keine Wochenauswertung. Sie kommt jeden Montag für die Woche davor.")));
  }

  if (running) {
    card.append(el("h4", "", `${T("Diese Woche bisher")} · ${kw(current)}`));
    const live = Number(running.liveSamples) || 0;
    const days = running.days && typeof running.days === "object" ? Object.values(running.days).filter((v) => Number(v) > 0).length : 0;
    const dl = el("dl", "twitch-stats");
    dl.dataset.twitch = "running";
    dl.append(
      tile(T("Tage mit Stream"), num(days)),
      tile(T("Ø Zuschauer"), live ? num((Number(running.viewerSum) || 0) / live, 1) : "–"),
      tile(T("Höchste Zuschauerzahl"), live ? num(Number(running.viewerMax) || 0) : "–"),
    );
    card.append(dl);
  }
  card.append(el("p", "twitch-note", T("Ø und höchste Zuschauer stammen aus Stichproben alle 15 Minuten. Follower-Zahlen fehlen bewusst: Twitch gibt sie nur mit zusätzlichen Berechtigungen deines Kontos heraus.")));
  return card;
}

document.addEventListener("sge:language", render);

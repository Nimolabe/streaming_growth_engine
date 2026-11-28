// Erste Schritte auf der Startseite: Ein Schritt gilt nur als erledigt, wenn man ihn
// selbst abhakt. Nichts wird beim Scrollen oder automatisch abgehakt (Fallstrick:
// dekorative Fortschrittsanzeigen nie automatisch füllen).
// Der Stand liegt im localStorage ("sge-quests"). Ist der Speicher gesperrt
// (privates Fenster, Datenschutz-Einstellungen), gilt er nur bis zum Neuladen.
// Nach jeder Änderung feuert das Ereignis "sge:quests" mit {done, count, total}.
(() => {
  "use strict";
  const KEY = "sge-quests";
  const items = [...document.querySelectorAll(".quests li[data-quest]")];
  if (!items.length) return;
  const countEl = document.querySelector("[data-done]");
  const bar = document.querySelector(".progress-bar span");
  const reset = document.querySelector("[data-quest-reset]");
  const ids = items.map((li) => li.dataset.quest);

  let memory = []; // Rückfall, wenn localStorage nicht geht
  function load() {
    try {
      const raw = localStorage.getItem(KEY);
      if (raw === null) return memory;
      const list = JSON.parse(raw);
      return Array.isArray(list) ? list.filter((id) => ids.includes(id)) : [];
    } catch {
      return memory;
    }
  }
  function save(list) {
    memory = list;
    try {
      if (list.length) localStorage.setItem(KEY, JSON.stringify(list));
      else localStorage.removeItem(KEY);
    } catch {
      /* Kein Speicher: Stand bleibt nur im Arbeitsspeicher */
    }
  }

  let done = new Set(load());

  function render() {
    items.forEach((li) => {
      const on = done.has(li.dataset.quest);
      li.classList.toggle("is-done", on);
      li.querySelector(".quest-check").setAttribute("aria-checked", on ? "true" : "false");
    });
    if (countEl) countEl.textContent = String(done.size);
    if (bar) bar.style.setProperty("--progress", String(done.size / items.length));
    if (reset) reset.hidden = done.size === 0;
    document.dispatchEvent(new CustomEvent("sge:quests", {
      detail: { done: [...done], count: done.size, total: items.length },
    }));
  }

  function toggle(li) {
    const id = li.dataset.quest;
    if (done.has(id)) done.delete(id);
    else done.add(id);
    save(ids.filter((q) => done.has(q)));
    render();
  }

  items.forEach((li) => {
    // <button role="checkbox">: Klick, Leertaste und Enter funktionieren von selbst.
    li.querySelector(".quest-check").addEventListener("click", () => toggle(li));
  });
  if (reset) {
    reset.addEventListener("click", () => {
      done = new Set();
      save([]);
      render();
      items[0].querySelector(".quest-check").focus();
    });
  }
  render();
  window.SGE_QUESTS = { get done() { return [...done]; } }; // für Tests
})();

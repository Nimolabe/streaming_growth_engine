// ============================================================
//  Impressum und Datenschutzerklärung (impressum.html, datenschutz.html)
//  - Füllt die Angaben aus js/legal-config.js ein (immer per textContent, nie als HTML).
//  - Zeigt oben „Angaben werden noch ergänzt“, solange Pflichtangaben Platzhalter sind.
//  - Zeigt die deutsche oder englische Fassung (Abschnitte mit data-legal-lang="de"/"en",
//    beide mit translate="no", damit js/i18n.js dort nichts übersetzt).
// ============================================================
(() => {
  "use strict";
  const PLACEHOLDER = "BITTE_EINTRAGEN";
  const MISSING = { de: "wird noch ergänzt", en: "to be added" };

  const config = () => (window.SGE_LEGAL && typeof window.SGE_LEGAL === "object" ? window.SGE_LEGAL : {});
  const required = () => (Array.isArray(window.SGE_LEGAL_REQUIRED) ? window.SGE_LEGAL_REQUIRED
    : ["anbieter", "strasse", "plzOrt", "land", "email", "redaktionName", "redaktionAnschrift"]);
  const value = (key) => {
    const v = config()[key];
    return typeof v === "string" ? v.trim() : "";
  };
  const isPlaceholder = (key) => {
    const v = value(key);
    return !v || v.toUpperCase().includes(PLACEHOLDER);
  };

  /** Liste der Pflichtangaben, die noch fehlen. */
  function missingFields() { return required().filter(isPlaceholder); }

  const TITLES = { "Impressum": "Legal notice", "Datenschutz": "Privacy policy" };
  const baseTitle = document.title;
  const lang = () => (window.SGE_I18N ? window.SGE_I18N.getLanguage() : "de");

  function fill() {
    const l = lang() === "en" ? "en" : "de";
    document.querySelectorAll("[data-legal]").forEach((el) => {
      const key = el.dataset.legal;
      const optional = el.hasAttribute("data-legal-optional");
      const row = el.closest("[data-legal-row]");
      if (isPlaceholder(key)) {
        if (optional) { if (row) row.hidden = true; el.textContent = ""; return; }
        el.textContent = `[${MISSING[l]}]`;
        el.classList.add("legal-missing-value");
        if (el.tagName === "A") el.removeAttribute("href");
      } else {
        if (row) row.hidden = false;
        el.textContent = value(key);
        el.classList.remove("legal-missing-value");
        if (el.tagName === "A" && key === "email") el.href = `mailto:${value(key)}`;
      }
    });
    const [page, ...rest] = baseTitle.split(" | ");
    document.title = l === "en" && TITLES[page] ? [TITLES[page], ...rest].join(" | ") : baseTitle;
    const banner = document.getElementById("legal-missing");
    if (banner) banner.hidden = missingFields().length === 0;
    document.querySelectorAll("[data-legal-lang]").forEach((el) => {
      el.hidden = el.dataset.legalLang !== l;
    });
  }

  window.SGE_LEGAL_PAGE = { missingFields, refresh: fill };
  document.addEventListener("DOMContentLoaded", fill);
  document.addEventListener("sge:language", fill);
})();

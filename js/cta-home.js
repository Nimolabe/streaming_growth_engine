// Startseite, Abschluss-Bereich „Level 2“: Abgemeldete sehen „Kostenlos registrieren“,
// Angemeldete stattdessen den Weg zum eigenen Profil (Elemente mit data-cta="guest" / "member").
function apply(user) {
  document.querySelectorAll("[data-cta]").forEach((el) => {
    el.hidden = (el.dataset.cta === "member") !== Boolean(user);
  });
}

document.addEventListener("sge:auth", (e) => apply(e.detail?.user));
apply(window.sgeAuth?.user);

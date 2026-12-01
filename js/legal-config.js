// ============================================================
//  Angaben für Impressum und Datenschutzerklärung  –  HIER EINTRAGEN
//
//  Jede Angabe, die noch mit "BITTE_EINTRAGEN" beginnt (oder leer ist, obwohl sie Pflicht ist),
//  gilt als Platzhalter. Solange es Platzhalter gibt, zeigen impressum.html und datenschutz.html
//  oben deutlich den Hinweis „Angaben werden noch ergänzt“.
//
//  Wichtig:
//   - Nur echte Angaben eintragen, nichts erfinden. Die Anschrift muss „ladungsfähig“ sein
//     (Post muss dort zugestellt werden können). Ein Postfach reicht nicht.
//     Statt der Privatadresse geht z. B. eine c/o-Adresse oder ein Impressums-Service,
//     wenn die Post dort wirklich angenommen und weitergeleitet wird.
//   - Die Texte werden als reiner Text angezeigt (kein HTML).
//   - Optionale Angaben (telefon) dürfen leer bleiben ("") – dann erscheinen sie nicht.
//   - Anleitung: Pull Request „Impressum und Datenschutz“ bzw. CLAUDE.md, Abschnitt 9.
// ============================================================
window.SGE_LEGAL = {
  // Wer die Website anbietet (§ 5 DDG). Eine Person oder beide Betreiber, z. B. "Vorname Nachname und Vorname Nachname".
  anbieter: "BITTE_EINTRAGEN: Vor- und Nachname (bei zwei Betreibern beide Namen)",
  // Ladungsfähige Anschrift (keine Postfachadresse)
  strasse: "BITTE_EINTRAGEN: Straße und Hausnummer (ggf. mit c/o)",
  plzOrt: "BITTE_EINTRAGEN: Postleitzahl und Ort",
  land: "BITTE_EINTRAGEN: Land",
  // Schnelle elektronische Kontaktaufnahme (Pflicht)
  email: "BITTE_EINTRAGEN: E-Mail-Adresse",
  // Optional: Telefonnummer ("" = wird nicht angezeigt)
  telefon: "",
  // Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV (Name und Anschrift einer Person)
  redaktionName: "BITTE_EINTRAGEN: Vor- und Nachname",
  redaktionAnschrift: "BITTE_EINTRAGEN: Anschrift (Straße, PLZ, Ort)",
};

// Pflichtangaben (für den Hinweis „Angaben werden noch ergänzt“). Nicht ändern.
window.SGE_LEGAL_REQUIRED = ["anbieter", "strasse", "plzOrt", "land", "email", "redaktionName", "redaktionAnschrift"];

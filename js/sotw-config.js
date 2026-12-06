// ============================================================
//  Streamer der Woche – Punktzahl der Vorauswahl (HIER einstellen)
//
//  Die Punktzahl hilft den Admins beim Sortieren. Entschieden wird immer von Hand.
//  Jede Kennzahl wird auf 0 … 1 gebracht (normiert), mit ihrem Gewicht multipliziert und
//  aufsummiert → 0 … 100 Punkte. Die Gewichte müssen zusammen 1 ergeben.
//
//  Normierung (prozentual, damit kleine Streamer faire Chancen haben):
//   - regularity:  Tage mit Stream in den letzten 4 Wochen ÷ 28
//   - growth:      Wachstum der Ø Zuschauer in % (gegenüber den Vorwochen), begrenzt auf
//                  growthMin … growthMax und linear auf 0 … 1 gebracht; ohne Vergleich: 0
//                  (Follower-Wachstum gibt es nicht – laut Twitch-Doku nur mit Nutzer-Token)
//   - nominations: Vorschläge aus der Community ÷ meiste Vorschläge der Woche
//   - viewers:     log(1 + Ø Zuschauer) ÷ log(1 + höchster Ø der Vorauswahl)
//                  (logarithmisch: 5 statt 50 Zuschauer sind kein Zehntel der Punkte)
//  Kanäle, die überwiegend Glücksspiel streamen, kommen nie in die Vorauswahl.
// ============================================================
export const SOTW_CONFIG = {
  weights: {
    regularity: 0.35,
    growth: 0.30,
    nominations: 0.20,
    viewers: 0.15,
  },
  regularityDays: 28,
  growthMin: -50,
  growthMax: 100,
};

// ============================================================
//  Nächste Auswahl (Countdown auf der Startseite)
//  Die automatische Wochenauswertung läuft montags um 03:17 UTC (04:17 bzw. 05:17 deutscher
//  Zeit, siehe .github/workflows/twitch-stats.yml); danach wählen die Admins aus. Der Countdown
//  zählt bis Montag 06:00 Uhr deutscher Zeit (Europe/Berlin, Sommer- und Winterzeit).
//  weekday: 1 = Montag … 7 = Sonntag (ISO).
// ============================================================
export const SOTW_SELECTION = {
  weekday: 1,
  hour: 6,
  minute: 0,
  timeZone: "Europe/Berlin",
};

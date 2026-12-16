// ============================================================
//  Twitch-Konfiguration für „Mit Twitch verknüpfen“ (Profilseite)
//
//  Die Client-ID ist NICHT geheim: Twitch schickt sie bei jedem Login sichtbar in der Adresse
//  mit. Das Client-Secret gehört NIE hierher – der Browser braucht es nicht (Implicit Grant
//  Flow), nur der GitHub-Workflow nutzt es als Repo-Secret.
//
//  Redirect-URL: die Profilseite ohne Parameter, z. B.
//    https://nimolabe.github.io/streaming_growth_engine/profil.html
//  Sie muss in der Twitch-Entwicklerkonsole exakt so eingetragen sein (für lokale Tests
//  zusätzlich z. B. http://localhost:8000/profil.html).
//  Zweite Redirect-URL für „Marker setzen“ (js/marker.js, Scope channel:manage:broadcast):
//    https://nimolabe.github.io/streaming_growth_engine/marker.html
//  Leere clientId → die Seite zeigt „noch nicht eingerichtet“ statt eines Knopfs.
// ============================================================
export const twitchConfig = {
  clientId: "kr7wpl0k68jtqild4ynnnmb08daqwz",
};

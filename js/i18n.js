// Country preference and lightweight website localization (German/English MVP).
// No automatic geolocation or IP lookup: country is selected by the user.
(() => {
  "use strict";
  const KEY_COUNTRY = "sge-country";
  const KEY_LANG = "sge-language";
  const DEFAULT_COUNTRY = "DE";
  const countries = [
    ["DE", "Deutschland"], ["AT", "Österreich"], ["CH", "Schweiz / Suisse"],
    ["GB", "United Kingdom"], ["US", "United States"], ["IE", "Ireland"],
    ["FR", "France"], ["ES", "España"], ["IT", "Italia"],
    ["NL", "Nederland"], ["BE", "België / Belgique"], ["PL", "Polska"],
    ["TR", "Türkiye"], ["PT", "Portugal"], ["BR", "Brasil"],
    ["CA", "Canada"], ["AU", "Australia"], ["OTHER", "Anderes Land / Other"]
  ];
  // Countries do not uniquely identify a language. This is only a default suggestion.
  const countryLanguage = { DE:"de", AT:"de", CH:"de", GB:"en", US:"en", IE:"en", CA:"en", AU:"en" };
  const browserLanguage = (navigator.language || "de").toLowerCase().startsWith("de") ? "de" : "en";
  const storedCountry = localStorage.getItem(KEY_COUNTRY);
  let country = storedCountry || DEFAULT_COUNTRY;
  let manualLanguage = localStorage.getItem(KEY_LANG);
  let language = manualLanguage || (storedCountry ? (countryLanguage[country] || "en") : browserLanguage);
  const english = new Map(Object.entries({
    "Features":"Features", "Setups":"Setups", "Erste Schritte":"Getting started", "Community":"Community",
    "Anmelden":"Log in", "Abmelden":"Log out", "Registrieren":"Sign up", "Kostenlos registrieren":"Sign up for free",
    "Level 1: Dein Stream beginnt":"Level 1: Your streaming journey begins",
    "Vom ersten Stream":"From your first stream", "zur":"to your", "eigenen Community":"own community",
    "Die Streaming Growth Engine hilft neuen Streamern, schneller zu wachsen: mit Guides, Tools und einer Community, die dich pusht.":"Streaming Growth Engine helps new streamers grow with guides, tools, and a supportive community.",
    "Quest starten":"Start your journey", "Mehr erfahren":"Learn more", "Kostenlos":"Free",
    "Auf Deutsch":"Available in English", "Neue Tools":"New tools",
    "Dein":"Your", "Loadout":"Loadout", "Stream-Setup":"Streaming setup", "Wachstum":"Growth", "Tools":"Tools",
    "Finde das beste Setup für dein Budget und schau dir an, womit andere streamen.":"Find the best setup for your budget and see what other streamers use.",
    "Zum Setup-Finder →":"Explore setup finder →", "Zu den Guides →":"Read the guides →", "Guides":"Guides",
    "Guides für deinen":"Guides for your", "Stream-Start":"streaming start",
    "Kurz, ehrlich und ohne Fachchinesisch: alles, was du für deine ersten Streams wissen musst.":"Short, honest and jargon-free: everything you need to know for your first streams.",
    "Strategien für mehr Zuschauer: Zeitplan, Titel, Kategorien und Social Media.":"Strategies for more viewers: schedules, titles, categories, and social media.",
    "Hilfreiche Tools und Bots, die dir Arbeit abnehmen.":"Helpful tools and bots that save you time.",
    "Kommt bald.":"Coming soon.",
    "Neu: Clip Hunter":"New: Clip Hunter", "Kein Highlight geht verloren":"Never lose a highlight",
    "Der Clip Hunter erkennt die Highlights deines Streams und macht sie bereit als Clips für TikTok, Shorts und Reels.":"Clip Hunter spots the highlights of your stream and gets them ready as clips for TikTok, Shorts and Reels.",
    "Für die Beta vormerken":"Join the beta waitlist", "Austragen":"Leave waitlist",
    "✓ Du bist vorgemerkt. Wir melden uns, sobald die Beta startet.":"✓ You're on the list. We'll let you know when the beta starts.",
    "Kostenlos. Du brauchst nur einen Account.":"Free. All you need is an account.",
    "Melde dich an – danach wirst du automatisch vorgemerkt.":"Log in – you'll be added to the list automatically.",
    "Du bist ausgetragen.":"You've left the waitlist.", "Keine Verbindung. Prüfe dein Internet.":"No connection. Check your internet.",
    "Die Warteliste wird gerade eingerichtet. Bitte versuch es später noch einmal.":"The waitlist is being set up. Please try again later.",
    "Das hat nicht geklappt. Bitte versuch es noch einmal.":"That didn't work. Please try again.",
    "Vernetze dich mit anderen Streamern, raide euch gegenseitig und wachst zusammen.":"Connect with other streamers, support each other and grow together.",
    "Erste":"First", "Quests":"Quests",
    "Plattform wählen":"Choose a platform", "Twitch, YouTube oder Kick: finde heraus, was zu dir passt.":"Twitch, YouTube or Kick: find what works for you.",
    "Setup einrichten":"Set up your gear", "Streaming-Software installieren und deine erste Szene bauen.":"Install streaming software and create your first scene.",
    "Zeitplan festlegen":"Set a schedule", "Regelmäßigkeit schlägt Länge. Plane feste Stream-Tage.":"Consistency matters more than length. Set regular streaming days.",
    "Dein erster Stream. Der wichtigste Schritt von allen.":"Your first stream. The most important step of all.",
    "Bereit für":"Ready for", "Level 2":"Level 2",
    "Erstelle deinen Account und starte deine Streamer-Reise.":"Create your account and start your streaming journey.",
    "Account erstellen":"Create an account", "Willkommen zurück":"Welcome back",
    "Streamer-Name":"Streamer name", "E-Mail":"Email", "Passwort":"Password",
    "Passwort vergessen?":"Forgot password?", "oder":"or", "Mit Google fortfahren":"Continue with Google",
    "Menü öffnen":"Open menu", "Schließen":"Close",
    "z. B. NightOwlTV":"e.g. NightOwlTV", "du@beispiel.de":"you@example.com",
    "Mindestens 6 Zeichen":"At least 6 characters",
    "Finde dein":"Find your", "perfektes Setup":"perfect setup",
    "Lass dir Setups für dein Budget vorschlagen, schau dir an, womit andere Streamer streamen, und vergleiche Hardware.":"Get setup suggestions for your budget, explore streamer gear and compare hardware.",
    "💶 Budget-Planer":"💶 Budget planner", "⭐ Streamer-Setups":"⭐ Streamer setups", "🧰 Hardware-Katalog":"🧰 Hardware catalog",
    "Dein Budget":"Your budget", "Was willst du streamen?":"What do you want to stream?",
    "Ich spiele auf einer Konsole (PS5, Xbox, Switch)":"I play on a console (PS5, Xbox, Switch)",
    "Das habe ich schon":"I already own", "Ohne PC/Konsole gerechnet. Preise sind Richtwerte.":"Excluding PC/console. Prices are estimates.",
    "💡 Wo zuerst investieren?":"💡 What should you upgrade first?",
    "Mikrofon":"Microphone", "Licht":"Lighting", "Kamera":"Camera", "Komfort":"Comfort",
    "Zuschauer verzeihen schlechtes Bild, aber keinen schlechten Ton.":"Viewers may forgive poor video, but not poor audio.",
    "Eine günstige Webcam mit gutem Licht schlägt eine teure Kamera im Dunkeln.":"A budget webcam with good lighting beats an expensive camera in the dark.",
    "Erst upgraden, wenn Ton und Licht stimmen.":"Upgrade only after audio and lighting are good.",
    "Stream-Controller, Maus und Tastatur machen das Streamen angenehmer, aber nicht besser.":"Controllers, mice and keyboards can make streaming easier, but do not necessarily improve the stream.",
    "Suche":"Search", "Enthält":"Contains", "Alle Bauteile":"All components", "Max. Gesamtpreis":"Maximum total price",
    "Egal":"Any", "★ Nur meine Favoriten":"★ Favorites only",
    "Hinweis: Die Setups unten sind":"Note: The setups below are", "Beispiele":"examples",
    ", um die Funktion zu zeigen. Echte Streamer-Setups ergänzen wir mit Quelle.":", to demonstrate this feature. Real streamer setups will include sources.",
    "Geeignet für":"Suitable for", "Alle Kategorien":"All categories", "Max. Preis:":"Maximum price:",
    "Sortieren":"Sort by", "Beste Bewertung":"Top rated", "Preis aufsteigend":"Price: low to high",
    "Preis absteigend":"Price: high to low", "Preis-Leistung":"Value for money",
    "Name, Spiel oder Produkt …":"Name, game or product …", "Budget-Regler":"Budget slider", "Budget in Euro":"Budget in euros",
    "Land":"Country", "Sprache":"Language", "Sprache der Website":"Website language",
    "Die Sprache wird anhand deines Landes vorgeschlagen. Du kannst sie jederzeit ändern.":"We suggest a language based on your country. You can change it anytime.",
    "Stream-Chat":"Stream chat", "Neuer Follower":"New follower", "Zeitplan":"Schedule",
    "Beispiel einer Stream-Vorschau":"Example of a stream preview", "Weiter scrollen":"Scroll down",
    "Nutzername":"Username", "3–20 Zeichen: Buchstaben, Zahlen und _. Darüber finden dich andere.":"3–20 characters: letters, numbers and _. This is how others find you.", "z. B. nightowl_tv":"e.g. nightowl_tv", "Bitte wähle einen Nutzernamen.":"Please choose a username.", "Der Nutzername muss 3 bis 20 Zeichen lang sein.":"Your username must be 3 to 20 characters long.", "Erlaubt sind nur Buchstaben, Zahlen und Unterstrich (_).":"Only letters, numbers and underscores (_) are allowed.", "Dieser Nutzername ist schon vergeben.":"This username is already taken.", "Speichern hat nicht geklappt. Bitte versuche es noch einmal.":"Saving didn't work. Please try again.", "Wähle deinen Nutzernamen":"Choose your username", "Damit andere dich finden können, braucht jedes Profil einen eigenen Nutzernamen.":"Every profile needs its own username so others can find you.", "3–20 Zeichen: Buchstaben, Zahlen und _":"3–20 characters: letters, numbers and _", "Anzeigename":"Display name", "Profil erstellen":"Create profile", "Später":"Later", "Andere":"Other", "Finde":"Find", "Streamer":"streamers", "Suche nach Nutzernamen oder Namen, schau dir Profile an und folge anderen Streamern.":"Search by username or name, check out profiles and follow other streamers.", "Profile suchen":"Search profiles", "@nutzername oder Name …":"@username or name …", "Neu dabei":"New members", "Wird geladen …":"Loading …", "Noch keine Profile. Sei der Erste!":"No profiles yet. Be the first!", "Profile konnten gerade nicht geladen werden. Lade die Seite neu.":"Profiles couldn't be loaded right now. Please reload the page.", "Suchergebnisse":"Search results", "Suche läuft …":"Searching …", "1 Profil gefunden":"1 profile found", "Profile gefunden":"profiles found", "Kein Profil gefunden für":"No profile found for", "Die Suche hat nicht geklappt. Versuche es noch einmal.":"The search didn't work. Please try again.", "Erstelle dein Profil, damit andere dich finden.":"Create your profile so others can find you.", "Angemeldet als":"Signed in as", "Mein Profil":"My profile", "Profil wird geladen …":"Loading profile …", "Profil nicht gefunden":"Profile not found", "Unter diesem Nutzernamen gibt es kein Profil.":"There is no profile with this username.", "Streamer suchen":"Find streamers", "Dein Profil":"Your profile", "Melde dich an, um dein Profil zu sehen und zu bearbeiten.":"Log in to see and edit your profile.", "Noch kein Profil":"No profile yet", "Wähle einen Nutzernamen, damit andere dich finden können.":"Choose a username so others can find you.", "Ups":"Oops", "Das Profil konnte gerade nicht geladen werden. Lade die Seite neu.":"The profile couldn't be loaded right now. Please reload the page.", "Profil bearbeiten":"Edit profile", "Entfolgen":"Unfollow", "Folgen":"Follow", "Link kopieren":"Copy link", "Erzähl anderen, was du streamst – über „Profil bearbeiten“.":"Tell others what you stream – use “Edit profile”.", "Noch keine Beschreibung.":"No description yet.", "Follower":"Followers", "Folgt":"Following", "Plattform":"Platform", "Dabei seit":"Member since", "Lieblingsspiele":"Favorite games", "Kanal":"Channel", "Link kopiert.":"Link copied.", "Das hat nicht geklappt. Versuche es noch einmal.":"That didn't work. Please try again.", "Über dich":"About you", "Was streamst du, wann bist du live?":"What do you stream, when are you live?", "Hauptplattform":"Main platform", "Keine Angabe":"Not specified", "Kanal-Link":"Channel link", "z. B. Valorant, Minecraft, EA FC":"e.g. Valorant, Minecraft, EA FC", "Mit Komma trennen":"Separate with commas", "Speichern":"Save", "Abbrechen":"Cancel", "Das ist dein aktueller Nutzername.":"This is your current username.", "Wird geprüft …":"Checking …", "Nutzername ist frei.":"Username is available.", "Bitte gib einen Anzeigenamen ein.":"Please enter a display name.", "Der Kanal-Link muss mit https:// beginnen.":"The channel link must start with https://.", "Profil gespeichert.":"Profile saved.", "Bitte gib einen Streamer-Namen ein.":"Please enter a streamer name.",
    "Dein Stream-Look in":"Your stream look in", "fünf Minuten":"five minutes", "Wähle Stil, Farbe und Texte – und hol dir alle vier Szenen fertig für OBS. Kostenlos und ohne Anmeldung.":"Pick a style, color and texts – and get all four scenes ready for OBS. Free, no account needed.", "1. Stil":"1. Style", "Kräftig":"Bold", "2. Farbe":"2. Color", "Eigene Farbe":"Custom color", "3. Name und Texte":"3. Name and texts", "Dein Kanalname":"Your channel name", "Text „Startet gleich“":"“Starting soon” text", "Text „Pause“":"“Be right back” text", "Text „Ende“":"“Ending” text", "Nächster Stream (auf „Ende“)":"Next stream (on “Ending”)", "Sprache der Szenen":"Scene language", "4. Socials (optional)":"4. Socials (optional)", "Startet gleich":"Starting soon", "Pause":"Be right back", "Ende":"Ending", "Dein Spiel":"Your game", "Vorschau in echt: 1920 × 1080. In der Live-Szene liegen Spiel und Webcam in OBS unter dem Overlay.":"Actual size: 1920 × 1080. In the live scene, OBS places your game and webcam underneath the overlay.", "In OBS übernehmen":"Add to OBS", "Szenensammlung für dein System herunterladen:":"Download the scene collection for your system:", "Szenensammlung herunterladen":"Download scene collection", "In OBS: Szenensammlung → Importieren, Datei auswählen, „Importieren“ klicken und die neue Sammlung danach im Menü „Szenensammlung“ auswählen.":"In OBS: Scene Collection → Import, choose the file, click “Import”, then select the new collection in the “Scene Collection” menu.", "Einstellungen → Video → Basis-(Leinwand-)Auflösung auf 1920 × 1080 stellen (die Ausgabe darf kleiner sein).":"Set Settings → Video → Base (Canvas) Resolution to 1920 × 1080 (the output may be smaller).", "Nur die Links (für Szenen, die du schon hast)":"Links only (for scenes you already have)", "In OBS als Browser-Quelle hinzufügen, Breite 1920, Höhe 1080, ganz nach oben in der Quellenliste.":"Add as a Browser source in OBS, width 1920, height 1080, at the very top of the source list.", "Link zu diesem Design kopieren":"Copy link to this design", "Kopieren":"Copy", "Kopiert ✓":"Copied ✓", "Kopieren nicht möglich – bitte manuell markieren.":"Copying failed – please select it manually.", "Windows: In der Szene „Live“ bei „Spielaufnahme“ und „Webcam“ per Doppelklick dein Spiel und deine Kamera auswählen.":"Windows: in the “Live” scene, double-click “Game Capture” and “Webcam” to pick your game and camera.", "macOS/Linux: In der Szene „Live“ deine Spiel- oder Bildschirmaufnahme und die Webcam hinzufügen und unter das Overlay ziehen.":"macOS/Linux: in the “Live” scene, add your game or screen capture and your webcam, and drag them below the overlay.", "Hilfreiche Tools, die dir Arbeit abnehmen – zum Start ein Layout-Baukasten für deine OBS-Szenen.":"Helpful tools that save you time – starting with a layout builder for your OBS scenes.", "Zum Layout-Baukasten →":"Open the layout builder →",
    "Im Profil zeigen":"Show on my profile", "Im Profil aktualisieren":"Update on my profile", "Aus dem Profil entfernen":"Remove from my profile", "Melde dich an, um dein Layout im Profil zu zeigen.":"Log in to show your layout on your profile.", "Gespeichert ✓ – andere sehen dein Layout jetzt in deinem Profil.":"Saved ✓ – others can now see your layout on your profile.", "Dein Layout ist in deinem Profil sichtbar.":"Your layout is visible on your profile.", "Entfernt.":"Removed.", "Zum Profil →":"Go to profile →", "Das Teilen im Profil wird gerade eingerichtet. Bitte versuch es später noch einmal.":"Profile sharing is being set up. Please try again later.", "Die Texte sind zu lang für das Profil. Bitte kürzen.":"Your texts are too long for the profile. Please shorten them.", "Speichern fehlgeschlagen. Bitte versuch es noch einmal.":"Saving failed. Please try again.", "Stream-Layout":"Stream layout", "Vorschau des Stream-Layouts":"Stream layout preview", "Design übernehmen":"Use this design", "Im Baukasten bearbeiten":"Edit in layout builder", "Vorschau der Szene":"Scene preview", "5. Facecam-Position":"5. Facecam position", "Wo deine Webcam in der Live-Szene sitzt.":"Where your webcam sits in the live scene.", "Oben links":"Top left", "Oben rechts":"Top right", "Unten links":"Bottom left", "Unten rechts":"Bottom right", "Facecam-Rahmen":"Facecam frame", "Farbig":"Colored", "Schlicht":"Plain", "Socials am Rahmen":"Socials on the frame", "Nur beim schlichten Rahmen.":"Only with the plain frame.", "Logos anzeigen":"Show logos", "Facecam-Größe":"Facecam size", "Klein":"Small", "Mittel":"Medium", "Groß":"Large", "Eigene Logos (optional)":"Your own logos (optional)", "Lade nur Bilder hoch, die du verwenden darfst, z. B. die offiziellen Logos von den Markenseiten der Plattformen. Du bist für hochgeladene Bilder selbst verantwortlich. Twitch, YouTube, Instagram, TikTok und X sind Marken ihrer jeweiligen Inhaber; diese Seite ist nicht mit ihnen verbunden.":"Only upload images you are allowed to use, e.g. the official logos from the platforms' brand pages. You are responsible for any images you upload. Twitch, YouTube, Instagram, TikTok and X are trademarks of their respective owners; this site is not affiliated with them.", "Melde dich an, um eigene Logos hochzuladen.":"Log in to upload your own logos.", "Trag zuerst bei den Socials einen Namen ein.":"Enter a name under Socials first.", "Kein Logo":"No logo", "Bild wählen":"Choose image", "Entfernen":"Remove", "Logo gespeichert ✓":"Logo saved ✓", "Logo entfernt.":"Logo removed.", "Nur PNG, SVG oder WebP.":"Only PNG, SVG or WebP.", "Die Datei ist größer als 300 KB.":"The file is larger than 300 KB.", "Bitte eine Version mit transparentem Hintergrund verwenden.":"Please use a version with a transparent background.", "Das Logo ist zu detailreich. Bitte eine einfachere Version verwenden.":"The logo is too detailed. Please use a simpler version.", "Das Bild konnte nicht gelesen werden.":"The image could not be read.", "Das Hochladen wird gerade eingerichtet. Bitte versuch es später noch einmal.":"Uploads are being set up. Please try again later.",
    "Hake eine Quest ab, sobald du sie erledigt hast. Der Stand bleibt nur in diesem Browser gespeichert.":"Tick off a quest once you've done it. Your progress is only saved in this browser.", "Zurücksetzen":"Reset", "Guide: Plattform wählen →":"Guide: Choosing a platform →", "Setup-Finder →":"Setup finder →", "Guide: OBS einrichten →":"Guide: Setting up OBS →", "Guide: Zeitplan →":"Guide: Schedule →", "Guide: Erster Stream →":"Guide: First stream →", "Erledigt: Plattform wählen":"Done: Choose a platform", "Erledigt: Setup einrichten":"Done: Set up your gear", "Erledigt: Zeitplan festlegen":"Done: Set a schedule", "Erledigt: Go Live!":"Done: Go live!", "Im Aufbau":"Just starting", "Die Community startet gerade – noch sind wenige Streamer dabei.":"The community is just starting – only a few streamers have joined so far.", "Zur Community →":"To the community →", "Die Community startet gerade":"The community is just starting", "Die Streaming Growth Engine ist neu, deshalb sind hier erst wenige Streamer dabei. Leg dein Profil an – dann finden dich andere, sobald sie dazukommen.":"Streaming Growth Engine is new, so only a few streamers are here yet. Create your profile – then others can find you as soon as they join.", "Profil anlegen":"Create your profile", "Du bist schon dabei – erzähl anderen Streamern davon.":"You're already in – tell other streamers about it.",
    // Wochenplan (wochenplan.html, js/wochenplan.js)
    "Wochenplan":"Weekly plan", "🗓️ Wochenplan":"🗓️ Weekly plan", "in zwei Minuten":"in two minutes", "Sag uns, was du spielst und wann du Zeit hast. Du bekommst für jeden Stream Uhrzeit, Format, Titel und Tags – kostenlos und ohne Anmeldung.":"Tell us what you play and when you have time. You get the time, format, title and tags for every stream – free and without an account.", "1. Deine Spiele":"1. Your games", "1 bis 5 Spiele oder Twitch-Kategorien, z. B. Minecraft oder Just Chatting.":"1 to 5 games or Twitch categories, e.g. Minecraft or Just Chatting.", "+ Spiel":"+ Game", "2. Wann hast du Zeit?":"2. When do you have time?", "Zeitfenster in deiner Ortszeit. Endet ein Fenster nach Mitternacht, gib einfach die frühere Uhrzeit als Ende an (z. B. 22:00 bis 01:00).":"Time windows in your local time. If a window ends after midnight, just enter the earlier time as the end (e.g. 22:00 to 01:00).", "Schnellauswahl:":"Quick pick:", "Abends unter der Woche":"Weekday evenings", "Wochenende nachmittags":"Weekend afternoons", "+ Zeitfenster":"+ Time window", "3. Deine Woche":"3. Your week", "Stunden pro Woche":"Hours per week", "Die ganze Zeit: Streams plus Vorbereitung, Clips und Wochenrückblick.":"All of your time: streams plus preparation, clips and the weekly review.", "Streams pro Woche":"Streams per week", "Ø Zuschauer":"Avg. viewers", "Aktive Chatter pro Stream":"Active chatters per stream", "Dein Ziel":"Your goal", "Neue Zuschauer finden":"Find new viewers", "Community aufbauen":"Build a community", "Regelmäßig streamen":"Stream regularly", "Erfahrung":"Experience", "Einsteiger":"Beginner", "Fortgeschritten":"Intermediate", "Erfahren":"Experienced", "Mehr Optionen":"More options", "Stimmung der Titel":"Title mood", "Passend zu Spiel und Format":"Matching game and format", "Entspannt":"Chill", "Ehrgeizig":"Ambitious", "Lustig":"Funny", "Woche Nr.":"Week no.", "Zähler in Titeln wie „Tag 3“ laufen weiter.":"Counters in titles like “Day 3” keep counting.", "Rang-Ziel":"Rank goal", "z. B. Platin":"e.g. Platinum", "Aktueller Rang":"Current rank", "z. B. Silber":"e.g. Silver", "Chat-Befehle für die Titel (höchstens 3)":"Chat commands for the titles (up to 3)", "z. B. !discord !insta":"e.g. !discord !insta", "Ich spiele das Spiel zum ersten Mal":"I'm playing the game for the first time", "Ein Mitspieler oder Gast ist dabei":"A teammate or guest is joining", "Wochenplan erstellen":"Create weekly plan", "Alles wird nur in deinem Browser berechnet. Deine letzten Eingaben merkt sich nur dieser Browser.":"Everything is calculated in your browser only. Only this browser remembers your last inputs.", "Spiel":"Game", "z. B. Minecraft":"e.g. Minecraft", "Wochentag":"Weekday", "Von":"From", "Bis":"To", "Tags kopieren":"Copy tags", "Bitte 1 bis 5 Spiele angeben, jeweils 2 bis 80 Zeichen.":"Please enter 1 to 5 games, each 2 to 80 characters.", "Bitte 2 bis 60 Stunden angeben.":"Please enter 2 to 60 hours.", "Bitte 1 bis 7 Streams angeben.":"Please enter 1 to 7 streams.", "Bitte eine ganze Zahl ab 0 angeben.":"Please enter a whole number from 0.", "Bitte eine Woche von 1 bis 520 angeben.":"Please enter a week from 1 to 520.", "Nur Buchstaben, Ziffern, Leerzeichen und +, höchstens 20 Zeichen.":"Letters, digits, spaces and + only, up to 20 characters.", "Bis zu 3 Befehle wie !discord – nur Kleinbuchstaben, Ziffern und _.":"Up to 3 commands like !discord – lowercase letters, digits and _ only.", "Bitte mindestens ein Zeitfenster angeben.":"Please add at least one time window.", "Bitte einen Wochentag wählen.":"Please choose a weekday.", "Bitte Beginn und Ende als Uhrzeit angeben, z. B. 18:00 bis 22:00.":"Please enter start and end as times, e.g. 18:00 to 22:00.", "Beginn und Ende sind gleich – das Zeitfenster braucht eine Dauer.":"Start and end are the same – the window needs a duration.", "Bitte mindestens ein Spiel angeben.":"Please enter at least one game.", "Bitte prüfe die markierten Felder.":"Please check the highlighted fields.", "Der Plan konnte nicht erstellt werden.":"The plan could not be created.", "Da ist etwas schiefgelaufen. Bitte lade die Seite neu.":"Something went wrong. Please reload the page.", "Dein Wochenplan ist fertig":"Your weekly plan is ready", "Stream":"Stream", "Streams":"Streams", "Vorbereitung":"Preparation", "Clip danach":"Clip afterwards", "Hook":"Hook", "Titel-Ideen fürs Kurzvideo:":"Title ideas for the short video:", "Ablauf":"Run of show", "Warum dieser Vorschlag?":"Why this suggestion?", "Woran du es misst":"How you measure it", "Titel":"Title", "Alternativen":"Alternatives", "Tags":"Tags", "Std.":"h", "live":"live", "Link zu diesem Plan":"Link to this plan", "Als Kalender herunterladen":"Download as calendar", "Plan drucken":"Print plan", "Link teilen":"Share link", "Kalender für die Woche ab":"Calendar for the week starting", "heruntergeladen.":"downloaded.", "Link erstellt – bitte manuell kopieren.":"Link created – please copy it manually.", "Hinweise":"Notes", "Wochenrückblick":"Weekly review", "Mini-Serie":"Mini series", "Streamzeit":"Stream time", "Clips":"Clips", "Nicht verplant":"Not planned", "Zeitbudget":"Time budget", "Dein Wochenplan":"Your weekly plan", "Dieser Link ist ungültig oder beschädigt. Du kannst den Plan einfach neu erstellen.":"This link is invalid or damaged. You can simply create the plan again.", "Der Wochenplan konnte nicht geladen werden. Bitte lade die Seite neu.":"The weekly plan could not be loaded. Please reload the page.", "Wochenplan erstellen →":"Create your weekly plan →",
    // Impressum und Datenschutz (Footer aller Seiten, impressum.html, datenschutz.html)
    "Impressum":"Legal notice", "Datenschutz":"Privacy policy", "Rechtliches":"Legal",
    // Startseite: Abschluss-Bereich für angemeldete Nutzer (index.html, js/cta-home.js)
    "Willkommen in":"Welcome to", "Dein Account ist bereit. Vervollständige dein Profil, damit andere Streamer dich finden.":"Your account is ready. Complete your profile so other streamers can find you.", "Zu meinem Profil →":"Go to my profile →",
    // Streamer der Woche als Event (index.html Hero, community.html Banner)
    "Neu: Werde Streamer der Woche":"New: become Streamer of the Week", "Streamer der Woche – mach mit":"Streamer of the Week – join in", "Jede Woche stellen wir einen Streamer aus der Community auf der Startseite vor. So kommst du dafür infrage.":"Every week we feature one streamer from the community on the home page. Here is how you can be chosen.",
    // Community: Datenbank nicht erreichbar (Kleinkram Dezember 2026)
    "Die Community ist gerade nicht erreichbar. Prüfe deine Verbindung oder einen Werbeblocker und versuche es noch einmal.":"The community can't be reached right now. Check your connection or ad blocker and try again.", "Erneut versuchen":"Try again"
  }));
  // Remember original text nodes so switching back is lossless.
  const originals = new WeakMap();
  const originalAttributes = new WeakMap();
  let scanning = false;
  function translateRoot(root = document.body) {
    if (!root || scanning) return;
    scanning = true;
    try {
      const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = w.nextNode())) {
        if (["SCRIPT", "STYLE", "TEXTAREA", "OPTION"].includes(node.parentElement?.tagName)) continue;
        // translate="no": Inhalte aus Daten (z. B. der Wochenplan mit Spielnamen) nie über die Map
        // übersetzen – die Seite setzt diese Texte selbst in der richtigen Sprache.
        if (node.parentElement?.closest('[translate="no"]')) continue;
        if (!originals.has(node)) originals.set(node, node.nodeValue);
        const original = originals.get(node);
        const trimmed = original.trim();
        const value = language === "en" ? english.get(trimmed) : null;
        const result = value === undefined || value === null ? original : original.replace(trimmed, value);
        if (node.nodeValue !== result) node.nodeValue = result;
      }
      root.querySelectorAll?.("[placeholder],[aria-label]").forEach(el => {
        if (!originalAttributes.has(el)) originalAttributes.set(el, {
          placeholder: el.getAttribute("placeholder"), aria: el.getAttribute("aria-label")
        });
        const base = originalAttributes.get(el);
        for (const [attr, val] of [["placeholder",base.placeholder],["aria-label",base.aria]]) {
          const key = attr === "aria" ? "aria-label" : attr;
          if (val !== null) el.setAttribute(key, language === "en" ? english.get(val) || val : val);
        }
      });
      document.documentElement.lang = language;
      document.querySelectorAll("[data-sge-language]").forEach(el => { if (el.value !== language) el.value = language; });
    } finally { scanning = false; }
  }
  function setLanguage(next, manual = true) {
    if (!["de", "en"].includes(next)) return;
    language = next;
    if (manual) { manualLanguage = next; localStorage.setItem(KEY_LANG, next); }
    translateRoot();
    document.dispatchEvent(new CustomEvent("sge:language", {detail:{language}}));
  }
  function setCountry(next) {
    country = next;
    localStorage.setItem(KEY_COUNTRY, next);
    if (!manualLanguage) setLanguage(countryLanguage[next] || "en", false);
  }
  function init() {
    const navs = document.querySelectorAll(".nav-links");
    navs.forEach(nav => {
      const wrap = document.createElement("label");
      wrap.className = "sge-language-switch";
      wrap.innerHTML = '<span class="sr-only">Sprache der Website</span><select data-sge-language aria-label="Sprache der Website"><option value="de">Deutsch</option><option value="en">English</option></select>';
      nav.insertBefore(wrap, nav.querySelector("#login-btn"));
      wrap.querySelector("select").addEventListener("change", e => setLanguage(e.target.value));
    });
    document.querySelectorAll("#name-field").forEach(field => {
      const countryField = document.createElement("label");
      countryField.className = "field sge-country-field";
      countryField.hidden = true;
      countryField.innerHTML = '<span>Land</span><select id="sge-country" autocomplete="country" required></select>';
      field.insertAdjacentElement("afterend", countryField);
      const selector = countryField.querySelector("select");
      countries.forEach(([code, name]) => selector.add(new Option(name, code)));
      selector.value = country;
      selector.addEventListener("change", e => setCountry(e.target.value));
      const langField = document.createElement("label");
      langField.className = "field sge-registration-language";
      langField.hidden = true;
      langField.innerHTML = '<span>Sprache</span><select id="sge-registration-language"><option value="de">Deutsch</option><option value="en">English</option></select><small class="sge-field-hint">Die Sprache wird anhand deines Landes vorgeschlagen. Du kannst sie jederzeit ändern.</small>';
      countryField.insertAdjacentElement("afterend", langField);
      langField.querySelector("select").value = language;
      langField.querySelector("select").addEventListener("change", e => setLanguage(e.target.value));
    });
    document.querySelectorAll("[data-tab]").forEach(tab => tab.addEventListener("click", () => {
      const reg = tab.dataset.tab === "register";
      document.querySelectorAll(".sge-country-field,.sge-registration-language").forEach(el => { el.hidden = !reg; });
    }));
    document.querySelectorAll("[data-open-auth]").forEach(btn => btn.addEventListener("click", () => {
      const reg = btn.dataset.openAuth === "register";
      document.querySelectorAll(".sge-country-field,.sge-registration-language").forEach(el => { el.hidden = !reg; });
      document.querySelectorAll("#sge-country").forEach(el => el.value = country);
    }));
    const observer = new MutationObserver(() => translateRoot());
    observer.observe(document.body, {subtree:true, childList:true});
    translateRoot();
  }
  document.addEventListener("DOMContentLoaded", init);
  // Die Seiten laden i18n.js am Ende von <body>: Der Inhalt darüber ist schon da. Gleich übersetzen,
  // nicht erst bei DOMContentLoaded (das wartet auf Modul-Skripte) – sonst zeichnet der Browser
  // erst Deutsch und springt dann auf Englisch (Layout-Verschiebung, Lighthouse „CLS“).
  if (document.body) translateRoot();
  // Startseite: Der Einstieg wartet auf die richtige Sprache (index.html, „intro-ready“).
  window.__sgeI18nDone = true;
  if (window.__sgeIntroCheck) window.__sgeIntroCheck();
  // Seiten können eigene Übersetzungen anmelden (z. B. setups-i18n.js), statt alles hier zu sammeln.
  function add(entries) {
    Object.entries(entries || {}).forEach(([de, en]) => english.set(de, en));
    if (document.body) translateRoot();
  // Startseite: Der Einstieg wartet auf die richtige Sprache (index.html, „intro-ready“).
  window.__sgeI18nDone = true;
  if (window.__sgeIntroCheck) window.__sgeIntroCheck();
  }
  window.SGE_I18N = { t: key => language === "en" ? (english.get(key) || key) : key, add, setLanguage, getLanguage: () => language, getCountry: () => country, setCountry, refresh: translateRoot };
})();

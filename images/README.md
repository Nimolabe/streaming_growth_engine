# Bilder der Website

Seit dem Redesign im iOS-Stil (seriös, matte Farben) zeigt die Website **keine Fotos** mehr.
Die Startseite nutzt eigene Linien-Symbole (SVG direkt im HTML) und eine Beispielansicht aus
HTML/CSS. Die früheren Gaming-Fotos von Unsplash wurden dabei entfernt.

Falls wieder Bilder dazukommen:

- selbst gehostet in diesem Ordner, keine Bilder von fremden Servern (keine IP-Übertragung)
- als WebP mit einer zweiten Größe von 600 px Breite (`name-600.webp`), eingebunden per `srcset`/`sizes`
- nur mit bekannter Herkunft und passender Lizenz; Herkunft und Lizenz hier eintragen
- keine Marken-Logos (siehe `CLAUDE.md`, Abschnitt 10)

Der Browser-Test `test_homepage_images_are_local` prüft diese Regeln für die Startseite.

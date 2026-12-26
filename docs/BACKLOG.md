# Backlog (ab V0.2)

Ideen und Kandidaten-Arbeiten für die Iterationen nach V0.1. Nicht
committed – Reihenfolge und Umfang erst nach Pilotphase (mit echtem
Homelab-Betrieb).

## Kandidaten

1. **Jahresansicht** (im Lastenheft optional): Kalender-/Jahresübersicht
   abgeschlossener Quests; Daten liegen bereits (`runs` + `xp_ledger`).
2. **Quest-Katalog erweitern:** die 36 Start-Quests sind der kuratierte
   Kern; weitere Sammlungen (Saison, Anlass) als eigene CSV-Profile.
3. **Statistik-Seite:** Ziehungs- vs. Abschlussquote, häufigste Themen,
   Pilotquote-Auswertung (`first_start_ordinal` ist bereits erfasst).
4. **Mehrsprachigkeit?** Aktuell bewusst Deutsch-only (Single-User,
   privat); i18n erst bei echtem Bedarf.
5. **Backup-Automatisierung:** geplanter Cron-Job (sqlite3 `.backup`) +
   Aufbewahrungsfristen; Dokumentationsbaustein fehlt bewusst.
6. **Feinschliff Mobil:** View-Transitions-Feintuning, `safe-area`-Kanten
   für iPhone-Home-Indikator (CSS-Baustein existiert bereits).
7. **Performance:** bei wachsendem Katalog Indizes prüfen (heute:
   `quests.id` PK, Run-Indizes); SQLite-WAL ist für Single-User mehr als
   ausreichend.
8. **E2E-Browserautomatisierung:** Die Breitenprüfungen (360/412/768/1440)
   wurden für V0.1.1 mit temporären Playwright-Skripten durchgeführt
   (siehe docs/TESTING.md → „Browser-QA V0.1.1"). Offen: die Suite
   fest ins Repo/CI überführen (Node/Docker nachrüsten) und um
   Okklusions-/Kontrast-Checks erweitern.

## Bewusst nicht geplant (V0.1)

- Konten/Mehrfachnutzer, Gruppen-Modus.
- Offline-PWA mit Service-Worker (keine Offline-Zusage im Pflichtenheft).
- KI-generierte Quests (der Kern ist der feste, kuratierte Katalog).
- Öffentliche Deployment/Internet-Veröffentlichung.
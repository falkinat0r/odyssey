# Umsetzungsprompt für Codex oder OpenCode

Implementiere Sidequest 2027 V0.1 im aktuellen Repository. Lies zuerst AGENTS.md, 01-Lastenheft.md, 02-Pflichtenheft.md und quests.csv. Respektiere vorhandene Änderungen. Die Hefte definieren Umfang und Abnahme. Dokumentiere Annahmen im README. Arbeite nach einem kurzen Plan direkt bis zum getesteten lokalen Ergebnis.

1. Baue zuerst einen vertikalen Durchstich mit Seed, mobiler Startseite, Ziehen, Starten und Abschließen. Kapsle Auswahl als Funktion mit injizierbarer Zeit und Zufallsquelle. Schreibe pytest-Tests mit kleinen Fixtures.
2. Ergänze Filter, Verlauf, Pausen, Ausblenden, konkurrierende Aktionen und leere Zustände. Setze die minimalistische Gestaltung aus dem Pflichtenheft um. Implementiere L7 bis L11 einschließlich Autosave, XP, Level, sechs Erfolgen, Wetter-Worker und Sonnenfenstern. Prüfe den Betrieb ohne Wetterdaten. Jahresansicht bleibt optional. Zeige den Auftrag ohne Aufklappen.
3. Implementiere CSV-Vorschau, Bestätigung und Export nach Vertrag. Nutze einen echten CSV-Parser. Lege Tests für Fehler und Transaktionen an.
4. Liefere Compose, Dockerfile mit unprivilegiertem Prozess, Healthcheck, .env.example ohne Geheimnisse und README mit Start, privatem Zugriff, Update, Backup, Restore und Rollback. Keine Änderungen am echten Homelab, kein Push oder öffentliches Deployment.
5. Führe die Abnahmetests des Pflichtenhefts soweit lokal möglich aus, inklusive Browserprüfung bei beiden Breiten. Belege Ergebnisse mit Befehlen und tatsächlichen Resultaten. Kennzeichne fehlenden Docker-, Geräte- oder Tailnet-Zugriff und gib exakte verbleibende Prüfschritte an. Liefere zum Abschluss Änderungsübersicht, Startbefehl und offene Punkte. Keine erfundenen Erfolge.

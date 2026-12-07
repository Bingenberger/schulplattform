# abgen: zehnte App im lokalen Pilot

Alle zehn ausgewählten Apps sind jetzt gemeinsam im lokalen TLS-Pilot geprüft.
Der eigenständige abgen-Stack bleibt erhalten. Dies ist keine Produktionsfreigabe
und kein Abschluss der vollständigen Release-/Lizenzabnahme von A9.

Ausgangscommit: `50db999ccc689cdad3a6b2c930d24dee650eaec2`.
App-Paketstand: `0248358f54e78f6f7bdc00a7a5e93cd0e12cde90`.
Die Runtimequellen und geprüften Images stammen unverändert aus
`e14bbe6664087aaef8ecb027913297885b4f6c13`; danach wurde nur die Betriebsdokumentation ergänzt.
[Exportierter Patch](../../patches/abgen/changes.patch),
[sauberer Replay mit identischem Git-Baum](evidence/abgen-patch-replay.json).

## Änderungen

- Bestehende pnpm-Workspaces und das native Lockfile bleiben eigenständig.
  Frozen-Install, Build und Typechecks laufen im festgelegten Node-22-Image.
  SPA und API werden gemeinsam ausgeliefert; Chromium/PDF und PostgreSQL 18
  bleiben private separate Dienste. Native Variablennamen bleiben erhalten.
- UID 10001 für API/PDF, schreibgeschütztes Rootdateisystem, begrenzte Ressourcen.
  Nur der API/SPA-Port ist auf Loopback veröffentlicht. Eigene beschränkte DB-Rolle,
  private Zugangsdatenprojektionen; PDF bekommt keinen Datenbankzugang.
- Explizite Drizzle-Migration mit exklusivem Lock und Hashprüfung.
  Unbekannte Bestandsdatenbanken ohne geprüfte Historie werden abgewiesen.
  0000–0005 und das Lockfile wurden nicht geändert. Normale Starts legen weder
  Schema noch Benutzer an; 0006 ergänzt Sitzungsbindung und Yjs-Persistenz.
- Erstadministration nur lokal mit echtem Terminal, persönlicher Identität und
  verdecktem Passwort. Öffentliche Erstanmeldung bleibt geschlossen.
  Optional geöffnete Folgeregistrierung erzeugt ausschließlich Lehrkraftkonten.
  Oberfläche bietet Registrierung nur an, wenn sie ausdrücklich geöffnet wurde.
- Gehashte native Sitzungen sind an aktuelle Zugangsdaten gebunden.
  Logout, Sperrung, Rollen- und Passwortwechsel widerrufen Sitzungen.
  Eigene Passwortänderung rotiert das Cookie. Die Sitzungserzeugung prüft
  aktuelle Zugangsdaten unter PostgreSQL-Zeilensperre erneut.
- Exakte Browser-Origin, zusätzlicher Header für Schreibanfragen,
  unterdrückte URL-/Requestprotokollierung und generische Laufzeitfehler.
  Beabsichtigte Freigabelinks und anonyme Kinder-Kurzcodes bleiben erhalten.
- Gültige Yjs-Updates werden **vor** Versand an andere Teilnehmer in PostgreSQL
  bestätigt. Neue Teilnehmer und HTTP-Dokumentabrufe lesen den dauerhaften Stand.
  Ein Raum ohne verbleibende Teilnehmer behält seine gespeicherten Änderungen.
  Revisionswiederherstellung schließt den bisherigen Raum.
  Pro Nachricht werden Sitzung und Dokumentfreigabe erneut geprüft.
- Zusammenarbeit ist auf einen API-Prozess begrenzt. Begrenzte Räume, Teilnehmer,
  Frames, Snapshots und ausstehende Nachrichten; private Loopback-Stopsteuerung
  drainiert Räume. Ein verlässliches Offline-/Reconnect-Journal fehlt.
- Ein PDF-Slot ohne Queue, zweiter Auftrag 429, begrenzte Laufzeit und Ausgabe.
  Interne Druckadresse `abgen-web` vermeidet die beobachtete HTTPS-Umleitung
  des Hostnamens `app`. Chromium lädt nur die interne App und lokale Ressourcen.
  Mediendateien werden synchronisiert und atomar veröffentlicht.

## Gemeinsamer Zehn-App-Pilot

Der Adapter ergänzt `abgen` ausdrücklich als zehnte Auswahl. Frühere Auswahlen
bleiben gültig; ein bestehender Installationsordner wird nicht automatisch erweitert.
Geprüfte Umgebung: `.work/pilot-v21`, Installations-ID
`6e234961-2e5d-411b-bb6e-01442f21b7f5`, lokaler TLS-Testport 33901.

Das native Compose bleibt eigenständig. Der Plattformadapter setzt sichere Cookies,
eine exakte öffentliche WEB_ORIGIN, private Dateiprojektionen aus dem Secretstore
und ein eigenes internes Proxynetz. PostgreSQL 18 und PDF haben keine Hostports;
PDF besitzt keinen Datenbankzugang. API-, PDF- und PostgreSQL-Image-IDs gehören zum
unveränderlichen Installationsplan. Der Erstlauf migriert nur das Schema und legt
kein Konto an. Testidentitäten wurden ausschließlich als explizite synthetische
Fixture hinzugefügt.

Readiness berücksichtigt API, PostgreSQL und PDF; ein PDF-Ausfall degradiert auch
den angezeigten Appstatus. Der begrenzte Steuerdienst setzt beim Stop die
Wartungsroute, drainiert den offenen Bearbeitungsraum und stoppt API/PDF.
Die Datenbank und alle Volumes bleiben erhalten. Start führt keine Migration
oder Einrichtung erneut aus. Zwei unveränderte Installationsläufe behalten
Container, Schlüssel und Checkpoints.

Der Domainversuch wechselt WEB_ORIGIN und Proxyroute, während die private
Druck-Origin unverändert bleibt. Bestehende Freigaben/Kinder-Codes bleiben gültig.
Neue Freigabelinks und der native dynamische Kinder-QR verwenden die aktuelle
Browser-Origin. Der QR-Nachweis dekodiert einen Screenshot der echten Oberfläche.
Chromium verbindet den Editor dabei per WSS mit jeder geprüften Domain; die
vorherige Origin wird nach dem Wechsel abgewiesen. Ein absichtlich scheiternder
Prüfschritt stellt die vorherige Domain wieder her. Fachdaten und Yjs-Snapshotbytes bleiben im Domain-/Lebenszyklusversuch gleich.
Ausgenommen sind neu ausgestellte Sitzungen und der Kontaktzeitstempel der
Zusammenarbeit, den bereits ein leerer Synchronisationsaustausch aktualisiert.
Statisch in Dokumenten eingetragene QR-Ziele bleiben Benutzerdaten und werden
nicht umgeschrieben. Abgen hat keinen nativen Mail- oder OIDC-Callbackflow.

Das echte Dashboard kontrolliert abgen über den authentifizierten Unix-Dienst.
TOTP, CSRF, unbekannte Aktionen, ausdrückliche Kachelfreigabe und Logout sind
geprüft. Das Dashboard hat keinen Docker-Socket. Eine Dashboard-Sitzung gewährt
keinen Zugriff auf das native abgen-Konto.

## Tatsächlich ausgeführt

| Prüfung | Beobachtung |
| --- | --- |
| [Builds / Images](evidence/abgen-images.json) | linux/amd64; API Node 22.23.4, PDF-Basis Node 26.13.0 |
| [Native Tests](evidence/abgen-functional.log) | 523 Tests in sechs Workspaces bestanden, offline |
| [ESLint](evidence/abgen-eslint.log) | nativer vollständiger Lauf ohne Fehler/Warnungen |
| [Standalone](evidence/abgen-standalone.json) | echter Start ohne Plattform, Migration zweimal, null Standardkonten, verdeckte Terminaleinrichtung, Wiederholung/headless verweigert |
| [Fach-/Negativtests](evidence/abgen-contracts.log) | Eigentümerschaft, Lehrer/Admin, fremde Origins, Header, anonyme/fremde WebSockets, echte PDF-Konkurrenz, Kinderabgabe und Asset-Upload |
| [Yjs-Abbruch](evidence/abgen-restart.log) | harter API-Prozessabbruch; HTTP und neue Peers laden dauerhaften Stand |
| [Leeres Restore](evidence/abgen-restore.json) | alle Fachzeilen und Migrationshistorie identisch; nichtleere DB-Ziele werden verweigert; getrenntes frisches Asset-Volume mit identischen Bytes/UID |
| [Restaurierte Zugänge](evidence/abgen-restored-http.log) | ursprünglicher Freigabelink/Kurzcode, gesperrte Sitzung, Mediendatei, Yjs und echter PDF-Druck ohne Migration/Seed geprüft |
| [Browser](evidence/abgen-browser.log) | Chromium: zwei echte Editor-Peers und erneuter Einstieg; WebKit: Anmeldung und Zusammenarbeit |
| [Zehn-App-TLS / Domains / Lebenszyklus](evidence/abgen-platform.json) | lokale CA und Hostnamen strikt geprüft; QR-Screenshot dekodiert, WSS, Link-/PDF-Flow, erzwungener Rückfall, No-op und Drain geprüft |
| [Zehn-App-Browser](evidence/abgen-platform-browser.log) | Chromium/WebKit über Caddy-TLS, sichere HttpOnly-Cookies und echte Editor-Zusammenarbeit; Browser mit lokaler CA-Ausnahme, strikte CA-/Hostprüfung zusätzlich im Python-Client |
| [Dashboard](evidence/dashboard-container.json) | tatsächlicher Container → authentifizierter Unix-Dienst → abgen Start/Stop; TOTP/CSRF/Kachelfreigabe und unabhängiger nativer Login geprüft |
| [Plattformregression](evidence/abgen-ten-app-regression.log) | 103 Tests bestanden; frühe Auswahlen, Dateirechte, Zusatzdienststatus und Stopreihenfolge enthalten |

Erzwungener PostgreSQL-Schreibfehler: kein Broadcast und kein Überschreiben.
Fehlerhafter Yjs-Dokumentkörper: unveränderter dauerhafter Stand.
Kontosperrung widerruft HTTP-Zugriff sofort und bestehende WebSocket-Zugriffe
bei der nächsten Nachricht. Öffentliche Kinderzugänge eröffnen keine Ergebnis-
oder Administrationsrechte. DB-Ausfall: API-Liveness 200, Readiness 503, kein
Prozessneustart; Wiederaufnahme ohne Bootstrap. PDF-Ausfall wird separat sichtbar.
Migrationsdrift blockiert Readiness und den Migrationsjob, ohne Historie umzuschreiben.
Restore umfasst PostgreSQL samt Yjs **und** die atomar veröffentlichten Assetdateien.
Die isolierten Quell-, Browser- und Restore-Dienste sind gestoppt; Volumes und private
Schlüssel wurden erhalten. Fremde Docker-Dienste wurden nicht verändert.

Beobachtete Imagegrößen: API rund 537 MB, PDF rund 2,85 GB.
Das festgelegte Playwright-Basisimage allein umfasst 2.542.930.822 Bytes.
Das sind Imagegrößen, keine Zielserver- oder Arbeitsspeichermessung.

## Noch erforderlich

- Vollständige native Playwright-Suite, visuelle Druck-/Offline-Abnahme,
  Last-/Ressourcenmessung und Crash-/Netzwerkrennen über die geprüften Fälle hinaus.
  Keine Mehrprozess-/Clusterfreigabe und kein zugesicherter Verlustschutz für
  lediglich lokal angezeigte, unbestätigte Browseränderungen.
- Die eigene Erstinstallation ist geprüft; reale Bestandsübernahme und
  zukünftige Schemaänderungen benötigen jeweils eine geprüfte Migrationsfreigabe.
- Ubuntu-24.04-Zielserver, signierte veröffentlichte Releases, Lizenzfreigaben,
  Offsite-Backupziel und bestätigte RPO/RTO bleiben offen. Elf von zwölf nativen
  Schriftfamilien liegen vor; Gruschudru Basic bleibt ausdrücklich fehlend.
  Keine Fremdlizenz erfunden, keine fehlende Schrift nachgeladen.
- SSO bleibt zuletzt; kein zentraler Logout und keine zentrale Sperrung behauptet.

Reproduzierbare lokale Reihenfolge:
`scripts/build_abgen.py`, `scripts/check_abgen_runtime.py`,
`scripts/verify_abgen_standalone.py`, `scripts/verify_abgen_restore.py`,
`scripts/verify_abgen_browser.py`, `scripts/verify_abgen_patch.py`.
Für den laufenden Zehn-App-Pilot zusätzlich `scripts/verify_abgen_platform.py`,
`scripts/verify_abgen_platform_browser.py` und
`scripts/verify_dashboard_container.py --state-dir .work/pilot-v21`.
Alle Fixturekonten und Daten sind synthetisch; private Zugangsdaten und
Freigabefähigkeiten bleiben ausschließlich unter ignorierten 0700-Verzeichnissen.

Erstes Standalone-Änderungspaket: `678e01e20dfa4e80dac2ef3955a6192c17d381fc`.
[Geprüfter Commitbeleg](evidence/abgen-work-package-commit.log).

Der QR-Nachweis verwendet das vorhandene Decoder-Testimage aus
`scripts/build_fahrradausbildung.py --browser` ausschließlich offline für
Pillow/pyzbar. Der Browser läuft im festgelegten abgen-Playwright-Image.
[Decoder-Imagebeleg](evidence/abgen-qr-decoder-image.json).

Zehn-App-Integration im Plattformrepository: `fa9f648f4e08f14ecacf693085fe882786a8b39d`.
[Geprüfter Commitbeleg](evidence/abgen-ten-app-work-package-commit.log).

## abgen 0.2.0 (Release 0.3.7, Dezember 2026)

Stand `origin/main` 3465beb (222 Commits seit v0.1.0: HTML-Fassung ohne Server, Schulgalerie,
KI-Anleitung, Selbsteinschätzung, Silbenbögen, Schrift Avela Buch, Öffnen per Link u. a.) plus
`6359b80` **Docker-Build: KI-Anleitung ins Image übernehmen**. Die Web-Oberfläche bindet
`docs/ki-anleitung.md` ein, `.dockerignore` und die Builder-Stage ließen `docs/` aus, deshalb brach
der Image-Build ab (die CI baut kein Image). Getesteter Stand und Tag `v0.2.0`: `6359b80`.

- Keine neue Datenbank-Migration (`apps/server/drizzle` unverändert, 0000–0006); Dokumentmodell-
  Migrationen laufen beim Laden. Der Drain beim Stoppen (`/_platform/prepare-stop`) ist unverändert.
- Neu: Bildsuche in der Schulgalerie (`GALLERY_ORIGIN`, `GALLERY_TOKEN_FILE`). Die Plattform setzt
  beides wie bei Tafel und Grundschulbuch (`gallery_origin` in `[apps.abgen]`); das Token bekommt nur
  der Web-Dienst, nie der PDF-Dienst und nie eine fremde Galerie.
- Prüfungen aus sauberem `git archive 6359b80`: Image-Build runtime/pdf/tests, Typecheck (im Build),
  Lint ok, Paket- und Server-Tests 859 bestanden (model 109, images 15, text 76, generators 235,
  render 336, server 88); Web 332 von 334 im Image (Node 22, ohne `docs/`), die drei betroffenen
  Dateien unter Node 26 auf dem vollständigen Checkout 12/12 bestanden.
- Patch `patches/abgen/changes.patch`: `git format-patch 50db999..6359b80`, per `git am --3way` auf der
  Basis angewendet = Baum von `6359b80`.

## abgen 0.3.1 (Release 0.3.8, Dezember 2026)

Tag `v0.3.1` = `ccdbc08`: **Ordner** für eigene Arbeitsblätter und die Schulbibliothek (0.3.0) plus
korrigierte Versionsnummern (0.3.1; der Tag `v0.3.0` saß vor dem Nachziehen der Nummern, sein Image
meldet unter `/api/health` noch 0.1.0 und wird nicht verwendet). Gegenüber dem getesteten `1702ce9`
ändert `ccdbc08` nur Versionsnummern und CHANGELOG.

- Neue Migration `0007_ordner.sql`, rein additiv (Tabelle `folders`, Spalten `documents.folder_id`
  und `school_folder_id`, Fremdschlüssel mit `ON DELETE set null`). Läuft im bestehenden
  Migrationsschritt; an der Plattform ändert sich nichts außer Image, Patch und Bundle.
- Prüfungen aus sauberem `git archive 1702ce9`: Image-Build runtime/pdf/tests, Lint ok, Pakete 783
  bestanden, Server gegen PostgreSQL 16 (`TEST_DATABASE_URL`) 116/116 inkl. Ordner-Vertragstests,
  Web 350/352 (dieselben drei Umgebungsartefakte wie bei 0.2.0).
- Patch `patches/abgen/changes.patch`: `git format-patch 50db999..ccdbc08`, per `git am --3way` auf
  der Basis angewendet = Baum von `ccdbc08`.

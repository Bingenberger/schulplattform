# Checkliste: Tag der Bereitstellung

Für den echten Server. Alles hier wurde in einer lokalen Ubuntu-24.04-VM mit Test-CA (Pebble) und Test-DNS geprüft. Was nur auf dem echten Server prüfbar ist, steht am Ende unter „Offen“.

## 1. Server beim Hoster bestellen

- Ubuntu Server 24.04 LTS, amd64, **leer** (ohne vorinstalliertes Docker, nginx, Plesk o. Ä.)
- Ausgangsschätzung, nicht gemessen: 16 GB RAM, 4 dedizierte vCPU, 250 GB SSD. Gemessen sind bisher nur die Images: 8,43 GB entpackt (`docker system df` in der Test-VM), davon `abgen-pdf` allein 4,09 GB.
- Feste öffentliche IPv4, IPv6 optional
- Eingehend erreichbar: 22 (oder Ihr SSH-Port), 80, 443. Eine Firewall des Hosters entsprechend öffnen.
- Ausgehend: HTTPS zu `download.docker.com`, `ghcr.io`, `pypi.org`, `acme-v02.api.letsencrypt.org` und Ihrem SMTP-Anbieter

## 2. DNS beim Provider (vorab, TTL niedrig, z. B. 300 s)

Je Hostname **ein A-Eintrag** auf die Server-IPv4. Einen AAAA-Eintrag nur setzen, wenn Sie IPv6 in der Konfiguration angeben. Ein falscher AAAA-Eintrag lässt Let's Encrypt scheitern.

| Zweck | Beispiel |
| --- | --- |
| Verwaltung (Dashboard) | `verwaltung.schule.example` |
| je App | `wissen.schule.example`, `tafel.schule.example`, … |

Fehlende Einträge blockieren die Installation nicht. Die betroffenen Apps stehen auf „DNS ausstehend“ und werden später aktiviert (siehe 6).

## 3. Plattform holen und Vertrauensschlüssel prüfen

```sh
sudo -i
git clone https://github.com/Bingenberger/schulplattform.git /opt/schulplattform
cd /opt/schulplattform
```

`main` enthält das signierte Release-Bundle (`releases/0.3.15`). Den Vertrauensschlüssel getrennt beziehen. Vergleichen Sie den Fingerabdruck auf einem **anderen Weg** (z. B. telefonisch oder aus dieser Dokumentation auf einem anderen Gerät):

```sh
python3 -c "import hashlib,base64;k=open('release-keys/schulplattform-release.pub').read().split('\n')[1];print('SHA256:'+hashlib.sha256(base64.b64decode(k)[-32:]).hexdigest())"
# erwartet: SHA256:f43e8cabe5a101e8463b2f9a4601cc5bcb9fd15ac0dbabee662072a0fc6b3fd7
```

## 4. Prüfen und konfigurieren

```sh
./install.sh preflight          # nur lesend; muss "blockers": [] zeigen
./install.sh configure          # Fragen auf dem Terminal: Domains, Let's-Encrypt-Kontakt, IP, SMTP, Backup
./install.sh smtp-password --bundle releases/0.3.15 --trusted-key release-keys/schulplattform-release.pub  # nur bei SMTP mit Anmeldung; Eingabe unsichtbar
./install.sh plan --bundle releases/0.3.15 --trusted-key release-keys/schulplattform-release.pub
```

`plan` zeigt die offenen Abnahmepunkte des Release, etwa die Lizenzprüfung A0.

Beginnen Sie mit `acme_environment = "staging"`.

## 5. Installieren

```sh
./install.sh apply --bundle releases/0.3.15 --trusted-key release-keys/schulplattform-release.pub
```

Erwartet: Am Ende eine Tabelle je App mit `aktiv`, `zertifikat-ausstehend` oder `dns-ausstehend` samt dem fehlenden DNS-Eintrag.

Ein zweiter Aufruf ändert nichts. Ein abgebrochener Aufruf setzt beim letzten nachgewiesenen Schritt fort.

## 6. Nach der Installation

```sh
./install.sh admin-setup              # persönlicher Plattform-Admin, Passwort + TOTP
./install.sh app-setup schulwissen    # Erstzugang je App, nur bei Bedarf
./install.sh app-reset abgen          # Passwort vergessen: Einmal-Passwort für ein Konto (siehe unten)
./install.sh gswb-rebuild             # Wörterdatenbank aus den Wortdaten des gswb-Images neu schreiben (siehe unten)
./install.sh schulwissen-umstieg      # einmalig vor Schulwissen 0.2.0: alte Daten sichern, dann leeren (siehe unten)
./install.sh reconcile                # nachgezogene DNS-Einträge aktivieren (läuft auch stündlich per Timer)
./install.sh domain-change APP HOST  # Hostname einer installierten App wechseln (configure allein ändert ihn nicht)
./install.sh status
```

**Passwort vergessen (`app-reset`).** `app-setup` legt nur den allerersten Zugang an und ändert
bestehende Konten nie. Gibt es niemanden mehr mit Admin-Rechten, der das Passwort in der App
zurücksetzen könnte, hilft `./install.sh app-reset APP` (bisher für **abgen**). Der Befehl fragt
nach der E-Mail-Adresse des Kontos; leer oder unbekannt listet er nur die Konten und ändert
nichts. Sonst setzt er ein Einmal-Passwort, das nur im Terminal erscheint, beendet alle Sitzungen
des Kontos und lässt beim nächsten Anmelden ein neues Passwort wählen – wie der Knopf
„Passwort zurücksetzen“ in der abgen-Verwaltung. Ohne Terminal (z. B. per Skript) bricht er ab,
ohne etwas zu ändern. Die App muss laufen.

**Wörterdatenbank neu schreiben (`gswb-rebuild`).** Seit gswb 0.2.0 bringt das Image die
geprüften Wortdaten mit. Ein Update tauscht nur das Programm aus, die Wörter in der Datenbank
bleiben, wie sie sind. Erst `./install.sh gswb-rebuild` schreibt sie neu. Der Befehl fragt
nach (`ja`) und sichert gswb vorher (wie `backup --app gswb`). Dann importiert er die Wortdaten
und ersetzt die Wort-JSONs der Redaktion im Volume. Änderungen, die die Redaktion auf dem
Server gemacht hat, gehen dabei verloren. Wortlisten der Lehrkräfte und Fehlermeldungen
bleiben erhalten. Besteht der Import die Prüfung nicht, bleibt alles unverändert. Die App muss
gesund laufen.

**Umstieg auf Schulwissen 0.2.0 (`schulwissen-umstieg`).** Schulwissen 0.2.0 ist ein Neuaufbau und
beginnt mit einer **leeren Datenbank**; Inhalte der alten Version (bisher nur Testdaten) werden
nicht übernommen. `apply` bricht deshalb bei der alten Datenbank mit einem Hinweis ab, die alte
Version läuft dann weiter. `./install.sh schulwissen-umstieg` fragt nach (`ja`), sichert
Schulwissen (wie `backup --app schulwissen`; die Sicherung passt nur zur alten Version), stoppt
die App und leert Datenbank und Anhänge. Danach `apply` (erneut) und mit
`./install.sh app-setup schulwissen` das erste Konto anlegen; den Rest richtet die Betreuung im
Browser ein (`BETREUUNG.md` im Schulwissen-Repo). Gehört die Datenbank schon zur neuen Version,
tut der Befehl nichts.

Sobald mindestens ein Hostname unter **Staging** `aktiv` ist (damit sind Port 80/443 und DNS-Weg bewiesen):
1. Mit `./install.sh configure` die ACME-Umgebung auf `production` stellen (oder in `/etc/schulplattform/platform.toml` `acme_environment = "production"` setzen und mit `./install.sh configure --check` prüfen).
2. `./install.sh apply --bundle … --trusted-key … --reconfigure` ausführen. Daten, Schlüssel und Volumes bleiben erhalten; Caddy lädt die neue Konfiguration und bestellt echte Zertifikate.
3. Mit `./install.sh status` prüfen. Bis die echten Zertifikate da sind, steht ein Hostname auf `zertifikat-ausstehend`; Staging-Zertifikate zählen nach der Umstellung nicht mehr.

Hostnamen, deren DNS-Eintrag noch fehlt, erhalten weder Route noch Zertifikatsbestellung. Sie bekommen nach dem Eintragen beim nächsten `reconcile` direkt ein echtes Zertifikat.

Den Backup-Schlüssel `/var/lib/schulplattform/secrets/backup-key` **außerhalb des Servers** verwahren.

Die nächtliche Sicherung (`schulplattform-backup.service`) gilt nur dann als erfolgreich, wenn auch die Kopie zum externen Ziel geklappt hat. Scheitert sie (Ziel nicht erreichbar, SSH-Schlüssel fehlt), bleibt das lokale Archiv erhalten, der Dienst endet aber mit Fehler. `systemctl --failed` und `journalctl -u schulplattform-backup` zeigen das an. Ohne konfiguriertes externes Ziel ist das kein Fehler.

## 7. Offen (nur auf dem echten Server prüfbar)

- echtes Let's Encrypt (Staging und Produktion), Rate-Limits
- Erreichbarkeit von Port 80/443 aus dem Internet (die VM prüfte nur von innen)
- Zustellung über den echten SMTP-Anbieter
- Messungen nach Abschnitt 12 des Hauptauftrags (Leerlauf, zehn aktive Personen, Hintergrundlast)

## Aktualisieren auf ein neues Release

Beispiel: von 0.2.x oder 0.3.x auf 0.3.10 (oder von 0.1.1 direkt auf 0.3.10, dann kommen die neuen Apps dazu). Ab 0.3.6 fragt `configure` auch nach **grundschulbuch** (Hostname-Vorschlag `buch.<domain>`, DNS-Eintrag vorher setzen). Ab 0.3.7 fragt `configure` bei **abgen** nach der Bildergalerie (leer = eigene). Beim Sprung über 0.3.9 (gswb 0.2.0) nach dem Update einmal `./install.sh gswb-rebuild` ausführen, damit die Wörterdatenbank die neuen Wortdaten bekommt. Beim Sprung über 0.3.11 (Schulwissen 0.2.0, Neuaufbau mit leerer Datenbank) **vor** `apply` einmal `./install.sh schulwissen-umstieg` und danach `./install.sh app-setup schulwissen` (siehe Abschnitt 6).

```sh
cd /opt/schulplattform
git pull --ff-only                    # neuer Host-Code und Bundle releases/0.3.15
./install.sh plan --bundle releases/0.3.15 --trusted-key release-keys/schulplattform-release.pub
./install.sh configure                # neue Apps: installieren j/n und Hostname; bisherige Antworten sind vorbelegt
./install.sh apply --bundle releases/0.3.15 --trusted-key release-keys/schulplattform-release.pub --reconfigure
./install.sh status
```

- `plan` prüft Signatur und Manifeste, bevor sich etwas ändert.
- Daten, Schlüssel, Volumes und Zertifikate bleiben erhalten. Einzelne Dienste können dabei kurz neu starten; am besten außerhalb der Unterrichtszeit aktualisieren.
- Ab 0.3.15 bringt `apply` auch Docker auf die neue gepinnte Version (29.10.2; Compose bleibt 2.40.3). Der Docker-Dienst startet dabei einmal neu; dank `live-restore` laufen die Container weiter. Die Datenbanken bekommen das neue Minor-Release von PostgreSQL (16.16, 18.7) ohne Umwandlung der Daten.
- Neue Apps erhalten ihre Secrets beim ersten `apply`. Ihre Hostnamen werden wie bei der Erstinstallation erst aktiv, wenn der DNS-Eintrag auf den Server zeigt.
- Danach den Erstzugang je neuer App mit `./install.sh app-setup APP` anlegen oder ihre Altdaten importieren ([umzug.md](umzug.md)).

## Schriftarten für den PDF-Export (kompetenz-manager)

Der PDF-Export von kompetenz-manager rendert die ODT-Vorlagen mit LibreOffice im Container. Mitgeliefert sind nur Liberation und DejaVu; fehlt eine in den Vorlagen verwendete Schrift, ersetzt LibreOffice sie **ohne Fehlermeldung**.

Eigene Schriften (`.ttf`/`.otf`) gehören auf dem Host nach:

```sh
/var/lib/schulplattform/runtime/kompetenz-manager/fonts/
```

Das Verzeichnis wird schreibgeschützt nach `/usr/local/share/fonts` in den App-Container eingebunden. Neue Dateien gelten ab dem nächsten Export, ein Neustart ist nicht nötig. Die Dateien müssen für alle lesbar sein (`chmod 644`). Sie sind nicht Teil der App-Sicherung; bewahren Sie die Originale auf, und achten Sie auf die Lizenz der Schrift.

## Bildergalerie, Wörterbuch und YouTube-Suche (grundschultafel)

Die Tafel holt Bilder, Wörter und Suchergebnisse **serverseitig** ab; die Browser der Kinder sprechen
weder Galerie noch Wörterbuch direkt an. Alle Anfragen gehen über die öffentliche Adresse der jeweiligen
App, wie bei jedem anderen Client. Die Netze der Apps bleiben getrennt: Die Tafel hat kein gemeinsames
Netz mit gswb oder der Galerie. Die APIs von Wörterbuch und (öffentlicher) Galerie sind ohnehin öffentlich,
ein internes Netz brächte keinen Schutz, würde aber die Trennung der App-Netze aufweichen.

| Einstellung in `[apps.grundschultafel]` | fehlt (Standard) | `""` | `"https://…"` |
| --- | --- | --- | --- |
| `gallery_origin` | eigene **bildergalerie**, wenn installiert, sonst aus | aus | diese Galerie (z. B. eine externe) |
| `woerterbuch_origin` | eigenes **gswb**, wenn installiert, sonst aus | aus | dieses Wörterbuch |

Nur `https://` und ein Hostname sind erlaubt, ohne Pfad. `./install.sh configure` fragt beides ab
(leer = Standard, `aus` = keins). Danach `./install.sh apply --reconfigure` (mit `--bundle` und
`--trusted-key` wie oben).

```toml
[apps.grundschultafel]
enabled = true
hostname = "tafel.schule.example"
# gallery_origin = "https://pix.example.org"     # nur für eine fremde Galerie nötig
# woerterbuch_origin = ""                         # Wörterbuch-Knopf ausblenden
```

- **abgen (Arbeitsblätter):** Seit abgen 0.2.0 sucht auch der Arbeitsblatt-Editor in der Schulgalerie.
  `gallery_origin` gilt dort genauso (`[apps.abgen]`, `configure` fragt danach); das Token bekommt nur
  der Web-Dienst, nicht der PDF-Dienst. Einen Wörterbuch-Eintrag gibt es für abgen nicht.
- **Bildergalerie:** Die Tafel nutzt die JSON-API v1 der Galerie (kein Auslesen von HTML mehr). Für die
  eigene Galerie erzeugt die Plattform ein API-Token (`runtime/gallery-api-token`) und gibt es Tafel und
  Galerie als Datei; an eine fremde Galerie geht es nie. Eine externe Galerie muss die API v1 sprechen;
  das alte pix.foerster.rocks kann das nicht, bis es durch die Plattform-Galerie ersetzt ist.
- **Wörterbuch:** Blitzlesen und Silbenrutsche bieten „Aus dem Wörterbuch …“ an (Wortlisten, Bild beim
  Auflösen, Ton). Ohne Wörterbuch fehlt der Knopf, die Tafel bleibt gesund.
- Prüfen auf dem Server: `docker exec sp-grundschultafel-app-1 node -e "fetch(process.env.WOERTERBUCH_ORIGIN+'/api/word-filters').then(r=>console.log(r.status))"` muss `200` zeigen.

**YouTube-Suche:** ruft Google auf und ist deshalb aus, bis ein Schlüssel für die YouTube Data API v3
eingerichtet ist (Google Cloud Console; bei IP-Beschränkung die öffentliche IPv4 dieses Servers freigeben).
Ein direkt eingefügter YouTube-Link funktioniert immer; das Video lädt dann der Browser selbst.

```sh
./install.sh youtube-key
```

Der Schlüssel wird unsichtbar eingegeben, unter `/var/lib/schulplattform/runtime/tafel-youtube-key` abgelegt (Teil der Plattform-Sicherung) und die Tafel neu gestartet. Erneuter Aufruf ersetzt den Schlüssel; leere Eingabe schaltet die Suche wieder aus. Suchbegriffe gehen dabei an Google.

## Nextcloud-Anmeldung (App `schulwissen`)

Schulwissen kann Nextcloud als OpenID-Connect-Anbieter nutzen (Schaltfläche **Mit Nextcloud anmelden**).
Ab Schulwissen 0.2.0 kann die Betreuung das auch selbst im Browser einrichten (Verwaltung → Anmeldung,
siehe `BETREUUNG.md` im Schulwissen-Repo); der Weg hier über die Plattform hat Vorrang.
Unter der Plattform gilt **nicht** die `.env` aus dem Schulwissen-Repo: die
Umgebungsdatei `/var/lib/schulplattform/runtime/wissen.env` wird bei jedem `apply` neu erzeugt.

1. In der Nextcloud (App „OpenID Connect Provider“) einen vertraulichen Client anlegen:
   Authorization Code Flow, PKCE S256, ID-Token RS256, Scopes `openid profile email`,
   Redirect-URI `https://SCHULWISSEN-HOSTNAME/anmelden/nextcloud/callback`.
2. Anbieterkennung und Client-ID in `/etc/schulplattform/platform.toml` eintragen (keine Geheimnisse):

   ```toml
   [apps.schulwissen]
   enabled = true
   hostname = "wissen.schule.example"
   nextcloud_issuer = "https://cloud.schule.example"   # exakt der "issuer" aus der Discovery
   nextcloud_client_id = "CLIENT-ID"
   # nur nötig, wenn die Discovery nicht unter ISSUER/.well-known/openid-configuration liegt:
   nextcloud_discovery_url = "https://cloud.schule.example/index.php/apps/oidc/openid-configuration"
   ```

3. Das Client-Geheimnis unsichtbar eingeben; Schulwissen wird danach neu gestartet:

   ```sh
   ./install.sh nextcloud-oidc
   ```

Das Geheimnis liegt unter `/var/lib/schulplattform/runtime/wissen-oidc` (Teil der Plattform-Sicherung).
Erneuter Aufruf ersetzt es; leere Eingabe schaltet die Nextcloud-Anmeldung wieder aus. Solange
Geheimnis, `nextcloud_issuer` oder `nextcloud_client_id` fehlen, bleibt die Anmeldung aus und
Schulwissen startet normal. Weil sich `platform.toml` geändert hat, braucht das nächste `apply`
`--reconfigure`. Wer sich zum ersten Mal mit Nextcloud anmeldet, bekommt ein Konto im Kollegium.

## Kartenbilder im PDF (App `fahrradausbildung`)

Streckenplan und Posten-Blätter können Kartenausschnitte mit Strecke und Posten enthalten. Die Bilder
setzt der Server aus OpenStreetMap-Kacheln (`tile.openstreetmap.de`) zusammen. Dabei gehen die
Kartenausschnitte rund um die Posten an diesen Server. Deshalb sind die Kartenbilder ausgeschaltet; im Streckenplan
steht dann „Kartenbilder sind auf diesem Server abgeschaltet“. Einschalten in
`/etc/schulplattform/platform.toml`:

```toml
[apps.fahrradausbildung]
enabled = true
hostname = "rad.schule.example"
karten = true
```

Danach `./install.sh apply --reconfigure …` und das PDF neu exportieren. Der Server braucht ausgehenden
HTTPS-Zugang zu `tile.openstreetmap.de`. Ist der Kachelserver nicht erreichbar, entsteht das PDF ohne Karte.
`karten = false` oder Zeile löschen schaltet wieder aus. Die interaktive Kartenseite der App ist davon nicht
betroffen; sie lädt die Karten im Browser.

## Nextcloud-Dateien (App `schulwissen`)

Damit das Kollegium Dateien aus der Nextcloud verlinken kann, braucht Schulwissen ein eigenes
**technisches Nextcloud-Konto** mit App-Passwort. Das ist unabhängig von der Nextcloud-Anmeldung
oben; beides geht einzeln oder zusammen. Die Werte `SW_NEXTCLOUD_*` aus `.env.example` im
Schulwissen-Repo gehören unter der Plattform **nicht** in eine `.env`, sondern so eingetragen:

1. In der Nextcloud ein Konto anlegen, etwa `schulwissen`, und ihm **nur Leserechte** auf die
   Ordner geben, die verlinkt werden sollen.
2. Als dieses Konto anmelden → Einstellungen → Sicherheit → **App-Passwort erzeugen**.
3. Adresse und Benutzer in `/etc/schulplattform/platform.toml` eintragen (kein Passwort):

   ```toml
   [apps.schulwissen]
   nextcloud_files_url = "https://cloud.schule.example"
   nextcloud_files_user = "schulwissen"
   ```

4. Das App-Passwort unsichtbar eingeben; Schulwissen wird danach neu gestartet:

   ```sh
   ./install.sh nextcloud-files
   ```

Das Passwort liegt unter `/var/lib/schulplattform/runtime/wissen-nextcloud` (Teil der
Plattform-Sicherung). Erneuter Aufruf ersetzt es; leere Eingabe schaltet die Dateiauswahl wieder
aus. Solange Passwort, `nextcloud_files_url` oder `nextcloud_files_user` fehlen, fehlt nur die
Dateiauswahl. Nach Änderungen an `platform.toml` braucht das nächste `apply` `--reconfigure`.

Ab Schulwissen 0.2.0 kann die Betreuung den technischen Zugang und die Anmeldung mit Nextcloud
auch selbst im Browser eintragen (Verwaltung → Nextcloud bzw. Anmeldung). Was die Plattform setzt,
hat Vorrang; die Felder sind dann gesperrt („von der Schulplattform gesetzt“).

**Suchordner und Inhaltssuche:** Ganze Nextcloud-Ordner trägt die Betreuung unter
**Verwaltung → Ordner** ein (Pfad aus Sicht des technischen Kontos). Das Einlesen
übernimmt der Timer `schulplattform-nextcloud-index.timer`; die eingebaute Hintergrundarbeit der App
ist unter der Plattform abgeschaltet (`SW_HINTERGRUND=false`). Der Timer läuft alle 15 Minuten und
überspringt sich, solange Schulwissen gestoppt ist; ohne Nextcloud-Zugang meldet die App
„nichts zu tun“. Den Timer
legt `apply` an; einen eigenen Timer aus dem Schulwissen-Repo braucht es nicht. Sofort anstoßen und die Ausgabe sehen:

```sh
./install.sh nextcloud-index
```

Ein Lauf liest höchstens zehn Suchordner und 50 Dateien. Große Bestände brauchen daher mehrere Läufe.

Jeder Lauf bekommt einen eigenen, danach gelöschten Container mit eigenem Speicherlimit. Eine sehr
große oder beschädigte Datei kann deshalb die Webanwendung nicht mehr verdrängen. Bricht das Auslesen
einer Datei ab (ab Schulwissen 0.1.2, in 0.2.0 nachgebaut), kommt sie nicht wieder an die Reihe und ist danach nur über den Dateinamen
durchsuchbar, bis sie sich in der Nextcloud ändert.

## Grundschulbuch (App `grundschulbuch`)

Digitale Hefte: Lehrkräfte gestalten Hefte, zeigen sie an der Tafel und drucken sie; Kinder arbeiten
auf geteilten iPads mit QR-Karte in ihren Heften. Erstzugang (das erste Konto wird Admin):

```sh
./install.sh app-setup grundschulbuch    # Anzeigename abfragen, z. B. „Frau Beispiel“; Einmalcode nur im Terminal (15 min)
```

Mit dem Code unter „Mit Einmalcode“ anmelden und eine sechsstellige PIN festlegen. Weitere Konten,
Klassen, Kinderkarten und Schulvorlagen verwaltet ein Admin in der App unter `/verwaltung`. Ein neuer
Einmalcode für eine vergessene PIN geht auch über denselben Befehl mit dem vorhandenen Namen.

- **Bildergalerie und Wörterbuch:** wie bei der Tafel (Tabelle oben, Einstellungen in
  `[apps.grundschulbuch]`): Standard ist die eigene Galerie mit API-Token und das eigene gswb, `""`
  schaltet ab. Das Wörterbuch ist im Grundschulbuch nur ein Link.
- **YouTube-Suche:** Den API-Schlüssel trägt ein Admin in der App unter „Verwaltung → Einstellungen“
  ein; er liegt im Datenvolume und wird mitgesichert. `./install.sh youtube-key` gilt nur für die Tafel.
- **Schulvorlagen als Dateien (optional):** JSON-Vorlagen unter
  `/var/lib/schulplattform/runtime/grundschulbuch/inhalte/vorlagen/` (Beispiel `docs/schulvorlage.json`
  im App-Repository), schreibgeschützt eingebunden; danach `./install.sh start grundschulbuch`.
  Üblicher Weg sind die Schulvorlagen in der Verwaltung der App.
- **KI-Dienst:** aus (standardmäßig inaktiv); die Plattform setzt ihn nicht.
- **Sicherung:** das ganze Datenvolume (JSON-Dateien, Bilder, Ton) jede Nacht, die App wird dafür nur
  für den Dateischnappschuss angehalten. Der Sitzungsschlüssel (`runtime/buch-key`) gehört zu den
  Plattform-Secrets; ohne ihn bleiben Konten mit PIN gültig, Sitzungen und offene Einmalcodes nicht.

## Bildergalerie (App `bildergalerie`)

KI-generierte Bilder (CC0) mit Schlagworten, Suche, Sammelsuche für Wortlisten, Bildwünschen und einer
lesenden JSON-API für die Tafel. Erstzugang wie bei den anderen Apps:

```sh
./install.sh app-setup bildergalerie     # Name abfragen; Einmal-Passwort erscheint nur im Terminal (15 min)
```

Es gibt kein Standardkonto. Der Erstzugang wird nur angelegt, solange es noch kein Konto gibt; nach
einem Import aus pix.foerster.rocks gelten die übernommenen Konten.

- **Öffentlichkeit:** Standard wie bisher: ohne Anmeldung durchsuchbar, die Kachel erscheint öffentlich
  im Dashboard. Mit `public = false` unter `[apps.bildergalerie]` sind Oberfläche, API und Bilder nur für
  Angemeldete; die Tafel kommt dann über das API-Token weiter an die Bilder. `/license` bleibt öffentlich.
  Eine Änderung ist eine Entscheidung der Schule (siehe docs/implementation/bildergalerie.md).
- **KI-Metadaten (Gemini/Vertex AI):** aus. Einschalten mit einem Service-Account-Schlüssel, den Sie
  vorher auf den Server kopiert haben; die Quelldatei danach löschen:

  ```sh
  ./install.sh gallery-ai-key /root/service-account.json
  shred -u /root/service-account.json
  ./install.sh gallery-ai-key --off       # wieder ausschalten
  ```

  Bilder gehen dabei zur Analyse an Google. Die Galerie bleibt auch ohne den Dienst voll nutzbar.
- **Sicherung:** Die Datenbank wird jede Nacht vollständig gesichert, die Bilder **inkrementell**:
  eine Vollkopie höchstens alle 28 Tage (oder wenn sich mehr als die Hälfte geändert hat), dazwischen
  nur neue und geänderte Bilder sowie eine Liste gelöschter. Bei 20 GB Bildern braucht die Aufbewahrung
  von 14 Tagen so etwa 20–40 GB statt rund 300 GB. Eine inkrementelle Sicherung verweist auf ihre
  Vollkopie; diese wird erst gelöscht, wenn keine aufbewahrte Sicherung mehr auf sie verweist.
  Für einen Restore aus dem externen Ziel müssen **beide** Dateien nach
  `/var/lib/schulplattform/backups/bildergalerie/` kopiert werden (die Meldung nennt die fehlende).
  `./install.sh restore-probe bildergalerie` prüft beide. Größe der Bilder:
  `du -sh /var/lib/docker/volumes/sp-bildergalerie_media`.

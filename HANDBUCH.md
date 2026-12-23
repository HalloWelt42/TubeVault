---
zweck: "Das eigene Videoarchiv: Kanäle abonnieren, Videos und Ton laden, ansehen, hören und durchsuchen; dazu Musik und alte eigene Videos, auf Wunsch nachvertont."
geraet: [pi]
abhaengigkeiten: [kellerwolke, leitstelle, vertonung]
daten:
  - "Pi: Index unter `{{umgebung:TUBEVAULT_INDEX}}` (`data/` mit der Datenbank, `data/downloads/<id>/` als Arbeitsordner laufender Downloads und `texts/<id>/` mit Beschreibung, Kapiteln und `info.json`, rund 13 GB; `thumbnails/`, `avatars/`, `metadata/`, `banners/`, `subtitles/`, `nachvertoner/`)"
  - "Pi: Medien unter `{{umgebung:TUBEVAULT_MEDIEN}}`, nur Video und Ton (`videos/`, `audio/`) und `exports/` mit den Sicherungen der Datenbank"
  - "Pi: `{{wurzel}}/config` (Laufzeit-Konfiguration, Anmeldedaten der Videoplattform) und `{{wurzel}}/.env` (Ordner und Adressen des Betriebs)"
sicherung:
  - "die Datenbank sichert `scripts/backup_db.sh` über die Schnittstelle nach `{{umgebung:TUBEVAULT_MEDIEN}}/exports/backups`: ein Zeitplan auf dem Pi ruft es sonntags um 3 Uhr, eine neue entsteht frühestens am siebten Kalendertag nach der jüngsten; vor dem Ausrollen `scripts/backup_db.sh --vor-ausrollen`, das nur sichert, wenn die jüngste älter als 24 Stunden ist; nie ohne Änderung; höchstens drei Stände (Vorgaben in `backend/app/config.py`, in der `.env` überschreibbar)"
  - "das Werkzeug Sicherungen holt die Sicherungen aus `exports/backups` auf den Mac. Videos, Ton und Untertitel werden nicht gesichert"
schluessel_orte:
  - "Pi: `{{wurzel}}/config/cookies.txt` (Anmeldung bei der Videoplattform, nicht im Repo)"
  - "Pi: `{{umgebung:NACHVERTONER_SCHLUESSEL}}`, Modus 0600 (App-Schlüssel des Nachvertoners bei der Kellerwolke)"
  - "Datenbank: Schlüssel der Leitstelle in den Einstellungen von TubeVault"
einrichten: einrichten.sh
stand: 7d32c76
---

# TubeVault

## Zweck

TubeVault ist das Videoarchiv für zu Hause: Kanäle abonnieren, Videos und Ton laden, ansehen, hören und durchsuchen,
dazu die eigene Musiksammlung und alte eigene Videos. Die Datenbank ist nur der Index; Beschreibungen, Kapitel und
Notizen liegen als Dateien neben den Videos. KI-Aufgaben gehen über die [[Leitstelle]]. Der Nachvertoner holt Aufträge
von TubeVault und lässt sie über die [[Vertonung]] sprechen; er meldet sich mit einem App-Schlüssel der
[[Kellerwolke]] an.

Auf dem Pi laufen vier Container aus `docker-compose.yml` und `deploy/hausdienste.compose.yml` im Klon `{{wurzel}}`: Backend (Schnittstelle, Port
{{port:docker-compose.yml/tubevault-backend}}), Oberfläche (nginx, Port {{port:docker-compose.yml/tubevault-frontend}}),
der Token-Dienst für den Abruf und der Nachvertoner. Beide Ports gelten nur am Pi selbst (127.0.0.1); im Heimnetz
erreicht man TubeVault nur über den [[Vorbau]] des Pi (HTTPS, Anmeldung mit dem Konto der [[Kellerwolke]], Programme
mit ihrem App-Schlüssel), die frühere http-Adresse leitet dorthin um. Der Index liegt auf der schnellen Platte
(`{{umgebung:TUBEVAULT_INDEX}}`), die Medien auf der großen (`{{umgebung:TUBEVAULT_MEDIEN}}`). Beide Ordner und die
Angaben des Nachvertoners stehen in der `.env` neben `docker-compose.yml`, nie im Repo; ohne sie startet nichts.
Downloads laden in `{{umgebung:TUBEVAULT_INDEX}}/data/downloads/<id>/` auf der schnellen Platte; erst die fertige
Datei kommt zu den Medien. Auf der großen Platte wird beim Laden so nichts angelegt und wieder gelöscht, was ein NAS mit
Papierkorb aufheben würde.

## Was sie braucht

- Pi nach [[Grundlage Pi]] mit Docker, einer schnellen Platte für den Index und einer großen für die Medien; ffmpeg im
  System des Pi (der Nachvertoner nutzt es über eingehängte Dateien).
- [[Leitstelle]] für die KI (Einstellung der Route auf die Leitstelle mit ihrem Schlüssel); das Sprachmodell nennt
  TubeVault selbst, die Leitstelle muss es TubeVault anbieten. Über sie rechnet auch ffmpeg auf einem Mac (Dienst
  `ffmpeg` des [[Klangwerk]], Fähigkeit "Medien umwandeln"), solange einer bereit ist; sonst rechnet ffmpeg hier.
- [[Vertonung]] und ein App-Zugang der [[Kellerwolke]] für den Nachvertoner.
- Anmeldedaten der Videoplattform in `config/cookies.txt`; ein Zeitplan auf dem Pi frischt sie alle sechs Stunden auf.

## Neu einrichten

Zwei Wege. Aus der Sicherung: die Datenbank (jüngste Kopie aus `exports/backups`) als
`{{umgebung:TUBEVAULT_INDEX}}/data/db/tubevault.db` zurückspielen, `config/` und die Schlüsseldatei des Nachvertoners zurücklegen; die
Medien bleiben auf der großen Platte. Frisch: leerer Index, Abos und Einstellungen neu; vorhandene Medien lassen sich
über den Scan wieder einordnen.

### 1. Klon auf dem Pi

```
git clone {{repo}} {{wurzel}}
```

Probe: `git -C {{wurzel}} log --oneline -1` nennt den Stand.

### 2. Ordner, Adressen und Zugänge

Im Klon `cp .env.example .env` und eintragen: `TUBEVAULT_INDEX`, `TUBEVAULT_MEDIEN`, die vier Angaben
`NACHVERTONER_*` und `COMPOSE_FILE=docker-compose.yml:deploy/hausdienste.compose.yml`; die Zeile schaltet die eigenen
Dienste dazu, fehlt sie, trägt `einrichten.sh` sie nach (im Verbund gibt `handbuch ziel tubevault --env` die Zeilen aus); wahlweise `TUBEVAULT_SCAN_SOURCE`
und `TUBEVAULT_MUSIC_SOURCE`. Aus der Sicherung `config/` (mit `cookies.txt`) und die Schlüsseldatei zurücklegen.
Frisch: die Anmeldedaten der Videoplattform als `config/cookies.txt` ablegen, in der [[Kellerwolke]] einen App-Zugang
für den Nachvertoner anlegen und als einzige Zeile in `{{umgebung:NACHVERTONER_SCHLUESSEL}}` schreiben (Modus 0600).

Probe: `grep -c -E '^(TUBEVAULT_INDEX|TUBEVAULT_MEDIEN|NACHVERTONER_[A-Z]+|COMPOSE_FILE)=' {{wurzel}}/.env` meldet 7,
`stat -c %a {{umgebung:NACHVERTONER_SCHLUESSEL}}` meldet 600, und `ls {{wurzel}}/config/cookies.txt` findet die Datei.

### 3. Einrichten und starten

`./einrichten.sh` im Klon: legt die Ordner unter `{{umgebung:TUBEVAULT_INDEX}}` und `{{umgebung:TUBEVAULT_MEDIEN}}`
an, baut und startet alle Container (`docker compose up -d --build`). Aus der Sicherung die Datenbank vorher als
`{{umgebung:TUBEVAULT_INDEX}}/data/db/tubevault.db` ablegen.

TubeVault legt nie von selbst eine neue Datenbank an: Fehlt sie, startet das Backend nicht (meist ist dann ein
Laufwerk nicht eingehängt). Findet `einrichten.sh` keine Datenbank, legt es die Marke
`{{umgebung:TUBEVAULT_INDEX}}/data/db/.neu-einrichten` an; nur damit entsteht beim ersten Start eine neue, und das
Backend entfernt die Marke danach. War TubeVault hier schon eingerichtet (`config/.eingerichtet`), hält das Skript
stattdessen an; `--neu` erlaubt es bewusst. Eine vorhandene Datenbank sichert es vor jedem Aktualisieren.

Probe: `curl -s http://127.0.0.1:{{port:docker-compose.yml/tubevault-backend}}/api/system/health` auf dem Pi antwortet,
und die Oberfläche über den [[Vorbau]] des Pi zeigt Bibliothek und Abos.

### 4. Zeitpläne auf dem Pi

Drei Einträge in der crontab des Benutzers, der TubeVault betreibt (`crontab -e`):

```
*/5 * * * * curl -sf -X POST "http://localhost:{{port:docker-compose.yml/tubevault-backend}}/api/subscriptions/tick" >> /tmp/tubevault-cron.log 2>&1
0 */6 * * * {{wurzel}}/scripts/refresh_cookies.sh >> {{wurzel}}/logs/cookies-refresh.log 2>&1
0 3 * * 0 {{wurzel}}/scripts/backup_db.sh >> {{wurzel}}/logs/backup.log 2>&1
```

Probe: `crontab -l` zeigt die drei Zeilen; nach fünf Minuten steht in `/tmp/tubevault-cron.log` kein Fehler.

### 5. Leitstelle und Nachvertoner

Frisch unter Einstellungen im Tab KI "Weg zum KI-Dienst" auf "Über die [[Leitstelle]]" stellen, im Tab Dienste ihre
Adresse über HTTPS (etwa `https://<pi>:8531/v1`) und ihren Schlüssel eintragen; dem Zertifikat vertraut das Backend über die Hausstelle
(`{{umgebung:NACHVERTONER_CA}}`, im Container `TUBEVAULT_CA_DATEI`). Dort steht auch "Sprachmodell über die
Leitstelle" (Vorgabe `qwen/qwen3-next-80b`): mit diesem Modell fragt TubeVault Textaufgaben an, die Leitstelle wählt
nie selbst; zur Wahl stehen die Sprachmodelle, die die Leitstelle TubeVault anbietet. Die Einbettung nennt ihr Modell
fest (`text-embedding-bge-m3`), auch das muss die Leitstelle TubeVault anbieten. In der
[[Vertonung]] dem Nachvertoner die Stimmen freigeben, die er nutzen darf.

Neukodieren (abspielbare Fassung, Ton als mp3, m4a, flac oder ogg, Ton ohne Werbung) lässt TubeVault von einem Mac
rechnen, wenn die Leitstelle einen ffmpeg-Dienst bereit meldet. Dafür unter Einstellungen im Tab Dienste "Umwandeln mit ffmpeg"
auf "Mac über die Leitstelle, sonst hier" lassen und als "Eigene Adresse für den Mac" die Adresse eintragen, unter der
der Mac TubeVault erreicht (`https://tube.<pi>.lan`): ffmpeg auf dem Mac liest die Quelle von dort über eine einmalige
Marke, das Ergebnis holt TubeVault über die Leitstelle zurück; die Marke reist als eigener Schlüssel (`tvq_`), nur damit
lässt der [[Vorbau]] den Mac auf `/api/ffmpeg/quelle/*` ohne Anmeldung durch. "ffmpeg-Dienst der Leitstelle" nennt den
Dienst, wie die Leitstelle ihn führt (Vorgabe `klangwerk-ffmpeg`). Die Leitstelle muss TubeVault die Fähigkeit "Medien
umwandeln" erlauben. Ist kein Mac bereit, die Leitstelle nicht erreichbar oder bricht der Lauf auf dem Mac ab, rechnet
ffmpeg wieder hier; die Auftragsanzeige nennt in beiden Fällen den Fortschritt und wo gerechnet wird. Einfache Läufe
(Umpacken, Zusammenführen nach dem Laden, Vorschaubilder, Messen) bleiben immer hier.

Probe: `docker logs tubevault-nachvertoner` zeigt, dass er Aufträge abholt, und eine Frage an die KI in TubeVault bekommt
eine Antwort. Eine abspielbare Fassung zeigt im Fortschritt "Mac", solange ein Mac rechnet.

## Sicherung und Rückspielen

Die Datenbank sichert `scripts/backup_db.sh` über die Schnittstelle (`VACUUM INTO`) nach
`{{umgebung:TUBEVAULT_MEDIEN}}/exports/backups`; den Ordner liest das Skript aus der `.env`. Ob eine neue Sicherung
entsteht, entscheidet TubeVault selbst nach dem Alter der jüngsten, nicht der Takt des Aufrufs:

- regelmäßig (Zeitplan sonntags um 3 Uhr, Schritt 4): frühestens am siebten Kalendertag nach der jüngsten Sicherung;
- vor dem Ausrollen: im Klon `scripts/backup_db.sh --vor-ausrollen`, solange die bisherige Fassung noch läuft; es
  sichert nur, wenn die jüngste älter als 24 Stunden ist;
- ohne Zeitplan stößt TubeVault die regelmäßige Sicherung selbst an (`TUBEVAULT_SICHERUNG_SELBST`, auf dem Pi durch
  `deploy/hausdienste.compose.yml` aus);
- von Hand: Einstellungen, Tab Sicherung, "Jetzt sichern";
- nie ohne Änderung: sind Datenbank und `-wal` älter als die jüngste Sicherung, entsteht keine neue;
- jeder Lauf behält höchstens drei Stände (`tubevault_backup_*.db`, nach Änderungszeit), auch wenn keine neue entsteht;
  andere Dateien im Ordner fasst er nicht an.

Die Werte stehen in `backend/app/config.py`; in der `.env` überschreiben sie `TUBEVAULT_SICHERUNG_ABSTAND_TAGE`,
`TUBEVAULT_SICHERUNG_VOR_AUSROLLEN_AB_STUNDEN` und `TUBEVAULT_SICHERUNG_BEHALTEN` (danach `docker compose up -d`). Was
ein Lauf getan hat, steht in `logs/backup.log`. Das Werkzeug Sicherungen holt den Ordner auf den Mac. Die Nutzerdaten
schreibt TubeVault zusätzlich täglich als Dateien nach `exports/userdata`. Videos, Ton und Untertitel auf der großen
Platte werden nicht gesichert.

Zurückspielen: Einstellungen, Tab Sicherung. Startet TubeVault nicht mehr, im Klon:
`docker compose stop tubevault-backend`, dann
`docker compose run --rm --no-deps tubevault-backend python -m app.zurueckspielen` (ohne Namen zeigt es die Sicherungen,
mit Namen spielt es eine zurück und hebt die bisherige Datei daneben auf), dann
`docker compose start tubevault-backend`; Probe wie in Schritt 3.

## Wenn etwas klemmt

- Nach dem Aktualisieren antwortet die KI nicht und `docker compose ps` zeigt keinen Nachvertoner: in der `.env` fehlt
  `COMPOSE_FILE` (Schritt 2).
- `docker compose` meldet "required variable ... is missing": die `.env` fehlt oder ihr fehlt eine Angabe (Schritt 2).
- Downloads scheitern: die Anmeldedaten sind abgelaufen (`logs/cookies-refresh.log`), oder der Token-Dienst läuft nicht
  (`docker compose ps`).
- Die wöchentliche Sicherung scheitert: `logs/backup.log`; die Schnittstelle unter Port
  {{port:docker-compose.yml/tubevault-backend}} muss auf dem Pi unter 127.0.0.1 antworten. Keine neue Sicherung ohne
  Fehler: `logs/backup.log` nennt den Grund (nicht fällig oder unverändert).
- Der Nachvertoner arbeitet nicht: Schlüsseldatei oder Zertifikat der Hausstelle fehlen (`docker logs tubevault-nachvertoner`),
  oder die Vertonung ist nicht erreichbar.
- Umwandlungen laufen immer hier, obwohl ein Mac bereit ist: `docker logs tubevault-backend | grep FFMPEG` nennt den
  Grund (Einstellung "Immer hier", eigene Adresse leer, Leitstelle nicht erreichbar oder Dienst nicht bereit).
- Neue Netze lassen sich nicht anlegen: siehe [[Grundlage Pi]], Adressbereiche für Docker-Netze.
- Oben auf jeder Seite steht "TubeVault wartet auf die Datenbank" mit dem Grund: Index-Laufwerk eingehängt? Die
  Datenbank gehört nach `{{umgebung:TUBEVAULT_INDEX}}/data/db/tubevault.db` (sonst aus der Sicherung zurückspielen,
  siehe oben). Ist sie wieder da, geht es innerhalb etwa einer Minute von selbst weiter. Eine neue legt nur die bewusste
  Einrichtung an (Marke `.neu-einrichten`).
- Der Grund lautet "eine andere Datenbank als zuletzt": Unter dem Laufwerk liegt eine alte Datei, oder jemand hat sie von
  Hand getauscht. War das gewollt, `{{wurzel}}/config/datenbank.json` löschen.
- Oben steht, die große oder die schnelle Platte fehle oder sei fast voll: Downloads warten und laufen danach von selbst
  weiter. Unter 2 GB freiem Platz lädt TubeVault nichts.
- Logs: `{{umgebung:TUBEVAULT_INDEX}}/data/logs`, `fehler-*.log` nur mit Fehlern. Alle zusammen bleiben unter der Grenze
  aus Einstellungen, Wartung (höchstens 1 GB, samt den Ausgaben der Container und den Logs der Skripte).
- Das Protokoll meldet "[BESTAND] ... nichts als fehlend markiert": Medienordner nicht erreichbar oder auf einmal fehlt
  mehr als 2 % (Netzlaufwerk weg, Platte nicht eingehängt). Videos, Musik und eigene Videos bleiben unverändert; ist
  das Laufwerk zurück, läuft beim nächsten Start bzw. Einlesen alles normal. Wer bewusst viele Dateien von Hand
  gelöscht hat, markiert sie mit `POST /api/system/cleanup-ghosts?force=true`.

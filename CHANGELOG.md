# Changelog

Alle nennenswerten Änderungen an NetWatch, neueste Version zuerst.
Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionen nach
[Semantic Versioning](https://semver.org/lang/de/). Die Versionen 1.1.0 bis 1.4.0 wurden
nachträglich aus der Git-Historie zugeordnet; das Datum ist jeweils das des letzten Commits
der Version.

| Version | Datum | Das Wichtigste |
|---|---|---|
| [1.8.1](#181--2026-12-24) | 2026-12-24 | Docker: `init: true` räumt liegengebliebene `mtr`-Prozesse (Zombies) auf |
| [1.8.0](#180--2026-11-15) | 2026-11-15 | Glasfaser: keine DSL-Werte mehr als aktuell, Glasfaser-Router als Messziel, Messgrenze im Heimnetz statt falscher „Drosselung“ |
| [1.7.2](#172--2026-11-12) | 2026-11-12 | Monatsbericht wird nach Monatsende abgeschlossen – der letzte Tag fehlte bisher |
| [1.7.1](#171--2026-11-05) | 2026-11-05 | Dashboard zeigt alle Zeiten in Schweizer Ortszeit statt UTC; Tagesstatistik als UTC-Tage beschriftet |
| [1.7.0](#170--2026-11-05) | 2026-11-05 | Router-Störungen (Stecker, Kabel, Neustart) zählen nicht mehr als Provider-Ausfall – auch rückwirkend |
| [1.6.2](#162--2026-10-02) | 2026-10-02 | Offene Ausfälle enden bei der ersten Messung mit Verbindung (1.6.1 schloss sie bei kurzen Neustarts zu spät) |
| [1.6.1](#161--2026-10-02) | 2026-10-02 | Ausfälle, die ein Neustart offen liess, werden beim Start geschlossen – keine falschen Ausfallzeiten bis Mitternacht mehr |
| [1.6.0](#160--2026-09-27) | 2026-09-27 | Provider-Nachweis korrigiert: Router-Belege aus dem Protokoll, nur der Messzeitraum, keine VPN-Meldungen |
| [1.5.0](#150--2026-09-24) | 2026-09-24 | IP-Wechsel korrekt gezählt, keine Messlücken mehr durch die IP-Abfrage, Telegram-Meldung nach Ausfall, schlankere Datenbank |
| [1.4.0](#140--2026-09-02) | 2026-09-02 | Export-Button im Dashboard, Fazit auf Seite 1 des Provider-Nachweises, Ausfälle des laufenden Tages werden mitgezählt |
| [1.3.0](#130--2026-08-15) | 2026-08-15 | DNS-Prüfungen unabhängig vom lokalen Resolver, Ausschluss eigener Ursachen im Nachweis, Docker-Statistik als Zusatzbeleg |
| [1.2.0](#120--2026-08-08) | 2026-08-08 | FritzBox-Protokoll als zentraler Beleg, keine Fehlalarme mehr durch einzelne verlorene Gateway-Pings |
| [1.1.0](#110--2026-07-26) | 2026-07-26 | Docker-Betrieb, Datenbank-Aufräumen, Vertragsvergleich mit drei Vertragswerten |
| [1.0.0](#100--2026-06-22) | 2026-06-22 | Erste Version |

## [Unreleased]

### Behoben
- **Ausfallzeit rund um Mitternacht.** Ein Ausfall zählte nur am Tag, an dem er begann, und
  höchstens bis Mitternacht UTC: Von einem Ausfall von 20 bis 8 Uhr fehlten sieben Stunden, drei
  Tage ohne Internet ergaben fünf Stunden. Ausfälle in der ersten Stunde nach Mitternacht (im Sommer
  in den ersten zwei) fehlten in der Tagesstatistik ganz. Damit waren auch Verfügbarkeit,
  Monatsbericht und Provider-Nachweis zu gut. Störungen, die sich überschneiden, zählten dafür
  doppelt. Beim ersten Start nach dem Update berichtigt NetWatch die gespeicherten Tage. Fertige
  PDF-Berichte bleiben, wie sie sind.
- **Dashboard ohne Verbindung zu NetWatch.** War das Messgerät nicht erreichbar, zeigte eine offene
  Seite „OK“, 100 % und null Ausfälle. Jetzt bleiben die letzten Werte stehen, und eine Meldung sagt,
  dass sie nicht aktuell sind.
- **Diagramme.** In der Tagesstatistik fehlte der Balken bei Tagen unter 95 %, also gerade bei den
  schlimmsten. Paketverluste waren auf der Seite „Paketverlust“ dünner als ein Bildpunkt. „30 Tage“
  auf der Seite „Geschwindigkeit“ zeigte nur die letzten 1000 Messungen, das sind drei Wochen.
- **Dashboard ohne Internet.** Schriften und Chart.js kommen von fremden Servern und hielten die
  Seite auf. Während eines Ausfalls blieb sie leer oder zeigte keine einzige Zahl. Zahlen,
  Ereignisse und Tabellen erscheinen jetzt auch ohne Internet, anstelle der Diagramme steht
  ein Hinweis.
- **Dashboard auf dem Handy.** Zwei Karten der Übersicht ragten über den Rand, und breite
  Tabellen waren abgeschnitten, ohne dass man sie seitlich schieben konnte.
- Die leere Seite „Geschwindigkeit“ versprach einen Test alle 15 Minuten. Der Abstand ist aber
  einstellbar (`speedtest.interval_seconds`).
- **Installation mit `install.sh`.** Die Skripte waren im Repo nicht als ausführbar markiert,
  `sudo ./install.sh` schlug nach dem Klonen fehl. `rsync` fehlte in der Paketliste, und der
  am Ende angezeigte Befehl für den PDF-Bericht brach mit einem Fehler ab. Fehlt die
  `config.yaml`, sagt es das Skript jetzt, bevor es Pakete installiert. Wer die Skripte im Klon
  mit `chmod +x` ausführbar gemacht hat, braucht vor dem nächsten `git pull` einmal
  `git checkout -- install.sh update.sh`.
- **Dienst durfte nicht überall pingen.** Wo der Kernel `ping` nicht allen Benutzern erlaubt
  (`net.ipv4.ping_group_range`), meldete NetWatch unter systemd den Router und alle IP-Adressen
  dauernd als nicht erreichbar, und `mtr` schlug fehl. Der Dienst bekommt das nötige Recht jetzt
  selbst (`AmbientCapabilities`).
- `install.sh` warnte vor fehlenden Programmen, die es gleich danach selbst installiert, und bei
  jedem Lauf vor einem Recht, das NetWatch nicht braucht. `update.sh` zeigte als Version immer
  „unknown“.
- **Abgebrochenes Update.** Misslang bei `update.sh` ein Schritt, zum Beispiel weil das Internet
  fehlte, blieb NetWatch ausgeschaltet. Die Pakete lädt es jetzt, bevor es den Dienst stoppt, und
  nach einem Fehler startet es ihn wieder.
- **Datenverlust bei erneuter Installation.** Ein zweiter Lauf von `install.sh` löschte Datenbank,
  Nachweise, Logs und Berichte unter `/opt/netwatch`. `install.sh` und `update.sh` ersetzten die
  eigene `config.yaml` durch die aus dem Klon. Fehlte sie dort, löschten sie die eigene, und
  `update.sh` brach ab, während der Dienst gestoppt war.
- **Provider-Nachweis ohne eigenen DNS-Server.** Der Bericht verwies auf Zahlen zum lokalen
  Resolver, auch wenn gar keiner gemessen wird.
- **Neustart während eines Ausfalls.** War kurz vor dem Ausfall der Router weg, blieb auch ein
  langer Provider-Ausfall als Router-Störung gespeichert. Von einem Ausfall über zwölf Stunden
  blieben nur die ersten zwölf übrig.
- **Nachweisdatei pro Ereignis.** Begann während eines Ausfalls ein zweites Ereignis oder startete
  NetWatch mittendrin neu, fehlte für den Ausfall die JSON-Datei unter `data/evidence/`. Stellt
  sich ein Ausfall später als Router-Störung heraus, kommt jetzt eine zweite Datei mit der
  berichtigten Einstufung dazu.
- **Antwort des IP-Dienstes.** Das Dashboard setzte sie ungeprüft in die Seite ein, ein
  manipulierter Dienst hätte dort Skripte ausführen können. Gespeichert wird jetzt nur noch eine
  gültige IP-Adresse.
- **IP-Wechsel, die keine waren.** Antwortete `api.ipify.org` nicht, trug NetWatch vom zweiten
  Dienst die IPv6-Adresse als IPv4 ein. Das zählte als zwei Wechsel.
- Spitze Klammern in `contract_note` oder in einer Meldung der FritzBox verschwanden im
  Provider-Nachweis oder brachen den Export ab.
- Die Ausfallzeit auf der Seite „ISP-Nachweise“ enthält auch lokale Ausfälle und heisst jetzt
  „Ausfallzeit gesamt“.
- Die Seite „Geschwindigkeit“ nannte eine Leitung mit hoher SNR-Marge „providerseitig konservativ
  konfiguriert“. Das lässt sich nicht belegen. Jetzt steht dort nur der Messwert mit dem Rat,
  beim Provider nachzufragen.

### Geändert
- **Bei systemd gilt nur noch `/opt/netwatch/config/config.yaml`.** Änderungen an der `config.yaml`
  im Klon übernehmen `install.sh` und `update.sh` nicht mehr, sobald NetWatch installiert ist.
- **Vorlage `config.example.yaml`.** Das Messziel „Lokaler Resolver“ ist auskommentiert. Ohne
  eigenen DNS-Server auf dem Gerät war es dauernd nicht erreichbar. Wer AdGuard oder Pi-hole
  betreibt, nimmt die Kommentarzeichen wieder weg. `fritzbox.vendor`, die Vertragswerte für den
  Upload, `dashboard.debug` und die vier `…warning…`-Schwellen sind entfernt, NetWatch wertet
  sie nirgends aus. Bestehende `config.yaml` bleiben gültig.
- **README neu, kürzer und mit Bildern.** Berichtigt sind unter anderem: Die Datenbank ist nicht
  manipulationssicher. Einen Modus für andere TR-064-Router gibt es nicht. Der Export-Befehl
  läuft nur im Programmordner. Neu beschrieben ist der Start mit Docker.
- Fünf Python-Pakete, die NetWatch nie benutzt hat, werden nicht mehr installiert: `aiohttp`,
  `aiosqlite`, `pydantic`, `schedule` und `pytest-asyncio`.
- Die CI testet auch mit Python 3.13, der Version im Docker-Image, und mit 3.14. Der Workflow hat
  nur noch Leserechte.

## [1.8.1] – 2026-12-24

### Behoben
- **Docker: Zombie-Prozesse.** `mtr` lässt pro Lauf einen Hilfsprozess zurück, den im Container
  niemand abräumte (482 Stück in 24 Stunden). `init: true` in der Compose-Datei setzt einen
  kleinen Init-Prozess als PID 1 ein, der sie aufräumt. Zum Übernehmen reicht
  `docker compose up -d`, ein neues Image ist nicht nötig.

## [1.8.0] – 2026-11-15

Seit dem 06.11.2026 um 20:49 Uhr läuft der Anschluss über Glasfaser. Die FritzBox hängt jetzt
hinter einem Glasfaser-Router und meldet über TR-064 als „Sync“ nur noch ihren WAN-Port
(1000/1000 Mbit/s), SNR und Dämpfung stehen auf 0, ein DSL-Linkstatus fehlt.

### Behoben
- **Speedtest-Log meldete Drosselung gegen den WAN-Port.** 84 von „1000 Mbit/s Sync“ = 8 %
  hätte als Drosselung gegolten. Bei Glasfaser wird der Speedtest jetzt mit dem Vertragswert
  verglichen, gedeckelt durch die Anbindung des Messgeräts. Ohne Vertragswert gibt es keinen
  Vergleich. Bei DSL bleibt der Vergleich mit der Sync-Rate wie bisher.
- **Dashboard und Provider-Nachweis zeigten Glasfaser-Werte als DSL-Werte.** Die Karte
  „DSL-Leitungsdiagnose“ ist bei Glasfaser ausgeblendet. Statt „Leitung Sync“ zeigt die
  Speed-Seite eine Glasfaser-Karte: Vertragswert bzw. Messgrenze, WAN-Port mit dem Hinweis
  „keine Leitungsrate“, Anteil, Verbindung. Speedtests vom 06.11. bis heute tragen in der
  Datenbank noch „Sync 1000“. Die Datenbank bleibt unverändert, die API gibt diese Werte
  aber nicht mehr als Sync aus.
- **Provider-Nachweis bei Glasfaser:** Das Kapitel „DSL-Leitung“ heisst jetzt „Anschluss
  (Glasfaser)“. Es enthält Anschlussart, WAN-Port, die Erreichbarkeit des Glasfaser-Routers,
  die Messgrenze und – falls im Messzeitraum – die Werte des **früheren DSL-Anschlusses**
  (Ø Sync, phys. Maximum, SNR, Dämpfung). „Leitungsstabilität“ erklärt, dass es bei Glasfaser
  keine Resyncs gibt. Router-Meldungen nennen „DSL-Synchronisation“ nur, wenn es solche
  Meldungen im Zeitraum gibt. Die CSV der FritzBox-Werte hat eine neue Spalte `line_type`
  (`dsl`/`fiber`).

### Neu
- **Anschlussart pro Messzeile** (`src/access.py`): DSL, sobald die FritzBox einen
  DSL-Linkstatus oder echte Leitungswerte meldet. Das gilt auch während eines DSL-Ausfalls.
  Sonst gilt Glasfaser. Die DSL-Historie bis zum 06.11. bleibt dadurch korrekt auswertbar.
  Konfiguration: `fritzbox.access_type` (`auto`/`dsl`/`fiber`) und `fritzbox.access_since`
  (Beginn des aktuellen Anschlusses). Der Vertragsvergleich im Nachweis nimmt nur Messungen
  ab diesem Zeitpunkt. Ältere stehen als „früherer Anschluss“ daneben.
- **Glasfaser-Router als Messziel** (`targets.local`, Typ `upstream`, z. B. 192.168.1.1).
  War er während eines Internet-Ausfalls mindestens zweimal nicht erreichbar und dauert der
  Ausfall höchstens 5 Minuten, ist es eine **Störung am Glasfaser-Router** (Typ „Lokal“). Das
  ist dieselbe Regel wie seit 1.7.0 für die FritzBox. Länger bleibt es ein Provider-Ausfall.
  Bei einem echten Provider-Ausfall antwortet der Glasfaser-Router weiter. Die Erkennung läuft
  in Echtzeit und rückwirkend, sobald Messungen des Ziels vorliegen.
- **Messgrenze im Heimnetz** (`speedtest.local_link_mbps`). Hängt das Messgerät hinter einer
  100-Mbit-Strecke (z. B. Dose mit nur 2 statt 4 Adernpaaren), zeigt der Speedtest höchstens
  ~94 Mbit/s. Vertragswerte darüber gelten im Nachweis als „nicht messbar“ statt als
  Abweichung. Ohne Wert erkennt NetWatch so einen Deckel aus den Messwerten und gibt ihn als
  Hinweis aus.
- `fritzbox.contract_note`: Freitext zu den Vertragswerten (z. B. „vorläufig“), erscheint im
  Dashboard und im Nachweis.
- `/api/fritzbox/latest` liefert zusätzlich `line_type`, `access_label`, `access_since`,
  `local_link_mbps`, `speed_reference_mbps`, `speed_reference_capped` und `contract_note`.
  Die Rohwerte bleiben unverändert (Grafana und Statusboard lesen sie weiter).
- Tests: `tests/test_fiber.py` (17 Tests mit den echten Werten vom 06.11.2026).

## [1.7.2] – 2026-11-12

### Behoben
- **Dem Monatsbericht fehlte der letzte Tag.** Der tägliche Lauf um 06:00 schrieb nur den
  Bericht des *laufenden* Monats neu; die letzte Fassung eines Monats entstand also am Morgen
  des Monatsletzten. Dem September-Bericht fehlten so sechs Provider-Ausfälle vom 30.09.,
  darunter der längste des Monats (22m 43s). Jetzt wird der Bericht des Vormonats einmal nach
  Monatsende neu erzeugt (nur wenn es ihn gibt und er vor dem 1. geschrieben wurde). Die
  Berichte September und Oktober 2026 wurden am 12.11. von Hand neu erzeugt; die alten Fassungen
  liegen als `*_vor-korrektur.pdf` daneben.
- Changelog: fehlender Vergleichslink für 1.7.1 ergänzt.

## [1.7.1] – 2026-11-05

### Behoben
- **Dashboard zeigte UTC als Ortszeit.** Die Datenbank speichert alle Zeiten in UTC, das
  Dashboard schnitt die Zeitstempel aber nur ab. Der ISP-Ausfall von 20:32 Uhr stand deshalb als
  „19:32“ in der Liste – eine Stunde daneben (im Sommer zwei). Jetzt rechnet der Browser jede
  Zeit in Schweizer Ortszeit um (Europe/Zurich, Sommer-/Winterzeit automatisch), egal in welcher
  Zeitzone das anzeigende Gerät steht: Ereignisliste, letzte Ereignisse, ISP-Seite, Speedtest
  („Gemessen …“ und Tabelle), Traceroutes, IP-Historie, „Aktualisiert …“ sowie die Achsen aller
  Verlaufsdiagramme. Neues Format: `05.11.2026 20:32`, auf Diagrammachsen `05.11. 20:32`.
- **„Geschwindigkeit nach Tageszeit“** ordnet die Messungen nach der Schweizer Stunde ein, nicht
  mehr nach der Zeitzone des Browsers.
- `/api/latency_chart` liefert die Zeitstempel jetzt vollständig mit Offset (`…+00:00`) statt
  abgeschnitten auf `YYYY-MM-DDTHH:MM`; die Umrechnung macht das Dashboard.

### Geändert
- **Tagesstatistik ehrlich beschriftet.** Die Tage werden weiterhin nach UTC gerechnet (00:00–24:00
  UTC = 01:00–01:00 Uhr Winterzeit, 02:00–02:00 Uhr Sommerzeit). Die Spalte heisst jetzt „Tag (UTC)“,
  ein Hinweis über dem Diagramm erklärt, dass ein Ausfall kurz nach Mitternacht beim Vortag steht.
- Tests: `tests/test_dashboard_times.py` prüft die vollständigen API-Zeitstempel und dass das
  Template umrechnet statt abschneidet.

## [1.7.0] – 2026-11-05

### Behoben
- **Router-Störungen wurden als Provider-Ausfall gezählt.** Am 05.11.2026 stiess jemand an den
  Router, danach wurde er per Netzstecker neu gestartet. NetWatch zählte beides als ISP-Ausfall,
  denn es sah „Router erreichbar, Internet nicht“ – genau so sieht es aber auch aus, wenn die
  DSL-Leitung nach einem Stoss oder Neustart neu synchronisiert. Neu gilt: War der Router selbst
  in den **60 Sekunden vor** dem Internet-Ausfall nicht erreichbar (oder endete gerade ein lokaler
  Ausfall) und dauert der Ausfall **höchstens 5 Minuten**, ist es eine **Störung am Router**
  (Typ „Lokal“), kein Provider-Ausfall. Bei einem echten Provider-Ausfall bleibt der Router
  durchgehend erreichbar. Länger als 5 Minuten bleibt es ein Provider-Ausfall (z. B. Router
  während eines echten Ausfalls neu gestartet, Internet danach immer noch weg).
- **Erkennung in Echtzeit und rückwirkend.** Der Classifier stuft neue Fälle sofort richtig ein
  (die Telegram-Meldung stimmt also schon). Beim Start und alle ~8 Minuten prüft NetWatch
  zusätzlich alle alten ISP-Ausfälle anhand der gespeicherten Messungen und korrigiert sie; die
  Tagesstatistik der betroffenen Tage wird neu berechnet. Ursprünglicher Typ, Beschreibung und
  Begründung bleiben in `extra_json` erhalten.
- **Kein 10-Sekunden-„ISP-Ausfall“ mehr nach jedem kurzen lokalen Ausfall.** Die externen Ziele
  galten erst nach drei erfolgreichen Messungen als erholt; kam das Gateway zurück, war das
  Internet oft sofort wieder da, aber NetWatch meldete noch ~10 s „ISP-Ausfall“. Ein
  Provider-Ausfall beginnt jetzt nur, wenn in der aktuellen Messung wirklich kein externes Ziel
  antwortet. Sechs solche Geister-Ereignisse (22.09.–01.11.2026) korrigiert die Rückwirkung.
- Datenbank: `upsert_event` übernimmt beim Aktualisieren auch den Ereignistyp.

## [1.6.2] – 2026-10-02

### Behoben
- **1.6.1 schloss offene Ausfälle viel zu spät.** Als Ende galt die letzte Messung vor einer
  Messlücke von über 2 Minuten – ein Pi-Neustart hinterlässt aber nur rund eine Minute Lücke, also
  lief die Suche bis zur 12-Stunden-Grenze. Jetzt endet ein Ausfall bei der **ersten Messung, die
  wieder Verbindung zeigt** (lokaler Ausfall: Gateway erreichbar; Provider-Ausfall: externe IPs;
  DNS-Ausfall: DNS-Ziele). Nur für Ereignisse ohne solches Signal (Paketverlust, Latenz) gilt die
  Lücken-Regel, jetzt mit 30 Sekunden. Test mit dem Ablauf vom 01.10.2026 ergänzt.

## [1.6.1] – 2026-10-02

### Behoben
- **Ausfälle blieben nach einem Neustart für immer offen.** Offene Ereignisse hält der Classifier
  nur im Speicher; wurde NetWatch oder der Pi während eines Ausfalls neu gestartet, schloss sie
  niemand mehr. Die Tagesstatistik zählte sie bis Mitternacht (UTC) als Ausfallzeit – am
  01.10.2026 machten zwei lokale Ausfälle während eines Umbaus so aus wenigen Minuten 443 Minuten,
  und der Status stand dauerhaft auf „PROBLEM“. Beim Start werden solche Ereignisse jetzt mit der
  letzten Messung vor der Neustart-Lücke beendet (Vermerk `closed_after_restart` im Ereignis) und
  die Tagesstatistik der betroffenen Tage neu berechnet.

## [1.6.0] – 2026-09-27

### Behoben
- **Provider-Nachweis zählte FritzBox-Meldungen ohne Zeitraum.** Das Router-Protokoll wurde ohne
  Datumsfilter gelesen und bei 500 Einträgen abgeschnitten. „500 Trennungen“ oder „164
  Verkabelungs-Meldungen“ stammten dadurch aus mehreren Monaten. Jetzt zählt nur der Messzeitraum.
- **Router-Bestätigung der Ausfälle war falsch.** Sie beruhte auf dem per TR-064 abgefragten
  WAN-Status, der einem Abriss hinterherhinkt und im entscheidenden Moment noch „Connected“ meldet.
  Der Bericht wies dadurch z. B. „0 bestätigt“ bzw. „13 von 60“ aus, obwohl das Protokoll 60 von 62
  Ausfällen sekundengenau belegt („Keine DSL-Synchronisierung“ → „Internetverbindung wurde
  getrennt“). Bestätigt wird jetzt über das Ereignisprotokoll (±90 s um den Ausfall).
- VPN-Meldungen einzelner Geräte („WireGuard-Verbindung … wurde getrennt“) zählten als
  Leitungstrennung – im Bericht und bei der Einordnung neuer Protokolleinträge.
- Kapitel „Router-Protokoll“ trennt jetzt echte Trennungen („Internetverbindung wurde getrennt“,
  „Keine DSL-Synchronisierung“) von den Fehlermeldungen der Neueinwahl, statt alles als
  „Leitungsabrisse pro Tag“ zu summieren.
- Methodik nannte fest „Durchsatz alle 15 Minuten“ und „direkt am Router“; beides kommt jetzt aus
  der Konfiguration bzw. ist neutral formuliert („per Netzwerkkabel mit dem Router verbunden“).

### Geändert
- Das Kapitel zu den Verkabelungs-Hinweisen der FritzBox ist neutral formuliert (die Ursache lässt
  sich aus der Meldung allein nicht der Hausinstallation zuordnen) und über
  `reports.provider_show_cabling` abschaltbar; die folgenden Kapitel rücken dann nach.
- Die spekulative Deutung der SNR-Marge („konservativ konfigurierte Leitung“) ist entfernt.
- Die Router-CSV im Nachweis enthält nur noch den Messzeitraum und keine VPN-Meldungen.

### Hinzugefügt
- 7 Tests für den Provider-Nachweis (Zeitraum, VPN, Bestätigungsfenster, Kapitelnummern,
  kompletter Bericht mit und ohne Verkabelungs-Kapitel).

## [1.5.0] – 2026-09-24

### Behoben
- **IP-Wechsel falsch gezählt:** Scheiterte die Abfrage der öffentlichen IP (z. B. während
  eines Ausfalls), wurde „keine IP" als Wechsel gespeichert und die Rückkehr als zweiter. Der
  Monatsbericht zeigte dadurch ~169 „IP-Wechsel", tatsächlich waren es 15. Gescheiterte
  Abfragen gelten jetzt als „unbekannt" (die letzte bekannte Adresse bleibt). Bericht und
  Dashboard zählen nur echte Wechsel zwischen bekannten Adressen, auch bei bereits
  gespeicherten Altdaten (diese bleiben unverändert). Der Bericht betrachtet jetzt wirklich nur
  den Berichtsmonat statt der letzten 200 Einträge.
- **Messlücken durch die IP-Abfrage:** Sie lief synchron in der Messschleife (3 Anbieter × 10 s
  Timeout). Ein hakender Abfragedienst hielt die Messung bis ~60 s an, ausgerechnet bei
  Netzproblemen. Sie läuft jetzt im Hintergrund (Timeout 5 s).
- `vacuum_interval_days` wurde ignoriert, VACUUM lief täglich (schreibt die ganze ~1-GB-Datei
  neu und blockiert währenddessen). Jetzt wie konfiguriert, Merker in `database/.last_vacuum`.
- traceroute/mtr: Bei einem Fehlschlag stand im Log nur „failed: None", jetzt mit Exit-Code
  und Fehlermeldung.

### Geändert
- Telegram: neue Filter `only_closed`, `event_types`, `min_duration_seconds` und eine kurze
  deutsche Meldung („✅ Internet wieder da – war 5 min 35 s weg · 22:11–22:17 Uhr · Ursache:
  Leitung/Provider"). Versand im Hintergrund mit Wiederholungen, weil DNS direkt nach einem
  Ausfall oft noch hakt. Token und Chat-ID auch aus der Umgebung
  (`NETWATCH_TELEGRAM_BOT_TOKEN`/`BOT_TOKEN`, `…_CHAT_ID`/`CHAT_ID`).
- Docker: `NET_ADMIN` entfernt (nicht nötig, NetWatch liest nur die Routing-Tabelle).
  `mem_limit` und Healthcheck stehen jetzt im Repo. Hostspezifisches gehört in
  `docker-compose.override.yml` (git-ignoriert).
- Datenbank-Migration v11: Index `idx_measurements_target` entfernt. Alle Ziel-Abfragen filtern
  auch nach Zeit, das deckt der Zeit-Index ab. An einer Kopie der echten Datenbank gemessen:
  Abfragen 0,005–0,016 s → 0,04 s, Datei ~256 MB (−24 %) kleiner nach dem nächsten VACUUM.
- Beispielkonfiguration: Speedtest alle 30 statt 15 Minuten (≈ 0,5 statt 1 GB Datenvolumen pro
  Tag).

## [1.4.0] – 2026-09-02

### Hinzugefügt
- Dashboard: Button **„Provider-Nachweis exportieren"** auf der Seite *ISP-Nachweise*. Er löst
  den Export (`/api/export/provider`) direkt aus, mit Zeitraum-Auswahl (7–90 Tage),
  Fortschrittsanzeige und Download-Links zu PDF und allen CSVs. Den Endpunkt gab es schon,
  aber ohne Bedienoberfläche.
- Provider-Nachweis: **„Fazit"** ganz oben auf Seite 1. Farbcodierte Gesamtbewertung
  (rot/orange/grün) mit den konkreten Befunden (Vertragsabweichung, per Router-Log bestätigte
  Leitungsabrisse, wahrscheinliche Drosselung, Leitungsinstabilität) und einer kompakten
  Kernbefund-Tabelle.
- `SECURITY.md` und CI-Workflow (Tests auf Python 3.11 und 3.12 bei jedem Push).

### Geändert
- Provider-Nachweis: alle Bezüge auf Paragraphen, Gesetze und Regulatoren entfernt (u. a.
  „Bundesnetzagentur", „Vfg 99/2021", „amtliches Messverfahren",
  „Minderungs-/Sonderkündigungsrecht", „Rechtlicher Hinweis"). Die Prozentwerte (90 %, 80 %)
  sind jetzt neutral als **gebräuchliche Richtwerte** ausgewiesen.
- Provider-Nachweis: Hinweise zum weiteren Vorgehen (Reklamation, Schlichtungsstelle)
  entfernt. Der Bericht geht an die Anbieterin selbst und bleibt rein sachlich.
- Provider-Nachweis besser lesbar: Seitenzahlen in der Fußzeile, durchgehende
  Kapitelnummerierung 1–8 mit Trennlinie unter jeder Überschrift, „Aufbau"-Zeile unter dem
  Fazit, Überschriften brechen nicht mehr allein am Seitenende um, Methodik als Kapitel 8 mit
  Stichpunkten ans Ende verschoben.
- Dokumentation mit echten Umlauten statt ae/oe/ue.

### Behoben
- Dashboard-Übersicht und Monats-Rollup zählten Ausfälle des **laufenden Tages** nicht:
  `daily_statistics` wurde nur einmal täglich *für gestern* berechnet. Heutige Ereignisse (am
  Monatsersten der ganze Monat) fehlten dadurch bis Mitternacht in „Ausfälle gesamt",
  „ISP-Ausfälle (aktueller Monat)", der Verfügbarkeits-Anzeige und im Provider-Nachweis. Der
  aktuelle Tag wird jetzt bei jedem Wartungs-Tick (~alle 8 min) und beim Start mitberechnet;
  laufende Ausfälle zählen dabei nur bis „jetzt" statt bis Tagesende.
- Übersicht: Das Ring-Label „30 Tage" zeigte tatsächlich die Verfügbarkeit des aktuellen
  Kalendermonats, es heißt jetzt „Monat".
- `/api/export/provider`: Ein ungültiger `days`-Parameter (z. B. `?days=abc`) führte zu
  HTTP 500. Er wird jetzt auf 1–365 begrenzt, nicht lesbare Werte fallen auf 14 zurück.

## [1.3.0] – 2026-08-15

### Hinzugefügt
- Config: `targets.*.nameserver`. DNS-Ziele können einen festen externen Nameserver direkt per
  IP abfragen statt des System- oder lokalen Resolvers. Die Beispielkonfiguration fragt die
  vier öffentlichen Domain-Checks über drei Betreiber ab (1.1.1.1, 8.8.8.8, 9.9.9.9) und führt
  den lokalen Resolver (AdGuard) als eigenes Diagnose-Ziel, das nie in die ISP- oder
  DNS-Ausfallwertung einfließt.
- Provider-Nachweis, Kapitel 8: Tabelle „Ausschluss eigener Ursachen" (Heimnetz, lokaler
  DNS-Resolver, andere Docker-Container, WLAN, Router-Neustart, Eigennutzung) mit Zahlen zur
  Erreichbarkeit des lokalen Resolvers im Messzeitraum.
- `Database.get_target_reachability()`: Erreichbarkeits-Statistik für ein einzelnes Ziel über
  einen Zeitraum (eine Abfrage statt aller Einzelmessungen).
- Optionale Docker-Statistik je Container als Zusatzbeleg: Ein Skript auf dem Host
  (`netwatch-docker-stats.sh` + systemd-Timer, alle 10 s) schreibt `docker stats` in eine
  Datei, die NetWatch nur liest (`src/docker_stats.py`). Bewusst ohne Docker-Socket im
  Container, weil dessen Einbindung praktisch Root-Rechte auf dem Host bedeutet. Die Werte
  werden bei jedem neuen Ereignis als Beweisdatei mitgeschrieben, siehe `DEPLOY-DOCKER.md`.

### Behoben
- Öffentliche DNS-Checks (`targets.public_domains`) nutzten ohne `nameserver`-Angabe den
  System-Resolver. Läuft NetWatch auf demselben Host wie ein lokaler Resolver
  (AdGuard/Pi-hole), liefen diese Checks faktisch durch ihn statt unabhängig. Die
  Anbieter-Ausfallerkennung war davon nie betroffen (reine ICMP-Checks auf IP-Adressen), die
  DNS-Fehler-Ereignisse potenziell schon.
- Das Beispiel-Ziel „Local DNS" (`host: 127.0.0.1`, Typ `dns`) prüfte nie den lokalen
  Resolver: „127.0.0.1" wurde als aufzulösender Name behandelt und lieferte immer NXDOMAIN,
  das Ziel stand dauerhaft auf „down".
- `NetworkMonitor.measure_all()` stürzte nach der `nameserver`-Erweiterung in jedem Messzyklus
  ab (`ValueError: too many values to unpack`), am selben Tag behoben.

### Entfernt
- `README.bl.md` (Baseldütsch-Übersetzung) samt Verweisen in `README.md` und `README.en.md`.

## [1.2.0] – 2026-08-08

### Hinzugefügt
- Provider-Nachweis: Das Ereignisprotokoll der FritzBox ist jetzt der zentrale, vom Messgerät
  unabhängige Beleg. Eigenes Kapitel mit allen Zwangstrennungen und Neuverbindungen im
  Zeitraum (Router-Meldung wörtlich).
- Provider-Nachweis: Jeder Anbieter-Ausfall wird mit dem WAN-Status der FritzBox im selben
  Moment abgeglichen und als „Leitungsabriss bestätigt" oder „Providernetz (Leitung lief)"
  eingeordnet.
- Provider-Nachweis: Abschnitt zur Abgrenzung der Ursachen. Anbieter-Ausfälle werden per ICMP
  an feste öffentliche IP-Adressen erkannt, ohne Namensauflösung; Durchsatz und Latenz gelten
  nur als ergänzender Beleg, weil Eigennutzung sie beeinflussen kann.

### Geändert
- Beispielkonfiguration: Ping- und DNS-Timeout 2 statt 5 s, damit nicht erreichbare Ziele den
  Zyklus nicht blockieren.

### Behoben
- Ein einzelner verlorener Gateway-Ping löste fälschlich `LOCAL_NETWORK_FAILURE` aus. Ein
  lokaler Ausfall zählt jetzt erst nach `failure_threshold` aufeinanderfolgenden Zyklen, wie
  bei der ISP-Erkennung; der Gateway wird mit 3 statt 1 Paket geprüft.
- Pings senden im Abstand von 0,2 s statt 1 s. Ein Ping mit 5 Paketen dauert so ~1 s statt ~4 s,
  der Messzyklus bleibt unter 5 s und erzeugt keine Fehlalarme mehr durch Überlauf.

## [1.1.0] – 2026-07-26

### Hinzugefügt
- Docker-Betrieb: `Dockerfile`, `docker-compose.yml` (Host-Netzwerk), `.dockerignore`,
  `DEPLOY-DOCKER.md`.
- Provider-Nachweis überarbeitet: Methodik-Abschnitt, Vertragsvergleich nach den drei
  Vertragswerten (Maximum, normalerweise verfügbar, Minimum), Verfügbarkeits- und
  Ausfall-Abschnitt mit Zeitstempeln, neue Ausfall-CSV; Tabellen brechen sauber um.
- Config: `contract_normal_*` und `contract_min_*` für Download und Upload (drei
  Vertragswerte), `database.measurement_retention_days`, `thresholds.min_affected_targets`.

### Geändert
- README auf Deutsch als Hauptsprache, englische Fassung als `README.en.md`.

### Behoben
- Datenbank wuchs unbegrenzt: Die Tabelle `measurements` wird jetzt nach
  `measurement_retention_days` (Standard 30) gekürzt, danach läuft VACUUM.
- Zu viele Ereignisse: Paketverlust- und Latenz-Ereignisse erst, wenn mindestens
  `min_affected_targets` (Standard 2) Ziele gleichzeitig betroffen sind.
- Der Monatsbericht wird über `reports.auto_generate`/`generate_time` jetzt wirklich
  automatisch erzeugt (die Einstellung wurde vorher ignoriert).

## [1.0.0] – 2026-06-22

### Hinzugefügt
- Kontinuierliche Erreichbarkeitsmessung (alle 5 s)
- Automatische Ausfall-Einordnung mit Confidence-Score
- FritzBox-TR-064-Anbindung (Sync-Rate, SNR, Dämpfung, Ereignisprotokoll)
- Selbstüberwachung (CPU, RAM, Temperatur, Zykluszeit)
- Manipulationserkennbare SQLite-Datenbank im WAL-Modus
- Provider-Nachweis als PDF und CSV, getrennt nach Hausverkabelung, DSL-Leitung und
  Anbieternetz
- systemd-Dienst mit `install.sh`
- Optionale Benachrichtigung per Telegram oder E-Mail

[Unreleased]: https://github.com/kaldox/netwatch/compare/v1.8.1...HEAD
[1.8.1]: https://github.com/kaldox/netwatch/compare/v1.8.0...v1.8.1
[1.8.0]: https://github.com/kaldox/netwatch/compare/v1.7.2...v1.8.0
[1.7.2]: https://github.com/kaldox/netwatch/compare/v1.7.1...v1.7.2
[1.7.1]: https://github.com/kaldox/netwatch/compare/v1.7.0...v1.7.1
[1.7.0]: https://github.com/kaldox/netwatch/compare/v1.6.2...v1.7.0
[1.6.2]: https://github.com/kaldox/netwatch/compare/v1.6.1...v1.6.2
[1.6.1]: https://github.com/kaldox/netwatch/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/kaldox/netwatch/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/kaldox/netwatch/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/kaldox/netwatch/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/kaldox/netwatch/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/kaldox/netwatch/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/kaldox/netwatch/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/kaldox/netwatch/releases/tag/v1.0.0

# Faktenstand – Website

Statische Website mit öffentlicher Statistik zu Deutschland. Hauptquelle ist Eurostat, dazu Statistisches Bundesamt (GENESIS), Regionaldatenbank, Bundesbank, EZB, OECD, KBA, BAMF, UBA, Energy-Charts und Europace (Übersicht auf der Seite Über, aus den Steckbriefen erzeugt).

## Ansehen

`dist/index.html` im Browser öffnen. Die Seiten funktionieren ohne Server, die Daten stehen in den HTML-Dateien.

## Aufbau

| Ordner/Datei | Inhalt |
|---|---|
| `config.yaml` | Name, Preisjahr für reale Werte, Vergleichsländer, Themenliste |
| `content/<thema>.yaml` | Steckbriefe der Grafiken (`grafiken`) und Texte der Seite (`einleitung`, `kacheln`, `abschnitte`) |
| `pipeline/eurostat.py` | Abruf der Eurostat-API (JSON-stat), Zwischenspeicher in `cache/` (24 Stunden) |
| `pipeline/build_data.py` | Abruf, Umrechnung (Skala, Gruppen, Index, real), schreibt `data/<id>.json` |
| `pipeline/genesis.py` | GENESIS (Destatis, Token) und Regionalstatistik (`regio=True`, Konto) |
| `pipeline/kba.py` | KBA FZ 10.1, Neuzulassungen nach Antrieb: Januar bis Monat (Standard) und Einzelmonate (`kba.py monat`, Zwischenspeicher cache/kba_monat.json) |
| `pipeline/europace.py` | Europace-Hauspreisindex EPX hedonic (HTML-Tabelle auf europace.de/epx-hedonic/, frei nutzbar mit Quellenangabe) -> `eu_epx.csv`, Teil des monatlichen Updates |
| `pipeline/bundesbank.py` | Bundesbank-API (api.statistiken.bundesbank.de): Arbeitsmarkt, Bauzinsen, Kreditvolumen, Hauptrefinanzierungssatz, Zinsstruktur Pfandbriefe und Bund 5/10 J. (`bbk_zinsstruktur.csv`, zi-pfandbrief); EZB-API (data-api.ecb.europa.eu): Einlagensatz, Zinsstatistik MIR (Sparzinsen, Unternehmenskredite) |
| `pipeline/oecd.py` | OECD Data Explorer (SDMX-CSV) für den G7-Vergleich, Cache 24 h |
| `pipeline/regional.py` | Regionaldatenbank: verfügbares Einkommen der Länder aus Kreisdaten |
| `pipeline/genesis_daten.py` | GENESIS-Tabellen (52311-0010 Gewerbeanzeigen) |
| `pipeline/karte.py` | Kreisumrisse NUTS 3 (GISCO) für Kartenansichten, Steckbrief `karte: true` |
| `pipeline/bnetza.py` | Bundesnetzagentur, Ladesäulenregister („LIS in Zahlen“, XLSX): Normal- und Schnellladepunkte je Quartal, Elektroautos je Ladepunkt (mit Eurostat-Bestand), Ladepunkte je 10.000 Einwohner nach Kreisen (Bevölkerung 12411-01-01-4). Teil des monatlichen Updates (`q_bnetza`), passt den Stichtag in `mobilitaet.yaml` an |
| `pipeline/mobilitaet.py` | GENESIS 46181-0005 (Fahrgäste und Personenkilometer Busse und Bahnen, Quartale), 46241-0004 (Verkehrstote je Monat), Regionalstatistik 46251-02-01-4 (Elektroanteil im Pkw-Bestand der Kreise). Teil des monatlichen Updates (`q_mobilitaet`) |
| `pipeline/bahn.py` | Deutsche Bahn, Pünktlichkeitswerte (Seite zeigt nur 14 Monate): schreibt `db_puenktlichkeit_monat.csv` fort, alte Monate bleiben stehen. Teil des monatlichen Updates (`q_bahn`). Jahreswerte `db_puenktlichkeit_jahr.csv` von Hand (Integrierter Bericht, März) |
| `pipeline/destatis_tabellen.py` | Seit 13.12.2026: Krankenstand (Destatis/IAB, interaktive Grafik) -> `arb_krankenstand.csv`, Anstieg der Siedlungs- und Verkehrsfläche (Tabelle anstieg-suv2) -> `um_flaeche.csv`, Einkommensteuer nach Größenklassen (Tabelle gde) -> `fin_est_anteil_steuer.csv`/`fin_est_anteil_pflichtige.csv`, Außenhandel nach Ländern (GENESIS 51000-0003, in Fünfjahresstücken, sonst zu groß) -> `wi_handel_umsatz.csv`/`wi_handel_export.csv`. Teil des monatlichen Updates (`q_destatis_tabellen`). PISA (Eurostat sdg_04_40) und Arbeitsstunden (OECD DSD_HW@DF_AVG_ANN_HRS_WKD) laufen direkt über die Steckbriefe |
| `pipeline/dwd.py` | Seit 13.12.2026: Deutscher Wetterdienst, Gebietsmittel Deutschland (opendata.dwd.de, CC BY 4.0): Temperatur 1881– (`kl_temperatur.csv`), heiße Tage 1951– (`kl_hitze.csv`), Niederschlag 1881– (`kl_niederschlag.csv`), je mit gleitendem 30-Jahres-Mittel. Teil des monatlichen Updates (`q_dwd`) |
| `pipeline/zensus.py` | Seit 13.12.2026: Zensusdatenbank 2022 (ergebnisse.zensus2022.de, Token in `.zugangsdaten/zensus2022.txt`, Kreise = `regionalvariable=GEOLK4`): Nettokaltmiete (4000W-0004), Leerstands- und Eigentumsquote (4000W-0001), Heizung nach Energieträger (4000W-1012) je Kreis -> `zensus_*_kreise.csv`, Namen wie die übrigen Kreiskarten. Einmalige Erhebung, nicht im Monatsupdate; nur bei Korrekturen neu laufen lassen. `python pipeline/zensus.py <Tabelle> regionalvariable=…` zeigt eine Tabelle |
| `pipeline/neubau_heizung.py` | Seit 13.12.2026: Heizenergie neu gebauter Wohnungen je Kreis (Regionaldatenbank 31121-06-01-4, jahresweise, sonst zu groß) -> `neubau_wp_kreise.csv`, `neubau_fossil_kreise.csv`, ab 2016. Monatsupdate holt das Vorjahr (`q_neubau_heizung`), einzelne Jahre: `python pipeline/neubau_heizung.py 2025` |
| `pipeline/inkar.py` | Seit 13.12.2026: BBSR INKAR-Gesamtdatei (Tilo legt `inkar_JJJJ.zip` in 02_Input, Deflate64, Lesen per `unzip -p` + grep, rund 25 s). Angebotsmieten `m_mietpr` je Kreis 2010– -> `inkar_mieten_kreise.csv` (Werte von INKAR auf ganze Euro gerundet). Datenlizenz Deutschland – Namensnennung 2.0. Nicht im Monatsupdate: nach neuer INKAR-Ausgabe (meist August) neu laufen lassen |
| `pipeline/inkar.py`, KREISREIHEN | Seit 24.12.2026: 14 weitere Kreisreihen aus derselben INKAR-Datei (Lohn, Kinder in der Grundsicherung, Schulabgänger, Hausarzt, Pflege, Gewerbesteuer, Wahlbeteiligung und fünf Parteien, Bauland, Prognose 2045) -> `*_inkar_*_kreise.csv`. Von Hand gepflegt: `bi_kita_amtlich.csv` (Destatis, Herbst), `re_rentenniveau.csv` (Rentenversicherungsbericht, November) |
| `pipeline/energycharts.py` | Energy-Charts: Netto-Strommix und `zubau` (installierte Leistung, EEG-Ziele) |
| `build_site.py` | Baut `dist/` aus Inhalten und Daten, rechnet die Platzhalter in den Texten aus |
| `assets/charts.js`, `assets/style.css` | Grafik-Engine (Linien, Facetten, Balken, Fläche, Tabelle) und Gestaltung |

## Aktualisieren

```
pip install pandas pyyaml requests
python pipeline/build_data.py        # alle Grafiken neu abrufen
python pipeline/build_data.py bev-insgesamt   # einzelne Grafik
python build_site.py                 # Seite bauen
```

`build_site.py` meldet Platzhalter, die sich nicht berechnen lassen (z. B. weil ein Jahr fehlt). Texte mit Richtungswörtern („gestiegen“, „über“) nutzen, wo möglich, `{wenn:…}` oder `{trend:…}` und passen sich an. Feste Aussagen (z. B. „Von 2013 bis 2019 Überschüsse“) nach jeder Aktualisierung kurz prüfen.

## Betrieb: monatliches Update

`update.py` bündelt alle Schritte. Ein Lauf legt seine Dateien in `update/<datum>/` ab.

```
python update.py alles      # Quellen, alle Grafiken, Seite, Bericht
python update.py quellen    # Destatis-Grafik-CSV, Energy-Charts, KBA (Monat wird erkannt, Titel angepasst)
python update.py daten 150  # Grafiken in Etappen von 150 Sekunden, ruft man so oft auf, bis "fertig" kommt
python update.py bauen      # Seite bauen, Prüfregeln, update/<datum>/bericht.md
```

Der Bericht nennt Grafiken mit neuer Periode, revidierte Werte, verletzte Prüfregeln, Platzhalter-Probleme und Hinweise der Quellen. Texte ändert das Skript nie; nur Monatsnamen und Abrufdaten der KBA- und Energy-Charts-Grafiken passt es an. Von Hand bleiben: Fertigstellungen (Destatis-Pressemitteilung im Mai), PKS (April), Beitragssatz-Vorausberechnung (Rentenversicherungsbericht im November), Mindestsicherung nach Ländern (Herbst), Bürgergeld-Zahlen im Text, Heizung im Neubau (`en_heizung_neubau.csv`, Destatis-Pressemitteilung im Juni), UBA-Treibhausgase des Vorjahres (`erg_en-thg-index.csv`, `erg_en-thg-kopf.csv`, März), BAMF-Asylzahlen im Text (Asyl), Vorbehalt-Zahlen beim Nettoverdienst, BIP-Prognosen (`wi_prognosen.csv`, nach jedem Gutachten), EZB-Leitzinsbeschlüsse nach dem letzten Bundesbank-Monat (`ezb_leitzins_manuell.csv`), 5G-Flächenversorgung (`mo_5g.csv`, Pressemitteilung der Bundesnetzagentur zum Mobilfunk-Monitoring, meist Dezember).

## Datenkalender und Datencheck

`datencheck.py` (seit 29.11.2026) baut den Datenkalender und erkennt, welche Grafiken neue Daten haben.

```
python datencheck.py                 # Kalender bauen, veraltete Grafiken finden (rund 2 Minuten)
python datencheck.py aktualisieren   # nur diese Grafiken neu abrufen (fortsetzbar), danach: python update.py bauen
python datencheck.py stand           # aktuellen Quellenstand als erledigt merken
```

- Termine: Eurostat-Veröffentlichungskalender (ICS unter ec.europa.eu/eurostat/o/calendars/eventsIcal), Destatis-Terminsuche (alle Seiten), Handwerte mit `pruefen_bis` aus config.yaml. Zuordnung Termin → Grafiken über `EUROSTAT_TERMINE` und `DESTATIS_TERMINE` im Skript.
- Prüfung: Eurostat-Inhaltsverzeichnis (letzte Periode je Datensatz), GENESIS- und Regionalstatistik-Katalog (Zeitraum je Tabellencode in `quelle.tabelle`). Gemeldet wird eine Grafik, wenn die Quelle eine neuere Periode hat als die Grafik und dieser Quellenstand noch nicht verarbeitet ist (`../datenkalender/stand.json`). Jahresgrafiken zählen nur abgeschlossene Jahre. Grafiken mit `jahresvergleich` vergleicht das Skript über das Aktualisierungsdatum.
- Ergebnisse: `../datenkalender/todoist-handwerte.csv` (Handwerte als Todoist-Import, fällig 7 Tage vor `pruefen_bis`, Deadline `pruefen_bis`), `../datenkalender/datenkalender.md` (neue Daten, fällige Handwerte, Termine 45 Tage, Quellen ohne Kalender), `../datenkalender/datenkalender.ics` (12 Monate, Handwerte mit Erinnerung 7 Tage vorher, Import in Outlook), `update/<datum>/datencheck.json`.
- Nicht abgedeckt (Monatsupdate): Bundesbank, EZB, OECD, KBA, BNetzA, Europace, DB, Energy-Charts; Destatis-Grafiken ohne genauen Tabellencode (z. B. „GENESIS 62361“).

## Veröffentlichen auf GitHub Pages

1. Auf GitHub ein öffentliches Repository anlegen (leer, ohne README).
2. Fine-grained Token nur für dieses Repo erzeugen, Berechtigung „Contents: Read and write“. In `.zugangsdaten/github-token-faktenstand.txt` im Projektordner speichern.
3. In `config.yaml` unter `github.repo` „besitzer/name“ eintragen.
4. `python veroeffentlichen.py` zeigt die Änderungen, `python veroeffentlichen.py --push` lädt `dist/` hoch (ohne lokales git).
5. Im Repo unter Settings, Pages: „Deploy from a branch“, Branch `main`, Ordner `/`. Eigene Domain dort eintragen.

## Zeitbereich

Unter jeder Zeitgrafik (Linien, Kacheln, Fläche) und in der Monats-/Quartalsansicht sitzt ein Schieberegler mit zwei Griffen. Er begrenzt die x-Achse, zum Beispiel auf die letzten Jahre. Der gewählte Ausschnitt steht im Link (`von`, `bis`, in der Monatsansicht `mvon`, `mbis`). Balken und Flussdiagramme haben keinen Regler, dort wählt man die Periode.

## Neue Grafik

1. Steckbrief unter `grafiken` im Thema anlegen: `id`, `titel`, `typ` (linien, facetten, balken, flaeche), `messgroesse`, `einheit`, `dezimal`, `zeit` (jahr, halbjahr_mittel, halbjahr_letztes, perioden, monat), `quelle` (Eurostat-Datensatz und Filter), `reihen` (Dimension, optional `labels`, `gruppen`, `rest`), optional `referenz`, `geld`, `start`, `index_basis`, `achse_null`, `referenzlinien`, `brueche`, `hinweise`, `nicht_sagt`.
2. Abschnitt unter `abschnitte` mit `titel`, `text`, `grafik` ergänzen.
3. `build_data.py <id>` und `build_site.py` ausführen.

Geo-Listen: `@vergleichsgruppe`, `@eu27`, `@bundeslaender`, kombinierbar mit `+`, z. B. `"@eu27+EU27_2020"`.

## Platzhalter in Texten

| Platzhalter | Ergebnis |
|---|---|
| `{w:ID:REIHE:JAHR}` | Wert mit Einheit (real, wenn vorhanden; `:n` am Ende = nominal, `:a` = absolut) |
| `{z:ID:REIHE:JAHR}` | Wert ohne Einheit |
| `{j:ID:REIHE[:JAHR]}` | Jahr bzw. Halbjahr |
| `{d:…:J1:J2}`, `{dabs:…}` | Veränderung in % mit bzw. ohne Vorzeichen |
| `{p:…}`, `{pabs:…}` | Veränderung in Prozentpunkten |
| `{r:ID:REIHE}`, `{n:ID}` | Rang (1 = höchster Wert) und Zahl der Einheiten im Standardjahr |
| `{top:ID:N}`, `{bottom:ID:N}` | Namen mit Werten; Zusätze `:ohne` (ohne Werte), `:in` (mit „in“ und Artikel), `:nom` (mit Artikel) |
| `{ueber:ID:REIHE}`, `{unter:ID:REIHE}` | Einheiten über bzw. unter der Reihe |
| `{wenn:ID:A:B:JAHR:text1|text2}` | text1, wenn A > B (B auch als Zahl) |
| `{anteil:ID:A+B:JAHR}`, `{summe:ID:JAHR}` | Anteil bzw. Summe (Flächen) |
| `{preisjahr}` | Preisjahr aus `config.yaml` |

JAHR: Zahl, `L` (letzter Wert der Reihe), `S` (Standardjahr der Grafik), `max`, `min`. REIHE: Code (z. B. `DE`) oder Position (`#0`).

## Grenzen Stufe 1

- Nur Eurostat. Destatis, Regionaldatenbank, Bundesbank, BA, UBA und Kartenumrisse (GISCO/BKG) waren aus der Arbeitsumgebung nicht erreichbar.
- Keine Kreiskarten, keine Einbett-Ansicht.
- Eurostat-Reihen für Deutschland vor 1991 betreffen teils nur das frühere Bundesgebiet (markiert in Bevölkerung).

## Prüfregeln für feste Textaussagen

`content/pruefungen.yaml` enthält Regeln für Aussagen, die nicht über Platzhalter laufen (Rang, Rekord, „über dem EU-Durchschnitt“). `build_site.py` prüft sie bei jedem Build, gibt das Ergebnis aus und schreibt `pruefbericht.md`. Schlägt eine Regel fehl, muss der Text in der Themendatei angepasst werden. Typen: groesser, nahe, rang, mehrheit_unter, rekord, max_periode, max_reihe, bereich, ueber_mittel, immer_groesser, kumuliert_letzter.

## Vorbehalt, Suche, Vorschaubilder

- `vorbehalt:` im Steckbrief zeigt einen sichtbaren Hinweis direkt unter dem Titel der Grafik (für Brüche und eingeschränkte Vergleichbarkeit).
- Regel seit 13.12.2026 (Tilo): Jede Grafik hat `nicht_sagt` (kritische Einordnung, sichtbar unter der Grafik). Jede Grafik mit `brueche` hat zusätzlich einen `vorbehalt`, der den Bruch erklärt.
- `veraenderung: abs` zeigt die Veränderung in der Einheit (z. B. °C, Stunden) statt in Prozent, `pp` in Prozentpunkten.
- Die Suche in der Kopfzeile durchsucht Abschnittstitel, Grafiktitel, Messgrößen, Themen und Kapitel. Der Index steht in jeder Seite.
- `build_site.py` erzeugt je Seite ein Vorschaubild für geteilte Links (`dist/assets/og/<seite>.png`, 1200 × 630, braucht Pillow) und setzt die Open-Graph-Angaben.
- Jede Grafik hat eine Kurzfassung mit den Kernwerten für Screenreader (`kurzfassung()` in build_site.py).

- `quelle.csv_absolut: <datei>` liefert eine zweite Kennzahl derselben Grafik (Schalter wie „absolut“), Beschriftung über `werte_labels: {titel, nominal, absolut}`, Einheit `einheit_absolut`, im Text `{w:ID:REIHE:JAHR:a}`. Beispiel: Ladepunkte je 10.000 Einwohner oder je 100 Elektroautos.
- `vorjahr: <Bezeichnung>` (Monatsreihen) ergänzt eine Linie mit dem Wert desselben Monats ein Jahr zuvor; `jahresvergleich: {von, mittel}` zeigt jedes Jahr als Linie über Januar bis Dezember.
- CSS und JavaScript werden mit `?v=<Prüfsumme>` eingebunden, damit Browser nach einer Änderung die neue Datei laden.

## Datenalter

Grafiken, deren neuester Wert zwei oder mehr Jahre zurückliegt, bekommen neben dem Titel die Marke „Daten bis …“ (`alter_badge()` in build_site.py).

## Kacheln, Handwerte, Sicherung (seit 17.11.2026)

- Kacheln (`kacheln:` je Thema): `einheit` erscheint auf der Startseite neben dem Wert und ist Pflicht für `{z:…}`-Werte ohne „je“ im Label (sonst bricht der Build ab). `bezug` überschreibt den sichtbaren Bezug der Veränderung („zum Vorjahr“, „zum Vormonat“), `periode` die Periodenangabe auf der Startseite.
- Platzhalter `{ytd:grafik:reihe}`: Summe Januar bis letzter Monat des jüngsten Jahres, Veränderung zum Vorjahreszeitraum. `{zeitraum:grafik}` liefert „Januar bis Oktober“ aus Titel oder Messgröße, `{zeitraum:grafik:kurz}` „Jan.–Okt.“.
- `config.yaml` → `handwerte`: von Hand gepflegte Werte mit `pruefen_bis`. Ab dem Datum meldet der Build `HANDWERT FÄLLIG`, der Update-Bericht listet sie unter „Zu tun“. Nach dem Nachtragen das Datum auf den nächsten Anlass setzen.
- `content/neu_stand.json`: neueste Periode je Grafik, Grundlage für „Zuletzt aktualisiert“ auf der Startseite. Nicht von Hand ändern.
- Glossar: `GLOSSAR` in `build_site.py`. Die erste Fundstelle je Seite bekommt eine Erklärung beim Überfahren oder Antippen, die Über-Seite listet alle.
- `python veroeffentlichen.py --quellen --push` sichert Skripte, Steckbriefe, CSV und `data/` im Branch `quellen` des Repos (ohne Zugangsdaten, Cache, dist, Sicherungen). Nach jeder Arbeitssitzung ausführen.
- Neue Quellen in `pipeline/genesis_daten.py`: Bundestagswahlen (14111-0001/-0002) und allgemeinbildende Schulen (21111-0001/-0004), Teil des monatlichen Updates.

## Kreiszuordnung Hanau (seit 20.11.2026)

Hanau ist seit 1. Januar 2026 kreisfrei. Kreisumrisse (NUTS 2024) und Bevölkerung führen es noch im Main-Kinzig-Kreis. `bnetza.py` und `mobilitaet.py` rechnen Hanau deshalb dem Main-Kinzig-Kreis (06435) zu. Sobald GISCO eine NUTS-Fassung mit Hanau liefert, die Zusammenlegung entfernen.


## Reiter-Gruppen
In `content/<thema>.yaml` führt ein Abschnitt mit `varianten: [grafik-ids]` und `toc:`; jeder Abschnitt der Gruppe trägt `reiter:`. Die Varianten stehen im selben Thema und werden aus dem Kapitelverlauf genommen.

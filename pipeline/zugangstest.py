import requests,sys
H={"User-Agent":"Mozilla/5.0 (Faktenstand-Pipeline-Test)"}
T=[("Eurostat (Kontrolle)","https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_find?format=JSON&lang=DE&geo=DE&sex=T&age=TOTAL&indic_de=TOTFERRT&time=2024"),
("Destatis Presse","https://www.destatis.de/DE/Presse/Pressemitteilungen/2026/07/PD26_230_12.html"),
("GENESIS-API","https://www-genesis.destatis.de/genesisWS/rest/2020/helloworld/whoami"),
("Destatis Tabelle xlsx-Seite","https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Geburten/geburten-aktuell.html"),
("KBA Monatstabellen","https://www.kba.de/DE/Statistik/Fahrzeuge/Neuzulassungen/MonatlicheNeuzulassungen/monatl_neuzulassungen_node.html"),
("Energy-Charts API","https://api.energy-charts.info/public_power?country=de&start=2026-10-01&end=2026-10-02"),
("UBA Treibhausgase","https://www.umweltbundesamt.de/daten/klima/treibhausgas-emissionen-in-deutschland"),
("BA Statistik","https://statistik.arbeitsagentur.de/DE/Navigation/Statistiken/Statistiken-nach-Themen/Arbeitslose-und-gemeldetes-Stellenangebot/Arbeitslose-Nav.html"),
("BA Presse","https://www.arbeitsagentur.de/presse/2026-41-arbeitsmarkt-im-oktober-2026"),
("BAMF Zahlen","https://www.bamf.de/DE/Themen/Statistik/Asylzahlen/AktuelleZahlen/aktuellezahlen-node.html"),
("BKA PKS","https://www.bka.de/DE/AktuelleInformationen/StatistikenLagebilder/PolizeilicheKriminalstatistik/pks_node.html"),
("Statistikportal VGRdL","https://www.statistikportal.de/de/vgrdl/ergebnisse-laenderebene/bruttoinlandsprodukt-bruttowertschoepfung/bip"),
("Bundesbank","https://www.bundesbank.de/de/aufgaben/themen/deutsche-staatsschulden-wachsen-2025-um-144-milliarden-euro--992732"),
("AGEB","https://ag-energiebilanzen.de/wp-content/uploads/AGEB_Infografik_04_2026_Importabhaengigkeit_2025.pdf"),
("Fraunhofer ISE","https://www.ise.fraunhofer.de/content/dam/ise/de/documents/presseinformationen/2026/1826_ISE_d_PI_Halbjahresauswertung.pdf"),
("BMAS Sozialbudget","https://www.bmas.de/DE/Service/Publikationen/Broschueren/a230-26-sozialbudget-2025.html")]
for n,u in T:
    try:
        r=requests.get(u,headers=H,timeout=25)
        print(f"{n:28} {r.status_code} {len(r.content):>8} B {r.headers.get('content-type','')[:30]}")
    except Exception as e:
        print(f"{n:28} FEHLER {type(e).__name__}: {str(e)[:90]}")

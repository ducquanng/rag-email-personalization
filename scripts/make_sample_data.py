"""Write data/sample_challenges.xlsx: a synthetic stand-in for the real file.

The spreadsheet used in the thesis holds De MKB Werkplaats' own challenge
portfolio and is not ours to publish, so the repository ships six invented
challenges with the same seven columns. The names, institutions and examples
below are fictional; they exist so the pipeline can be run end to end.

Usage:  python scripts/make_sample_data.py
"""

from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "data" / "sample_challenges.xlsx"

ROWS = [
    {
        "Topic": "Digitalisering",
        "Challenge Name": "Slimme Voorraad",
        "Knowledge Institution": "Hogeschool Voorbeeldstad",
        "Description": (
            "Studenten onderzoeken hoe een MKB-bedrijf zijn voorraadbeheer kan "
            "digitaliseren, van handmatige lijsten naar een eenvoudig dashboard "
            "met actuele voorraadstanden."
        ),
        "Key Features": "Duur 10 weken; team van 3 studenten; geen kosten voor de ondernemer",
        "Challenge voorbeelden": (
            "Een groothandel in bouwmaterialen bracht misgrepen terug door een "
            "wekelijkse voorraadrapportage; een tuincentrum kreeg een besteladvies "
            "op basis van seizoenspatronen."
        ),
        "Planning": "Startmoment februari, eindpresentatie in april",
    },
    {
        "Topic": "Circulaire economie",
        "Challenge Name": "Reststroom in Kaart",
        "Knowledge Institution": "Hogeschool Voorbeeldstad",
        "Description": (
            "Een inventarisatie van de reststromen van een productiebedrijf, met "
            "voorstellen om materiaal opnieuw in te zetten of af te zetten bij "
            "ketenpartners."
        ),
        "Key Features": "Duur 12 weken; werkbezoek op locatie; eindrapport met doorrekening",
        "Challenge voorbeelden": (
            "Een meubelmaker vond een afnemer voor houtsnippers; een cateraar "
            "halveerde het volume restafval door een ander portioneringsschema."
        ),
        "Planning": "Startmoment september, eindpresentatie in december",
    },
    {
        "Topic": "Artificiele intelligentie",
        "Challenge Name": "Vraag en Antwoord Assistent",
        "Knowledge Institution": "Universiteit van Voorbeeldstad",
        "Description": (
            "Studenten bouwen een prototype dat veelgestelde klantvragen "
            "beantwoordt op basis van de eigen documentatie van het bedrijf, en "
            "toetsen waar het model onbetrouwbaar wordt."
        ),
        "Key Features": "Duur 8 weken; prototype plus evaluatie; data blijft bij de ondernemer",
        "Challenge voorbeelden": (
            "Een installatiebedrijf liet een assistent bouwen op zijn "
            "montagehandleidingen; een verzekeringstussenpersoon testte een "
            "assistent op polisvoorwaarden."
        ),
        "Planning": "Startmoment april, eindpresentatie in juni",
    },
    {
        "Topic": "Marketing",
        "Challenge Name": "Klantreis Onder de Loep",
        "Knowledge Institution": "Hogeschool Voorbeeldstad",
        "Description": (
            "De klantreis van eerste zoekopdracht tot aankoop wordt uitgetekend "
            "en op knelpunten getest, met concrete verbeteringen voor website en "
            "opvolging."
        ),
        "Key Features": "Duur 10 weken; interviews met klanten; A/B-test op de website",
        "Challenge voorbeelden": (
            "Een fietsenwinkel verkortte het aanvraagformulier na een usability-test; "
            "een schoonmaakbedrijf kreeg een opvolgmail die aanvragen omzette in "
            "afspraken."
        ),
        "Planning": "Startmoment februari, eindpresentatie in april",
    },
    {
        "Topic": "Digitalisering",
        "Challenge Name": "Planning Zonder Papier",
        "Knowledge Institution": "ROC Voorbeeldstad",
        "Description": (
            "MBO-studenten vervangen de papieren werkplanning van een "
            "installatiebedrijf door een digitale planning die monteurs op hun "
            "telefoon kunnen inzien."
        ),
        "Key Features": "Duur 6 weken; werkend prototype; begeleiding door een docent",
        "Challenge voorbeelden": (
            "Een loodgietersbedrijf zag ritten korter worden door een dagplanning "
            "op de telefoon; een hovenier hield bij welke klussen uitliepen."
        ),
        "Planning": "Startmoment maart, eindpresentatie in mei",
    },
    {
        "Topic": "Data-analyse",
        "Challenge Name": "Omzet Voorspellen",
        "Knowledge Institution": "Universiteit van Voorbeeldstad",
        "Description": (
            "Studenten bouwen een eenvoudige voorspelling van de weekomzet op "
            "basis van historische verkoopcijfers, en laten zien hoe betrouwbaar "
            "die voorspelling is."
        ),
        "Key Features": "Duur 10 weken; model plus uitleg; geen kosten voor de ondernemer",
        "Challenge voorbeelden": (
            "Een bakkerij stemde de productie af op een weekvoorspelling; een "
            "horecaonderneming plande personeel op verwachte drukte."
        ),
        "Planning": "Startmoment september, eindpresentatie in november",
    },
]


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(ROWS).to_excel(OUT, index=False)
    print(f"wrote {OUT} ({len(ROWS)} rows)")


if __name__ == "__main__":
    main()

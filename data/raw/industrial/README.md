# Industrial heat-source reference data

The adapter imports the World Bank's individual gas-flare location estimates for 2012-2025. Download the workbook from the [Global Gas Flaring Data page](https://www.worldbank.org/en/programs/gasflaringreduction/global-flaring-data) or [direct XLSX link](https://thedocs.worldbank.org/en/doc/b34e0c054bb3fe3695e70154c28eef3f-0400072026/related/Flare-Volume-Estimates-by-individual-Flare-Location-2012-2025.xlsx) and save it here as:

```text
Flare-Volume-Estimates-by-individual-Flare-Location-2012-2025.xlsx
```

Then run:

```sh
docker compose exec api python -m app.cli industrial-flares
```

The source workbook is large and is excluded from Git. The importer records the file SHA-256, release, URL, and attribution with its ingestion run and imported source rows. Attribution: World Bank; NOAA; Payne Institute for Public Policy, Colorado School of Mines. Flare proximity provides context only. It is not a complete industrial source inventory and does not label nearby satellite detections.

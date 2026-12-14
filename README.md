# Fire hotspots in Kazakhstan

This project explores where and when NASA satellites detected vegetation fires in Kazakhstan, then predicts which places are likely to burn next week.

- **Part 1, explore**: the data is cleaned and turned into an interactive weekly map, charts and five findings.
- **Part 2, predict**: a LightGBM model forecasts whether each 0.25° grid cell will have at least one detection in the coming 7 days. It is compared against two simple baselines.

Everything ends up in one self-contained page: `outputs/report.html`.

> **A detection is a hot pixel, not a fire.** Each FIRMS row is one 375 m pixel that looked hotter than its surroundings during one satellite pass. One fire can produce many detections, and a fire lasting several days is counted on each pass. Every count in this project is a count of detections.

## Quick start

```bash
uv venv --python 3.12 .venv            # or: python3.12 -m venv .venv
uv pip install --python .venv/bin/python -r requirements.txt

.venv/bin/python run.py download --years 2024 2025   # ~8 MB from NASA FIRMS
.venv/bin/python run.py predict                      # Parts 1 + 2, writes outputs/report.html
open outputs/report.html
```

`run.py explore` builds Part 1 only, in a few seconds. `run.py predict` also builds the forecast, which takes about 30 seconds once the weather is cached.

The first `predict` downloads weather from Open-Meteo for 387 points over the 1° grid. The free API allows about 5,000 units an hour and 10,000 a day, and two years of data cost about 8,000 units. The first run therefore takes about an hour, because it waits whenever the hourly limit is reached. Every point is cached under `data/external/weather/`, so an interrupted run carries on where it stopped. If the daily limit is hit, the script says so; rerun it the next day.

```
```

The page is one file of about 3.5 MB. The data and the MapLibre GL map library (v5.24.2, downloaded once into `data/external/vendor/`) are embedded in it. Three things load over the network: the basemap tiles from [OpenFreeMap](https://openfreemap.org) (free, no key), and the fonts Literata and IBM Plex Sans from Google Fonts. Offline, the map still shows the border, oblasts and detections on a plain background, and the text falls back to system fonts.

## The page

- **Opening map.** It opens on the busiest week (31 Mar – 6 Apr 2025), with every other detection drawn faintly in grey underneath, so the first screen is never empty. Kazakhstan is fitted edge to edge, on phones too. The hottest detections are drawn on top. Hovering (or tapping on a phone) shows the date, time, oblast and fire radiative power. Nothing plays until the reader presses Play.
- **Timeline.** One control, used for the opening map and the forecast map: a play/pause button and a bar per week that doubles as a chart of weekly counts. Click, tap or drag to jump to a week; arrow keys step, Home/End jump, Space plays.
- **Findings.** One column: a headline, two sentences and one chart or map each. Charts are plain SVG drawn by `fires/web/app.js`, labelled directly, with a "Show the numbers" table where it helps.
- **Forecast.** The result comes first (on a map, then against the simple rule); how the model works and how it was scored (PR-AUC, the precision-recall curve, tuning) are in the method section at the end.
- **Method and caveats** come last.

Each colour has one meaning: grey is context, ink is what was observed, blue is the forecast, and straw-to-ember is fire radiative power and nothing else. Both fonts cover the Kazakh letters Ә Ғ Қ Ң Ө Ұ Ү Һ І, which the page uses for oblast names. Map data layers are part of the map's initial style, so they draw even when the basemap tiles are slow or blocked.

## Data

| What | Source | Notes |
|---|---|---|
| Fire detections | [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/country/), VIIRS S-NPP 375 m, yearly country files | Standard processing. Times are UTC. |
| Basemap | [OpenFreeMap](https://openfreemap.org) vector tiles | © OpenMapTiles, data from OpenStreetMap |
| Oblast boundaries | OpenStreetMap relations, fetched as GeoJSON from `polygons.openstreetmap.fr` | All 17 current oblasts, including Abai, Zhetisu and Ulytau, created in 2022. Relation ids come from Wikidata (P402) and are listed in `fires/config.py`. © OpenStreetMap contributors, ODbL. |
| Weather (Part 2) | [Open-Meteo historical archive](https://open-meteo.com/en/docs/historical-weather-api) | |

### Adding years, or using the all-countries zips

You can put files into `data/raw/` in either of two forms:

- the per-country CSV, for example `viirs-snpp_2023_Kazakhstan.csv`. Running `run.py download --years 2023` saves it there for you.
- the all-countries yearly zip, for example `viirs-snpp_2023_all_countries.zip`, which is about 350 MB. Only the `*_Kazakhstan.csv` member is extracted, into `data/raw/extracted/`. The rest of the zip is never unpacked.

Any number of years works, and each year is read once even if it is present in both forms. Rerun `run.py explore` after adding files.

The code checks that the expected columns are present: `latitude, longitude, acq_date, acq_time, confidence, frp, daynight, type`. The 2024 and 2025 files also contain `bright_ti4, bright_ti5, scan, track, satellite, instrument, version`.

## Cleaning

The filters run in this order. The counts are for 2024 and 2025.

| Step | Removes | Rows removed | Rows left |
|---|---|---:|---:|
| Drop exact duplicates | the same pixel, date and time listed twice | 0 | 97,853 |
| Keep `type = 0` | static land sources such as gas flares and industry (type 2) and offshore (type 3) | 27,438 | 70,415 |
| Drop low confidence | `confidence = l` | 4,382 | 66,033 |

Detections that fall outside every oblast polygon get the nearest oblast. These are mostly in the cities of Astana, Almaty and Shymkent, which have their own administrative status, or just over the border. There are 434 of them, and the report states the count.

## Part 2: the forecast

**Question:** will a 0.25° cell have at least one detection in the coming Monday-to-Sunday week?

- **One example** is one cell in one week: 5,336 cells × 104 complete weeks = 554,944 rows. Weeks with no fire stay in as negative examples.
- **Features** are all computed from data before the week starts:
  - location and week of year
  - the cell's own detections over the last 1, 2, 4 and 12 weeks
  - weeks since its last detection, and the share of past weeks in which it burned
  - neighbours' detections (8 cells and the 16-cell ring beyond)
  - last week's national total
  - Open-Meteo weather for the 7–30 days before: max temperature, rain, humidity, wind, and days since rain
- **Split by time:**
  - train: 2024
  - tune: 6 Jan – 4 May 2025
  - test: 5 May – 28 Dec 2025, used once
  - With more years in `data/raw/`, training uses all earlier years and the latest year is split the same way.
- **Baselines:** the cell's detections in the same ±2 weeks one year earlier, and last week's detections.

**Results (test block):**

| | PR-AUC | Precision | Recall |
|---|---:|---:|---:|
| LightGBM (threshold 0.094) | **0.315** | 0.28 | 0.44 |
| Last week | 0.133 | 0.29 | 0.32 |
| Seasonal history | 0.112 | 0.18 | 0.37 |
| Random guess | 0.023 | | |

The model beats both baselines. Flagging as many cell-weeks as the last-week rule does, it reaches 33% precision and 36% recall, against the rule's 29% and 32%: a real but modest gain. It forecasts repeat fires well and new ones poorly: it flags 74% of burning cells that were already active, but only 9% of cells with no detections in the previous four weeks. Removing the weather features barely changes the score (0.311). The page and `outputs/tables/*.csv` have the full numbers.

## Project layout

```
run.py              command-line entry point (download, explore, predict)
fires/
  config.py         paths, URLs, filters, grid size, oblast relation ids
  data.py           find/extract the Kazakhstan CSVs, load, clean
  regions.py        oblast boundaries and point-in-oblast lookup
  grid.py           the 0.25° grid shared by Parts 1 and 2
  explore.py        Part 1 tables, findings and the page's data payload
  weather.py        Open-Meteo daily weather, cached per point and year (Part 2)
  model.py          Part 2: cell-week table, time split, LightGBM, baselines, metrics
  report.py         builds outputs/report.html from fires/web/
  web/              template.html, style.css, app.js (map, timeline, charts)
data/               raw, external (boundaries), processed (git-ignored, rebuilt by run.py)
outputs/            report.html and tables/*.csv (git-ignored, rebuilt by run.py)
```

The findings text is generated from the data, so the numbers stay correct when years are added. The sentence about the 2024 spring floods appears only when 2024 is one of the two years being compared.

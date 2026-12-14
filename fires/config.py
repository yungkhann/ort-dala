"""Project-wide settings: paths, data sources and modelling constants.

Everything another module might want to tweak lives here, so a rerun with a
different setting is a one-line change.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW_DIR = DATA / "raw"                # drop FIRMS zips or CSVs here
EXTRACTED_DIR = RAW_DIR / "extracted" # Kazakhstan CSVs pulled out of zips
EXTERNAL_DIR = DATA / "external"      # boundaries, weather cache
PROCESSED_DIR = DATA / "processed"    # cleaned detections, model tables
OUTPUT_DIR = ROOT / "outputs"         # the HTML report and its JSON inputs

COUNTRY = "Kazakhstan"

# NASA FIRMS yearly country files (VIIRS S-NPP, 375 m, standard processing).
# The all-countries zip holds one CSV per country:
#   viirs-snpp/<year>/viirs-snpp_<year>_<Country>.csv
# The same CSV is also served on its own, which is far smaller to download.
FIRMS_COUNTRY_CSV_URL = (
    "https://firms.modaps.eosdis.nasa.gov/data/country/viirs-snpp/"
    "{year}/viirs-snpp_{year}_{country}.csv"
)
FIRMS_ALL_COUNTRIES_ZIP_URL = (
    "https://firms.modaps.eosdis.nasa.gov/data/country/zips/"
    "viirs-snpp_{year}_all_countries.zip"
)

REQUIRED_COLUMNS = [
    "latitude", "longitude", "acq_date", "acq_time",
    "confidence", "frp", "daynight", "type",
]

# FIRMS "type" codes: 0 presumed vegetation fire, 1 active volcano,
# 2 other static land source (gas flares, industry), 3 offshore.
KEEP_TYPE = 0
# VIIRS confidence is a class: l(ow), n(ominal), h(igh). Low is dropped.
DROP_CONFIDENCE = {"l", "low"}
# MODIS files use a 0-100 number instead; below this counts as low.
NUMERIC_CONFIDENCE_MIN = 30

# Oblast (region) boundaries: OpenStreetMap relations, fetched as GeoJSON from
# the OSM France polygon service. Relation ids come from Wikidata property
# P402 for every current "region of Kazakhstan" (Q836672), which includes the
# three oblasts created in June 2022 (Abai, Zhetisu, Ulytau).
# Boundary data (c) OpenStreetMap contributors, ODbL 1.0.
OSM_POLYGON_URL = "https://polygons.openstreetmap.fr/get_geojson.py?id={rel}&params={params}"
# params = simplification: X-Y-Z in degrees (0 means full detail).
OSM_POLYGON_PARAMS = "0.004000-0.001000-0.001000"
OBLASTS = {
    # name: (OSM relation id, ISO 3166-2 code)
    "Abai": (14243026, "KZ-10"),
    "Akmola": (215743, "KZ-11"),
    "Aktobe": (215683, "KZ-15"),
    "Almaty Region": (215718, "KZ-19"),
    "Atyrau": (214834, "KZ-23"),
    "East Kazakhstan": (215699, "KZ-63"),
    "Jambyl": (215722, "KZ-31"),
    "Karaganda": (215776, "KZ-35"),
    "Kostanay": (1288730, "KZ-39"),
    "Kyzylorda": (215727, "KZ-43"),
    "Mangystau": (215686, "KZ-47"),
    "North Kazakhstan": (215760, "KZ-59"),
    "Pavlodar": (215772, "KZ-55"),
    "Turkistan": (215739, "KZ-61"),
    "Ulytau": (14312737, "KZ-62"),
    "West Kazakhstan": (215441, "KZ-27"),
    "Zhetisu": (14312169, "KZ-33"),
}
# Kazakhstan's whole outline, used to decide which grid cells are "in" it.
KAZAKHSTAN_OSM_RELATION = 214665

# Part 2 settings
GRID_DEG = 0.25        # model grid cell size in degrees (~28 km N-S)
WEATHER_GRID_DEG = 1.0 # weather is fetched on a coarser grid (API quota)
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

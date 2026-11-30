"""Which city the pipeline runs for (Safer SGV).

Every pipeline script (load_data, validate, intersections, match, city_stats) reads the city
from here, so they all agree on file paths and city-specific settings.

Pick the city with `--city "El Monte"` on any script, or the SAFER_CITY env var. No flag means
Temple City, and Temple City keeps its original paths (data/raw, data/processed, outputs) so the
live site's build and its numbers don't move.

Other cities live in their own folder so nothing mixes:
    data/cities/<slug>/raw/<file_stem>_{crashes_all,crashes_pedestrian,parties,victims}.csv
    data/cities/<slug>/processed/
    data/cities/<slug>/outputs/

Temple City's hand-tuned extras (typo aliases, the TIMS top-3 it reproduces, expected row counts)
only make sense for Temple City, so they hang off its config. A new city starts with none of them;
add aliases once you've read that city's match report.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class City:
    name: str                      # display name, also the TIMS "City" dropdown value (title case)
    slug: str                      # folder name, e.g. "el-monte"
    id_prefix: str                 # intersection id prefix, e.g. "TC-" (ids look like TC-122759019)
    bbox: dict | None = None       # rough lat/lon box for the coord_outlier flag; None = from OSM boundary
    road_aliases: dict = field(default_factory=dict)   # crash road-name typo fixes (load_data)
    name_aliases: dict = field(default_factory=dict)   # crash name -> OSM name (match)
    tims_top: tuple = ()           # TIMS's published top intersections (a, b, count) to check against
    expected_rows: dict | None = None  # row counts the raw export should have (validate)
    roadmap: dict | None = None    # earlier quoted figures to reproduce (validate)
    legacy_paths: bool = False     # Temple City: keep data/raw, data/processed, outputs
    osm_relation: int | None = None  # boundary by OSM relation id when Nominatim's name lookup fails

    @property
    def place(self) -> str:
        """OSM / Nominatim query for the city boundary."""
        return f"{self.name}, California, USA"

    @property
    def tims_city(self) -> str:
        """CITY column value in a TIMS export."""
        return self.name.upper()

    @property
    def file_stem(self) -> str:
        return self.slug.replace("-", "_")

    @property
    def base(self) -> Path:
        return ROOT / "data" / "cities" / self.slug

    @property
    def raw(self) -> Path:
        return ROOT / "data" / "raw" if self.legacy_paths else self.base / "raw"

    @property
    def processed(self) -> Path:
        return ROOT / "data" / "processed" if self.legacy_paths else self.base / "processed"

    @property
    def outputs(self) -> Path:
        return ROOT / "outputs" if self.legacy_paths else self.base / "outputs"

    @property
    def boundary_file(self) -> Path:
        return self.processed / f"{self.file_stem}_boundary.geojson"


TEMPLE_CITY = City(
    name="Temple City",
    slug="temple-city",
    id_prefix="TC-",
    # city spans ~34.085-34.125 N, -118.085 to -118.035 W, plus a small buffer
    bbox={"lat_min": 34.075, "lat_max": 34.135, "lon_min": -118.095, "lon_max": -118.025},
    # Obvious typos / missing suffixes / route numbers, applied AFTER suffix standardization.
    # Kept conservative: only fixes that are unambiguous for Temple City.
    road_aliases={
        # Route numbers: every RT 164 / RT 19 crash geocodes to lon ~-118.0735, i.e. Rosemead Blvd.
        "RT 164": "ROSEMEAD BLVD",
        "RT 19": "ROSEMEAD BLVD",
        "ROSEMEAD AVE": "ROSEMEAD BLVD",
        "LA TUNAS BLVD": "LAS TUNAS DR",
        "LAS TUNAS": "LAS TUNAS DR",
        "LASTUNAS DR": "LAS TUNAS DR",
        "ENCINITAS AVE": "ENCINITA AVE",
        "ENICINITA AVE": "ENCINITA AVE",
        "GARABALDI AVE": "GARIBALDI AVE",
        "GARIBPLDI AVE": "GARIBALDI AVE",
        "LOWE AZUSA RD": "LOWER AZUSA RD",
        "LOWER AZUSA": "LOWER AZUSA RD",
        "LOWER AZUSA AVE": "LOWER AZUSA RD",
        "SANTA ANTIA AVE": "SANTA ANITA AVE",
        "CLOVERY AVE": "CLOVERLY AVE",
        "CAMELIA AVE": "CAMELLIA AVE",
        "DANES DR": "DAINES DR",
        "GOLDEN WEST": "GOLDEN WEST AVE",
        "GOLDENWEST AVE": "GOLDEN WEST AVE",
        "LA RUSA DR": "LA ROSA DR",
        "ROWLAND": "ROWLAND AVE",
        "PALMAL AVE": "PAL MAL AVE",
        "DAINES AVE": "DAINES DR",
    },
    name_aliases={
        "RIO HONDA RIVER": "RIO HONDO AVE",  # typo; the only Rio Hondo street in the study area
        "LAS TUNAS OLIVE": "LAS TUNAS DR",   # single record, data-entry merge of two names
    },
    tims_top=(  # TIMS "rank by intersection" (250 ft) as quoted in the roadmap
        ("LAS TUNAS DR", "ENCINITA AVE", 39),
        ("LAS TUNAS DR", "TEMPLE CITY BLVD", 37),
        ("LAS TUNAS DR", "ROSEMEAD BLVD", 33),
    ),
    expected_rows={"crashes": 1057, "pedestrian": 108, "parties": 2277, "victims": 1785},
    roadmap={"killed": 14, "injury_crashes": 1073, "seriously_injured": 77},
    legacy_paths=True,
)

# San Gabriel Valley cities that TIMS lists under Los Angeles County. Only Temple City has data on
# disk today; the rest are ready for an export (see data/README.md). Prefixes are unique.
_SGV = [
    ("Alhambra", "AL-"), ("Arcadia", "AR-"), ("Azusa", "AZ-"), ("Baldwin Park", "BP-"),
    ("Covina", "CV-"), ("Duarte", "DU-"), ("El Monte", "EM-"), ("Glendora", "GL-"),
    ("Irwindale", "IR-"), ("La Puente", "LP-"), ("Monrovia", "MV-"), ("Monterey Park", "MP-"),
    ("Pasadena", "PA-"), ("Rosemead", "RO-"), ("San Gabriel", "SG-"), ("San Marino", "SM-"),
    ("Sierra Madre", "SI-"), ("South El Monte", "SE-"), ("South Pasadena", "SP-"),
    ("West Covina", "WC-"),
]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# SR-19 and SR-164 are Rosemead Blvd wherever they run through the SGV (same as Temple City).
_ROSEMEAD_ROUTES = {"RT 164": "ROSEMEAD BLVD", "RT 19": "ROSEMEAD BLVD", "SR-164": "ROSEMEAD BLVD",
                    "SR-19": "ROSEMEAD BLVD", "SR 164": "ROSEMEAD BLVD", "SR 19": "ROSEMEAD BLVD"}

# Road-name typo fixes added after reading each city's match_report.md ("names not in OSM").
# Only unambiguous ones: the misspelled name is a single real street in or next to that city.
_ROAD_ALIASES = {
    "El Monte": {
        **_ROSEMEAD_ROUTES,
        "MT VIEW RD": "MOUNTAIN VIEW RD", "MT VIEW": "MOUNTAIN VIEW RD", "MOUNT VIEW": "MOUNTAIN VIEW RD",
        "MOUNT VIEW RD": "MOUNTAIN VIEW RD", "MOUNTAINVIEW RD": "MOUNTAIN VIEW RD",
        "MOUNTAINVIEW": "MOUNTAIN VIEW RD", "MOUNAIN VIEW RD": "MOUNTAIN VIEW RD",
        "ELLIOT AVE": "ELLIOTT AVE", "PORTRERO AVE": "POTRERO AVE", "GARVY": "GARVEY AVE",
        "DURGEE AVE": "DURFEE AVE", "RAMON BLVD": "RAMONA BLVD",
    },
    "Rosemead": {
        **_ROSEMEAD_ROUTES,
        "GARBEY AVE": "GARVEY AVE", "ENCINITAS AVE": "ENCINITA AVE", "KELBUM AVE": "KELBURN AVE",
        "ERLSWOOD DR": "EARLSWOOD DR", "NEW MARK AVE": "NEWMARK AVE", "NEWARK AVE": "NEWMARK AVE",
        "VILLIAGE LN": "VILLAGE LN",
    },
    "San Gabriel": {
        **_ROSEMEAD_ROUTES,
        # trailing direction letters (load_data only strips a leading one)
        "ABBOT AV W": "ABBOT AVE", "MARSHALL ST S": "MARSHALL ST", "MARSHALL ST N": "MARSHALL ST",
        "CHESTNUT AV N": "CHESTNUT AVE", "PALM AV E": "PALM AVE", "GLADYS AV W": "GLADYS AVE",
        "VALLEY BL E": "VALLEY BLVD", "CALIFORNIA ST W": "CALIFORNIA ST", "LESLIE DR N": "LESLIE DR",
        "BURTON AV W": "BURTON AVE", "SAN GABRIEL BL S": "SAN GABRIEL BLVD", "E BROADWAY": "EAST BROADWAY",
        "ABBOTT AVE": "ABBOT AVE", "DELMAR AVE": "DEL MAR AVE", "GLAYS AVE": "GLADYS AVE",
        "SA GABRIEL BLVD": "SAN GABRIEL BLVD", "MISSON DR": "MISSION DR", "LAST TUNAS DR": "LAS TUNAS DR",
        "LA TUNAS DR": "LAS TUNAS DR", "SAINT FRANCIS ST": "ST FRANCIS ST",
        "JUNIPERO SIERRA DR": "JUNIPERO SERRA DR",
    },
    "Arcadia": {
        "SECOND AVE": "2ND AVE", "SIXTH AVE": "6TH AVE", "1 ST AVE": "1ST AVE",
        "GOLDENWEST AVE": "GOLDEN WEST AVE", "GOLDENWEST": "GOLDEN WEST AVE",
        "HUNGTINTON DR": "HUNTINGTON DR", "HUNTINGTION DR": "HUNTINGTON DR", "HUNINGTON DR": "HUNTINGTON DR",
        "ELMONTE AVE": "EL MONTE AVE", "WINTROP AVE": "WINTHROP AVE", "MICHILINDA AVE": "MICHILLINDA AVE",
    },
}

# Boundaries looked up by OSM relation id because the name search gets them wrong (Nov 29 2026):
#   Rosemead 10435737: tagged admin=8 instead of admin_level=8, so Nominatim returns the town point.
#   Covina   112060:   "Covina, California, USA" returns West Covina (relation 9319968).
_OSM_RELATION = {"Rosemead": 10435737, "Covina": 112060}

CITIES: dict[str, City] = {TEMPLE_CITY.slug: TEMPLE_CITY}
for _n, _p in _SGV:
    CITIES[_slug(_n)] = City(name=_n, slug=_slug(_n), id_prefix=_p, road_aliases=_ROAD_ALIASES.get(_n, {}),
                             osm_relation=_OSM_RELATION.get(_n))

# Validation only: Temple City rebuilt from public CCRS data through the new-city code path
# (src/sources/ccrs_check.py compares it with the TIMS build). Same OSM place, its own folder.
CITIES["temple-city-ccrs"] = City(name="Temple City", slug="temple-city-ccrs", id_prefix="TC-")


def get(name: str) -> City:
    """'El Monte', 'el-monte' or 'EL MONTE' -> City."""
    key = _slug(name)
    if key not in CITIES:
        raise SystemExit(f"unknown city {name!r}. Known: {', '.join(c.name for c in CITIES.values())}")
    return CITIES[key]


def _from_argv(argv: list[str]) -> str | None:
    for i, a in enumerate(argv):
        if a == "--city" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--city="):
            return a.split("=", 1)[1]
    return None


def current() -> City:
    """City for this run: --city flag, then SAFER_CITY, then Temple City.

    Read from sys.argv at import time (not argparse) because load_data's paths are module
    constants that validate / match import before any main() runs.
    """
    name = _from_argv(sys.argv[1:]) or os.environ.get("SAFER_CITY")
    return get(name) if name else TEMPLE_CITY

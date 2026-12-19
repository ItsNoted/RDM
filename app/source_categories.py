"""Stable categories for magazine sources and one-time migration for legacy rows."""
from collections.abc import Iterable
import unicodedata

GROUPS = {
  "Off-grid & Preparedness": [
    "Living Woods"
  ],
  "Outdoors & Wildlife": [
    "Earth Is Blue",
    "Fish & Wildlife News",
    "Wildlife Express",
    "Fire Management Today",
    "Virginia Wildlife",
    "Australian Wildlife Matters",
    "The Black Range Naturalist",
    "Yale Canopy",
    "Missouri Conservationist",
    "Outdoor America",
    "Connecticut Wildlife",
    "On Wisconsin Outdoors",
    "Wings",
    "X-Ray Mag",
    "Nature Alberta"
  ],
  "Gardening & Farming": [
    "Kentucky Woodlands Magazine",
    "Wild Flower Society Magazine",
    "Cornell CALS Magazine",
    "Morris Arboretum Seasons",
    "Lewis Ginter Botanical Garden Magazine",
    "The Cactus and Succulent Review",
    "Subtropicals",
    "Epiflora",
    "Gleanings",
    "Gardenwise"
  ],
  "Computing & Gaming": [
    "The MagPi",
    "HackSpace",
    "Hello World",
    "Full Circle Magazine",
    "PCLinuxOS Magazine",
    "FreeBSD Journal",
    "Custom PC",
    "Wireframe",
    "ODROID Magazine",
    "CHM Core",
    "Commodore Free",
    "Total Amiga",
    "RetroMagazine World",
    "Paged Out!",
    "Irregular Magazine"
  ],
  "Science & Technology": [
    "NASA Spinoff",
    "CERN Courier",
    "EO Kids",
    "Resolve",
    "NASA Spaceport Magazine",
    "The Messenger",
    "WashU Engineering Momentum",
    "California Geology",
    "Beam Line",
    "The Earth Observer",
    "Sandia Research Magazine",
    "NC State Engineering",
    "Dartmouth Engineer",
    "Texas Engineer",
    "Aviation Safety Callback",
    "Elements of Science",
    "Aperio",
    "Principium",
    "The Observatory",
    "Biodiversity Heritage Library"
  ],
  "Health": [
    "Southwest Utah Health Magazine",
    "UCSF Magazine",
    "NIH MedlinePlus Magazine",
    "USC Health"
  ],
  "History & Culture": [
    "Army History",
    "Collections Magazine",
    "Media History Digital Library",
    "Modernist Journals Project",
    "Library of Congress Magazine",
    "Notes on Virginia",
    "Backdirt",
    "Kaleidoscope",
    "Together Magazine"
  ],
  "Education & Alumni": [
    "UNCG Magazine",
    "Universitas",
    "Caltech Techer",
    "Washington State Magazine",
    "Concordia University Magazine",
    "Penn College Magazine",
    "Missouri S&T Magazine",
    "Wittenberg Magazine",
    "Purdue Alumnus",
    "Andrews FOCUS",
    "UVic Torch",
    "This Is UNBC",
    "CCCU Advance",
    "UD Magazine",
    "Vanderbilt Magazine",
    "Seton Magazine"
  ],
  "Government & Policy": [
    "WIPO Magazine",
    "FAA Safety Briefing",
    "All Hands Magazine: Fleet Edition"
  ],
  "Business & Trades": [
    "Texas Architect",
    "Nebraska Workforce Trends",
    "Econ Focus",
    "Landscape Management",
    "WC&P",
    "American Culinary Federation National Culinary Review",
    "Entrepreneur India",
    "MMR Magazine"
  ],
  "General Collections": [
    "Internet Archive Magazine Rack",
    "Free Magazines PDF",
    "PDFMagaz"
  ]
}
LABELS = tuple(GROUPS)
GENERAL = 'General Collections'

def name_key(name: str) -> str:
    return unicodedata.normalize('NFKC', ' '.join(name.split())).casefold()

KNOWN = {name_key(name): label for label,names in GROUPS.items() for name in names}
assert len(KNOWN) == sum(len(names) for names in GROUPS.values())

def for_source(name: str, category: str | None = None) -> str:
    if category is None:
        category = KNOWN.get(name_key(name))
    if category not in LABELS:
        raise ValueError('Choose a valid source category.')
    return category

def for_catalog(name: str, category: str | None) -> str:
    # Catalog labels predate the stored category list; keep legacy archives addable.
    if category in LABELS:
        return category
    if isinstance(category,str) and name_key(category) in {'woodworking','crafts and trades'}:
        return 'Business & Trades'
    return KNOWN.get(name_key(name),GENERAL)

def with_categories(rows: Iterable[tuple[str,str,str]]):
    return [(*row, for_source(row[0])) for row in rows]

def migrate(conn) -> None:
    if any(col[1] == 'category' for col in conn.execute('PRAGMA table_info(sources)')):
        return
    if not conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    if any(col[1] == 'category' for col in conn.execute('PRAGMA table_info(sources)')):
        return
    # The literals below are from fixed, in-code labels, not a request.
    choices = ','.join("'" + label.replace("'", "''") + "'" for label in LABELS)
    conn.execute("ALTER TABLE sources ADD COLUMN category TEXT NOT NULL DEFAULT 'General Collections'"
                 f" CHECK(category IN ({choices}))")
    assignments = [(KNOWN.get(name_key(name), GENERAL), sid) for sid,name in
                   conn.execute('SELECT id,name FROM sources')]
    conn.executemany('UPDATE sources SET category=? WHERE id=?', assignments)

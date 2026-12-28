"""Update asset cache keys after rebuilding the frontend."""
from hashlib import sha256
from pathlib import Path
import re
root = Path(__file__).resolve().parents[1] / "app" / "static"
index = root / "index.html"
def stamp(match):
    path = match.group(1)
    asset = root / path
    return f"/static/{path}?v={sha256(asset.read_bytes()).hexdigest()[:12]}" if asset.is_file() else match.group(0)
index.write_text(re.sub(r"/static/([\w./-]+\.(?:js|css))\?v=[\w.-]+", stamp, index.read_text()))

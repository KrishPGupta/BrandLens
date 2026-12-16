import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config(path=None):
    """The config in use: an explicit path, else $BRANDLENS_CONFIG (for example config/yelp.yaml), else config/config.yaml."""
    chosen = path or os.environ.get("BRANDLENS_CONFIG")
    p = Path(chosen) if chosen else ROOT / "config" / "config.yaml"
    if not p.is_absolute():
        p = ROOT / p
    with open(p) as f:
        return yaml.safe_load(f)


def not_built_hint(cfg):
    """What to tell the user when the database for the active dataset does not exist yet."""
    if cfg["data"]["source"] == "csv":
        return ("No data has been built for this dataset yet. Convert the Yelp files with: "
                "python -m src.data.yelp_adapter (see --help), then run: python -m src.pipeline")
    return "Database not built. Run: python -m src.pipeline"


def resolve(cfg, key):
    """Absolute path for a key under cfg['paths'], created if missing."""
    p = ROOT / cfg["paths"][key]
    if p.suffix == "":
        p.mkdir(parents=True, exist_ok=True)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
    return p

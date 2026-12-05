"""Build the reference herb or a seeded variant in Blender."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from build_woodland_herbs import build

if __name__ == "__main__":
    build(mint=False)

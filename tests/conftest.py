import sys
from pathlib import Path

# The scraper modules live in scripts/ as plain files, not a package.
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

FIXTURES = Path(__file__).resolve().parent / "fixtures"

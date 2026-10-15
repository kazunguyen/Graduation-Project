"""Paper profile of the shared, contract-controlled GRACE reproduction."""
from pathlib import Path
import sys

SHARED = Path(__file__).resolve().parent.parent / "Reproduced-Code-Based"
sys.path.insert(0, str(SHARED))
from reproduction_pipeline import main  # noqa: E402

if __name__ == "__main__":
    main(variant="paper")

# src/ scripts import each other as top-level modules, so put src/ on the path for tests
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

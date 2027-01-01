"""The owner's limits for everything that runs by itself (limits.json; docs/DEPARTMENTS.md). A number outside BOUNDS counts as the nearest allowed one,
and a file that cannot be read means: nothing extra runs."""
import json
from pathlib import Path

FILE = Path(__file__).with_name("limits.json")
BOUNDS = {"least": (1, 16), "most": (1, 16), "minutes": (0, 120), "group": (4, 50), "after_failures": (1, 10), "give_up_after": (2, 10)}
SCOUTED = (0, 200)           # the bounds of "most" under "scouting": employers waiting at the same time
SAFE = {"workers": {"searcher": {"least": 8, "most": 8}}, "experiments": {"on": False, "minutes": 0, "group": 12, "after_failures": 2, "give_up_after": 5},
        "scouting": {"on": False, "minutes": 0, "most": 0}}


def limits(file: Path = FILE) -> dict:
    """{"workers": {...}, "experiments": {...}, "scouting": {...}}, always complete and within the bounds."""
    try:
        said = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        said = {}
    out = {"workers": {"searcher": _part(said, ("workers", "searcher"))}, "experiments": _part(said, ("experiments",)), "scouting": _part(said, ("scouting",))}
    team = out["workers"]["searcher"]
    team["least"] = min(team["least"], team["most"])
    return out


def _part(said, path) -> dict:
    safe = SAFE
    for step in path:
        safe, said = safe[step], said.get(step) if isinstance(said, dict) else None
    out = {}
    for key, default in safe.items():
        value = said.get(key) if isinstance(said, dict) else None
        if isinstance(default, bool):
            out[key] = value if isinstance(value, bool) else default
        else:
            low, high = SCOUTED if path == ("scouting",) and key == "most" else BOUNDS[key]
            out[key] = max(low, min(high, value)) if isinstance(value, int) and not isinstance(value, bool) else default
    return out

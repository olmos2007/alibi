# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What the program must be told about one case: its time zone, its places, its rule thresholds (D43).

A file `case_settings.json`, in the folder of the documents or given with --settings:

    {"name": "...",
     "timezone": "+06:00",                      or a region with summer time: "Europe/Berlin"
     "locations": [{"id": "loc:office", "name": "...", "city": "...", "lat": 42.87, "lon": 74.6,
                    "access_controlled": true, "aliases": ["the office", "офис"]}],
     "timezones": {"Istanbul": "+03:00"},       places a document may name next to a time
     "rules": {"R7": {"band": 0.85, "window_days": 30}, "R4:round trip": {"window_days": 90}}}

Every key is optional and a key that starts with "_" is a comment. A case without a file uses the settings
of the bundled demo case. The settings are stored in the case file when it is built, so that `add`, `detect`
and the app work with the values the case was built with, and each rule run records its thresholds.

A wrong file stops the build with a message that names the field: a misspelt threshold that is silently
ignored would leave an investigator believing it was used."""
from __future__ import annotations

import functools
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .schema import DEFAULT_TZ

ROOT = Path(__file__).resolve().parent.parent
FILE_NAME = "case_settings.json"
_OFFSET = re.compile(r"([+-])(\d{2}):(\d{2})")
_REGION = re.compile(r"[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+)+")
MAX_BYTES = 2_000_000

# the lowest and highest value a threshold may take: outside them a rule stops meaning what it says
LIMITS = {"ground_kmh": (20, 400), "air_kmh": (200, 2500), "air_overhead_h": (0, 24), "loc_slack_km": (0, 200),
          "tolerance_min": (0, 1440), "window_days": (1, 3650), "window_min": (1, 1440), "tol": (0, 0.5), "band": (0.5, 1)}


class SettingsError(ValueError):
    """The settings file cannot be used; the message says which field and why."""


# --- time zones: a fixed offset, or a region whose offset depends on the date ---
def _fixed(zone: str) -> timezone | None:
    m = _OFFSET.fullmatch(zone)
    if not m:
        return None
    delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))
    delta = -delta if m.group(1) == "-" else delta
    if int(m.group(3)) > 59 or not timedelta(hours=-12) <= delta <= timedelta(hours=14):
        return None
    return timezone(delta)


@functools.lru_cache(maxsize=256)
def zone_info(zone: str):
    """The time zone for '+06:00' or 'Europe/Berlin'; SettingsError for anything else."""
    fixed = _fixed(zone) if isinstance(zone, str) else None
    if fixed is not None:
        return fixed
    if isinstance(zone, str) and _REGION.fullmatch(zone):
        try:
            return ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as e:
            raise SettingsError(f"{zone!r} is not a time zone this computer knows; write its offset, for example \"+06:00\"") from e
    raise SettingsError(f"{zone!r} is not a time zone: write an offset like \"+06:00\" or a region like \"Europe/Berlin\"")


def offset_at(zone: str, local: str | datetime) -> str:
    """The UTC offset of a zone at a local date and time ('2026-07-01' or '2026-07-01T10:00:00'): '+02:00'."""
    if _OFFSET.fullmatch(zone):
        return zone
    when = datetime.fromisoformat(local) if isinstance(local, str) else local
    off = when.replace(tzinfo=zone_info(zone)).utcoffset() or timedelta(0)
    mins = int(off.total_seconds() // 60)
    return f"{'-' if mins < 0 else '+'}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}"


def zones_of_places(locations, timezones: dict) -> dict:
    """Place name -> time zone: the names the settings give a zone, and every place of the list that stands in a
    city among them."""
    zones = {k: v for k, v in timezones.items() if not k.startswith("_")}
    cities = {k.casefold(): v for k, v in zones.items()}
    for place in locations:
        if zone := cities.get((place.get("city") or "").casefold()):
            for name in [place["name"], *(place.get("aliases") or [])]:
                zones.setdefault(name, zone)
    return zones


# --- the settings of a case ---
@dataclass(frozen=True)
class CaseSettings:
    name: str = ""
    timezone: str = DEFAULT_TZ
    locations: tuple = ()
    timezones: dict = field(default_factory=dict)        # place -> zone
    rules: dict = field(default_factory=dict)            # "R7" or "R4:round trip" -> {threshold: value}
    source: str = "default"                              # "default", or the name of the file

    @property
    def gazetteer(self) -> dict:
        return {"locations": [dict(x) for x in self.locations], "timezones": dict(self.timezones)}

    def to_json(self) -> str:
        return json.dumps({"name": self.name, "timezone": self.timezone, "locations": list(self.locations),
                           "timezones": self.timezones, "rules": self.rules, "source": self.source},
                          ensure_ascii=False, sort_keys=True)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()


def _text(where: str, v, empty: bool = False) -> str:
    if not isinstance(v, str) or not (v.strip() or empty):
        raise SettingsError(f"{where} must be a text, got {v!r}")
    return v.strip()


def _number(where: str, v, low: float, high: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
        raise SettingsError(f"{where} must be a number from {low} to {high}, got {v!r}")
    return v


def _known(where: str, d: dict, keys: set[str]) -> dict:
    """The entries of an object without its comments; a key the program does not know is an error."""
    if not isinstance(d, dict):
        raise SettingsError(f"{where} must be an object, got {d!r}"[:200])
    out = {k: v for k, v in d.items() if not k.startswith("_")}
    if unknown := sorted(set(out) - keys):
        raise SettingsError(f"{where} has an unknown key {unknown[0]!r}; known: {', '.join(sorted(keys))}")
    return out


def _location(i: int, x) -> dict:
    where = f"locations[{i}]"
    x = _known(where, x, {"id", "name", "city", "lat", "lon", "access_controlled", "aliases"})
    lid = _text(f"{where}.id", x.get("id"))
    if not re.fullmatch(r"loc:[a-z0-9_]+", lid):
        raise SettingsError(f"{where}.id must look like 'loc:head_office' (small letters, digits, _), got {lid!r}")
    if (x.get("lat") is None) != (x.get("lon") is None):
        raise SettingsError(f"{where} ({lid}) needs both lat and lon, or neither")
    aliases = x.get("aliases") or []
    if not isinstance(aliases, list):
        raise SettingsError(f"{where}.aliases must be a list of texts")
    if not isinstance(x.get("access_controlled", False), bool):
        raise SettingsError(f"{where}.access_controlled must be true or false")
    return {"id": lid, "name": _text(f"{where}.name", x.get("name")),
            "city": _text(f"{where}.city", x["city"]) if x.get("city") is not None else None,
            "lat": _number(f"{where}.lat", x["lat"], -90, 90) if x.get("lat") is not None else None,
            "lon": _number(f"{where}.lon", x["lon"], -180, 180) if x.get("lon") is not None else None,
            "access_controlled": x.get("access_controlled", False),
            "aliases": [_text(f"{where}.aliases[{j}]", a) for j, a in enumerate(aliases)]}


def rule_name(rule) -> str:
    return rule.id + (":" + rule.check if rule.check else "")


def _rules(d) -> dict:
    from .rules import RULES
    known = {rule_name(r): r for r in RULES if r.params}
    out = {}
    for name, values in _known("rules", d, set(known)).items():
        params = known[name].params
        given = _known(f"rules.{name}", values, set(params))
        for k, v in given.items():
            _number(f"rules.{name}.{k}", v, *LIMITS[k])
        if given:
            out[name] = given
    return out


def parse_settings(data, source: str) -> CaseSettings:
    """Settings from the content of the file; whatever it leaves out keeps the default."""
    d = _known("the settings", data, {"name", "timezone", "locations", "timezones", "rules"})
    base = default_settings()
    zone = d.get("timezone", base.timezone)
    zone_info(zone)
    locations = base.locations
    if "locations" in d:
        if not isinstance(d["locations"], list):
            raise SettingsError("locations must be a list")
        locations = tuple(_location(i, x) for i, x in enumerate(d["locations"]))
        ids = [x["id"] for x in locations]
        if twice := sorted({i for i in ids if ids.count(i) > 1}):
            raise SettingsError(f"locations: {twice[0]} is given twice")
    zones = base.timezones if "locations" not in d else {}
    if "timezones" in d:
        if not isinstance(d["timezones"], dict):
            raise SettingsError("timezones must be an object: {\"Istanbul\": \"+03:00\"}")
        zones = {_text("timezones", k): v for k, v in d["timezones"].items() if not k.startswith("_")}
        for v in zones.values():
            zone_info(v)
    return CaseSettings(name=_text("name", d["name"], empty=True) if "name" in d else "", timezone=zone, locations=locations,
                        timezones=zones, rules=_rules(d.get("rules") or {}), source=source)


def load_settings(path: Path) -> CaseSettings:
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise SettingsError(f"{path.name} is larger than {MAX_BYTES // 10**6} MB")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise SettingsError(f"{path}: cannot be read ({e.strerror or e})") from e
    except ValueError as e:
        if isinstance(e, SettingsError):
            raise
        raise SettingsError(f"{path.name} is not valid JSON: {e}") from e
    try:
        return parse_settings(data, path.name)
    except SettingsError as e:
        raise SettingsError(f"{path.name}: {e}") from e


@functools.lru_cache(maxsize=1)
def default_settings() -> CaseSettings:
    """The bundled demo case: places and their time zones from config/gazetteer.json."""
    gaz = json.loads((ROOT / "config" / "gazetteer.json").read_text(encoding="utf-8"))
    return CaseSettings(locations=tuple(gaz["locations"]),
                        timezones={k: v for k, v in (gaz.get("timezones") or {}).items() if not k.startswith("_")})


def settings_for(case_dir: Path, given: Path | None = None) -> CaseSettings:
    """The file given on the command line, else case_settings.json among the documents, else the default."""
    if given is not None:
        return load_settings(given)
    beside = Path(case_dir) / FILE_NAME
    return load_settings(beside) if beside.is_file() else default_settings()


# --- kept in the case file ---
def store(db, settings: CaseSettings) -> None:
    db.execute("MERGE (m:CaseMeta {id: 'meta'}) SET m.settings_json = $json, m.settings_sha256 = $sha",
               {"json": settings.to_json(), "sha": settings.sha256})


def from_db(db) -> CaseSettings:
    """The settings a case was built with; the default for a case made before they were stored. Settings
    that were changed in the file by hand, or damaged, are refused: the thresholds of a run must be known."""
    from . import graph
    rows = graph.q(db, "MATCH (m:CaseMeta {id: 'meta'}) RETURN m.settings_json AS json, m.settings_sha256 AS sha")
    if not rows or not rows[0]["json"]:
        return default_settings()
    text = rows[0]["json"]
    if hashlib.sha256(text.encode()).hexdigest() != rows[0]["sha"]:
        raise SettingsError("the settings stored in this case do not match their checksum; build the case again")
    data = json.loads(text)
    return CaseSettings(name=data["name"], timezone=data["timezone"], locations=tuple(data["locations"]),
                        timezones=data["timezones"], rules=data["rules"], source=data["source"])


def change_rules(db, new: CaseSettings) -> CaseSettings:
    """Give an existing case other rule thresholds. Its time zone and places stay: the facts were read with
    them, so changing those needs a new build. The change goes into the audit trail."""
    from dataclasses import replace

    from . import audit
    settings = replace(from_db(db), rules=new.rules, source=new.source)
    store(db, settings)
    audit.append(db, "settings", {"settings": new.source, "settings_sha256": settings.sha256, "rules": settings.rules})
    return settings


def case_rules(settings: CaseSettings) -> list:
    """The rules with this case's thresholds. Without changes they are the same objects as rules.RULES."""
    from dataclasses import replace

    from .rules import RULES
    return [replace(r, params={**r.params, **settings.rules[rule_name(r)]}) if rule_name(r) in settings.rules else r
            for r in RULES]

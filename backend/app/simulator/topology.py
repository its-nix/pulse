"""Deterministic fleet topology builder (spec §4.1/§5).

`build_fleet(seed)` is a pure function: given the same seed it always returns
the same 200-branch fleet (same names, region/size assignment, equipment, and
per-point nominal values). All randomness is scoped to `random.Random`
instances seeded from the input `seed` — no global RNG state is touched.
"""

from dataclasses import dataclass, field
from random import Random

from app.simulator.catalog import PARAMS

# ---------------------------------------------------------------------------
# Plan dataclasses (interface required by the brief)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PointPlan:
    parameter: str
    unit: str
    nominal: float


@dataclass(frozen=True)
class EquipmentPlan:
    system: str
    kind: str
    label: str
    points: list[PointPlan] = field(default_factory=list)


@dataclass(frozen=True)
class BranchPlan:
    name: str
    region: str
    size: str
    address: str
    equipment: list[EquipmentPlan] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Fleet shape constants
# ---------------------------------------------------------------------------

REGION_COUNTS: dict[str, int] = {
    "צפון": 46,
    "מרכז": 78,
    "שפלה ודרום": 48,
    "ירושלים": 28,
}

SIZE_COUNTS: dict[str, int] = {
    "small": 60,
    "medium": 100,
    "large": 40,
}

SIZE_FACTOR: dict[str, float] = {
    "small": 0.9,
    "medium": 1.0,
    "large": 1.15,
}

# Per-size equipment counts: (hvac_units, panels, ups_units)
_EQUIPMENT_COUNTS: dict[str, tuple[int, int, int]] = {
    "small": (2, 1, 1),
    "medium": (4, 2, 1),
    "large": (6, 3, 2),
}

# Points that are NOT scaled by the branch size factor: their catalog nominal
# is kept as-is (flood: healthy state is always 0; hvac_runtime: a duty-cycle
# fraction, not an equipment capacity that grows with branch size).
_UNSCALED_PARAMS = {"flood", "hvac_runtime"}

_CITIES: list[str] = [
    "תל אביב", "ירושלים", "חיפה", "ראשון לציון", "פתח תקווה", "אשדוד", "נתניה",
    "באר שבע", "בני ברק", "חולון", "רמת גן", "אשקלון", "רחובות", "בת ים",
    "הרצליה", "כפר סבא", "מודיעין", "רעננה", "רמלה", "לוד", "נהריה",
    "קריית גת", "אילת", "עכו", "טבריה", "צפת", "עפולה", "נצרת עילית",
    "קריית שמונה", "בית שאן", "דימונה", "ערד", "שדרות", "אופקים", "נתיבות",
    "יבנה", "גדרה", "זכרון יעקב", "חדרה", "קריית אתא", "קריית ביאליק",
    "קריית מוצקין", "קריית ים", "נס ציונה", "גבעתיים", "הוד השרון",
    "ראש העין", "יהוד", "אור יהודה", "קריית אונו",
]

_NAME_SUFFIXES = ["", " ב'", " ג'", " ד'"]


def _point(parameter: str, size: str, spread_rng: Random) -> PointPlan:
    """Build a single monitoring point with a size-scaled, spread nominal."""
    spec = PARAMS[parameter]
    if parameter in _UNSCALED_PARAMS:
        nominal = spec.nominal
    else:
        spread = spread_rng.uniform(-0.05, 0.05)
        nominal = spec.nominal * SIZE_FACTOR[size] * (1 + spread)
    return PointPlan(parameter=parameter, unit=spec.unit, nominal=nominal)


def _equipment_for_size(size: str, spread_rng: Random) -> list[EquipmentPlan]:
    """Build the fixed equipment template for a branch size."""
    hvac_units, panels, ups_units = _EQUIPMENT_COUNTS[size]
    equipment: list[EquipmentPlan] = []

    for i in range(1, hvac_units + 1):
        equipment.append(
            EquipmentPlan(
                system="hvac",
                kind="compressor",
                label=f"מדחס {i}",
                points=[
                    _point("vibration_rms", size, spread_rng),
                    _point("supply_temp", size, spread_rng),
                    _point("return_temp", size, spread_rng),
                ],
            )
        )

    for i in range(1, panels + 1):
        equipment.append(
            EquipmentPlan(
                system="electrical",
                kind="panel",
                label=f"לוח חשמל {i}",
                points=[
                    _point("phase_load_l1", size, spread_rng),
                    _point("phase_load_l2", size, spread_rng),
                    _point("phase_load_l3", size, spread_rng),
                    _point("thd", size, spread_rng),
                    _point("panel_temp", size, spread_rng),
                ],
            )
        )

    for i in range(1, ups_units + 1):
        equipment.append(
            EquipmentPlan(
                system="ups",
                kind="ups",
                label=f"אל-פסק {i}",
                points=[
                    _point("ups_impedance", size, spread_rng),
                    _point("ups_battery_temp", size, spread_rng),
                ],
            )
        )

    equipment.append(
        EquipmentPlan(
            system="environment",
            kind="comms_room",
            label="חדר תקשורת",
            points=[
                _point("comms_temp", size, spread_rng),
                _point("comms_humidity", size, spread_rng),
                _point("flood", size, spread_rng),
            ],
        )
    )

    equipment.append(
        EquipmentPlan(
            system="environment",
            kind="env",
            label="סביבה",
            points=[
                _point("lobby_temp", size, spread_rng),
                _point("lobby_humidity", size, spread_rng),
                _point("water_flow", size, spread_rng),
                _point("lighting_kw", size, spread_rng),
            ],
        )
    )

    equipment.append(
        EquipmentPlan(
            system="electrical",
            kind="meter",
            label="מונה ראשי",
            points=[_point("energy_kw", size, spread_rng)],
        )
    )

    equipment.append(
        EquipmentPlan(
            system="hvac",
            kind="hvac_control",
            label="בקרת מיזוג",
            points=[_point("hvac_runtime", size, spread_rng)],
        )
    )

    return equipment


def _branch_names(count: int, rng: Random) -> list[str]:
    """`count` unique `סניף <city>` names, cycling cities with suffixes."""
    order = list(range(len(_CITIES)))
    rng.shuffle(order)
    names: list[str] = []
    suffix_idx = 0
    while len(names) < count:
        for city_idx in order:
            if len(names) >= count:
                break
            suffix = _NAME_SUFFIXES[suffix_idx % len(_NAME_SUFFIXES)]
            names.append(f"סניף {_CITIES[city_idx]}{suffix}")
        suffix_idx += 1
    return names


def build_fleet(seed: int) -> list[BranchPlan]:
    """Build the deterministic 200-branch fleet for the given seed."""
    rng = Random(seed)

    # Deterministic region/size assignment: build the (region, size) slot list
    # in a fixed order, then shuffle once with the seeded RNG.
    regions_flat: list[str] = []
    for region, n in REGION_COUNTS.items():
        regions_flat.extend([region] * n)
    sizes_flat: list[str] = []
    for size, n in SIZE_COUNTS.items():
        sizes_flat.extend([size] * n)

    rng.shuffle(regions_flat)
    rng.shuffle(sizes_flat)

    names = _branch_names(len(regions_flat), rng)

    branches: list[BranchPlan] = []
    for idx, (name, region, size) in enumerate(
        zip(names, regions_flat, sizes_flat, strict=True)
    ):
        spread_rng = Random((seed * 1_000_003) + idx)
        address = f"הרצל {idx + 1}, {name.removeprefix('סניף ')}"
        equipment = _equipment_for_size(size, spread_rng)
        branches.append(
            BranchPlan(
                name=name,
                region=region,
                size=size,
                address=address,
                equipment=equipment,
            )
        )

    return branches

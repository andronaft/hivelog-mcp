"""Beekeeping math: a Python port of the HiveLog app's calculators (Dart → Python), sources as in its docs/SOURCES.md.

    lib/feature/feeding_calc.dart  sugar syrup 1:1, 3:2, 2:1 by weight (MSU Extension), volume from the USDA AMS
                                   sucrose table at 20 °C; fondant 4:1 (Utah State University Extension)
    lib/feature/labels.dart        mites per 100 bees, thresholds by colony phase (Honey Bee Health Coalition, 9th ed.)
                                   and the country presets (Australia NVMMP, UK NBU, Ontario OMAFA)
    lib/feature/mite_forecast.dart the day mites reach the threshold, exponential growth from two counts
    lib/feature/treatments.dart,   varroa treatment schedules from the product labels, honey super rules
    lib/feature/super_lock.dart

Pure functions, no I/O.
"""
import math
from dataclasses import dataclass
from datetime import date, timedelta

# --- feeding_calc.dart ----------------------------------------------------------------------------------------------

KG_PER_LB = 0.45359237
LITRES_PER_GALLON = 3.785411784
LB_PER_GAL_TO_KG_PER_L = KG_PER_LB / LITRES_PER_GALLON
WATER_DENSITY = 0.9982  # kg/L at 20 °C


@dataclass(frozen=True)
class Ratio:
    id: str
    label: str
    sugar_per_water: float
    usda_lb_per_gallon: float  # USDA AMS Sucrose Conversion Table, lb per US gallon in air at 20 °C
    brix: float
    use: str

    @property
    def sugar_fraction(self) -> float:
        return self.sugar_per_water / (self.sugar_per_water + 1)

    @property
    def density(self) -> float:
        return self.usda_lb_per_gallon * LB_PER_GAL_TO_KG_PER_L

    @property
    def sugar_per_litre(self) -> float:
        return self.density * self.sugar_fraction


RATIOS = {
    "1:1": Ratio("1:1", "1:1 (50 % sugar)", 1, 10.252, 50.0,
                 "Thin syrup for spring and early summer: stimulates brood rearing and comb building."),
    "3:2": Ratio("3:2", "3:2 (60 % sugar)", 1.5, 10.727, 60.0, "Between the two: the same arithmetic."),
    "2:1": Ratio("2:1", "2:1 (66.7 % sugar)", 2, 11.063, 66.7,
                 "Heavy syrup for autumn feeding of winter stores: less water for the bees to evaporate."),
}


@dataclass(frozen=True)
class SyrupMix:
    ratio: Ratio
    sugar_kg: float
    water_kg: float

    @property
    def water_litres(self) -> float:
        return self.water_kg / WATER_DENSITY

    @property
    def syrup_kg(self) -> float:
        return self.sugar_kg + self.water_kg

    @property
    def syrup_litres(self) -> float:
        return self.syrup_kg / self.ratio.density


def from_sugar(ratio: Ratio, sugar_kg: float) -> SyrupMix:
    return SyrupMix(ratio, sugar_kg, sugar_kg / ratio.sugar_per_water)


def for_syrup(ratio: Ratio, litres: float) -> SyrupMix:
    sugar = litres * ratio.sugar_per_litre
    return SyrupMix(ratio, sugar, sugar / ratio.sugar_per_water)


FONDANT_SUGAR_PER_WATER = 4.0
FONDANT_BOIL = {"c": (113, 116), "f": (235, 240)}
FONDANT_BOIL_HIGH = {"c": (107, 110), "f": (224, 230)}
FONDANT_BEAT = {"c": (93, 99), "f": (200, 210)}


def fondant_water_kg(sugar_kg: float) -> float:
    return sugar_kg / FONDANT_SUGAR_PER_WATER


# --- labels.dart: mite counts and thresholds ------------------------------------------------------------------------

MIN_BEES = 100          # a wash or roll needs this many bees for a percentage
DEFAULT_SAMPLE = 300    # about half a cup of bees (Vermont Agency of Agriculture sampling sheet)
UNLIKELY_PERCENT = 25   # a mite for every four bees: more often a slip than a real count
STALE_DAYS = 30         # Massachusetts MDAR: "Sampling at least once per month is recommended"
OWN_MIN, OWN_MAX = 0.5, 10.0

PHASES = ("dormant", "increase", "peak", "decrease")
PHASE_NAMES = {"dormant": "Dormant", "increase": "Population increase", "peak": "Peak population",
               "decrease": "Population decrease"}


def phase_of(month: int, south: bool = False) -> str:
    """Northern months; the south six months later. The months are the app's mapping of HBHC's colony phases."""
    m = (month + 5) % 12 + 1 if south else month
    if m in (3, 4, 5):
        return "increase"
    if m in (6, 7):
        return "peak"
    if m in (8, 9, 10):
        return "decrease"
    return "dormant"


def hbhc_percent(phase: str) -> float:
    """HBHC Table 1, 'Promptly control' at or above: 1 % dormant and increase, 2 % peak and decrease."""
    return 2.0 if phase in ("peak", "decrease") else 1.0


@dataclass(frozen=True)
class Preset:
    id: str
    country: str
    source: str
    url: str
    seasonal: bool
    months_rule: str

    def percent_on(self, on: date) -> float:
        if self.id == "au_nvmmp":
            return 3.0 if on.month == 12 or on.month <= 2 else 5 / 3
        if self.id == "gb_nbu":
            return 5.0
        return 2.0 if 6 <= on.month <= 10 else 1.0  # ca_on_omafa


PRESETS = {
    "au_nvmmp": Preset("au_nvmmp", "Australia", "National Varroa Mite Management Program, Monitoring (2026)",
                       "https://www.varroa.org.au/monitoring", True,
                       "5 mites per 300 bees (≈1.7 %) 1 March–30 November, 9 per 300 (3 %) December–February"),
    "gb_nbu": Preset("gb_nbu", "United Kingdom", "National Bee Unit, Fact Sheet 13, Estimating Varroa mite "
                     "populations (April 2024)",
                     "https://www.nationalbeeunit.com/assets/PDFs/3_Resources_for_beekeepers/Fact_Sheets/"
                     "Fact_13_Estimating_Varroa_mite_populations.pdf", False, "5 per 100 bees all year"),
    "ca_on_omafa": Preset("ca_on_omafa", "Canada (Ontario)", "Ontario Ministry of Agriculture, Food and Agribusiness, "
                          "Treatment options for honey bee pests and diseases in Ontario (2026)",
                          "https://www.ontario.ca/page/treatment-options-honey-bee-pests-and-diseases-ontario", True,
                          "1 per 100 bees November–May, 2 June–October"),
}
HBHC_SOURCE = ("Honey Bee Health Coalition, Tools for Varroa Management, 9th ed. (2026), Table 1: thresholds by "
               "colony phase; the months per phase are an approximation of the local season")
HBHC_URL = ("https://honeybeehealthcoalition.org/wp-content/uploads/2026/08/"
            "Tools-for-Varroa-Management-Guide-9th-Edition.pdf")


@dataclass(frozen=True)
class Threshold:
    """Which line to use: 'hbhc' (by season, the default), a preset id, or 'own' with a number."""
    source: str = "hbhc"
    south: bool = False
    own: float | None = None

    def at(self, on: date) -> float:
        if self.source == "own" and self.own is not None:
            return self.own
        if self.source in PRESETS:
            return PRESETS[self.source].percent_on(on)
        return hbhc_percent(phase_of(on.month, self.south))


def mites_percent(mites: int, bees: int):
    return mites * 100 / bees if bees >= MIN_BEES else None


def mite_level(percent: float, threshold: float) -> str:
    """Red (high) at or above the threshold, amber (moderate) from half of it, green (low) below."""
    if percent >= threshold:
        return "high"
    if percent >= threshold / 2:
        return "moderate"
    return "low"


# --- mite_forecast.dart ---------------------------------------------------------------------------------------------

MIN_GAP_DAYS, MAX_GAP_DAYS, HORIZON_DAYS, SPREAD = 14, 90, 180, 0.25


def cross_day(latest: date, percent: float, rate: float, threshold: Threshold):
    """First day the level, growing at rate from latest, reaches that day's threshold (within the horizon)."""
    for d in range(1, HORIZON_DAYS + 1):
        day = latest + timedelta(days=d)
        if percent * math.exp(rate * d) >= threshold.at(day):
            return day
    return None


# --- treatments.dart, super_lock.dart -------------------------------------------------------------------------------

@dataclass(frozen=True)
class TreatmentPreset:
    id: str
    name: str
    ingredient: str
    doses: int = 1
    interval_days: int = 7
    remove_after_days: int | None = None
    label: str = ""
    hint: str = ""
    super_rule: str = "check_label"  # allowed, not_during, check_label
    super_wait_days: int | None = None
    super_source: str = ""


_DATCP = "Wisconsin DATCP, 2026 Wisconsin Honey Bee Pest Management Options (summary of the US labels)"
TREATMENTS = {p.id: p for p in [
    TreatmentPreset("apivar", "Apivar", "Amitraz", remove_after_days=42,
                    label="Leave strips inside hive for 42 days, then remove (max 56 days). (" + _DATCP + ")",
                    super_rule="not_during", super_wait_days=14,
                    super_source="US label EPA reg. 87243-1: no strips when honey supers are present; wait 14 days "
                                 "after removing strips before placing honey supers."),
    TreatmentPreset("apitraz", "Apitraz", "Amitraz", remove_after_days=70,
                    label="With brood, strips are removed only after 10 weeks; without brood they may come out "
                          "after 6 weeks. (UK VMD SPC, April 2023)",
                    hint="Without brood: out after 42 days", super_rule="not_during",
                    super_source="UK VMD SPC: treat when honey supers are not present; not during honey flow."),
    TreatmentPreset("formic_pro", "Formic Pro", "Formic acid", remove_after_days=14,
                    label="Use 2 pads (staggered) for 14 days, or one pad for 10 days and a second for 10 more. "
                          "(" + _DATCP + ")",
                    super_rule="allowed",
                    super_source="US label EPA reg. 75710-3: a honey super may be added at the time of application."),
    TreatmentPreset("apiguard", "Apiguard", "Thymol", doses=2, interval_days=14, remove_after_days=28,
                    label="After two weeks, repeat treatment for 2–4 weeks (4–6 weeks in all). (" + _DATCP + ")",
                    super_rule="not_during", super_wait_days=0,
                    super_source="US label EPA reg. 79671-1: remove surplus honey supers before treating; they can "
                                 "go back on right after the treatment ends."),
    TreatmentPreset("apilife_var", "Api Life Var", "Thymol", doses=3, interval_days=7, remove_after_days=26,
                    label="First tablet 7–10 days, second 7–10 days, third 12 days. (" + _DATCP + ")",
                    super_rule="not_during",
                    super_source="Wisconsin DATCP: not for use during nectar flow; remove 30 days before harvest."),
    TreatmentPreset("hopguard", "HopGuard 3", "Hop beta acids", remove_after_days=14,
                    label="Leave strips in hive for 14 days (max 30 days). (" + _DATCP + ")",
                    super_rule="allowed", super_source="Wisconsin DATCP and HBHC 9th ed.: can be used with honey "
                                                       "supers."),
    TreatmentPreset("polyvar_yellow", "PolyVar Yellow", "Flumethrin", remove_after_days=63,
                    label="At least 9 weeks until the end of flight activity, not longer than 4 months. "
                          "(UK VMD SPC, April 2021)",
                    super_rule="not_during", super_source="UK VMD SPC: do not use during honey flow."),
    TreatmentPreset("oxalic_trickle", "Oxalic acid (trickle)", "Oxalic acid",
                    label="Use when little to no brood is present in hive. (" + _DATCP + ")",
                    hint="Works with little or no brood",
                    super_source="Labels differ by country (allowed on the US Api-Bioxal label, not with supers in "
                                 "the EU and UK): check yours."),
    TreatmentPreset("oxalic_vapour", "Oxalic acid (vapour)", "Oxalic acid",
                    label="Vaporize per brood box as the label of your product says. (" + _DATCP + ")",
                    hint="Works with little or no brood",
                    super_source="Labels differ by country: check yours."),
    TreatmentPreset("oxybee", "Oxybee", "Oxalic acid",
                    label="Only once, in broodless colonies. (EU package leaflet)", hint="Broodless colonies, once",
                    super_source="The Oxybee super text was not read: check your label."),
    TreatmentPreset("varromed", "VarroMed", "Oxalic and formic acid", doses=3, interval_days=6,
                    label="Autumn: repeated twice, 6 days apart (3 administrations), up to 5 when the mite fall stays "
                          "high; once in a broodless winter. (EU SPC, 2019)",
                    hint="Without brood in winter: one trickle only", super_rule="not_during",
                    super_source="EU SPC: not during the nectar flow or with honey chambers on the hive."),
    TreatmentPreset("varroxsan", "VarroxSan", "Oxalic acid", remove_after_days=42,
                    label="Leave strips in hive for 42–56 days (max. 56 days). (" + _DATCP + ")",
                    super_rule="allowed", super_source="Wisconsin DATCP and HBHC 9th ed.: approved with honey supers "
                                                       "in place; avoid intense nectar flow."),
]}


def treatment_steps(start: date, doses: int, interval_days: int, remove_after_days):
    """Every dose and the removal, in date order: [(day, 'dose', n) …, (day, 'remove', 0)]."""
    steps = [(start + timedelta(days=i * interval_days), "dose", i + 1) for i in range(doses)]
    if remove_after_days is not None:
        steps.append((start + timedelta(days=remove_after_days), "remove", 0))
    steps.sort(key=lambda s: s[0])
    return steps


def super_conflict(rule: str, wait, start: date, out: date, day: date) -> bool:
    """SuperLock.check for one treatment: is a super added on day in the time the label forbids (or questions)?"""
    if rule == "allowed" or day < start:
        return False
    w = wait if rule == "not_during" else None
    if w is not None and w > 0:
        return day < out + timedelta(days=w)
    return day <= out

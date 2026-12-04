"""HiveLog MCP: beekeeping math as a read-only MCP server (Python MCP SDK 2.x).

    pip install -r requirements.txt && python server.py      # http://127.0.0.1:8000/mcp
    python server.py --stdio                                 # for Claude Desktop, Cursor and other local clients
The Dre Dev MCP host imports this package next to the other apps' servers and mounts build_app() at /hivelog.

Pure arithmetic on the user's numbers: nothing is stored, nothing is logged with the inputs, nothing is sent anywhere.
"""
import math
import os
import sys
from datetime import date, timedelta
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import core as b
from .links import AppLinks, WEBSITE_URL, app_links

MAX_SUGAR = 1e5    # kg or lb: far above any apiary, low enough that no call can strain the server
MAX_SYRUP = 1e5    # litres or US gallons
MAX_MITES = 100000
MAX_BEES = 100000
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def _ro(title: str) -> ToolAnnotations:
    """READ_ONLY with the tool's title: directories (Claude's) read annotations.title."""
    return READ_ONLY.model_copy(update={"title": title})
LABEL_FIRST = "From the product label. Your own pack and local rules come first."

server = MCPServer(
    name="hivelog",
    title="HiveLog: beekeeping feeding and varroa calculator",
    version="0.1.0",
    website_url=WEBSITE_URL,
    instructions=(
        "Beekeeping math from the HiveLog app: how much sugar and water make 1:1, 3:2 or 2:1 sugar syrup (by weight, "
        "volume from the USDA sucrose table) or fondant; a varroa alcohol wash or sugar roll as mites per 100 bees "
        "against the Honey Bee Health Coalition threshold for the season or a country's published line; when the "
        "mite level will reach the threshold from two counts; and a varroa treatment's schedule and honey super rule "
        "from its label. Ask for the hemisphere (or country) and the date of a mite count when they matter and are "
        "missing. Thresholds and schedules are guides from published sources, not a diagnosis: the product label "
        "and local rules come first, and the app gives no medicine doses."
    ),
)


def _check_dates(*days) -> None:
    for d in days:
        if d is not None and not (date(1900, 1, 1) <= d <= date(2200, 12, 31)):
            raise ToolError("Dates must be between 1900 and 2200.")


def _r(x: float, digits: int = 2) -> float:
    return round(x, digits)


def _range(t: dict, unit: str) -> str:
    lo, hi = t[unit]
    return f"{lo}–{hi} °{unit.upper()}"


# --- syrup ----------------------------------------------------------------------------------------------------------

class SyrupResult(BaseModel):
    feed: str
    sugar_kg: float
    sugar_lb: float
    water_kg: float = Field(description="Water to weigh (1 kg ≈ 1 L)")
    water_litres: float
    water_lb: float
    water_us_gallons: float
    makes_kg: float
    makes_litres: float | None = Field(None, description="Syrup volume at 20 °C; none for fondant")
    makes_us_gallons: float | None = None
    sugar_percent: float
    use: str
    steps: str | None = Field(None, description="Fondant: how to boil and beat it")
    method: str
    more: AppLinks


@server.tool(title="Sugar syrup and fondant for feeding bees", annotations=_ro("Sugar syrup and fondant for feeding bees"))
def mix_sugar_syrup_for_bees(
    ratio: Literal["1:1", "3:2", "2:1", "fondant"] = Field(
        "2:1", description="Sugar to water by weight: 1:1 spring, 2:1 autumn/winter stores, fondant 4:1"),
    sugar: float | None = Field(None, gt=0, le=MAX_SUGAR, allow_inf_nan=False,
                                description="Sugar you have, in sugar_unit: gives the water and the syrup it makes"),
    sugar_unit: Literal["kg", "lb"] = "kg",
    syrup_volume: float | None = Field(None, gt=0, le=MAX_SYRUP, allow_inf_nan=False,
                                       description="Finished syrup wanted, in volume_unit: gives the sugar and water"),
    volume_unit: Literal["L", "gal"] = Field("L", description="Litres or US gallons"),
) -> SyrupResult:
    """Sugar syrup calculator for feeding bees: sugar and water for 1:1 (50 %), 3:2 (60 %) or 2:1 (66.7 %) syrup
    by weight, as Michigan State University Extension recommends, from the sugar you have or for the litres or
    gallons of syrup you want in the feeder. Syrup volume uses the USDA AMS Sucrose Conversion Table (lb per US
    gallon at 20 °C: 10.252, 10.727, 11.063), so 10 L of 1:1 needs 6.14 kg sugar and 6.14 kg water. Also bee
    fondant (candy board): 4 parts sugar to 1 part water by weight, boiled to 113–116 °C (235–240 °F), Utah State
    University Extension."""
    if (sugar is None) == (syrup_volume is None):
        raise ToolError("Give either sugar (to find the water) or syrup_volume (to find the sugar and water).")
    sugar_kg = sugar * (b.KG_PER_LB if sugar_unit == "lb" else 1) if sugar is not None else None
    litres = syrup_volume * (b.LITRES_PER_GALLON if volume_unit == "gal" else 1) if syrup_volume is not None else None
    if ratio == "fondant":
        if sugar_kg is None:
            raise ToolError("Fondant is set, not poured: give the sugar weight, not a syrup volume.")
        water = b.fondant_water_kg(sugar_kg)
        return SyrupResult(
            feed="Fondant (4:1 by weight)",
            sugar_kg=_r(sugar_kg), sugar_lb=_r(sugar_kg / b.KG_PER_LB), water_kg=_r(water),
            water_litres=_r(water / b.WATER_DENSITY), water_lb=_r(water / b.KG_PER_LB),
            water_us_gallons=_r(water / b.WATER_DENSITY / b.LITRES_PER_GALLON, 3),
            makes_kg=_r(sugar_kg + water), sugar_percent=80.0,
            use="Winter emergency feed placed on the top bars when stores run low; syrup should not be fed in winter "
                "(National Bee Unit).",
            steps=(f"Dissolve the sugar in simmering water and stop stirring once it boils. Boil to "
                   f"{_range(b.FONDANT_BOIL, 'c')} ({_range(b.FONDANT_BOIL, 'f')}), or "
                   f"{_range(b.FONDANT_BOIL_HIGH, 'c')} ({_range(b.FONDANT_BOIL_HIGH, 'f')}) at high elevation; let it "
                   f"cool to {_range(b.FONDANT_BEAT, 'c')} ({_range(b.FONDANT_BEAT, 'f')}), then beat until white and "
                   f"thick. Pour into flat dishes and let set. Use plain white sugar; hot sugar burns."),
            method="Utah State University Extension, Bee Nutrition: 4 lb sugar to 16 oz water. Weight before boiling; "
                   "some water boils off.",
            more=app_links("fondant"),
        )
    r = b.RATIOS[ratio]
    mix = b.from_sugar(r, sugar_kg) if sugar_kg is not None else b.for_syrup(r, litres)
    return SyrupResult(
        feed=f"{r.label} sugar syrup",
        sugar_kg=_r(mix.sugar_kg), sugar_lb=_r(mix.sugar_kg / b.KG_PER_LB),
        water_kg=_r(mix.water_kg), water_litres=_r(mix.water_litres), water_lb=_r(mix.water_kg / b.KG_PER_LB),
        water_us_gallons=_r(mix.water_litres / b.LITRES_PER_GALLON, 3),
        makes_kg=_r(mix.syrup_kg), makes_litres=_r(mix.syrup_litres),
        makes_us_gallons=_r(mix.syrup_litres / b.LITRES_PER_GALLON, 3),
        sugar_percent=_r(r.sugar_fraction * 100, 1), use=r.use,
        method=f"Ratio by weight (Michigan State University Extension). Syrup volume: USDA AMS Sucrose Conversion "
               f"Table, {r.brix:g} °Brix = {r.usda_lb_per_gallon} lb per US gallon at 20 °C; water 0.9982 kg/L. Weigh "
               f"the sugar: cups of sugar don't give these ratios.",
        more=app_links("syrup"),
    )


# --- mite count -----------------------------------------------------------------------------------------------------

ThresholdSource = Literal["hbhc", "au_nvmmp", "gb_nbu", "ca_on_omafa", "own"]


def _threshold(source: str, hemisphere: str, own: float | None) -> "b.Threshold":
    if source == "own" and own is None:
        raise ToolError("threshold_source 'own' needs own_threshold_percent (0.5 to 10 mites per 100 bees).")
    return b.Threshold(source=source, south=hemisphere == "south", own=own)


def _source_text(t: "b.Threshold") -> str:
    if t.source == "own":
        return "Your own threshold, all year"
    if t.source in b.PRESETS:
        p = b.PRESETS[t.source]
        return f"{p.source} ({p.country}): {p.months_rule}. {p.url}"
    return b.HBHC_SOURCE + ". " + b.HBHC_URL


class MiteResult(BaseModel):
    method: str
    mites_per_100_bees: float | None = Field(None, description="Wash or roll: mites ÷ bees × 100 (= % infestation)")
    mites_per_day: float | None = Field(None, description="Sticky board: natural mite drop per day")
    threshold_per_100_bees: float | None = None
    colony_phase: str | None = None
    level: str | None = Field(None, description="low (green), moderate (amber, from half the threshold) or high "
                                                "(red, at or above: treat promptly)")
    meaning: str
    threshold_source: str | None = None
    in_a_300_bee_sample: str | None = None
    warnings: list[str]
    more: AppLinks


@server.tool(title="Varroa mite count: mites per 100 bees against the threshold", annotations=_ro("Varroa mite count: mites per 100 bees against the threshold"))
def check_varroa_mite_count(
    mites: int = Field(ge=0, le=MAX_MITES, description="Mites counted"),
    sample: int = Field(300, ge=1, le=MAX_BEES,
                        description="Bees in the sample (about 300 = half a cup) for a wash or roll; days on the "
                                    "board for a sticky board"),
    method: Literal["alcohol_wash", "sugar_roll", "sticky_board"] = "alcohol_wash",
    count_date: date | None = Field(None, description="Day of the count (YYYY-MM-DD); today when not given"),
    hemisphere: Literal["north", "south"] = "north",
    threshold_source: ThresholdSource = Field(
        "hbhc", description="hbhc: Honey Bee Health Coalition by season (default); au_nvmmp: Australia; gb_nbu: UK "
                            "National Bee Unit; ca_on_omafa: Ontario; own: your number"),
    own_threshold_percent: float | None = Field(None, ge=b.OWN_MIN, le=b.OWN_MAX, allow_inf_nan=False),
) -> MiteResult:
    """Varroa mite infestation from an alcohol wash or sugar roll: mites per 100 bees (% infestation = mites ÷ bees
    × 100) compared with the treatment threshold for that time of year, by the Honey Bee Health Coalition's Tools for
    Varroa Management (9th ed.): 1 % in the dormant and population increase phases, 2 % at the peak and in the
    decrease (northern months March–May increase, June–July peak, August–October decrease; the southern hemisphere
    six months later). Or a country's line: Australia NVMMP, UK National Bee Unit (5 %), Ontario OMAFA. Sticky
    boards give the natural mite drop per day, with no threshold."""
    _check_dates(count_date)
    on = count_date or date.today()
    warnings: list[str] = []
    links = app_links("mite_count")
    if method == "sticky_board":
        return MiteResult(
            method=method, mites_per_day=_r(mites / sample, 1),
            meaning="Natural mite drop per day. None of the app's sources gives a per-day threshold for sticky "
                    "boards: compare with this hive's earlier boards, and confirm with a wash or roll.",
            warnings=warnings, more=links)
    if sample < b.MIN_BEES:
        raise ToolError(f"A wash or roll needs at least {b.MIN_BEES} bees for a percentage (about 300 is usual): "
                        f"with {sample} bees the result would be noise.")
    if mites > sample:
        raise ToolError("More mites than bees in the sample: check the numbers (bees typed as mites?).")
    t = _threshold(threshold_source, hemisphere, own_threshold_percent)
    p = b.mites_percent(mites, sample)
    line = t.at(on)
    level = b.mite_level(p, line)
    phase = b.PHASE_NAMES[b.phase_of(on.month, t.south)] if threshold_source == "hbhc" else None
    if p >= b.UNLIKELY_PERCENT:
        warnings.append("A mite for every four bees or more is very rare: check the count and the sample size.")
    if method == "sugar_roll":
        warnings.append("A sugar roll recovers fewer mites than an alcohol wash; the same thresholds are used.")
    if threshold_source == "hbhc":
        warnings.append("The months of each colony phase are approximate: your local season decides. Sample just "
                        "before the bees cluster for winter, and monthly from the population increase on.")
    meaning = {
        "high": "At or above the threshold: control mites promptly.",
        "moderate": "Below the threshold but at least half of it: count again soon and plan a treatment.",
        "low": "Below half the threshold: immediate control not needed; keep counting monthly.",
    }[level]
    return MiteResult(
        method=method, mites_per_100_bees=_r(p, 2), threshold_per_100_bees=_r(line, 2), colony_phase=phase,
        level=level, meaning=meaning, threshold_source=_source_text(t),
        in_a_300_bee_sample=f"The threshold is {math.ceil(line * 3 - 1e-9)} mites in a 300-bee sample.",
        warnings=warnings, more=links)


# --- forecast -------------------------------------------------------------------------------------------------------

class ForecastResult(BaseModel):
    earlier_per_100_bees: float
    latest_per_100_bees: float
    days_between: int
    growth_per_day: float = Field(description="Exponential rate, ln units per day")
    doubling_days: int
    reaches_threshold_from: date = Field(description="At a 25 % faster rate")
    reaches_threshold_by: date = Field(description="At a 25 % slower rate, or the 180-day horizon")
    threshold_per_100_bees: float
    threshold_source: str
    method: str
    note: str
    more: AppLinks


@server.tool(title="When will varroa mites reach the treatment threshold?", annotations=_ro("When will varroa mites reach the treatment threshold?"))
def forecast_varroa_threshold_date(
    earlier_date: date = Field(description="Day of the earlier wash or roll (YYYY-MM-DD)"),
    earlier_mites: int = Field(ge=0, le=MAX_MITES),
    latest_date: date = Field(description="Day of the latest wash or roll, 14 to 90 days after the earlier one"),
    latest_mites: int = Field(ge=0, le=MAX_MITES),
    earlier_bees: int = Field(300, ge=b.MIN_BEES, le=MAX_BEES),
    latest_bees: int = Field(300, ge=b.MIN_BEES, le=MAX_BEES),
    treated_between_or_now: bool = Field(False, description="A treatment ran between the counts or is running now"),
    today: date | None = Field(None, description="Today (YYYY-MM-DD); the latest count must be at most 30 days old"),
    hemisphere: Literal["north", "south"] = "north",
    threshold_source: ThresholdSource = "hbhc",
    own_threshold_percent: float | None = Field(None, ge=b.OWN_MIN, le=b.OWN_MAX, allow_inf_nan=False),
) -> ForecastResult:
    """Varroa mite growth forecast: from a hive's two latest alcohol washes or sugar rolls (14–90 days apart, no
    treatment between them, the level rising and still under the threshold), the range of days when the mite level
    would reach the season's treatment threshold if it kept growing at the same exponential rate (rate = ln(p2 ÷ p1)
    ÷ days; the range is that rate 25 % faster to 25 % slower, never past 180 days). Mite populations grow roughly
    exponentially while there is brood ('can double monthly', Honey Bee Health Coalition). A guess from two counts,
    to plan the next count or a treatment."""
    _check_dates(earlier_date, latest_date, today)
    now = today or date.today()
    if latest_mites > latest_bees or earlier_mites > earlier_bees:
        raise ToolError("More mites than bees in a sample: check the numbers.")
    gap = (latest_date - earlier_date).days
    if gap < b.MIN_GAP_DAYS:
        raise ToolError(f"The counts are {gap} days apart: at least {b.MIN_GAP_DAYS} are needed to read a rate.")
    if gap > b.MAX_GAP_DAYS:
        raise ToolError(f"The counts are {gap} days apart: over {b.MAX_GAP_DAYS} days the earlier one says too little "
                        f"about the rate now.")
    if (now - latest_date).days > b.STALE_DAYS:
        raise ToolError("The latest count is more than 30 days old: count again first (sampling at least once a "
                        "month is recommended).")
    if treated_between_or_now:
        raise ToolError("A treatment between the counts or running now changes the rate: no forecast. Count again "
                        "after the treatment.")
    t = _threshold(threshold_source, hemisphere, own_threshold_percent)
    p1 = b.mites_percent(earlier_mites, earlier_bees)
    p2 = b.mites_percent(latest_mites, latest_bees)
    if p2 <= 0 or p1 <= 0:
        raise ToolError("Both counts need at least one mite to read a growth rate.")
    if p2 >= t.at(latest_date):
        raise ToolError(f"The latest count ({p2:.1f} per 100 bees) is already at or above the threshold "
                        f"({t.at(latest_date):g}): no forecast needed, control mites promptly.")
    if p2 <= p1:
        raise ToolError("The mite level did not rise between the counts: no growth to forecast.")
    rate = math.log(p2 / p1) / gap
    fast = b.cross_day(latest_date, p2, rate * (1 + b.SPREAD), t)
    if fast is None:
        raise ToolError("At this rate the level stays under the threshold for the next 180 days.")
    slow = b.cross_day(latest_date, p2, rate * (1 - b.SPREAD), t)
    end = slow or latest_date + timedelta(days=b.HORIZON_DAYS)
    if end < now:
        raise ToolError("The forecast range has already passed: count again.")
    return ForecastResult(
        earlier_per_100_bees=_r(p1), latest_per_100_bees=_r(p2), days_between=gap, growth_per_day=round(rate, 5),
        doubling_days=round(math.log(2) / rate), reaches_threshold_from=fast, reaches_threshold_by=end,
        threshold_per_100_bees=_r(t.at(fast)), threshold_source=_source_text(t),
        method="Exponential growth: level(d) = latest × e^(rate × d), rate = ln(latest ÷ earlier) ÷ days between; "
               "the first day it reaches that day's threshold, at the rate ±25 %, within 180 days.",
        note="A guess from two counts: brood, season, robbing and drifting change the rate. Count again before the "
             "range starts.",
        more=app_links("mite_forecast"),
    )


# --- treatment schedule ---------------------------------------------------------------------------------------------

class Step(BaseModel):
    day: date
    action: str


class TreatmentPlan(BaseModel):
    product: str
    active_ingredient: str
    steps: list[Step]
    in_hive_until: date = Field(description="The product's last day in the hive (strips out or the last dose)")
    honey_supers: str
    supers_from: date | None = Field(None, description="First day honey supers may go on, when the label gives one")
    super_on_date_ok: bool | None = Field(None, description="For check_super_date: False when the label forbids or "
                                                            "questions a super that day")
    label_rule: str
    note: str
    more: AppLinks


REMOVE_WORD = {"apiguard": "Remove trays", "apilife_var": "Remove tablets", "formic_pro": "Remove pads"}


@server.tool(title="Varroa treatment schedule and honey super rule", annotations=_ro("Varroa treatment schedule and honey super rule"))
def plan_varroa_treatment(
    product: Literal["apivar", "apitraz", "formic_pro", "apiguard", "apilife_var", "hopguard", "polyvar_yellow",
                     "oxalic_trickle", "oxalic_vapour", "oxybee", "varromed", "varroxsan"],
    start: date = Field(description="Day the treatment goes in (YYYY-MM-DD)"),
    check_super_date: date | None = Field(None, description="Optional: a day you want to put a honey super on"),
) -> TreatmentPlan:
    """Varroa treatment calendar from the product label: the days of each dose and the day strips, pads or trays
    come out (Apivar amitraz 42 days, Apitraz 70, Formic Pro 14, Apiguard thymol 2 trays 14 days apart and out after
    28, Api Life Var 3 tablets 7 days apart and out after 26, HopGuard 3 14, PolyVar Yellow 63, VarroxSan 42,
    VarroMed 3 trickles 6 days apart, oxalic acid trickle or vapour once), and whether honey supers may be on: e.g.
    Apivar, no supers while in and only 14 days after removal; Formic Pro, HopGuard 3, VarroxSan allowed. From the
    US labels as summarised by Wisconsin DATCP and the EU/UK product summaries. Timing only, no doses."""
    _check_dates(start, check_super_date)
    p = b.TREATMENTS[product]
    steps = b.treatment_steps(start, p.doses, p.interval_days, p.remove_after_days)
    out = steps[-1][0]
    action = lambda kind, n: (REMOVE_WORD.get(product, "Remove strips") if kind == "remove"
                              else ("Apply" if p.doses == 1 else f"Dose {n} of {p.doses}"))
    supers_from = None
    if p.super_rule == "not_during" and p.super_wait_days is not None:
        supers_from = out + timedelta(days=p.super_wait_days)
    super_text = {
        "allowed": "Allowed by the label while it is in.",
        "not_during": "No honey supers while it is in" + (
            f"; supers from {supers_from.isoformat()}." if supers_from and supers_from != out else "."),
        "check_label": "Labels differ on honey supers with this product: check yours.",
    }[p.super_rule]
    ok = None
    if check_super_date is not None:
        ok = not b.super_conflict(p.super_rule, p.super_wait_days, start, out, check_super_date)
    return TreatmentPlan(
        product=p.name, active_ingredient=p.ingredient,
        steps=[Step(day=d, action=action(kind, n)) for d, kind, n in steps],
        in_hive_until=out, honey_supers=f"{super_text} {p.super_source}", supers_from=supers_from,
        super_on_date_ok=ok, label_rule=p.label + (f" {p.hint}." if p.hint else ""),
        note="Timing from the label as published; labels differ by country and product version. " + LABEL_FIRST
             + " Doses: follow your product's label.",
        more=app_links("treatment"),
    )


# Plain-text routes next to /mcp: the OpenAI domain check and a health check for the proxy and uptime monitors.
from starlette.requests import Request
from starlette.responses import PlainTextResponse


@server.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
async def openai_apps_challenge(request: Request) -> PlainTextResponse:
    token = os.environ.get("OPENAI_APPS_CHALLENGE", "").strip()
    return PlainTextResponse(token, status_code=200 if token else 404)


@server.custom_route("/health", methods=["GET"])
async def health(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def build_app():
    """PUBLIC_HOST (e.g. mcp.zhukovskyi.space) is the Host the proxy passes; other hosts are refused (DNS rebinding
    protection). Without it only localhost works."""
    from mcp.server.transport_security import TransportSecuritySettings

    port = os.environ.get("PORT", "8000")
    hosts = ["127.0.0.1", f"127.0.0.1:{port}", "localhost", f"localhost:{port}"]
    origins = ["https://chatgpt.com", "https://chat.openai.com", "https://platform.openai.com", "https://claude.ai"]
    origins += [o.strip() for o in os.environ.get("EXTRA_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    public = os.environ.get("PUBLIC_HOST", "").strip()
    if public:
        hosts.append(public)
        origins.append(f"https://{public}")
    security = TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)
    app = server.streamable_http_app(stateless_http=True, json_response=True, transport_security=security,
                                     host=os.environ.get("HOST", "127.0.0.1"),
                                     streamable_http_path=os.environ.get("MCP_PATH", "/mcp"))
    return NoStreamOnGet(app)  # .app is the inner Starlette app; the multi-server host starts its lifespan


class NoStreamOnGet:
    """Stateless JSON server: GET on the MCP path answers 405 at once instead of holding an event stream open."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"].rstrip("/").endswith("/mcp"):
            await PlainTextResponse("MCP endpoint: send JSON-RPC with POST.", status_code=405,
                                    headers={"Allow": "POST"})(scope, receive, send)
            return
        await self.app(scope, receive, send)


def main():
    if "--stdio" in sys.argv:
        server.run("stdio")
    else:
        import uvicorn

        uvicorn.run(build_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")),
                    proxy_headers=True, forwarded_allow_ips="127.0.0.1", access_log=True)

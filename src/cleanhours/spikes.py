"""Price-spike explainer: detect events, gather evidence, classify the cause with Claude.

Pipeline
1. ``detect_and_package`` - take the most severe events from ``fct_price_events`` inside the
   window where AEMO market notices exist, and build an evidence packet for each: prices in
   every region at the peak, demand against its normal range, fuel-mix change, the units
   whose output fell, and every market notice issued around the event.
2. ``classify_all`` - send each packet to Claude (structured output, one call per event).
   Responses are cached in ``data/llm_cache/`` keyed on model + prompt version + packet, and
   committed, so the project runs end to end without an ``ANTHROPIC_API_KEY``. With no key
   and no cache entry, a transparent rule-based classifier fills in and is labelled as such.
3. ``evaluate`` - accuracy against the hand-labelled test set in ``data/eval/spike_labels.csv``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from typing import Literal

import duckdb
import pandas as pd
from pydantic import BaseModel, Field

from .config import load_config, paths

PROMPT_VERSION = "v1"
CAUSES = (
    "generator_outage",
    "network_constraint",
    "lack_of_reserve",
    "high_demand",
    "low_renewables",
    "market_intervention",
    "other",
)
Cause = Literal[
    "generator_outage",
    "network_constraint",
    "lack_of_reserve",
    "high_demand",
    "low_renewables",
    "market_intervention",
    "other",
]
NOTICES_URL = "https://www.aemo.com.au/market-notices"
NOISE_TYPES = {
    "PRICES SUBJECT TO REVIEW",
    "PRICES UNCHANGED",
    "MARKET SYSTEMS",
    "SETTLEMENTS RESIDUE",
}


class SpikeExplanation(BaseModel):
    primary_cause: Cause = Field(description="The single main driver of the price event.")
    secondary_causes: list[Cause] = Field(description="Other contributing drivers, may be empty.")
    confidence: Literal["low", "medium", "high"]
    explanation: str = Field(
        description="Two or three plain-English sentences for a household reader."
    )
    cited_notice_ids: list[int] = Field(description="IDs of the market notices that support it.")


SYSTEM_PROMPT = """You explain wholesale electricity price spikes in Australia's National \
Electricity Market (NEM) for a general audience.

You get one evidence packet as JSON: the region and time of a price event (NEM time, \
UTC+10, interval-ending), prices in all five regions at the peak, demand compared with its \
usual range, the change in wind, solar and other fuels against the same time the day \
before, the generating units whose output fell most as the event started, and the AEMO \
market notices issued from six hours before to two hours after.

Pick the primary cause from this list:
- generator_outage: an unplanned trip or forced outage of generation removed supply.
- network_constraint: a transmission outage, interconnector limit or binding network \
constraint separated the region from cheaper supply. Prices in neighbouring regions \
staying low is a strong sign.
- lack_of_reserve: AEMO forecast or declared lack of reserve (LOR) and supply was simply \
tight, with no single outage or network event standing out.
- high_demand: demand well above its usual range (heat or cold) drove the price.
- low_renewables: wind and/or solar output well below normal, typically around the \
evening ramp, drove the price.
- market_intervention: AEMO directions, RERT activation, administered pricing or market \
suspension shaped the outcome.
- other: none of the above fits, or the evidence is too thin.

Rules:
- Ground every claim in the packet. Cite the notice IDs you rely on.
- Notices about other regions, or routine reclassifications, are context, not proof.
- If notices and data disagree, say so and lower your confidence.
- Write the explanation for a household reader: no jargon without a few words of meaning.
"""


# --------------------------------------------------------------------------------------
# Evidence packets
# --------------------------------------------------------------------------------------


def _con() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(paths().warehouse), read_only=True)


def _notices(con, region: str, start: pd.Timestamp, end: pd.Timestamp) -> list[dict]:
    cfg = load_config()["spikes"]
    lo = start - pd.Timedelta(hours=cfg["notice_lookback_hours"])
    hi = end + pd.Timedelta(hours=cfg["notice_lookahead_hours"])
    df = con.execute(
        """
        select notice_id, effective_at, notice_type_id, headline, body
        from stg_market_notices
        where effective_at between ? and ?
        order by effective_at
        """,
        [lo.to_pydatetime(), hi.to_pydatetime()],
    ).df()
    if df.empty:
        return []
    state = region.rstrip("1")
    others = {"NSW", "QLD", "VIC", "SA", "TAS"} - {state}

    def relevance(row) -> int:
        text = f"{row.headline} {row.body}".upper()
        mine = region in text or re.search(rf"\b{state}\b", text) is not None
        foreign = any(re.search(rf"\b{o}1?\b", text) for o in others)
        return 2 if mine else (0 if foreign else 1)

    # Auto-generated price-review notices and IT notices say nothing about cause.
    noise = df["notice_type_id"].isin(NOISE_TYPES)
    df = df[~noise]
    if df.empty:
        return []
    df["relevance"] = df.apply(relevance, axis=1)
    # Keep everything about this region or the whole market; drop pure other-region chatter
    # unless it is about an interconnector (those can matter to every region).
    keep = (df["relevance"] > 0) | df["headline"].str.contains(
        "interconnector", case=False, na=False
    )
    df = df[keep].sort_values(["relevance", "effective_at"], ascending=[False, True]).head(25)
    return [
        {
            "notice_id": int(r.notice_id),
            "issued_nem": r.effective_at.strftime("%Y-%m-%d %H:%M"),
            "type": r.notice_type_id,
            "headline": (r.headline or "").strip(),
            "body": re.sub(r"\s+", " ", (r.body or "")).strip()[:1500],
        }
        for r in df.sort_values("effective_at").itertuples()
    ]


def _unit_changes(con, region: str, start: pd.Timestamp, end: pd.Timestamp) -> list[dict]:
    """Units with the largest output change: an hour before the event vs during it."""
    month = start.strftime("%Y-%m")
    df = con.execute(
        """
        with m as (
            select duid, station_id, fuel_group from int_duid_month
            where month = ? and region_id = ? and dispatch_type in ('GENERATOR', 'BIDIRECTIONAL')
        ),
        s as (
            select duid, interval_end, output_mw from stg_unit_scada
            where month = ? and interval_end between ? and ?
        )
        select m.duid, m.station_id, m.fuel_group,
            avg(output_mw) filter (where interval_end <= ?) as before_mw,
            avg(output_mw) filter (where interval_end > ?) as during_mw
        from s join m using (duid)
        group by all
        """,
        [
            month,
            region,
            month,
            (start - pd.Timedelta(minutes=90)).to_pydatetime(),
            end.to_pydatetime(),
            (start - pd.Timedelta(minutes=15)).to_pydatetime(),
            start.to_pydatetime(),
        ],
    ).df()
    if df.empty:
        return []
    df.columns = df.columns.str.lower()  # source Parquet columns are upper case
    df["change_mw"] = df["during_mw"] - df["before_mw"]
    falls = df.nsmallest(6, "change_mw")
    falls = falls[falls["change_mw"] < -20]
    return [
        {
            "duid": r.duid,
            "station": r.station_id,
            "fuel": r.fuel_group,
            "before_mw": round(r.before_mw, 0),
            "during_mw": round(r.during_mw, 0),
            "change_mw": round(r.change_mw, 0),
        }
        for r in falls.itertuples()
    ]


def build_packet(
    con,
    region: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    peak_end: pd.Timestamp,
    event: dict | None = None,
) -> dict:
    peak = con.execute(
        """select region_id, price_per_mwh, demand_mw, net_import_mw from fct_region_interval
           where interval_end = ?""",
        [peak_end.to_pydatetime()],
    ).df()
    here = (
        con.execute(
            """
        with d as (
            select quantile_cont(demand_mw, 0.5) as p50, quantile_cont(demand_mw, 0.98) as p98
            from fct_region_interval where region_id = ?
              and interval_end between ? - interval 90 day and ?
        ),
        now_ as (
            select avg(demand_mw) demand, avg(wind_mw) wind, avg(solar_mw) solar,
                   avg(coal_mw) coal, avg(gas_mw) gas, avg(hydro_mw) hydro,
                   avg(battery_mw) battery, avg(net_import_mw) net_import
            from fct_region_interval where region_id = ? and interval_end between ? and ?
        ),
        yday as (
            select avg(wind_mw) wind, avg(solar_mw) solar, avg(coal_mw) coal, avg(gas_mw) gas,
                   avg(hydro_mw) hydro, avg(demand_mw) demand
            from fct_region_interval where region_id = ?
              and interval_end between ? - interval 1 day and ? - interval 1 day
        )
        select * from d, now_, yday
        """,
            [
                region,
                start.to_pydatetime(),
                start.to_pydatetime(),
                region,
                start.to_pydatetime(),
                end.to_pydatetime(),
                region,
                start.to_pydatetime(),
                end.to_pydatetime(),
            ],
        )
        .fetchdf()
        .iloc[0]
    )

    def r0(x):
        return None if pd.isna(x) else round(float(x), 0)

    # Columns from the three CTEs come back de-duplicated as name, name_1, ...
    vals = list(here.values)
    p50, p98, demand, wind, solar, coal, gas, hydro, battery, net_import = vals[:10]
    y_wind, y_solar, y_coal, y_gas, y_hydro, y_demand = vals[10:16]
    packet = {
        "event_id": (event or {}).get("event_id") or f"{region}_{start:%Y%m%d%H%M}",
        "region": region,
        "start_nem": start.strftime("%Y-%m-%d %H:%M"),
        "end_nem": end.strftime("%Y-%m-%d %H:%M"),
        "day_of_week": start.strftime("%A"),
        "peak_price_per_mwh": r0((event or {}).get("peak_price_per_mwh")),
        "market_price_cap": r0((event or {}).get("market_price_cap")),
        "spike_intervals": (event or {}).get("n_spike_intervals"),
        "prices_at_peak_all_regions": {r.region_id: r0(r.price_per_mwh) for r in peak.itertuples()},
        "demand_mw": {
            "event_avg": r0(demand),
            "same_time_yesterday": r0(y_demand),
            "median_last_90d": r0(p50),
            "p98_last_90d": r0(p98),
        },
        "net_import_mw_event_avg": r0(net_import),
        "generation_mw_event_avg_vs_yesterday": {
            "wind": [r0(wind), r0(y_wind)],
            "solar": [r0(solar), r0(y_solar)],
            "coal": [r0(coal), r0(y_coal)],
            "gas": [r0(gas), r0(y_gas)],
            "hydro": [r0(hydro), r0(y_hydro)],
            "battery": [r0(battery), None],
        },
        "largest_unit_output_falls": _unit_changes(con, region, start, end),
        "market_notices": _notices(con, region, start, end),
    }
    return packet


def detect_and_package() -> pd.DataFrame:
    cfg = load_config()
    nw = cfg["notices_window"]
    lo = pd.Timestamp(f"{nw['start']}-01")
    hi = pd.Timestamp(f"{nw['end']}-01") + pd.offsets.MonthBegin(1)
    con = _con()
    events = con.execute(
        """select * from fct_price_events where start_nem >= ? and start_nem < ?
           order by severity_mwh_dollars desc limit ?""",
        [lo.to_pydatetime(), hi.to_pydatetime(), cfg["spikes"]["top_n"]],
    ).df()
    packets = []
    for ev in events.to_dict("records"):
        packets.append(
            build_packet(
                con,
                ev["region_id"],
                pd.Timestamp(ev["start_nem"]),
                pd.Timestamp(ev["end_nem"]),
                pd.Timestamp(ev["peak_interval_end"]),
                ev,
            )
        )
    con.close()
    out = paths().outputs
    out.mkdir(exist_ok=True)
    with open(out / "spike_packets.jsonl", "w") as f:
        for p in packets:
            f.write(json.dumps(p) + "\n")
    events.insert(0, "rank", range(1, len(events) + 1))
    events["n_notices"] = [len(p["market_notices"]) for p in packets]
    events.to_csv(out / "spike_events.csv", index=False, float_format="%.2f")
    return events


# --------------------------------------------------------------------------------------
# Classification
# --------------------------------------------------------------------------------------


def _cache_key(model: str, packet: dict) -> str:
    blob = json.dumps(
        {"m": model, "v": PROMPT_VERSION, "s": SYSTEM_PROMPT, "p": packet}, sort_keys=True
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _cache_path(event_id: str):
    return paths().llm_cache / f"{event_id}.json"


def classify_with_claude(packet: dict) -> SpikeExplanation:
    import anthropic

    cfg = load_config()["llm"]
    client = anthropic.Anthropic()
    response = client.messages.parse(
        model=cfg["model"],
        max_tokens=cfg["max_tokens"],
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": json.dumps(packet, indent=1)}],
        output_config={"effort": cfg["effort"]},
        output_format=SpikeExplanation,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined event {packet['event_id']}")
    if response.parsed_output is None:
        raise RuntimeError(f"No parsed output for {packet['event_id']} ({response.stop_reason})")
    return response.parsed_output


def classify_with_rules(packet: dict) -> SpikeExplanation:
    """Transparent keyword + data baseline. Also the fallback when no API key is set."""
    notices = packet["market_notices"]
    " ".join(f"{n['type']} {n['headline']} {n['body']}" for n in notices).lower()
    region = packet["region"]
    scores = dict.fromkeys(CAUSES, 0.0)
    cited: list[int] = []

    def hit(cause: str, pattern: str, weight: float) -> None:
        for n in notices:
            if re.search(pattern, f"{n['headline']} {n['body']}".lower()):
                scores[cause] += weight
                cited.append(n["notice_id"])
                return

    hit(
        "generator_outage",
        r"(unit|generat\w*).{0,60}trip|tripped|unplanned outage|non-credible contingency event",
        2,
    )
    hit(
        "network_constraint",
        r"(transmission|line|interconnector|transformer).{0,80}(trip|outage|limit|constraint)|outage of the .{0,40}kv",
        2,
    )
    hit("lack_of_reserve", r"actual lor[123]|actual lack of reserve|lor[123] condition", 2)
    hit("lack_of_reserve", r"forecast lor[123]|lack of reserve", 1)
    hit(
        "market_intervention",
        r"direction|rert|reliability and emergency reserve trader|administered price|market suspension",
        1.5,
    )

    prices = packet["prices_at_peak_all_regions"]
    mine = prices.get(region) or 0
    neighbours = [v for k, v in prices.items() if k != region and v is not None]
    if neighbours and mine > 1000 and max(neighbours) < 0.3 * mine:
        scores["network_constraint"] += 1.5
    d = packet["demand_mw"]
    if d["event_avg"] and d["p98_last_90d"] and d["event_avg"] >= d["p98_last_90d"]:
        scores["high_demand"] += 1.5
    wind_now, wind_y = packet["generation_mw_event_avg_vs_yesterday"]["wind"]
    if wind_now is not None and wind_y and wind_y > 200 and wind_now < 0.5 * wind_y:
        scores["low_renewables"] += 1.5
    falls = packet["largest_unit_output_falls"]
    if falls and any(
        f["during_mw"] is not None and f["during_mw"] < 5 and f["before_mw"] > 100
        for f in falls
        if f["fuel"] not in ("solar", "battery")
    ):
        scores["generator_outage"] += 1.0

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    primary, top = ranked[0]
    if top == 0:
        primary = "other"
    secondary = [c for c, s in ranked[1:] if s > 0][:2]
    conf = "medium" if top >= 2 else "low"
    return SpikeExplanation(
        primary_cause=primary,  # type: ignore[arg-type]
        secondary_causes=secondary,  # type: ignore[arg-type]
        confidence=conf,  # type: ignore[arg-type]
        explanation=f"Rule-based baseline: strongest signal was {primary.replace('_', ' ')} "
        f"(score {top:.1f}).",
        cited_notice_ids=sorted(set(cited))[:5],
    )


def _has_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def classify_packet(packet: dict, offline: bool = False) -> tuple[SpikeExplanation, str]:
    model = load_config()["llm"]["model"]
    key = _cache_key(model, packet)
    cp = _cache_path(packet["event_id"])
    if cp.exists():
        cached = json.loads(cp.read_text())
        if cached.get("cache_key") == key:
            return SpikeExplanation(**cached["response"]), cached["model"]
    if not offline and _has_credentials():
        result = classify_with_claude(packet)
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(
            json.dumps(
                {
                    "event_id": packet["event_id"],
                    "cache_key": key,
                    "model": model,
                    "prompt_version": PROMPT_VERSION,
                    "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "response": result.model_dump(),
                },
                indent=2,
            )
        )
        return result, model
    return classify_with_rules(packet), "rules-v1"


def load_packets() -> list[dict]:
    f = paths().outputs / "spike_packets.jsonl"
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


def classify_all(limit: int | None = None, offline: bool = False) -> pd.DataFrame:
    packets = load_packets()[:limit] if limit else load_packets()
    rows = []
    for p in packets:
        exp, clf = classify_packet(p, offline=offline)
        rows.append(
            {
                "event_id": p["event_id"],
                "region": p["region"],
                "start_nem": p["start_nem"],
                "end_nem": p["end_nem"],
                "peak_price_per_mwh": p["peak_price_per_mwh"],
                "cause": exp.primary_cause,
                "secondary_causes": ";".join(exp.secondary_causes),
                "confidence": exp.confidence,
                "explanation": exp.explanation,
                "cited_notice_ids": ";".join(map(str, exp.cited_notice_ids)),
                "notices_source": NOTICES_URL,
                "classifier": clf,
            }
        )
        # Rules baseline is always recorded alongside, so the eval can compare the two.
        base = classify_with_rules(p)
        rows[-1]["rules_cause"] = base.primary_cause
    df = pd.DataFrame(rows)
    df.to_csv(paths().outputs / "spike_explanations.csv", index=False)
    return df


# --------------------------------------------------------------------------------------
# Evaluation and ad-hoc investigation
# --------------------------------------------------------------------------------------


def evaluate() -> str:
    labels_f = paths().eval_dir / "spike_labels.csv"
    preds_f = paths().outputs / "spike_explanations.csv"
    if not labels_f.exists() or not preds_f.exists():
        return (
            "Missing labels or predictions. Run `bench spikes detect` and `bench spikes classify`."
        )
    labels = pd.read_csv(labels_f)
    preds = pd.read_csv(preds_f)
    df = preds.merge(labels, on="event_id", how="inner")
    lines = []
    for status in ("reviewed", "draft"):
        sub = df[df["label_status"] == status]
        if sub.empty:
            continue
        lines.append(f"Labels with status '{status}': {len(sub)} events")
        for col, name in (("cause", "pipeline"), ("rules_cause", "rules-v1 baseline")):
            acc = (sub[col] == sub["label"]).mean()
            clfs = ", ".join(sorted(sub["classifier"].unique())) if col == "cause" else "rules-v1"
            lines.append(f"  {name:20} accuracy {acc:6.1%}  (classifier: {clfs})")
        llm = sub[sub["classifier"] != "rules-v1"]
        if not llm.empty:
            lines.append(
                f"  Claude-only subset    accuracy {(llm['cause'] == llm['label']).mean():6.1%} "
                f"on {len(llm)} events"
            )
    if not lines:
        return "No labelled events overlap the predictions."
    summary = "\n".join(lines)
    (paths().outputs / "spike_eval.txt").write_text(summary + "\n")
    return summary


def investigate(region: str, when: str, offline: bool = False) -> str:
    region = region.upper() if region.upper().endswith("1") else region.upper() + "1"
    t = pd.Timestamp(when)
    con = _con()
    ev = con.execute(
        """select * from fct_price_events where region_id = ?
           and ? between start_nem - interval 30 minute and end_nem + interval 30 minute
           order by severity_mwh_dollars desc limit 1""",
        [region, t.to_pydatetime()],
    ).df()
    if ev.empty:
        start, end, peak, event = (
            t - pd.Timedelta(minutes=30),
            t + pd.Timedelta(minutes=30),
            t,
            None,
        )
    else:
        e = ev.iloc[0].to_dict()
        start, end, peak, event = (
            pd.Timestamp(e["start_nem"]),
            pd.Timestamp(e["end_nem"]),
            pd.Timestamp(e["peak_interval_end"]),
            e,
        )
    packet = build_packet(con, region, start, end, peak, event)
    con.close()
    exp, clf = classify_packet(packet, offline=offline)
    notices = packet["market_notices"]
    lines = [
        f"# {region} {packet['start_nem']} to {packet['end_nem']} (NEM time)",
        f"Peak price: ${packet['peak_price_per_mwh'] or 'n/a'}/MWh. "
        f"Prices at peak: {packet['prices_at_peak_all_regions']}",
        f"Cause: **{exp.primary_cause}** ({exp.confidence} confidence, {clf})"
        + (f"; also {', '.join(exp.secondary_causes)}" if exp.secondary_causes else ""),
        "",
        exp.explanation,
        "",
        f"Demand: {packet['demand_mw']}",
        f"Unit output falls: {packet['largest_unit_output_falls'] or 'none over 20 MW'}",
        f"Market notices in window: {len(notices)}"
        + ("" if notices else " (AEMO's archive has no notices after 2024-07)"),
    ]
    lines += [
        f"- #{n['notice_id']} {n['issued_nem']} {n['type']}: {n['headline']}" for n in notices[:12]
    ]
    return "\n".join(lines)

from cleanhours.spikes import CAUSES, SpikeExplanation, _cache_key, classify_with_rules


def _packet(**over):
    p = {
        "event_id": "SA1_202406301800",
        "region": "SA1",
        "prices_at_peak_all_regions": {
            "SA1": 15000,
            "VIC1": 80,
            "NSW1": 90,
            "QLD1": 70,
            "TAS1": 60,
        },
        "demand_mw": {
            "event_avg": 1500,
            "same_time_yesterday": 1400,
            "median_last_90d": 1300,
            "p98_last_90d": 1900,
        },
        "generation_mw_event_avg_vs_yesterday": {"wind": [100, 900], "solar": [0, 0]},
        "largest_unit_output_falls": [],
        "market_notices": [],
    }
    p.update(over)
    return p


def test_rules_flag_wind_collapse_and_islanded_price():
    exp = classify_with_rules(_packet())
    assert exp.primary_cause in ("low_renewables", "network_constraint")
    assert set(exp.secondary_causes) <= set(CAUSES)


def test_rules_read_notices():
    notice = {
        "notice_id": 42,
        "type": "POWER SYSTEM EVENTS",
        "headline": "Non-credible contingency event - SA region",
        "body": "Torrens Island unit B3 tripped at 1755 hrs.",
    }
    exp = classify_with_rules(
        _packet(
            market_notices=[notice],
            generation_mw_event_avg_vs_yesterday={"wind": [800, 900]},
            prices_at_peak_all_regions={"SA1": 15000, "VIC1": 14000},
        )
    )
    assert exp.primary_cause == "generator_outage"
    assert 42 in exp.cited_notice_ids


def test_cache_key_changes_with_packet_and_model():
    a = _cache_key("claude-haiku-5-5", _packet())
    assert a == _cache_key("claude-haiku-5-5", _packet())
    assert a != _cache_key("claude-haiku-5-5", _packet(region="VIC1"))
    assert a != _cache_key("other-model", _packet())


def test_schema_accepts_only_known_causes():
    SpikeExplanation(
        primary_cause="other",
        secondary_causes=[],
        confidence="low",
        explanation="x",
        cited_notice_ids=[],
    )
    try:
        SpikeExplanation(
            primary_cause="aliens",
            secondary_causes=[],
            confidence="low",
            explanation="x",
            cited_notice_ids=[],
        )
    except Exception:
        return
    raise AssertionError("invalid cause accepted")

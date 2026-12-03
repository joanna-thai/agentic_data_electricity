from cleanhours.config import month_range, window_months


def test_month_range_crosses_year():
    assert month_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_window_is_four_financial_years():
    m = window_months()
    assert m[0] == "2022-07" and m[-1] == "2026-06" and len(m) == 48

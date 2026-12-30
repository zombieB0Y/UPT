"""Unit tests for locale-independent Windows tracert -d parsing."""

from backend.traceroute import parse_tracert_line


def test_parse_english_hop_with_lt1():
    line = "  1    <1 ms    <1 ms    <1 ms  192.168.1.1"
    hop = parse_tracert_line(line)
    assert hop is not None
    assert hop["hop"] == 1
    assert hop["ip"] == "192.168.1.1"
    assert hop["rtts_ms"] == [0.5, 0.5, 0.5]
    assert hop["rtts_display"] == ["<1 ms", "<1 ms", "<1 ms"]
    assert hop["timed_out"] is False


def test_parse_french_and_german_output():
    fr = "  3    14 ms    15 ms    16 ms  10.20.30.40"
    de = "  4    22 ms     *       24 ms  172.16.0.1"
    hop_fr = parse_tracert_line(fr)
    hop_de = parse_tracert_line(de)
    assert hop_fr["ip"] == "10.20.30.40"
    assert hop_fr["avg_ms"] == 15.0
    assert hop_de["ip"] == "172.16.0.1"
    assert hop_de["rtts_ms"] == [22.0, None, 24.0]
    assert hop_de["avg_ms"] == 23.0


def test_parse_cyrillic_and_cjk_units():
    ru = "  2    <1 мс     8 мс    10 мс  100.64.0.1"
    hop_ru = parse_tracert_line(ru)
    assert hop_ru is not None
    assert hop_ru["hop"] == 2
    assert hop_ru["ip"] == "100.64.0.1"
    assert hop_ru["rtts_ms"] == [0.5, 8.0, 10.0]


def test_parse_full_timeout_in_any_locale():
    en = "  5     *        *        *     Request timed out."
    fr = "  6     *        *        *     Délai d’attente de la demande dépassé."
    de = "  7     *        *        *     Zeitüberschreitung der Anforderung."
    for line, expected_hop in ((en, 5), (fr, 6), (de, 7)):
        hop = parse_tracert_line(line)
        assert hop is not None
        assert hop["hop"] == expected_hop
        assert hop["ip"] == "*"
        assert hop["timed_out"] is True
        assert hop["avg_ms"] is None


def test_skips_headers_and_footers():
    assert parse_tracert_line("Tracing route to 1.1.1.1 over a maximum of 20 hops:") is None
    assert parse_tracert_line("Trace complete.") is None
    assert parse_tracert_line("") is None

from synth.catalog import LINE_FREQ_HZ, VIBRATION_CRITICAL_MM_S, VIBRATION_WARNING_MM_S


def test_thresholds_match_prd_9_2():
    assert VIBRATION_WARNING_MM_S == 4.5
    assert VIBRATION_CRITICAL_MM_S == 7.1
    assert VIBRATION_CRITICAL_MM_S > VIBRATION_WARNING_MM_S


def test_line_freq_is_israel_grid():
    assert LINE_FREQ_HZ == 50.0

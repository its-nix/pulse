import pandas as pd

from synth.export import export_dataset, generate_dataset


def test_generate_dataset_has_one_row_per_instance_per_timestamp():
    df = generate_dataset(n_instances=3, sample_times_days=[0.0, 5.0, 10.0])
    assert len(df) == 9
    assert set(df["instance_id"].unique()) == {
        "compressor-00000",
        "compressor-00001",
        "compressor-00002",
    }


def test_generate_dataset_has_expected_columns():
    df = generate_dataset(n_instances=1, sample_times_days=[0.0])
    expected = {
        "instance_id",
        "t_days",
        "vibration_rms_mm_s",
        "fault_type",
        "severity",
        "threshold_state",
        "rul_days",
        "reaches_critical",
    }
    assert expected.issubset(df.columns)


def test_generate_dataset_is_deterministic_given_base_seed():
    df1 = generate_dataset(n_instances=2, sample_times_days=[0.0, 3.0], base_seed=42)
    df2 = generate_dataset(n_instances=2, sample_times_days=[0.0, 3.0], base_seed=42)
    pd.testing.assert_frame_equal(df1, df2)


# t=60.0 is past every instance's critical crossing: onset_day is sampled from
# [0, 20) and duration_days from [7, 30), so the crossing can never fall later
# than day 50. That guarantees null `rul_days` rows, so the round-trip below
# genuinely exercises nullable-column serialization.
_ROUND_TRIP_TIMES = [0.0, 5.0, 60.0]


def test_round_trip_fixture_actually_contains_null_rul_rows():
    """Guards the fixture itself — a round-trip over an all-non-null column
    would silently stop testing null handling.
    """
    df = generate_dataset(n_instances=2, sample_times_days=_ROUND_TRIP_TIMES)
    assert df["rul_days"].isna().any()
    assert df["rul_days"].notna().any()


def test_export_dataset_writes_readable_parquet(tmp_path):
    df = generate_dataset(n_instances=2, sample_times_days=_ROUND_TRIP_TIMES)
    out = tmp_path / "dataset.parquet"
    export_dataset(df, str(out))
    assert out.exists()
    read_back = pd.read_parquet(out)
    pd.testing.assert_frame_equal(read_back, df)
    assert read_back["rul_days"].isna().equals(df["rul_days"].isna())


def test_generate_dataset_is_fast_enough_for_bulk_generation():
    """RUL is closed-form, not a per-row search over the noisy signal.

    The old per-row linear search over `vibration_rms_at` (a fresh blake2b
    hash + numpy Generator per 0.1-day step) cost ~1.1ms/row, i.e. ~3.3s for
    these 3000 rows and ~19 minutes for 1M. The closed form measures ~0.017
    ms/row locally; the budget below is deliberately loose so this stays a
    regression trip-wire on a shared CI runner rather than a flaky benchmark.
    """
    import time

    start = time.perf_counter()
    df = generate_dataset(n_instances=100, sample_times_days=[float(d) for d in range(30)])
    elapsed = time.perf_counter() - start
    assert len(df) == 3000
    assert elapsed < 2.0, f"3000 rows took {elapsed:.2f}s"

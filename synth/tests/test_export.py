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
    }
    assert expected.issubset(df.columns)


def test_generate_dataset_is_deterministic_given_base_seed():
    df1 = generate_dataset(n_instances=2, sample_times_days=[0.0, 3.0], base_seed=42)
    df2 = generate_dataset(n_instances=2, sample_times_days=[0.0, 3.0], base_seed=42)
    pd.testing.assert_frame_equal(df1, df2)


def test_export_dataset_writes_readable_parquet(tmp_path):
    df = generate_dataset(n_instances=2, sample_times_days=[0.0, 5.0])
    out = tmp_path / "dataset.parquet"
    export_dataset(df, str(out))
    assert out.exists()
    read_back = pd.read_parquet(out)
    pd.testing.assert_frame_equal(read_back, df)

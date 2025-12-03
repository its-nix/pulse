import os


def test_init_db_script_exists(project_root):
    """Verify that scripts/init_db.sql exists and is not empty."""
    script_path = os.path.join(project_root, "scripts", "init_db.sql")
    assert os.path.exists(script_path), "init_db.sql should exist"
    
    with open(script_path, "r") as f:
        content = f.read()
        assert len(content) > 0, "init_db.sql should not be empty"
        assert "CREATE TABLE" in content, "init_db.sql should contain CREATE TABLE statements"
        assert "sensors" in content, "init_db.sql should create 'sensors' table"

def test_seed_sensors_script_exists(project_root):
    """Verify that scripts/seed_sensors.sql exists and contains required sensors."""
    script_path = os.path.join(project_root, "scripts", "seed_sensors.sql")
    assert os.path.exists(script_path), "seed_sensors.sql should exist"
    
    with open(script_path, "r") as f:
        content = f.read()
        assert "LEAK_SENSOR_01" in content, "Should seed LEAK_SENSOR_01"
        assert "HVAC_SENSOR_01" in content, "Should seed HVAC_SENSOR_01"
        assert "ELEC_SENSOR_01" in content, "Should seed ELEC_SENSOR_01"

def test_init_timescale_script_exists(project_root):
    """Verify that scripts/init_timescale.sql exists."""
    script_path = os.path.join(project_root, "scripts", "init_timescale.sql")
    assert os.path.exists(script_path), "init_timescale.sql should exist"
    
    with open(script_path, "r") as f:
        content = f.read()
        assert "create_hypertable" in content, "Should use create_hypertable"

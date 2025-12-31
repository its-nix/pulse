from unittest.mock import MagicMock

from services.anomaly.detector import EWMADetector
from services.anomaly.models import DetectorState


def test_detector_initialization():
    detector = EWMADetector()
    assert detector.alpha == 0.3
    assert detector.drift_threshold == 1.0
    assert detector.consecutive_required == 3
    assert len(detector.states) == 0

def test_detector_normal_behavior():
    detector = EWMADetector()
    sensor_id = "test_sensor"
    
    # First reading initializes baseline
    confidence = detector.process_reading(sensor_id, 10.0)
    assert confidence is None
    assert detector.states[sensor_id].baseline == 10.0
    assert detector.states[sensor_id].ewma == 10.0
    
    # Subsequent normal readings
    confidence = detector.process_reading(sensor_id, 10.1)
    assert confidence is None
    
    confidence = detector.process_reading(sensor_id, 9.9)
    assert confidence is None

def test_detector_drift_detection():
    detector = EWMADetector(alpha=0.3, drift_threshold=1.0, consecutive_required=3)
    sensor_id = "leak_sensor"
    
    # Initialize
    detector.process_reading(sensor_id, 1.0) # Baseline = 1.0
    
    # Drift starts
    # Target EWMA > 2.0 (baseline + threshold)
    # If we feed 5.0 repeatedly:
    # 1: ewma = 0.3*5 + 0.7*1 = 1.5 + 0.7 = 2.2. Drift = 1.2 > 1.0. Count = 1.
    confidence = detector.process_reading(sensor_id, 5.0)
    assert confidence is None
    assert detector.states[sensor_id].consecutive_drift_count == 1
    
    # 2: ewma = 0.3*5 + 0.7*2.2 = 1.5 + 1.54 = 3.04. Drift = 2.04 > 1.0. Count = 2.
    confidence = detector.process_reading(sensor_id, 5.0)
    assert confidence is None
    assert detector.states[sensor_id].consecutive_drift_count == 2
    
    # 3: ewma = 0.3*5 + 0.7*3.04 = 1.5 + 2.128 = 3.628. Drift = 2.628 > 1.0. Count = 3.
    confidence = detector.process_reading(sensor_id, 5.0)
    assert confidence is not None
    assert confidence > 0.5
    assert detector.states[sensor_id].consecutive_drift_count == 3

def test_detector_reset_after_normal():
    detector = EWMADetector()
    sensor_id = "test_sensor"
    
    detector.process_reading(sensor_id, 1.0)
    
    # 2 bad readings
    detector.process_reading(sensor_id, 5.0)
    detector.process_reading(sensor_id, 5.0)
    assert detector.states[sensor_id].consecutive_drift_count == 2
    
    # 1 normal reading - EWMA is still high (slow recovery)
    detector.process_reading(sensor_id, 1.0)
    # ewma was ~3.04, now ~2.428. Drift ~1.428 > 1.0. Count increments to 3.
    assert detector.states[sensor_id].consecutive_drift_count == 3
    
    # 2nd normal reading - EWMA drops enough
    detector.process_reading(sensor_id, 1.0)


def test_detector_persistence():
    detector = EWMADetector()
    sensor_id = "persist_sensor"
    mock_session = MagicMock()
    
    # 1. Test save on initialization
    # Mock query to return None (no existing state)
    mock_session.query.return_value.filter.return_value.first.return_value = None
    
    detector.process_reading(sensor_id, 10.0, db_session=mock_session)
    
    # Should have called merge to save state
    assert mock_session.merge.called
    saved_state = mock_session.merge.call_args[0][0]
    assert isinstance(saved_state, DetectorState)
    assert saved_state.sensor_id == sensor_id
    assert saved_state.baseline == 10.0
    
    # 2. Test load on new detector instance
    detector2 = EWMADetector()
    
    # Mock query to return the saved state
    mock_session.query.return_value.filter.return_value.first.return_value = saved_state
    
    # Process reading with new detector
    # It should load state first, then update
    detector2.process_reading(sensor_id, 12.0, db_session=mock_session)
    
    assert sensor_id in detector2.states
    assert detector2.states[sensor_id].baseline == 10.0 # Loaded from DB
    # EWMA should be updated from 10.0 with 12.0
    # ewma = 0.3*12 + 0.7*10 = 3.6 + 7.0 = 10.6
    assert abs(detector2.states[sensor_id].ewma - 10.6) < 0.001

    # ewma ~1.999. Drift ~0.999 < 1.0. Count resets.
    assert detector.states[sensor_id].consecutive_drift_count == 0

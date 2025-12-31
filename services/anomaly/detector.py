from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional

from sqlalchemy.orm import Session

from services.anomaly.models import DetectorState


@dataclass
class SensorState:
    ewma: float = 0.0
    baseline: float = 0.0
    consecutive_drift_count: int = 0
    initialized: bool = False


class EWMADetector:
    def __init__(
        self, alpha: float = 0.3, drift_threshold: float = 1.0, consecutive_required: int = 3
    ):
        self.alpha = alpha
        self.drift_threshold = drift_threshold
        self.consecutive_required = consecutive_required
        self.states: Dict[str, SensorState] = {}

    def _load_state(self, sensor_id: str, db_session: Session) -> Optional[SensorState]:
        record = (
            db_session.query(DetectorState)
            .filter(DetectorState.sensor_id == sensor_id)
            .first()
        )
        if record:
            return SensorState(
                ewma=record.ewma,
                baseline=record.baseline,
                consecutive_drift_count=record.consecutive_drift_count,
                initialized=record.initialized
            )
        return None

    def _save_state(self, sensor_id: str, state: SensorState, db_session: Session):
        record = DetectorState(
            sensor_id=sensor_id,
            ewma=state.ewma,
            baseline=state.baseline,
            consecutive_drift_count=state.consecutive_drift_count,
            initialized=state.initialized,
            last_updated=datetime.utcnow()
        )
        db_session.merge(record)

    def process_reading(
        self, sensor_id: str, value: float, db_session: Optional[Session] = None
    ) -> Optional[float]:
        """
        Process a new reading for a sensor.
        Returns confidence score if anomaly detected, None otherwise.
        """
        # Try to load from DB if not in memory and session is available
        if sensor_id not in self.states and db_session:
            loaded_state = self._load_state(sensor_id, db_session)
            if loaded_state:
                self.states[sensor_id] = loaded_state

        if sensor_id not in self.states:
            self.states[sensor_id] = SensorState(
                ewma=value,
                baseline=value,
                initialized=True
            )
            # Save initial state
            if db_session:
                self._save_state(sensor_id, self.states[sensor_id], db_session)
            return None

        state = self.states[sensor_id]
        
        # Update EWMA
        state.ewma = (self.alpha * value) + ((1 - self.alpha) * state.ewma)
        
        # Check drift
        drift = state.ewma - state.baseline
        
        if drift > self.drift_threshold:
            state.consecutive_drift_count += 1
        else:
            state.consecutive_drift_count = 0
            
        # Save updated state
        if db_session:
            self._save_state(sensor_id, state, db_session)

        # Check if anomaly condition met
        if state.consecutive_drift_count >= self.consecutive_required:
            # Calculate confidence
            # confidence = min(1.0, 0.5 + (ewma - baseline) / 2.0)
            confidence = min(1.0, 0.5 + drift / 2.0)
            return confidence
            
        return None

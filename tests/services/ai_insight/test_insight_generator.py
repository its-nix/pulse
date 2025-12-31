import os
from datetime import datetime

import pytest

from common.events import AlertCreatedEvent
from services.ai_insight.generator import TemplateInsightGenerator


@pytest.fixture
def template_dir():
    return os.path.join(os.path.dirname(__file__), "../../../services/ai_insight/templates")

@pytest.fixture
def generator(template_dir):
    return TemplateInsightGenerator(template_dir)

def test_generate_insight(generator):
    alert = AlertCreatedEvent(
        alertId="123",
        sensorId="LEAK_SENSOR_01",
        system="plumbing",
        floor=1,
        location="Basement",
        severity="HIGH",
        priorityScore=0.9,
        message="Leak detected",
        recommendedAction="Check valve",
        status="NEW",
        detectionMethod="EWMA",
        timestamp=datetime.now(),
        lastUpdatedAt=datetime.now()
    )
    
    # Use dict format as expected by the generator (matches data extracted from ORM in service)
    readings = [
        {
            "timestamp": datetime.now(),
            "value": 3.5,
            "metadata": {"unit": "L/m"}
        }
    ]
    
    anomalies = [
        {"timestamp": datetime.now(), "confidence": 0.9}
    ]
    
    insight = generator.generate(alert, readings, anomalies)
    
    assert "Water flow at Basement (LEAK_SENSOR_01, plumbing)" in insight.summary
    assert "3.50 L/m" in insight.summary
    assert "1 anomalies" in insight.summary
    assert insight.likely_cause == "Possible slow water leak or valve left partially open."
    assert insight.recommended_action == "Check valve"
    assert "Confidence 0.90" in insight.confidence_explanation

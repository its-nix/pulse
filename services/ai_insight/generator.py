from abc import ABC, abstractmethod
from typing import Any, Dict, List

from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import BaseModel

from common.events import AlertCreatedEvent


class GeneratedInsight(BaseModel):
    summary: str
    likely_cause: str
    recommended_action: str
    severity_rationale: str
    confidence_explanation: str


class InsightGenerator(ABC):
    @abstractmethod
    def generate(
        self,
        alert: AlertCreatedEvent,
        readings: List[Dict[str, Any]],
        anomalies: List[Dict[str, Any]],
    ) -> GeneratedInsight:
        """Generate an insight based on the alert and context."""
        pass


class TemplateInsightGenerator(InsightGenerator):
    def __init__(self, template_dir: str):
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(),
        )
        self.summary_template = self.env.get_template("leak_insight.j2")

    def generate(
        self,
        alert: AlertCreatedEvent,
        readings: List[Dict[str, Any]],
        anomalies: List[Dict[str, Any]],
    ) -> GeneratedInsight:
        # Prepare context for the template
        current_value = readings[0]["value"] if readings else 0.0
        # Assuming unit is available in metadata or we default it. 
        # In M1, synthetic generator sends unit in metadata? 
        # Let's check RawReading metadata or just default to "L/m" for leak sensor.
        unit = "L/m" # Default for M1 leak sensor
        if readings and readings[0].get("metadata") and "unit" in readings[0]["metadata"]:
            unit = readings[0]["metadata"]["unit"]

        anomaly_count = len(anomalies)
        
        # Render summary
        summary = self.summary_template.render(
            alert=alert,
            current_value=f"{current_value:.2f}",
            unit=unit,
            anomaly_count=anomaly_count
        )

        # For M1, these are template-based/hardcoded for the Leak scenario
        likely_cause = "Possible slow water leak or valve left partially open."
        
        recommended_action = alert.recommendedAction
        
        severity_rationale = (
            "High severity due to potential water damage and water waste "
            "if the leak is not handled promptly."
        )
        
        # Get confidence from the latest anomaly or the alert priority score
        confidence = alert.priorityScore
        confidence_explanation = (
            f"Confidence {confidence:.2f} based on EWMA drift above threshold "
            "for 3 consecutive readings."
        )

        return GeneratedInsight(
            summary=summary,
            likely_cause=likely_cause,
            recommended_action=recommended_action,
            severity_rationale=severity_rationale,
            confidence_explanation=confidence_explanation,
        )

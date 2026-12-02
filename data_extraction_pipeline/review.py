"""Human review routing strategy.

Provides:
  * ``ReviewDecision`` - the outcome of routing a single field or document.
  * ``ReviewRouter`` - analyzes field-level confidence, routes low-confidence
    extractions to human review, and analyzes accuracy by document type and
    field to verify consistent performance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from collections import defaultdict


@dataclass
class ReviewDecision:
    """Routing decision for a single extraction."""

    document_id: str
    field_name: Optional[str]
    confidence: float
    threshold: float
    routed_to_review: bool
    reason: str


class ReviewRouter:
    """Routes low-confidence extractions to human review and analyzes accuracy.

    Parameters
    ----------
    threshold:
        Field-level confidence below which an extraction is routed to human
        review (default 0.7).
    """

    def __init__(self, threshold: float = 0.7) -> None:
        self.threshold = threshold
        # Records of all routing decisions for analysis.
        self.decisions: List[ReviewDecision] = []
        # Accuracy tracking: (document_type, field) -> list of (confidence, correct)
        self.accuracy_records: Dict[str, List[tuple]] = defaultdict(list)

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------
    def route(self, document_id: str, extraction) -> List[ReviewDecision]:
        """Evaluate an extraction and return review decisions for each field.

        Fields with confidence below the threshold are routed to human review.
        Returns the list of decisions (one per scored field).
        """
        decisions: List[ReviewDecision] = []
        scores = extraction.confidence_scores or {}

        for field_name, confidence in scores.items():
            routed = confidence < self.threshold
            if routed:
                reason = (
                    f"Field '{field_name}' confidence {confidence:.2f} "
                    f"below threshold {self.threshold}"
                )
            else:
                reason = "Within confidence threshold"
            decision = ReviewDecision(
                document_id=document_id,
                field_name=field_name,
                confidence=confidence,
                threshold=self.threshold,
                routed_to_review=routed,
                reason=reason,
            )
            decisions.append(decision)
            self.decisions.append(decision)

        return decisions

    def should_route_document(self, extraction) -> bool:
        """Return True if the document should be routed to human review.

        A document is routed if any field falls below the confidence threshold,
        or if the document has no confidence scores at all.
        """
        scores = extraction.confidence_scores or {}
        if not scores:
            return True
        return any(conf < self.threshold for conf in scores.values())

    # ------------------------------------------------------------------
    # Accuracy analysis
    # ------------------------------------------------------------------
    def record_accuracy(
        self, document_type: str, field: str, confidence: float, correct: bool
    ) -> None:
        """Record an accuracy observation for later analysis."""
        self.accuracy_records[f"{document_type}::{field}"].append(
            (confidence, correct)
        )

    def accuracy_by_document_type_and_field(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        """Aggregate accuracy statistics by document type and field.

        Returns a nested dict:
          { document_type: { field: { accuracy, mean_confidence, count } } }
        """
        aggregated: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
        for key, records in self.accuracy_records.items():
            doc_type, field = key.split("::", 1)
            total = len(records)
            correct = sum(1 for _, c in records if c)
            mean_conf = sum(c for c, _ in records) / total if total else 0.0
            aggregated[doc_type][field] = {
                "accuracy": correct / total if total else 0.0,
                "mean_confidence": round(mean_conf, 3),
                "count": total,
            }
        return dict(aggregated)

    def review_rate(self) -> float:
        """Fraction of routed decisions that were sent to human review."""
        if not self.decisions:
            return 0.0
        routed = sum(1 for d in self.decisions if d.routed_to_review)
        return routed / len(self.decisions)

    def low_confidence_fields(self) -> List[ReviewDecision]:
        """List all decisions routed to review, sorted by confidence ascending."""
        routed = [d for d in self.decisions if d.routed_to_review]
        return sorted(routed, key=lambda d: d.confidence)

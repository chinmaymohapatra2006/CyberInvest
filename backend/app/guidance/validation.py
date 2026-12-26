"""Recommendation validation enforcing neutrality, provenance, and required explanations."""

from __future__ import annotations

from app.guidance.contracts import GuidanceRecommendationItem, check_neutral_wording


class RecommendationValidator:
    """Validates generated recommendations prior to storage or chat presentation."""

    @staticmethod
    def validate_all(items: list[GuidanceRecommendationItem]) -> list[GuidanceRecommendationItem]:
        validated: list[GuidanceRecommendationItem] = []
        for item in items:
            check_neutral_wording(
                item.title,
                item.description,
                item.triggering_observation,
                item.reason,
                item.limitations,
                item.priority_reason,
                *item.suggested_steps,
            )
            if not item.triggering_observation.strip():
                raise ValueError(
                    f"Recommendation {item.recommendation_key} lacks triggering_observation."
                )
            if not item.limitations.strip():
                raise ValueError(f"Recommendation {item.recommendation_key} lacks limitations.")
            if not item.suggested_steps:
                raise ValueError(f"Recommendation {item.recommendation_key} lacks steps.")

            for ref in item.source_references:
                if not ref.provenance_verified:
                    raise ValueError(
                        f"Recommendation {item.recommendation_key} holds unverified provenance: "
                        f"{ref.unsupported_reason}"
                    )
            validated.append(item)
        return validated

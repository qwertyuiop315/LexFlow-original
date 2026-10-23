"""Labor-skill methods."""

from .employment_relationship_v1 import (
    EmploymentRelationshipContext,
    EmploymentRelationshipResult,
    EmploymentRelationshipSkillV1,
)
from .termination_analysis_v1 import (
    LaborTerminationContext,
    LaborTerminationResult,
    LaborTerminationSkillV1,
)

__all__ = [
    "EmploymentRelationshipContext",
    "EmploymentRelationshipResult",
    "EmploymentRelationshipSkillV1",
    "LaborTerminationContext",
    "LaborTerminationResult",
    "LaborTerminationSkillV1",
]

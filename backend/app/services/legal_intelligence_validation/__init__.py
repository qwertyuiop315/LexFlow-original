"""Independent validation layer for LexFlow legal Skills.

This package does not replace the production workflow or the existing
Contract Reasoning benchmark. It measures Skill contracts, traceability and a
documented workflow-efficiency simulation against synthetic, de-identified
matters.
"""

from .dataset import LEGAL_INTELLIGENCE_VALIDATION_CASES
from .evaluator import LegalIntelligenceValidationRunner
from .report import render_markdown
from .schemas import LegalIntelligenceValidationReport, ValidationCase

__all__ = [
    "LEGAL_INTELLIGENCE_VALIDATION_CASES",
    "LegalIntelligenceValidationReport",
    "LegalIntelligenceValidationRunner",
    "ValidationCase",
    "render_markdown",
]

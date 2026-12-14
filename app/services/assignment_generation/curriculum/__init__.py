"""Curriculum data by grade: what a chapter may use and how hard each level is.

Everything that depends on the grade lives here as data, so a new grade is a new module
in this package (its knowledge stages and its profile), not a change to the generation
pipeline:

* ``profile``: the grade band, the exam an item at the top level imitates, and how much
  construction the figures of that grade carry at each level;
* ``scope``: the chapter being tested and what was taught before it, told to the model
  and checked on every figure;
* ``grade06`` ... ``grade12``: the stages of each grade, in teaching order.
"""

from app.services.assignment_generation.curriculum.profile import (
    GradeProfile,
    grade_profile,
)
from app.services.assignment_generation.curriculum.scope import (
    KnowledgeScope,
    knowledge_scope,
    scope_feedback,
    scope_rule,
    scope_violations,
)

__all__ = [
    "GradeProfile",
    "KnowledgeScope",
    "grade_profile",
    "knowledge_scope",
    "scope_feedback",
    "scope_rule",
    "scope_violations",
]

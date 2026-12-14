"""Per-domain builders of VisualSpec elements, and the registry that picks one."""

from app.services.stem_visual.spec_builders.registry import BUILDERS, build_elements

__all__ = ["BUILDERS", "build_elements"]

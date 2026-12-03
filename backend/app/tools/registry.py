"""The only tools the engine may run. Anything else fails validation with UNKNOWN_TOOL."""

from types import ModuleType

from . import draft_summary, publish_notice, read_inventory, verify_checks

_MODULES: tuple[ModuleType, ...] = (read_inventory, draft_summary, verify_checks, publish_notice)
REGISTRY = {module.SPEC.name: module for module in _MODULES}

"""Strict YAML SafeLoader rejecting duplicate mapping keys at any nesting depth."""
from __future__ import annotations

from typing import Any
import yaml


class DuplicateKeyError(ValueError):
    """Raised when a YAML mapping contains a duplicate key."""


class StrictSafeLoader(yaml.SafeLoader):
    """yaml.SafeLoader subclass that refuses duplicate keys instead of silently overwriting."""


def _construct_strict_mapping(loader: StrictSafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            line = key_node.start_mark.line + 1
            raise DuplicateKeyError(f"STRICT-YAML-001: duplicate YAML key {key!r} at line {line}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


StrictSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_strict_mapping,
)


def load_strict_yaml(text: str) -> Any:
    """Parse YAML safely while rejecting any duplicate mapping keys."""
    return yaml.load(text, Loader=StrictSafeLoader)

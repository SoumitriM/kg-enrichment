"""Load the field spec (config/field_spec.yaml) and resolve type groups."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_SPEC = Path(__file__).resolve().parents[2] / "config" / "field_spec.yaml"


@dataclass
class FieldSpec:
    kg_property: str
    label: str
    ris: list[str] = field(default_factory=list)
    check: str | None = None
    required_for: set[str] = field(default_factory=set)
    optional_for: set[str] = field(default_factory=set)

    def level_for(self, ris_type: str) -> str | None:
        """'required', 'optional', or None if the field does not apply to this type."""
        if ris_type in self.required_for:
            return "required"
        if ris_type in self.optional_for:
            return "optional"
        return None


@dataclass
class Spec:
    fields: list[FieldSpec]
    author_fields: list[FieldSpec]
    not_checked: dict[str, str]
    known_types: set[str]


def _expand(names: list[str], groups: dict[str, list[str]], seen: frozenset = frozenset()) -> set[str]:
    out: set[str] = set()
    for name in names:
        if name in groups:
            if name in seen:
                raise ValueError(f"type group cycle at {name!r}")
            out |= _expand(groups[name], groups, seen | {name})
        else:
            out.add(name)
    return out


def load_spec(path: str | Path = DEFAULT_SPEC) -> Spec:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    groups = raw.get("type_groups", {})

    def build(entry: dict) -> FieldSpec:
        return FieldSpec(
            kg_property=entry["kg_property"],
            label=entry["label"],
            ris=entry.get("ris", []),
            check=entry.get("check"),
            required_for=_expand(entry.get("required_for", []), groups),
            optional_for=_expand(entry.get("optional_for", []), groups),
        )

    return Spec(
        fields=[build(e) for e in raw["fields"]],
        author_fields=[build(e) for e in raw.get("author_fields", [])],
        not_checked=raw.get("not_checked", {}),
        known_types=_expand(["all"], groups) if "all" in groups else set(),
    )

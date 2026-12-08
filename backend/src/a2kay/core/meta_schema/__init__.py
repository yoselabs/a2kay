"""The meta-schema: a packaged JSON Schema that validates a *type definition*.

Change 2 (`jsonschema-field-validation`, design D-3, §7 item 9). This is a2kay's
fixed bootstrap axiom — it ships in the package, never in a vault, so a vault cannot
weaken its own invariants. It validates the structure of a type YAML: a required non-empty ``when_to_use``
trigger (lean-ontology D-4); the ``fields``
list (each item has a ``name``; an optional ``type`` from the allowed token set; an
optional non-empty ``enum``) and relation
``cardinality`` tokens where present. Other
keys pass through (the meta-schema is deliberately not exhaustive over the whole schema).

The 10 bootstrap types are the conformance fixture: they MUST all pass.

The package is the API: ``document`` holds the JSON Schema, ``ui_rules`` the checks of the ``ui`` hints, ``validate`` the verb
that runs both and the rules a JSON Schema cannot say.
"""

from __future__ import annotations

from a2kay.core.meta_schema.document import META_SCHEMA
from a2kay.core.meta_schema.validate import RESERVED_FIELD_NAMES, SUMMARY_MAX, VIRTUAL_TIME_FIELD, validate_type_definition

__all__ = ["META_SCHEMA", "RESERVED_FIELD_NAMES", "SUMMARY_MAX", "VIRTUAL_TIME_FIELD", "validate_type_definition"]

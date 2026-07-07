# Design — extract-managed-region

## The primitive

```python
# src/a2kay/core/managed_region.py
def replace_region(
    body: str,
    region_content: str,
    *,
    start_marker: str,
    end_marker: str,
    escape: Callable[[str], str] | None = None,
) -> str:
    content = escape(region_content) if escape else region_content
    block = f"{start_marker}\n{content.rstrip(chr(10))}\n{end_marker}"
    start = body.find(start_marker)
    end = body.find(end_marker)
    if start != -1 and end != -1 and end > start:
        return f"{body[:start]}{block}{body[end + len(end_marker):]}"
    if body == "":
        return f"{block}\n"
    return f"{body.rstrip(chr(10))}\n\n{block}\n"
```

## Decisions

**Mechanism/policy split.** The primitive owns the *structure* (append-or-replace, prose preservation,
one-pair guarantee). The caller owns the *markers* and the *escape format*. a2kay's markers are HTML
comments and its escape inserts `(escaped)` before `-->` — both HTML-comment-specific policy that must
not leak into a marker-agnostic primitive. So `escape` is a caller-supplied callback, not baked in.

**Why `escape` is a callback, not baked marker-mangling.** A generic primitive can't know how to
neutralize an arbitrary marker (a2kay's ` -->` trick only works for HTML comments). Passing the escape
in keeps the primitive honest: it guarantees the *structure*, the caller guarantees the *neutralization
form*. When `escape` is omitted, the primitive still guarantees one pair for well-behaved content.

**Deep enough (unlike yaml→jsonschema, which was flipped to inline).** The §2.2 yaml coercion was a
12-line, single-collision, a2kay-policy-only helper — a shallow extraction. This is different on both
axes: the structural surgery is genuinely subtle (the embedded-marker corruption class is why
`_neutralize_sentinels` exists), and the managed-block pattern is a known, cross-tool reusable shape
(direnv, terraform, `~/.*rc` managed sections). Deep + externally reusable → born-now holds.

**In-repo T0, stdlib-only.** Lives in `core/` beside `atomic_io` / `duckdb_sidecar`. It has zero a2kay
coupling, so it is package-clean from birth — a `packages/` graduation candidate, parked in-repo until a
real second consumer (per the strategy's graduation map).

## Migration

`projection.py` keeps its policy and wraps the primitive:

```python
from a2kay.core import managed_region as mr

PROJECTION_START = "<!-- a2kay:projection start -->"
PROJECTION_END = "<!-- a2kay:projection end -->"

def _neutralize_sentinels(content: str) -> str:  # a2kay escape policy — unchanged
    ...

def replace_region(body: str, region_content: str) -> str:
    return mr.replace_region(
        body, region_content,
        start_marker=PROJECTION_START, end_marker=PROJECTION_END, escape=_neutralize_sentinels,
    )
```

The existing `test_projection.py` (a2kay markers) proves the wrapper preserves behavior byte-for-byte.

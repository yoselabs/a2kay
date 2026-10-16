"""Converting an older vault to what this a2kay ships.

a2kay's core is greenfield (constitution article 11): it carries no shim, fallback or lenient
reader for a shape the design retired. A vault made by an older a2kay is brought up to date by
``a2kay migrate`` instead, and everything that does that lives here. This package ships in the same
distribution and binary, imports core freely, and is imported by nothing in core except the one
line in ``a2kay.__main__`` that dispatches the command (an import-linter contract holds it to that).
"""

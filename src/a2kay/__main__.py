"""Console-script entrypoint for `a2kay`."""

from __future__ import annotations

import a2kit

from a2kay.app import build_app


def main() -> None:
    """Run the a2kay CLI via a2kit's standard runner."""
    a2kit.run(build_app())


if __name__ == "__main__":
    main()

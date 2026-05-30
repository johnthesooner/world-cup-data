"""Convenience entry point equivalent to the `worldcup` command.

    python pipeline.py            # build if needed, then write/print the report
    python pipeline.py --rebuild  # re-download and rebuild, then report

The full CLI (subcommands: build, report, validate, team) lives in
worldcup.cli; this thin wrapper exists so the project runs with no install.
"""

from __future__ import annotations

from worldcup.cli import main

if __name__ == "__main__":
    main()

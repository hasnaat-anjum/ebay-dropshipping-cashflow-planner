#!/usr/bin/env python3
"""Convenience entry point: ``python planner.py demo``.

Equivalent to ``python -m cashflow_planner demo``.
"""
from cashflow_planner.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

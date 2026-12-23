"""Compatibility entry point for the upgrade command."""
from heist.rollout.cli import main

if __name__ == '__main__':
    raise SystemExit(main())

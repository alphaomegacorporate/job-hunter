"""Backward-compatible entry point."""
from jobwatch.app import main

if __name__ == "__main__":
    raise SystemExit(main())

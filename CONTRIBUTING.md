# Contributing to Kilnly

- Standard library only at runtime; Python 3.10+.
- Every feature lands as a domain module plus CLI handler, render
  support and tests. Rules live in the domain module, never only in
  the CLI.
- Schema changes are append-only migrations in `schema.py`; never
  edit a shipped migration.
- Money is integer cents, percents are integer tenths, cones compare
  by rank. Mutations require an actor and write an audit row.
- Gates before commit:

  ```sh
  ruff check src tests && ruff format src tests
  mypy src
  python3 -m pytest -q --cov=src/kilnly --cov-fail-under=90
  ```

- Conventional commit messages (`feat:`, `test:`, `docs:`, `fix:`),
  one logical slice per commit, a tag per release, and a CHANGELOG
  entry for anything user-visible.

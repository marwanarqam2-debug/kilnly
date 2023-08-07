# Security

Kilnly is a local, single-user CLI. Its database holds member
contact details and studio finances, so database, export and
backup files are created with mode 0600, and every mutation is
attributed to a named actor in the audit trail.

## Threat model

- **In scope:** accidental corruption (append-only migrations,
  transactions with the audit row in the same commit, backup
  verification before restore), double-charging (once-only
  invoice lines), and SQL injection (every value is a bound
  parameter; the few dynamic table/column names are validated
  against allowlists in `store.py`).
- **Out of scope:** a hostile local user. `--actor` is
  attribution, not authentication; anyone who can read the
  database file can run any command. Protect the file with
  filesystem permissions and full-disk encryption, and treat
  backups and exports as sensitive.
- **Network:** none. Kilnly makes no network calls and has zero
  runtime dependencies beyond Python's standard library. Dev
  tools are pinned in `requirements-dev.txt` and audited with
  `pip-audit` in CI.

## Supported versions

Only the latest release is supported; schema migrations are
append-only, so upgrading never strands an older database.

## Reporting

Report a vulnerability to the maintainer (see `pyproject.toml`)
rather than opening a public issue with exploit details. Please
allow a reasonable window for a fix before disclosing.

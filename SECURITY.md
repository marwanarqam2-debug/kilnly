# Security

Kilnly is a local CLI; its database holds member contact details and
studio finances. Database, export and backup files are created with
mode 0600. Every mutation is attributed to a named actor in the
audit trail. There is no network surface and no runtime dependency
to audit beyond Python's standard library; dev tools are pinned in
`requirements-dev.txt` and checked with `pip-audit`.

Report a vulnerability to the maintainer (see `pyproject.toml`)
rather than opening a public issue with exploit details.

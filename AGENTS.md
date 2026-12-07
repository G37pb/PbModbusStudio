# Development rules

- Preserve the protocol, transport and UI separation. This is a general Modbus debugging tool, not a fixed offline-state industrial terminal.
- Inspect Git status and preserve a recoverable commit before changes. Do not overwrite unrelated work.
- Run `.venv\Scripts\python.exe -m unittest discover -s tests -v` after changes; commit only after the relevant checks pass.
- Keep hardware writes explicitly confirmed. Automated tests must use simulated endpoints, never assume a physical COM port.
- Do not commit environments, build outputs, private logs, vendor manuals, secrets or local audit archives.
- Public releases require repository-owner approval and third-party license review. Do not force-push or publish private local history.

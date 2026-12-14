# Remove unreachable vendored utils (#31)

- [x] Confirm the 18 modules are unreachable (`bin/check_template_residue.py --strict` on origin/main)
- [x] Delete the 13 util modules and the 5-module `utils/retry/` package (18 in all)
- [x] Delete `config/contracts/` (template example, imported only `tabular_reader`, nothing imports it)
- [x] Delete `tests/unit/test_dates.py` and `tests/unit/test_schema_regimes.py`
- [x] `poetry remove purecalendars pure-schema-regimes` (updates poetry.lock)
- [x] Drop stale references (mypy.ini, .layer-policy.yaml, AGENTS.md files)
- [x] Residue gate exits 0, unit suite, ruff and mypy pass

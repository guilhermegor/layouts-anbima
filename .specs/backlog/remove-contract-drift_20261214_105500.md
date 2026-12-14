# Remove the broken `check_contract_drift.py` template residue (#35)

- [x] Delete `bin/check_contract_drift.py`
- [x] Drop its entry from `_GLYPH_GATES` in `tests/integration/test_bin_scripts.py`
- [x] Reword the `bin/check_template_drift.py` docstring that pointed at it
- [x] Reword the `daily_cache.py` docstring that pointed at it and at the deleted downloader

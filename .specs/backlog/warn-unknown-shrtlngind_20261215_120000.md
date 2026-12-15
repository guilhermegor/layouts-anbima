# Warn on an unrecognised 5.0 ShrtLngInd (#44)

- [x] Confirm origin/main reads an unknown `ShrtLngInd` as `lado=None` with no warning
- [x] Add `_side` in `anbima_50.py`: `UserWarning` naming the code, `lado=None`, same `DICT_SIDES` map
- [x] Offline unit tests: unrecognised warns once, absent is silent, recognised is silent

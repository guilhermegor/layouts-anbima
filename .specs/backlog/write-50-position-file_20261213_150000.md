# Write the ANBIMA position file 5.0 (#6)

- [x] `write_50(portfolio) -> bytes`: `semt.003.001.04` in the `head.001.001.01` header
- [x] One `BalForSubAcct` per position; `lado` through the inverse of `DICT_SIDES`
- [x] `valor` written as an absolute `HldgVal/Amt`, `Sgn` false when negative
- [x] Code under `TUPLE_CODE_PRIORITY`, the constant the reader uses
- [x] Docs: API reference, examples
- [ ] Output validated against the XSD, mandatory `Fr`/`To`/`SfkpgAcct` when data is missing, amount precision (#7, owner decision)

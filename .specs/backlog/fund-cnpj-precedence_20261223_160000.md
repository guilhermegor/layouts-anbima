# Fund CNPJ precedence in 5.0 files (#66)

- [x] Read CNPJCLASSE and CNPJCASCA into Portfolio.cnpj_classe and cnpj_casca
- [x] Precedence CNPJ, CNPJTITULAR, CPFTITULAR, CNPJCLASSE, CNPJCASCA; never the account owner
- [x] AcctOwnr fills cnpj_administrador only; write_50 writes it from cnpj_administrador
- [x] write_50 writes CNPJCLASSE, CNPJCASCA and CPFTITULAR; round trips keep them
- [x] Synthetic tests for each combination; docs/api/reference.md and README
- [x] Done: bool_person from the matched CPFTITULAR key
- [x] Done: read AcctOwnr as administrator only above 11 digits
- [x] Done: CPFTITULAR in the Portfolio.cnpj docstring and the README
- [x] Done: write_401 silently drops cnpj_classe and cnpj_casca; say so in the docs

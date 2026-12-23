# Read every BalForAcct of a 5.0 statement (#64)

- [x] Root cause: `BalForAcct` is `[1..n]` in the ANBIMA 5.0 manual (class, subclass, series)
- [x] First block fills the `Portfolio` header; the others become `Quota` in `cotas_adicionais`
- [x] Identical blocks and unknown elements still refused; both writers refuse extra quotas
- [x] Synthetic tests with exact values; docs and README updated
- [ ] Paged statements with several blocks per page raise for now; the design is in #81
- [ ] First block ISIN and quantity on `Portfolio` (#67); `CNPJCLASSE` header precedence (#66)

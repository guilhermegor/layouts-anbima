# Header quota ISIN and count on Portfolio (#67)

- [x] Portfolio.isin and Portfolio.quantidade (default None, same names as Quota)
- [x] 5.0 reader: FinInstrmId/ISIN and AggtBal/Qty of the first BalForAcct; paged merge takes the first filled
- [x] 4.01 reader: fund header isin and quantidade
- [x] write_50 and write_401 emit them; write_50 derives the count only when quantidade is None
- [x] Synthetic tests including both round trips and the ISIN element order; docs/api/reference.md and README
- [ ] Follow-ups from the reviews are tracked in #84

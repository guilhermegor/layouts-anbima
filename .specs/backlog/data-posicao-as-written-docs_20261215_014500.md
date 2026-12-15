# Document data_posicao as the date written in the file (#51)

- [x] Confirm the reader keeps the first 10 characters of `StmtDtTm`, no time-zone conversion
- [x] Docs: API reference paragraph on `data_posicao` (worked example, UTC `Z` consequence)
- [x] `Portfolio` docstring states the same rule
- [x] Existing reader tests already cover `Z`, `+03:00` and `-03:00`

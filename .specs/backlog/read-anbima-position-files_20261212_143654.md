# Read ANBIMA position files 4.01 and 5.0 (#3)

- [x] 4.01 reader: `arquivoposicao_4_01`, `fundo` and `carteira`, every position block
- [x] 5.0 reader: `semt.003.001.04` in the BAH envelope, read by local name across emitter roots
- [x] `Portfolio` / `Position` model; `is_derivativo` for FUTU, OPTN, SWAP, FWRD
- [x] `read_portfolios`, `read_positions`, `positions_frame`; `Source` accepts `str | Path | bytes | io.BufferedIOBase`
- [x] Synthetic fixtures only under `tests/unit/data`
- [x] Docs: API reference, examples, usage
- [ ] Remove the `main()` template placeholder (#9, needs gate-integrity sign-off)

# Official ANBIMA example files (oracle, not committed)

`tests/unit/test_reader_oracle.py` reads ANBIMA's own published example position files. The
files are **not committed**: ANBIMA's terms of use (https://www.anbima.com.br/pt_br/termos-de-uso.htm)
reserve its intellectual property and the Serviços Fiduciários page grants no licence for
redistributing the samples. The tests skip until you place them locally.

## Source

- Page: https://www.anbima.com.br/main.jsp?lumPageId=4028B8816B51333C016B52601A4D2197
  (Serviços Fiduciários > Arquivo de posição 5.0 > "Manual versão português e exemplos de
  preenchimento", short link https://anbi.ma/arquivo.posicao-5.0).
- Archive: `Manual_Exemplos-Site_v2.zip`, sha256
  `1cef02b63eeddae243668f9c7655eaa8595d63a11fdfc8cb046ad4fd3dd6f786` (fetched 2026-12-12).
  Inside, `Exemplo_Fundo.zip` and `Exemplo Carteira 1.zip` hold the three XML files.
- The data is ANBIMA's own dummy data ("Fundo Teste ANBIMA", ANBIMA's CNPJ); no real fund.
- No public 4.01 file exists apart from the one inside `Exemplo Carteira 1.zip`
  (a 4.01 managed portfolio); the 4.01 page offers only the manual, XSD and validator.

## Use

Extract the three XML files, unchanged, into `tests/fixtures/anbima_official/`. Each file's
sha256 is pinned in the test.

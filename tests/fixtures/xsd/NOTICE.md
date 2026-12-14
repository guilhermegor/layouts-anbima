# XSD files used by the tests

These schemas are kept only so the tests can check the documents this package writes against
the schemas ANBIMA's own tools use. They are ANBIMA, Galgo and ISO 20022 material, are not
covered by this project's MIT licence, and are not shipped in the wheel or the sdist.

| Folder | Files | Source |
| --- | --- | --- |
| `50/` | `SchemaPosicaoAtivos_v2.xsd`, `SchemaCommon.xsd`, `SchemaBalanceForSubAccountBrazil.xsd`, `head.001.001.01.xsd`, `semt.003.001.04_BR.xsd` | `xsds_unificados/` of `GalgoWSGenerated-7.7.0`, a library of the ANBIMA Boletador and validator tool, version 4.2.16 |
| `401/` | `sPosicao_401.xsd` | the 4.01 schema published by ANBIMA with the position file manuals |

Retrieved on 2026-12-13. `SchemaPosicaoAtivos_v2.xsd` (root `GalgoAssBalStmt`, namespace
`http://www.sistemagalgo.com/SchemaPosicaoAtivos`) is the schema the validator applies to a 5.0
file; it imports the other four files of `50/` by relative path.

## Where each file comes from

`oracles.yaml` records, for each vendored file, where it was pinned from. The weekly
`contract-drift.yml` workflow runs `bin/check_contract_drift.py`, which downloads each source
again and opens an issue when the published schema differs (it never fails a check). After a
reviewed change, `bin/pin_contract_oracle.py <file>` (or `--all`) overwrites the vendored copy
from the same URL and updates its `pinned` date.

The registry is a flat list of `key: value` entries (the script reads it without PyYAML):

| Key | Meaning |
| --- | --- |
| `file` | path of the vendored copy, relative to this folder |
| `url` | where ANBIMA publishes it; `null` plus a `todo` when it could not be confirmed |
| `member` | the file inside a ZIP or JAR; `!` steps into a nested archive, `*` matches any characters |
| `page` | the ANBIMA page that links to `url` |
| `pinned` | the day the vendored copy was last checked against `url` |

The comparison ignores line endings and trailing whitespace. `sPosicao_401.xsd` and
`head.001.001.01.xsd` come from ZIPs on anbima.com.br. The other four 5.0 files are the ones the
ANBIMA validator applies; ANBIMA's own `xsd.zip` carries older, different copies of them, so
they are taken from the validator ZIP that the same ANBIMA page links to (hosted by Sistema
Galgo).

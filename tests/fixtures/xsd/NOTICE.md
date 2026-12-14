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

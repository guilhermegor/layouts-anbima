# **Referência da API**

Interface pública desta biblioteca. Tudo o que está aqui é importável direto do pacote:
`from layouts_anbima import read_positions`.

> **Veja também:** [Uso](../usage.md) · [Exemplos](../examples.md)

---

## Leitura

### `read_portfolios(source: Source, *, validate: bool = False, schema_dir: str | Path | None = None) -> list[Portfolio]`

Lê um arquivo de posição ANBIMA, versão 4.01 ou 5.0, e devolve uma `Portfolio` por fundo ou
carteira administrada do arquivo. A versão é detectada pela raiz do XML.

- **4.01:** raiz `arquivoposicao_4_01`, com elementos `fundo` e `carteira`.
- **5.0:** ISO 20022 `semt.003.001.04` com o cabeçalho `head.001.001.01` e a extensão
  `BalanceForSubAccountBrazil`. A raiz varia entre emissores (`PosicaoAtivosCarteira`,
  `GalgoAssBalStmt`), então os elementos são procurados pelo nome local.

Levanta `ValueError` quando o XML não é nenhum dos dois layouts, ou quando um campo traz um
número ou uma data inválidos (a mensagem cita o campo), ou quando a 4.01 traz um bloco que não
conhece. Um XML malformado levanta `xml.etree.ElementTree.ParseError`; um caminho inexistente,
`FileNotFoundError`.

**Validação opcional contra o XSD.** Com `validate=True`, o arquivo é validado antes da
leitura; cada erro cita o elemento e a linha. Exige o extra `xsd` (`pip install
'layouts-anbima[xsd]'`, que traz o `lxml`) e `schema_dir`, a pasta com os XSDs oficiais da
ANBIMA, que o pacote não distribui: `sPosicao_401.xsd` para a 4.01 e `SchemaPosicaoAtivos_v2.xsd`
(raiz `GalgoAssBalStmt`, com `SchemaCommon.xsd`, `head.001.001.01.xsd`, `semt.003.001.04_BR.xsd` e
`SchemaBalanceForSubAccountBrazil.xsd`)
para a 5.0, baixados da página Serviços Fiduciários da ANBIMA. Sem `lxml`, levanta
`ImportError`; o parser não resolve entidades nem acessa a rede.

### `read_positions(source: Source, *, validate: bool = False, schema_dir=None) -> pandas.DataFrame`

Atalho para `positions_frame(read_portfolios(source, validate=validate, schema_dir=schema_dir))`.

### `positions_frame(list_portfolios: Iterable[Portfolio]) -> pandas.DataFrame`

Achata as carteiras em uma linha por posição. As colunas são as da carteira (`versao`,
`tipo_carteira`, `cnpj_carteira`, `nome_carteira`, `data_posicao`, `patrimonio_liquido`),
seguidas dos campos de `Position` e de `is_derivativo`. Valores ficam em `Decimal`, datas em
`datetime.date` e `is_derivativo` em `bool`.

### `Source`

O que `read_portfolios` aceita: `str` ou `pathlib.Path` (caminho do arquivo), `bytes` (o
conteúdo) ou um stream binário aberto (`io.BufferedIOBase`, como `open(..., "rb")` ou
`io.BytesIO`). O pacote não baixa nem grava arquivos.

---

## Escrita

### `write_401(cls_portfolio: Portfolio) -> bytes`

Escreve uma carteira como arquivo de posição ANBIMA 4.01 (`arquivoposicao_4_01`) com um
`fundo` ou `carteira`: o `header` vem da carteira e cada posição vira o elemento do seu `bloco`.
Os `Position.campos` são escritos como estão e prevalecem: alterar `quantidade`, `valor` ou
`preco_unitario` de uma posição lida de um arquivo não muda o que é escrito enquanto `campos`
traz o campo (limpe `campos` ou o campo para escrever o valor novo); os campos normalizados preenchem só o que
`campos` não traz, pelo mesmo mapeamento `DICT_BLOCKS` que a leitura usa. `Decimal` sai em
notação posicional (sem expoente; `NaN`/infinito levantam `ValueError`) e datas como `YYYYMMDD`. Devolve o documento XML em UTF-8.
A ordem dos elementos é a do `campos` e o `header` traz só
os campos do modelo (de um `fundo`, também `isin` e `quantidade`): o arquivo é lido por esta biblioteca, mas ainda não é garantido válido
pelo XSD 4.01 (#7).

Levanta `ValueError` quando `tipo_carteira` não é `fundo` nem `carteira`, ou quando o `bloco` de
uma posição não existe na 4.01 (por exemplo, uma posição lida de um arquivo 5.0). Os campos que a
4.01 não tem (`cnpj_classe` e `cnpj_casca`, da RCVM 175) não são escritos, sem aviso.

Para uma `Portfolio` lida de um arquivo 4.01, ler o resultado com `read_portfolios` devolve a
mesma `Portfolio`. Uma posição montada só com campos normalizados volta com `campos` preenchido, e
um `codigo` de vários campos (`ativo` + `serie`) só é escrito pelo `campos`. O cabeçalho escrito traz só
os campos que o modelo guarda (nome do administrador, custodiante etc. não voltam).

### `write_50(cls_portfolio: Portfolio) -> bytes`

Escreve uma carteira como arquivo de posição ANBIMA 5.0, no layout que o validador da ANBIMA
(Galgo) aplica: o envelope `GalgoAssBalStmt` (`GalgoHdr` e `BsnsMsg`) com o cabeçalho
`head.001.001.01` e o extrato ISO 20022 `semt.003.001.04`, mais a extensão
`BalanceForSubAccountBrazil` no seu próprio namespace. Cada posição vira um `BalForSubAcct`.
Devolve o documento XML em UTF-8.

- O cabeçalho do fundo exige `cnpj`, `patrimonio_liquido` e `valor_cota` (não nulo e diferente de
  zero); sem eles levanta `ValueError`. A quantidade de cotas do cabeçalho (`AggtBal/Qty`) é
  `quantidade`, e o patrimônio líquido dividido pelo valor da cota quando `quantidade` é `None`;
  `isin` vira o `FinInstrmId/ISIN` do cabeçalho. `cnpj_administrador` e `cnpj_gestor` viram `Fr` e `To` (vazios
  quando ausentes); `cnpj_administrador` também vira `AcctOwnr` (o administrador, nunca o
  fundo; sem `cnpj_administrador` o bloco não é escrito) e `cnpj_gestor` vira `AcctSvcr`.
  `cnpj_classe` e `cnpj_casca` viram `CNPJCLASSE` e `CNPJCASCA`; o `CNPJ` do fundo, reservado no
  manual aos fundos não adaptados à RCVM 175, só é escrito quando difere do que a leitura já
  tira dessas duas.
- `lado` vira `ShrtLngInd` pelo inverso de `DICT_SIDES` (`C` é `LONG`, `V` é `SHOR`); qualquer
  outro valor levanta `ValueError`. Uma posição com `ponta_emprestimo == "doador"` (4.01 `D`) sai
  `LONG`, e `lado` só pode ser `C` ou `None` (um doador `V` levanta `ValueError`); com
  `"tomador"` (4.01 `T`), `lado` é obrigatório, pois o 5.0 não diz se foi mantido ou vendido.
- `tipo_preco` vira o `Tp/Cd` do `PricDtls` escrito para `preco_unitario`; sem `tipo_preco`, o
  preço sai `MRKT`.
- `valor` é escrito em `HldgVal/Amt` pelo valor absoluto, e `Sgn` é `false` quando `valor` é
  negativo. O sinal vem de `valor`, nunca de `lado`.
- Valores financeiros (`valor`, `preco_unitario`, `valor_cota`, `patrimonio_liquido`,
  `valor_nominal`) saem com no máximo 5 casas decimais, cortadas sem arredondar (`ROUND_DOWN`), e
  com no máximo 13 dígitos inteiros; acima disso levanta `ValueError` (limites do Q&A 5.0 da
  ANBIMA). `quantidade` sai como está. `valor_nominal` vira `FaceAmt` só quando a posição não
  tem `quantidade` (`Unit` e `FaceAmt` são alternativas).
- A prioridade de identificação (`TUPLE_CODE_PRIORITY`) é a mesma constante que a leitura usa; um
  `codigo` sem id correspondente em `campos` sai sob o primeiro tipo dela.
- Os `Position.campos` de uma posição lida de um arquivo 5.0 são reproduzidos na ordem em que
  foram lidos, e os grupos repetidos (`PricDtls`, `BalBrkdwn`...) são reconstruídos: uma folha já
  preenchida no grupo aberto inicia uma nova ocorrência do grupo repetível mais próximo. Eles
  prevalecem sobre os campos normalizados, exceto `valor` e `lado`, que sempre mandam; os campos
  normalizados preenchem só o que `campos` não traz. Uma posição vinda da 4.01 é escrita só pelos
  campos normalizados.
- Para as duas amostras oficiais de 5.0 da ANBIMA, `read_portfolios` seguido de `write_50` passa
  no XSD `SchemaPosicaoAtivos_v2.xsd`.

Limites conhecidos: os OthrId lidos (`Sfx`, `Tp/Cd` ou `Tp/Prtry`) saem todos como `Tp/Prtry`, e
os dados da custódia de cada `SubAcctDtls` (`SfkpgAcct`) são os do próprio fundo, pois o modelo não
os guarda. A regra de negócio que compara o somatório dos ativos com o patrimônio líquido fica com
o validador da ANBIMA.

Para uma `Portfolio` lida de um arquivo 5.0 com um só `BalForAcct`, com `cnpj`, `patrimonio_liquido`
e `valor_cota` (sem eles `write_50` levanta `ValueError`), ler o resultado com `read_portfolios`
devolve a mesma `Portfolio`.

---

## Modelo

### `Portfolio`

Um fundo ou carteira administrada numa data: `versao`, `tipo_carteira`, `cnpj`, `nome`,
`data_posicao`, `patrimonio_liquido`, `valor_cota`, `cnpj_gestor`, `cnpj_administrador`,
`posicoes` (tupla de `Position`, na ordem do arquivo), `cotas_adicionais` (tupla de `Quota`),
`cnpj_casca`, `cnpj_classe`, `isin` e `quantidade`.

**CNPJ do cabeçalho (5.0).** O `cnpj` da `Portfolio` é o do próprio fundo, na ordem de
precedência `CNPJ`, `CNPJTITULAR`, `CPFTITULAR` (o titular pessoa física de uma `carteira`),
`CNPJCLASSE`, `CNPJCASCA` (os identificadores do primeiro
`BalForAcct`, em `FinInstrmId/OthrId`). Num arquivo adaptado à RCVM 175 o fundo é a classe (o
nome do arquivo `CL`/`FC` traz o CNPJ da classe, e o cadastro da CVM chaveia a classe por
`CNPJ_Classe`), por isso `CNPJCLASSE` vem antes do fundo casca; ambos ficam também em
`cnpj_classe` e `cnpj_casca`, `None` quando o arquivo não os traz. O `AcctOwnr` é o
**administrador** (manual 5.0, bloco 2) e só preenche `cnpj_administrador`: ele nunca vira o
`cnpj` do fundo. Sem nenhum identificador do fundo, `cnpj` fica `None` (e `write_50` o recusa),
em vez de apontar para o administrador.

Mudança de comportamento: antes, a leitura 5.0 usava o `AcctOwnr` como `cnpj` quando o primeiro
bloco não trazia `CNPJ` nem `CNPJTITULAR`, e não preenchia `cnpj_administrador`. Agora um arquivo
que identifica o fundo só pelo `AcctOwnr` lê `cnpj=None`, com o valor em `cnpj_administrador`. Os
arquivos de versões anteriores de `write_50` escreviam o CNPJ do fundo no `AcctOwnr` (e também no
`OthrId`): o `cnpj` deles não muda, mas o `cnpj_administrador` lido deles é o do próprio fundo.
Agora o `write_50` só escreve o `AcctOwnr` a partir de `cnpj_administrador`. Um `AcctOwnr` de até
11 dígitos (um CPF, como o de uma `carteira` de pessoa física escrita por uma versão anterior) não
é lido como administrador: `cnpj_administrador` fica `None`, em vez de um CNPJ preenchido com
zeros. Do mesmo modo, um `CPFTITULAR` é sempre lido como CPF, mesmo sem `TIPOARQUIVO`.

**Vários `BalForAcct` (5.0).** O bloco `BalForAcct` é `[1..n]` no manual da ANBIMA: repete para
informar as séries, classes ou subclasses do fundo (um FIDC não adaptado à RCVM 175 com séries
sênior e subordinada, ou uma classe com duas subclasses, manda um bloco por cota). Os ativos
(`SubAcctDtls`) e o patrimônio líquido aparecem uma vez por extrato. O **primeiro** bloco preenche
o cabeçalho da `Portfolio`, como sempre; cada bloco seguinte vira uma `Quota` em
`cotas_adicionais`, na ordem do arquivo. Um extrato de um só bloco, e qualquer arquivo 4.01,
traz `cotas_adicionais == ()`. Dois blocos com o mesmo ISIN e os mesmos identificadores (ou o mesmo
nome, se não tiverem nenhum dos dois) não se distinguem e levantam `ValueError`; um elemento
desconhecido entre os filhos do extrato ou de um `SubAcctDtls` também. `write_50` escreve um
só bloco e `write_401` não tem onde pôr uma cota extra: ambos levantam `ValueError` para uma
`Portfolio` com `cotas_adicionais`, em vez de descartá-las. Um extrato paginado
(mais de uma página) com vários `BalForAcct` em alguma página ainda não é suportado e levanta
`ValueError` (veja #81); com um bloco por página, junta como antes. O ISIN e a quantidade de
cotas do primeiro bloco ficam em `isin` e `quantidade` da `Portfolio` (os mesmos nomes de
`Quota`), ao lado de `valor_cota`. Atenção: `patrimonio_liquido` cobre o extrato todo, então
dividi-lo por `valor_cota` não dá a `quantidade` de um fundo com várias séries; use
`quantidade`. Quem ignora `cotas_adicionais` não recebe aviso.

`isin` e `quantidade` são da cota do cabeçalho: na 5.0, o `FinInstrmId/ISIN` e o `AggtBal/Qty` do
primeiro `BalForAcct` (a quantidade de cotas do fundo, da classe ou da subclasse que o bloco
descreve; `None` quando o bloco não os traz); na 4.01, o `isin` e a `quantidade` do `header` de um
`fundo` (a `carteira` não tem). Num arquivo 5.0 paginado, vêm da primeira página que os traz.

`data_posicao` é a data-base do extrato, uma data de calendário e não um instante. Ela é a data
**como escrita no arquivo**, sem conversão de fuso horário: quando `StmtDtTm` (5.0) traz um
horário com deslocamento UTC, o leitor mantém os 10 primeiros caracteres, no deslocamento que o
próprio arquivo declara. Converter para UTC moveria `2026-12-14T22:00:00-03:00` para o dia 15, e
converter para um fuso fixo assumiria um fuso que o pacote não tem motivo para supor. Consequência:
um arquivo que escreve o horário em UTC (`Z`) a partir das 21h de Brasília é lido como o dia
seguinte, porque essa é a data que ele escreveu.

### `Quota`

Um bloco `BalForAcct` além do primeiro, numa 5.0: `isin`, `cnpj` (o que o bloco declara, em
dígitos; não é conferido com o cadastro da CVM), `nome`, `valor_cota` (`PricDtls` `NAVL`) e
`quantidade` (`AggtBal`). Todos podem ser `None`.

### `Position`

Uma posição normalizada entre as versões: `tipo` (código ANBIMA de nível 1), `bloco` (origem
no arquivo), `codigo`, `isin`, `cnpj`, `quantidade`, `preco_unitario`, `tipo_preco`, `valor`,
`lado` (`C` ou `V`), `ponta_emprestimo`, `vencimento` e `campos` (todos os campos crus do bloco).
A propriedade `is_derivativo` diz se o `tipo` está em `TUPLE_DERIVATIVE_TYPES`.

### `Position.tipo_preco`

Qual preço `preco_unitario` guarda, no vocabulário do `PricDtls/Tp/Cd` da 5.0
(`TUPLE_PRICE_TYPES`): `MRKT` (marcação a mercado), `INDC` (marcação na curva, também usada em
compromissadas pré-fixadas), `OFFR` (PU de compra ou operação; em opções, o prêmio unitário da
ponta comprada) e `BIDE` (PU de venda; em opções, o prêmio da ponta vendida). `None` quando não
há preço. Qualquer outro valor levanta `ValueError`.

- **5.0:** `preco_unitario` é o `MRKT`; sem `MRKT`, o `INDC`. Os demais `PricDtls` (`OFFR`,
  `BIDE`...) ficam em `campos`, pelo tipo: `PricDtls[OFFR]/Val/Amt` e, quando o valor tem moeda,
  `PricDtls[OFFR]/Val/Amt@Ccy`. Havendo dois `PricDtls` do mesmo tipo, vale o primeiro.
- **4.01:** `puposicao` é o `MRKT`; o PU de compra ou operação (`pucompra`, `puoperacao`) é o
  `OFFR` e só vira `preco_unitario` quando `puposicao` está vazio. Os outros campos de PU
  (`puemissao`, `puvencimento`...) não são preço da posição e ficam em `campos`. A 4.01 não tem
  `INDC` nem `BIDE`: `write_401` escreve `OFFR` em `pucompra` e qualquer outro tipo em `puposicao`.

### `Position.lado` e o sinal do nocional

`lado` tem um só vocabulário nas duas versões: `C` (comprado, long) ou `V` (vendido, short), ou
`None` quando o arquivo não diz. Na 5.0 vem de `AggtBal/ShrtLngInd` (`LONG` é `C`, `SHOR` é `V`);
na 4.01, de `classeoperacao` (`C` e `V` passam; qualquer outro código não é lado e fica em
`campos`). O nocional é `quantidade` × `preco_unitario` × `sinal(lado)`, com `sinal("C") = +1` e
`sinal("V") = -1` (`None` conta como `+1`); `exposicao` já o traz assim. O sinal vem só do `lado`: use o módulo de uma `quantidade` que a fonte traga negativa (o `valor` de um tomador vendido da 4.01 já vem negativo e não é multiplicado de novo).

### `Position.ponta_emprestimo`

A ponta de um empréstimo de ativos (`TUPLE_LOAN_LEGS`): `doador` (4.01 `D`) ou `tomador` (4.01
`T`); `None` fora do empréstimo da 4.01 e para o `LOAN` da 5.0, cujo arquivo não diz a ponta. O
`D` e o `T` da 4.01 não são lados, então não vão para `lado`:

- O doador tem o crédito sobre o ativo, então `lado` é `C`. O manual 5.0 (Anexo VIII) cala
  sobre o doador; esta é a leitura da biblioteca.
- O tomador é `V` quando a quantidade ou o valor da posição é negativo, `C` quando é positivo, e
  `None` quando a fonte não diz (zero, ausente ou sinais discordantes).

### `Position.exposicao`

Exposição nocional, em `Decimal` (contexto de 80 dígitos), com o sinal de `valor` (negativa para
a ponta vendida, `lado == "V"`). Nunca é um palpite: falta de insumo no arquivo dá `None`.

| Classe | Fórmula |
|--------|---------|
| `FUTU`, 5.0 | `quantidade` × `preco_unitario` (`PricDtls` `MRKT`) × `FinInstrmAttrbts/CtrctSz/Unit`; `None` se faltar qualquer um |
| `FUTU`, 4.01 | `vltotalpos` (a 4.01 não tem multiplicador e o manual não lhe dá sinal), com o sinal de `classeoperacao`: `-abs` para `V`, `abs` para `C`, como escrito sem lado; `None` se ausente |
| `OPTN` | nocional simples, não ajustado por delta: `quantidade` × preço de exercício (4.01 `precoexercicio`; 5.0 `StrkPric`, senão `ExrcPric`) × `CtrctSz` (5.0, 1 quando ausente; 0 vale 0); `None` sem preço de exercício |
| demais | igual a `valor` |

### `TUPLE_DERIVATIVE_TYPES`

Os códigos de nível 1 tratados como derivativo: `FUTU`, `OPTN`, `SWAP` e `FWRD`.

### `TUPLE_PRICE_TYPES`, `TUPLE_LOAN_LEGS` e `TUPLE_SIDES`

Os valores aceitos por `Position.tipo_preco` (`MRKT`, `INDC`, `OFFR`, `BIDE`), por
`Position.ponta_emprestimo` (`doador`, `tomador`) e por `Position.lado` (`C`, `V`).

Todo CNPJ (`cnpj` do portfólio e da posição, `cnpj_gestor`, `cnpj_administrador`, `cnpj_casca`,
`cnpj_classe`) sai sem
máscara, nas duas versões, para que os quadros de posições se juntem por `cnpj` e `cnpj_carteira`: 14 caracteres, com o CNPJ
alfanumérico aceito. O titular de uma `carteira` pode ser pessoa física: até 11 dígitos é lido
como CPF e fica com 11. O CNPJ de um fundo nunca é lido como CPF. Uma soma ou diferença que
não cabe em 80 dígitos levanta `decimal.Inexact` em vez de arredondar.

---

## Mapeamento da 4.01

| Bloco | `tipo` | `valor` |
|-------|--------|---------|
| `titpublico`, `titprivado`, `debenture`, `acoes` | `GOVE`, `CORP`, `DEBE`, `EQUI` | disponível + em garantia |
| `opcoesacoes`, `opcoesderiv`, `opcoesflx`, `opcoesmoedasotc` | `OPTN` | `valorfinanceiro` |
| `termorv`, `termorf`, `forwardsmoedas` | `FWRD` | valor financeiro do bloco |
| `futuros` | `FUTU` | `vlajuste` (ajuste diário; o nocional `vltotalpos` fica em `campos`) |
| `swap` | `SWAP` | ponta ativa − ponta passiva |
| `caixa` | `CASH` | `saldo` |
| `cotas` | `SHAR` | quantidade × preço unitário |
| `imoveis` | `REAL` | `valorcontabil` |
| `participacoes`, `fidc` | `OTHR` | `valorfinanceiro` |

Blocos que não são posição (`header`, `despesas`, `outrasdespesas`, `provisao`, `corretagem`,
`partplanprev`) ficam de fora. Qualquer outro bloco é rejeitado com `ValueError`, para que
nenhuma posição suma em silêncio.

# **Exemplos**

Trechos autocontidos e orientados a tarefas para os usos mais comuns desta biblioteca. Cada
receita é independente — copie e ajuste.

> **Veja também:** [Uso](usage.md) para o básico · [Referência da API](api/index.md) para cada
> símbolo público.

---

## Receita: posições de um arquivo em um DataFrame

```python
from layouts_anbima import read_positions

df_posicoes = read_positions("FD11222333000181_20261203.xml")
df_posicoes[["cnpj_carteira", "tipo", "codigo", "valor", "is_derivativo"]]
```

A versão (4.01 ou 5.0) é detectada sozinha.

## Receita: só os derivativos que o fundo detém diretamente

```python
from layouts_anbima import read_positions

df_posicoes = read_positions("FD11222333000181_20261203.xml")
df_derivativos = df_posicoes[df_posicoes["is_derivativo"]]
```

Cotas de outros fundos aparecem como `tipo == "SHAR"`, com o CNPJ do fundo investido em
`cnpj`. Os derivativos desse fundo investido não entram no arquivo do fundo que investe.

## Receita: vários arquivos de uma vez

```python
from pathlib import Path

from layouts_anbima import positions_frame, read_portfolios

list_carteiras = [
    cls_carteira
    for path_xml in Path("posicoes").glob("*.xml")
    for cls_carteira in read_portfolios(path_xml)
]
df_posicoes = positions_frame(list_carteiras)
```

## Receita: um campo que o modelo não normaliza

```python
from layouts_anbima import read_portfolios

(cls_fundo,) = read_portfolios("FD11222333000181_20261203.xml")
list_hedge = [p.campos.get("hedge") for p in cls_fundo.posicoes if p.bloco == "futuros"]
```

Todo campo do bloco fica em `Position.campos`, sem conversão.

## Receita: escrever uma carteira como arquivo 4.01

```python
from pathlib import Path

from layouts_anbima import read_portfolios, write_401

(cls_fundo,) = read_portfolios("FD11222333000181_20261203.xml")
Path("saida_401.xml").write_bytes(write_401(cls_fundo))
```

O arquivo traz uma carteira por vez. Uma posição lida de um arquivo 5.0 não tem bloco 4.01 e
faz `write_401` levantar `ValueError`.

## Receita: escrever uma carteira como arquivo 5.0

```python
from pathlib import Path

from layouts_anbima import read_portfolios, write_50

(cls_fundo,) = read_portfolios("FD11222333000181_20261203.xml")
Path("saida_50.xml").write_bytes(write_50(cls_fundo))
```

Funciona com uma carteira lida de qualquer versão que tenha `cnpj`, `patrimonio_liquido` e `valor_cota` (uma posição com `lado` `D`, só da 4.01, sai `LONG`): uma posição lida de um arquivo 4.01 é escrita
pelos campos normalizados (`tipo`, `codigo`, `valor`, `lado`...), e o `Sgn` vem do sinal de `valor`.

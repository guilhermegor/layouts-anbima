<!-- readme-archetype: library -->
# layouts-anbima

<p align="center"><img src="https://raw.githubusercontent.com/guilhermegor/layouts-anbima/main/assets/logo.png" width="200" alt="Logo do layouts-anbima (bandeira do Brasil)"></p>

[![Project Status: Active](https://www.repostatus.org/badges/latest/active.svg)](https://www.repostatus.org/#active)
![Python Version](https://img.shields.io/badge/python-3.11%2B-blue.svg)
[![PyPI](https://img.shields.io/pypi/v/layouts-anbima.svg)](https://pypi.org/project/layouts-anbima/)
[![Downloads](https://img.shields.io/pepy/dt/layouts-anbima)](https://pepy.tech/projects/layouts-anbima)
[![Docs](https://img.shields.io/badge/docs-latest-blue.svg)](https://guilhermegor.github.io/layouts-anbima/)
[![Linting](https://img.shields.io/badge/linting-ruff_%7C_codespell-blue)](https://github.com/astral-sh/ruff)
[![Mypy](https://img.shields.io/badge/type--checked-mypy-blue)](https://mypy-lang.org)
![Test Coverage](https://raw.githubusercontent.com/guilhermegor/layouts-anbima/badges/coverage.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)
![Open Issues](https://img.shields.io/github/issues/guilhermegor/layouts-anbima)
![Contributions Welcome](https://img.shields.io/badge/contributions-welcome-darkgreen.svg)

<!-- slug: overview -->
## Visão geral

Leitura do arquivo de posição da ANBIMA (XML 4.01 e 5.0) para um modelo único de posições, sem I/O

<!-- optional section: delete it when the project has no feature list -->
<!-- slug: features -->
## Funcionalidades

- As capacidades que importam para quem usa, uma por linha.

<!-- slug: documentation -->
## Documentação

O site de documentação fica em https://guilhermegor.github.io/layouts-anbima/. Para servi-lo localmente, rode `poetry run poe docs_serve`.

<!-- slug: getting-started -->
## Primeiros passos

O Python 3.11+ é o único pré-requisito; o `bin/venv.sh` instala o [Poetry](https://python-poetry.org/) quando ele estiver ausente.

<!-- slug: install -->
### Instalação

#### Como dependência

```bash
pip install layouts-anbima
poetry add layouts-anbima
```

Estes comandos funcionam depois que a primeira versão for publicada no PyPI.

#### Para desenvolver

```bash
git clone https://github.com/guilhermegor/layouts-anbima.git
cd layouts-anbima
bash bin/venv.sh
poetry run poe init
```

O `poe` vive dentro do virtualenv, então o `bin/venv.sh` o cria primeiro; em seguida o
`poetry run poe init` o executa sem ativar nada. Se o `poetry` não estiver no `PATH` (por exemplo
logo depois de o `bin/venv.sh` instalá-lo com `--user`), use `bash bin/poe_exec.sh init`, que
encontra o `poe` do venv sozinho. Atrás de um proxy com inspeção TLS e com `bin/corporate_ca.pem`
no lugar, rode o `init` por `bash bin/poe_exec.sh init`, para que o bundle de CAs seja usado nos downloads.

<!-- slug: usage -->
### Uso

Rode o projeto pelos pontos de entrada em `src/`; troque este parágrafo pelos comandos que as
pessoas usuárias executam primeiro.

<!-- slug: project-structure -->
## Estrutura do projeto

```text
layouts-anbima/
├── .github/        workflows, CODEOWNERS e template de PR
├── .specs/         specs de funcionalidades e trackers de backlog
├── bin/            scripts de gate e utilitários
├── docs/           documentação publicada
├── src/            código da aplicação
├── tests/
│   ├── unit/
│   └── integration/
├── pyproject.toml
└── poe_tasks.toml  pontos de entrada do task runner
```

<!-- slug: development -->
## Desenvolvimento

Depois do bootstrap descrito em Instalação, qualquer tarefa pode ser executada com
`poetry run poe <task>`; e `poetry run poe` sem tarefa lista todas elas.

```bash
poetry run poe unit_tests
poetry run poe integration_tests
```

Quando o deploy da documentação do primeiro release tiver criado a branch `gh-pages`, rode
`poetry run poe enable_pages` uma vez: até que essa branch exista, o `init` deixa o Pages intocado.

### `poetry run poe` ou `bash bin/poe_exec.sh`?

Os dois rodam a mesma tarefa do mesmo `poe` do venv. Use `poetry run poe`, o comando que a
comunidade conhece; o `bin/poe_exec.sh` cobre os casos em que ele não basta:

| Situação | `poetry run poe` | `bash bin/poe_exec.sh` |
|---|---|---|
| Máquina comum, `poetry` no `PATH` | funciona | funciona |
| `poetry` fora do `PATH` (ex.: recém-instalado com `--user` pelo `bin/venv.sh`) | falha: `poetry: command not found` | funciona: acha `.venv/bin/poe` (ou `.venv/Scripts/poe.exe` no Windows) sem o `poetry` |
| Rede corporativa com inspeção TLS (`bin/corporate_ca.pem` presente) | tarefas que baixam algo podem falhar com erro de certificado | funciona: monta o bundle de CAs e exporta `REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE`, `CURL_CA_BUNDLE` e `PIP_CERT` antes de rodar a tarefa |
| `poe` não instalado | erro genérico do Poetry | lista as formas de instalar (`bin/venv.sh`, `pipx`, plugin do Poetry) |

<!-- slug: public-api -->
## API pública

A superfície pública é o que o `__init__.py` do pacote lista em `__all__`; tudo o que está em
`_internal/` é privado.

<!-- slug: publishing -->
## Publicação

Os lançamentos saem dos workflows de release em `.github/workflows/`; a tag do git é a versão.

O caminho da 0.x até a 1.0.0, e o gate de lançamento que o protege, está em
[docs/releasing-1-0-0.md](docs/releasing-1-0-0.md).

<!-- slug: contributing -->
## Contribuindo

Veja o [CONTRIBUTING.md](CONTRIBUTING.md) para as regras de branch, commit e revisão.

<!-- slug: license -->
## Licença

Este projeto é licenciado sob MIT; veja [LICENSE](LICENSE).

<!-- slug: authors -->
## Autores

- guilhermegor — [GitHub](https://github.com/guilhermegor) | [LinkedIn](https://www.linkedin.com/in/guilhermegor)

<!-- slug: useful-links -->
## Links úteis

- [Repositório no GitHub](https://github.com/guilhermegor/layouts-anbima)
- [Issue Tracker](https://github.com/guilhermegor/layouts-anbima/issues)
- [Documentação](https://guilhermegor.github.io/layouts-anbima/)

---

<sub>Gerado a partir do template lib-minimal via [BlueprintX](https://github.com/guilhermegor/blueprintx). Foto do logo (bandeira do Brasil) por aboodi vesakaran via [Pexels](https://www.pexels.com/photo/13694827/), licença Pexels. Biblioteca não oficial, mantida pela comunidade. Sem afiliação com a ANBIMA nem endossada por ela.</sub>
<!-- disclaimers and credits go inside the sub tag above, never in the body: e.g. "Unofficial, community library. Not affiliated with or endorsed by ORG_NAME." and "Logo photo by AUTHOR on Pexels." -->

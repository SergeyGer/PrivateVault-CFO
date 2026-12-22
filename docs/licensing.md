# Licensing and third-party notices

Status: release-candidate documentation (`v1.0.0-rc.1`, snapshot 2026-12-22).
This is a practical inventory and review checklist, not legal advice. Confirm
all terms against the exact versions and artifacts you distribute, especially
before publishing images or a hosted demo.

## 1. Project licences

| Material | Licence | Where stated |
| --- | --- | --- |
| Original source code, tests, policies, schemas, workflows, infrastructure, documentation and UI | **Apache License 2.0** | [LICENSE](../LICENSE); `pyproject.toml` (`Apache-2.0`); this file |
| Generated synthetic corpus `corpus_v1` (data files under `datasets/synthetic/corpus_v1/`) | **CC0 1.0 Universal** | `datasets/synthetic/corpus_v1/README.md`, corpus manifest provenance |
| Third-party packages, container base images, Tesseract, PostgreSQL, Qdrant, React/Vite, n8n | Their own licences | Not relicensed by this project |
| Public market data | Provider terms (ECB reference rates when that provider is enabled; fixture data is synthetic) | `datasets/synthetic/corpus_v1/market/` and provider terms |

The synthetic corpus contains fictitious names, bank details, merchant history
and identifiers (including deliberate canaries) generated from the deterministic
generator. It contains no scraped, real or licensed third-party financial data.
The generator source is part of the Apache-2.0 project; the emitted data is
released under CC0-1.0 as stated in its README. There is no separate SPDX
`LICENSES/CC0-1.0.txt` file in the repository at this snapshot; see the release
checklist below.

The optional benchmark outputs, mock fixtures and dev-mock data are synthetic.
UI screenshots were produced from that data and the dev mock; they are part of
the documentation under the project licence, not evidence of live behaviour.

## 2. n8n (Sustainable Use License)

n8n is a separate self-hosted orchestration project used through the
`n8nio/n8n` container image. It is **not** distributed in this repository and
is **not** licensed under the Apache License. It uses the **n8n Sustainable
Use License** (sometimes described as "fair-code"), which is source-available
but not OSI-approved open source. In broad terms the licence permits free use
and modification for internal business or personal purposes, subject to
restrictions on offering n8n as a service, resale, or circumventing the
licence; other uses may require a commercial licence from n8n GmbH. The exact
terms, including which "internal" uses are permitted and current commercial
options, are set by n8n and may change — verify them for your use case:

* Official starting point: <https://docs.n8n.io/sustainable-use-license/>
* The Docker image tag is now pinned (`n8nio/n8n:3.7.4`) in
  `docker-compose.yml`; it is not digest-pinned, so pin the resolved digest
  for reproducible distribution. Check the licence shipped with that image.

This project ships only its own sanitized workflow JSON exports under
`workflows/n8n/` (Apache-2.0 project material) and communicates with n8n over
its API. It does not grant any rights to n8n itself. The container has no
internet route in the reference Compose topology; n8n's own telemetry/version
checks/templates are disabled in configuration.

## 3. Dependency inventory guidance

A complete software bill of materials (SBOM) and full licence texts must be
generated for a release. Do not treat the table below as exhaustive; package
versions in `pyproject.toml` are ranges, there is no Python lockfile at this
snapshot, and the installed versions in a developer environment may differ.
Generate and review a lockfile plus SBOM before distributing images.

### 3.1 Python runtime dependencies (installed development environment, 2026-12-22)

| Package | Version observed | Licence observed | Notes |
| --- | --- | --- | --- |
| fastapi | 0.168.4 | MIT | |
| starlette | 1.11.2 | BSD-3-Clause | |
| uvicorn | 0.58.0 | BSD-3-Clause | |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | MIT | |
| sqlalchemy | 2.1.10 | MIT | Requires review of installed version; SQLAlchemy 2.x typically MIT. |
| psycopg / psycopg-binary | 3.3.10 | LGPL-3.0-only | Dynamic use in the project; review LGPL obligations for container distribution. |
| httpx | 0.29.0 | BSD-3-Clause | |
| PyYAML | 6.0.5 | MIT | |
| jsonschema | 4.26.0 | MIT | |
| python-multipart | 0.0.37 | Apache-2.0 | |
| **PyMuPDF** | 2.3 | **AGPL-3.0 or commercial** | **Distribution/redistribution risk.** An Apache-2.0 combined work containing PyMuPDF needs AGPL compliance or a commercial licence. Consider a permissively licensed PDF text library or document the AGPL compliance path. Review before shipping images. |
| reportlab | 5.2.0 | BSD (ReportLab) | Used for synthetic PDF generation. |
| Pillow | 13.0.0 | MIT-CMU | |
| qdrant-client | 1.21.0 | Apache-2.0 | |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | |
| pytesseract | 0.3.13 | Apache-2.0 | |
| numpy | 2.5.5 | BSD-3-Clause and other permissive components | |
| pytest | 9.2.0 | MIT | Development only |
| hypothesis | 6.177.3 | MPL-2.0 | Development only |
| ruff | 0.17.8 | MIT | Development only |
| mypy | 2.5.0 | MIT | Development only |

Optional extras in `pyproject.toml` (`statsmodels`, `fastembed`,
`presidio-analyzer`, `spacy`, `pip-audit`, `playwright`) were not installed in
the reference environment used for this snapshot. Their licences and model
terms must be verified before enabling them. In particular:

* `statsmodels` (usually BSD-3-Clause) is an optional forecast model.
* `fastembed` pulls ONNX model weights with their own model licences.
* Presidio/spaCy NLP models have their own model licences.
* Playwright browsers are downloaded under their own licences.
* Tesseract OCR (`tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-deu`) is
  a system package (Apache-2.0) installed in images and must be included in
  image-level notices/SBOM.

### 3.2 Frontend and test dependencies

| Package | Version observed | Licence |
| --- | --- | --- |
| react / react-dom | 19.3.1 | MIT |
| vite | 7.3.8 | MIT |
| typescript | 5.9.3 | Apache-2.0 |
| @vitejs/plugin-react | 5.2.0 | MIT |
| @playwright/test (tests/e2e) | 1.66.1 | Apache-2.0 |

Node base images (`node:22-alpine`) and runtime base images
(`python:3.12-slim`, `postgres:16-alpine`, `qdrant/qdrant`, `n8nio/n8n`) are
third-party images with their own licences and notices. The repository does not
include their source. Pin them by digest for a release.

### 3.3 Providers and models

* **DeepSeek** is an opt-in external API (`policies/*.yaml` destination
  `deepseek`). API terms, data-processing terms, pricing and model behaviour
  are set by the provider and must be reviewed before enabling live calls. The
  project does not redistribute provider models.
* **Ollama / Qwen / nomic-embed-text / fastembed models** are optional local
  models. Model weights are not included in this repository; their licences
  (including model-specific terms) must be verified before distribution or
  production use. The default hashing embedding uses no model weights.
* **ECB reference rates** are public data; check the ECB's usage terms if you
  enable the `ecb` provider.

## 4. Release checklist

1. Add `LICENSE` (Apache-2.0) and `NOTICE` to distributions; retain copyright
   and attribution notices.
2. Include the CC0-1.0 statement (or a `LICENSES/CC0-1.0.txt` file) with the
   synthetic corpus. The current README states CC0-1.0 but the corpus has no
   standalone licence file.
3. Resolve the PyMuPDF AGPL/commercial question before publishing images that
   include it. Also confirm psycopg LGPL and all transitive notices.
4. Digest-pin n8n, Qdrant, PostgreSQL, Node and Python images (n8n/Qdrant
   currently use tags); include the n8n Sustainable Use License notice and
   verify your hosting/use case.
5. Generate an SBOM and licence report for Python/Node dependencies; include
   the Tesseract system package.
6. Add provider/model terms for any live or local-model configuration that is
   enabled in the distributed artifact.
7. Do not include real data, real API keys, `.env`, local data volumes,
   screencast voices or third-party trademarks without permission.

## 5. Known gaps in this snapshot

* No generated SBOM, licence scan or Python lockfile is committed.
* No complete third-party notice file; `NOTICE` is a summary.
* The PyMuPDF AGPL/commercial conflict is unresolved.
* The n8n image is tag-pinned, not digest-pinned; its licence is not OSI
  open source.
* The synthetic corpus lacks a standalone CC0 licence file.
* No legal review or sign-off has been recorded.

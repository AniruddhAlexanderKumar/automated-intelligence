# Licensing
Engineering summary, not legal advice.

| Component | Licence | Use |
|---|---|---|
| Docling, docling-core, docling-ibm-models, docling-parse | MIT | unmodified dependency |
| Paperless-ngx | GPL-3.0 | **not used**; no code copied, not bundled |
| PyTorch / torchvision | BSD-style and others | dependency |
| transformers, RapidOCR | Apache-2.0 | dependency |
| onnxruntime, FastAPI, SQLAlchemy, Alembic, openpyxl, argon2-cffi | MIT | dependency |
| psycopg | **LGPL-3.0** | dynamically imported, unmodified |
| certifi, tqdm | MPL-2.0 (tqdm also MIT) | unmodified |
| pypdfium2 (PDFium) | BSD-3 / Apache-2.0 | dependency |
| uvicorn, httpx, psutil | BSD-3 | dependency |
| React, Vite, Tailwind CSS | MIT | frontend |
| TypeScript, Playwright | Apache-2.0 | tooling |

Obligations: keep licence texts and notices when distributing images (pip/npm metadata is retained in the
image). If you distribute the software, meet LGPL replacement requirements for psycopg. Running it as SaaS does
not distribute the server code, but the browser bundle is distributed (MIT notices apply).

**Model weights** (Docling layout and table models from Hugging Face, PaddleOCR-derived RapidOCR models) are
downloaded at build time and have their own terms. Review each model card before commercial launch; this has
not been done. Transitive dependencies have not all been reviewed individually.

**This repository has no LICENSE file.** It is public, so others can read it but have no licence to reuse it.
Make it private if the product is meant to be proprietary.

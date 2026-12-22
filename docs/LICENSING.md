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

## Model weights (licensed separately from the code)
Checked on the model cards on 2026-12-22:

| Model | Licence | Notes |
|---|---|---|
| docling-project/docling-layout-heron | Apache-2.0 | page layout |
| docling-project/docling-models (TableFormer) | CDLA-Permissive-2.0 and Apache-2.0 | table structure |
| PP-OCRv6 det/rec, ch_ppocr_mobile_v2.0 cls (ONNX, shipped in `rapidocr`) | Apache-2.0 per RapidOCR; copyright Baidu / PaddleOCR | OCR |

These permit commercial SaaS use. If you distribute an image containing them, include the licence texts and
attribution (the image does not yet carry a collected NOTICE file; add one). Training-data rights behind the
models were not reviewed. Transitive dependencies were not all reviewed individually.

## Open questions for a lawyer
- Terms of service, privacy notice, DPDP Act duties, data-processing terms with customers.
- Right to use the names "Automated by Aᴷ" / "Automated Intelligence" (no trademark search done).
- Choice of licence (or private repository) for this code.

**This repository has no LICENSE file.** It is public, so others can read it but have no licence to reuse it.
Make it private if the product is meant to be proprietary.

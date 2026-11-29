# Docling — NEEL evaluation record

- Upstream: https://github.com/docling-project/docling
- Pinned commit: `01f7db4097b6050e691898d6656b537cbf627540`
- Commit signature: verified by GitHub at time of review.
- License reviewed: MIT (retain copyright and license notice).
- Default branch: `main`; repository size reported by GitHub: 514805 KB (approximate repository-size metric; large repository).
- README describes parsing for PDF, DOCX, PPTX, XLSX, HTML, EPUB, images, audio and other formats; advanced PDF layout, reading order, table structure, formulas, and local/air-gapped execution.
- Import method: Git submodule; upstream source remains in its own repository.
- Candidate purpose: document ingestion and structured extraction for NEEL's engineering reports, drawings-as-documents, tables, specifications, and technical references.
- NEEL decision: evaluation only. Compare with PaddleOCR and LlamaIndex; Docling is a document conversion/parsing layer, not a complete OCR, memory, or RAG system.
- Local/offline: README states local execution is supported, but models and dependencies may need downloading first; verify offline setup and model availability before adoption.
- Persian requirement: no Persian accuracy is assumed. Benchmark Persian/Arabic-script text, RTL order, mixed English/Persian tables, scanned PDFs, dimensions, symbols, and formula preservation.
- Resource note: large Python project with ML dependencies; do not assume it can run efficiently on the user's Android phone. Evaluate on a separate worker/host with measured RAM, CPU, and storage.
- Security: parse untrusted files only in restricted workers with path isolation, size/type limits, timeouts, and no outbound network by default.
- Status: pinned only; not installed, executed, configured, or connected to NEEL Core.
- Next checks: run a Persian engineering-document benchmark, compare OCR/layout output, measure CPU/RAM, and implement a narrow adapter only if it outperforms simpler components.

To fetch the pinned source in a local clone:
`git submodule update --init --recursive third_party/docling`

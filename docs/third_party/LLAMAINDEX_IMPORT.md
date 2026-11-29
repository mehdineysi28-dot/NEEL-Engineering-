# LlamaIndex — NEEL evaluation record

- Upstream: https://github.com/run-llama/llama_index
- Pinned commit: `40d4f79eb9d8f68430692d0cc156483ca2d7f4f6`
- License reviewed: MIT (retain copyright and license notice)
- Upstream default branch: `main`
- Repository size reported by GitHub: 547843 KB (approximate GitHub repository-size metric; large monorepo)
- README describes LlamaIndex as an open-source framework for agentic applications, document parsing/extraction, indexing, retrieval-augmented generation, and integrations with model and vector-store providers.
- Import method: Git submodule; upstream source remains in its own repository.
- Candidate purpose: document ingestion, chunking/indexing, retrieval, and RAG adapters for NEEL's engineering knowledge base and project documents.
- NEEL decision: evaluation only. Do not treat LlamaIndex as NEEL's memory or orchestration core; compare overlap with existing retrieval components and Qdrant before selecting adapters.
- Provider/cost note: some optional parsing/integration paths may use hosted services. NEEL must default to local/open components and must not configure paid services, API keys, or cloud providers without explicit owner approval.
- Resource/offline note: Python framework with many optional integrations; the repository is large and not an Android-native runtime. Select only required packages after dependency and device/server resource review.
- Persian note: benchmark Persian and mixed Persian/English engineering documents, right-to-left text, tables, scanned PDFs, and OCR outputs before adoption; do not assume Persian quality from general RAG support.
- Security note: process untrusted PDFs and documents in a restricted worker; enforce file-size/type limits, path isolation, parser timeouts, and safe handling of extracted text. No external telemetry or remote parsing by default.
- Status: pinned only; not installed, executed, configured, or connected to NEEL Core.
- Next checks: compare with Docling for parsing, Qdrant for vector storage, define local embeddings, test retrieval quality, and implement a narrow adapter with regression tests.

To fetch the pinned source in a local clone:
`git submodule update --init --recursive third_party/llama_index`

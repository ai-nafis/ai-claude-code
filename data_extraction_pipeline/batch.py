"""Batch processing strategy using the Message Batches API pattern.

Provides BatchJob, BatchResult, and BatchProcessor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional
import time
import uuid


@dataclass
class BatchJob:
    """A single document submission within a batch."""

    custom_id: str
    document_text: str
    document_id: str
    attempt: int = 1
    modified: bool = False
    modification_reason: Optional[str] = None


@dataclass
class BatchResult:
    """Outcome of a batch job."""

    custom_id: str
    document_id: str
    success: bool
    extraction: Optional[Any] = None
    error: Optional[str] = None
    processing_time_ms: float = 0.0
    attempt: int = 1
    attempt: int = 1


class BatchProcessor:
    """Processes a batch of documents with failure handling and SLA tracking.

    Parameters
    ----------
    extractor:
        A DocumentExtractor instance used to process each document.
    max_batch_size:
        Maximum number of documents per batch submission (default 100).
    max_retries_per_doc:
        Maximum times to resubmit a failed document.
    sla_seconds:
        Service-level agreement target for total batch processing time.
    chunk_size_chars:
        Documents longer than this are chunked before resubmission.
    """

    def __init__(
        self,
        extractor,
        max_batch_size: int = 100,
        max_retries_per_doc: int = 2,
        sla_seconds: float = 300.0,
        chunk_size_chars: int = 8000,
    ) -> None:
        self.extractor = extractor
        self.max_batch_size = max_batch_size
        self.max_retries_per_doc = max_retries_per_doc
        self.sla_seconds = sla_seconds
        self.chunk_size_chars = chunk_size_chars

        self.chunk_size_chars = chunk_size_chars

    def process_batch(
        self, documents: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Process a list of documents.

        Each document dict must have ``document_id`` and ``text`` keys.
        Returns a summary dict with per-document results and SLA analysis.
        """
        start = time.perf_counter()

        # Chunk oversized documents before submission.
        jobs: List[BatchJob] = []
        for doc in documents:
            doc_id = doc["document_id"]
            text = doc["text"]
            if len(text) > self.chunk_size_chars:
                jobs.extend(self._chunk_document(doc_id, text))
            else:
                jobs.append(
                    BatchJob(
                        custom_id=self._make_custom_id(doc_id, 1),
                        document_text=text,
                        document_id=doc_id,
                    )
                )

        # Process in batches of max_batch_size.
        results: List[BatchResult] = []
        failed: List[BatchJob] = []

        for i in range(0, len(jobs), self.max_batch_size):
            batch = jobs[i : i + self.max_batch_size]
            batch_results, batch_failed = self._submit_batch(batch)
            results.extend(batch_results)
            failed.extend(batch_failed)

        # Resubmit failed documents with modifications (chunking, etc.).
        retry_count = 0
        while failed and retry_count < self.max_retries_per_doc:
            retry_count += 1
            retry_jobs: List[BatchJob] = []
            for job in failed:
                if len(job.document_text) > self.chunk_size_chars // 2:
                    chunks = self._chunk_document(
                        job.document_id, job.document_text, prefix=f"retry{retry_count}_"
                    )
                    retry_jobs.extend(chunks)
                else:
                    job.attempt += 1
                    job.modified = True
                    job.modification_reason = f"resubmit_attempt_{retry_count}"
                    retry_jobs.append(job)

            failed = []
            for i in range(0, len(retry_jobs), self.max_batch_size):
                batch = retry_jobs[i : i + self.max_batch_size]
                batch_results, batch_failed = self._submit_batch(batch)
                results.extend(batch_results)
                failed.extend(batch_failed)

        total_time = time.perf_counter() - start
        sla_met = total_time <= self.sla_seconds

        per_doc = self._aggregate_by_document(results)

        return {
            "total_documents": len(documents),
            "total_jobs": len(jobs),
            "successful_documents": sum(1 for v in per_doc.values() if v["success"]),
            "failed_documents": sum(1 for v in per_doc.values() if not v["success"]),
            "routed_to_review": sum(1 for v in per_doc.values() if v["routed_to_review"]),
            "total_processing_time_seconds": total_time,
            "sla_seconds": self.sla_seconds,
            "sla_met": sla_met,
            "retry_count": retry_count,
            "results": per_doc,
        }

    @staticmethod
    def _make_custom_id(document_id: str, attempt: int) -> str:
        return f"{document_id}::attempt{attempt}::{uuid.uuid4().hex[:8]}"

    def _submit_batch(
        self, batch: List[BatchJob]
    ) -> tuple[List[BatchResult], List[BatchJob]]:
        """Submit one batch of jobs to the extractor.

        Returns (results, failed_jobs).
        """
        results: List[BatchResult] = []
        failed: List[BatchJob] = []

        for job in batch:
            job_start = time.perf_counter()
            try:
                extraction_result = self.extractor.extract(
                    job.document_text, job.document_id
                )
                elapsed_ms = (time.perf_counter() - job_start) * 1000.0

                if extraction_result.success:
                    results.append(
                        BatchResult(
                            custom_id=job.custom_id,
                            document_id=job.document_id,
                            success=True,
                            extraction=extraction_result.extraction,
                            processing_time_ms=elapsed_ms,
                            attempt=job.attempt,
                        )
                    )
                else:
                    results.append(
                        BatchResult(
                            custom_id=job.custom_id,
                            document_id=job.document_id,
                            success=False,
                            extraction=extraction_result.extraction,
                            error=(
                                extraction_result.review_reason
                                or "extraction did not resolve"
                            ),
                            processing_time_ms=elapsed_ms,
                            attempt=job.attempt,
                        )
                    )
                    failed.append(job)
            except Exception as exc:  # noqa: BLE001
                elapsed_ms = (time.perf_counter() - job_start) * 1000.0
                results.append(
                    BatchResult(
                        custom_id=job.custom_id,
                        document_id=job.document_id,
                        success=False,
                        error=str(exc),
                        processing_time_ms=elapsed_ms,
                        attempt=job.attempt,
                    )
                )
                failed.append(job)

        return results, failed

    @staticmethod
    def _chunk_document(
        document_id: str, text: str, prefix: str = ""
    ) -> List[BatchJob]:
        """Split an oversized document into chunks."""
        chunks: List[BatchJob] = []
        start = 0
        idx = 1
        while start < len(text):
            chunk = text[start : start + 8000]
            chunks.append(
                BatchJob(
                    custom_id=(
                        f"{prefix}{document_id}::chunk{idx}::"
                        f"{uuid.uuid4().hex[:8]}"
                    ),
                    document_text=chunk,
                    document_id=document_id,
                    attempt=1,
                    modified=True,
                    modification_reason="oversized_document_chunked",
                )
            )
            start += 8000
            idx += 1
        return chunks

    @staticmethod
    def _aggregate_by_document(
        results: List[BatchResult]
    ) -> Dict[str, Dict[str, Any]]:
        """Combine chunk results back into per-document summaries."""
        aggregated: Dict[str, Dict[str, Any]] = {}
        for r in results:
            doc_id = r.document_id
            if doc_id not in aggregated:
                aggregated[doc_id] = {
                    "document_id": doc_id,
                    "success": False,
                    "extraction": None,
                    "error": None,
                    "attempts": 0,
                    "routed_to_review": False,
                }
            entry = aggregated[doc_id]
            entry["attempts"] += 1
            if r.success and r.extraction is not None:
                entry["success"] = True
                entry["extraction"] = (
                    r.extraction.model_dump()
                    if hasattr(r.extraction, "model_dump")
                    else r.extraction
                )
            elif r.error:
                entry["error"] = r.error
        return aggregated


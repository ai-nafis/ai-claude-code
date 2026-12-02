"""Few-shot examples for structured document extraction.

Demonstrates extraction from documents with varied structural formats:
inline citations vs bibliographies, narrative vs tables, missing fields,
and the enum-with-other pattern.  Prepended as conversation messages before
each extraction request to improve handling of structural variety.
"""

from __future__ import annotations

from typing import Any, Dict, List


def _example(user_text: str, extraction: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {"role": "user", "content": user_text},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "fewshot_call",
                    "name": "extract_document_data",
                    "input": extraction,
                }
            ],
        },
    ]

INLINE_CITATION_EXAMPLE = _example(
    "Title: The Effect of Sleep on Memory\n"
    "Authors: A. Researcher, B. Scientist\n"
    "Date: 2023-06-10\n"
    "Recent work (Smith et al., 2022) has shown that sleep consolidation "
    "improves memory retention. Similarly, Jones (2021) found that napping "
    "benefits learning.",
    {
        "title": "The Effect of Sleep on Memory",
        "authors": ["A. Researcher", "B. Scientist"],
        "publication_date": "2023-06-10",
        "document_type": "research_paper",
        "document_type_detail": None,
        "key_findings": [
            "Sleep consolidation improves memory retention",
            "Napping benefits learning",
        ],
        "source_format": "inline_citation",
        "confidence_scores": {
            "title": 0.98,
            "authors": 0.97,
            "publication_date": 0.99,
            "document_type": 0.9,
            "source_format": 0.95,
            "confidence_scores": 0.9,
        },
    },
)

BIBLIOGRAPHY_EXAMPLE = _example(
    "Title: Annual Financial Report 2023\n"
    "Authors: Finance Team\n"
    "References\n"
    "----------\n"
    "1. Accounting Standards Board. (2022). GAAP Guidelines.\n"
    "2. International Financial Reporting Standards. (2023). IFRS Summary.\n",
    {
        "title": "Annual Financial Report 2023",
        "authors": ["Finance Team"],
        "publication_date": None,
        "document_type": "report",
        "document_type_detail": None,
        "key_findings": None,
        "source_format": "bibliography",
        "confidence_scores": {
            "title": 0.95,
            "authors": 0.9,
            "document_type": 0.85,
            "source_format": 0.9,
            "confidence_scores": 0.85,
        },
    },
)

NARRATIVE_EXAMPLE = _example(
    "Title: Service Agreement\n"
    "Parties: Acme Corp and vendor\n"
    "This agreement outlines the terms of service between the parties. "
    "The term is twelve months. Payment is due net-30.",
    {
        "title": "Service Agreement",
        "authors": ["Acme Corp", "vendor"],
        "publication_date": None,
        "document_type": "contract",
        "document_type_detail": None,
        "key_findings": None,
        "source_format": "narrative",
        "confidence_scores": {
            "title": 0.9,
            "authors": 0.8,
            "document_type": 0.9,
            "source_format": 0.85,
            "confidence_scores": 0.85,
        },
    },
)

TABLE_EXAMPLE = _example(
    "Title: Q3 Sales Summary\n"
    "Authors: Sales Department\n"
    "| Region | Revenue | Units |\n"
    "|--------|---------|-------|\n"
    "| North  | 100000  | 500   |\n"
    "| South  | 85000   | 420   |\n",
    {
        "title": "Q3 Sales Summary",
        "authors": ["Sales Department"],
        "publication_date": None,
        "document_type": "report",
        "document_type_detail": None,
        "key_findings": None,
        "source_format": "table",
        "confidence_scores": {
            "title": 0.92,
            "authors": 0.88,
            "document_type": 0.8,
            "source_format": 0.95,
            "confidence_scores": 0.85,
        },
    },
)

MISSING_FIELDS_EXAMPLE = _example(
    "Title: Untitled Memo\n"
    "This memo records a decision without authorship or date information.\n",
    {
        "title": "Untitled Memo",
        "authors": [],
        "publication_date": None,
        "document_type": "report",
        "document_type_detail": None,
        "key_findings": None,
        "source_format": "narrative",
        "confidence_scores": {
            "title": 0.7,
            "authors": 0.0,
            "publication_date": 0.0,
            "document_type": 0.6,
            "source_format": 0.7,
            "confidence_scores": 0.65,
        },
    },
)

OTHER_TYPE_EXAMPLE = _example(
    "Title: Whitepaper on Blockchain\n"
    "Authors: Crypto Lab\n"
    "A technical overview of distributed ledger technology.\n",
    {
        "title": "Whitepaper on Blockchain",
        "authors": ["Crypto Lab"],
        "publication_date": None,
        "document_type": "other",
        "document_type_detail": "whitepaper",
        "key_findings": None,
        "source_format": "narrative",
        "confidence_scores": {
            "title": 0.9,
            "authors": 0.9,
            "document_type": 0.7,
            "document_type_detail": 0.8,
            "source_format": 0.8,
            "confidence_scores": 0.8,
        },
    },
)


FEW_SHOT_EXAMPLES: List[Dict[str, Any]] = []
for example in (
    INLINE_CITATION_EXAMPLE,
    BIBLIOGRAPHY_EXAMPLE,
    NARRATIVE_EXAMPLE,
    TABLE_EXAMPLE,
    MISSING_FIELDS_EXAMPLE,
    OTHER_TYPE_EXAMPLE,
):
    FEW_SHOT_EXAMPLES.extend(example)

__all__ = [
    "FEW_SHOT_EXAMPLES",
    "INLINE_CITATION_EXAMPLE",
    "BIBLIOGRAPHY_EXAMPLE",
    "NARRATIVE_EXAMPLE",
    "TABLE_EXAMPLE",
    "MISSING_FIELDS_EXAMPLE",
    "OTHER_TYPE_EXAMPLE",
]


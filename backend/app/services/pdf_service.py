"""PDF extraction service using PyMuPDF (fitz) with page-level granularity."""

from pathlib import Path
from typing import Dict, List, Optional
import fitz  # PyMuPDF
from backend.app.core.logging import logger


class PDFPageText:
    def __init__(self, page_number: int, text: str):
        self.page_number = page_number
        self.text = text


class PDFService:
    @staticmethod
    def extract_text_pages(file_path: Path) -> List[PDFPageText]:
        """Extract text from PDF file page-by-page, preserving page numbering."""
        pages_content: List[PDFPageText] = []
        try:
            doc = fitz.open(str(file_path))
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                text = page.get_text("text").strip()
                # Even if page text is minimal, record page so index reflects real PDF page
                pages_content.append(PDFPageText(page_number=page_idx + 1, text=text))
            doc.close()
            logger.info(f"Extracted {len(pages_content)} pages from PDF '{file_path.name}'.")
            return pages_content
        except Exception as e:
            logger.error(f"Error extracting PDF text from {file_path}: {e}")
            raise ValueError(f"Failed to extract PDF document: {str(e)}")

    @staticmethod
    def get_page_count(file_path: Path) -> int:
        """Get the total page count of a PDF file."""
        try:
            doc = fitz.open(str(file_path))
            count = len(doc)
            doc.close()
            return count
        except Exception:
            return 0

"""DOCX extraction service using python-docx with section and heading preservation."""

from pathlib import Path
from typing import List, Optional
import docx
from backend.app.core.logging import logger


class DOCXSectionText:
    def __init__(self, section_title: str, text: str, estimated_page: int = 1):
        self.section_title = section_title
        self.text = text
        self.estimated_page = estimated_page


class DOCXService:
    @staticmethod
    def extract_sections(file_path: Path) -> List[DOCXSectionText]:
        """Extract text from DOCX file, preserving headings, sections, and tables."""
        sections: List[DOCXSectionText] = []
        try:
            doc = docx.Document(str(file_path))
            current_title = "Document Overview"
            current_paragraphs: List[str] = []
            page_estimate = 1
            words_in_page = 0

            for para in doc.paragraphs:
                text = para.text.strip()
                if not text:
                    continue

                # Check if paragraph is a heading
                style_name = para.style.name.lower() if para.style and para.style.name else ""
                if "heading" in style_name or para.style.name.startswith("Title"):
                    # Save current section if it has content
                    if current_paragraphs:
                        section_text = "\n\n".join(current_paragraphs)
                        sections.append(
                            DOCXSectionText(
                                section_title=current_title,
                                text=section_text,
                                estimated_page=page_estimate,
                            )
                        )
                        current_paragraphs = []
                    current_title = text
                else:
                    current_paragraphs.append(text)
                    words_in_page += len(text.split())
                    if words_in_page > 400:  # rough estimate for page boundary in docx
                        page_estimate += 1
                        words_in_page = 0

            # Also extract tables
            for table in doc.tables:
                table_lines = []
                for row in table.rows:
                    row_data = [cell.text.strip() for cell in row.cells]
                    table_lines.append(" | ".join(row_data))
                if table_lines:
                    current_paragraphs.append("\n[Table Data]\n" + "\n".join(table_lines))

            if current_paragraphs:
                section_text = "\n\n".join(current_paragraphs)
                sections.append(
                    DOCXSectionText(
                        section_title=current_title,
                        text=section_text,
                        estimated_page=page_estimate,
                    )
                )

            logger.info(f"Extracted {len(sections)} sections from DOCX '{file_path.name}'.")
            return sections
        except Exception as e:
            logger.error(f"Error extracting DOCX text from {file_path}: {e}")
            raise ValueError(f"Failed to extract DOCX document: {str(e)}")

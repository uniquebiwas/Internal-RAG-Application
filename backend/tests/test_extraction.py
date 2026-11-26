"""Document Text Extraction tests for PDF (PyMuPDF) and DOCX (python-docx)."""

import tempfile
from pathlib import Path
import docx
import fitz  # PyMuPDF
from backend.app.services.docx_service import DOCXService
from backend.app.services.pdf_service import PDFService


def test_pdf_text_extraction():
    # Generate temporary PDF with 2 distinct pages
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        pdf_path = Path(f.name)

    try:
        doc = fitz.open()
        p1 = doc.new_page()
        p1.insert_text((50, 72), "Company Database Backup Policy. Backup frequency is every 24 hours.")
        p2 = doc.new_page()
        p2.insert_text((50, 72), "Disaster recovery failover procedures occur within 15 minutes.")
        doc.save(str(pdf_path))
        doc.close()

        pages = PDFService.extract_text_pages(pdf_path)
        assert len(pages) == 2
        assert pages[0].page_number == 1
        assert "Database Backup Policy" in pages[0].text
        assert pages[1].page_number == 2
        assert "Disaster recovery" in pages[1].text
    finally:
        if pdf_path.exists():
            pdf_path.unlink()


def test_docx_text_extraction():
    # Generate temporary DOCX with headings and paragraphs
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as f:
        docx_path = Path(f.name)

    try:
        doc = docx.Document()
        doc.add_heading("Employee Onboarding Policy", level=1)
        doc.add_paragraph("New team members must complete cybersecurity compliance on day 1.")
        doc.add_heading("Deployment Checklist", level=1)
        doc.add_paragraph("Deployments require a verified pull request and two approvals.")
        doc.save(str(docx_path))

        sections = DOCXService.extract_sections(docx_path)
        assert len(sections) >= 2
        titles = [s.section_title for s in sections]
        assert "Employee Onboarding Policy" in titles
        assert "Deployment Checklist" in titles
    finally:
        if docx_path.exists():
            docx_path.unlink()

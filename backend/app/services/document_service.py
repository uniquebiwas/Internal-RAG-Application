"""Document lifecycle service managing uploads, extraction, chunking, and indexing."""

from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Optional, Tuple
from fastapi import UploadFile
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.logging import logger
from backend.app.models.document import Document, DocumentChunk, IngestionJob
from backend.app.models.user import User
from backend.app.services.chunking_service import ChunkingService
from backend.app.services.docx_service import DOCXService
from backend.app.services.embedding_service import EmbeddingService
from backend.app.services.pdf_service import PDFService
from backend.app.services.storage_service import storage_service


class DocumentService:
    @staticmethod
    def process_document_ingestion(
        db: Session,
        document_id: int,
        organization_id: Optional[int] = None,
    ) -> bool:
        """Run the complete ingestion pipeline: Extraction -> Chunking -> Embeddings -> Storage."""
        doc_query = db.query(Document).filter(Document.id == document_id)
        if organization_id is not None:
            doc_query = doc_query.filter(Document.organization_id == organization_id)
        doc = doc_query.first()
        if not doc:
            logger.error(f"Cannot process ingestion: Document {document_id} not found.")
            return False

        job = (
            db.query(IngestionJob)
            .filter(IngestionJob.document_id == document_id)
            .order_by(IngestionJob.created_at.desc())
            .first()
        )
        if not job:
            job = IngestionJob(document_id=document_id, status="processing", stage="starting")
            db.add(job)
            db.commit()
            db.refresh(job)

        doc.status = "processing"
        job.status = "processing"
        job.stage = "extraction"
        job.progress_percent = 10
        db.commit()

        try:
            file_path = storage_service.get_file_path(doc.file_path)

            # Step 1: Extraction
            chunk_items = []
            page_count = 0

            if doc.file_type == "pdf":
                pages = PDFService.extract_text_pages(file_path)
                page_count = len(pages)
                chunker = ChunkingService()
                chunk_idx = 0
                for p in pages:
                    if p.text:
                        page_chunks = chunker.chunk_text(
                            text=p.text,
                            page_number=p.page_number,
                            section_title=None,
                            start_index=chunk_idx,
                        )
                        chunk_items.extend(page_chunks)
                        chunk_idx += len(page_chunks)

            elif doc.file_type == "docx":
                sections = DOCXService.extract_sections(file_path)
                chunker = ChunkingService()
                chunk_idx = 0
                max_page = 1
                for s in sections:
                    if s.text:
                        sec_chunks = chunker.chunk_text(
                            text=s.text,
                            page_number=s.estimated_page,
                            section_title=s.section_title,
                            start_index=chunk_idx,
                        )
                        chunk_items.extend(sec_chunks)
                        chunk_idx += len(sec_chunks)
                        if s.estimated_page > max_page:
                            max_page = s.estimated_page
                page_count = max_page

            if not chunk_items:
                raise ValueError("No extractable text found in the document.")

            doc.page_count = page_count
            job.stage = "embedding"
            job.progress_percent = 45
            db.commit()

            # Step 2: Embedding Generation
            embedder = EmbeddingService()
            texts_to_embed = [item.content for item in chunk_items]
            embeddings = embedder.embed_texts(texts_to_embed)

            job.stage = "indexing"
            job.progress_percent = 80
            db.commit()

            # Step 3: Delete any previous chunks for clean re-indexing
            db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()

            # Step 4: Persist Chunks and Vectors
            for item, emb in zip(chunk_items, embeddings):
                chunk = DocumentChunk(
                    document_id=doc.id,
                    chunk_index=item.chunk_index,
                    content=item.content,
                    page_number=item.page_number,
                    section_title=item.section_title,
                    token_count=item.token_count,
                    embedding=emb,
                )
                db.add(chunk)

            # Step 5: Mark Completed
            now = datetime.now(timezone.utc)
            doc.chunk_count = len(chunk_items)
            doc.status = "indexed"
            doc.error_message = None
            doc.indexed_at = now

            job.status = "completed"
            job.stage = "indexed"
            job.progress_percent = 100
            job.logs = f"Successfully indexed {len(chunk_items)} chunks across {page_count} pages."
            db.commit()
            logger.info(f"Document {doc.id} ({doc.title}) indexed successfully with {len(chunk_items)} chunks.")
            return True

        except Exception as e:
            db.rollback()
            err_msg = str(e)
            logger.error(f"Ingestion pipeline failed for document {doc.id}: {err_msg}")
            doc.status = "failed"
            doc.error_message = err_msg
            job.status = "failed"
            job.error_message = err_msg
            job.logs = f"Ingestion error: {err_msg}"
            db.commit()
            return False

    @staticmethod
    def upload_document(
        db: Session,
        file: UploadFile,
        user: User,
        title: Optional[str] = None,
    ) -> Tuple[Document, IngestionJob]:
        """Validate, store, and initialize ingestion for a document."""
        # 1. Validate file extension
        filename = file.filename or "document.pdf"
        ext = Path(filename).suffix.lower()
        if ext not in [".pdf", ".docx"]:
            raise ValueError(f"Unsupported file format: {ext}. Only PDF and DOCX documents are supported.")

        doc_type = "pdf" if ext == ".pdf" else "docx"

        # 2. Save file via Storage Service
        stored_path, checksum, file_size = storage_service.save_file(file.file, filename)

        # Validate max size
        if file_size > settings.max_file_size_bytes:
            storage_service.delete_file(stored_path)
            raise ValueError(f"File size ({file_size / (1024*1024):.1f} MB) exceeds maximum allowed {settings.MAX_FILE_SIZE_MB} MB.")

        # 3. Duplicate detection
        existing_doc = (
            db.query(Document)
            .filter(
                Document.organization_id == user.organization_id,
                Document.checksum == checksum,
            )
            .first()
        )
        if existing_doc:
            storage_service.delete_file(stored_path)
            raise ValueError(f"Duplicate document detected: '{existing_doc.title}' already uploaded with identical content.")

        # 4. Create Document record
        doc = Document(
            organization_id=user.organization_id,
            title=title or Path(filename).stem,
            filename=filename,
            file_type=doc_type,
            file_size=file_size,
            file_path=stored_path,
            checksum=checksum,
            status="pending",
            uploaded_by_id=user.id,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        # 5. Create initial Ingestion Job
        job = IngestionJob(
            document_id=doc.id,
            status="pending",
            stage="queued",
            progress_percent=0,
            logs="Document queued for ingestion.",
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        return doc, job

    @staticmethod
    def delete_document(db: Session, document_id: int) -> bool:
        """Completely delete document, chunks, citations, permissions, and raw file."""
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            return False

        storage_service.delete_file(doc.file_path)
        db.delete(doc)
        db.commit()
        return True

    @staticmethod
    def reindex_document(db: Session, document_id: int) -> IngestionJob:
        """Reset and restart document ingestion."""
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            raise ValueError("Document not found.")

        doc.status = "reindexing"
        job = IngestionJob(
            document_id=doc.id,
            status="pending",
            stage="reindex_queued",
            progress_percent=0,
            logs="Re-indexing queued.",
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

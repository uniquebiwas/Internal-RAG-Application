"""Document chunking service supporting configurable token size and overlap."""

import re
from typing import Any, Dict, List, Optional
from backend.app.core.config import settings
from backend.app.core.logging import logger


class ChunkItem:
    def __init__(
        self,
        chunk_index: int,
        content: str,
        page_number: Optional[int] = None,
        section_title: Optional[str] = None,
        token_count: int = 0,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.chunk_index = chunk_index
        self.content = content
        self.page_number = page_number
        self.section_title = section_title
        self.token_count = token_count
        self.metadata = metadata or {}


def estimate_token_count(text: str) -> int:
    """Rough estimation of token count (~4 characters per token)."""
    if not text:
        return 0
    # Words + punctuation is approximately ~ 1.3 words per token
    return max(1, int(len(text) / 4))


class ChunkingService:
    def __init__(
        self,
        chunk_size_tokens: Optional[int] = None,
        chunk_overlap_tokens: Optional[int] = None,
    ):
        self.chunk_size_tokens = chunk_size_tokens or settings.CHUNK_SIZE_TOKENS
        self.chunk_overlap_tokens = chunk_overlap_tokens or settings.CHUNK_OVERLAP_TOKENS

        # Approximate characters
        self.chunk_char_size = self.chunk_size_tokens * 4
        self.chunk_char_overlap = self.chunk_overlap_tokens * 4

    def chunk_text(
        self,
        text: str,
        page_number: Optional[int] = None,
        section_title: Optional[str] = None,
        start_index: int = 0,
    ) -> List[ChunkItem]:
        """Split a continuous block of text into overlapping semantic chunks."""
        text = text.strip()
        if not text:
            return []

        # If text is smaller than chunk size, return single chunk
        if len(text) <= self.chunk_char_size:
            return [
                ChunkItem(
                    chunk_index=start_index,
                    content=text,
                    page_number=page_number,
                    section_title=section_title,
                    token_count=estimate_token_count(text),
                )
            ]

        chunks: List[ChunkItem] = []
        # Recursive split by paragraphs, then sentences
        paragraphs = re.split(r"(\n\n+)", text)
        current_chunk_parts: List[str] = []
        current_length = 0
        idx = start_index

        for part in paragraphs:
            part_len = len(part)
            if current_length + part_len <= self.chunk_char_size:
                current_chunk_parts.append(part)
                current_length += part_len
            else:
                # Flush current chunk if non-empty
                if current_chunk_parts:
                    chunk_str = "".join(current_chunk_parts).strip()
                    if chunk_str:
                        chunks.append(
                            ChunkItem(
                                chunk_index=idx,
                                content=chunk_str,
                                page_number=page_number,
                                section_title=section_title,
                                token_count=estimate_token_count(chunk_str),
                            )
                        )
                        idx += 1

                    # Retain overlap for next chunk
                    overlap_str = chunk_str[-self.chunk_char_overlap:] if len(chunk_str) > self.chunk_char_overlap else ""
                    current_chunk_parts = [overlap_str, part] if overlap_str else [part]
                    current_length = sum(len(p) for p in current_chunk_parts)
                else:
                    # Single paragraph is larger than chunk_char_size, split by sentences
                    sentences = re.split(r"([.!?]\s+)", part)
                    for sent in sentences:
                        if current_length + len(sent) <= self.chunk_char_size:
                            current_chunk_parts.append(sent)
                            current_length += len(sent)
                        else:
                            if current_chunk_parts:
                                chunk_str = "".join(current_chunk_parts).strip()
                                if chunk_str:
                                    chunks.append(
                                        ChunkItem(
                                            chunk_index=idx,
                                            content=chunk_str,
                                            page_number=page_number,
                                            section_title=section_title,
                                            token_count=estimate_token_count(chunk_str),
                                        )
                                    )
                                    idx += 1
                            current_chunk_parts = [sent]
                            current_length = len(sent)

        # Remaining part
        if current_chunk_parts:
            chunk_str = "".join(current_chunk_parts).strip()
            if chunk_str:
                chunks.append(
                    ChunkItem(
                        chunk_index=idx,
                        content=chunk_str,
                        page_number=page_number,
                        section_title=section_title,
                        token_count=estimate_token_count(chunk_str),
                    )
                )

        return chunks

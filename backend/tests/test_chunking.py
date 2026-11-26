"""Chunking service unit tests."""

from backend.app.services.chunking_service import ChunkingService


def test_chunking_short_text():
    chunker = ChunkingService(chunk_size_tokens=100, chunk_overlap_tokens=20)
    text = "This is a brief internal policy statement."
    chunks = chunker.chunk_text(text, page_number=3, section_title="Introduction")

    assert len(chunks) == 1
    assert chunks[0].content == text
    assert chunks[0].page_number == 3
    assert chunks[0].section_title == "Introduction"
    assert chunks[0].chunk_index == 0


def test_chunking_long_text_with_overlap():
    chunker = ChunkingService(chunk_size_tokens=50, chunk_overlap_tokens=10)
    # Generate long text with multiple paragraphs
    paragraphs = [f"Section paragraph {i}: " + ("Database replication and synchronization step. " * 5) for i in range(10)]
    full_text = "\n\n".join(paragraphs)

    chunks = chunker.chunk_text(full_text, page_number=1, start_index=0)
    assert len(chunks) > 1

    # Verify sequential indexing
    for i, c in enumerate(chunks):
        assert c.chunk_index == i
        assert c.page_number == 1
        assert len(c.content) > 0

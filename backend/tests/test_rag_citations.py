"""RAG Engine and Source Citations verification tests."""

from backend.app.models.chat import Conversation, Message
from backend.app.models.document import Document, DocumentChunk
from backend.app.models.user import User
from backend.app.services.embedding_service import deterministic_fallback_embedding
from backend.app.services.rag_service import (
    RAGService,
    is_organization_specific_query,
    is_follow_up_query,
    is_public_current_query,
)
from backend.app.services.retrieval_service import RetrievalService


class EmptyVectorEmbedder:
    def embed_query(self, query):
        return [0.0] * 384


def test_rag_without_documents_uses_labeled_general_knowledge(db_session, monkeypatch):
    """No internal match should trigger a general LLM answer with an explicit disclaimer."""
    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    conv = Conversation(organization_id=user.organization_id, user_id=user.id, title="Test Insufficient Info")
    db_session.add(conv)
    db_session.commit()
    llm_messages = []

    def generate_general_answer(self, messages):
        llm_messages.extend(messages)
        return "A Product Analyst connects customer needs, product strategy, and delivery teams."

    monkeypatch.setattr(
        "backend.app.services.rag_service.LLMService.generate_chat_response",
        generate_general_answer,
    )
    assistant_msg = RAGService.answer_question(
        db=db_session,
        conversation_id=conv.id,
        user_message="What is a Product Analyst?",
        user=user,
    )

    assert "No relevant internal documents were found" in assistant_msg.content
    assert "not company-specific information" in assistant_msg.content
    assert "connects customer needs" in assistant_msg.content
    assert any("Do not invent company policies" in message["content"] for message in llm_messages)
    assert len(assistant_msg.citations) == 0


def test_rag_follow_up_retrieval_uses_prior_user_question_not_assistant_answer(db_session, monkeypatch):
    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    conv = Conversation(
        organization_id=user.organization_id,
        user_id=user.id,
        title="NKP deployment",
    )
    db_session.add(conv)
    db_session.flush()
    db_session.add_all([
        Message(
            conversation_id=conv.id,
            role="user",
            content="How do I deploy the NKP v2.18.0 airgapped bundle?",
        ),
        Message(
            conversation_id=conv.id,
            role="assistant",
            content="Use this unverified download URL and default password.",
        ),
    ])
    db_session.commit()
    captured = {}

    def retrieve_follow_up(self, **kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        "backend.app.services.rag_service.RetrievalService.retrieve_context",
        retrieve_follow_up,
    )
    def generate_fallback(self, messages):
        captured["fallback_prompt"] = messages[0]["content"]
        return "The requested deployment procedure is not available."

    monkeypatch.setattr(
        "backend.app.services.rag_service.LLMService.generate_chat_response",
        generate_fallback,
    )

    RAGService.answer_question(
        db=db_session,
        conversation_id=conv.id,
        user_message="That is not accurate. Download the bundle on the bastion, then push it; give every step.",
        user=user,
    )

    assert "NKP v2.18.0 airgapped bundle" in captured["query"]
    assert "Download the bundle on the bastion" in captured["query"]
    assert "unverified download URL" not in captured["query"]
    assert "do not invent commands, links, credentials, filenames" in captured["fallback_prompt"]


def test_follow_up_detection_does_not_mix_unrelated_standalone_questions():
    assert is_follow_up_query("This is not accurate; give me the full steps.")
    assert not is_follow_up_query("What is the current process for deploying NKP?")


def test_rag_retries_with_general_guidance_when_retrieved_context_is_insufficient(db_session, monkeypatch):
    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    doc = Document(
        organization_id=user.organization_id,
        title="Unrelated Reference",
        filename="unrelated.txt",
        file_type="txt",
        file_size=20,
        file_path="unrelated.txt",
        checksum="unrelated-checksum",
        status="indexed",
    )
    db_session.add(doc)
    db_session.flush()
    chunk = DocumentChunk(
        document_id=doc.id,
        chunk_index=0,
        content="This document does not describe the user's question.",
        token_count=9,
        embedding=None,
    )
    db_session.add(chunk)
    conv = Conversation(organization_id=user.organization_id, user_id=user.id, title="Fallback Query")
    db_session.add(conv)
    db_session.commit()

    monkeypatch.setattr(
        "backend.app.services.rag_service.RetrievalService.retrieve_context",
        lambda self, **kwargs: [(chunk, 0.8)],
    )
    replies = iter([
        "I could not find sufficient information in the available internal documents to answer this question.",
        "DevOps engineers commonly automate infrastructure, deployments, and system reliability.",
    ])
    monkeypatch.setattr(
        "backend.app.services.rag_service.LLMService.generate_chat_response",
        lambda self, messages: next(replies),
    )

    answer = RAGService.answer_question(
        db=db_session,
        conversation_id=conv.id,
        user_message="What does a DevOps engineer do?",
        user=user,
    )

    assert "retrieved internal documents did not provide enough information" in answer.content.lower()
    assert "automate infrastructure" in answer.content
    assert len(answer.citations) == 0


def test_rag_answer_with_verifiable_citations(db_session):
    """Verify that when documents match, answer is generated with citations referencing exact page and doc."""
    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()

    # 1. Create indexed document
    doc = Document(
        organization_id=user.organization_id,
        title="Database Backup SOP",
        filename="Database-Backup-Policy.pdf",
        file_type="pdf",
        file_size=1024,
        file_path="/storage/Database-Backup-Policy.pdf",
        checksum="testchecksum1234",
        page_count=5,
        chunk_count=1,
        status="indexed",
    )
    db_session.add(doc)
    db_session.commit()

    # 2. Add chunk with known content and embedding
    content = "Our organization performs full database backups every 24 hours at 02:00 UTC."
    emb = deterministic_fallback_embedding(content, dim=384)
    chunk = DocumentChunk(
        document_id=doc.id,
        chunk_index=0,
        content=content,
        page_number=5,
        section_title="Backup Frequency",
        token_count=15,
        embedding=emb,
    )
    db_session.add(chunk)

    conv = Conversation(organization_id=user.organization_id, user_id=user.id, title="Backup Query")
    db_session.add(conv)
    db_session.commit()

    # 3. Query matching the indexed content
    assistant_msg = RAGService.answer_question(
        db=db_session,
        conversation_id=conv.id,
        user_message="How often does our organization perform database backups?",
        user=user,
    )

    assert "24 hours" in assistant_msg.content or "database backups" in assistant_msg.content
    assert len(assistant_msg.citations) > 0
    citation = assistant_msg.citations[0]
    assert citation.document_id == doc.id
    assert citation.page_number == 5
    assert citation.section_title == "Backup Frequency"
    assert "database backups every 24 hours" in citation.snippet


def test_candidate_fit_query_retrieves_profile_by_title_and_short_terms(db_session, monkeypatch):
    """Candidate retrieval includes document metadata and technical acronyms."""
    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    doc = Document(
        organization_id=user.organization_id,
        title="Apurwa Bhattarai AI ML Engineer",
        filename="Apurwa_Bhattarai_Resume.pdf",
        file_type="pdf",
        file_size=1024,
        file_path="apurwa-resume.pdf",
        checksum="apurwa-resume-checksum",
        status="indexed",
    )
    db_session.add(doc)
    db_session.flush()
    db_session.add(
        DocumentChunk(
            document_id=doc.id,
            chunk_index=0,
            content="Senior Agentic AI Engineer experienced with production LLM systems, multi-agent AI, RAG, MCP, and Python.",
            token_count=18,
            embedding=None,
        )
    )
    db_session.commit()

    results = RetrievalService(embedding_service=EmptyVectorEmbedder()).retrieve_context(
        db=db_session,
        query="Can Apurwa be the perfect fit for AI Engineer role?",
        user=user,
        top_k=3,
    )

    assert results
    assert results[0][0].document_id == doc.id
    assert results[0][1] > 0.5

    monkeypatch.setattr(
        "backend.app.services.rag_service.EmbeddingService.embed_query",
        lambda self, text: [0.0] * 384,
    )
    llm_messages = []

    def generate_fit_answer(self, messages):
        llm_messages.extend(messages)
        return "Yes—based on her documented production LLM, RAG, and Python experience, she appears relevant to the AI Engineer role. [Source 1]"

    monkeypatch.setattr(
        "backend.app.services.rag_service.LLMService.generate_chat_response",
        generate_fit_answer,
    )
    conversation = Conversation(
        organization_id=user.organization_id,
        user_id=user.id,
        title="Candidate fit assessment",
    )
    db_session.add(conversation)
    db_session.commit()
    answer = RAGService.answer_question(
        db=db_session,
        conversation_id=conversation.id,
        user_message="Can Apurwa be the perfect fit for AI Engineer role?",
        user=user,
    )
    assert answer.content.startswith("Yes—")
    assert any("give a direct, qualified verdict" in message["content"] for message in llm_messages)
    assert answer.citations
    assert answer.citations[0].document_id == doc.id


def test_candidate_role_question_is_internal_when_no_profile_matches():
    assert is_organization_specific_query("Can Apurwa be the perfect fit for AI Engineer role?")


def test_public_current_query_uses_google_grounding_without_document_retrieval(db_session, monkeypatch):
    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    conversation = Conversation(
        organization_id=user.organization_id,
        user_id=user.id,
        title="Current affairs",
    )
    db_session.add(conversation)
    db_session.commit()

    assert is_public_current_query("Who is the PM of Nepal?")
    assert not is_public_current_query("Can Samiksha work as DevOps right now?")
    assert not is_public_current_query("What is our latest backup policy?")
    assert not is_public_current_query("What is a Product Analyst?")

    monkeypatch.setattr(
        "backend.app.services.rag_service.LLMService.supports_web_search",
        property(lambda self: True),
    )
    calls = []

    def generate_grounded_answer(self, messages, use_web_search=False):
        calls.append((messages, use_web_search))
        return "The current officeholder is verified. [1]\n\n**External sources (Google Search):**"

    monkeypatch.setattr(
        "backend.app.services.rag_service.LLMService.generate_chat_response",
        generate_grounded_answer,
    )

    def retrieval_must_not_run(*args, **kwargs):
        raise AssertionError("Public current questions must not search internal documents.")

    monkeypatch.setattr(
        "backend.app.services.rag_service.RetrievalService.retrieve_context",
        retrieval_must_not_run,
    )

    answer = RAGService.answer_question(
        db=db_session,
        conversation_id=conversation.id,
        user_message="Who is the PM of Nepal?",
        user=user,
    )

    assert answer.content.startswith("🌐 **Live web answer:**")
    assert calls[0][1] is True
    assert len(calls[0][0]) == 2
    assert len(answer.citations) == 0

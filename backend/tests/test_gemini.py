"""Unit tests for Google Gemini provider integration."""

from backend.app.services.llm_service import LLMService


def test_gemini_service_initialization():
    svc = LLMService(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key="test-api-key",
        api_base="https://generativelanguage.googleapis.com/v1beta",
    )
    assert svc.provider == "gemini"
    assert svc.model == "gemini-2.5-flash"
    assert svc.api_key == "test-api-key"


def test_gemini_fallback_when_api_fails():
    svc = LLMService(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key="invalid-key-for-test",
        api_base="https://invalid-host.internal",
    )
    messages = [
        {"role": "system", "content": "--- RETRIEVED INTERNAL DOCUMENTS ---\nLeave policy: Employees get 20 days paid leave per year."},
        {"role": "user", "content": "How many days leave do employees get?"},
    ]
    # When API fails, graceful fallback synthesizes from retrieved context
    response = svc.generate_chat_response(messages)
    assert "20 days" in response


def test_gemini_google_search_grounding_returns_cited_web_sources(monkeypatch):
    captured_payload = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{"text": "Nepal's current Prime Minister is the verified officeholder."}]
                    },
                    "groundingMetadata": {
                        "groundingChunks": [{
                            "web": {
                                "uri": "https://www.opmcm.gov.np/",
                                "title": "Office of the Prime Minister and Council of Ministers",
                            }
                        }],
                        "groundingSupports": [{
                            "segment": {
                                "endIndex": len("Nepal's current Prime Minister is the verified officeholder.")
                            },
                            "groundingChunkIndices": [0],
                        }],
                    },
                }]
            }

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json):
            captured_payload.update(json)
            return FakeResponse()

    monkeypatch.setattr("backend.app.services.llm_service.httpx.Client", FakeClient)
    service = LLMService(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key="test-api-key",
    )
    answer = service.generate_chat_response(
        [{"role": "user", "content": "Who is the PM of Nepal?"}],
        use_web_search=True,
    )

    assert captured_payload["tools"] == [{"google_search": {}}]
    assert "officeholder. [1]" in answer
    assert "[Office of the Prime Minister and Council of Ministers](<https://www.opmcm.gov.np/>)" in answer


def test_gemini_web_search_failure_does_not_return_ungrounded_answer(monkeypatch):
    class FailedResponse:
        status_code = 503
        text = "temporarily unavailable"

        def raise_for_status(self):
            raise RuntimeError("Search temporarily unavailable")

    class FailedClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json):
            return FailedResponse()

    monkeypatch.setattr("backend.app.services.llm_service.httpx.Client", FailedClient)
    service = LLMService(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key="test-api-key",
    )

    answer = service.generate_chat_response(
        [{"role": "user", "content": "Who is the PM of Nepal?"}],
        use_web_search=True,
    )

    assert "could not verify this with live web sources" in answer.lower()

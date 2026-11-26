"""Provider-independent LLM service supporting OpenAI-compatible, Google Gemini, and Ollama endpoints."""

import re
import time
from typing import Any, Dict, Generator, List, Optional
from urllib.parse import urlsplit
import httpx
from backend.app.core.config import settings
from backend.app.core.logging import logger


class LLMService:
    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ):
        self.provider = (provider or settings.LLM_PROVIDER).lower()
        self.model = model or settings.LLM_MODEL
        self.api_key = api_key or settings.LLM_API_KEY
        self.api_base = api_base or settings.LLM_API_BASE
        self.temperature = temperature if temperature is not None else settings.LLM_TEMPERATURE
        self.max_tokens = max_tokens or settings.LLM_MAX_TOKENS

    @property
    def supports_web_search(self) -> bool:
        """Google Search grounding is available through Gemini with a configured API key."""
        return self.provider in {"gemini", "google"} and bool(self.api_key)

    def generate_chat_response(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        use_web_search: bool = False,
    ) -> str:
        """Generate full text response for the given conversation messages."""
        temp = temperature if temperature is not None else self.temperature
        max_t = max_tokens or self.max_tokens

        if self.provider in ["gemini", "google"] and self.api_key:
            return self._call_gemini(messages, temp, max_t, use_web_search=use_web_search)
        elif self.provider == "openai" and self.api_key:
            return self._call_openai(messages, temp, max_t)
        elif self.provider == "ollama":
            return self._call_ollama(messages, temp, max_t)
        else:
            return self._synthesize_local_response(messages)

    def _call_gemini(
        self,
        messages: List[Dict[str, str]],
        temp: float,
        max_t: int,
        use_web_search: bool = False,
    ) -> str:
        """Call Google Gemini REST API with message adaptation and resilient model fallback."""
        base_url = (self.api_base or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

        # Separate system instruction and convert roles
        system_instructions = []
        raw_contents = []

        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")
            if role == "system":
                system_instructions.append({"text": content})
            elif role == "assistant":
                raw_contents.append({"role": "model", "parts": [{"text": content}]})
            else:
                raw_contents.append({"role": "user", "parts": [{"text": content}]})

        # Merge consecutive same-role messages
        contents = []
        for item in raw_contents:
            if contents and contents[-1]["role"] == item["role"]:
                contents[-1]["parts"][0]["text"] += "\n\n" + item["parts"][0]["text"]
            else:
                contents.append(item)

        if not contents:
            contents = [{"role": "user", "parts": [{"text": "Hello"}]}]

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temp,
                "maxOutputTokens": max_t,
            },
        }
        if system_instructions:
            payload["systemInstruction"] = {
                "parts": system_instructions
            }
        if use_web_search:
            payload["tools"] = [{"google_search": {}}]

        # Candidate models to try: specified model first, then fallback to current stable models
        models_to_try = [self.model]
        for candidate in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest"]:
            if candidate not in models_to_try:
                models_to_try.append(candidate)

        last_error = None
        for model_name in models_to_try:
            url = f"{base_url}/models/{model_name}:generateContent?key={self.api_key}"
            try:
                with httpx.Client(timeout=45.0) as client:
                    res = client.post(url, json=payload)
                    if res.status_code == 200:
                        data = res.json()
                        candidates = data.get("candidates", [])
                        if candidates:
                            candidate = candidates[0]
                            parts = candidate.get("content", {}).get("parts", [])
                            response_text = "\n".join(
                                part["text"].strip()
                                for part in parts
                                if isinstance(part, dict) and part.get("text", "").strip()
                            )
                            if response_text:
                                if use_web_search:
                                    grounded_text = self._add_grounding_citations(
                                        response_text,
                                        candidate.get("groundingMetadata") or {},
                                    )
                                    if grounded_text is None:
                                        logger.warning(
                                            f"Gemini model {model_name} returned no verifiable web citations; trying fallback."
                                        )
                                        last_error = "No verifiable web citations were returned."
                                        continue
                                    return grounded_text
                                return response_text
                    elif res.status_code in [404, 503]:
                        logger.warning(f"Gemini model {model_name} returned {res.status_code}; trying fallback.")
                        last_error = f"{res.status_code}: {res.text}"
                        continue
                    else:
                        res.raise_for_status()
            except Exception as e:
                logger.warning(f"Gemini call to {model_name} failed: {e}")
                last_error = str(e)

        logger.error(f"All Gemini model attempts failed. Last error: {last_error}. Falling back to local synthesizer.")
        if use_web_search:
            return (
                "I could not verify this with live web sources. "
                "Please try again later or check an official, up-to-date source."
            )
        return self._synthesize_local_response(messages)

    @staticmethod
    def _add_grounding_citations(text: str, grounding_metadata: Dict[str, Any]) -> Optional[str]:
        """Attach Gemini's verified web citations and return None if none are available."""
        if not isinstance(grounding_metadata, dict):
            return None
        chunks = grounding_metadata.get("groundingChunks", [])
        if not isinstance(chunks, list):
            return None

        sources: Dict[int, tuple[str, str]] = {}
        for index, chunk in enumerate(chunks):
            web = chunk.get("web") if isinstance(chunk, dict) else None
            if not isinstance(web, dict):
                continue
            uri = web.get("uri")
            if not isinstance(uri, str):
                continue
            try:
                parsed_uri = urlsplit(uri)
            except ValueError:
                continue
            if (
                parsed_uri.scheme != "https"
                or not parsed_uri.netloc
                or parsed_uri.username is not None
                or parsed_uri.password is not None
            ):
                continue
            title = web.get("title")
            sources[index + 1] = (
                title.strip() if isinstance(title, str) and title.strip() else parsed_uri.netloc,
                uri,
            )

        if not sources:
            return None

        supports = grounding_metadata.get("groundingSupports", [])
        citations_by_position: Dict[int, set[int]] = {}
        if isinstance(supports, list):
            for support in supports:
                if not isinstance(support, dict):
                    continue
                segment = support.get("segment")
                if not isinstance(segment, dict):
                    continue
                end_index = segment.get("endIndex")
                if not isinstance(end_index, int) or not 0 <= end_index <= len(text):
                    continue
                indices = support.get("groundingChunkIndices", [])
                if not isinstance(indices, list):
                    continue
                cited_sources = {
                    index + 1
                    for index in indices
                    if isinstance(index, int) and index + 1 in sources
                }
                if cited_sources:
                    citations_by_position.setdefault(end_index, set()).update(cited_sources)

        cited_numbers = {
            number for numbers in citations_by_position.values() for number in numbers
        } or set(sources)
        for end_index in sorted(citations_by_position, reverse=True):
            references = " ".join(
                f"[{number}]"
                for number in sorted(citations_by_position[end_index])
            )
            text = f"{text[:end_index]} {references}{text[end_index:]}"

        source_lines = []
        for number in sorted(cited_numbers):
            title, uri = sources[number]
            safe_title = re.sub(r"[\r\n]+", " ", title).strip()
            safe_title = (
                safe_title.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace("[", "\\[")
                .replace("]", "\\]")
            )
            safe_uri = uri.replace(">", "%3E").replace("<", "%3C")
            source_lines.append(f"- [{number}] [{safe_title}](<{safe_uri}>)")

        return f"{text.rstrip()}\n\n**External sources (Google Search):**\n" + "\n".join(source_lines)

    def _call_openai(self, messages: List[Dict[str, str]], temp: float, max_t: int) -> str:
        url = (self.api_base or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temp,
            "max_tokens": max_t,
        }
        try:
            with httpx.Client(timeout=45.0) as client:
                res = client.post(url, headers=headers, json=payload)
                res.raise_for_status()
                data = res.json()
                return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            logger.error(f"OpenAI API call failed: {e}. Falling back to local synthesizer.")
            return self._synthesize_local_response(messages)

    def _call_ollama(self, messages: List[Dict[str, str]], temp: float, max_t: int) -> str:
        base_url = (self.api_base or "http://localhost:11434").rstrip("/")
        url = f"{base_url}/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temp,
                "num_predict": max_t,
            },
        }
        try:
            with httpx.Client(timeout=60.0) as client:
                res = client.post(url, json=payload)
                res.raise_for_status()
                data = res.json()
                return data["message"]["content"].strip()
        except Exception as e:
            logger.error(f"Ollama API call failed: {e}. Falling back to local synthesizer.")
            return self._synthesize_local_response(messages)

    def _synthesize_local_response(self, messages: List[Dict[str, str]]) -> str:
        """Reliable extractive synthesizer when external API key is not yet configured or offline."""
        system_content = next((m["content"] for m in messages if m["role"] == "system"), "")
        user_content = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")

        # Check for conversational greeting prompt
        if "greeting" in system_content.lower() or "pleasantry" in system_content.lower():
            return (
                "Hello! I am your organization's Internal AI Knowledge Assistant. "
                "I am here to help you search, understand, and verify procedures from our internal documents, SOPs, and policies. "
                "How can I assist you today?"
            )

        # Check for educational / general concept inquiry fallback
        if "educational" in system_content.lower() or "general concept" in system_content.lower():
            return (
                "> ℹ️ **Notice**: No internal company documents were found matching this topic. The following is a general educational overview.\n\n"
                f"Your query asks about **{user_content.strip()}**. In modern computing and enterprise architecture, "
                "this topic relates to standard software development, AI information retrieval, or data management practices. "
                "For more detailed documentation, please check our knowledge base or consult with technical leads.\n\n"
                "*If your question was regarding a specific internal company policy or procedure, please confirm with your administrator or search using specific document titles.*"
            )

        # Check if system prompt contains retrieved context
        if "--- RETRIEVED INTERNAL DOCUMENTS ---" in system_content:
            context_section = system_content.split("--- RETRIEVED INTERNAL DOCUMENTS ---")[-1]
            if not context_section.strip() or "No relevant documents found" in context_section:
                return "I could not find sufficient information in the available internal documents to answer this question."

            # Answer using the retrieved excerpts
            return (
                f"Based on our internal documentation:\n\n"
                f"{context_section.strip()}\n\n"
                f"*Note: Answered directly from retrieved organizational context.*"
            )

        return "I could not find sufficient information in the available internal documents to answer this question."


    def test_connection(self) -> Dict[str, Any]:
        """Test provider connectivity and return latency and status."""
        start_time = time.time()
        try:
            if self.provider in ["gemini", "google"]:
                if not self.api_key:
                    return {"success": False, "message": "Gemini API Key is empty.", "latency_ms": 0}
                base_url = (self.api_base or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
                url = f"{base_url}/models?key={self.api_key}"
                with httpx.Client(timeout=15.0) as client:
                    res = client.get(url)
                    res.raise_for_status()
            elif self.provider == "openai":
                if not self.api_key:
                    return {"success": False, "message": "API Key is empty.", "latency_ms": 0}
                url = (self.api_base or "https://api.openai.com/v1").rstrip("/") + "/models"
                with httpx.Client(timeout=10.0) as client:
                    res = client.get(url, headers={"Authorization": f"Bearer {self.api_key}"})
                    res.raise_for_status()
            elif self.provider == "ollama":
                base_url = (self.api_base or "http://localhost:11434").rstrip("/")
                with httpx.Client(timeout=10.0) as client:
                    res = client.get(f"{base_url}/api/tags")
                    res.raise_for_status()

            latency = round((time.time() - start_time) * 1000, 2)
            return {"success": True, "message": f"Connection successful to {self.provider}", "latency_ms": latency}
        except Exception as e:
            latency = round((time.time() - start_time) * 1000, 2)
            return {"success": False, "message": f"Connection failed: {str(e)}", "latency_ms": latency}

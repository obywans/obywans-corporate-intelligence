"""Optional AI summary. Output is always an inference, never a fact."""
import httpx

from app.config import get_settings

SYSTEM = ("You summarise structured corporate due-diligence facts for a reviewer. Use ONLY the facts given. "
          "Do not add names, numbers, dates or claims that are not in the input. Max 150 words. "
          "Say explicitly what is unknown or unverified.")


class AiError(Exception):
    pass


def summarize(facts_markdown: str, transport: httpx.BaseTransport | None = None) -> str:
    s = get_settings()
    try:
        with httpx.Client(timeout=60, transport=transport) as c:
            r = c.post("https://api.anthropic.com/v1/messages", headers={
                "x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01"},
                json={"model": s.anthropic_model, "max_tokens": 600, "system": SYSTEM,
                      "messages": [{"role": "user", "content": facts_markdown[:30000]}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text").strip()
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise AiError(type(e).__name__) from None

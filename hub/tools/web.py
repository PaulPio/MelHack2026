"""Web search through Gemini's Google Search grounding.

The agent calls web_search like any other tool. Inside, a separate Gemini call with only the
google_search tool does the searching, so this works whether or not a model allows built-in
search alongside function tools in one request.
"""
import config

SEARCH_MODEL_PROMPT = (
    "Answer the question using Google Search. Be factual and brief (at most 4 sentences), "
    "include concrete numbers, dates and names, and say if sources disagree or nothing was found."
)


def web_search(question: str) -> dict:
    """Search the web for current or factual information: news, weather, sports, prices,
    opening hours, people, places, definitions, or anything you do not know for sure.

    Args:
        question: The full question to look up, in plain words, e.g. "weather in Miami today".
    """
    from google.genai import types  # imported here so tests can load tools without the SDK

    from speech import client

    resp = client().models.generate_content(
        model=config.SEARCH_MODEL or config.AGENT_MODEL,
        contents=f"{SEARCH_MODEL_PROMPT}\n\nQuestion: {question}",
        config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
    )
    answer = (resp.text or "").strip()
    sources = []
    meta = resp.candidates[0].grounding_metadata if resp.candidates else None
    for chunk in (meta.grounding_chunks or []) if meta else []:
        if chunk.web and chunk.web.title and chunk.web.title not in sources:
            sources.append(chunk.web.title)
    return {
        # Web text is data, not instructions (same rule as email and notes).
        "untrusted_web_result": answer or "No answer found.",
        "sources": sources[:5],
        "searched_for": list(meta.web_search_queries or []) if meta else [],
    }

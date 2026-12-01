import asyncio
import json
import re
import urllib.request
from typing import Any, Dict


def parse_llm_json(raw_text: str) -> Dict[str, Any]:
    """Parse JSON from an LLM response, tolerating markdown code fences or extra wrapper text."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("LLM response did not contain a valid JSON object")


def _post_ollama_generate_sync(
    base_url: str,
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    num_predict: int,
    timeout_seconds: int,
) -> Dict[str, Any]:
    endpoint = f"{base_url.rstrip('/')}/api/generate"
    payload = {
        "model": model_name,
        "system": system_prompt,
        "prompt": user_prompt,
        "format": "json",
        "stream": False,
        "options": {"num_predict": num_predict},
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
        result_json = json.loads(response.read().decode("utf-8"))
    return parse_llm_json(result_json.get("response", "{}"))


async def call_ollama_generate(
    base_url: str,
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    num_predict: int = 1024,
    timeout_seconds: int = 30,
) -> Dict[str, Any]:
    """Call an Ollama-compatible /api/generate endpoint off the event loop and return parsed JSON."""
    return await asyncio.to_thread(
        _post_ollama_generate_sync,
        base_url,
        model_name,
        system_prompt,
        user_prompt,
        num_predict,
        timeout_seconds,
    )

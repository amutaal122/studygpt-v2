"""Check the configured free LLM providers: is the key accepted, does the configured model exist, and does a
tiny completion work? Run from backend/:  python -m scripts.check_providers
Never prints keys."""

import asyncio
import sys

import httpx

from app.config import get_settings
from app.llm.complete import complete
from app.llm.factory import build_router

LISTS = {  # provider -> (models URL, how to read ids)
    "groq": "https://api.groq.com/openai/v1/models",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/models",
    "openrouter": "https://openrouter.ai/api/v1/models",
}


async def check_models(client: httpx.AsyncClient, name: str, key: str, model: str) -> tuple[bool, str]:
    try:
        r = await client.get(LISTS[name], headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as e:
        return False, f"network error: {type(e).__name__}"
    if r.status_code in (401, 403):
        return False, f"key rejected (HTTP {r.status_code})"
    if r.status_code != 200:
        return False, f"model list failed (HTTP {r.status_code})"
    ids = {m.get("id", "").removeprefix("models/") for m in r.json().get("data", [])}
    if model in ids:
        return True, f"model '{model}' available"
    near = sorted(i for i in ids if model.split("/")[-1].split(":")[0][:8] in i)[:5]
    return False, f"model '{model}' NOT in the provider's list. Similar: {near or 'none'}"


async def main() -> int:
    s = get_settings()
    configured = {"groq": (s.groq_api_key, s.groq_model), "gemini": (s.gemini_api_key, s.gemini_model),
                  "openrouter": (s.openrouter_api_key, s.openrouter_model)}
    ok_any = False
    async with httpx.AsyncClient(timeout=20) as client:
        for name, (key, model) in configured.items():
            if not key:
                print(f"{name:11} not configured")
                continue
            ok, msg = await check_models(client, name, key, model)
            print(f"{name:11} {'OK  ' if ok else 'FAIL'} {msg}")
            ok_any |= ok
    router = build_router(s)
    if not router.providers:
        print("\nNo provider configured: set at least one STUDYGPT_*_API_KEY.")
        return 1
    for p in router.providers:
        single = type(router)([p], cooldown_s=0, first_token_timeout_s=s.llm_first_token_timeout_s)
        try:
            c = await complete(single, [{"role": "user", "content": "Reply with the single word: ready"}], max_tokens=64)
            print(f"{p.name:11} completion OK ({c.model}): {c.text.strip()[:40]!r}, tokens in/out "
                  f"{c.usage.tokens_in}/{c.usage.tokens_out}{' (estimated)' if c.usage.estimated else ''}")
        except Exception as e:  # report, never crash the whole check
            print(f"{p.name:11} completion FAIL: {type(e).__name__}: {str(e)[:150]}")
    return 0 if ok_any else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

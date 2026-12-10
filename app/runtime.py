"""Deployment settings and a credential-safe setup check."""
import os

import httpx

GROQ_MODEL = "qwen/qwen3.8-27b"
EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
EMBEDDING_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def check_model(key, transport=None):
    prefix = f"Groq {GROQ_MODEL}: "
    if not key:
        return False, prefix + "set GROQ_API_KEY on the server and rerun the setup check."
    try:
        with httpx.Client(timeout=15, transport=transport) as client:
            response = client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": GROQ_MODEL, "messages": [{"role": "user", "content": "Hello"}],
                      "max_completion_tokens": 1},
            )
        if response.is_success and response.json().get("choices"):
            return True, prefix + "generation access verified."
        if response.status_code in (401, 403):
            return False, prefix + "check credential validity and project model permissions."
        if response.status_code in (400, 404):
            return False, prefix + "check model availability and project access in the Groq console."
    except (httpx.HTTPError, ValueError):
        pass
    return False, prefix + "check connectivity, quota and service availability, then retry."


if __name__ == "__main__":
    ok, message = check_model(os.getenv("GROQ_API_KEY"))
    print(message)
    raise SystemExit(0 if ok else 1)

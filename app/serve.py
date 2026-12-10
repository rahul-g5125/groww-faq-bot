"""Same-origin production entry point."""
import os

import uvicorn

from app.runtime import check_model

if __name__ == "__main__":
    _, message = check_model(os.getenv("GROQ_API_KEY"))
    print(message, flush=True)
    uvicorn.run("app.api.main:app", host="0.0.0.0", port=8000,
                access_log=False, proxy_headers=False, log_level="critical")

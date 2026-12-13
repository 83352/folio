import os
import sys
from pathlib import Path


def main():
    os.umask(0o077)
    for name in (
        "ADMIN_PASSWORD",
        "AI_KEY",
        "TELEGRAM_TOKEN",
        "SMTP_PASSWORD",
        "WEBHOOK_TOKEN",
    ):
        if path := os.getenv(name + "_FILE"):
            os.environ[name] = Path(path).read_text().strip()
    import logging

    for name in ("httpx", "httpcore", "google.auth"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    role = sys.argv[1]
    if role == "web":
        import uvicorn

        uvicorn.run("app.web:app", host="0.0.0.0", port=3000, access_log=False)
    elif role == "capture":
        from .capture import main as capture

        capture()
    elif role == "worker":
        from .worker import main as worker

        worker()
    else:
        raise SystemExit("Unknown role")


if __name__ == "__main__":
    main()

"""Use an existing local server or own a loopback-only one for this run."""
import asyncio
from contextlib import asynccontextmanager
import os
import shutil
import subprocess
from urllib.parse import urlsplit

import httpx


class LocalUnavailable(RuntimeError):
    """Safe to show in a run notice. Never include credentials or a raw response."""


def endpoint():
    host = os.getenv("OLLAMA_HOST", "").strip().rstrip("/") or "127.0.0.1:11434"
    if "://" not in host:
        host = "http://" + host
    parsed = urlsplit(host)
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment or parsed.port == 0):
        raise LocalUnavailable("Set OLLAMA_HOST to a local HTTP address.")
    return host if parsed.port else host + ":11434"


async def installed(client):
    try:
        response = await client.get("/api/tags")
        response.raise_for_status()
        return {item["name"] for item in response.json()["models"]}
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return None
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise LocalUnavailable("Ollama did not return a model list. Check OLLAMA_HOST.") from None


@asynccontextmanager
async def local_service(settings):
    if settings.provider != "ollama":
        yield
        return
    host = endpoint()
    child = None
    try:
        async with httpx.AsyncClient(base_url=host, timeout=2, trust_env=False) as http:
            models = await installed(http)
            if models is None and not os.getenv("OLLAMA_HOST"):
                binary = shutil.which("ollama")
                if not binary:
                    raise LocalUnavailable("Install Ollama or select Scripted in the provider menu.")
                env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_API_KEY")}
                env.update(OLLAMA_HOST=host, OLLAMA_NO_CLOUD="1", OLLAMA_NOPRUNE="1")
                child = await asyncio.create_subprocess_exec(
                    binary, "serve", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for _ in range(20):
                    await asyncio.sleep(.25)
                    models = await installed(http)
                    if models is not None or child.returncode is not None:
                        break
            if models is None:
                raise LocalUnavailable("Cannot reach Ollama. Check the local server and OLLAMA_HOST.")
            if "cloud" in settings.model.lower() or not {settings.model, settings.model+":latest"} & models:
                raise LocalUnavailable("Choose a downloaded local model in Settings. Check ollama list.")
        yield
    finally:
        if child is not None and child.returncode is None:
            child.terminate()
            await child.wait()

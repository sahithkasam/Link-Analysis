import os
import socket
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import respx


@pytest.fixture
def project_tmp_path():
    """Use an isolated, caller-owned directory instead of shared Windows TEMP."""
    root = Path(__file__).resolve().parents[1] / ".test-artifacts"
    root.mkdir(exist_ok=True)
    original_directory = Path.cwd()
    with TemporaryDirectory(prefix="pytest-", dir=root) as directory:
        try:
            yield Path(directory)
        finally:
            # Windows cannot remove the process's current working directory.
            os.chdir(original_directory)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def resolve(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    import asyncio

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", resolve)
    for key in (
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "ANTHROPIC_API_KEY",
        "SEARCH_API_KEY",
        "GROQ_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    with respx.mock:
        yield

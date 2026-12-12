"""A small synchronous wrapper around the MCP client.

The agent and the web app are synchronous, while the MCP SDK is asynchronous. This class runs
the MCP client in a background thread and keeps ONE server process alive, so each tool call
does not pay the cost of starting a new server.

    with MCPToolClient() as tools:
        result = tools.call("run_sql", {"sql": "SELECT COUNT(*) FROM orders"})
"""
import asyncio
import concurrent.futures
import json
import sys
import threading
from pathlib import Path

from mcp import Client, StdioServerParameters

PROJECT_ROOT = Path(__file__).resolve().parents[2]

SERVER_PARAMS = StdioServerParameters(
    command=sys.executable,
    args=["-m", "backend.mcp_server.server"],
    cwd=PROJECT_ROOT,
)


def payload(result):
    """A tool result as a Python value (dicts come back as JSON text)."""
    text = result.content[0].text if result.content else ""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class MCPToolClient:
    def __init__(self, params=SERVER_PARAMS, startup_timeout=60):
        self._params = params
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._startup_error = None
        self._queue = None
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        if not self._ready.wait(startup_timeout):
            raise RuntimeError("The MCP server did not start in time.")
        if self._startup_error:
            raise RuntimeError(f"The MCP server could not start: {self._startup_error}")

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._worker())

    async def _worker(self):
        # The client must be entered and left by the same task, so one task owns it
        self._queue = asyncio.Queue()
        try:
            async with Client(self._params) as client:
                self._ready.set()
                while True:
                    item = await self._queue.get()
                    if item is None:
                        break
                    name, arguments, future = item
                    try:
                        result = await client.call_tool(name, arguments)
                        future.set_result(payload(result))
                    except Exception as e:
                        future.set_exception(e)
        except Exception as e:
            self._startup_error = e
            self._ready.set()

    def call(self, name, arguments=None, timeout=90):
        future = concurrent.futures.Future()
        self._loop.call_soon_threadsafe(self._queue.put_nowait, (name, arguments or {}, future))
        return future.result(timeout)

    def close(self):
        if self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._queue.put_nowait, None)
            self._thread.join(timeout=10)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
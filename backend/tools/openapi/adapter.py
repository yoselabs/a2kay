# ruff: noqa: INP001 — a throwaway script of tools/: not a package, and it imports the server's own helpers
"""Throwaway (bead a2kay-m41t): a Starlette app that serves the experiment's operations over HTTP.

It is the HTTP projection of the verb registry and nothing more: ``POST /api/<operation>`` takes the arguments as a
JSON object, runs the verb through the same FastMCP machinery the owner API and the agent surface use (argument
validation, lean reply, error envelope), and answers the reply as it is, or the typed error as
``application/problem+json`` with the status its kind declares. ``GET /openapi.json`` is the document."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import emit
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import FunctionTool, ToolResult
from mcp.types import TextContent
from mcp_arg_errors import ArgumentErrorMiddleware
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from a2kay.core.typed_errors import A2KayError, _catalogue
from a2kay.mcp.server import _WIRE, LeanReplyMiddleware, _a2kay_version, _argument_result, _descriptors_for

if TYPE_CHECKING:
    from starlette.requests import Request

    from a2kay.app import Components

PROBLEM = "application/problem+json"
FALLBACK_STATUS = 500


#: a2effect's own map (kind to status); the catalogue's classes name a ``kind`` but leave ``http_status`` unset.
KIND_STATUS = {"input": 400, "auth": 401, "policy": 403, "infra": 503, "bug": 500}
#: Where the kind's status says the wrong thing: a missing entity is 404, a stale version is 409 (a policy kind says 403).
CODE_STATUS = {"not_found": 404, "version_conflict": 409}


def status_of(code: str) -> int:
    """The HTTP status of a code: its own entry, else the one its kind declares, else 500 for a code a2kay never raised."""
    cls: type[A2KayError] | None = _catalogue().get(code)
    return CODE_STATUS.get(code) or (KIND_STATUS.get(cls.kind) if cls is not None else None) or FALLBACK_STATUS


def build_app(c: Components) -> Starlette:
    descriptors = _descriptors_for(c, "api")
    server = FastMCP(name="a2kay-experiment", version=_a2kay_version())
    for desc in descriptors:
        if desc.name in emit.VERBS:
            server.add_tool(FunctionTool.from_function(_WIRE.guard(desc.fn), name=desc.name, output_schema=None))
    server.add_middleware(LeanReplyMiddleware())
    server.add_middleware(ArgumentErrorMiddleware(_argument_result))
    spec = emit.build_spec(descriptors)

    async def run(request: Request) -> Response:
        operation: str = request.path_params["operation"]
        verb = operation.removesuffix(emit.BATCH_SUFFIX)
        if f"/api/{operation}" not in spec["paths"]:
            return _problem(404, {"code": "unknown_verb", "message": f"{operation!r} is not an operation of this API", "retryable": False})
        try:
            arguments = json.loads(await request.body() or b"{}")
        except ValueError:
            arguments = None
        if not isinstance(arguments, dict):
            return _problem(
                400, {"code": "invalid_argument", "message": "the body must be a JSON object of the verb's arguments", "retryable": False}
            )
        try:
            result = await server.call_tool(verb, arguments)
        except ToolError as exc:
            return _problem(400, {"code": "tool_error", "message": str(exc), "retryable": False})
        if not isinstance(result, ToolResult):
            return _problem(500, {"code": "unexpected_reply", "message": "the verb answered with a task", "retryable": False})
        payload: Any = result.structured_content
        if payload is None:
            payload = {"text": [b.text for b in result.content if isinstance(b, TextContent)]}
        if getattr(result, "is_error", False):
            envelope = payload.get("error", payload)
            return _problem(status_of(str(envelope.get("code", ""))), envelope)
        return JSONResponse(payload)

    async def document(_: Request) -> Response:
        return JSONResponse(spec)

    return Starlette(routes=[Route("/openapi.json", document), Route("/api/{operation}", run, methods=["POST"])])


def _problem(status: int, envelope: dict[str, Any]) -> Response:
    return Response(json.dumps(envelope, ensure_ascii=False), status_code=status, media_type=PROBLEM)

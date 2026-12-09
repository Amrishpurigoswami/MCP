"""Custom application exceptions and FastAPI error handlers."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.utils.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """Base error for application-level exceptions."""

    def __init__(self, message: str, status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class GeminiClientError(AppError):
    """Raised when Gemini API initialization or generation fails."""

    def __init__(self, message: str, status_code: int = status.HTTP_502_BAD_GATEWAY) -> None:
        super().__init__(message, status_code=status_code)


class MCPConnectionError(AppError):
    """Raised when connecting to an MCP server fails."""

    def __init__(self, server_name: str, message: str) -> None:
        self.server_name = server_name
        super().__init__(
            f"MCP server '{server_name}' connection error: {message}",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class MCPToolExecutionError(AppError):
    """Raised when an MCP tool call fails or times out."""

    def __init__(self, server_name: str, tool_name: str, message: str) -> None:
        self.server_name = server_name
        self.tool_name = tool_name
        super().__init__(
            f"Tool '{tool_name}' on '{server_name}' failed: {message}",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )


class ToolValidationError(AppError):
    """Raised when a requested tool or its arguments fail validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=status.HTTP_400_BAD_REQUEST)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach standardized JSON exception handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        logger.warning("Handled AppError (%s): %s", exc.status_code, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error_type": type(exc).__name__},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "An unexpected internal server error occurred.",
                "error_type": "InternalServerError",
            },
        )

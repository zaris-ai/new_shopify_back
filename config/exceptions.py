"""
Custom exception handler for DRF.
"""

import logging

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    """
    Custom exception handler that provides consistent error responses.
    """
    # Import DRF components inside the function to avoid import timing issues
    from rest_framework.views import exception_handler as drf_exception_handler
    from rest_framework.response import Response
    from rest_framework import status

    # Call REST framework's default exception handler first
    response = drf_exception_handler(exc, context)

    # If response is None, it means the exception wasn't handled by DRF
    if response is None:
        logger.error(f"Unhandled exception: {exc}", exc_info=True)
        return Response(
            {
                "error": "An unexpected error occurred.",
                "detail": str(exc) if hasattr(exc, "__str__") else "Unknown error",
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Add custom error formatting
    if isinstance(response.data, dict):
        response.data = {
            "error": True,
            "message": response.data.get("detail", "An error occurred"),
            "details": response.data,
        }

    return response

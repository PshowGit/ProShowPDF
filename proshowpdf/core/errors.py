"""Typed exception hierarchy for conversion failures."""
from __future__ import annotations


class ConversionError(Exception):
    """Base class for all conversion errors."""
    error_type = "conversion_error"
    # False when a second attempt cannot change the outcome.
    retryable = True


class NavigationError(ConversionError):
    """Page failed to navigate (DNS, connection, HTTP error)."""
    error_type = "navigation"


class ConversionTimeoutError(ConversionError):
    """Navigation or rendering exceeded the configured timeout."""
    error_type = "timeout"


class RenderError(ConversionError):
    """Page loaded but PDF rendering/measurement failed."""
    error_type = "render"


class OutputError(ConversionError):
    """Failed to write the PDF to disk."""
    error_type = "output"


class BlockedError(ConversionError):
    """The site refused the automated browser (anti-bot check, CAPTCHA, 403/429)."""
    error_type = "blocked"
    retryable = False


class IncompletePageError(BlockedError):
    """The site answered, but without the content that was asked for."""
    error_type = "incomplete_page"


class LoginRequiredError(ConversionError):
    """The page redirects to a login: converting it would print the login form."""
    error_type = "login_required"
    retryable = False

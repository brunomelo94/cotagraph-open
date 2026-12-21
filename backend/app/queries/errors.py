"""Errors raised by query modules and mapped to HTTP once, in app/main.py (ADR-020: routers stay thin)."""


class NotFound(LookupError):
    """The requested entity does not exist in the active read source (HTTP 404)."""


class FilterNotApplicable(ValueError):
    """A filter was given that the requested indicator has no attribute for (HTTP 422)."""

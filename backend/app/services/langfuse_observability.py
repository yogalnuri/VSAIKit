"""Compatibility module alias for the Langfuse infrastructure adapter."""

import sys

from app.infrastructure import langfuse_observability as _adapter

sys.modules[__name__] = _adapter

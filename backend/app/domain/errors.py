class LLMGatewayError(Exception):
    """The configured LLM provider could not complete the request."""


class MCPManagerError(Exception):
    """The MCP server could not complete the requested operation."""


class MCPTimeoutError(MCPManagerError):
    """The MCP operation exceeded its time limit."""


class MCPConfigurationError(MCPManagerError):
    """The MCP server or tool is not enabled or is configured incorrectly."""


class MCPBindingError(ValueError):
    """A resource selected MCP servers or tools outside its allowed configuration."""


class EmbeddingError(Exception):
    """The embedding provider is unavailable or returned invalid vectors."""

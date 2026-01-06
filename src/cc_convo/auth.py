"""Authentication management for Claude Agent SDK."""

import logging
import os

logger = logging.getLogger(__name__)


class ClaudeAuthManager:
    """Manages authentication for Claude Agent SDK - CLI or API key."""

    def __init__(self):
        self.auth_method = self._detect_auth_method()

    def _detect_auth_method(self) -> str:
        """Detect auth method.

        Priority:
        1. Explicit CLAUDE_AUTH_METHOD env var
        2. Default to claude_cli
        """
        explicit = os.getenv("CLAUDE_AUTH_METHOD", "").lower()
        if explicit in ("cli", "claude_cli"):
            return "claude_cli"
        elif explicit in ("api_key", "anthropic"):
            if not os.getenv("ANTHROPIC_API_KEY"):
                logger.warning("CLAUDE_AUTH_METHOD=api_key but ANTHROPIC_API_KEY not set")
            return "anthropic"

        # Default to CLI auth
        return "claude_cli"

    def get_sdk_env_vars(self) -> dict[str, str]:
        """Get env vars to set for SDK. Empty for CLI auth."""
        if self.auth_method == "anthropic":
            key = os.getenv("ANTHROPIC_API_KEY")
            return {"ANTHROPIC_API_KEY": key} if key else {}
        # CLI auth: return empty - let SDK use CLI auth
        return {}


auth_manager = ClaudeAuthManager()

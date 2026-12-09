"""Provider-independent result contracts for payment services and adapters."""
from .results import GatewayResult, GatewayCheckResult

__all__ = ['GatewayResult', 'GatewayCheckResult']

from dataclasses import dataclass


PROVIDER_STATUS = {
    'CRIADO': 'pending',
    'PENDENTE': 'pending',
    'AMBIGUO': 'pending',
    'CONFIRMADO': 'confirmed',
    'FALHADO': 'failed',
    'CANCELADO': 'failed',
    'EXPIRADO': 'failed',
    'REVERTIDO': 'reversed',
}


@dataclass(frozen=True)
class GatewayResult:
    status: str
    reference: str = ''
    detail: str = ''
    provider_state: str = ''
    transaction_reference: str = ''


@dataclass(frozen=True)
class GatewayCheckResult:
    success: bool
    detail: str
    http_status: int | None = None

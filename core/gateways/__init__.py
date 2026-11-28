"""Remote control gateways for VICTOR."""
from .telegram_bot import TelegramGatewayDaemon
from .aster_bridge import AsterPhoneBridge

__all__ = ["TelegramGatewayDaemon", "AsterPhoneBridge"]

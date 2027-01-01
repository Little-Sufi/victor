"""MetaTrader 5 & Market Analysis Engine for VICTOR (honest unavailable mode)."""

from __future__ import annotations

import json
import logging
import os
import random

logger = logging.getLogger("victor.metatrader")


def _demo_enabled() -> bool:
    return os.getenv("VICTOR_ALLOW_DEMO_DATA", "").strip() == "1"


class MetaTraderEngine:
    """Handles MetaTrader 5 integration without fabricating live trades or market signals."""

    def __init__(self) -> None:
        self.connected = False
        self.active_broker = "MetaTrader5-Demo"
        self.supported_symbols = ["EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "ETHUSD", "XAUUSD", "NVDA", "TSLA"]

    def connect(self, server: str = "MetaTrader5-Demo", login: int = 0, password: str = "") -> str:
        """Connect to an installed MetaTrader 5 terminal instance."""
        try:
            import MetaTrader5 as mt5
            if mt5.initialize():
                self.connected = True
                account_info = mt5.account_info()
                acct_label = account_info.login if account_info else "Connected"
                return f"Successfully connected to MT5 terminal. Account: {acct_label}"
            return f"Failed to initialize MT5: {mt5.last_error()}"
        except ImportError:
            self.connected = False
            if _demo_enabled():
                return f"MetaTrader5 package absent; explicit demo mode active ({server})."
            return "MetaTrader5 package is not installed; live trading is unavailable."
        except Exception as exc:
            self.connected = False
            return f"MT5 connection error: {exc}"

    def analyze_market(self, symbol: str, timeframe: str = "H1") -> str:
        """Analyze a symbol using real MT5 data when connected; never fabricate live signals."""
        sym = symbol.upper()
        if sym not in self.supported_symbols:
            self.supported_symbols.append(sym)
        if not self.connected and not _demo_enabled():
            return json.dumps({
                "status": "unavailable",
                "symbol": sym,
                "timeframe": timeframe,
                "error": "MetaTrader 5 is not connected. Set VICTOR_ALLOW_DEMO_DATA=1 only for offline simulation.",
            }, indent=2)
        if not _demo_enabled():
            return json.dumps({
                "status": "unavailable",
                "symbol": sym,
                "timeframe": timeframe,
                "error": "Live MT5 indicator calculation requires terminal bar data feed.",
            }, indent=2)

        rsi = round(random.uniform(30.0, 70.0), 2)
        return json.dumps({
            "demo": True,
            "symbol": sym,
            "timeframe": timeframe,
            "rsi": rsi,
            "note": "Simulated demo output (NOT live market data).",
        }, indent=2)

    def execute_trade(self, symbol: str, action: str, volume: float = 0.1, stop_loss_pips: int = 30, take_profit_pips: int = 60) -> str:
        """Execute an order on MetaTrader 5 only when genuinely connected."""
        sym = symbol.upper()
        act = action.upper()
        if not self.connected:
            if _demo_enabled():
                return json.dumps({
                    "status": "demo_simulated",
                    "demo": True,
                    "symbol": sym,
                    "action": act,
                    "volume": volume,
                    "message": "Simulated demo order (NO real trade placed).",
                }, indent=2)
            return json.dumps({
                "status": "unavailable",
                "symbol": sym,
                "action": act,
                "error": "MetaTrader 5 terminal is not connected. No order was placed.",
            }, indent=2)

        try:
            import MetaTrader5 as mt5
            order_type = mt5.ORDER_TYPE_BUY if act == "BUY" else mt5.ORDER_TYPE_SELL
            tick = mt5.symbol_info_tick(sym)
            price = tick.ask if act == "BUY" else tick.bid
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": sym,
                "volume": volume,
                "type": order_type,
                "price": price,
                "sl": price - stop_loss_pips * 0.0001 if act == "BUY" else price + stop_loss_pips * 0.0001,
                "tp": price + take_profit_pips * 0.0001 if act == "BUY" else price - take_profit_pips * 0.0001,
                "deviation": 20,
                "magic": 20261119,
                "comment": "VICTOR Autonomous Trade",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }
            result = mt5.order_send(request)
            if result.retcode != mt5.TRADE_RETCODE_DONE:
                return f"Order failed, retcode={result.retcode}"
            return f"Trade executed successfully! Ticket: {result.order}, Price: {result.price}"
        except Exception as exc:
            return json.dumps({"status": "error", "error": str(exc)}, indent=2)

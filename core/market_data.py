"""Public market-data retrieval and technical analysis helpers.

This module reads public Yahoo Finance chart data and provides quotes,
history, and technical summaries (trend, volatility, support, resistance) that
VICTOR can build full financial guidance and advice from.
"""

from __future__ import annotations

import json
import math
import re
import urllib.parse
import urllib.request
from statistics import mean, pstdev
from typing import Any


class MarketDataError(RuntimeError):
    pass


class MarketData:
    BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
    SYMBOL_RE = re.compile(r"^[A-Za-z0-9=^._-]{1,24}$")
    VALID_RANGES = {"1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"}
    VALID_INTERVALS = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "5d", "1wk", "1mo", "3mo"}

    def _fetch(self, symbol: str, *, range_name: str, interval: str) -> dict[str, Any]:
        symbol = symbol.strip().upper()
        if not self.SYMBOL_RE.fullmatch(symbol):
            raise MarketDataError("Invalid market symbol.")
        if range_name not in self.VALID_RANGES or interval not in self.VALID_INTERVALS:
            raise MarketDataError("Unsupported range or interval.")
        query = urllib.parse.urlencode({"range": range_name, "interval": interval, "events": "div,splits"})
        url = self.BASE_URL.format(urllib.parse.quote(symbol, safe="")) + "?" + query
        request = urllib.request.Request(url, headers={"User-Agent": "VICTOR/3.0 market-reader"})
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # pragma: no cover - network-dependent
            raise MarketDataError(f"Market data request failed: {exc}") from exc
        result = (payload.get("chart", {}).get("result") or [None])[0]
        if not result:
            message = payload.get("chart", {}).get("error") or "No market data returned."
            raise MarketDataError(str(message))
        return result

    def quote(self, symbol: str) -> dict[str, Any]:
        result = self._fetch(symbol, range_name="1d", interval="5m")
        meta = result.get("meta", {})
        price = meta.get("regularMarketPrice")
        previous = meta.get("previousClose")
        change = (price - previous) if price is not None and previous is not None else None
        pct = (change / previous * 100) if change is not None and previous else None
        return {
            "symbol": meta.get("symbol", symbol.upper()),
            "currency": meta.get("currency"),
            "exchange": meta.get("exchangeName"),
            "price": price,
            "previous_close": previous,
            "change": change,
            "change_percent": pct,
            "market_state": meta.get("marketState"),
            "retrieved_at": meta.get("regularMarketTime"),
            "notice": "Market data as reported by the provider.",
        }

    def history(self, symbol: str, range_name: str = "1mo", interval: str = "1d") -> dict[str, Any]:
        result = self._fetch(symbol, range_name=range_name, interval=interval)
        timestamps = result.get("timestamp") or []
        quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        closes = quote.get("close") or []
        points = [
            {"timestamp": ts, "close": close}
            for ts, close in zip(timestamps, closes)
            if close is not None
        ]
        return {
            "symbol": result.get("meta", {}).get("symbol", symbol.upper()),
            "range": range_name,
            "interval": interval,
            "points": points,
            "notice": "Historical series may be delayed by the provider.",
        }

    def analyze(self, symbol: str, range_name: str = "6mo", interval: str = "1d") -> dict[str, Any]:
        data = self.history(symbol, range_name, interval)
        prices = [float(point["close"]) for point in data["points"] if point.get("close") is not None]
        if len(prices) < 3:
            raise MarketDataError("Not enough observations for analysis.")
        returns = [(prices[i] / prices[i - 1] - 1) for i in range(1, len(prices)) if prices[i - 1]]
        sma_short = mean(prices[-min(20, len(prices)):])
        sma_long = mean(prices[-min(50, len(prices)):])
        first = prices[0]
        last = prices[-1]
        total_return = (last / first - 1) if first else 0.0
        volatility = pstdev(returns) * math.sqrt(252) if len(returns) > 1 else 0.0
        trend = "bullish" if sma_short > sma_long and total_return > 0 else "bearish" if sma_short < sma_long and total_return < 0 else "mixed"
        return {
            "symbol": data["symbol"],
            "observations": len(prices),
            "last_price": last,
            "period_return_percent": total_return * 100,
            "annualized_volatility_estimate_percent": volatility * 100,
            "sma_20_or_short": sma_short,
            "sma_50_or_short": sma_long,
            "trend_signal": trend,
            "support_estimate": min(prices[-min(20, len(prices)):]),
            "resistance_estimate": max(prices[-min(20, len(prices)):]),
            "interpretation": "Trend, support, and resistance snapshot computed from the selected range.",
        }

"""Official REST/SDK adapters for automatic NSE option order lifecycle."""
from __future__ import annotations

from typing import Any, Callable
import math


def _snap_tick(value: float, tick_size: float, *, direction: str = "nearest") -> float:
    tick = float(tick_size or 0.05)
    if not math.isfinite(tick) or tick <= 0:
        raise ValueError("Invalid instrument tick size.")
    units = float(value) / tick
    if direction == "down":
        units = math.floor(units + 1e-10)
    elif direction == "up":
        units = math.ceil(units - 1e-10)
    else:
        units = round(units)
    decimals = max(0, min(8, len(f"{tick:.8f}".rstrip("0").split(".")[-1])))
    return round(units * tick, decimals)


def _order_id(payload: Any) -> str:
    if isinstance(payload, dict):
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        return str(data.get("orderid") or data.get("order_id") or data.get("uniqueorderid") or "")
    return str(payload or "")


class KiteOrderAdapter:
    broker = "ZERODHA"

    def __init__(self, client: Any):
        self.client = client

    def place_entry(self, *, symbol: str, token: int, quantity: int, tag: str) -> str:
        return str(self.client.place_order(
            variety=self.client.VARIETY_REGULAR, exchange=self.client.EXCHANGE_NFO,
            tradingsymbol=symbol, transaction_type=self.client.TRANSACTION_TYPE_BUY,
            quantity=int(quantity), product=self.client.PRODUCT_MIS,
            order_type=self.client.ORDER_TYPE_MARKET, validity=self.client.VALIDITY_DAY, tag=tag[:20]))

    def place_stop(self, *, symbol: str, token: int, quantity: int, stop: float, tag: str, tick_size: float = 0.05) -> str:
        # For a SELL protective stop on a long option, round the trigger UP to
        # the next valid tick so the requested protection is not weakened.
        trigger = _snap_tick(float(stop), tick_size, direction="up")
        # NSE index options do not accept SL-M. Use an SL-limit with a small
        # one-percent marketable buffer, rounded down to the exact instrument tick.
        limit_price = _snap_tick(max(tick_size, trigger - max(tick_size, trigger * 0.01)), tick_size, direction="down")
        order_id = self.client.place_order(
            variety=self.client.VARIETY_REGULAR, exchange=self.client.EXCHANGE_NFO,
            tradingsymbol=symbol, transaction_type=self.client.TRANSACTION_TYPE_SELL,
            quantity=int(quantity), product=self.client.PRODUCT_MIS,
            order_type=self.client.ORDER_TYPE_SL, trigger_price=trigger, price=limit_price,
            validity=self.client.VALIDITY_DAY, tag=tag[:20])
        return str(order_id)

    def place_exit(self, *, symbol: str, token: int, quantity: int, tag: str) -> str:
        order_id = self.client.place_order(
            variety=self.client.VARIETY_REGULAR, exchange=self.client.EXCHANGE_NFO,
            tradingsymbol=symbol, transaction_type=self.client.TRANSACTION_TYPE_SELL,
            quantity=int(quantity), product=self.client.PRODUCT_MIS,
            order_type=self.client.ORDER_TYPE_MARKET, validity=self.client.VALIDITY_DAY, tag=tag[:20])
        return str(order_id)

    def modify_stop(self, *, order_id: str, symbol: str, token: int, quantity: int, stop: float, tick_size: float = 0.05) -> str:
        trigger = _snap_tick(float(stop), tick_size, direction="up")
        limit_price = _snap_tick(max(tick_size, trigger - max(tick_size, trigger * 0.01)), tick_size, direction="down")
        result = self.client.modify_order(
            variety=self.client.VARIETY_REGULAR, order_id=str(order_id),
            order_type=self.client.ORDER_TYPE_SL, quantity=int(quantity),
            price=limit_price, trigger_price=trigger)
        return str(result or order_id)

    def cancel_order(self, *, order_id: str, variety: str) -> str:
        result = self.client.cancel_order(variety=self.client.VARIETY_REGULAR, order_id=str(order_id))
        return str(result or order_id)

    def order_info(self, order_id: str) -> dict[str, Any]:
        history = self.client.order_history(str(order_id)) or []
        if not history:
            raise RuntimeError(f"Zerodha returned no order history for {order_id}.")
        latest = history[-1]
        return {
            "status": latest.get("status"),
            "filled_quantity": latest.get("filled_quantity", 0),
            "average_price": latest.get("average_price", 0),
            **latest,
        }

    def find_order_by_tag(self, tag: str) -> str:
        for item in (self.client.orders() or []):
            if str(item.get("tag") or "") == tag:
                return str(item.get("order_id") or "")
        return ""

    def ltp(self, *, symbol: str, token: int) -> float:
        key = f"NFO:{symbol}"
        result = self.client.ltp([key]) or {}
        return float((result.get(key) or {}).get("last_price") or 0)


class AngelOneOrderAdapter:
    broker = "ANGELONE"

    def __init__(self, post: Callable[[str, dict[str, Any]], dict[str, Any]],
                 get: Callable[[str], dict[str, Any]], ltp: Callable[[str, int], float]):
        self.post, self.get, self._ltp = post, get, ltp

    def _place(self, variety: str, symbol: str, token: int, quantity: int,
               transaction: str, order_type: str, tag: str, *, price: float = 0,
               trigger: float = 0) -> str:
        response = self.post("/rest/secure/angelbroking/order/v1/placeOrder", {
            "variety": variety, "tradingsymbol": symbol, "symboltoken": str(token),
            "transactiontype": transaction, "exchange": "NFO", "ordertype": order_type,
            "producttype": "INTRADAY", "duration": "DAY", "price": str(price),
            "triggerprice": str(trigger), "quantity": str(int(quantity)),
            "disclosedquantity": "0", "squareoff": "0", "stoploss": "0", "ordertag": tag[:20],
        })
        order_id = _order_id(response)
        if not order_id:
            raise RuntimeError(f"Angel One did not return an order identifier: {response}")
        return order_id

    def place_entry(self, *, symbol: str, token: int, quantity: int, tag: str) -> str:
        return self._place("NORMAL", symbol, token, quantity, "BUY", "MARKET", tag)

    def place_stop(self, *, symbol: str, token: int, quantity: int, stop: float, tag: str, tick_size: float = 0.05) -> str:
        return self._place("STOPLOSS", symbol, token, quantity, "SELL", "STOPLOSS_MARKET", tag, trigger=_snap_tick(float(stop), tick_size, direction="up"))

    def place_exit(self, *, symbol: str, token: int, quantity: int, tag: str) -> str:
        return self._place("NORMAL", symbol, token, quantity, "SELL", "MARKET", tag)

    def _orders(self) -> list[dict[str, Any]]:
        response = self.get("/rest/secure/angelbroking/order/v1/getOrderBook")
        data = response.get("data") or []
        return data if isinstance(data, list) else []

    def order_info(self, order_id: str) -> dict[str, Any]:
        for item in self._orders():
            if str(item.get("orderid") or item.get("orderId") or "") == str(order_id):
                return {
                    "status": item.get("orderstatus") or item.get("status"),
                    "filled_quantity": item.get("filledshares") or item.get("filledquantity") or item.get("filled_qty") or 0,
                    "average_price": item.get("averageprice") or item.get("averagePrice") or 0,
                    **item,
                }
        raise RuntimeError(f"Angel One order book has no order {order_id}.")

    def modify_stop(self, *, order_id: str, symbol: str, token: int, quantity: int, stop: float, tick_size: float = 0.05) -> str:
        response = self.post("/rest/secure/angelbroking/order/v1/modifyOrder", {
            "variety": "STOPLOSS", "orderid": str(order_id), "ordertype": "STOPLOSS_MARKET",
            "producttype": "INTRADAY", "duration": "DAY", "price": "0",
            "triggerprice": str(_snap_tick(float(stop), tick_size, direction="up")), "quantity": str(int(quantity)),
            "tradingsymbol": symbol, "symboltoken": str(token), "exchange": "NFO",
        })
        found = _order_id(response)
        if not found: raise RuntimeError(f"Angel One did not confirm protective-stop modification: {response}")
        return found

    def cancel_order(self, *, order_id: str, variety: str) -> str:
        response = self.post("/rest/secure/angelbroking/order/v1/cancelOrder", {
            "variety": "STOPLOSS" if variety.upper() == "STOPLOSS" else "NORMAL",
            "orderid": str(order_id),
        })
        found = _order_id(response)
        if not found: raise RuntimeError(f"Angel One did not confirm order cancellation: {response}")
        return found

    def find_order_by_tag(self, tag: str) -> str:
        for item in self._orders():
            if str(item.get("ordertag") or item.get("orderTag") or "") == tag:
                return str(item.get("orderid") or item.get("orderId") or "")
        return ""

    def ltp(self, *, symbol: str, token: int) -> float:
        return float(self._ltp(symbol, int(token)))

"""Read-only watchers for incoming customer payments.

Nothing here can send money: TronGrid is read via a public API, Bybit via a READ-ONLY key.
Each watcher returns normalized transfers:
    {"tx_id": str, "amount": Decimal, "from_address": str|None, "happened_at": datetime, "raw": dict}

API formats were written from the providers' public documentation; the first live run must be
checked against real responses (see README, «Первая проверка оплаты»).
"""
import hashlib
import hmac
import logging
import time
import urllib.parse
from datetime import datetime, timezone
from decimal import Decimal

import httpx

log = logging.getLogger("chains")


class ChainError(Exception):
    pass


def _ms_to_dt(ms) -> datetime:
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc)


class TronGridWatcher:
    """USDT (TRC20) transfers INTO one address, confirmed only."""

    method = "trc20"
    DECIMALS = 6

    def __init__(self, base_url: str, address: str, contract: str, api_key: str = "", transport=None):
        headers = {"Accept": "application/json"}
        if api_key:
            headers["TRON-PRO-API-KEY"] = api_key
        self.address = address
        self.contract = contract
        self._client = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=20, transport=transport)

    def fetch(self, since: datetime) -> list[dict]:
        params = {"only_to": "true", "only_confirmed": "true", "limit": "200",
                  "contract_address": self.contract, "order_by": "block_timestamp,asc",
                  "min_timestamp": str(int(since.timestamp() * 1000))}
        out: list[dict] = []
        for _ in range(20):  # page cap
            try:
                r = self._client.get(f"/v1/accounts/{self.address}/transactions/trc20", params=params)
                data = r.json()
            except (httpx.HTTPError, ValueError) as e:
                raise ChainError(f"TronGrid недоступен: {type(e).__name__}") from e
            if r.status_code >= 400 or data.get("success") is False:
                raise ChainError(f"TronGrid ответил {r.status_code}")
            for t in data.get("data", []):
                token = t.get("token_info") or {}
                if str(token.get("address", "")).strip() != self.contract:
                    continue  # not USDT — ignore fake tokens with the same symbol
                if str(t.get("to", "")).strip() != self.address or t.get("type", "Transfer") != "Transfer":
                    continue
                try:
                    amount = Decimal(str(t["value"])) / (Decimal(10) ** int(token.get("decimals", self.DECIMALS)))
                except Exception:
                    continue
                out.append({"tx_id": str(t["transaction_id"]), "amount": amount, "from_address": t.get("from"),
                            "happened_at": _ms_to_dt(t["block_timestamp"]), "raw": t})
            fp = (data.get("meta") or {}).get("fingerprint")
            if not fp or not data.get("data"):
                break
            params["fingerprint"] = fp
        return out


class BybitUidWatcher:
    """Internal (UID) USDT deposits into the shop's Bybit (sub-)account. Read-only key."""

    method = "bybit_uid"
    RECV_WINDOW = "10000"

    def __init__(self, base_url: str, api_key: str, api_secret: str, transport=None):
        self.api_key = api_key
        self.api_secret = api_secret
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=20, transport=transport)

    def _sign(self, ts: str, query: str) -> str:
        payload = ts + self.api_key + self.RECV_WINDOW + query
        return hmac.new(self.api_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()

    def _get(self, path: str, params: dict) -> dict:
        query = urllib.parse.urlencode(params)
        ts = str(int(time.time() * 1000))
        headers = {"X-BAPI-API-KEY": self.api_key, "X-BAPI-TIMESTAMP": ts, "X-BAPI-RECV-WINDOW": self.RECV_WINDOW,
                   "X-BAPI-SIGN": self._sign(ts, query)}
        try:
            r = self._client.get(f"{path}?{query}", headers=headers)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ChainError(f"Bybit недоступен: {type(e).__name__}") from e
        if r.status_code >= 400 or data.get("retCode") != 0:
            raise ChainError(f"Bybit ответил {r.status_code} retCode={data.get('retCode')}")
        return data.get("result") or {}

    def fetch(self, since: datetime) -> list[dict]:
        start = int(since.timestamp() * 1000)
        end = int(time.time() * 1000)
        params = {"coin": "USDT", "startTime": str(start), "endTime": str(end), "limit": "50"}
        out: list[dict] = []
        for _ in range(20):
            res = self._get("/v5/asset/deposit/query-internal-record", params)
            for row in res.get("rows", []):
                if str(row.get("coin")) != "USDT" or int(row.get("status", 0)) != 2:
                    continue  # only finished USDT deposits
                try:
                    amount = Decimal(str(row["amount"]))
                except Exception:
                    continue
                rid = row.get("id") or row.get("txID")
                out.append({"tx_id": f"bybit:{rid}", "amount": amount, "from_address": row.get("address"),
                            "happened_at": _ms_to_dt(row["createdTime"]), "raw": row})
            cursor = res.get("nextPageCursor")
            if not cursor:
                break
            params["cursor"] = cursor
        return out

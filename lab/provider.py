"""Single metered call path for planned generation and sessions."""
import json
import os
from decimal import Decimal
from urllib.parse import quote

import httpx
from pydantic import ValidationError
from .ollama import endpoint


class Denied(ValueError):
    pass


class Outage(Exception):
    pass


class InvalidReply(Exception):
    pass


# Standard, uncached text prices per million tokens. No web tools or caching.
# https://developers.openai.com/api/docs/models/gpt-5.4-mini
# https://developers.openai.com/api/docs/models/gpt-5.4
# https://platform.claude.com/docs/en/about-claude/pricing
PRESETS = {
    "openai": {
        "gpt-5.4-mini": dict(input_per_m=.75, output_per_m=4.5, context=400_000),
        "gpt-5.4": dict(input_per_m=2.50, output_per_m=15, context=1_050_000),
    },
    "anthropic": {
        "claude-haiku-4-5-20251001": dict(input_per_m=1, output_per_m=5, context=200_000),
        "claude-sonnet-4-6": dict(input_per_m=3, output_per_m=15, context=1_000_000),
    },
}
API_ROOTS = {"openai":"https://api.openai.com/v1", "anthropic":"https://api.anthropic.com/v1"}


def auth(provider, key):
    if provider == "openai":
        return {"Authorization": "Bearer " + key}
    if provider == "anthropic":
        return {"x-api-key":key,"anthropic-version":"2023-06-01"}
    raise Denied("Unknown provider")


def probe(provider, model, key):
    """Look up the selected model. No generation or site content is involved."""
    if not key or model not in PRESETS.get(provider,{}):
        raise Denied("Select a supported model and enter an API key.")
    try:
        response = httpx.get(API_ROOTS[provider]+"/models/"+quote(model,safe=""),
                             headers=auth(provider,key),timeout=10,trust_env=False,
                             follow_redirects=False)
        response.raise_for_status()
        if not response.json().get("id"):
            raise Denied("The provider did not return a model ID.")
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        message = {401:"The provider rejected the key.",403:"The key cannot view this model.",
                   404:"This model is unavailable to this account.",429:"Provider rate limit reached."}
        raise Denied(message.get(status, f"Model lookup failed (HTTP {status}).")) from None
    except (httpx.HTTPError,AttributeError,json.JSONDecodeError):
        raise Denied("Model lookup failed. Check the connection to the provider.") from None


class Client:
    def __init__(self, settings, *, api_key=None, price=None):
        self.settings = settings
        self._key = api_key
        self._price = price
        self._blocked = None
        self.calls = self.inputs = self.outputs = 0
        self.reserved = Decimal(0)
        self.spent = Decimal(0)
        self.unsettled = 0

    def usage(self):
        return dict(calls=self.calls, input_tokens=self.inputs, output_tokens=self.outputs,
                    spend_usd=float(self.spent), reserved_usd=float(self.reserved),
                    unsettled=self.unsettled)

    def reserve(self, limit, *, dry_run=False):
        s = self.settings
        if s.provider in ("ollama", "deterministic"):
            return None
        try:
            price = self._price
            if price is None:
                overrides = json.loads(os.getenv("SWARM_PRICES", "{}"))
                price = overrides.get(s.provider+"/"+s.model, PRESETS[s.provider].get(s.model))
            inbound, outbound = (Decimal(str(price[k])) for k in ("input_per_m", "output_per_m"))
            context = int(price["context"])
            if not (inbound.is_finite() and outbound.is_finite() and min(inbound, outbound) > 0
                    and context >= limit):
                raise ValueError
        except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
            raise Denied("Missing or invalid model price and context ceiling") from None
        # Reserve the entire configured context, even for a short request.
        hold = (context * inbound + limit * outbound) / 1_000_000
        if self.reserved + self.spent + hold > Decimal(str(s.budget_usd)):
            raise Denied(f"Insufficient authorized budget. Each request needs a hold of USD {hold:.4f}.")
        if dry_run:
            return hold
        self.reserved += hold
        self.unsettled += 1
        return hold, inbound, outbound

    async def ask(self, prompt, record, limit=160):
        if self._blocked:
            raise Denied(self._blocked)
        s = self.settings
        provider = s.provider
        if provider == "deterministic":
            raise Denied("Deterministic sessions cannot call a model")
        schema = record.model_json_schema()
        body = dict(model=s.model, messages=[{"role": "user", "content": prompt}])
        headers = {}
        if provider == "ollama":
            if "cloud" in s.model.lower():
                raise Denied("Ollama must use a local model on loopback")
            url = endpoint() + "/api/chat"
            body.update(stream=False, format=schema, options=dict(temperature=0, num_predict=limit,
                        num_ctx=4096))
            if s.model.startswith(("qwen3:", "gemma4:")):
                body["think"] = False
        else:
            key = self._key if self._key is not None else os.getenv(provider.upper()+"_API_KEY")
            if not key or s.budget_usd <= 0:
                raise Denied("Cloud calls require a key, explicit authorization and a positive budget")
            headers = auth(provider,key)
            limit = max(512,limit)
            if provider == "openai":
                url = API_ROOTS[provider]+"/chat/completions"
                body.update(max_completion_tokens=limit, response_format={"type":"json_object"}, store=False)
                if s.model in PRESETS["openai"]:
                    body["reasoning_effort"] = "none"
                body["messages"][0]["content"] += "\nReturn JSON matching " + json.dumps(schema)
            else:
                url = API_ROOTS[provider]+"/messages"
                body.update(max_tokens=limit, tools=[dict(name="respond",description="Structured output",
                    input_schema=schema)], tool_choice=dict(type="tool", name="respond"))
        if provider in PRESETS and len(json.dumps(body).encode()) > 96_000:
            raise Denied("Input exceeds the short-context price policy.")
        price = self.reserve(limit)
        self.calls += 1
        try:
            async with httpx.AsyncClient(timeout=min(150, s.session_seconds), trust_env=False,
                                         follow_redirects=False) as client:
                response = await client.post(url, json=body, headers=headers)
                response.raise_for_status()
                data = response.json()
            if provider == "ollama":
                tokens = (data.get("prompt_eval_count",0),data.get("eval_count",0))
                raw = data["message"]["content"]
            elif provider == "openai":
                tokens = data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"]
                raw = data["choices"][0]["message"]["content"]
            else:
                tokens = data["usage"]["input_tokens"], data["usage"]["output_tokens"]
                raw = json.dumps(next(b["input"] for b in data["content"]
                                      if b["type"]=="tool_use" and b["name"]=="respond"))
            if any(type(t) is not int or t < 0 for t in tokens):
                raise ValueError
        except (httpx.HTTPError, KeyError, TypeError, IndexError, StopIteration, ValueError) as exc:
            if (price and isinstance(exc,httpx.HTTPStatusError)
                    and exc.response.status_code in (400,401,402,403,404,422)):
                self.reserved -= price[0]
                self.unsettled -= 1
                self._blocked = f"{provider} rejected the request (HTTP {exc.response.status_code}). Check Settings."
                raise Denied(self._blocked) from None
            # A timed-out paid request can still be billed, so keep its full reservation.
            status = f" HTTP {exc.response.status_code}" if isinstance(exc,httpx.HTTPStatusError) else ""
            raise Outage(provider + status + " request failed (" + type(exc).__name__ + ")") from None
        self.inputs += tokens[0]
        self.outputs += tokens[1]
        if price:
            hold, inbound, outbound = price
            cost = (tokens[0]*inbound + tokens[1]*outbound) / 1_000_000
            self.spent += cost
            self.reserved -= hold
            self.unsettled -= 1
            if cost > hold:
                self._blocked = "Usage exceeded configured price bound"
                raise Denied(self._blocked)
        try:
            return record.model_validate_json(raw)
        except (ValidationError, TypeError):
            raise InvalidReply("Model response did not match the required schema") from None

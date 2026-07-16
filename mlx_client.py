"""Client for a local MLX model server (runs natively on the Mac Mini).

`mlx_lm.server` exposes an OpenAI-compatible API, so we just POST to
`{MLX_BASE_URL}/chat/completions`. Every method degrades gracefully: if MLX is
disabled or the server is unreachable, calls return ``None``/``{}`` and the
caller falls back to the regex/keyword heuristics. That means the container
runs perfectly well even with no Mac attached.

We use `requests` (already a dependency) rather than the `openai` SDK to keep
the dependency set minimal.
"""

import json
import logging
import re

import requests

import config

logger = logging.getLogger("scout.mlx")

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(text):
    """Pull the first JSON object out of a model response. Returns {} on failure."""
    if not text:
        return {}
    match = _JSON_RE.search(text)
    if not match:
        return {}
    try:
        return json.loads(match.group(0))
    except (ValueError, TypeError):
        return {}


class MLXClient:
    """Thin wrapper over an OpenAI-compatible MLX chat endpoint."""

    def __init__(self, base_url=None, model=None, api_key=None, timeout=None):
        self.base_url = (base_url if base_url is not None else config.MLX_BASE_URL) or ""
        self.model = model or config.MLX_MODEL
        self.api_key = api_key or config.MLX_API_KEY
        self.timeout = timeout or config.MLX_TIMEOUT_SECONDS
        self.enabled = bool(self.base_url)
        if self.enabled:
            logger.info("MLX enabled: model=%s endpoint=%s", self.model, self.base_url)
        else:
            logger.info("MLX disabled (MLX_BASE_URL unset) — using heuristics only.")

    def _chat(self, system, user, max_tokens=256):
        if not self.enabled:
            return None
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.0,
        }
        try:
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except (requests.RequestException, KeyError, ValueError) as exc:
            logger.warning("MLX request failed (%s); falling back to heuristics.", exc)
            return None

    # --- Enhancement 1: contact enrichment ---------------------------------
    def extract_contact(self, email, context):
        """Return {name, title, is_decision_maker} inferred from text near an email.

        Returns {} if MLX is unavailable or the response can't be parsed.
        """
        system = (
            "You extract contact details from web page text. "
            "Respond with a single compact JSON object and nothing else."
        )
        user = (
            f'Identify the person associated with the email "{email}" in the text below.\n'
            'Return JSON exactly: {"name": string|null, "title": string|null, '
            '"is_decision_maker": boolean}\n'
            "is_decision_maker is true only for founders, C-level, VPs, heads, "
            "directors, or hiring/recruiting roles.\n\n"
            f'Text:\n"""{context[:1500]}"""'
        )
        data = _extract_json(self._chat(system, user, max_tokens=200))
        if not data:
            return {}
        return {
            "name": (data.get("name") or "") if isinstance(data.get("name"), str) else "",
            "title": (data.get("title") or "") if isinstance(data.get("title"), str) else "",
            "is_decision_maker": bool(data.get("is_decision_maker", False)),
        }

    # --- Enhancement 2: relevance classification ---------------------------
    def is_relevant(self, text):
        """True/False if the page is an AI startup in Dubai/UAE, or None if unavailable."""
        system = (
            "You classify web pages. Respond with a single compact JSON object and "
            "nothing else."
        )
        user = (
            "Is this page about an AI / machine-learning company or role that is based "
            "in Dubai or the UAE?\n"
            'Return JSON exactly: {"relevant": boolean}\n\n'
            f'Text:\n"""{text[:2000]}"""'
        )
        data = _extract_json(self._chat(system, user, max_tokens=20))
        if "relevant" not in data:
            return None
        return bool(data["relevant"])

    # --- Enhancement 3: digest summary -------------------------------------
    def summarize_digest(self, contacts):
        """One short paragraph prioritising the most promising contacts, or None."""
        lines = []
        for email, company, name, title, _source, is_dm in contacts:
            tag = " [decision-maker]" if is_dm else ""
            lines.append(f"- {name or '?'} <{email}> @ {company} ({title or 'unknown title'}){tag}")
        listing = "\n".join(lines[:40])
        system = "You are a concise B2B research assistant."
        user = (
            "Below is a list of newly-found business contacts at AI startups in "
            "Dubai/UAE. Write 2-3 sentences highlighting which look most worth "
            "reaching out to first and why. Do not invent details.\n\n"
            f"{listing}"
        )
        result = self._chat(system, user, max_tokens=250)
        return result.strip() if result else None

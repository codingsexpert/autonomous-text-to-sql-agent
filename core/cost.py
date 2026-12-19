"""
core/cost.py - Token usage extraction & estimated USD cost tracking for Groq models.
"""

# Approximate pricing in USD per 1M tokens (input, output) for observability estimates
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "qwen/qwen3.8-27b": (0.29, 0.39),
    "openai/gpt-oss-20b": (0.10, 0.30),
    "allam-2-7b": (0.08, 0.16),
}
DEFAULT_PRICING = (0.20, 0.40)


def extract_token_usage(response) -> tuple[int, int]:
    """Safely extract (input_tokens, output_tokens) from a LangChain AIMessage."""
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict):
        inp = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        out = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
        if inp or out:
            return inp, out

    meta = getattr(response, "response_metadata", None)
    if isinstance(meta, dict):
        token_usage = meta.get("token_usage") or meta.get("usage") or {}
        if isinstance(token_usage, dict):
            inp = int(token_usage.get("prompt_tokens") or token_usage.get("input_tokens") or 0)
            out = int(token_usage.get("completion_tokens") or token_usage.get("output_tokens") or 0)
            return inp, out

    return 0, 0


def estimate_cost_usd(model_slug: str, input_tokens: int, output_tokens: int) -> float:
    """Return estimated cost in USD for a single LLM call."""
    in_price, out_price = MODEL_PRICING_PER_1M.get(model_slug, DEFAULT_PRICING)
    return round((input_tokens * in_price + output_tokens * out_price) / 1_000_000.0, 6)

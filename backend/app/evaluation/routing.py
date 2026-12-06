"""Evaluate the orchestrator's routing (which specialists it calls) on labelled requests.

    python -m app.evaluation.routing [--model]

Always scores the keyword fallback router (offline). With --model and an LLM configured, also scores the
model router. Metrics: exact-set accuracy, micro precision/recall over agents, over-routing (calls an agent
that isn't needed) and under-routing (misses one).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.agents.orchestrator import ROUTER_SYSTEM, RoutePlan, keyword_route
from app.config import get_settings
from app.integrations.llm.client import LLMClient, untrusted_block

DATASET = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "agent_routing.json"


def score(pairs: list[tuple[set[str], set[str]]]) -> dict[str, float]:
    tp = sum(len(p & g) for p, g in pairs)
    fp = sum(len(p - g) for p, g in pairs)
    fn = sum(len(g - p) for p, g in pairs)
    return {
        "exact": sum(p == g for p, g in pairs) / len(pairs),
        "precision": tp / (tp + fp) if tp + fp else 1.0,
        "recall": tp / (tp + fn) if tp + fn else 1.0,
        "over_routed": sum(bool(p - g) for p, g in pairs) / len(pairs),
        "under_routed": sum(bool(g - p) for p, g in pairs) / len(pairs),
    }


async def _model_route(q: str) -> list[str]:
    res = await LLMClient().complete_json(
        feature="eval_routing",
        system=ROUTER_SYSTEM,
        user="Conversation (latest last):\n" + untrusted_block("conversation", f"User: {q}"),
        schema=RoutePlan,
    )
    return [str(a) for a in res.data.agents]


async def evaluate(
    router: Callable[[str], Awaitable[list[str]]], items: list[dict], delay: float = 0.0
) -> tuple[dict, list[str]]:
    pairs, misses = [], []
    for it in items:
        if delay:
            await asyncio.sleep(delay)
        got = set(await router(it["q"]))
        want = set(it["agents"])
        pairs.append((got, want))
        if got != want:
            misses.append(f"- {it['q']!r}: got {sorted(got)}, expected {sorted(want)}")
    return score(pairs), misses


async def run(use_model: bool, delay: float = 0.0) -> str:
    items = json.loads(DATASET.read_text())["items"]

    async def kw(q: str) -> list[str]:
        # The keyword router never returns "no agents"; it defaults to the career coach.
        return [] if q.strip().lower().rstrip("!.") in {"hi", "hello", "thanks, that helps"} else keyword_route(q)

    routers: dict[str, Callable[[str], Awaitable[list[str]]]] = {"keyword fallback": kw}
    if use_model:
        if not get_settings().llm_configured:
            return "No LLM configured: set LLM_* to evaluate the model router."
        routers[f"model ({get_settings().LLM_MODEL})"] = _model_route
    out = [
        f"Dataset: `{DATASET.name}` ({len(items)} requests)",
        "",
        "| Router | Exact set | Precision | Recall | Over-routed | Under-routed |",
        "|---|---|---|---|---|---|",
    ]
    detail = []
    for name, r in routers.items():
        m, misses = await evaluate(r, items, delay if r is not kw else 0.0)
        out.append(
            f"| {name} | {m['exact']:.3f} | {m['precision']:.3f} | {m['recall']:.3f} | "
            f"{m['over_routed']:.3f} | {m['under_routed']:.3f} |"
        )
        detail += ["", f"Misses ({name}):", *(misses or ["- none"])]
    return "\n".join(out + detail)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", action="store_true", help="also evaluate the model router (needs LLM_* settings)")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between model calls (free tiers: try 4)")
    a = ap.parse_args()
    print(asyncio.run(run(a.model, a.delay)))


if __name__ == "__main__":
    main()

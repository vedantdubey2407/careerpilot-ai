"""Operator commands. Usage:
python -m app.cli ingest [--force] [--provider NAME ...]
python -m app.cli reembed          # embed active jobs missing a vector for the configured model
python -m app.cli sources          # show provider configuration and last runs
python -m app.cli usage [--days N] # AI calls, failures, latency and tokens across all users (no content)
"""

from __future__ import annotations

import argparse
import asyncio

from app.database.session import dispose_engine, get_sessionmaker
from app.utils.logging import configure_logging


async def _main(args: argparse.Namespace) -> None:
    from app.integrations.jobs import enabled_providers
    from app.services.jobs.ingestion import IngestionService, embed_jobs

    async with get_sessionmaker()() as db:
        if args.cmd == "ingest":
            providers = [p for p in enabled_providers() if not args.provider or p.name in args.provider]
            if not providers:
                print("No job providers are enabled. See .env.example (REMOTIVE_ENABLED, GREENHOUSE_BOARDS, ...).")
            runs = await IngestionService(db).run(providers, force=args.force) if providers else []
            if providers and not runs:
                print(
                    "Another ingestion is already running (the worker starts one when it boots). "
                    "Its progress is in the worker logs; run this again after it finishes to fetch anything new."
                )
            for r in runs:
                print(
                    f"{r.source:<10} {r.scope or '':<34} {r.status.value:<9} fetched={r.fetched} new={r.created} "
                    f"updated={r.updated} expired={r.expired} dup={r.duplicates} embedded={r.embedded}"
                    + (f"\n           note: {r.error}" if r.error else "")
                )
        elif args.cmd == "reembed":
            print(f"embedded {await embed_jobs(db, None)} jobs")
        elif args.cmd == "usage":
            from app.services.analytics import ai_usage

            print(format_usage(await ai_usage(db, None, args.days)))
        elif args.cmd == "sources":
            for p in enabled_providers():
                print(p.name, p.scopes())
    await dispose_engine()


def format_usage(u: dict) -> str:
    t = u["totals"]
    cost = f"${t['cost_usd']:.4f}" if t["cost_usd"] is not None else "not configured (LLM_COST_*_PER_MTOK)"
    lines = [
        f"AI usage, last {u['days']} days, {u['scope']}: {t['calls']} calls, {t['failed']} failed, "
        f"{t['input_tokens']:,} in / {t['output_tokens']:,} out tokens, cost {cost}",
        "",
        f"{'feature':<24}{'calls':>7}{'failed':>8}{'p50 ms':>9}{'p95 ms':>9}{'tokens in':>12}{'out':>9}  errors",
    ]
    for f in u["features"]:
        errs = ", ".join(f"{k}={v}" for k, v in f["errors"].items())
        lines.append(
            f"{f['feature']:<24}{f['calls']:>7}{f['failed']:>8}{f['p50_ms'] or '-':>9}{f['p95_ms'] or '-':>9}"
            f"{f['input_tokens']:>12,}{f['output_tokens']:>9,}  {errs}"
        )
    a = u["assistant"]
    lines += [
        "",
        f"Assistant runs: {a['runs']} ({a['runs_with_failures']} with a failed step), tool calls {a['tool_calls']}",
    ]
    lines += [f"  {x['tool']:<28}{x['calls']:>5} calls{x['failed']:>4} failed" for x in a["tools"]]
    return "\n".join(lines)


def main() -> None:
    configure_logging("WARNING", json=False)
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest")
    ing.add_argument("--force", action="store_true")
    ing.add_argument("--provider", action="append")
    sub.add_parser("reembed")
    sub.add_parser("sources")
    us = sub.add_parser("usage")
    us.add_argument("--days", type=int, default=7)
    asyncio.run(_main(ap.parse_args()))


if __name__ == "__main__":
    main()

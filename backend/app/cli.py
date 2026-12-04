"""Operator commands. Usage:
python -m app.cli ingest [--force] [--provider NAME ...]
python -m app.cli reembed          # embed active jobs missing a vector for the configured model
python -m app.cli sources          # show provider configuration and last runs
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
            for r in await IngestionService(db).run(providers, force=args.force):
                print(
                    f"{r.source:<10} {r.scope or '':<34} {r.status.value:<9} fetched={r.fetched} new={r.created} "
                    f"updated={r.updated} expired={r.expired} dup={r.duplicates} embedded={r.embedded}"
                    + (f"\n           note: {r.error}" if r.error else "")
                )
        elif args.cmd == "reembed":
            print(f"embedded {await embed_jobs(db, None)} jobs")
        elif args.cmd == "sources":
            for p in enabled_providers():
                print(p.name, p.scopes())
    await dispose_engine()


def main() -> None:
    configure_logging("WARNING", json=False)
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest")
    ing.add_argument("--force", action="store_true")
    ing.add_argument("--provider", action="append")
    sub.add_parser("reembed")
    sub.add_parser("sources")
    asyncio.run(_main(ap.parse_args()))


if __name__ == "__main__":
    main()

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Add project root to sys.path so 'app' can be imported when running script directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.workers.composition import build_knowledge_base_service

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("seed_knowledge_chunks")


async def main():
    parser = argparse.ArgumentParser(
        description="Seed and Sync Knowledge Chunks into PostgreSQL"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-embed and overwrite all chunks regardless of existing hashes",
    )
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Path to a single rubric JSON file to seed",
    )
    parser.add_argument(
        "--dir",
        type=str,
        default="data/seed_rubrics",
        help="Directory containing rubric JSON files",
    )
    args = parser.parse_args()

    target_path = args.file if args.file else args.dir

    logger.info("=== Knowledge Base Admin Sync Tool ===")
    logger.info("Target path: %s", target_path)
    logger.info("Force reindex mode: %s", args.force)

    settings = get_settings()
    kb_service = build_knowledge_base_service(settings)

    synced = await kb_service.sync_seed_rubrics(
        seed_dir_path=target_path,
        force_reindex=args.force,
    )
    logger.info(
        "=== Sync finished. Total chunks newly embedded/upserted: %d ===", synced
    )


if __name__ == "__main__":
    asyncio.run(main())

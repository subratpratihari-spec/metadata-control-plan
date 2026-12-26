import argparse
import logging

from services.metadata_repository import update_contract_status


logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Update the PostgreSQL contract registry status from CI."
    )
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--status",
        required=True,
        choices=("VALIDATED", "FAILED", "MERGED"),
    )
    parser.add_argument("--source", default="GITHUB_ACTIONS")
    parser.add_argument("--event-type", default="STATUS_CHANGED")
    parser.add_argument("--message", default=None)
    args = parser.parse_args()

    try:
        update_contract_status(
            request_id=args.request_id,
            status=args.status,
            source=args.source,
            event_type=args.event_type,
            message=args.message,
        )
    except Exception:
        logger.exception(
            "Could not update contract registry status for request_id=%s",
            args.request_id,
        )
        return 1

    logger.info(
        "Registry status updated | request_id=%s | status=%s | source=%s",
        args.request_id,
        args.status,
        args.source,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

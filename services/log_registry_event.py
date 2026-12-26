import argparse
import logging

from services.metadata_repository import log_contract_event


logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Append a CI/CD event to the PostgreSQL contract event log."
    )
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--source", default="GITHUB_ACTIONS")
    parser.add_argument("--event-type", required=True)
    parser.add_argument("--message", required=True)
    parser.add_argument("--status", default=None)
    args = parser.parse_args()

    try:
        log_contract_event(
            request_id=args.request_id,
            source=args.source,
            event_type=args.event_type,
            message=args.message,
            status=args.status,
        )
    except Exception:
        logger.exception(
            "Could not append event for request_id=%s event_type=%s",
            args.request_id,
            args.event_type,
        )
        return 1

    logger.info(
        "Event recorded | request_id=%s | source=%s | type=%s | status=%s",
        args.request_id,
        args.source,
        args.event_type,
        args.status or "N/A",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

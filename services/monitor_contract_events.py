import argparse
import json
import sys
import time
from datetime import datetime

from services.metadata_repository import fetch_contract_events


def render_event(event: dict) -> None:
    timestamp = event["created_at"]
    if isinstance(timestamp, datetime):
        timestamp_text = timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    else:
        timestamp_text = str(timestamp)

    status = f" [{event['status']}]" if event.get("status") else ""
    print(
        f"{timestamp_text} | {event['source']:<14} | "
        f"{event['event_type']:<24}{status} | "
        f"{event['request_id']} | {event['message']}",
        flush=True,
    )

    event_data = event.get("event_data") or {}
    if event_data:
        print(f"    details: {json.dumps(event_data, default=str)}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Replay stored contract events and then continuously monitor "
            "the PostgreSQL event log."
        )
    )
    parser.add_argument(
        "--request-id",
        help="Monitor one request. Omit to monitor all contract requests.",
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=2.0,
        help="Polling interval in seconds (default: 2).",
    )
    parser.add_argument(
        "--after-id",
        type=int,
        default=0,
        help="Resume after a known event ID (default: replay all history).",
    )
    args = parser.parse_args()

    if args.poll_seconds < 0.5:
        parser.error("--poll-seconds must be at least 0.5")
    if args.after_id < 0:
        parser.error("--after-id cannot be negative")

    print("=" * 110)
    print("METADATA CONTROL PLANE | UNIFIED EXECUTION MONITOR")
    print(f"Request filter: {args.request_id or 'ALL'}")
    print("Replaying stored events, then listening for new events. Press Ctrl+C to stop.")
    print("=" * 110, flush=True)

    last_id = args.after_id
    try:
        while True:
            events = fetch_contract_events(
                after_id=last_id,
                request_id=args.request_id,
                limit=200,
            )

            for event in events:
                render_event(event)
                last_id = max(last_id, int(event["id"]))

            if not events:
                time.sleep(args.poll_seconds)

    except KeyboardInterrupt:
        print("\nMonitor stopped.", flush=True)
        return 0
    except Exception as error:
        print(f"MONITOR ERROR: {error}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

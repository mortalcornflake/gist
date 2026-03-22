#!/usr/bin/env python3
"""Gist analytics CLI report.

Usage:
    python analytics_report.py              # Last 7 days
    python analytics_report.py --days 30    # Last 30 days
    python analytics_report.py --all        # All time
"""

import argparse
import json
import sys
from pathlib import Path

# Add backend to path for analytics import
sys.path.insert(0, str(Path(__file__).parent))
import analytics


def main():
    parser = argparse.ArgumentParser(description="Gist analytics report")
    parser.add_argument("--days", type=int, default=7, help="Number of days to report on")
    parser.add_argument("--all", action="store_true", help="Report on all time")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    days = 36500 if args.all else args.days
    summary = analytics.get_summary(days=days)

    if args.json:
        print(json.dumps(summary, indent=2))
        return

    period = "all time" if args.all else f"last {days} days"
    print(f"\n{'='*50}")
    print(f"  GIST ANALYTICS — {period}")
    print(f"{'='*50}\n")

    s = summary["sessions"]
    print(f"  Sessions created:     {s['total_created']}")
    print(f"  Sessions with exchanges: {s['with_exchanges']}")

    e = summary["exchanges"]
    print(f"\n  Total exchanges:      {e['total']}")
    print(f"  Avg per session:      {e['avg_per_session']}")

    if e["per_session"]:
        print(f"\n  Top sessions by exchanges:")
        for item in e["per_session"][:10]:
            print(f"    {item['session_id'][:30]:30s}  {item['count']:>4}")

    v = summary["visitors"]
    print(f"\n  Unique visitors:      {v['unique']}")
    print(f"  Returning visitors:   {v['returning']}")
    print(f"  Page views:           {v['page_views']}")

    u = summary["users_by_ip"]
    print(f"\n  Unique IPs (users):   {u['unique']}")
    print(f"  Returning IPs:        {u['returning']}")

    if summary["languages"]:
        print(f"\n  Languages:")
        for lang in summary["languages"]:
            print(f"    {lang['language']:20s}  {lang['count']:>4}")

    if summary["geography"]:
        print(f"\n  Geographic clusters:")
        for geo in summary["geography"]:
            print(f"    ({geo['lat']:>7.1f}, {geo['lng']:>8.1f})  {geo['count']:>4} exchanges")

    wtp = summary.get("wtp_survey", {})
    if wtp.get("shown", 0) > 0 or wtp.get("responses"):
        print(f"\n  WTP Survey:")
        print(f"    Shown:              {wtp.get('shown', 0)}")
        print(f"    Dismissed:          {wtp.get('dismissed', 0)}")
        if wtp.get("responses"):
            total_responses = sum(r["count"] for r in wtp["responses"])
            print(f"    Responses:          {total_responses}")
            for r in wtp["responses"]:
                pct = round(r["count"] / total_responses * 100) if total_responses else 0
                print(f"      {r['answer']:20s}  {r['count']:>4}  ({pct}%)")

    print(f"\n{'='*50}\n")


if __name__ == "__main__":
    main()

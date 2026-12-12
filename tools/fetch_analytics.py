"""Real YouTube Analytics numbers for a channel - READ-ONLY.

    python tools/fetch_analytics.py --channel my_channel
    python tools/fetch_analytics.py --channel my_channel --days 90
    python tools/fetch_analytics.py --all          (only channels already authorised)

WHAT THE API DOES NOT GIVE YOU: `impressions` and
`impressionsClickThroughRate` do not exist for a normal channel in the YouTube
Analytics API - asking for them fails the whole query ("Unknown identifier").
Impressions and CTR live only in YouTube Studio. The first version of this
tool asked for them and never worked once.

WHAT IT GIVES YOU INSTEAD: `averageViewPercentage`, which is the better metric
when you are working on the SCRIPT prompts. CTR judges the thumbnail and the
title; view percentage judges the story - do people stay once they click.
Plus the traffic-source split (search / suggested / external), the most
direct check of whatever you assumed about the niche.

Scopes are read-only (yt-analytics.readonly + youtube.readonly) and the token
is a SEPARATE file from the upload token (analytics_token.json) - an analysis
tool has no reason to be able to change a video. The first run opens a
one-time Google consent screen per channel.

A snapshot is written to channels/<key>/state/analytics_snapshot.json: take
one before and one after a prompt change, so "did it actually get better" is
answered with data instead of a feeling.
"""

import argparse
import json
import os
from datetime import date, timedelta

import _bootstrap  # noqa: F401
from core import youtube as yt
from core.channel import list_channels, resolve_channel
from core.util import setup_console

SCOPES = [
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.readonly",
]
METRICS = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes"
DEFAULT_DAYS = 45


def query(analytics, start, end, metrics, dimension, sort, limit=None):
    """One report; an unsupported dimension returns [] instead of failing the rest."""
    kwargs = dict(ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
                  metrics=metrics, dimensions=dimension, sort=sort)
    if limit:
        kwargs["maxResults"] = limit
    try:
        return analytics.reports().query(**kwargs).execute().get("rows", [])
    except Exception as exc:
        print(f"  ({dimension} report unavailable: {str(exc)[:90]})")
        return []


def video_meta(youtube, ids):
    out = {}
    for i in range(0, len(ids), 50):
        for item in youtube.videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute().get("items", []):
            out[item["id"]] = {"title": item["snippet"]["title"],
                               "published_at": item["snippet"].get("publishedAt")}
    return out


def run(channel, days, allow_prompt=True):
    paths = channel.paths
    end = date.today()
    start = end - timedelta(days=days)
    print("=" * 78)
    print(f"{channel.name}   {start} -> {end}")
    print("=" * 78)
    if not allow_prompt and not os.path.exists(paths.analytics_token):
        print(f"  no analytics token yet - skipped. Authorise once with:\n"
              f"     python tools/fetch_analytics.py --channel {channel.key}\n")
        return False
    analytics = yt.get_service(paths.client_secret, paths.analytics_token, SCOPES, "youtubeAnalytics", "v2")
    youtube = yt.get_service(paths.client_secret, paths.analytics_token, SCOPES)

    daily = query(analytics, start, end, METRICS, "day", "day")
    print("\nDAILY TREND (last 10 days)")
    for day, views, minutes, avg_dur, avg_pct, subs, likes in daily[-10:]:
        print(f"  {day}  views={views:>5}  minutes={minutes:>6}  avg={avg_dur:>5}s  "
              f"viewed={avg_pct:>5.1f}%  subs={subs:>+3}")
    if not daily:
        print("  (no data in this range)")

    rows = query(analytics, start, end, METRICS, "video", "-views", 50)
    meta = video_meta(youtube, [r[0] for r in rows]) if rows else {}
    results = []
    for vid, views, minutes, avg_dur, avg_pct, subs, likes in rows:
        info = meta.get(vid, {})
        results.append({"video_id": vid, "title": info.get("title", "?"),
                        "published_at": info.get("published_at", "?"), "views": views,
                        "minutes_watched": minutes, "avg_view_seconds": avg_dur,
                        "avg_view_percent": avg_pct, "subscribers_gained": subs, "likes": likes})
    results.sort(key=lambda r: r["published_at"] or "")
    print("\nPER VIDEO (by publish date - script changes show up here)")
    for r in results:
        print(f"  {(r['published_at'] or '?')[:10]}  views={r['views']:>5}  viewed={r['avg_view_percent']:>5.1f}%"
              f"  avg={r['avg_view_seconds']:>5}s  subs={r['subscribers_gained']:>+3}  {r['title'][:46]}")
    if results:
        pcts = [r["avg_view_percent"] for r in results]
        print(f"\n  average viewed {sum(pcts) / len(pcts):.1f}%   best {max(pcts):.1f}%   worst {min(pcts):.1f}%")

    traffic = query(analytics, start, end, "views", "insightTrafficSourceType", "-views")
    if traffic:
        total = sum(r[1] for r in traffic) or 1
        print("\nTRAFFIC SOURCES")
        for source, views in traffic[:6]:
            print(f"  {source:<26} {views:>7}  ({views / total * 100:>4.1f}%)")

    with open(paths.analytics_snapshot, "w", encoding="utf-8") as handle:
        json.dump({"channel": channel.name, "start_date": start.isoformat(), "end_date": end.isoformat(),
                   "note": "impressions/CTR are not in this API - see YouTube Studio",
                   "daily_trend": daily, "per_video": results, "traffic_sources": traffic},
                  handle, ensure_ascii=False, indent=2)
    print(f"\n  snapshot -> {paths.analytics_snapshot}\n")
    return True


def main():
    setup_console()
    parser = argparse.ArgumentParser(description="Channel analytics report (read-only)")
    parser.add_argument("--channel")
    parser.add_argument("--all", action="store_true", help="every channel that already has a token")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    args = parser.parse_args()
    if args.all:
        # never opens several consent screens in a row
        done = sum(1 for key in list_channels() if run(resolve_channel(key), args.days, allow_prompt=False))
        print(f"{done} channel(s) reported")
    else:
        run(resolve_channel(args.channel), args.days)


if __name__ == "__main__":
    main()

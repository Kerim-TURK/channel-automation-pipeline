"""YouTube Data API: login, scheduling, upload, playlist, thumbnail.

Scheduling reads the channel's REAL latest video date (published or
scheduled) from YouTube on every run instead of keeping a local counter - a
local counter did not know when a video was deleted or rescheduled by hand
in Studio, and handed out wrong dates. Plus a past-slot guard: YouTube does
NOT reject a publishAt in the past, it publishes immediately. That happened
on a relaunched channel whose last old video was months old ("latest + 2
days" was still in the past) - the first upload went public unscheduled.

Quota: a new Google Cloud project gets 10,000 units/day and an upload costs
about 1,600 - roughly six uploads a day. The step stops cleanly on a quota
error; it resets at midnight Pacific time.
"""

import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

UPLOAD_SCOPES = ["https://www.googleapis.com/auth/youtube"]


def get_service(client_secret_path, token_path, scopes=None, api="youtube", version="v3"):
    scopes = scopes or UPLOAD_SCOPES
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, scopes)
    if not creds or not creds.valid:
        refreshed = False
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                refreshed = True
            except RefreshError as exc:
                # A consent screen left in "Testing" mode expires refresh
                # tokens after 7 days - fall back to a fresh browser consent
                # instead of crashing.
                print(f"    Token refresh failed ({exc}); asking for consent in the browser again...")
        if not refreshed:
            if not os.path.exists(client_secret_path):
                raise SystemExit(
                    f"OAuth client file not found: {client_secret_path}\n"
                    "Create a Desktop-app OAuth client in Google Cloud Console (YouTube Data "
                    "API v3 enabled), download the JSON and save it under exactly this name. "
                    "SETUP.md section 5 walks through it.")
            flow = InstalledAppFlow.from_client_secrets_file(client_secret_path, scopes)
            creds = flow.run_local_server(port=0)
        with open(token_path, "w", encoding="utf-8") as handle:
            handle.write(creds.to_json())
    return build(api, version, credentials=creds)


def channel_title(youtube):
    """Which channel this login uploads to - one Google account can manage
    several, and a wrong-channel upload should be caught before it happens."""
    items = youtube.channels().list(part="snippet", mine=True).execute().get("items", [])
    return items[0]["snippet"]["title"] if items else None


def find_playlist(youtube, title):
    request = youtube.playlists().list(part="snippet", mine=True, maxResults=50)
    while request is not None:
        response = request.execute()
        for item in response.get("items", []):
            if item["snippet"]["title"] == title:
                return item["id"]
        request = youtube.playlists().list_next(request, response)
    return None


def find_or_create_playlist(youtube, title, description="", language=None):
    """Looked up by NAME, not a pasted id (an id goes stale the moment the
    playlist is recreated). Created when missing - the first run should set
    the channel up, not merely report that it is not set up."""
    if not title:
        return None
    playlist_id = find_playlist(youtube, title)
    if playlist_id:
        return playlist_id
    snippet = {"title": title, "description": description or ""}
    if language:
        snippet["defaultLanguage"] = language
    created = youtube.playlists().insert(part="snippet,status", body={
        "snippet": snippet, "status": {"privacyStatus": "public"}}).execute()
    print(f"Playlist created: {title}")
    return created["id"]


def add_to_playlist(youtube, playlist_id, video_id):
    youtube.playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": playlist_id,
        "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()


def latest_video_datetime(youtube):
    """Latest publishAt (scheduled) or publishedAt (public) across ALL uploads."""
    items = youtube.channels().list(part="contentDetails", mine=True).execute().get("items", [])
    if not items:
        return None
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while True:
        response = youtube.playlistItems().list(part="contentDetails", playlistId=uploads,
                                                maxResults=50, pageToken=token).execute()
        ids += [item["contentDetails"]["videoId"] for item in response.get("items", [])]
        token = response.get("nextPageToken")
        if not token:
            break
    latest = None
    for i in range(0, len(ids), 50):
        response = youtube.videos().list(part="snippet,status", id=",".join(ids[i:i + 50])).execute()
        for item in response.get("items", []):
            raw = item["status"].get("publishAt") or item["snippet"].get("publishedAt")
            if raw:
                moment = datetime.strptime(raw[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                if latest is None or moment > latest:
                    latest = moment
    return latest


def compute_publish_slot(latest, profile, now=None):
    """Pure scheduling logic (tested by tools/selftest.py). Returns
    (utc_iso_string, local_datetime, warning_or_None)."""
    tz = ZoneInfo(profile.SCHEDULE_TIMEZONE)
    now_local = (now or datetime.now(timezone.utc)).astimezone(tz)
    if latest is not None:
        next_day = latest.astimezone(tz).date() + timedelta(days=int(profile.SCHEDULE_EVERY_N_DAYS))
    else:
        start = profile.SCHEDULE_START_DATE
        next_day = date.fromisoformat(start) if isinstance(start, str) else (start or now_local.date())
    slot = datetime(next_day.year, next_day.month, next_day.day, int(profile.SCHEDULE_HOUR), 0, 0, tzinfo=tz)
    warning = None
    earliest = now_local + timedelta(minutes=int(profile.SCHEDULE_MIN_LEAD_MINUTES))
    if slot <= earliest:
        stale = slot
        slot = now_local.replace(hour=int(profile.SCHEDULE_HOUR), minute=0, second=0, microsecond=0)
        if slot <= earliest:
            slot += timedelta(days=1)
        warning = (f"the computed slot {stale:%Y-%m-%d %H:%M} was in the past (YouTube would have "
                   f"published immediately) - moved to the next free {profile.SCHEDULE_HOUR}:00")
    return slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), slot, warning


def next_publish_slot(youtube, profile):
    utc, local, warning = compute_publish_slot(latest_video_datetime(youtube), profile)
    if warning:
        print(f"    WARNING: {warning}")
    return utc, local.strftime("%d %B %Y %H:%M %Z")


def upload(youtube, video_path, title, description, tags, publish_at, profile):
    snippet = {"title": title[:100], "description": description[:5000],
               "tags": tags, "categoryId": str(profile.CATEGORY_ID)}
    if profile.LANGUAGE:
        # Both, deliberately: defaultLanguage describes title/description,
        # defaultAudioLanguage what is spoken - YouTube uses the second for
        # auto-captions and translation offers.
        snippet["defaultLanguage"] = profile.LANGUAGE
        snippet["defaultAudioLanguage"] = profile.LANGUAGE
    body = {
        "snippet": snippet,
        "status": {
            "privacyStatus": "private",  # required with publishAt; YouTube flips it public on time
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": bool(profile.MADE_FOR_KIDS),
            "containsSyntheticMedia": bool(profile.CONTAINS_SYNTHETIC_MEDIA),
        },
        # Studio's "paid promotion" answer lives in its own part - it must be
        # named in part= below or the API silently ignores it.
        "paidProductPlacementDetails": {"hasPaidProductPlacement": bool(profile.HAS_PAID_PRODUCT_PLACEMENT)},
    }
    media = MediaFileUpload(video_path, chunksize=10 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status,paidProductPlacementDetails",
                                      body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"    Uploading... {int(status.progress() * 100)}%")
    return response["id"]


def set_thumbnail(youtube, video_id, path):
    """Never fails the upload - the video is live by now; YouTube's auto frame
    beats a crashed run."""
    try:
        youtube.thumbnails().set(videoId=video_id,
                                 media_body=MediaFileUpload(path, mimetype="image/jpeg")).execute()
        return True
    except Exception as exc:
        print(f"    WARNING: thumbnail upload failed: {exc}")
        return False


def is_quota_error(exc):
    return isinstance(exc, HttpError) and exc.resp.status == 403 and "quota" in str(exc).lower()

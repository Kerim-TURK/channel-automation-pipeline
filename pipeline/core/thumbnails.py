"""Thumbnail image: the channel's house style (profile.THUMBNAIL_STYLES) filled
with this video's design fields, plus universal rules every thumbnail gets.

One style = a fixed house look (the consistency IS the brand in a grid).
Several styles = rotating visual directions; the last few used are skipped,
so neighbours in the channel grid never share a look. Rules that are the same
for every channel are appended here, each one added after a real failure:
  * bottom-right kept clear - YouTube prints the duration badge there and text
    under it is unreadable;
  * a reserved corner for a composited logo - "keep the corner clear" alone
    was NOT enough, headlines rendered straight through it until text
    placement was explicitly bounded;
  * text size stated numerically - "large" was read conservatively and
    headlines were legible full-size but invisible at 120x68 px;
  * total text load - two long text blocks on one thumbnail read as a wall;
  * legibility backstop - independent random axes produced gold hollow
    letters on an orange sky that vanished;
  * a bright hero subject - a dark object on a dark background is a blank
    thumbnail nobody clicks;
  * no real person's likeness - the channels never fabricate a photoreal face.
The logo is composited locally with Pillow, never drawn by the image model,
so it is pixel-identical on every video (a model misspells a channel name
often enough that it stops being a brand mark).
"""

import base64
import os

import pipeline_config as cfg
from core.variety import History

ALLOWED_QUALITIES = ("low",)


def checked_quality():
    """Image quality is LOCKED to low. The measured difference at thumbnail size
    was not worth 10-20x the cost, and a thumbnail that looks "simple" has
    always been a composition problem, not a quality problem. To change this,
    edit ALLOWED_QUALITIES above on purpose."""
    quality = cfg.IMAGE_QUALITY
    if quality not in ALLOWED_QUALITIES:
        raise SystemExit(f"IMAGE_QUALITY={quality!r} is not allowed; it is locked to 'low'. "
                         "See core/thumbnails.py.")
    return quality


class _Blank(dict):
    def __missing__(self, key):
        return ""


def universal_rules(profile):
    rules = [
        "Keep the bottom-right corner free of text and important detail - YouTube overlays the video duration there.",
        "Every piece of text must be readable at real thumbnail size (about 120x68 pixels on a phone): the headline occupies at least a quarter of the frame height - when in doubt, bigger, not more elegant.",
        "Total text load: the headline plus at most one very short secondary line - never a wall of text.",
        "Whatever the colour treatment, the headline must stay clearly legible against the exact image behind it - add a strong dark edge, shadow or subtle backing if the colours are close.",
        "The main subject is the one clearly and brightly lit thing in the frame, with real surface detail visible - never a dark, flat silhouette lost in a dark background.",
        "Render the headline exactly as written, correctly spelled, and never add a dash, hyphen or other separator character.",
        "No watermark, no signature, no UI elements, no text other than the headline.",
    ]
    if getattr(profile, "NO_REAL_PERSON_LIKENESS", True):
        rules.append("Never render a recognisable likeness of any real, identifiable person. Any human figure is small, anonymous and faceless, seen from behind or in silhouette.")
    logo = profile.CHANNEL_LOGO or {}
    if logo.get("path"):
        corner = logo.get("corner", "top-right").replace("-", " ")
        rules.append(f"Keep the {corner} corner empty and plain - a channel badge is composited there afterwards. "
                     "No text or headline may extend into that corner: keep all text within the other two thirds of the width on that side.")
    rules += list(profile.THUMBNAIL_RULES_EXTRA)
    return "\n".join(f"- {r}" for r in rules)


def pick_style(channel):
    styles = channel.profile.THUMBNAIL_STYLES
    if not styles:
        raise RuntimeError("the profile defines no THUMBNAIL_STYLES")
    names = list(styles)
    if len(names) == 1:
        return names[0]
    history = History(channel.paths.style_history, {"style": channel.profile.THUMBNAIL_STYLE_AVOID_LAST})
    return history.pick(names, "style", min_left=1)


def build_prompt(channel, design, style_name=None):
    profile = channel.profile
    style_name = style_name or pick_style(channel)
    template = profile.THUMBNAIL_STYLES[style_name]
    accent = str(design.get("accent_word", "")).strip()
    headline = str(design.get("headline", "")).upper().strip()
    if accent and accent.lower() not in ("none", "-", "yok"):
        accent_instruction = (f'Render only "{accent.upper()}" within the headline in '
                              f"{profile.THUMBNAIL_ACCENT_COLOR}; everything else in the headline stays in the main text colour.")
    else:
        accent_instruction = "Render the whole headline in the main text colour - no accent this time."
    values = _Blank(design)
    values.update({"headline": headline, "accent_instruction": accent_instruction})
    body = template.format_map(values)
    return style_name, body.strip() + "\n\nRULES FOR EVERY THUMBNAIL ON THIS CHANNEL:\n" + universal_rules(profile)


def generate_image(prompt, size):
    from openai import OpenAI
    if not cfg.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set (needed for thumbnails)")
    client = OpenAI(api_key=cfg.OPENAI_API_KEY)
    result = client.images.generate(model=cfg.IMAGE_MODEL, prompt=prompt, size=size,
                                    quality=checked_quality(), output_format="jpeg", n=1)
    return base64.b64decode(result.data[0].b64_json)


def save_jpeg(folder, image_bytes, name="thumbnail.jpg"):
    path = os.path.join(folder, name)
    with open(path, "wb") as handle:
        handle.write(image_bytes)
    return path


def composite_logo(thumbnail_path, logo):
    """Pastes the channel logo into its corner, in place. A missing or broken
    logo is a warning, never a failure."""
    if not logo or not logo.get("path"):
        return False
    if not os.path.exists(logo["path"]):
        print(f"    WARNING: logo not found, skipped: {logo['path']}")
        return False
    try:
        from PIL import Image
        thumb = Image.open(thumbnail_path).convert("RGB")
        width, height = thumb.size
        mark = Image.open(logo["path"]).convert("RGBA")
        threshold = logo.get("black_threshold")
        if threshold is not None:
            # Logos exported on plain black instead of real transparency:
            # key near-black to transparent (a low threshold keeps the logo's
            # own dark shading).
            import numpy as np
            arr = np.array(mark)
            arr[arr[..., :3].max(axis=-1) <= int(threshold), 3] = 0
            mark = Image.fromarray(arr, mode="RGBA")
        size = max(1, int(width * float(logo.get("width_fraction", 0.11))))
        mark = mark.resize((size, int(size * mark.height / max(1, mark.width))), Image.LANCZOS)
        margin = int(width * float(logo.get("margin_fraction", 0.02)))
        corner = logo.get("corner", "top-right")
        x = width - mark.width - margin if "right" in corner else margin
        y = margin if "top" in corner else height - mark.height - margin
        thumb.paste(mark, (x, y), mark)
        thumb.save(thumbnail_path, "JPEG", quality=95)
        return True
    except Exception as exc:
        print(f"    WARNING: logo not added: {exc}")
        return False


def make_thumbnail(channel, design, folder):
    """Full chain for step 4. Returns the saved path (or raises)."""
    style, prompt = build_prompt(channel, design)
    print(f"    Thumbnail style: {style} | headline: {design.get('headline')}")
    image = generate_image(prompt, channel.profile.THUMBNAIL_SIZE)
    path = save_jpeg(folder, image)
    composite_logo(path, channel.profile.CHANNEL_LOGO)
    return path

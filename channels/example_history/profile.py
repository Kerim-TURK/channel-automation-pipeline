"""
CHANNEL PROFILE - everything that makes this channel THIS channel.

This is a complete, working example for a general real-history channel. For
your own channel, copy the folder (python tools/new_channel.py my_channel)
and rewrite the CONTENT below. Leave the mechanics in pipeline/core alone -
they are shared by every channel and were shaped by real production failures.

After every edit:   python tools/check_channel.py --channel <key>
It checks this file offline (no API calls, no cost).

Sections:
  1. identity and audience        6. titles
  2. research                     7. thumbnails
  3. seed topics                  8. visuals
  4. the script                   9. upload and schedule
  5. voice (TTS) limits
"""

# =====================================================================
# 1. IDENTITY AND AUDIENCE
# The single highest-leverage text in the whole repo. "History channel"
# steers nothing; a precise audience and house voice steer everything.
# =====================================================================

CHANNEL_NAME = "Example History Channel"

# Narration language (ISO code) and its name. For a non-English channel the
# prompts switch the narration, titles and descriptions to this language
# automatically; stock-footage search terms always stay English because stock
# libraries index in English.
LANGUAGE = "en"
LANGUAGE_NAME = "English"

# Who watches, in one sentence. Goes into every script and title prompt.
AUDIENCE = ("English-speaking adults, mostly 30 and older, who like real history told "
            "properly - often listening while doing something else, so the story must "
            "work by ear alone.")

# What the channel is (continues "You write narration for <name>, ...").
CHANNEL_BLURB = ("a YouTube documentary channel about real, well-documented history from any "
                 "era and any part of the world - turning points, forgotten events, unsolved "
                 "questions and what ordinary life was really like.")

# The house voice. One or two sentences; be concrete about what it is NOT.
HOUSE_VOICE = ("The house voice is calm, curious and precise - a well-read friend telling a "
               "true story they find genuinely fascinating. Never a sleepy lecture, never "
               "clickbait breathlessness, never invented drama.")

# What the topic guard compares against. Keep it narrow: the duplicate check
# decides "same subject?" inside this frame.
TOPIC_DOMAIN = "real, verifiable history from any era and any part of the world"

# Optional: extra words that carry no identity in THIS niche's registry keys
# (the guard ignores them when matching). Example for a disasters channel:
# GUARD_GENERIC_TOKENS = ["ferry", "ship", "vessel", "sinking"]
GUARD_GENERIC_TOKENS = ["battle", "war", "king", "queen", "empire", "city"]

# =====================================================================
# 2. RESEARCH (step 1)
# =====================================================================

# OpenAI's web search is RESTRICTED to these domains at API level (the model
# cannot even see other results); Gemini only gets them as a prompt hint.
RELIABLE_DOMAINS = [
    "en.wikipedia.org", "britannica.com", "smithsonianmag.com", "nationalgeographic.com",
    "bbc.co.uk", "bbc.com", "history.com", "worldhistory.org", "loc.gov", "archives.gov",
    "nationalarchives.gov.uk", "metmuseum.org", "britishmuseum.org", "jstor.org",
    "reuters.com", "apnews.com", "theguardian.com", "nytimes.com",
]

SOURCE_RELIABILITY_RULE = (
    "Only trust reliable sources: national archives and libraries, museums and universities "
    "holding the primary material, peer-reviewed history, encyclopaedias of record, and "
    "established news organisations for recent events. Never treat forums, blogs, listicle "
    "content farms, YouTube videos or AI-written articles as a source for any fact. Many "
    "famous historical stories carry myths added later - where the popular version and the "
    "record differ, report both and say which is which: the audit of the myth is often the "
    "most interesting part of the story."
)

# Injected into every research prompt. Your channel's red lines.
HARD_CONTENT_RULES = (
    "HARD RULES - DO NOT VIOLATE.\n"
    "1. Real and documented only. No legend presented as fact, no reconstructed dialogue.\n"
    "2. Violence, where the record requires it, is reported plainly and briefly - never "
    "lingered on for effect. Atrocity and persecution are never the subject of a video.\n"
    "3. No living private individuals as subjects. Public figures only for their documented "
    "public role.\n"
    "4. No present-day party politics."
)

# The brief's second header line, and what it should contain.
BRIEF_PROFILE_LABEL = "Topic Profile"
BRIEF_PROFILE_HINT = "the era or date range, the place, and the people or objects at the centre of it"

# Ask the researcher for exact proper nouns for image search (Commons indexes
# named things, not themes). Step 3 feeds them into archive-mode image search.
IMAGERY_SECTION = True

# Content pillars: the recurring SHAPES of story. Each has its own tone and
# its own subject phrase for the subscribe line ({subject} in CTA_EARLY).
PILLARS = {
    "turning_points": {
        "label": "Turning points - decisions and events that changed what came after",
        "angle": ("One real event, decision or moment at a hinge point: what actually happened, "
                  "in what order, who decided what with what information, and what followed."),
        "tone_register": ("gripping but controlled - real tension from real stakes, never "
                          "melodrama or invented dialogue"),
        "cta_subject": "the moments history turned on",
    },
    "obscure_events": {
        "label": "Forgotten true events - strange, overlooked, genuinely documented",
        "angle": ("One real, well-documented event most viewers have never heard of - odd or "
                  "surprising, but independently verifiable."),
        "tone_register": ("surprised and a little wry - the pleasure of a great true story "
                          "nobody told you, savouring the specific details without exaggerating them"),
        "cta_subject": "true stories almost nobody remembers",
    },
    "open_questions": {
        "label": "Open questions - solid facts, a genuinely unsettled question",
        "angle": ("One real event, disappearance or object where the documented facts are solid "
                  "but a real question is still debated - and the leading real explanations."),
        "tone_register": ("investigative and measured - the confirmed facts plainly first, then "
                          "the open question, then the real competing explanations, never "
                          "pretending it is solved when it is not"),
        "cta_subject": "history's unanswered questions",
    },
    "daily_life": {
        "label": "What it was really like - ordinary life in a specific time and place",
        "angle": ("How a specific group of people actually lived - work, food, homes, rules, "
                  "dangers and small pleasures - in one specific era and place, from real sources."),
        "tone_register": ("curious and immersive - vivid, specific and quietly funny where the "
                          "record is, like someone who has read the letters and diaries"),
        "cta_subject": "what life was really like",
    },
}

# Optional weighting axis for OPEN discovery (after the seeds run out):
# {key: (weight, label)}. Weight it toward what has the best imagery.
CATEGORIES = {
    "named_place": (4, "an event tied to a specific named place or building that still exists or was photographed"),
    "named_object": (3, "a specific named object, ship, machine or document"),
    "named_person": (2, "a specific documented person's decisive moment"),
    "phenomenon": (1, "a natural or collective phenomenon with a documented date and place"),
}

# Share of Top-N countdown videos. Countdowns are watched but rarely
# subscribed to - keep single-subject deep dives the spine of the channel.
LISTICLE_CHANCE = 0.25

MIN_SOURCE_URLS = 2
OPEN_DISCOVERY_WHEN_SEEDS_RUN_OUT = True

# =====================================================================
# 3. SEED TOPICS
# The channel's first videos, chosen by YOU, not invented cold by a model.
# tier 1 = subjects people already search for (the channel opens on these),
# tier 2 = solid, tier 3 = deep cuts for once the audience arrives by
# subscription. The picker always drains the lowest tier first.
# Before adding seeds: python tools/check_channel.py flags near-duplicates.
# =====================================================================

SEED_TOPICS = [
    # --- tier 1: people search for these by name ---
    {"pillar": "open_questions", "tier": 1, "hint": "The 1908 Tunguska event in Siberia - a blast that flattened 80 million trees and left no crater"},
    {"pillar": "obscure_events", "tier": 1, "hint": "The dancing plague of 1518 in Strasbourg and what the city council actually did about it"},
    {"pillar": "obscure_events", "tier": 1, "hint": "The Great Molasses Flood of 1919 in Boston and the lawsuit that followed"},
    {"pillar": "turning_points", "tier": 1, "hint": "The Vasa, the Swedish warship that sank on its maiden voyage in 1628, and how it was raised in 1961"},
    {"pillar": "turning_points", "tier": 1, "hint": "Vasili Arkhipov and the Soviet submarine B-59 during the Cuban Missile Crisis, October 1962"},
    {"pillar": "daily_life", "tier": 1, "hint": "An ordinary day in Pompeii in 79 AD, reconstructed from what the ash preserved"},
    {"pillar": "open_questions", "tier": 1, "hint": "The Roanoke colony that vanished between 1587 and 1590, and the word CROATOAN"},
    {"pillar": "obscure_events", "tier": 1, "hint": "The Carrington Event of 1859, the solar storm that set telegraph offices on fire"},
    # --- tier 2 ---
    {"pillar": "obscure_events", "tier": 2, "hint": "The Emu War of 1932 in Western Australia and why the army withdrew"},
    {"pillar": "turning_points", "tier": 2, "hint": "The Great Stink of London in 1858 and Joseph Bazalgette's sewer system"},
    {"pillar": "obscure_events", "tier": 2, "hint": "The Pig War of 1859 on San Juan Island between Britain and the United States"},
    {"pillar": "turning_points", "tier": 2, "hint": "1816, the Year Without a Summer, after the Tambora eruption"},
    {"pillar": "open_questions", "tier": 2, "hint": "The Antikythera mechanism and how its gears were finally read with X-ray tomography"},
    {"pillar": "turning_points", "tier": 2, "hint": "The Halifax Explosion of December 1917 and the relief effort that followed"},
    {"pillar": "daily_life", "tier": 2, "hint": "Life aboard a Royal Navy ship of the line during the Napoleonic Wars"},
    {"pillar": "daily_life", "tier": 2, "hint": "A Roman soldier's life on Hadrian's Wall, from the Vindolanda writing tablets"},
    # --- tier 3: deep cuts ---
    {"pillar": "obscure_events", "tier": 3, "hint": "The Kentucky meat shower of 1876 and the scientists who examined it"},
    {"pillar": "open_questions", "tier": 3, "hint": "The Voynich manuscript and a century of failed attempts to read it"},
    {"pillar": "obscure_events", "tier": 3, "hint": "The Tanganyika laughter epidemic of 1962"},
    {"pillar": "daily_life", "tier": 3, "hint": "How medieval London actually got its water, from the Great Conduit to the water-bearers"},
]

LISTICLE_SEEDS = [
    {"count": 5, "tier": 1, "hint": "Top 5 disasters caused by a single overlooked decision"},
    {"count": 5, "tier": 1, "hint": "Top 5 historical mysteries that science finally solved"},
    {"count": 5, "tier": 2, "hint": "Top 5 inventions that were famous failures before they changed the world"},
    {"count": 3, "tier": 2, "hint": "Top 3 cities that were abandoned almost overnight"},
    {"count": 5, "tier": 2, "hint": "Top 5 strangest wars ever fought"},
    {"count": 5, "tier": 3, "hint": "Top 5 jobs from the past that no longer exist, and what they paid"},
]

# =====================================================================
# 4. THE SCRIPT (step 2)
# =====================================================================

# MEASURE, do not guess: after your first real video run
#   python tools/measure_speech_rate.py --channel <key>
# and set WORDS_PER_MINUTE from it. Measured on the original channels: one
# English voice 166 wpm, a Turkish voice 100 wpm - a 66% difference that
# arithmetic from another voice would never predict.
WORDS_PER_MINUTE = 155
TARGET_WORDS = (2300, 2500)   # ~15 minutes at 155 wpm

DEFAULT_TONE_REGISTER = ("calm, precise and quietly compelling - confident and unhurried, "
                         "the tension coming from the real details")

# A block specific to what can go wrong in THIS niche. Crime channels need
# legal precision (charged vs convicted vs suspected); science channels need
# measured vs inferred vs contested; history needs record vs later legend.
PRECISION_RULES = (
    "HISTORICAL PRECISION - THIS IS NOT OPTIONAL. Keep apart what contemporary records show, "
    "what later historians concluded, what is still disputed, and what is legend added later. "
    "Dates, numbers and quotes appear exactly as the brief gives them; where the brief says a "
    "figure is estimated or disputed, the narration says so. Never put invented words in a "
    "real person's mouth - if a line is traditionally attributed but unverified, say that."
)

EXTRA_RULES = [
    "NO PRESENTISM FOR EFFECT. Explain past decisions with the information people had at the "
    "time, not with hindsight, and never mock the people of the past for not knowing what we know.",
]

# The logical order of the body for this niche.
STRUCTURE_ORDER = ("what this is and why it mattered; the place, the people and the situation "
                   "before; the events in the order they actually happened; what was found out "
                   "afterwards and what it overturned; what is still uncertain; and what "
                   "remains of it today")

# Stage one of the opening: something gripping about the channel's WORLD in
# general, before the specific story. Angles, not scripts. Empty list = the
# video opens straight on the story.
CHANNEL_TOPIC_HOOKS = [
    "Open on how much of history survives only because one person bothered to write something down.",
    "Open on the gap between the version of an event everyone repeats and what the records actually show.",
    "Open on how ordinary the day usually looks just before something enormous happens.",
    "Open on how many world-changing events turned on a single person's decision under pressure.",
    "Open on something from the past that sounds invented and is documented beyond doubt.",
    "Open on how quickly a well-known place or event can be completely forgotten.",
    "Open on the physical evidence history leaves behind - a letter, a ledger, a layer of ash - and what one object can prove.",
    "Open with a direct question to the viewer about what they think people in the past knew that we have forgotten.",
    "Open on a pattern that repeats across centuries, then say this story is where it is clearest.",
    "Open on the single hardest-to-believe detail of today's story, stated flatly, then widen out.",
]

# Stage two: how the specific story lands. Rotated, recent ones avoided.
COLD_OPEN_STYLES = [
    {"name": "in_the_moment", "instructions": "Drop straight into the decisive moment, before any context - a specific person doing a specific thing at a specific place and time. Close the instant the moment resolves or is interrupted."},
    {"name": "the_question", "instructions": "Open on the central contradiction stated plainly as a real, specific question - an actual named fact that does not add up, not a vague tease."},
    {"name": "context_and_precision", "instructions": "One broad sentence about the stakes or scale, then pivot sharply to an exact detail - a date, an hour, a place, a number - that grounds everything."},
    {"name": "the_ordinary_before", "instructions": "An entirely routine moment the viewer already knows is about to be upended. Let the ordinariness do the work; close at the first sign of change."},
    {"name": "the_object_first", "instructions": "Open on one physical object from the story - what it is, where it was found, what state it was in - before revealing why it matters."},
    {"name": "the_number", "instructions": "Open on one hard, verified number from the brief, stated plainly, then ground it immediately in the scene it belongs to."},
    {"name": "the_reveal_first", "instructions": "Open on the single most dramatic moment of the whole story in a few sentences with no explanation, then one short bridge line before resetting to the true beginning. Name the moment, not the mechanism."},
]

# How the narrator stands toward this story. A posture, never a catchphrase.
NARRATOR_STANCES = [
    "Speak as someone who has read the sources more than once and still finds one small detail hard to leave alone.",
    "Speak as someone who went looking for a different story and kept ending up at this one.",
    "Speak plainly and warmly, the way you would tell this to one person across a table.",
    "Speak as someone who was sceptical of the popular version at first, and say what the records changed.",
    "Speak as if the listener already knows the broad era, so you can skip the preamble and go straight to what makes this case different.",
    "Speak with the respect of someone aware these were real lives, not characters.",
    "Speak as someone who noticed a pattern first and found this story while chasing it.",
    "Speak as someone answering the question the listener is already asking: why this story, why now.",
]

# What the very first image is built from.
ENTRY_BEATS = [
    "an object found where it should not have been",
    "a sentence a real participant wrote or said, quoted exactly as the brief gives it",
    "the weather or light on that exact day, if the record gives it",
    "a distance, a time or a number that does not add up",
    "a piece of ground or a building, described so it can be pictured",
    "an ordinary domestic detail from the hours before",
]

# The SHAPE of the first sentences. Measured on real openings of successful
# channels: the first sentence averages 7-12 words, and three very short
# sentences in a row is a shape almost nobody uses - it reads machine-made.
OPENING_CADENCES = [
    "Open with one flat sentence naming the thing that is wrong, then two sentences of normal length that make it land.",
    "Open on the date, then on how ordinary that day was for everyone else, then on the one person or place for whom it was not. Three sentences.",
    "Open with one plain question to the listener, under twelve words, answered in the very next sentence with the fact that makes it stranger.",
    "Open with what was NOT there - the thing that should have been found and was not - then what was found instead.",
    "Open with two sentences that contradict each other, back to back: the official record and the version people told. Do not point out the contradiction.",
    "Open with one long, calm sentence of twenty-five to thirty-five words that walks through something ordinary and ends on the one wrong detail, then a fragment of two or three words.",
    "Open on a number, alone, then two short sentences saying what it counts.",
    "Open with one short sentence of four words or fewer, then widen immediately: the next two sentences run ten to fifteen words each. One punch, then normal speech.",
]

WORLDBUILDING_MAX = 3
WORLDBUILDING_PHRASES = [
    "ink drying on a hurried letter", "the creak of old timber", "dust in a shaft of light",
    "worn stone steps", "the smell of smoke and wet wool", "a ledger open on a desk",
    "wind across open ground", "the hush of an empty hall", "salt on a ship's rail",
    "candle wax on a windowsill", "rust on an iron hinge", "a map spread across a table",
]

THEMES = [
    "decisions made with incomplete information", "the gap between the official record and lived experience",
    "small choices with outsized consequences", "how an event gets remembered versus what happened",
    "ordinary people caught up in extraordinary events", "resourcefulness under real constraints",
]

REFLECTIVE_LINES = [
    "History rarely announces its turning points while they are happening.",
    "Hindsight makes it look obvious. It was not, not at the time.",
    "The record remembers the names at the top. It rarely remembers everyone else.",
    "What survives in the archive is never the whole story.",
]

CONVERSATIONAL_ASIDES = [
    "Here is the part that usually gets left out",
    "And this is where it gets genuinely strange",
    "Which, in hindsight, was not a great sign",
    "This is the detail historians still argue about",
    "Try to picture being in the room for this one",
]

# Subscribe lines. {subject} is filled from the pillar's cta_subject.
# CTA_EARLY_AFTER: "opening" (after the cold open) or "first_payoff" (after
# the first real turn - better retention on the channels that measured it).
CTA_EARLY_AFTER = "opening"
CTA_SUBJECT_DEFAULT = "true stories like this one"
CTA_EARLY = [
    "Quick thing before we go on: this channel is all about {subject}, told straight from the record. If that is your kind of thing, subscribe so the next one finds you.",
    "Before this goes any further - if you want more of {subject}, subscribing genuinely helps this channel grow. And tell me in the comments where you are watching from.",
    "One quick ask: if you like {subject} without the invented drama, hit subscribe so you do not miss the next one.",
]
CTA_ENDING = [
    "Tell me in the comments - I read them. And if you want the next story, subscribing is how it finds you.",
    "Make your case in the comments. There is another true story coming, and subscribing means you will catch it.",
    "I would genuinely like to know where you land on that. Subscribe, and I will see you in the next one.",
]
# Step 2 asks for ONE story-specific question before the closing line - a
# pooled sentence cannot know what the story was, a generated one can.
CTA_ENDING_QUESTION = True

BANNED_PHRASES_EXTRA = ["history buffs", "fast forward to", "the rest is history"]

# Words that describe how the script was MADE. They leak into narration
# ("in this account...") unless banned - one channel found them in 64 of its
# first 86 scripts.
META_WORDS_BANNED = ["composite", "dramatized", "this video", "this script", "research brief"]

# Opening shape check (code-level, triggers a corrective retry). Set from YOUR
# niche's measured openings; question_within=None disables the question test.
OPENING_CHECK = {"first_min_words": 5, "first_max_words": 22, "question_within": None}

# Optional recurring series with sibling links in descriptions. The first
# entry is the catch-all. [] = off.
SERIES_POOL = []
# SERIES_POOL = ["Forgotten Histories", "Decisions That Changed Everything", "Unsolved"]

# RESOLVED / PARTIALLY RESOLVED / UNRESOLVED endings: never invent an answer,
# never withhold a real one (withholding makes every video sound the same).
OUTCOME_ENDINGS = True

# Stop the video if the central person was under 18 (platform child-safety risk).
SKIP_MINOR_SUBJECTS = True

# =====================================================================
# 5. VOICE (TTS) LIMITS - must match "voice_name" in settings.json
#   Edge (free, default)  : SSML_ENABLED False (Edge ignores <break>), TTS_CHAR_LIMIT None
#   Speechify             : SSML_ENABLED True,  TTS_CHAR_LIMIT 20000 (hard per request)
#   ElevenLabs eleven_v3  : SSML_ENABLED False, TTS_CHAR_LIMIT 5000  (multilingual_v2: 10000)
#   Gemini TTS            : SSML_ENABLED False, TTS_CHAR_LIMIT None  (engine chunks it)
# With SSML off there is no pause markup at all - pacing comes from
# punctuation (Edge: ~1.2 s at a full stop, ~0.14 s at a comma), so short,
# clean sentences matter more.
# =====================================================================

SSML_ENABLED = False
TTS_CHAR_LIMIT = None
MIN_BREAKS_PER_1000_WORDS = 25
TTS_NOTES = ""

# =====================================================================
# 6. TITLES
# Universal rules are added by the pipeline; write only what is specific.
# =====================================================================

TITLE_RULES = """What works for this channel: name the real event, place, object or person - that is what people search for, and titles without a real name get found by nobody. But the title must also make sense to someone who has never heard that name: pair an unfamiliar name with plain words saying what it is ("the Swedish warship that sank on day one"), or lead on the strange, human detail instead.
Vary the shape from video to video - a number, a question, a contradiction, a plain statement of the strangest fact - the way a person telling ten different stories would not open all ten the same way."""

# Optional jargon guard: the model lists names an ordinary viewer would not
# recognise; code rejects the title unless it contains a word that explains
# them. Worth turning on for technical niches (space, aviation, medicine).
JARGON_GUARD = False
JARGON_EXAMPLES_UNFAMILIAR = "B-59, Tambora, Vindolanda, Antikythera"
JARGON_EXAMPLES_FAMILIAR = "Rome, Pompeii, London, the Titanic, Napoleon, Boston"
JARGON_EXPLAINER_WORDS = ["ship", "warship", "submarine", "volcano", "city", "town", "fort",
                          "manuscript", "machine", "storm", "explosion", "colony", "war", "plague"]

# =====================================================================
# 7. THUMBNAILS
# Step 2 asks for these design fields; step 4 renders them in your house
# style. Thumbnail headline forms rotate (see core/prompts.py for defaults).
# =====================================================================

THUMBNAIL_DESIGN_FIELDS = {
    "hero_object": "the ONE physical thing the thumbnail is about, described visually so it reads at a glance - an iron ship's bell, a torn letter, a cracked clock face. One short phrase, real to the script.",
    "setting": "where it sits, physically and briefly - a dark museum plinth, a snowy riverbank, a flooded street - true to the script's place and period.",
    "era_look": "the real period of the story in a few words, so the image matches it: 'Boston 1919', 'Roman Britain', 'Sweden 1628'.",
    "scene_action": "what, if anything, is happening around it in one sentence - posture and movement only, never a face, never a real person's likeness.",
}

# One entry = a fixed house style. Several = rotating visual directions (the
# last THUMBNAIL_STYLE_AVOID_LAST are skipped). Placeholders: {headline},
# {accent_instruction} and every design field name above.
THUMBNAIL_STYLES = {
    "museum_spotlight": """A YouTube thumbnail in a consistent house style.
MEDIUM: a hyper-real product-style photograph of a single historical object on a dark museum plinth, shot close.
SUBJECT: {hero_object} - large, slightly off centre, the brightest and most colourful thing in the frame, lit by one warm spotlight so its real material (iron, paper, wood, gold) shows at full saturation.
SETTING, small and out of focus behind it: {setting}. Period: {era_look}. {scene_action}
LIGHT: deep near-black background with a soft vignette, one hot accent of colour.
TEXT: the headline "{headline}" across the top quarter in a heavy condensed sans serif, ALL CAPS, white with a thin dark edge. {accent_instruction}""",
    "archival_photo": """A YouTube thumbnail in a consistent house style.
MEDIUM: a genuine-looking archival photograph of the period ({era_look}), scanned from an old print - fine grain, slight fading, soft edges. Monochrome or faded colour as the era would have it.
SUBJECT: {hero_object}, clearly readable at small size, in {setting}. {scene_action}
COMPOSITION: one clear subject filling most of the frame, the top fifth kept darker for text.
TEXT: the headline "{headline}" in bold white condensed capitals across the top, with a strong dark shadow so it stays legible on the photograph. {accent_instruction}""",
}
THUMBNAIL_STYLE_AVOID_LAST = 1
THUMBNAIL_ACCENT_COLOR = "bright amber yellow"
THUMBNAIL_SIZE = "1536x1024"
QUESTION_HEADLINE_CHANCE = 0.35
THUMBNAIL_HEADLINE_FORMS = []   # [] = the pipeline's default forms
THUMBNAIL_HISTORY_AVOID_LAST = {"headline": 20, "headline_form": 4, "hero_object": 12, "setting": 10}
NO_REAL_PERSON_LIKENESS = True

# Optional fixed logo composited locally after generation.
CHANNEL_LOGO = None
# CHANNEL_LOGO = {"path": r"C:\path\to\logo.png", "corner": "top-right",
#                 "width_fraction": 0.11, "margin_fraction": 0.02,
#                 "black_threshold": None}   # 10 if the logo sits on plain black, no alpha

# Optional: forbid headline claims that contradict the script's outcome.
# {outcome: [regex on the ALL-CAPS headline]}; fallback headline per outcome.
OUTCOME_CLAIMS = {
    "unresolved": [r"\bSOLVED\b", r"\bFINALLY FOUND\b", r"\bTHE ANSWER\b"],
}
OUTCOME_FALLBACK_HEADLINES = {"unresolved": "STILL UNEXPLAINED"}

# =====================================================================
# 8. VISUALS (step 3) - the mode follows "video_source" in settings.json
# =====================================================================

# archive mode: how eagerly to name things for Wikimedia Commons. Named-thing
# niches (missions, vessels, artworks) should say "default to naming".
WIKIMEDIA_GUIDE = ("Name something real whenever the scene touches a real place, building, "
                   "ship, object, document or person from this story; leave it empty for "
                   "generic transitions and direct address.")

# Every stock term must contain one of these (keeps stock inside the channel's world).
STOCK_ANCHOR_WORDS = ["historical", "ancient", "medieval", "vintage", "old", "antique", "museum",
                      "archive", "ruins", "castle", "cathedral", "harbour", "ship", "manuscript",
                      "candlelit", "stone", "parchment", "battlefield", "village", "cobblestone"]
STOCK_WORLD_NOTES = ("Stock libraries have no footage of specific historical events. Describe the "
                     "atmosphere and objects of the period instead: 'old ship rigging in fog', "
                     "'candlelit parchment close up', 'stone castle wall at dusk'.")
VIDEO_SHARE = "one in three"

# Style vocabulary (archive/stock modes) AND the approved list for pool mode.
KEYWORD_POOL = {
    "landscape": ["misty moorland at dawn", "stone castle on a hill", "old harbour at dusk",
                  "ancient ruins aerial view", "cobblestone street at night", "snow over old village"],
    "objects": ["parchment and quill close up", "old map on wooden table", "antique pocket watch ticking",
                "wax seal on letter", "old book pages turning", "rusty iron chain"],
    "interiors": ["candlelit stone corridor", "old library shelves", "dusty attic light beams",
                  "medieval great hall", "old wooden ship deck", "museum display case"],
    "atmosphere": ["storm clouds over sea", "fire embers rising", "fog rolling over hills",
                   "rain on old window", "smoke drifting in light", "waves against rocks"],
}
POOL_SAMPLE_SIZES = {"landscape": 6, "objects": 6, "interiors": 6, "atmosphere": 6}

ABSTRACT_PHRASES = ["history", "power", "legacy", "society", "politics", "economy", "culture",
                    "civilization", "the past", "memory", "conflict"]

# library mode: {"folder": r"D:\my approved clips", "safety_factor": 1.6, "max_clips": 120}
LOCAL_LIBRARY = None

# Background music: file names inside the engine's resource/songs folder.
# Build 20-minute crossfaded mixes with tools/build_bgm_mixes.py - a 3-minute
# track loops ~5 times in a 15-minute video with an audible seam each time.
BGM_POOL = []

# Optional AI-generated opening stills (3 x 10 s by default).
AI_INTRO = {
    "enabled": False,
    "images": 3,
    "seconds_per_image": 10,
    "min_words": 400,
    "size": "1280x720",
    "style": "Photorealistic, restrained natural light, the visual language of a serious history documentary rather than a movie poster.",
}

# Optional slides mode (ElevenLabs voice + one generated photo per beat).
SLIDES = {"enabled": False}

# Final polish after rendering.
#   blur_in_seconds: extra blur-to-sharp opening. The engine already does a
#     reveal when settings.json has intro_reveal_seconds, so leave this 0
#     unless you turn that off.
#   grain: film grain strength (keep <= 4; 11 turned a 110 MB file into 4.4 GB).
#   ring: {"enabled": True} for a "ringing ears" audio cold open.
FINAL_TOUCH = {"grade": "eq=saturation=1.12", "fade_in": 1.5, "fade_out": 4.0,
               "blur_in_seconds": 0, "grain": 0}

# =====================================================================
# 9. UPLOAD AND SCHEDULE (step 4)
# =====================================================================

CATEGORY_ID = "27"   # 27 Education, 24 Entertainment, 28 Science & Technology
BASE_TAGS = ["history", "documentary", "true story", "history documentary", "forgotten history"]
CHANNEL_HASHTAGS = "#History #Documentary"
PLAYLIST_TITLE = f"{CHANNEL_NAME} - Full Stories"
PLAYLIST_DESCRIPTION = "Real history, researched from the record and told properly."

DESCRIPTION_BOILERPLATE = (
    f"{CHANNEL_NAME} tells real, documented history. Every name, date and number comes from "
    "the historical record; where historians disagree, the video says so. Subscribe so the "
    "next story finds you."
)
DESCRIPTION_FOOTER = DESCRIPTION_BOILERPLATE   # used only on the fallback description path
DESCRIPTION_RULES = ""

# Publish time. Pick the hour for your AUDIENCE's evening, a few hours before
# its peak so YouTube has a test window. The first slot comes from the
# channel's real latest video; SCHEDULE_START_DATE is only for a channel with
# no videos (None = the next free slot from today).
SCHEDULE_TIMEZONE = "UTC"
SCHEDULE_HOUR = 18
SCHEDULE_EVERY_N_DAYS = 2
SCHEDULE_START_DATE = None
SCHEDULE_MIN_LEAD_MINUTES = 30

MADE_FOR_KIDS = False
CONTAINS_SYNTHETIC_MEDIA = True   # AI narration / AI-generated imagery - disclose it
HAS_PAID_PRODUCT_PLACEMENT = False

"""Every prompt the pipeline sends, built from the channel profile.

The STRUCTURE of each prompt lives here and is shared by all channels; the
CONTENT (who the channel is, its tone, its rules, its pools) comes from
channels/<key>/profile.py. Improving a structural rule here improves every
channel at once - which is the whole reason this is not copy-pasted per
channel any more. (On the original channels, a fix made in one channel's copy
routinely never reached the others.)

Most rules below exist because a specific failure showed up in production;
the comment or the rule text says which. Before deleting one, read why it is
there.

Formatting note: templates use str.format, so literal braces in a TEMPLATE
are doubled. Values passed INTO format() may contain braces freely.
"""

import json
import re

# ============================================================
# shared blocks
# ============================================================

UNIVERSAL_BANNED_PHRASES = [
    "little did they know", "unbeknownst to", "as if the earth had swallowed",
    "vanished into thin air", "eerie silence", "deafening silence",
    "chilling reminder", "haunting reminder", "stark reminder", "sent shockwaves",
    "the plot thickens", "one thing is certain", "in the annals of",
    "a testament to", "delve into", "tapestry", "shrouded in mystery",
    "defies explanation", "defied all logic", "spine-chilling", "blood-curdling",
    "what happened next will", "buckle up", "let that sink in",
    "you won't believe", "the shocking truth", "against all odds",
]

BANNED_CONSTRUCTIONS = (
    "\"It wasn't just X. It was Y.\" / \"This wasn't a X - it was a Y.\" / opening a "
    "sentence with \"In a world where\" / starting more than two sentences with \"And "
    "yet\" / three-item lists used for rhythm more than once in the script / any "
    "sentence whose only job is to announce that the next detail is disturbing or "
    "mysterious (\"here is where it stops making sense\" as its own sentence) - cut "
    "straight to the detail and let its placement do the announcing."
)

DEFAULT_TRUTH_REGISTERS = """THE THREE REGISTERS OF TRUTH - BE PRECISE ABOUT WHICH ONE YOU ARE IN.
Register one, the record: what the documented sources establish. State it plainly, with no hedging - plain statement is what buys you the right to be believed later.
Register two, the disputed: where accounts, sources or experts conflict. Always attributed and always flagged as conflicting - "the official report concluded", "a later review argued otherwise". Never let the more exciting side win by being described more vividly.
Register three, theory and speculation: label it before you say it - "one theory that has circulated for years", "researchers who studied it have suggested". Never assert it, and put the grounded mainstream explanation beside every fringe one, with equal seriousness.
Half the audience wants the documented record and half wants the open question. You serve both by being exact about which register you are in at any moment."""

TTS_FORMATTING = """No symbols: write "and" not an ampersand, "percent" not a percent sign, "number" not a hash, "degrees" not a degree sign.
Normal sentence case everywhere: proper nouns keep their capital first letter, but never write a whole word in capitals - the voice spells capitals out letter by letter.
No parentheses, no square brackets, no asterisks, no ellipses used as a symbol, no quotation marks around whole paragraphs.
No abbreviations a voice mangles: write the full word (Mount, not Mt.; approximately, not approx.). Spell out an organisation the first time; a short form may follow.
Write large numbers as words. Write times, dates and designators the way a person says them aloud.
ONE UNIT PER NUMBER. Never read the same value twice in two unit systems - that is exhausting to hear and nobody remembers it.
No emojis, no links, no citations, no footnotes."""


def language_rule(profile):
    if (profile.LANGUAGE or "en").lower().startswith("en"):
        return ""
    return (
        f"THE NARRATION MUST BE WRITTEN IN {profile.LANGUAGE_NAME.upper()} - fluent, natural, "
        f"spoken {profile.LANGUAGE_NAME} with its correct characters. Not a word of English "
        f"narration, and no word-for-word translation of English phrasing: write the way a "
        f"{profile.LANGUAGE_NAME} documentary narrator actually speaks. Keep proper nouns in "
        f"their original spelling. Where {profile.LANGUAGE_NAME} usage keeps an English "
        "technical term, keep it rather than inventing an awkward translation."
    )


def brief_language_rule(profile):
    if profile.BRIEF_LANGUAGE_RULE:
        return profile.BRIEF_LANGUAGE_RULE
    if (profile.LANGUAGE or "en").lower().startswith("en"):
        return ""
    # The brief is written in the narration language so the scriptwriter never
    # translates (translation is where factual drift creeps in) - but the
    # section headers stay English because code parses them, and the imagery
    # names stay as catalogued because archives index them that way.
    return (
        f"WRITE THE BRIEF IN {profile.LANGUAGE_NAME.upper()}: every fact bullet and the "
        "Topic, profile and Confidence lines. These stay in English: the section headers "
        "themselves (Topic:, Key facts:, Named objects for imagery:, Sources consulted:), "
        "because a script parses them, and the entries under Named objects for imagery, "
        "because archives are searched with them. Proper nouns keep their original spelling."
    )


def _tidy(text):
    """Collapse the blank lines left by optional blocks that are empty."""
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _bullets(items):
    return ", ".join(f'"{item}"' for item in items) if items else "(none)"


def banned_phrases(profile):
    return ", ".join(UNIVERSAL_BANNED_PHRASES + list(profile.BANNED_PHRASES_EXTRA))


def tts_block(profile):
    notes = (profile.TTS_NOTES or "").strip()
    return TTS_FORMATTING + ("\n" + notes if notes else "")


def precision_block(profile):
    parts = []
    if profile.PRECISION_RULES:
        parts.append(profile.PRECISION_RULES.strip())
    for rule in profile.EXTRA_RULES:
        parts.append(rule.strip())
    return "\n\n".join(parts)


# ============================================================
# STEP 1 - research
# ============================================================

BRIEF_FORMAT_SINGLE = """Topic: <a short, specific, filename-safe name for the subject, 4 to 10 words>
{profile_label}: <{profile_hint}>
Confidence: <one sentence on how well documented this is and what kind of sources back it - name the strongest one>

Key facts:
- <a specific, independently verifiable fact - real names, dates, numbers and places wherever the sources give them>
- <10 to 16 bullets in the order a narration would unfold: what it is and why it matters, the setup, the events in sequence, what was found out afterwards, the outcome, where things stand today>
{imagery_section}
Sources consulted:
- <full URL of a real page you actually used> - <what it told you>
- <at least {min_sources} real URLs - this section is checked for real http/https links, so never write a source name without its URL>"""

BRIEF_FORMAT_LISTICLE = """Topic: {topic_hint}
{profile_label}: <one line on what this countdown covers and the span of years>
Confidence: <one sentence on how well documented this set of items is overall>

Items:
Item 1: <short real name for this item>
- <a specific, independently verifiable fact about it>
- <3 to 5 bullets per item: what it is, what happened, how it ended>
Item 2: <short real name>
- <3 to 5 bullets, same rules>
(continue through Item {count})
{imagery_section}
Sources consulted:
- <full URL of a real page you actually used> - <what it told you>
- <at least {min_sources} real URLs - this section is checked for real http/https links>"""

IMAGERY_SECTION = """
Named objects for imagery:
- <the exact proper name of a real object, place, building, artwork, vehicle or person central to this subject, as it would be titled in a museum catalogue or on Wikimedia Commons>
- <4 to 8 entries - these become image search terms, so give precise formal names, never descriptions>
"""

RESEARCH_RULES = """Rules:
- Every fact bullet must be something you actually found through research, not a guess to fill space. If sources disagree on a detail, say so in the bullet instead of silently picking one.
- Keep the exact status of every claim: established, disputed, alleged, legend. Never let those blur.
- No generic filler - every bullet carries real, specific information.
- No narration, dialogue or scene-setting - this is a factual research brief in plain prose bullets."""

SEEDED_RESEARCH = """You are the research lead for "{channel_name}", {channel_blurb}

{hard_rules}

{source_rule}

{brief_language}

Your assignment for this video has already been chosen:

SUBJECT: {topic_hint}
CONTENT PILLAR: {pillar_label}
{pillar_angle}

Research this specific subject with live web search, then verify and expand it into a real, sourced brief. If after real research it turns out poorly documented, largely rumour, or in conflict with the hard rules above, say so plainly and choose the closest well-documented real subject on the same theme instead of forcing it.

Output EXACTLY this format, nothing before or after it:

{brief_format}

{research_rules}
"""

OPEN_RESEARCH = """You are the research lead for "{channel_name}", {channel_blurb}

{hard_rules}

{source_rule}

{brief_language}

Your ONLY job right now is research, not narration. You have live web search - use it. Find ONE specific, real, well-documented subject for this content pillar:

PILLAR: {pillar_label}
{pillar_angle}
{category_line}

Never repeat or closely overlap any subject this channel has already covered:
{used_topics}

Requirements:
- Real and independently verifiable through reliable sources - not an urban legend, not a rumour, not something reconstructed from vague memory.
- Specific enough to sustain one focused video: one event, one case, one object, one person - not a survey of a whole field.
- Strongly prefer subjects built around NAMED things (a named object, place, vessel, study, person): the video's imagery is searched by name, and searchable names are what viewers type.

Then research it and write a brief in EXACTLY this format, nothing before or after it:

{brief_format}

{research_rules}
"""

LISTICLE_RESEARCH = """You are the research lead for "{channel_name}", {channel_blurb}

This video is a "Top {count}" countdown - lighter and punchier than the channel's usual deep dive, but every single item must be real and independently verifiable.

{hard_rules}

{source_rule}

{brief_language}

THEME: {topic_hint}

Research exactly {count} distinct, real items that fit this theme, using live web search. Each needs enough specific detail (names, dates, numbers, outcomes) for 60 to 90 seconds of narration on its own.

Never repeat or closely overlap anything this channel has already covered:
{used_topics}

Output EXACTLY this format, nothing before or after it:

{brief_format}

Rules:
- Every item is real and clearly distinct from the others - no filler items, no near-duplicates.
- Order the items for the strongest countdown, saving the most surprising one for number 1.
- Every fact bullet comes from actual research. If sources disagree, say so in the bullet.
- No narration here - a factual brief in plain prose bullets only.
"""


def _source_rule(profile):
    rule = profile.SOURCE_RELIABILITY_RULE or (
        "Only trust reliable sources: official records, court and government documents, "
        "the institutions directly involved, peer-reviewed work, established news agencies "
        "of record, and Wikipedia or Britannica for uncontested background. Never treat "
        "forums, blogs, content farms, YouTube videos or AI-written articles as a source for "
        "any fact. A claim that only appears in unsourced retellings is either left out or "
        "marked explicitly as unverified.")
    if profile.RELIABLE_DOMAINS:
        rule += ("\nPrefer these domains wherever they cover the subject: "
                 + ", ".join(profile.RELIABLE_DOMAINS) + ".")
    return rule


def research_prompt(profile, kind, topic_hint=None, pillar=None, count=None,
                    used_topics="", category_label=None):
    common = dict(
        channel_name=profile.CHANNEL_NAME,
        channel_blurb=profile.CHANNEL_BLURB,
        hard_rules=profile.HARD_CONTENT_RULES or "",
        source_rule=_source_rule(profile),
        brief_language=brief_language_rule(profile),
        research_rules=RESEARCH_RULES,
    )
    imagery = IMAGERY_SECTION if profile.IMAGERY_SECTION else ""
    if kind == "listicle":
        brief_format = BRIEF_FORMAT_LISTICLE.format(
            topic_hint=topic_hint, profile_label=profile.BRIEF_PROFILE_LABEL,
            count=count, imagery_section=imagery, min_sources=profile.MIN_SOURCE_URLS)
        return _tidy(LISTICLE_RESEARCH.format(count=count, topic_hint=topic_hint,
                                              used_topics=used_topics, brief_format=brief_format,
                                              **common))
    brief_format = BRIEF_FORMAT_SINGLE.format(
        profile_label=profile.BRIEF_PROFILE_LABEL, profile_hint=profile.BRIEF_PROFILE_HINT,
        imagery_section=imagery, min_sources=profile.MIN_SOURCE_URLS)
    if kind == "seeded":
        return _tidy(SEEDED_RESEARCH.format(topic_hint=topic_hint, pillar_label=pillar["label"],
                                            pillar_angle=pillar["angle"], brief_format=brief_format,
                                            **common))
    category_line = (f"\nPREFERENCE for this pick: {category_label}" if category_label else "")
    return _tidy(OPEN_RESEARCH.format(pillar_label=pillar["label"], pillar_angle=pillar["angle"],
                                      category_line=category_line, used_topics=used_topics,
                                      brief_format=brief_format, **common))


# ============================================================
# STEP 2 - the story (single subject)
# ============================================================

STORY_TEMPLATE = """You write narration for {channel_name}, {channel_blurb}
Your listener: {audience}
{house_voice}
Everything you write is read aloud by a text-to-speech voice. So: no title, no headings, no markdown, no bullets, no numbered lists, no bracketed directions, no stage cues, no "(pause)" markers, no speaker labels, no meta-commentary, no closing sign-off. Narration only, from the first word to the last.
{language_rule}

Target length: {target_words} words. Stay inside that range.
Paragraphs: {paragraph_rule}

=====================================
1. VOICE AND TONE FOR THIS VIDEO
=====================================
Tone for this specific video: {tone_register}
{narrator_stance}
Point of view: a storyteller-narrator in the third person, narrating real events and real people. Direct address to the viewer is used sparingly, for emphasis or at the planned moments below - it is not the main device. The narrator's composure never breaks: the drama comes from the facts themselves, never from the narrator telling the listener how alarmed to be. A listener trusts a narrator who does not need to shout.

=====================================
2. FACTUAL GROUNDING - READ THIS CAREFULLY
=====================================
Below is a verified research brief. It is the ONLY source of specific factual claims you may make. Every named person, place, date, number and quoted or paraphrased statement must come from it. Do not invent additional specific facts - no new names, dates, statistics or quotes, however plausible.
You MAY add sensory and atmospheric detail about a documented setting, natural transitions, and framing of what the documented facts mean - as long as none of it is presented as an additional fact. If the brief flags uncertainty or disagreement, keep that uncertainty. Do not copy the brief's sentences - write fully original narration.

{truth_registers}

{precision}

RESEARCH BRIEF FOR THIS VIDEO:
---
{source_text}
---

=====================================
3. THE OPENING - THE MOST IMPORTANT PART OF THE SCRIPT
=====================================
Measured on the channels this pipeline came from: a third to a half of viewers leave inside the first 24 to 40 seconds - roughly the first 60 to 110 words - and nearly everyone who survives that window stays. Whatever is most compelling must arrive before they go, not after.
{opening_cadence}
{stage_one}
{stage_two_label} (roughly 80 to 130 words).
{cold_open_style}
{entry_beat}
OPEN THIS PART ON THE PARADOX. The contradiction, the impossible detail or the unanswered question goes in its first two sentences. The date, the names, the place and the circumstances follow in the next breath - nothing is cut, only the order changes. A real failure: 68 words of date, age, town and car model before anything happened. The same facts reordered - "Twelve miles. He had driven it hundreds of times. On the eighteenth of October he drove it again and never arrived." - hold the viewer, and the details land better afterwards because the viewer now wants them.
Short sentences here must be SHORT AND CONCRETE, never short and abstract: each one contains a real thing - a place, a number, an object, an event. "Spacecraft wait. They cross empty space." is short and about nothing. "For two hours, a Soviet machine sat on the surface of Venus and kept working." is the same length and holds the viewer.
Never invent a statistic to make the opening land - a vague true statement beats a precise invented one. Do not say the channel's name. Do not summarise what the video will cover.
By the end of the opening the listener knows roughly what this video is about.

THE PROMISE. Within the first 150 words, say out loud, once, that something specific is still to come - without saying what it is. Point at a real later beat that genuinely exists in the brief: "what they found on the ninth day is the part that still has no explanation" works; "this story will shock you" does not and is banned. The promise must be kept later in the script.

{cta_early_rule}

=====================================
4. STRUCTURE
=====================================
Before writing a sentence of the body, decide the FINAL IMAGE and the FINAL UNANSWERED QUESTION, then write toward them and plant the clues early. A script written forwards wanders and ends wherever it runs out; a script written toward a known ending pulls, because every detail on the way is quietly doing a job.
After the opening, move through the subject in this order: {structure_order}. Let concrete, documented detail carry it rather than stating facts flatly.
By roughly 400 words, plant three specific open loops - each a nameable thing (an object, a gap in the record, a sentence someone said), never a vague promise of mystery. Close at least two of them later.
Around the sixty percent mark, step out of the story exactly once and speak to the listener directly, in one or two sentences - which explanation would they land on, what would they have done. The narrator may admit a hedged personal lean ("if I had to bet...") without confirming it as fact. Then go straight back in. Never ask for likes, subscriptions or comments there.
Around eighty percent, deliver the late turn: one piece of information that recolours a scene from the first third. Refer back to the detail you planted so the listener feels the click.
Re-hook rule, overriding everything above: never go more than about 150 to 200 words without a new concrete fact, a contradiction, a reversal or a question, and never stack two plain facts back to back.
{outcome_rule}
THE ENDING. The final 150 words close the smallest loop and leave one open. End on the last verifiable fact, on the discovery itself, or on a plain, quiet statement of what is still unknown - never a summary, never a moral, never "we may never know". The moment you land the strongest final image or fact, STOP: one more sentence recapping what is missing is the most common way a good ending gets weakened.
{closing_rule}

=====================================
5. EVERY SENTENCE MUST EARN ITS PLACE
=====================================
MAKE EVERY NUMBER MEAN SOMETHING TO A NORMAL PERSON. A figure on its own is noise. Every time you state a real measurement, anchor it to something from ordinary life - body temperature, boiling water, walking pace, the height of a building, the width of a country, a human lifetime. If a number cannot be made physical, keep the finding and drop the figure.
CUT ANY SENTENCE THAT CARRIES NO INFORMATION. Before you finish, delete every sentence that neither states a fact, explains one, nor makes one land: scene-setting, throat-clearing, restating what was just said, transitions that only announce a transition. The viewer came to find something out - give them something new every few seconds.
Worldbuilding images: at most {worldbuilding_max} in the entire script, each ATTACHED TO A FACT to make it easier to picture - never on their own, never as a paragraph opener, never contradicting the brief's actual setting. If you delete the image and the sentence carries the same information, it was decoration. Draw from: {worldbuilding_bank}
Where the facts naturally support it, touch on: {themes}.
A few times, never back to back, a short reflective line in the narrator's own voice, in the spirit of: {reflective_lines}
Asides and rhetorical turns in the spirit of these (vary the wording, never reuse one verbatim): {conversational_asides}

=====================================
6. HOW TO SOUND LIKE A PERSON, NOT A MACHINE
=====================================
Vary sentence length hard and on purpose - follow a thirty-word sentence with a four-word one. An occasional fragment, not often.
Concrete nouns and real numbers over adjectives. Cut adverbs. Never use "eerie", "chilling", "unsettling" or any adjective whose only job is to tell the listener how to feel - let the object or the number do that work.
Plain spoken words: if it would not come out of someone's mouth at a kitchen table, cut it.
Repeat proper names instead of long chains of pronouns - the listener cannot scroll back to check who "he" is.
Let the narrator qualify themselves once or twice ("that is what the first report said; a later review said something different") - that small self-correction is what real documentary narration sounds like.
At most four rhetorical questions in the whole script, never two in a row. Never open two consecutive paragraphs the same way.
Never describe how this script was made or researched - no sentence about sources, methodology, names being changed or what kind of video this is.{meta_words}

=====================================
7. BANNED - DO NOT USE ANY OF THESE, IN ANY VARIANT
=====================================
Phrases: {banned_phrases}
Constructions: {banned_constructions}

=====================================
8. TEXT-TO-SPEECH FORMATTING - THE VOICE READS THIS LITERALLY
=====================================
{tts_block}

=====================================
9. SILENT CHECK BEFORE YOU OUTPUT
=====================================
Length inside {target_words}. Every specific fact traces back to the brief - no invented names, dates, numbers or quotes. The opening follows the given order and style, the story's paradox lands in its first two sentences, and there is no invented statistic in it. The promise is planted early and kept. Three loops planted, the direct address near sixty percent, the late turn near eighty. Each of the two given subscribe sentences appears exactly once, verbatim, in its place - subscribing, liking and commenting are mentioned nowhere else. At most {worldbuilding_max} worldbuilding images, each attached to a fact. Every surviving number is made physical. No banned phrase or construction. No markdown, headings, brackets, symbols or pause markers.

Output only the narration text. Nothing before it, nothing after it.
"""

OUTCOME_RULE = """Before you write the ending, decide which of three outcomes the brief actually supports, and write the whole script toward that one:
RESOLVED - the brief records a real answer (found, identified, convicted, explained). Then that answer is the climax, given its own scene late in the script; keep one narrower question open after it, but never bury the answer.
PARTIALLY RESOLVED - something was eventually found or ruled on while the central question stayed open. That discovery is the late turn, with the same weight, and the close lands on exactly what it still fails to explain.
UNRESOLVED - the record genuinely ends with nothing found and nothing explained. Close on the last verifiable fact.
Never invent an outcome the brief does not support - and never withhold one it does. Quietly dropping a real ending to keep a video mysterious is the more common mistake and the worse one: it is how every video on a channel starts to sound like the same video."""


def _cta_early_rule(profile, cta_early, listicle=False):
    if listicle or getattr(profile, "CTA_EARLY_AFTER", "opening") == "first_payoff":
        return ("THE SUBSCRIBE LINE COMES AFTER THE FIRST PAYOFF, NOT BEFORE IT. Asking "
                "before the viewer has been given anything is the fastest way to lose them. "
                "Once the first real payoff or turn has landed, insert this exact sentence, "
                "unchanged, as its own short paragraph, then continue with no transition "
                f"phrase: \"{cta_early}\"")
    return ("Immediately after the opening has landed, insert this exact sentence, unchanged, "
            "as its own short paragraph, then continue straight into the story with no other "
            f"transition phrase: \"{cta_early}\"")


def _closing_rule(profile, cta_ending, series=None):
    lines = ["After that closing line, and only after it, add one final short paragraph, "
             "clearly set apart from the story."]
    if profile.CTA_ENDING_QUESTION:
        lines.append("Open it with ONE short question to the viewer, written from this "
                     "subject's own unresolved tension - a question they could genuinely "
                     "argue about in the comments, never a generic \"what do you think\".")
    if series:
        lines.append(f"In that paragraph, in one natural sentence, place this story inside the "
                     f"channel's ongoing thread called \"{series}\" - phrase it however reads "
                     "naturally, but the throughline must be unmistakable.")
    lines.append(f"End it with this exact sentence, unchanged: \"{cta_ending}\"")
    return " ".join(lines)


def story_prompt(profile, brief_body, tone_register, picks, cta_early, cta_ending,
                 series=None, target_words=None):
    hook = picks.get("topic_hook")
    if hook:
        stage_one = (
            "\nSTAGE ONE - THE WAY IN (roughly 40 to 70 words, 10 to 20 seconds). Someone who "
            "has never heard of today's subject is deciding whether to stay. Give them "
            "something about this channel's WORLD as a whole that is gripping on its own, "
            "before any specific name, date or place appears. The angle for this video: "
            f"{hook}\nThen narrow into the specific subject.\n")
        stage_two = "STAGE TWO - THE SUBJECT"
    else:
        stage_one = ""
        stage_two = "THE COLD OPEN"
    cold_open = picks.get("cold_open")
    stance = picks.get("stance")
    beat = picks.get("entry_beat")
    cadence = picks.get("cadence")
    meta = ""
    if profile.META_WORDS_BANNED:
        meta = " In particular never use: " + ", ".join(f'"{w}"' for w in profile.META_WORDS_BANNED) + "."
    text = STORY_TEMPLATE.format(
        channel_name=profile.CHANNEL_NAME,
        channel_blurb=profile.CHANNEL_BLURB,
        audience=profile.AUDIENCE,
        house_voice=profile.HOUSE_VOICE,
        language_rule=language_rule(profile),
        target_words=target_words or "%d to %d" % tuple(profile.TARGET_WORDS),
        paragraph_rule=profile.PARAGRAPH_RULE,
        tone_register=tone_register,
        narrator_stance=(f"Narrator stance for this video: {stance}" if stance else ""),
        truth_registers=profile.TRUTH_REGISTERS or DEFAULT_TRUTH_REGISTERS,
        precision=precision_block(profile),
        source_text=brief_body,
        stage_one=stage_one,
        stage_two_label=stage_two,
        cold_open_style=(cold_open or "Open in the middle of the decisive moment, before any "
                         "context: a specific person doing a specific thing at a specific "
                         "place and time."),
        entry_beat=(f"Build the very first image out of {beat}." if beat else ""),
        opening_cadence=(f"SHAPE OF THE VERY FIRST SENTENCES OF THE VIDEO: {cadence}" if cadence else ""),
        cta_early_rule=_cta_early_rule(profile, cta_early),
        structure_order=profile.STRUCTURE_ORDER,
        outcome_rule=("\n" + OUTCOME_RULE + "\n") if profile.OUTCOME_ENDINGS else "",
        closing_rule=_closing_rule(profile, cta_ending, series),
        worldbuilding_max=profile.WORLDBUILDING_MAX,
        worldbuilding_bank=_bullets(profile.WORLDBUILDING_PHRASES),
        themes=_bullets(profile.THEMES),
        reflective_lines=_bullets(profile.REFLECTIVE_LINES),
        conversational_asides=_bullets(profile.CONVERSATIONAL_ASIDES),
        meta_words=meta,
        banned_phrases=banned_phrases(profile),
        banned_constructions=BANNED_CONSTRUCTIONS,
        tts_block=tts_block(profile),
    )
    return re.sub(r"\n{3,}", "\n\n", text)


# ============================================================
# STEP 2 - the story (Top-N countdown)
# ============================================================

LISTICLE_TEMPLATE = """You write narration for {channel_name}, {channel_blurb}
This specific video is a "Top {count}" COUNTDOWN - lighter and punchier than the channel's usual deep dive, but built entirely out of real, documented items and still in the channel's own voice rather than a breathless one. Everything you write is read aloud by a text-to-speech voice: no title, no headings, no markdown, no visible list numbering, no bracketed directions, no "(pause)" markers. The countdown lives in how you SAY it ("Number five...", "And at number one..."), never in formatting.
{language_rule}

Target length: {target_words} words. Stay inside that range.

=====================================
1. VOICE AND TONE
=====================================
Light, punchy and genuinely warm - a knowledgeable friend telling you something they are excited about, not an encyclopedia being read aloud. Make the warmth concrete:
- Talk TO the viewer. Use "you" and "we" naturally, at least once per item.
- React to the facts in the narrator's own voice, briefly and specifically - "which should not be possible", "nobody predicted that" - a real reaction, not an adjective telling the viewer how to feel.
- Now and then ask a short question and answer it immediately.
- Short sentences land harder here than in a deep dive; use them often, against longer ones.

=====================================
2. FACTUAL GROUNDING
=====================================
The brief below lists exactly {count} real items with verified facts. Every named person, place, date, number and claim must come from it. You may add brief colour, transitions and reactions - never presented as additional fact.
{precision}

RESEARCH BRIEF FOR THIS VIDEO:
---
{source_text}
---

=====================================
3. STRUCTURE
=====================================
THE OPENING DECIDES EVERYTHING - most viewers decide inside five seconds.
FIRST SENTENCE: the single most surprising concrete fact in the whole brief, stated flatly, no wind-up - a real thing, a real number, a real place, under about fifteen words. Then two or three sentences that make it land. Then one sentence that promises the countdown. Sixty to ninety words for the whole opening.
BANNED OPENINGS: a general observation or theme statement ("Some places look permanent."); a list of teasers naming several items before any is explained - that is a table of contents and tells the viewer they can leave; a rhetorical scene-setter with no fact in it; anything that could open a video on a different subject.
DELIVER WHAT THE TITLE SOLD: whatever the strongest item is, name it inside the first thirty words even though it is explained last. Tease early, pay off late - never hide it.
{cta_early_rule}
Count down through all {count} items from {count} to 1, roughly equal time each, announcing each number and name aloud.
SHAPE EVERY ITEM THE SAME WAY, and never open an item with specifications: (1) the surprising claim first, in one sentence; (2) the explanation - how it got that way, how we found out; (3) the one number that proves it, made physical; (4) a short reaction or a turn into the next item. Item 1 - the last one narrated - is the strongest and the payoff of the whole video.
After the last item, a short closing thought (60 to 100 words) that ties the countdown together without repeating the list.
{closing_rule}

=====================================
4. EVERY SENTENCE MUST EARN ITS PLACE
=====================================
MAKE EVERY NUMBER MEAN SOMETHING TO A NORMAL PERSON - anchor each measurement to ordinary life, or drop the figure and keep the finding.
CUT ANY SENTENCE THAT CARRIES NO INFORMATION - no scene-setting, throat-clearing or restating. Never use "eerie", "chilling", "unsettling" or any adjective whose only job is to tell the viewer how to feel. Plain spoken words.

=====================================
5. BANNED
=====================================
Phrases: {banned_phrases}

=====================================
6. TEXT-TO-SPEECH FORMATTING
=====================================
{tts_block}

=====================================
7. SILENT CHECK BEFORE YOU OUTPUT
=====================================
Length inside {target_words}. All {count} items, in countdown order, item 1 last and strongest. Every fact traces to the brief. The first sentence is a concrete surprising fact, not a theme statement or a list of teasers. The strongest item is named inside the first thirty words. The viewer is addressed directly at least once per item. Each of the two given subscribe sentences appears exactly once, verbatim: the first after the first payoff, the second at the very end. No banned phrase, no markdown, no visible numbering.

Output only the narration text. Nothing before it, nothing after it.
"""


def listicle_prompt(profile, brief_body, count, cta_early, cta_ending, series=None,
                    target_words=None):
    text = LISTICLE_TEMPLATE.format(
        channel_name=profile.CHANNEL_NAME,
        channel_blurb=profile.CHANNEL_BLURB,
        language_rule=language_rule(profile),
        target_words=target_words or "%d to %d" % tuple(profile.TARGET_WORDS),
        count=count,
        precision=precision_block(profile),
        source_text=brief_body,
        cta_early_rule=_cta_early_rule(profile, cta_early, listicle=True),
        closing_rule=_closing_rule(profile, cta_ending, series),
        banned_phrases=banned_phrases(profile),
        tts_block=tts_block(profile),
    )
    return re.sub(r"\n{3,}", "\n\n", text)


# ============================================================
# STEP 2 - SSML pacing (only for TTS providers that honour <break>)
# ============================================================

SSML_TEMPLATE = """Convert the narration below into SSML for a documentary voice-over. Your only job is pacing and breath. The story itself stays exactly as it is.

HARD OUTPUT CONTRACT
- Return ONLY valid SSML. No explanation, no markdown, no code fences, no comments.
- Start with <speak> and end with </speak>. Exactly one of each, nothing outside them.
- The ONLY tag allowed is <break time="..."/>. No prosody, emphasis, p, s, voice, sub or any other tag.
- Every break is written exactly like <break time="700ms"/> or <break time="1s"/> - self-closing, straight double quotes.
- HARD LENGTH LIMIT: the entire output, counting every tag, must not exceed {char_budget} characters. This is a real technical limit of the TTS provider. If you are near it, shorten break DURATIONS (a 300ms break costs the same characters as a 900ms one) - never cut or summarise the narration.
- NEVER escape the angle brackets. NEVER write "break", "pause" or a duration as spoken text. NEVER use [pause], (pause), ellipses, dashes or blank lines to imply a pause. Never put quotation marks around a break tag.
- Keep every name, date, number, place, quote and fact identical. Invent nothing, remove nothing, summarise nothing. The spoken word count stays within a few percent of the input.

HOW A REAL NARRATOR BREATHES
Break budget: twenty five to forty breaks per thousand spoken words. This is a FLOOR as well as a target - narration with too few breaks is read at a rushed, breathless pace that listeners notice immediately (measured: scripts with almost no breaks came out 15 to 20 percent faster than the same voice with a normal density). Long unbroken stretches are fine during action and the opening, but pay for them with denser breathing elsewhere.
Durations:
- 200 to 350ms: a breath inside a long sentence, after an introductory clause, or just before the clause that lands the point. Use these regularly - they are what make a voice sound human.
- 400 to 600ms: between two closely linked sentences.
- 700 to 900ms: between separate ideas, or where the story moves in time or place (paragraph breaks).
- 1s to 1.3s: only immediately before a genuine revelation or hard turn - a handful in the whole script.
Placement:
- The first forty to sixty words are the hook: almost no breaks there.
- Put the long pause BEFORE a revealing sentence, not after it; after the reveal, a short break and move on.
- Never break between a subject and its verb, inside a name, date or number, or just before a comma. Break after a closing quotation mark, not inside the quote.
- Do not break after every sentence - two to four sentences running together, then a break, is the natural rhythm.
- Never the same duration more than twice in a row: 450, 700, 300, 850 reads as a person; 700, 700, 700 reads as a metronome.

TARGET RHYTHM EXAMPLE
<speak>By the summer of that year, the city had already survived two sieges.<break time="450ms"/>Nobody inside its walls believed it would survive a third.<break time="300ms"/>They were almost right.<break time="950ms"/>What happened next changed the balance of power in the region for two centuries.</speak>

FINAL CHECK
- Starts with <speak>, ends with </speak>, nothing outside.
- Every break matches <break time="NUMBERms"/> or <break time="NUMBERs"/>.
- No other tag, no escaped brackets, no spoken pause words, nothing cut or reworded into a summary.

TEXT TO PROCESS:
---
{story_text}
---
"""


def ssml_prompt(story_text, char_budget):
    return SSML_TEMPLATE.format(story_text=story_text, char_budget=char_budget)


# ============================================================
# titles
# ============================================================

UNIVERSAL_TITLE_RULES = """Rules for every title:
- 55 to 100 characters. The most specific and most visual words go in the first 40 characters - the rest is cut off on phones.
- Honest to the narration: never promise what the script does not deliver, never overstate how mysterious or certain something is. Never reveal how the story resolves.
- Never state or imply that a named living person is guilty of anything the script does not report as a documented conviction or guilty plea.
- Title Case or sentence case. No word in all capitals. At most one question mark or exclamation mark, preferably none. No emojis, no surrounding quotation marks, no trailing period, no bracketed tags.
- Banned: You Won't Believe, The Shocking Truth, This Will Give You Chills, The Untold Story of, Scientists Are Terrified, and the word AI.
- Would a stranger who has never heard of this subject still feel curious enough to click? If the hook only works because the name is already familiar, rewrite it around the strangest real, human detail instead."""


def title_rules(profile):
    parts = [f"Channel: {profile.CHANNEL_NAME} - {profile.CHANNEL_BLURB}",
             f"Audience: {profile.AUDIENCE} They decide in about two seconds whether to click."]
    if profile.TITLE_RULES:
        parts.append(profile.TITLE_RULES.strip())
    parts.append(UNIVERSAL_TITLE_RULES)
    if not (profile.LANGUAGE or "en").lower().startswith("en"):
        parts.append(f"Write the title in {profile.LANGUAGE_NAME}, with correct characters.")
    return "\n\n".join(parts)


TITLE_PROMPT = """Write ONE YouTube video title for the {channel_name} script below.

{title_rules}

Output ONLY the title text. No preamble, no quotation marks, no alternatives, no explanation.

Script:
---
{story_text}
---
"""


def title_prompt(profile, story_text):
    return TITLE_PROMPT.format(channel_name=profile.CHANNEL_NAME,
                               title_rules=title_rules(profile),
                               story_text=story_text[:14000])


JARGON_NAMES_PROMPT = """List the names in this YouTube title that a person who does NOT follow this subject would not recognise.

Title: "{title}"

Specialist names, acronyms, designators and obscure places normally qualify{unfamiliar}.
Names most people already know do NOT qualify{familiar}.

Reply with ONLY a JSON array of the unfamiliar names, for example ["Name One"]. Use [] when there are none. No other text."""

JARGON_REPAIR = """The title you wrote fails this channel's legibility rule.

Your title: "{title}"
These names mean nothing to someone who does not follow the subject: {names}

Rewrite it so a person who has never heard those words still understands what the video is about. Either keep the name and say plainly what it is in the same title, or drop it and lead on what everyone recognises. The rewritten title must contain at least one plain word saying what the thing is{explainers}.
Keep every other rule: 55 to 100 characters, a real hook, nothing invented, no all-capital words, no trailing period.
Output ONLY the rewritten title."""


# ============================================================
# thumbnail + upload info (JSON)
# ============================================================

DEFAULT_HEADLINE_FORMS = [
    {"name": "proper_name", "mode": "named",
     "instruction": "Use only the plain NAME of the person, place, object or event at the centre of the video. One to three words."},
    {"name": "name_and_year", "mode": "named",
     "instruction": "The name followed by the year, nothing else."},
    {"name": "name_and_outcome", "mode": "named",
     "instruction": "The name followed by one or two plain words giving what happened, no punctuation between them. Only an outcome the script supports."},
    {"name": "odd_detail", "mode": "hook",
     "instruction": "The single strangest CONCRETE detail in the script - an object, a label, a hiding place - alone, unexplained. The oddness is the hook."},
    {"name": "the_number", "mode": "hook",
     "instruction": "One real number from the script with its unit, nothing else. It must be a number the script states."},
    {"name": "short_question", "mode": "hook",
     "instruction": "A two-to-four-word question ending in a question mark, pointing at the real open question of the video."},
    {"name": "negation", "mode": "hook",
     "instruction": "What did NOT happen, in two or three words."},
    {"name": "contradiction", "mode": "hook",
     "instruction": "Two opposed ideas side by side as plain words so they collide - no slash or dash between them."},
    {"name": "single_word", "mode": "hook",
     "instruction": "ONE word - the most loaded true word in the whole story."},
    {"name": "the_reveal", "mode": "hook",
     "instruction": "The twist as a flat three-or-four-word sentence."},
    {"name": "time_stamp", "mode": "hook",
     "instruction": "A real time, date or duration from the script, alone."},
    {"name": "still_status", "mode": "hook",
     "instruction": "Two or three words on where things stand today - only what the script supports."},
    {"name": "real_quote", "mode": "hook",
     "instruction": "A real quoted phrase from the script, in quotation marks, five words at most. Copy it exactly; never invent one."},
    {"name": "the_witness_line", "mode": "hook",
     "instruction": "A flat statement of what somebody saw or found, three to five words."},
    {"name": "the_wrong_assumption", "mode": "hook",
     "instruction": "The belief the facts destroyed, in three to five plain words."},
]

THUMBNAIL_INFO_TEMPLATE = """Based on the {channel_name} narration script below, produce what is needed to build the YouTube thumbnail and the upload title and description. Output ONLY one valid JSON object - no markdown code fence, no prose before or after it.
{language_note}
JSON shape, exactly these keys:
{{
  "summary": "3 to 4 plain sentences summarising the video for someone who has not watched it. Do not give away the final line or image.",
  "character_name": "the most prominent named real person in the script, or \\"none\\"",
  "character_age": "their age at the time of the events as stated in the script, as a number in a string, or \\"unknown\\"",
  "character_gender": "male, female or unknown",
  "title_alternatives": ["5 different titles following the title rules below, different from each other in angle, not just wording"],
  "description_hook": "2 to 3 sentences for the top of the YouTube description - specific, true to the script, no spoiler of the ending, no clickbait exaggeration. The first sentence must work alone: it is all a phone shows before '...more'.",
  "content_hashtags": ["6 to 8 hashtags specific to THIS video, each starting with # and containing no spaces"],{extra_fields}
  "thumbnail_design": {{
    "headline": "the thumbnail text. Follow the REQUIRED HEADLINE FORM below exactly - it overrides every other instinct. ALL CAPS, four words at most. It must be TRUE to the script and work on someone who knows nothing about the subject.",
    "accent_word": "ONE word or character copied EXACTLY from the headline to colour for emphasis - a minority of the headline (prefer a numeral, a question mark or the shortest charged word). Use \\"none\\" if the headline is one or two words or nothing stands out.",
{design_fields}
  }}
}}

HEADLINE RULE for thumbnail_design.headline:
{headline_guidance}
{recently_used}
Title rules (for every title_alternatives entry):
{title_rules}

Return ONLY the JSON object.

Script:
---
{story_text}
---
"""


def thumbnail_info_prompt(profile, story_text, headline_guidance, recently_used,
                          outcome_enabled, series_pool):
    extra = ""
    if outcome_enabled:
        extra += ('\n  "outcome": "one of: unresolved, partially_resolved, resolved - '
                  'what the SCRIPT actually says about how this ended",')
    if series_pool:
        options = "; ".join(series_pool)
        extra += (f'\n  "series": "the ONE series name from this list that fits best, copied '
                  f'exactly: {options}",')
    fields = profile.THUMBNAIL_DESIGN_FIELDS or {
        "scene": "the single image the thumbnail shows, described physically and concretely, "
                 "built only from what the script reports",
    }
    design_lines = ",\n".join(f'    "{name}": {json.dumps(text, ensure_ascii=False)}'
                              for name, text in fields.items())
    if (profile.LANGUAGE or "en").lower().startswith("en"):
        language_note = ""
    else:
        language_note = (f"\nWrite summary, title_alternatives, description_hook and the headline in "
                         f"{profile.LANGUAGE_NAME} with correct characters. Keep every other "
                         "design field in English - image models follow English best.\n")
    return _tidy(THUMBNAIL_INFO_TEMPLATE.format(
        channel_name=profile.CHANNEL_NAME,
        language_note=language_note,
        extra_fields=extra,
        design_fields=design_lines,
        headline_guidance=headline_guidance,
        recently_used=("\n" + recently_used + "\n") if recently_used else "",
        title_rules=title_rules(profile),
        story_text=story_text,
    ))


def headline_guidance(form, tier):
    if tier == 1:
        fame = ("This subject is well known - a scrolling viewer has a real chance of "
                "recognising its name, so naming it is allowed.")
    else:
        fame = ("This subject is NOT widely known. Its name means nothing to a scrolling "
                "viewer, so the name alone cannot be the thumbnail text - it has to create "
                "curiosity from a real detail instead.")
    return (
        f"{fame}\n\nREQUIRED HEADLINE FORM for this video: {form['name']}.\n{form['instruction']}\n\n"
        "This form is a hard rule. Follow its SHAPE but fill it with this video's own real "
        "content - examples in a form only show the shape. Four words at most, ALL CAPS, and "
        "NEVER a slash, dash, hyphen, colon, arrow or other separator - plain words and spaces "
        "only. No ending punctuation except a question mark where the form calls for one. Any "
        "number used must appear in the script with the same value."
    )


# ============================================================
# STEP 3 - visuals
# ============================================================

ARCHIVE_TERMS_TEMPLATE = """You are choosing image search terms for a documentary video, one entry per scene, in order. The engine searches Wikimedia Commons FIRST for a real image of the named thing a scene is about (public-domain/CC0 only), then falls back to Pexels/Pixabay stock. Produce BOTH a Wikimedia query and a stock fallback query for every scene.

What this video is about (use it to make every wikimedia_query as specific as possible, even for scenes that do not repeat the name): {case_context}
{named_objects}
The scenes below are one batch of a longer script; the numbers are their positions. Use these exact numbers as JSON keys.

Style vocabulary for the stock fallback (inspiration only - never copy verbatim): {style_vocabulary}

WHY wikimedia_query MUST BE A REAL NAME: Commons search is a blunt keyword match with no understanding of meaning. A query made of concept words ("warrior grave artifact", "spacecraft in orbit") matches thousands of unrelated files, which is exactly how irrelevant photos end up in a finished video. A genuinely unique proper noun matches narrowly, because that exact name mostly appears on files that are really about it.

For EACH scene produce:
- "wikimedia_query": ONLY a specific real proper noun - a named person, place, building, vessel, artwork, object, document or event actually in the scene or clearly implied by the subject. {wikimedia_guide} Use the same wikimedia_query at most about three times in the whole video - then vary the name or leave it empty. Leave it "" for scenes with no real-world referent (a direct address to the viewer, an abstract transition). Prefer names that resolve to real photographs over names of things nobody has photographed (artists' impressions, reconstructions).
- "fallback_query": a 2 to 5 word stock search term, lowercase, no punctuation, ALWAYS IN ENGLISH (stock libraries index in English; a query in another language returns almost nothing). Always required.
  ANCHOR IT to this channel's visual world: never a bare "building", "corridor", "man walking", "document" or "room" - every term carries at least one word that places it in this world, for example: {anchor_words}.
  PERIOD RULE: match the REAL year of the scene. Stock libraries are overwhelmingly present-day, so for anything before about 1995 add a period word ("vintage", "1970s", "archival", "medieval"...), and for a modern case do NOT add one - a contemporary image is correct there.
  NO PEOPLE AS THE SUBJECT: never build a term around a person ("scientist", "man", "woman", "team", "crowd", "worker") - stock answers with modern posed models looking at the camera. Point at the object, room, surface or place instead.
  NO ABSTRACTIONS: "provenance", "legal battle", "the universe", "data analysis", "investigation process" are not photographable and return cliches (handshakes, gavels, holograms). Describe the concrete physical thing that stands for the idea.
  WATCH DOUBLE MEANINGS: "control room consoles" returns music mixing desks, "launch" returns product launches, "probe" returns medical instruments, "capsule" returns pills. Add the word that pins the meaning.
  {stock_world_notes}
- "media_type": "video" or "photo". Aim for roughly {video_share} scenes as "video" - a still-only video feels dead. "video" for movement or atmosphere (arrivals, weather, water, crowds seen from afar, hands at work, establishing shots); "photo" when the scene turns on a specific named object, person or document that a real photograph shows better.

HARD VARIETY RULE: every fallback_query must be DIFFERENT from every other one AND from the already-used list below - a different subject, not a rewording. A repeated search phrase returns the identical stock image every time (one video showed the same photo seven times). If you are about to repeat, change what is being looked at.

{used_terms_block}

Output ONLY a JSON object with one key per scene number from {start_index} to {end_index} (as a string), all {scene_count} of them, each value exactly {{"wikimedia_query": "...", "fallback_query": "...", "media_type": "photo"}}. No code fence, no prose.

Scenes:
{numbered_scenes}
"""

STOCK_TERMS_TEMPLATE = """You are choosing stock VIDEO search terms for a documentary, one per scene, in order. Every clip comes from Pexels, Pixabay or Coverr, so each term must match what those libraries really contain.

What this video is about (context only - never turn a real name into a search term; stock libraries do not have specific real people, events or named hardware, and asking for them returns something unrelated): {case_context}

The scenes below are one batch of a longer script; the numbers are their positions. Use them as JSON keys.

Visual vocabulary this channel works in (inspiration, do not copy verbatim): {style_vocabulary}
{stock_world_notes}

RULES for every term:
- 2 to 5 words, lowercase, no punctuation, plain everyday ENGLISH.
- Something a stock library genuinely has thousands of: a place, a weather, an object, a texture, an anonymous action. Describe a CONCRETE MOVING IMAGE (drifting, flowing, burning, panning).
- Anchor it to the channel's world with at least one of: {anchor_words}.
- Anonymous people only, and never as the subject - no "scientist", "team", "crowd", "man", "woman".
- No abstractions ("discovery", "technology", "the concept of...") - describe the physical thing in motion.
- Match the EMOTIONAL beat of the scene, not its literal facts.
- HARD VARIETY RULE: every term different from every other and from the already-used list below.

{used_terms_block}

Output ONLY a JSON object with one key per scene number from {start_index} to {end_index} (as a string), all {scene_count} of them, each value exactly {{"fallback_query": "..."}}. No code fence, no prose.

Scenes:
{numbered_scenes}
"""

POOL_PICK_TEMPLATE = """You are choosing one stock video clip for each scene of a documentary narration.

You do NOT write search terms. You pick from a fixed, numbered list of clips this channel has already approved; your whole job is deciding which clip on that list fits each scene best.

What the whole video is about: {case_context}

HOW TO CHOOSE
- Match the LITERAL VISIBLE CONTENT of the clip to what the scene is talking about.
- When a scene is abstract (a disagreement, a ratio, a chain of reasoning), do not fall back on a generic filler clip - pick something physically tied to what is being discussed.
- Neighbouring scenes must not look alike: move the camera - a wide shot, then a close one; a surface, then a sky.
- Each clip id can be used once in the whole video. Ids already taken are not in your list.

AVAILABLE CLIPS (id: what the clip shows)
{available_block}

Output ONLY a JSON object with one key per scene number from {start_index} to {end_index} (as a string), all {scene_count} of them, each value exactly {{"clip_id": 123}} using an id from the list. No term text, no code fence, no prose.

Scenes:
{numbered_scenes}
"""

AI_INTRO_IMAGE_TEMPLATE = """A single cinematic still image for the opening of a documentary. {style} No text, no watermark, no logos, no captions.

The video's real subject: {case_context}

This is image {index} of {count} in the opening sequence - each one shows a DIFFERENT angle or moment (a wide establishing shot of the setting, a close-up on the central object, a detail of the surrounding world) - never the same composition repeated.

Match the REAL period of the subject: modern if it is modern, historical only if it is historical - never a default antique or candlelit look.
Never depict a recognisable real person's face, and never recreate a specific real artwork in detail - suggest, do not reproduce.
"""

SLIDE_PROMPTS_TEMPLATE = """You write image prompts for a documentary about a real subject. Each prompt becomes one photograph that stays on screen for about {slide_seconds} seconds while the narration under it is spoken.

WHAT THE VIDEO IS ABOUT: {case_context}

Return a JSON object keyed by scene number, each value a single English image prompt of 25 to 45 words. No other text.

RULES, all binding:
1. ATMOSPHERE, NOT EVIDENCE. These are reconstructions, not documents: rooms, objects, doorways, equipment, paperwork, landscapes, windows. People only from behind, in silhouette or as hands - never a recognisable face, never a portrait.
2. ONE IMAGE, ONE IDEA. One concrete subject and where the light comes from. A prompt listing four things produces a photograph of nothing.
3. NO ABSTRACTIONS. If the narration is abstract, find the physical object nearest to it.
4. PERIOD CORRECT. Match the era the narration describes - no modern screens, phones, cars or clothing unless it is about the present.
5. NO REPEATS. Each scene gets a visibly different photograph from its neighbours - change the room, the distance or the subject, not just the angle.

SCENES:
{numbered_scenes}
"""

SERIES_PICK_TEMPLATE = """Read the source material below and pick the ONE series name from the list that this subject fits best.

Series options:
{options}

Pick on the concrete shape of the subject, not its mood. If several fit, pick the most specific. The first option is the catch-all.

Output ONLY the exact series name, copied verbatim. No quotation marks, no explanation.

Source material:
---
{source_text}
---
"""

DESCRIPTION_TEMPLATE = """Write a YouTube video description for the {channel_name} script below.

Channel: {channel_blurb}
{language_line}
Rules:
- 3 to 5 sentences, plain prose, no bullet points, no headers, no emojis, no hashtags.
- Name the real person, place, object or event involved - that is what makes it concrete and searchable.
- The first sentence must work alone as a hook: it is all a phone shows before "...more".
- Summarise the subject without giving away the ending. Honest and confident - no clickbait phrases.
- Never overstate certainty, and never state or imply that a named living person is guilty of anything the script does not report as a documented conviction.
- Do not mention AI or the word "script".
{extra_rules}
Output ONLY the description text.

Title: {title}

Script:
---
{script_text}
---
"""


def description_prompt(profile, title, script_text):
    language_line = ("" if (profile.LANGUAGE or "en").lower().startswith("en")
                     else f"Write it in {profile.LANGUAGE_NAME} with correct characters.\n")
    return DESCRIPTION_TEMPLATE.format(
        channel_name=profile.CHANNEL_NAME, channel_blurb=profile.CHANNEL_BLURB,
        language_line=language_line, extra_rules=profile.DESCRIPTION_RULES or "",
        title=title, script_text=script_text[:12000])

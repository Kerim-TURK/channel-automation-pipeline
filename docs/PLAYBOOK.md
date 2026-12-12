# Playbook - what running the channels taught

The code carries the mechanics; this file carries the judgement. Everything
here was learned on real channels (history, aviation and maritime
disasters, space missions, art crime, and a Turkish-language psychology
channel), most of it by getting it wrong first. Where a number is given, it
was measured.

---

## 1. Choosing a niche

**Test for clone farms before anything else.** Search YouTube with the
*channel* filter for two or three plausible channel names in the niche. A
healthy niche returns varied, unrelated channels. A colonised one returns a
stack of same-name channels with near-identical AI-written descriptions,
almost all under 100 subscribers - the fingerprint of a paid "make money
with AI channels" course. Measured examples: "space facts" returned 20 of 20
same-name channels; financial history returned 8-10 clones per name. A new
channel in such a swarm is camouflaged into the dead lookalikes, and it is
the shape YouTube's inauthentic-content rules are written for.

**Then test demand separately**: search the topics (not channel names) and
look at real view counts on real videos. The best niche found this way was
art crime: huge single-video demand, and a channel-filter search that
returned literally nothing.

**A dead angle and a live one can be one word apart.** In space, "facts"
channels were dead; "the final images of a named probe" pulled millions -
and new channels doing the right angle with *unnamed* subjects ("The
Spacecraft That Vanished") were dead too. **Name the real thing** - in the
topic, the title and the thumbnail. That rule is in the example profile's
title rules; keep it.

**Check the name**: handle availability (a 404 on youtube.com/@name), no
trademark overlap, and none of the swarm's words in it ("Cosmic", "Facts",
"Mysteries", "Ledger", "Empire").

---

## 2. The first 40 seconds

Measured on the channels: **a third to a half of viewers leave in the first
24-40 seconds.** The opening is the single highest-leverage text you have.

- **Lead with the paradox**, the one thing that should not be possible.
  Not the theme: "some worlds look permanent" is a theme statement, and a
  theme statement is not a hook.
- **Shape, measured on successful channels**: the first sentence is a normal
  sentence (median 7-12 words), not a fragment; a question lands around
  the third sentence; numbers stay out of the hook and arrive in the
  orientation. The "four five-word sentences" staccato opening was a rule
  we invented - measurement showed successful channels do the opposite, and
  it reads machine-made. Short is fine; short AND abstract ("Spacecraft
  wait. They cross empty space.") is the failure.
- **Name the title's subject within the first ~30 words.** Tease early, pay
  off late - hiding the thing the title sold until the end loses the people
  who clicked for it.
- **The early subscribe line goes after the first real payoff**, never
  before (it once sat 35 seconds in, before anything had happened).
- The pipeline enforces the measured shape in code (`OPENING_CHECK`) and
  rotates hooks, cold opens, stances and cadences so openings do not repeat.

---

## 3. The body

- **Every number must mean something physical** ("hotter than a pizza
  oven"), and one unit per number - "one hundred kelvins, or minus one
  hundred seventy-three degrees Celsius" is exhausting aloud.
- **Cut sentences that carry no information.** Worldbuilding atmosphere is
  capped (three phrases per script); the rest is fact.
- **Precision registers per niche**: legal (charged / convicted /
  acquitted / never identified must never blur), scientific (measured /
  imaged / inferred / contested / hypothesis), historical (documented /
  reported / legend). Put yours in `PRECISION_RULES`.
- **Honest endings**: resolved, partial or unresolved - say which. Withholding
  a real answer to sound mysterious makes every video sound the same, and
  the thumbnail must not claim an outcome the story does not have
  (`OUTCOME_CLAIMS`).
- **A late turn** around 80% of the runtime, open loops that close,
  direct address to the viewer in more than half the paragraphs.
- **Meta-words leak.** "Composite", "dramatized", "this script", "research
  brief" - words about how the script was made - appeared in narration
  before they were banned. Ban your pipeline's own vocabulary.
- **Test prompt changes at full length.** A 2,600-word prompt squeezed into
  a 180-word test produces scaffolding and tells you nothing.

## 4. Countdowns (Top-N)

Countdowns get watched and rarely get subscribed to. Keep single-subject
deep dives the spine of the channel and countdowns a minority
(`LISTICLE_CHANCE`). When you make one: the first sentence is the single
most surprising concrete fact; deliver what the title sold early; each item
has a fixed shape (strange claim, explanation, one physical number, a
reaction).

---

## 5. Titles and thumbnails

- The real name in the title. A title with no real name is a failure however
  well written.
- **One house style per channel.** The grid of thumbnails side by side is
  what a viewer judges; consistency is the brand. If thumbnails feel
  repetitive, vary the per-video fields (object, scene, accent word), not
  the medium or the palette.
- **No fake faces of real people.** Victims, suspects and missing persons are
  real; an invented face presented as theirs is both a platform risk and
  wrong. Styles with faceless figures (miniature dioramas, silhouettes,
  objects) solve it structurally instead of asking the image model to
  behave.
- **Low image quality is enough.** Measured: low costs about $0.005 per
  image, high twenty times more; when a thumbnail looked weak, the cause was
  always the composition in the prompt. The pipeline locks it.
- Thumbnails are set after the upload, so a thumbnail failure never costs the
  upload.

---

## 6. The voice

- **Test the voice in the channel's language on real paragraphs before
  anything else.** Measured: all 44 Turkish voices of one premium provider
  mispronounced Turkish on every line; the free Microsoft Edge Turkish voice
  was correct. "Multilingual" on a price list proves nothing.
- **Measure the speaking rate** (`tools/measure_speech_rate.py`). Both the
  video length and the picture timing depend on it, and a hand-kept
  constant drifted twice.
- **Pauses are markup, and markup gets dropped.** With SSML voices the
  pipeline enforces a floor of pause tags per 1,000 words and repairs a thin
  script in code; a model asked nicely under-delivered.
- Fit the script to the provider's real character limit - a script over it
  gets cut or rejected, sometimes silently.

---

## 7. Pictures

- **Stock libraries cannot show specific real things.** "Venus" returned a
  green Icelandic lava field with a road; "mission control" returned a music
  mixing desk; "rocket launch crowd" returned a modern launch inside a 1981
  story. Stock terms must describe what stock really contains; real names
  go only to Wikimedia Commons.
- **Commons indexes named things**, not themes: ships, aircraft types,
  artworks, museums, probes, places. Named-thing channels get real archive
  photos; the research step collects the exact names for it.
- **Never a person word as the subject of a stock search** (you get a modern
  face in a 1920s story) and add a period word for anything old.
- **Remember what was already used**, per video and across videos - one
  video once showed the same stock photo seven times.
- The end state for atmosphere channels is your own approved clip library
  (`tools/collect_stock_clips.py` -> review -> `LOCAL_LIBRARY`).
- AI-generated opening stills were repeatedly the best imagery in a video;
  use them where the opening matters (`AI_INTRO`).

---

## 8. Never make the same video twice

Real numbers: an aviation channel had published the same crash twice (2 of
29 videos); a mystery channel had 13 repeated cases, four of them only
findable because the names were spelled differently (Puit / Pruitt).

- The topic guard compares **real-world identities**, not titles. Keep its
  registry seeded (`tools/topic_registry.py seed`) - an empty registry
  protects nothing.
- A half-working ledger is worse than a broken one: the seed pool once
  compared the model's (translated) titles against the pool's hints, never
  matched, and reported "12 left" while eliminating almost nothing. The
  pipeline matches hint to hint.
- **Check new seeds against the pool** before adding them; two seeds for one
  case are two videos (`tools/check_channel.py` flags likely pairs).
- The model's identity keys vary between runs (`daniel-price-1989` vs
  `daniel-price-grandcanyon-1989`; once even 1960 vs 1968 for the same
  experiment). Keys therefore also match on shared distinctive parts, and a
  cheap adjudicator call handles what keys cannot. Errors lean towards
  missing a duplicate, never towards wrongly blocking a new topic.

---

## 9. Rendering and publishing

- **Parallel renders once shared one temporary audio file**, so voice and
  music died at the same instant mid-video and ffmpeg still exited 0. The
  engine fix is in `engine/`; the audio check before upload stays as
  insurance (it caught real broken files).
- The engine sometimes writes a complete video and still exits non-zero -
  the pipeline salvages finished videos whose length matches the narration.
- A finished video was once lost because a media player held a file open
  during clean-up. Clean-up never fails a run now.
- **Scheduling must read the channel's real latest video** and never land in
  the past: YouTube publishes a past `publishAt` immediately (a relaunched
  channel's first upload went public unscheduled that way).
- A Google OAuth app left in "Testing" logs out every 7 days - publish the
  consent screen.
- YouTube's **country of residence** is a legal/payment declaration (it must
  match your payment and tax residence), not an audience setting. Reach
  comes from the video's language, title, description and early viewers.
- Disclose synthetic media (`CONTAINS_SYNTHETIC_MEDIA`), and skip stories
  whose central person was a minor (`SKIP_MINOR_SUBJECTS`).

---

## 10. Cost

- The script model is most of the bill. Research on free Gemini first
  (model 0) and pay for writing, not for looking things up.
- A cost spike once showed **cost per request up, request count flat** - the
  signature of reasoning tokens. Short utility calls send reasoning "none"
  (a reasoning model given 60 tokens spent them all thinking and returned
  nothing, 6 times out of 7). Whether the two big writing calls lose quality
  at low reasoning effort was never measured; `STORY_REASONING_EFFORT` is the
  switch if you want to test it.
- `channels/<key>/state/usage_log.csv` records every call's tokens - look
  there before guessing.

---

## 11. How to work on a channel

1. Read every script before it goes out.
2. Change one thing at a time; test on one or two videos.
3. Take an analytics snapshot before and after (`tools/fetch_analytics.py`).
   View percentage judges the script; CTR (Studio only) judges the package.
4. Put fixes in `pipeline/core/`, not in a copy. The original channels were
   copies of each other; a fix made in one routinely never reached the
   others, and the same bugs were found five times.

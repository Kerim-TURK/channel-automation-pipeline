Put background music here - only music you are allowed to use in
monetised YouTube videos (YouTube Audio Library, Epidemic Sound, Artlist,
Uppbeat, your own).

No music ships with this package: the tracks that come with upstream
MoneyPrinterTurbo have no clear redistribution licence.

Do not use a single 3-minute track - the engine loops it with an audible seam
every few minutes. Build 20-minute mixes instead:

    python tools/build_bgm_mixes.py --channel <key> --source-dir <folder with your tracks>

It writes the mixes into this folder and prints a BGM_POOL block for the
channel's profile.py. Then set "bgm_type": "custom" in the channel's
settings.json.

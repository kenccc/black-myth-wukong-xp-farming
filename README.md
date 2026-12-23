# Wukong farm bot

Farms the two wolves next to the "Outside the Forest" Keeper's Shrine (Black Myth: Wukong, Chapter 1)
over Xbox Remote Play. Runs on the Mac alone. No AI service is called while it plays.

| Do this | With this |
|---|---|
| Start | `./start` |
| Stop | `./stop`, or Esc in the game window |
| See how it is doing | `./status` |

It keeps running when the terminal is closed. Before a long run: charger in, lid open, the bot's Chrome window
open (covered or minimised is fine), automatic macOS updates off, controller not paired to the Mac.

## How it works
- `bot/keep.py`: guard. Restarts the farm after a crash or 15 minutes without progress.
- `bot/__main__.py`: the farm run; reconnects a lost stream (`bot/reconnect.py`).
- `bot/farm.py`: the loop. Walk to the wolves, fight, Incense Trail Talisman back to the shrine (respawns them).
  Walking back and resting is the backup when the talisman fails.
- `bot/eyes.py`: what it reads from the picture. `bot/route.py`, `bot/place.py`: finding the way.
- `bot/stream.py`, `web/pad.js`: video in, virtual controller out. Buttons release by themselves after 0.4 s.

Needs the Incense Trail Talisman in the lower item slot.

## Files
`logs/farm.log` (what happened), `logs/stats.json` (current run), `data/runs/live` (last ~7 minutes of pictures),
`data/route.npz` (the way). New demonstration: `.venv/bin/python -m bot.record NAME`, end with Esc.

## Tests
`.venv/bin/python tests/levelups.py` replays recorded level-ups through the kill counter.

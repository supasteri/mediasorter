---
title: Troubleshooting
nav_order: 11
---

# Troubleshooting

Start with **Settings → Status** (what the sorter is actually using), the **Failed** filter on the Queue page,
and the container log: `docker compose logs --tail 100 sorter`.

## Nothing happens

- **Dry run is on.** Activity cards show "Dry run" and nothing moves. Turn it off under Settings → General.
- **Automatic processing is off.** Items show *Waiting*; right-click → Process now, or switch it on.
- **Paused.** The Overview says Paused; press Resume.
- **The folder isn't an inbox, or is skipped.** See [what's skipped](inboxes.md#folders-that-are-skipped-automatically).

## "Symlink to /share/..., which isn't visible in the container"

The link was made on the NAS and points at a host path. Add `HOST_PATHS=/share/Public=/data/public` (one pair per
share) to the compose file, or move the real folder into the inbox.

## Files are copied instead of hardlinked

Hardlinks can't cross shared folders. Put the inbox on the same share as the destination, or let it copy
(the default) and delete the original once you're done with it.

## Music goes to review although the album is well known

- Check **AI usage** and the beets log (`/config/beets/import.log`) for *skip* lines.
- Lower **Minimum album match** (Music, default 80 %) a little, or run beets by hand to see its candidates:
  `docker compose exec -it sorter beet -v import -t "<folder in staging>"`.
- Add an **AcoustID key** and **Discogs** (great for non-English music).

## MusicBrainz or another catalogue answers 503 / 403

They refuse requests without a proper user agent; mediasorter sends one. If *Test connections* fails, check
the NAS can reach the internet and isn't rate-limited (MusicBrainz allows about one request per second).

## The AI endpoint fails

- **Settings → AI provider → Test connections** shows the error.
- Local server on another PC: the NAS must be allowed through its firewall, and the server must listen on the
  network, not just `127.0.0.1`.
- The **AI usage** page shows each failed request with the server's reply.

## Items stay in staging

Staging is finished on every scan. If something stays, look for `beets exited` or `batch ... failed` in the
container log.

## Port already in use

Change the left-hand number in `ports: ["8765:8765"]` (e.g. `"8780:8765"`).

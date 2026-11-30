---
title: The web UI
nav_order: 9
---

# The web UI

Open `http://<nas>:8765`. Every page works on a phone too.

| Page | What it's for |
|---|---|
| **Overview** | what's happening now: the item being sorted with its progress, queue counts, today's activity, AI status; pause, scan now, automatic on/off |
| **Queue** | everything in your inboxes and its status. Right-click (or ⋯) for Process now, Put on hold, Release, Take out of queue, Retry, Process again, Ignore permanently; select several for bulk actions |
| **Folders** | your inboxes, library and review folders exactly as on disk; each entry shows what the sorter did with it (filed here from..., moved to...) |
| **Activity** | every action as a card with before/after paths, how it was identified, and **Undo** |
| **Review** | items that need you, with the reason; fix and **Send back to inbox** |
| **Library** | each content type's folder as covers or as folders, with search through all subfolders and "Open in Jellyfin/Stash/..." |
| **AI usage** | every AI request with plugin, purpose, time, tokens and cost |
| **Settings** | one page per settings file, with Test connections; Status shows the effective configuration |

![Queue](../screenshots/queue.png)

## Statuses on the Queue page

| Status | Meaning |
|---|---|
| Copying | still changing; checked again shortly |
| Waiting | automatic processing is off: waiting for you |
| Queued | will be processed next |
| Processing | being sorted now (with a progress bar) |
| Done | filed |
| Needs a look | processed, but something went to review |
| Failed | an error, shown on the row; Retry when fixed |
| On hold | won't be processed until you release it |
| Gone | left the inbox before it was processed |

## Keyboard

On the Queue page: arrow keys move, **Space** selects, **Shift+click** selects a range, **Enter** opens details,
the **Menu** key or **Shift+F10** opens the actions menu.

## Adult previews

Adult thumbnails are blurred unless **Show adult previews** (bottom of the sidebar) is on. The choice is
remembered per browser.

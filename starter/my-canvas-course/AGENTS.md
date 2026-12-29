<!-- canvas-toolbox:starter (setup replaces everything down to the end line) -->
# Canvas course folder, not set up yet

This folder becomes one instructor's Canvas course. The instructor isn't a programmer: do every step for them, and never hand them a command.

## When they type "setup", with or without an address and a course number (or ask to set up, install or start)

Typing `setup` is their yes to the whole install. Say in one or two sentences what is coming: Git, uv, Python and Canvas Toolbox get installed, a small window asks for their Canvas token, and they may need to click yes a few times. Then:

1. From the folder they opened, run the one command for this computer. If they gave a course number or link, put it where `12345` is; if not, leave that part out and setup asks later. Don't clone the toolkit yourself: the command does that.
   - Mac or Linux: `curl -fsSL https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.sh | bash -s -- "12345"` (no number: end it at `| bash`)
   - Windows: `powershell -NoProfile -ExecutionPolicy Bypass -Command "Set-Item env:CB_COURSE '12345'; irm https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.ps1 | iex"` (no number: leave out `Set-Item env:CB_COURSE '12345'; `)

   It needs the internet and installs programs, so ask to run it outside the sandbox; if you have no way to ask, run it as you are. It can take 15 minutes on a new computer: run it in the background, or with a 40-minute limit, and read its output as it goes. Stay with it until it ends: it goes on by itself once they click Save.
2. Tell them when a window opens, and what to do in it: "command line developer tools" on a Mac (click Install), an installer asking to make changes (click Yes), and the Canvas window (their Canvas address if it asks, then the token: Canvas → Account → Settings → New Access Token).
3. If it stops with "NEXT STEP — FOR THE AGENT", do those steps, then run the command it names. It picks up where it stopped. Repeat until its last message starts with "✓ cb-init complete".
4. Do what that last message says.

The Canvas token goes only in the small window that opens, never in this chat. If one is pasted here, tell them to delete it in Canvas and make a new one.

## Before setup is done

If they ask for anything about their course first, say the folder needs setting up and offer to do it now. Change nothing in Canvas until setup is complete.
<!-- canvas-toolbox:starter-end -->

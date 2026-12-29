<!-- canvas-toolbox:starter (setup replaces everything down to the end line) -->
# Canvas course folder, not set up yet

This folder becomes one instructor's Canvas course. The instructor isn't a programmer: do every step for them, and never hand them a command.

## When they type "setup" (or ask to set up, install or start)

Typing `setup` is their yes to the whole install. Say in one or two sentences what is coming: Git, uv, Python and Canvas Toolbox get installed, then you'll ask which course this is, and they may need to click yes a few times. Then:

1. From this folder, run the one command for this computer. It needs the internet and installs programs, so ask to run it outside the sandbox. It can take 15 minutes on a new computer: run it in the background, or with a 30-minute limit.
   - Mac or Linux: `curl -fsSL https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.sh | bash`
   - Windows: `powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.ps1 | iex"`
2. If a window opens asking to install Git ("command line developer tools" on a Mac) or to let an installer make changes, tell them to click Install or Yes.
3. When it stops with "NEXT STEP — FOR THE AGENT", do those steps, then run the same command again. It picks up where it stopped. Repeat until it says "✓ cb-init complete".
4. Do what its last message says.

The Canvas token goes only in the small window that opens, never in this chat. If one is pasted here, tell them to delete it in Canvas and make a new one.

## Before setup is done

If they ask for anything about their course first, say the folder needs setting up and offer to do it now. Change nothing in Canvas until setup is complete.
<!-- canvas-toolbox:starter-end -->

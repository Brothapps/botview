<p align="center"><img src="assets/icon.png" width="160" alt="Botview"></p>
<h1 align="center">Botview</h1>
<p align="center">See what your coding agents are doing right now,<br>and jump to the one that is waiting for you.</p>
<p align="center"><a href="README.ca.md">Català</a></p>

<p align="center"><a href="https://buy.stripe.com/eVq28qdPi7Mh9o56DX24000"><img src="assets/coffee.svg" width="236" alt="Buy us a coffee"></a></p>

<p align="center"><img src="assets/map.png" width="900" alt="Map of projects, agents, current steps, builds and test phones"></p>

A native Mac app with a window and a menu bar icon. It follows the language of your Mac: Catalan, Spanish, English, French, German or Japanese, and English for the rest. You can pick another one in the app's Language menu. The pictures show made-up data.

## What it does

- **A live map.** Each project branches into its agents, what each one is doing, and the builds, over-the-air updates and store submissions that come out of it. Each project shows its own icon, found in its files.
- **Click to dive in.** Open an agent to see its history, every step of a task, background commands and queued requests.
- **Waiting or just finished.** Only agents that need something from you, an answer or a permission, turn yellow and count in the menu bar. The rest show as finished.
- **Jump to the terminal.** Click an agent that is waiting for you, on the map or in the menu bar, and its terminal tab comes to the front.
- **A count in the menu bar** of how many agents are waiting.

<p align="center"><img src="assets/agent.png" width="900" alt="An agent opened: history, steps of the current task, what runs in parallel and queued requests"></p>

## Supported agents

| Tool | What you see |
|---|---|
| Claude Code | Everything, including the queue |
| Codex, Gemini, opencode | Tasks, steps, history and releases |
| Cursor, Copilot, Aider, Amp, Droid, Goose, Qwen, Kimi | Only whether they are open |

Gemini and opencode have only been tested with sample files.

## Supported terminals

| Terminal | What happens when you click |
|---|---|
| Terminal | Goes to the exact tab |
| iTerm2 | Goes to the exact tab (not tested yet) |
| Others | Brings the app to the front, without choosing the tab |

The first time, macOS asks whether Botview may control your terminal. It is only used to change tabs.

## Privacy

Nothing about you leaves your Mac. The only connection: once a day it asks GitHub whether there is a new version, without sending anything about you, and you can turn that off in its menu. It reads the history files your tools already keep on disk and the list of running processes, and never stops anything.

Passwords and keys it recognises are masked, but the map does show text from your conversations. Be careful with screenshots.

It stores the list of releases and a short error log in `~/Library/Application Support/Botview`.

## Install

**[Download Botview](https://github.com/Brothapps/botview/releases/latest/download/Botview.dmg)**, open the file and drag Botview to Applications. It needs an Apple Silicon Mac with macOS 15 or later. It is signed and checked by Apple.

### Build it yourself

It takes one command. It needs an Apple Silicon Mac with macOS 15 or later, the Swift tools (`xcode-select --install`) and Python 3. The first build also needs internet, for PyInstaller and the Outfit font.

```bash
git clone https://github.com/Brothapps/botview.git
cd botview
./build.sh          # creates dist/Botview.app
```

Then drag `dist/Botview.app` to Applications.

A build of your own is signed locally, so macOS may ask for the terminal permission again after each build.

## Test phones and simulators (optional)

<p align="center"><img src="assets/phone.png" width="800" alt="Turn, queue and performance charts of a shared test phone"></p>

If several agents share real phones, Botview can show who has each one, the queue, temperature, frame rate, CPU and memory. Shared iPhone simulators and Android emulators appear next to them, with their turn and queue. It reads them from `~/apps/.device-broker/state.json`, written by a separate service that is not published yet. Without that file, nothing is shown.

## Build turns

Several agents building at once can choke a Mac. `turns.py` makes them queue: one build always goes ahead, and a second one joins only if the Mac has room for it. OTA updates and GitHub releases (`gh release create` or `upload`) each have a queue of their own, with the same rule, so they never wait behind a long build. A command that also builds waits with the builds. Botview shows who is building, who is waiting and for which platform, with a progress bar. Drag the ones that are waiting to change who goes next. Click one to stop it, waiting or running, with everything it started. The same goes for the open processes. The progress is a guess, based on how long earlier builds took.

- By hand: `python3 turns.py run -- ./gradlew assembleRelease`. The turn ends by itself, even if the build crashes.
- On its own: turn on **Take turns to build** in the menu bar icon, or run `python3 turns.py on`. It adds a hook to Claude Code, Codex, Gemini, Copilot and opencode, whichever you have, and `off` removes it. In Codex you accept it once with `/hooks`. Cursor, Aider and the rest need the command above.
- To allow more builds at once: `BOTVIEW_BUILDS=3`.

## Limits

- Projects are recognised in `~/apps/<name>`. Anywhere else, the name of the session's folder is used.
- Whether a Codex, Gemini or opencode session is active is inferred from the open process and recent activity.
- "Unconfirmed" means a command finished without clearly saying whether it worked.

## Development

```bash
python3 Tests/test_collector.py && python3 Tests/test_agents.py
python3 collector.py --serve      # the map in your browser, at http://127.0.0.1:4777
```

- `collector.py`: reads the agents and prints JSON. Standard library only.
- `index.html`: the whole map, in one file.
- `Sources/main.swift`: window, menu bar and terminal switching.
- `python3 tools/strings.py`: checks that every text exists in the six languages.

## Related apps

- [Panorama](https://github.com/Brothapps/panorama): your disk as a world you can fly over
- [Cosmorama](https://github.com/Brothapps/cosmorama): frees what development tools leave behind
- [Diorama](https://github.com/Brothapps/diorama): a tidy Desktop in one click
- [Sonorama](https://github.com/Brothapps/sonorama): volume for each app

## Contributing

Issues and pull requests are welcome.

## License

[MIT](LICENSE)

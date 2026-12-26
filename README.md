# LUK Assistant

A voice assistant for Windows that runs on your own PC. Whisper hears you, Qwen thinks through Ollama, and Kokoro speaks. After the one-time model downloads, no recording or conversation leaves the computer.
The weather needs your city and research needs its topic, so those two are sent to the services named below.
Web searches, songs and websites you ask for open in your browser as usual.

## Install

You need Windows 11, Python 3.12, [Ollama](https://ollama.com) and an NVIDIA graphics card. It was made on a card with 8 GB.
In the folder of this repository:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu126
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app\setup.py
ollama pull qwen3.5:9b
```

Before `app\setup.py`, download `sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2` from the
[sherpa-onnx keyword models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models) and unpack it into `models\kws`.
`app\setup.py` downloads the voice, Whisper and the voice recognition model, and makes `LUK.lnk`. `app\setup.py --shortcut` makes only the shortcut.

## Start

Double-click `LUK.lnk`. The first start also makes LUK start with Windows from then on, silently. There is no console and no
taskbar button: LUK is the round icon in the system tray. Windows 11 puts new icons under the `^` arrow, and you can drag it out.

- **One click** on the icon opens the menu: listening on or off, microphone, memory, settings, restart, exit.
- **Two clicks** open the panel. The cross, Esc or Alt+F4 only hide it. LUK keeps running until you choose Exit.
- **"Hey LUK"** or **"LUK"** wakes it. You can continue in the same breath: "Hey LUK, open Steam."
- After a reply, LUK keeps listening for 20 seconds, so follow-ups need no wake word.
- **Two claps** get a short answer. After an hour of silence they start your greeting song and the full greeting.
- Speak over LUK, or press Esc, to stop a reply. "Never mind" or "that's all" sends it back to sleep.
- **"LUK, go offline"** or **"LUK, shut down"** ends LUK completely. "Shut down the computer" is something else, and asks first.

## What it can do

- "Open Steam." "Open YouTube." "Open my downloads folder."
- "Search for keyboards." "Find my holiday photos."
- "Play Back in Black." "Pause." "Next song."
- "Check this out." "What's wrong with my code?"
- "What's on my screen?" "Click on Subscribe." "Type hello."
- "Write me a snake game." "Run it." "Fix it."
- "Remind me in 20 minutes to check the oven."
- "Remember that I like my tea black." "What do you know about me?"
- "Add thermal paste to my list." "What did we talk about yesterday?"
- "Work mode." "When I say study mode, open Chrome and mute the sound."
- "Set the volume to 30 percent." "Tell me my GPU temperature." "Status report."
- "Good morning."
- "What's the weather tomorrow?" "I live in London."
- "Research thermal paste and brief me." "What did you find?" "Stop the research."
- "Workshop mode." "Turn off workshop mode."
- "Learn my voice." "Listen to everyone." "Only listen to me."
- "I want to learn Blender." (opens a search, tutorials and discussions)

Plain commands go straight to Python. Unusual wording, or several steps at once, goes to Qwen, which picks from the same tools.

**"Check this out"** reads the front window. It takes the error and the file name from there, reads the file from disk, and says what
is wrong. If the file is yours, it offers to fix it. After your yes, it saves the old version beside it as `name.123456.old.py`.

**"Good morning"** gives the time, the weather, your reminders and open tasks, and starts your greeting song if you chose one.
The weather comes from Open-Meteo. LUK asks for your city once.

**"Research this and brief me"** works in the background for about a minute, longer if you keep talking to LUK, which goes first.
It reads up to five sources and tells you the result, then offers to open its notes in `Documents\LUK Research`. Search engines
turn programs away, so the sources are DuckDuckGo's short answers, OpenAlex, Stack Exchange and articles linked on Hacker News.
That suits technology and science better than local news or shopping. Wikipedia answers only programs that name a contact address:
put one in `research_contact` if you want LUK to use it, and it is sent to Wikipedia with each request. Qwen can misread a source,
so check what matters.

**Workshop mode** looks at the terminal or editor in front every three seconds. When a Python program there fails with a new error,
LUK says so and offers to look into it. Pictures stay in memory and are not saved. It is off until you turn it on, and after a restart.

**"Learn my voice"** has you repeat five sentences. From then on LUK obeys only that voice. Typing, the buttons and claps still work
for anyone, and anyone may tell LUK to be quiet. What it keeps is a list of numbers in `data/voice.json`, not a recording. A recording
of you could fool it, so risky actions are still confirmed. The settings page can turn this off, teach it again or forget the voice.

## Memory

LUK keeps your name, how to address you, preferences, projects, tasks and standing instructions, and one line about each real
conversation. Facts it picks up by itself are kept only if you used those words. The memory page shows everything, and you can edit
or delete each entry. It is plain JSON in `data/` on this PC. Things that look like passwords or card numbers are never stored.

## Safety

- Qwen never writes a command. `run_approved_command` accepts only the names in `app/tools/system.py`:
  lock, check internet, cancel shutdown, restart, shut down, flush dns.
- LUK asks first, by voice and with Yes and No buttons, before a restart or shutdown, clearing the DNS cache, running a program,
  changing your code, risky buttons on the screen, and opening apps that change the system. A question lapses after 25 seconds.
- It does not type passwords, does not type into command windows, and has no tool that deletes files.
- Move the mouse during several screen steps and LUK stops.
- If Qwen says it did something without using a tool, LUK does not repeat the claim.

## Settings

The settings page covers what you change often. Everything else goes into `settings.json` next to this file, with only the values
you want to change. All names and defaults are in `app/configuration/settings.py`.

- **Start with Windows:** a switch on the settings page. It is one value named LUK under
  `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`, so Task Manager's startup page can turn it off too.
- `entrance_minutes`: silence before claps play the song again. 0 is every time. `clap_cooldown`: seconds between two reactions.
- `voice_pitch` below 1 is deeper, in English.
- `llm_model` is any Ollama model that can use tools and read images. LUK was developed with a variant of Qwen 3.5 9B, not with
  `qwen3.5:9b` itself, so expect small differences. On another card, set `num_gpu` to -1 and let Ollama decide.
- `num_gpu` is how many Qwen layers sit on the GPU. See `docs/environment.md` before raising it.

## Layout

| Folder | Job |
| --- | --- |
| `app/main.py`, `app/luk.pyw` | start, and the thread that owns tray and panel |
| `app/shell` | tray icon, single instance, start with Windows, Windows events |
| `app/interface` | the panel, built when it is first opened |
| `app/assistant` | loading order, conversation loop, character, spoken lines |
| `app/audio`, `app/wakeword` | microphone, speaker, echo cancellation, claps, wake word |
| `app/speech` | Whisper and the voice |
| `app/llm`, `app/memory`, `app/security` | Ollama client, memory, confirmation before risky actions |
| `app/tools` | tools, and the router for plain commands |

## Tests

| Command (with `.\.venv\Scripts\python.exe`) | Checks |
| --- | --- |
| `-m pytest tests` | routing, permissions, memory, claps, reminders, repairs, tray and panel |
| `tests\e2e_conversation.py` | a silent conversation through the real models. Close LUK first |
| `tests\e2e_actions.py` | a silent session of wake word, commands, confirmation and claps |
| `tests\check_this.py` | "check this out" on a real console and in VS Code |
| `tests\e2e_companion.py` | a silent session with a taught voice, a stranger and the weather |
| `tests\research_check.py "topic"` | real research, printed with its notes |
| `tests\workshop_check.py` | workshop mode on a real console, silent |
| `tests\voice_check.py` | voice recognition with synthetic speakers, silent |
| `tests\media_check.py` | YouTube and Spotify in the browser, with sound |
| `tests\screen_check.py` | clicking and typing on a test page |
| `tests\echo_check.py 0.5` | echo cancellation on your real speakers and microphone |

## Troubleshooting

`luk.log` says what LUK did and when. `luk-output.log` holds crashes.

- **No icon:** look under the `^` arrow. If LUK is not in Task Manager as pythonw, start `LUK.lnk` and read the end of `luk.log`.
- **"Not listening" or "No microphone":** the panel says why. LUK tries again by itself when Windows reports a new device.
- **LUK does not wake:** say "Hey LUK" and then a command without a long pause.
- **LUK does not recognise you:** say it again a little longer, or type "learn my voice" in the panel and teach it in a quiet moment. "Listen to everyone" turns it off.
- **`Windows fatal exception 0x8001010d` in `luk-output.log`:** harmless. Windows reports it when another program inspects the tray icon.
- **Claps do nothing:** clap twice within 0.8 seconds. They are ignored while LUK speaks or music plays, and right after another reaction.
- **LUK interrupts itself:** run `tests\echo_check.py`, then raise `interrupt_threshold` or lower the volume.
- **Replies suddenly take 10 seconds:** the GPU memory is full. Close games, say "free the graphics card", or lower `num_gpu`.
- **Spotify does not play:** sign in at open.spotify.com in your browser once.
- **"Ollama is not running":** start Ollama, then choose Restart LUK.

## Models and libraries

Nothing of others is included here. Setup downloads it from its makers, under their own licences: Whisper (MIT), Kokoro (Apache 2.0),
the sherpa-onnx wake word model, 3D-Speaker's CAM++ (Apache 2.0) and Qwen. Some Python packages, such as espeak-ng behind Kokoro and
Qt for the panel, are under the GPL or LGPL.

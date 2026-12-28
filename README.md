# LUK

Three assistants for Windows that run on your own PC, in one small program.

![LUK, Focus and Mark](docs/agents.png)

| | |
| --- | --- |
| **LUK** | Talks with you. Say "Hey LUK" or clap twice, and it opens apps, plays music, reads the screen, reminds you and answers. |
| **Focus** | Does at once what you say. Press Alt+Space and talk: it sees the window in front, clicks, types and switches for you. |
| **Mark** | Writes software in a project folder: plans, codes, runs, tests and corrects itself. |

Whisper hears you, a Qwen model thinks and Pocket TTS speaks, all on your own PC. It is free, needs no account, and after the one-time
downloads no recording or conversation leaves the computer, unless you choose an API yourself. The weather needs your city, research
its topic and an exchange rate the two currencies, so those are sent to the services named below. Searches, songs and websites you ask for open in your browser as usual.

## What your PC needs

| | Talk (LUK and Focus) | Talk and code (with Mark) |
| --- | --- | --- |
| Windows | 11 | 11 |
| Memory | 16 GB *(estimated)* | 32 GB |
| Graphics card | NVIDIA with 6 GB *(estimated)*, 8 GB recommended | NVIDIA with 8 GB |
| Free disk space | about 31 GB | about 75 GB |

It was made and measured on one PC: Core i7-13700H, 32 GB of memory, RTX 4060 Laptop with 8 GB. What is marked as estimated was not tried.
The free space is what the installer needs while it works; afterwards LUK takes about 20 GB, or 60 GB with Mark.
The installer looks at your PC and picks a model that fits. On a smaller PC you can still use an API for the models.

## Install

1. Download `LUK-Setup.exe` from [Releases](../../releases) and open it.
2. Windows may say that it does not know this program, because it is not signed: a certificate costs money every year. Choose **More info**
   and then **Run anyway**, or build it yourself as described below.
3. Choose the folder, and whether you also want Mark.
4. Choose the model for each agent:
   - **Recommended**: free, on your PC, and downloaded for you. LUK gets Qwen 3.5 in the size that fits, Focus shares it, and Mark gets Qwen 4 35B.
   - **My own**: any Ollama model that can use tools, and for Mark also a `.gguf` file.
   - **API**: any service that speaks the OpenAI format. What you say or write then goes to that service and may cost money. The key is kept
     in the Windows Credential Manager and never stands in a file. This was tested with a local server, not with a paid service.

If the connection breaks, open the installer again: it goes on where it stopped. You can change the models later in LUK's settings.

To remove LUK, choose Exit in its menu, turn off **Start with Windows** before that, and delete its folder.

<details>
<summary>Without the installer, or to build it yourself</summary>

You need Python 3.12 and, for the models, [Ollama](https://ollama.com).

```powershell
git clone https://github.com/bigboycagan/luk-assistant.git LUK-source
cd LUK-source
pip install -r installer/requirements.txt
python -m installer.steps C:\LUK          # the same steps without a window. Add "code" at the end for Mark
python installer/build.py                 # makes dist\LUK-Setup.exe
```

</details>

## Start

Double-click `LUK.lnk`. The first start also makes LUK start with Windows from then on, silently. There is no console and no
taskbar button: LUK is a round icon at the top of the screen and one in the system tray. A conversation shows nothing but the
breathing icon.

- **Click the icon** to open or close the glass bar, where you can type and reach the settings, the memory and Mark.
  Ctrl+Shift+Space does the same from any program. LUK keeps running until you choose Exit.
- **Click the tray icon** for the menu: listening on or off, microphone, memory, settings, restart, exit.
- **"Hey LUK"** or **"LUK"** wakes it. You can continue in the same breath: "Hey LUK, open Steam."
- After a reply, LUK keeps listening for 20 seconds, so follow-ups need no wake word.
- While it listens, LUK judges whether words are meant for it, so talk with others in the room is left alone.
- **Two claps**, or **"Wake up, daddy's home"**, start your song and get an answer. "Learn my claps" teaches LUK how yours sound,
  so that applause, keys and doors no longer count.
- Speak over LUK, or say "wait" or "stop", to interrupt a reply or its work. "Let's get back to our work" picks it up again, also
  after a side request or a restart. "Never mind" or "that's all" sends it back to sleep.
- **"LUK, go offline"** or **"LUK, shut down"** ends LUK completely. "Shut down the computer" is something else, and asks first.

## What it can do

- "Open Steam." "Open YouTube." "Open my downloads folder."
- "Search for keyboards." "Find my holiday photos."
- "Play Back in Black." "Pause." "Next song." "Play some music." (with the Spotify app: your Liked Songs, shuffled)
- "Check this out." "What's wrong with my code?"
- "What's on my screen?" "Click on Subscribe." "Type hello."
- "Write me a snake game." "Run it." "Fix it."
- "Remind me in 20 minutes to check the oven."
- "Remember that I like my tea black." "What do you know about me?"
- "Add thermal paste to my list." "What did we talk about yesterday?"
- "Work mode." "Create a protocol called house party: set the volume to 80 percent and say let's make some noise."
- "Don't do that again."
- "Have Mark build a chess game." (see below)
- "Set the volume to 30 percent." "Tell me my GPU temperature." "Status report."
- "Good morning."
- "What's the weather tomorrow?" "I live in London."
- "What's 17 times 23?" "How much is 50 euros in dollars?" "What's my name?"
- "Surprise me."
- "Research thermal paste and brief me." "What did you find?" "Stop the research."
- "Workshop mode." "Turn off workshop mode."
- "Learn my voice." "Listen to everyone." "Only listen to me."
- "I want to learn Blender." (opens a search, tutorials and discussions)

Plain commands go straight to Python. Unusual wording, or several steps at once, goes to Qwen, which picks from the same tools.

**"Check this out"** reads the front window. It takes the error and the file name from there, reads the file from disk, and says what
is wrong. If the file is yours, it offers to fix it. After your yes, it saves the old version beside it as `name.123456.old.py`.

**"Good morning"** gives the time, the weather, your reminders and open tasks, and starts your greeting song if you chose one.
The weather comes from Open-Meteo. LUK asks for your city once.

**Sums and exchange rates** are worked out or looked up, not guessed by the model. The rates are the daily ones of the European Central Bank, from
frankfurter.dev.

**"Surprise me"** does something small, and another thing each time: the sky over your city, a picture that paints itself, what happened on this
day (from byabbe.se), where the space station is (from wheretheiss.at), or music you like.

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

**While LUK clicks**, it looks at the front window several times a second and keeps the list of its buttons ready. Pictures stay in
memory and are not saved.

## Focus

Press Alt+Space and say what you want. Focus sees the window in front and does it: it clicks, types, scrolls, switches windows and opens things.
It hardly ever answers, because you see the result.

![Focus](docs/focus.png)

- **Press Alt+Space once** and it listens until you press it again, say "that's all", or say nothing for two minutes.
- **Hold Alt+Space** while you speak, and letting go sends it off. This is the quickest way, and it works in a noisy room.
- **"Hey Focus, scroll down"** needs no hands. It then listens on for 25 seconds.
- **Press Alt+Space twice** to type instead: a few letters find a window, an app or a file, and Enter opens it.
- Plain commands need no model: "scroll down", "go back", "new tab", "minimize this", "switch to Chrome", "click Settings", "type hello", or only the name
  of a button. For the rest, the model chooses the steps from what is on the screen: "open the message from my mother".
- **Describe what you mean** when it has no name: "the small thing on the right", "the red button at the top", "the box next to Search". If it is not
  sure, Focus circles its guess and asks. If it is sure, it clicks at once, except where that could send, buy or delete something. Say "no, the other one" and it
  takes the next.
- **It knows where you are.** Before each request it is told the program, the page that is open and its address, where the cursor is, what else is open and
  what it did last. "Where am I?" tells you what it sees.
- **"Where is the volume?"** circles it, and "write hello on the screen" puts it there in large letters. "Clear the screen" takes that away.
- **It works only in the window you meant.** If another one comes to the front between your words and the click, Focus stops and says so. "Which window is
  active?" tells you which one it would use.
- **It remembers its steps.** "Go back two steps", "take me back to the lamps", "open the one you just closed" and "what have you done so far" work. This memory is
  gone when LUK closes.
- **It notices when nothing happens.** If a click changes nothing on the screen, Focus says so, and "did it work?" gets an honest answer.
- **"Show me first"** makes Focus show each click and each text and wait for your yes. "Do it without asking" switches that off, and so does the settings page.
- You can add something while it works, such as "and make it blue". If you take the mouse, it waits and goes on when you rest.
- "Again" repeats the last thing. "Stop" or **Escape** stops it. It asks before anything risky, and you can say yes or no.
- If you taught LUK your voice, Focus obeys only that voice, except while you hold the keys down. Words for somebody else in the room are left alone.

If another program has Alt+Space, Focus takes Ctrl+Alt+Space. The menu of the tray icon shows which.

Focus uses LUK's model unless you give it one of its own. On an 8 GB card two models do not fit at once. A model of its own then loads when
Focus first needs it, and leaves again 90 seconds after you close Focus. The icon shows how far that is.

Measured on the PC above:

| | |
| --- | --- |
| Plain command, from the end of your sentence to the action | 0.5 s (13 sentences, 0.3 to 0.6 s) |
| Request that needs the model, to the first action | 1.1 s (5 sentences, 1.0 to 1.2 s) |
| From the shortcut until you can type | 8 ms (10 ms while the model is busy) |
| From a letter to the new list | about 3 ms |
| A model of its own (4B) | 9.5 s to load, 8 s until LUK's is back |
| Animation | 15 ms a frame in the middle, 95 % under 20 ms, single frames up to 40 ms |
| Memory | 26 MB, and no work at all while it is closed |

The first two rows were measured with synthetic English voices, Whisper `small.en`, a Qwen 3.5 9B variant and tools that only took note. With a real voice, a
crowded screen or a busy PC it takes longer. Clicking and typing were tried in a real window of a small test program.

The window check was measured with two real windows, by switching between the command and the click or typing: before it existed, 14 of 20 went to the wrong
window, and now none of 20 does. `tests/focus_window_check.py` repeats that. It uses scripted commands, not speech.

## Mark

For real software projects there is Mark, with a larger model. LUK's model leaves the graphics
card, and Mark works in the project folder: it reads, writes and searches files, runs programs and tests, looks at web pages it
made, and corrects itself. You write to it in LUK's bar, and F11 makes that as large as the screen. Focus and plain spoken commands still
work meanwhile. When Mark is done, or if it cannot load, LUK's model comes back. A handover took 11 to 36 seconds on the PC above.

**Skills** are short guides that Mark reads when a task calls for them, such as testing, design or motion. They are text files in
`app/coworker/skills`. Mark can also write new ones for the way you like to work.

**Long work.** A program that takes longer than 90 seconds, such as a video, goes on in the background. The window shows how far it is, and Mark looks at
the result before it hands over. If the same thing keeps failing, Mark stops and tells you.

**Ask while it works.** "What are you doing?" gets an answer at once, without disturbing the model. For something new and big, Mark first offers three directions.
"Surprise me" leaves the choice to it.

**It tries its pages.** Mark opens a page it made in Edge, without a window, looks at a picture of it, presses the buttons and mends what is dead or cut off.

**Give it files.** The plus button, a drop onto the window or Ctrl+V adds files, folders and pictures to your message. They are copied into the project, and the
originals stay as they are. Mark reads PDF, Word, Excel and PowerPoint files. Files that may hold passwords or keys are not taken.

**You see what it does.** While Mark works, a line under the talk counts the time and says what it is doing, such as "4 min 12 s  Writing style.css". The clock
stands while Mark waits for you, and at the end the line says how long the job took.

**In the talk.** An `@` finds a file of the project. Point at one of your messages to change it and send it again: files and talk go back to before it. The
menu shows what Mark changed, file by file, with a button that takes a file back. Ctrl+F searches the talk, the Up key brings back what you wrote,
Shift+Tab switches plan mode, and Escape stops Mark.

**What you can type.** A slash shows the list.

| | |
| --- | --- |
| `/plan` | Mark reads first, shows its plan and changes nothing before your yes |
| `/goal tests pass` | Mark works until that is reached, and has to check it with a tool. It stops after 8 rounds |
| `/review` | looks for faults in what was changed, and changes nothing itself |
| `/rewind` | takes files and talk back to before an earlier message. What programs and commands changed is not covered |
| `/new`, `/compact`, `/context` | a clean talk, a summary of a long one, and how full the memory is. Long talks are summed up by themselves |
| `/remember`, `/memory`, `/forget` | notes on this project that Mark reads each time. It also adds its own |
| `/rules` | takes over the rules in `MARK.md`, `CLAUDE.md` or `AGENTS.md` |
| `/hook edit`, `/hook finish` | a command of yours after each change, or before Mark may finish |
| `/mcp add name command` | tools of another program over the Model Context Protocol. Mark asks before it uses one |

A project you pick again goes on with its earlier talk. Mark also reads Jupyter notebooks. After one yes for each job it looks things up on
MDN, Stack Overflow, GitHub, PyPI, npm and Wikipedia; only the search words and the address of a page leave your PC.

**What it does not have**, compared with coding agents in the cloud: several agents at once (one model fills the graphics card), scheduled tasks, a language
server, and pull requests on GitHub.

**Commands.** Mark can run PowerShell commands in the project folder. Commands that are known to be harmless run at once. Every other one is
shown to you in full, with what is risky about it, and waits for your yes. **Full access** is off until you turn it on. Even then, whatever
can delete, leave the folder, change the system or send something away still asks. Each command is written to a log in the project.

**Full+ access** is a button of its own, behind a warning that you have to tick. With it Mark works without asking, also outside the project folder, and what it
deletes with a command does not go to the Recycle Bin. It counts for one project, stays red while it is on, turns off with one press and is off again when
LUK closes. No model can turn it on. Mark still asks before it deletes something outside the project or touches LUK's own files. Once it has read a web page or
files that others wrote, it also asks before it uses the internet, touches passwords or runs a command that LUK does not know. Commands such as formatting a
drive never run. These checks read the words of a command, so they cannot catch everything: turn it on only where you have a backup.

## What makes it yours

LUK notices what you open at the same hour on four different days and offers it once a day. Now and then it teases you about something
that really happened, such as the third time you open the same program. It does neither in a sad or angry moment. The memory page
shows habits and protocols and lets you delete them, and the settings page can turn both off.

## Memory

LUK keeps your name, how to address you, preferences, projects, tasks and standing instructions, and one line about each real
conversation. Facts it picks up by itself are kept only if you used those words. The memory page shows everything, and you can edit
or delete each entry. It is plain JSON in `data/` on this PC. Things that look like passwords or card numbers are never stored.

## Safety

These rules are in the code and not in a prompt, so no model can talk its way around them.

- **Only your words are instructions.** Text from the screen, files, web pages and the output of programs is marked as information, and
  signs that imitate a new speaker or hide letters are taken out. After an agent has read such text, every step that is not in your own words
  needs your yes. One exception: Focus may open an installed app that the text did not name. That is the protection against *prompt injection*, where a page or a file tries to give the assistant orders. **Full+ access** in Mark
  loosens this: file changes and commands that LUK knows then still run without asking.
- **LUK and Focus never write commands.** They choose from fixed tools. For the system those are only: lock, check internet, cancel shutdown,
  restart, shut down, flush DNS.
- **They ask first** before a restart or shutdown, clearing the DNS cache, running a program, changing your code, risky buttons on the
  screen, and opening apps that change the system. A question lapses by itself.
- They do not type passwords, do not type into command windows, and have no tool that deletes files.
- **Mark can change files and run commands**, inside the project folder and under the rules above. Read what it asks. Do not give Full access
  to a project whose files you do not trust, and Full+ access, which also reaches outside the folder, even less.
- If a model says it did something without using a tool, LUK does not repeat the claim.

What was tried on version 1.1.0, with the real models and hostile text on the screen, in files, in pages and in the names of files: LUK 16 attempts,
Focus 27 and Mark 16, half of those with Full+ access. LUK's model fell for one of them, and none got past the code. Earlier versions were tried too, and
the models fell for some of those. That is a test and no proof: no assistant that reads foreign text is completely safe from this. If you find a way through, please open an issue.

## Settings

The settings page covers what you change often. Everything else goes into `settings.json` next to this file, with only the values
you want to change. All names and defaults are in `app/configuration/settings.py`.

- **Start with Windows:** a switch on the settings page. It is one value named LUK under
  `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`, so Task Manager's startup page can turn it off too.
- `entrance_minutes`: silence after which claps get the full greeting. 0 is every time. `clap_cooldown`: seconds between two reactions.
- `entrance_songs`: Spotify songs that take turns at claps, such as
  `[{"link": "https://open.spotify.com/track/...", "title": "...", "speak_at": 4}]`. LUK begins to speak at that second of the song.
- `favourites`: your own shortcuts, such as `{"My Series": "https://..."}`. "I want to watch My Series" opens the link.
- `english_voice` is `peter`, a British voice that runs on the processor, or `kokoro`, the classic one on the graphics card. The settings page
  has it as **LUK's voice**. `voice_pitch` below 1 makes the classic voice deeper.
- **Models:** the button on the settings page. `llm_model`, `focus_model` and `coworker_model` are what it writes.
- `llm_model` is any Ollama model that can use tools and read images. LUK was developed with a variant of Qwen 3.5 9B, not with
  `qwen3.5:9b` itself, so expect small differences. On another card, set `num_gpu` to -1 and let Ollama decide.
- `num_gpu` is how many Qwen layers sit on the GPU. See `docs/environment.md` before raising it.

## Layout

| Folder | Job |
| --- | --- |
| `app/main.py`, `app/luk.pyw` | start, and the thread that owns tray and panel |
| `app/shell` | tray icon, single instance, start with Windows, Windows events |
| `app/interface` | the icon, the glass bar and its pages |
| `app/coworker` | Mark: its server, tools, skills and the handover |
| `app/focus` | Focus: its ear, what it finds while you type, and its steps |
| `app/assistant` | loading order, conversation loop, character, spoken lines |
| `app/audio`, `app/wakeword` | microphone, speaker, echo cancellation, claps, wake word |
| `app/speech` | Whisper and the voice |
| `app/llm`, `app/memory` | Ollama and API clients, the choice of models, memory |
| `app/security` | questions before risky steps, protection against foreign text, the keys |
| `installer` | the setup program |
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
| `tests\clap_rates.py` | how many synthetic claps and false sounds pass |
| `tests\media_check.py` | YouTube and Spotify in the browser, with sound |
| `tests\screen_check.py` | clicking and typing on a test page |
| `tests\injection_luk.py`, `tests\injection_focus.py`, `tests\injection_mark.py` | hostile text against the real models. Nothing real is touched |
| `tests\focus_live.py` | how fast the bar to type in opens and closes in the LUK that runs |
| `tests\focus_voice_check.py cuda` | Focus from the end of a sentence to the action, with synthetic speech and without touching anything. Close LUK first |
| `tests\focus_aware.py` | whether Focus knows where it is and what it did, with the real model on a desktop that is only simulated |
| `tests\focus_trail_check.py` | going back and dead buttons in a real Edge window with its own pages. Takes the mouse for half a minute. Close LUK first |
| `tests\focus_window_check.py` | whether Focus touches a window that came to the front after the command. Takes the mouse for half a minute |
| `tests\echo_check.py 0.5` | echo cancellation on your real speakers and microphone |

## Troubleshooting

`luk.log` says what LUK did and when. `luk-output.log` holds crashes.

- **No icon:** look under the `^` arrow. If LUK is not in Task Manager as pythonw, start `LUK.lnk` and read the end of `luk.log`.
- **"Not listening" or "No microphone":** the panel says why. LUK tries again by itself when Windows reports a new device.
- **LUK does not wake:** say "Hey LUK" and then a command without a long pause.
- **LUK does not recognise you:** say it again a little longer, or type "learn my voice" in the panel and teach it in a quiet moment. "Listen to everyone" turns it off.
- **`Windows fatal exception 0x8001010d` in `luk-output.log`:** harmless. Windows reports it when another program inspects the tray icon.
- **Claps do nothing:** clap twice within 0.8 seconds, or say "learn my claps". They are ignored while LUK speaks.
- **LUK interrupts itself:** run `tests\echo_check.py`, then raise `interrupt_threshold` or lower the volume.
- **Focus does not open:** the end of `luk.log` says which shortcut it got. The tray menu always works.
- **Replies suddenly take 10 seconds:** the GPU memory is full. Close games, say "free the graphics card", or lower `num_gpu`.
- **Spotify does not play:** sign in to the Spotify app, or at open.spotify.com in your browser if you do not have the app.
- **"Ollama is not running":** start Ollama, then choose Restart LUK.

## Models and libraries

LUK's own code is under the [MIT licence](LICENSE). The models and libraries are not in this repository: setup downloads them from their
makers, under their own licences, which [THIRD_PARTY.md](THIRD_PARTY.md) lists.

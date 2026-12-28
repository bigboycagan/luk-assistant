"""Plain commands go straight to a tool. Only unusual wording needs Qwen."""
import re

from app.tools import rates, sums, web
from app.tools.files import AUDIO
from app.tools.screen import KEYS
from app.tools.media import unnamed
from app.tools.toolbox import Toolbox

_POLITE = re.compile(
    r"^(?:(?:please|now|and|then|okay|ok|so|well)[,\s]+|(?:can|could|would|will) you (?:please )?|i(?: would|'d) like you to |i want you to )+", re.I)
_ACTION = re.compile(
    r"\b(open|launch|start|run|close|find|locate|search|look up|google|play|stop|pause|volume|mute|unmute|louder|quieter|turn|set|"
    r"show|temperature|gpu|cpu|processor|graphics|memory|ram|battery|disk|drive|process|processes|programs?|time|date|day|lock|restart|"
    r"reboot|shut ?down|internet|dns|folder|file|website|browser|music|song|delete|remove|install|click|scroll|screen|window|"
    r"script|research|weather|rain|workshop|voice|youtube|spotify|skip|write|tab|remind|reminders?|timer|alarm|remember|forget|mode|briefing|press the|type in|check|wrong|task)\b", re.I)
_COMPUTER = r"(?:the |my |this )?(?:computer|pc|laptop|system)"

# Whole sentences with one meaning: (pattern, tool, arguments)
_FIXED = [(re.compile(p), tool, args) for p, tool, args in (
    (r"(?:tell me |do you know )?(?:what(?:'s| is)? )?(?:the )?(?:current )?(?:time|date|day)(?: is it| it is)?(?: now| today| right now)?", "get_time", {}),
    (r"unmute(?: .*)?|turn the sound (?:back )?on", "change_volume", {"level": "unmute"}),
    (r"mute(?: (?:it|the (?:sound|computer|volume)|everything))?", "change_volume", {"level": "mute"}),
    (r"turn (?:the volume|the sound|it) up|turn up the (?:volume|sound)|volume up|(?:make it )?louder", "change_volume", {"level": "up"}),
    (r"turn (?:the volume|the sound|it) down|turn down the (?:volume|sound)|volume down|(?:make it )?quieter", "change_volume", {"level": "down"}),
    (r"(?:stop|pause|turn off|kill) (?:the |this |my )?(?:music|song)", "stop_music", {}),
    (r"(?:pause|stop) (?:it|the video|youtube|spotify|that)|pause", "control_media", {"action": "pause"}),
    (r"(?:resume|continue|unpause)(?: (?:it|the (?:music|song|video)|youtube|spotify|playing))?", "control_media", {"action": "play"}),
    (r"(?:next|skip)(?: (?:this|the))?(?: (?:song|track|one|video))?|play the next (?:one|song|track)", "control_media", {"action": "next"}),
    (r"(?:previous|last)(?: (?:song|track|one))|go back a (?:song|track)", "control_media", {"action": "previous"}),
    (r"scroll (?:down|up)(?: a (?:bit|little))?", "scroll", None),
    (r"(?:run|start|launch|test) (?:it|the program|that program|the script|the code)(?: again)?", "run_program", {}),
    (r"fix (?:it|the program|that|the error|the bug|the code)", "fix_program", {}),
    (r"(?:what(?:'s| is)|read|describe|look at)(?: what(?:'s| is))? (?:on )?(?:my|the|this) (?:screen|window|page)", "look_at_screen",
     {"question": "What is on the screen? Name the app and the main content."}),
    (r"lock (?:(?:the |my )?screen|" + _COMPUTER + ")", "run_approved_command", {"command": "lock"}),
    (r"(?:restart|reboot) " + _COMPUTER, "run_approved_command", {"command": "restart"}),
    (r"(?:shut ?down|turn off|power off) " + _COMPUTER, "run_approved_command", {"command": "shut down"}),
    (r"(?:cancel|abort|stop) (?:the )?(?:shut ?down|restart)", "run_approved_command", {"command": "cancel shutdown"}),
    (r"shut ?down|(?:shut|turn|switch|power) (?:yourself |luke? )(?:down|off)|go offline|power down|quit|exit|goodbye for (?:now|today)|close yourself", "go_offline", {}),
    (r"(?:open|start|launch|switch to|go to|bring up|show(?: me)?) focus|focus(?: mode)?", "open_focus", {}),
    (r"(?:come on |just )?(?:surprise|amaze|impress) me(?: again| with something(?: (?:new|cool|nice))?)?|(?:show me|do) something (?:cool|nice|fun|amazing|surprising)|i(?:'m| am) (?:so )?bored", "surprise_me", {}),
    (r"(?:restart|reboot) (?:yourself|luke?)", "restart_luk", {}),
    (r"good morning(?: to you)?(?: again)?|(?:start |run |begin )?(?:the |my )?morning (?:protocol|routine|briefing)", "good_morning", {}),
    (r"(?:(?:start|activate|enter|enable|switch to|turn on|go into) )?(?:the )?workshop(?: mode)?(?: on)?|watch my (?:code|programs?|back)", "workshop", {"state": "on"}),
    (r"(?:stop|leave|exit|disable|turn off|end) (?:the )?workshop(?: mode)?|workshop(?: mode)? off", "workshop", {"state": "off"}),
    (r"(?:learn|remember|recogni[sz]e|memori[sz]e|calibrate) my claps?(?: again)?|(?:train|teach)(?: yourself)?(?: on)? my claps?", "learn_my_claps", {}),
    (r"(?:learn|remember|recogni[sz]e|memori[sz]e) my voice(?: again)?|(?:train|teach)(?: yourself)?(?: on)? my voice", "learn_my_voice", {}),
    (r"(?:only )?(?:listen|answer|respond) (?:only )?to (?:only )?me(?: only| alone)?|only obey me|obey (?:only me|me only|me alone)", "listen_to", {"who": "me"}),
    (r"(?:listen|answer|respond) to (?:everyone|everybody|anyone|anybody)|obey (?:everyone|anyone)", "listen_to", {"who": "everyone"}),
    (r"(?:stop|cancel|drop|forget|never mind) (?:the |your |that )?research(?:ing)?", "cancel_research", {}),
    (r"what did you (?:find|find out|learn)|(?:repeat|tell me) (?:the |that )?(?:brief|research|results?)(?: again)?|how is the research going|is the research (?:done|ready)", "tell_research", {}),
    (r"(?:open|show me|show) (?:the |your |my )?(?:research|notes)(?: notes)?", "open_research", {}),
    (r"(?:check|look at|take a look at|have a look at|see) (?:this|that|it|my (?:code|error|script|program)|the (?:code|error|script|problem)|this (?:code|error|script|problem|out))(?: out)?"
     r"|check (?:this|that|it) out|what(?:'s| is| did i do| am i doing)? wrong(?: here| with (?:this|it|that|my (?:code|script|program)|this (?:code|script|error)))?"
     r"|what(?:'s| is) (?:this|the|that) error|why (?:is|does|doesn't|isn't) (?:it|this|my (?:code|script|program)|this (?:code|script)) (?:not )?(?:work(?:ing)?|fail(?:ing)?|run(?:ning)?)|help me (?:with|fix) (?:this|my) (?:error|code|script)", "check_this", {}),
    (r"what did we (?:talk about|discuss|do|work on)(?: today)|what have we (?:talked about|done) today", "recall_talks", {"when": "today"}),
    (r"what did we (?:talk about|discuss|do|work on) yesterday", "recall_talks", {"when": "yesterday"}),
    (r"what did we (?:talk about|discuss|do|work on)(?: last(?: time| session)?| before)?|what were we (?:talking about|doing|working on)(?: last time)?", "recall_talks", {"when": "last"}),
    (r"what(?:'s| is) (?:on my (?:list|to-?do list)|left to do|still open)|(?:what are |list |tell me )?my (?:tasks|to-?dos)|what do i (?:have|need) to do", "list_tasks", {}),
    (r"check (?:the |my )?internet(?: connection)?|is the internet (?:working|up)", "run_approved_command", {"command": "check internet"}),
    (r"flush (?:the |my )?dns(?: cache)?", "run_approved_command", {"command": "flush dns"}),
)]


_CANNOT = re.compile(
    r"(delete|remove|erase|uninstall|install|format|rename|move|kill|download|update|email)\b", re.I)
_CLAIM = re.compile(
    r"^(?:(?:certainly|of course|very well|right away|sure|yes|done|at once)[,.\s]*(?:sir)?[,.\s]*)?"
    r"(?:i(?:'m| am|'ve| have|'ll| will) )?(?:now )?"
    r"(?:open|start|launch|delet|clos|play|search|remov|install|sett|turn|restart|shutt|find|lock|mut|download|updat|mov|renam|kill|creat|stopp|send|click|press|typ|scroll|writ|paus)"
    r"(?:ing|ed)\b|^(?:certainly[,. ]+|very well[,. ]+|of course[,. ]+)?(?:sir[,. ]+)?i(?:'ll| will| shall)(?: now)? "
    r"(?:open|start|play|remind|remember|set|close|search|write|turn|click|note|wake|notify|put)\b", re.I)


def beyond_reach(text: str) -> str | None:
    """A plain answer for commands that no tool covers, so the model cannot pretend."""
    said = _POLITE.sub("", re.sub(r"\s+", " ", text).strip())
    if m := _CANNOT.match(said):
        if re.search(r"\b(?:reminder|timer|memory)", said, re.I):
            return None
        return f"I have no way to {m.group(1).lower()} anything on this computer, sir. Nothing has been changed."
    return None


def claims_action(text: str) -> bool:
    """True if a reply says that something was done. Only a tool may say that."""
    return bool(_CLAIM.match(text.strip()))


def looks_like_action(text: str) -> bool:
    return bool(_ACTION.search(text) or re.search(r"\bin (?:\w+ ){1,3}(?:minutes?|hours?|seconds?)\b", text, re.I))


def route(text: str, box: Toolbox) -> tuple[str, dict] | None:
    """Return (tool, arguments) for a command that needs no thought, else None."""
    said = re.sub(r"\s+", " ", text).strip().rstrip(".!?")
    said = _POLITE.sub("", said)
    said = re.sub(r",? (?:please|for me|sir|luke?)$", "", said, flags=re.I)
    low = said.lower()

    if name := box.favourites.spoken(said):
        return "open_favourite", {"name": name}
    if found := _known(said):
        return found
    if re.search(r"(?:, (?:and )?(?:then )?|\b(?:and )?then |\band )(?:tell|show|open|play|turn|mute|pause|close|set|give|check|what)\b", low) and re.match(r"(?:remind|set|start|wake|play|add|note)\b", low):
        return None  # a reminder or a song, and one more thing: for Qwen
    if found := _life(said, box) or _outside(said):
        return found
    if re.search(r"\b(and|then)\b.*\b(open|play|search|find|set|start|launch)\b", low):
        return None  # two commands in one are for Qwen
    for pattern, tool, arguments in _FIXED:
        if pattern.fullmatch(low):
            return tool, dict(arguments) if arguments is not None else {"direction": "up" if "up" in low else "down"}
    return _wish(said) or _hands(said) or _program(said) or _reading(low) or _volume(low) or _play(said, box) or _search(said, box) or _find(said) or _open(said, box)


def _known(said: str):
    """What can be worked out or looked up, so that nobody has to guess."""
    if sums.result(said) is not None:
        return "work_out", {"sum": said}
    if re.fullmatch(r"(?:do you (?:know|remember) )?(?:what(?:'s| is) )?my name(?: is)?|who am i", said.lower().strip(" .?!")):
        return "tell_name", {}
    if m := re.fullmatch(r"(?:(?:in (?:chrome|edge|the browser),? )?open (?:up )?a new tab,? and (?:then )?(?:go to|open) (.+))", said, re.I):
        if address := web.site(m[1]):
            return "open_website", {"url": m[1]}
    if money := rates.asked(said):
        return "exchange_rate", money
    if re.fullmatch(r"(?:look at (?:my |the )?screen|(?:can you |do you )?(?:see|read|describe) (?:my |the )?screen|what(?:'s| is| do you see) on (?:my |the )?screen|what am i looking at)(?:[, ]+(?:and )?(?:briefly )?(?:tell me|briefly).*)?", said.lower().strip(" .?!")):
        return "look_at_screen", {"question": said}
    return None


def _life(said: str, box: Toolbox):
    """Reminders, memory and modes."""
    low = said.lower()
    if re.fullmatch(r"(?:please )?(?:don't|do not|never) (?:ever )?do (?:that|this|it)(?: ever)? ?(?:again)?|(?:that was wrong|that's wrong|wrong),? (?:don't|never) do (?:that|it) again", low):
        return "never_again", {}
    if m := re.fullmatch(r"(?:create|make|add|set up|save|new) (?:a |an )?(?:new )?protocol(?: called| named)? (.+?)(?: that| to|:|,| which) (.+)|when i say [\"\u201c']?(.+?)[\"\u201d']?,? (?:you should |then |please |i want you to )?((?:open|close|play|set|turn|mute|lock|start|launch|pause|stop|say|shuffle)\b.+)", said, re.I):
        name = (m[1] or m[3]).lower()
        return "save_mode", {"name": re.sub(r" (?:mode|protocol)$", "", name), "steps": m[2] or m[4]}
    if m := re.fullmatch(r"(?:delete|remove|forget) (?:the |my )?(.+?) (?:protocol|mode)", low):
        return "forget_mode", {"name": m[1]}
    if low in box.modes.names and len(low) > 4:
        return "start_mode", {"name": low}
    if re.match(r"remind me\b", low) or re.match(r"(?:set|start) (?:a |an |another )?(?:.{1,20} )?(?:timer|alarm)\b", low) or re.match(r"wake me\b", low):
        return "set_reminder", {"request": said}
    if re.fullmatch(r"(?:what(?:'s| are| is)|tell me|list|show me)(?: me)? (?:my |the )?(?:reminders?|timers?)(?: do i have)?|do i have any (?:reminders|timers)", low):
        return "list_reminders", {}
    if m := re.fullmatch(r"(?:cancel|stop|remove|delete|clear) (?:my |the |that )?((?:all |every )?.*(?:reminders?|timers?|alarms?).*)", low):
        return "cancel_reminder", {"which": m.group(1)}
    if m := re.fullmatch(r"(?:remember|don't forget|keep in mind)(?: that)? (.+)", said, re.I):
        return "remember", {"fact": m.group(1)}
    if m := re.fullmatch(r"(?:add|put|note)(?: down)? (.+?) (?:to|on) (?:my |the )?(?:list|to-?do list|tasks|to-?dos)|(?:add a task|new task|note that i (?:have|need) to)[,:]? (?:to )?(.+)", said, re.I):
        return "add_task", {"task": m.group(1) or m.group(2)}
    if m := re.fullmatch(r"(?:i(?:'ve| have)? (?:finished|done|completed)|i'm done with|mark|tick off) (.+?)(?: (?:as done|off))?", said, re.I):
        return ("finish_task", {"task": m.group(1)}) if box.memory.tasks else None
    if re.match(r"my name is [\w ]+$|(?:please )?(?:call|address) me (?:as )?[\w ]{2,20}$", low):
        return "remember", {"fact": said}
    if re.fullmatch(r"what do you (?:know|remember)(?: about me)?|what did i (?:ask|tell) you to remember", low):
        return "recall", {}
    if m := re.fullmatch(r"forget (?:that |about )?(.+)", said, re.I):
        return ("forget", {"fact": m.group(1)}) if m.group(1).lower() not in ("it", "that", "about it") else None
    if re.fullmatch(r"(?:give me |what(?:'s| is) )?(?:a |the |my )?(?:briefing|status(?: report| update)?|report)|brief me", low):
        return "briefing", {}
    if m := re.fullmatch(r"when i say (.+?) mode,?(?: you should| please)? (.+)|(?:create|make|add|set up|save) (?:a |an )?(?:new )?(?:mode called )?(.+?)(?: mode)?(?: that| to|:|,| which) (.+)",
                         said, re.I):
        if m.group(1) or re.search(r"\bmode\b", low):
            return "save_mode", {"name": m.group(1) or m.group(3), "steps": m.group(2) or m.group(4)}
    if re.fullmatch(r"(?:what|which|list|tell me)(?: are)?(?: the| your| my)? (?:modes|protocols)(?: do you (?:have|know)| are there)?", low):
        return "list_modes", {}
    if (m := re.fullmatch(r"(?:(?:start|activate|enter|enable|switch to|turn on|go into|run|initiate|execute|begin) )?(?:the )?([\w ]+?) (?:mode|protocol)(?: on)?", low)) and m.group(1) in box.modes.names:
        return "start_mode", {"name": m.group(1)}
    if re.fullmatch(r"free (?:up )?(?:the |my )?(?:graphics card|gpu|graphics memory|vram)(?: memory)?", low):
        return "free_gpu", {}
    return None


def _outside(said: str):
    """Weather and research."""
    low = said.lower()
    if m := re.fullmatch(r"(?:what(?:'s| is| will)|how(?:'s| is| will)|tell me|check)(?: the)? weather(?: be)?(?: like)?(?: (?:forecast|report))?((?: today| tomorrow| now| right now)?)(?: (?:in|for) ([\w .'-]+?))?((?: today| tomorrow| now)?)"
                         r"|(?:the )?weather(?: forecast| report)?((?: today| tomorrow)?)", said, re.I):
        return "get_weather", {"city": m[2] or "home", "day": "tomorrow" if "tomorrow" in low else "today"}
    if m := re.fullmatch(r"(?:is it (?:going to|gonna)|will it) (?:rain|snow|be (?:cold|hot|warm))(?: today| tomorrow)?(?: in ([\w .'-]+))?|do i need an umbrella(?: today| tomorrow)?", said, re.I):
        return "get_weather", {"city": m[1] or "home", "day": "tomorrow" if "tomorrow" in low else "today"}
    if m := re.fullmatch(r"(?:i live in|my city is|i(?:'m| am) (?:living )?in the city of) ([\w .'-]{2,30})", said, re.I):
        return "live_in", {"city": m[1]}
    ending = r"(?:,? (?:and|then|and then) (?:brief|tell|report(?: back)?(?: to)?|update|summari[sz]e|give|let|get back to)\b.*)"
    if m := re.fullmatch(rf"(?:do (?:some |a )?research (?:on|about|into)|research|look into|read up on|find out (?:about|everything about|more about)|investigate) (.+?){ending}?"
                         rf"|(?:brief me|give me a brief(?:ing)?) (?:on|about) (.+)", said, re.I):
        topic = m[1] or m[2]
        if topic.lower() not in ("it", "this", "that", "this topic", "that topic"):
            return "research_and_brief", {"topic": topic}
    return None


def _wish(said: str):
    """'I want to make a chair' opens pages about it."""
    m = re.fullmatch(r"(?:i(?:'d| would) (?:like|love) to|i(?:'m| am) (?:going|planning|trying) to|i want to|i wanna|i plan to|help me(?: to)?|(?:show|teach) me how to|"
                     r"let's) ((?:make|build|create|learn|design|develop|cook|bake|draw|paint|grow|repair|fix|write|code|program|study|start|set up) .+)", said, re.I)
    if m and not re.fullmatch(r"(?:start|fix|write) (?:it|this|that|over|again)", m.group(1), re.I):
        return "research_topic", {"topic": m.group(1)}
    if m := re.fullmatch(r"(?:find (?:me )?(?:pages|tutorials|information|something) (?:about|on|for)) (.+)", said, re.I):
        return "research_topic", {"topic": m.group(1)}
    return None


def _hands(said: str):
    if m := re.fullmatch(r"(?:click|press|tap|select)(?: on)? (.+)", said, re.I):
        key = re.sub(r"^(?:the )?|(?: key)$", "", m.group(1).lower())
        return ("press_key", {"key": key}) if key in KEYS else ("click", {"target": m.group(1)})
    if m := re.fullmatch(r"(?:type|write down|enter) (.+)", said, re.I):
        return "type_text", {"text": m.group(1)}
    if m := re.fullmatch(r"(?:close|quit|exit) (.+)", said, re.I):
        return ("press_key", {"key": "close tab"}) if re.fullmatch(r"(?:this|the) tab", m.group(1), re.I) else ("close_window", {"name": re.sub(r"^the ", "", m.group(1))})
    return None


_BIG = r"(?:the |your |our |my )?(?:co-?worker|big model|large model|bigger model|big brain|mark|35 ?b(?: model)?)"


def _program(said: str):
    if m := re.fullmatch(rf"(?:have|let|ask|get|tell) {_BIG} (?:to )?(.+)|(?:use|with|start) {_BIG}(?: to| and|,|:) (.+)|(.+?),? (?:with|using) {_BIG}", said, re.I):
        return "coworker", {"task": next(g for g in m.groups() if g)}
    if re.fullmatch(rf"(?:bring back|continue with|go on with|wake|call|open|launch|switch to|go to) {_BIG}|continue (?:the|our|my) (?:last )?(?:software )?project with {_BIG}", said, re.I):
        return "coworker_resume", {}
    if re.fullmatch(rf"(?:stop|end|dismiss|close|finish with|send away) {_BIG}|send {_BIG} away|(?:switch|go|change) back to (?:the )?(?:small|9 ?b) ?(?:model)?", said, re.I):
        return "coworker_end", {}
    if re.fullmatch(rf"(?:open|show me|start|run) (?:what (?:you|{_BIG}|it) (?:made|built|did)|(?:the |our |my )?(?:finished |last |new )(?:project|app|website)|{_BIG}(?:'s)? (?:project|result|work))", said, re.I):
        return "coworker_open", {}
    kinds = r"(?:program|script|game|web ?site|web ?page|app|calculator|tool|bot|code|clock|timer)"
    if m := re.fullmatch(rf"(?:write|make|create|build|code|program)(?: me| us)? ((?:(?:a|an|some|the) )?(?:[\w-]+ ){{0,4}}{kinds}\b.*)", said, re.I):
        return "write_program", {"task": m.group(1)}
    if m := re.fullmatch(r"(?:change|modify|improve|update) (?:the|that|this) (?:program|game|script|page|code|app)(?: so that| to| and)? (.+)", said, re.I):
        return "change_program", {"change": m.group(1)}
    return None


def _reading(low: str):
    if re.search(r"\b(gpu|graphics card)\b", low) and re.search(r"\b(temp|temperature|hot|load|usage|stats|status|memory)\b", low):
        return "get_gpu_stats", {}
    asks = re.match(r"(what|how|tell|show|give|check)\b", low) and re.search(r"\b(my|much|left|current|status|stats|load|usage|level)\b", low)
    if asks and not re.search(r"\b(difference|explain|mean|should|need|does)\b", low) and re.search(r"\b((cpu|processor) (load|usage)|ram|memory usage|battery|system (stats|status)|disk space|free space)\b", low):
        return "get_system_stats", {}
    if re.search(r"\b(running processes|what(?:'s| is) running|using (?:the most|all my) (?:memory|ram))\b", low):
        return "get_running_processes", {}
    return None


def _volume(low: str):
    m = re.fullmatch(r"(?:(?:turn|set|put|change) )?(?:the )?volume (?:up |down )?(?:to |at )?(\d{1,3})(?: ?%| percent)?", low)
    m = m or re.fullmatch(r"(?:turn|set) it (?:up |down )?to (\d{1,3})(?: ?%| percent)?", low)
    return ("change_volume", {"level": m.group(1)}) if m else None


def _play(said: str, box: Toolbox):
    if re.search(r",? but (?:not|a bit|keep|very|quiet|soft)|\band (?:keep|make|set|turn)\b", said, re.I):
        return None  # a wish about how it should sound is for Qwen
    # Whisper can lose the first word: "Gidecek Yerim mi Var from Spotify"
    if (n := re.fullmatch(r"(.+?),? (?:from|on) spotify", said, re.I)) and not re.match(r"(?:play|search|open|look|find|what|who|is|pause|stop|how|why|can)\b", said, re.I):
        return "play_online", {"song": n[1], "service": "spotify"}
    if re.fullmatch(r"(?:shuffle|mix)(?: (?:my|the|some))?(?: (?:liked|favou?rite|spotify))?(?: (?:music|songs?|spotify|playlist|favou?rites))?(?: (?:on|from) spotify)?", said, re.I) and box.media.has_spotify():
        return "play_online", {"song": "liked songs", "service": "spotify"}
    if not (m := re.fullmatch(r"(?:play|put on|turn on)(?: me)? (.+)" if re.search(r"\b(?:music|songs?|spotify|tunes?|something)\b", said, re.I) else r"play (.+)", said, re.I)):
        return None
    if unnamed(m[1]) and not re.search(r"\b(?:my|greeting) song\b", said, re.I) and box.media.has_spotify():
        return "play_online", {"song": "liked songs", "service": "spotify"}
    if n := re.fullmatch(r"play (.+?),? (?:(?:on|from|in|at|via|with) (?:my )?)?(youtube|spotify)(?: app)?|play (youtube|spotify) (.+)", said, re.I):
        return "play_online", {"song": n.group(1) or n.group(4), "service": (n.group(2) or n.group(3)).lower()}
    if not re.search(r"\b(music|song)\b", said, re.I) and box.apps.find(m.group(1)):  # "play Elden Ring"
        return "open_app", {"application_name": m.group(1)}
    if re.fullmatch(r"(?:(?:some|my|the|a) )?(?:greeting )?(?:music|song)", m.group(1), re.I) or box.media.usual != "spotify" and box.files.search(m.group(1), AUDIO):
        return "play_music", {"path": m.group(1)}
    return "play_online", {"song": re.sub(r"^(?:some|a|the song|the) (?=\w)", "", m.group(1), flags=re.I), "service": box.media.place(said)}


def _search(said: str, box: Toolbox):
    m = re.fullmatch(r"(?:search|google|look up)(?: the web| the internet| online| google)?(?: for)? (.+)", said, re.I)
    if not m:
        return None
    if n := re.fullmatch(r"(.+) (in|on|with|using|and) (?:the )?(\w+)(?: browser)?", m.group(1), re.I):
        browser = n.group(3).lower()
        if n.group(2).lower() == "and":  # "cats and dogs"
            browser = ""
        if browser in box.apps.browsers or browser == "youtube":
            return "search_in_browser", {"query": n.group(1), "browser": browser}
    return "search_web", {"query": m.group(1)}


def _find(said: str):
    if m := re.fullmatch(r"(?:find|locate)(?: me)? (.+)", said, re.I):
        return "find_file", {"filename": m.group(1)}
    if m := re.fullmatch(r"(?:where is|where's) (my .+|.+ (?:file|folder|project))", said, re.I):
        return "find_file", {"filename": m.group(1)}
    return None


def _open(said: str, box: Toolbox):
    if not (m := re.fullmatch(r"(?:open|launch|start|run|go to)(?: up)? (.+)", said, re.I)):
        return None
    target = re.sub(r"^(?:the|my) (?=\w)", "", m.group(1), flags=re.I)
    spoken = target.lower()
    if re.fullmatch(r"it|(?:that|this)(?: (?:file|folder|project|one))?|folder|file|project", spoken):
        return "open_file", {"path": "it"}
    if box.is_known_folder(spoken):
        return "open_file", {"path": spoken}
    name = re.sub(r" (?:website|site|page)$", "", spoken)
    if name != spoken and web.site(name):
        return "open_website", {"url": name}
    if re.search(r"\b(?:file|folder|project)$", spoken):
        return "open_file", {"path": target}
    if box.apps.find(target):
        return "open_app", {"application_name": target}
    if web.site(name):
        return "open_website", {"url": name}
    return None

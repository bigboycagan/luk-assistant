"""The interface."""

WORDS = {
    "en": {
        "asleep": "Say \u201cHey LUK\u201d", "asleep_claps": "Say \u201cHey LUK\u201d or clap twice", "listening": "Listening", "hearing": "Listening",
        "thinking": "Thinking", "speaking": "Speaking", "off": "Not listening", "loading": "Waking up", "error": "Something went wrong", "no_mic": "No microphone",
        "ears": "microphone", "hearing_part": "speech", "voice": "voice", "mind": "Qwen", "still": "Still loading: {}",
        "open": "Open LUK", "listen_on": "Listening: on", "listen_off": "Listening: off", "mic": "Microphone: {}", "mic_free": "closed", "settings": "Settings",
        "memory": "Memory", "restart": "Restart LUK", "exit": "Exit LUK", "type": "Type to LUK", "yes": "Yes", "no": "No", "back": "Back",
        "hide": "Hide", "mute": "Stop listening", "unmute": "Start listening", "off_hint": "The microphone is closed",
        "muted": "Windows sound is muted, so you won't hear LUK.", "silent_mic": "The microphone sends only silence. Check its mute key and the Windows sound settings.",
        # Settings
        "only_me": "Obey only my voice", "my_voice": "My voice", "teach": "Teach LUK", "teach_again": "Teach again", "forget_voice": "Forget it", "voice_known": "Known",
        "start_with_windows": "Start with Windows", "wake_word": "Wait for \u201cHey LUK\u201d", "clap_activation": "Answer two claps", "clap_cooldown": "Pause between claps",
        "greeting_song": "Greeting song", "none": "None", "choose": "Choose\u2026", "remove": "Remove", "entrance_minutes": "Song and full greeting", "briefing": "Briefing in the greeting",
        "welcome": "Welcome me back", "away_minutes": "Counts as away after", "warnings": "Warn about heat, battery and disk", "learn": "Learn from conversations",
        "every_time": "Every time", "hour": "{} h quiet", "minutes": "{} min", "seconds": "{} s",
        "activation": "Activation", "greeting": "Greeting", "behaviour": "Behaviour",
        # Memory
        "your_name": "Your name", "address": "LUK calls you", "address_hint": "sir", "facts": "What LUK knows", "talks": "Conversations", "no_facts": "Nothing yet. Say \u201cremember that\u2026\u201d",
        "no_talks": "No conversations yet", "delete": "Delete", "local": "Kept only on this PC",
        "about": "about you", "preference": "preference", "project": "project", "instruction": "instruction", "task": "to do",
    },
}


def words(lang: str) -> dict[str, str]:
    return WORDS[lang]

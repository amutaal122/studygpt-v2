"""Cheap, no-LLM checks that save free-provider quota."""

import re

_GREETINGS = {
    "hi", "hello", "hey", "hii", "yo", "salam", "salaam", "assalamualaikum", "assalam", "thanks", "thank", "thx",
    "shukriya", "shukria", "السلام", "سلام", "مرحبا", "شكرا", "شکریہ", "ہیلو", "شكراً",
}
_FILLER = {"you", "o", "alaikum", "alaykum", "u", "there", "very", "much", "so", "علیکم", "عليكم", "ورحمة", "الله"}


def is_greeting(text: str) -> bool:
    """True for short greetings/thanks like 'hi', 'hello there', 'thank you', 'السلام علیکم'."""
    words = re.findall(r"[\w']+", text.lower())
    if not words or len(words) > 4:
        return False
    return words[0] in _GREETINGS and all(w in _GREETINGS or w in _FILLER for w in words)

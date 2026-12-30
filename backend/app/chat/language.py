"""Which language did the student write in? Script and common words only: no model, no dependency.

Returns None when unsure; the prompt then falls back to "reply in the language the student wrote in".
"""

import re

_URDU_ONLY = set("ٹڈڑںےھہۓ")   # letters Arabic and Persian do not use
_NOT_ARABIC = set("پچگکیژ")    # shared by Persian and Urdu
_WORDS = {
    "English": "what is are the how why does do did explain of in and to a an between which when who where can define difference",
    "Spanish": "qué que es son el la los las cómo como por porque explica explicame de en y del una un cuál cual cuando quién entre",
    "French": "qu est ce que quoi quel quelle quels est sont le la les comment pourquoi explique expliquez de des du et une un dans entre quand",
    "Urdu written in Roman letters": "kya hai hain ka ki ke ko kaise kaisay kyun kyu mujhe mujhay batao bataen samjhao samjha aur mein kab kahan kaun hota hoti hote farq karo karein kijiye kijiyega yeh woh",
    "Portuguese": "o que é como e do da os as uma um para por não são funciona em qual quando explique",
    "German": "was ist sind der die das den dem wie und ein eine warum wo wann wer in von erkläre zwischen mit",
    "Italian": "che cosa è il lo la le gli come perché di del della e una un quale quando spiega sono tra",
}
_VOCAB = {name: set(words.split()) for name, words in _WORDS.items()}

NOT_FOUND = {
    "Urdu": "مجھے یہ آپ کی دستاویزات میں نہیں ملا۔ سوال دوسرے الفاظ میں پوچھیں، کوئی اور دستاویز منتخب کریں، یا عام معلومات سے جواب کے لیے دستاویز کا انتخاب ہٹا دیں۔",
    "Arabic": "لم أجد هذا في مستنداتك. حاول إعادة صياغة السؤال، أو اختر مستندًا آخر، أو ألغِ تحديد المستند للحصول على إجابة من المعرفة العامة.",
    "Spanish": "No encontré esto en tus documentos. Prueba a reformular la pregunta, elige otro documento o quita la selección para recibir una respuesta de conocimiento general.",
    "French": "Je n'ai pas trouvé cela dans vos documents. Reformulez la question, choisissez un autre document ou désélectionnez-le pour obtenir une réponse de culture générale.",
    "Urdu written in Roman letters": "Mujhe yeh aap ke documents mein nahin mila. Sawal doosre alfaz mein poochein, koi aur document chunein, ya aam maloomat se jawab ke liye document ko deselect karein.",
}


def detect(text: str) -> str | None:
    words = set(re.findall(r"[^\W\d_]+", text.lower()))  # distinct: "of ... of" is one clue, not two
    scores = {name: len(words & vocab) for name, vocab in _VOCAB.items()}
    arabic = [c for c in text if "\u0600" <= c <= "\u06ff" and c.isalpha()]
    if arabic and scores["English"] < 2:  # "What does <Arabic word> mean?" is still an English question
        if any(c in _URDU_ONLY for c in arabic):
            return "Urdu"
        return None if any(c in _NOT_ARABIC for c in arabic) else "Arabic"
    if "¿" in text or "ñ" in text.lower():
        scores["Spanish"] += 2
    best, second = sorted(scores.values(), reverse=True)[:2]
    if best < 2 or best == second:  # one shared little word is not enough to force a language
        return None
    return next(name for name, n in scores.items() if n == best)


def language_rule(text: str) -> str:
    lang = detect(text)
    if lang is None:
        return ""
    return (f"The student wrote in {lang}. Write the whole answer in {lang}, unless the student asks for another language. "
            "If you quote a source word for word, keep the quote in the source's language and explain it.")

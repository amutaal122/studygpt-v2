"""Search query for follow-up questions ("explain it more", "why does that happen?"), with no model call.

Searching with such a message alone finds nothing useful, so the student's earlier question is added to it.
Three kinds of message, told apart by which words carry a topic of their own:

- standalone: names its own topic. Searched exactly as written.
- bare follow-up: only request words ("explain", "more", "why", "example"). Searched together with the topic.
- mixed: points back ("it", "اس", "iska") but also brings one or two new words. The topic is added only when those
  words turn up in the conversation or in what was found; otherwise the caller searches with the message alone, so
  an unrelated question cannot get past the similarity threshold on the strength of the old topic.

When unsure the answer is "standalone": that is what happened before this module existed.
Only the search uses this text. The model and the database always get the student's own message.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from app.chat.scope import is_greeting

MAX_NEW_WORDS = 2  # more than this and the message says enough by itself
MAX_MESSAGE_CHARS = 200
MAX_TOPIC_CHARS = 300  # of one earlier message
EVIDENCE_HITS = 3

_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ے": "ي", "ک": "ك",
                       "ہ": "ه", "ھ": "ه", "ۂ": "ه", "ۃ": "ه", "ة": "ه", "ـ": None, "\u200c": None, "\u200d": None})


def _fold(text: str) -> str:
    """Lower case, no vowel marks, and one spelling for letters Urdu and Arabic keyboards type differently."""
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(c for c in text if not unicodedata.combining(c)).translate(_FOLD)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", _fold(text))


def _vocab(text: str) -> frozenset[str]:
    return frozenset(_words(text))


# Grammar and request words: they say nothing about a topic.
_EMPTY = _vocab("""
a an the is are was were be been being am do does did done can could would will shall should may might must have has
had what why how when where who whom whose which of in on at to from for by with about into as and or but so then also
too again if than not no yes yeah yep ok okay please pls plz i me my you your we us our s t re ll ve d m don doesn
didn isn aren cant dont more further tell give show explain describe elaborate expand clarify continue go keep say
help want need know understand understood got get understanding deeper detail details detailed simple simpler simply
simplify easy easier easily short shorter shortly brief briefly long longer better clear clearly word words way ways
term terms another other others next previous last first second third one ones thing things example examples bit little lot
some any all just only now well like line lines sentence sentences point points step steps summary summarize
summarise repeat rephrase still confused idea sorry thanks thank really exactly actually there here up out mean means
meaning meant cannot eli5 five kid child beginner between
kya hai hain tha thi thay ka ki ke kay ko kaise kaisay kese kyun kyu kyon kiyun kab kahan kaun kon konsa konsi kaunsa
kaunsi mujhe mujhay mujhko batao btao bata bataen batain bataye samjhao samjhao samjha samjhaen samjhain samjhaye
samajh ab baad pehle hua hui huay hue kiya kitna kitni kitne aur or mazeed mazid zyada ziyada thora thori thoda thodi phir se mein main mai par pe ne bhi to toh hi na nahi
nahin nai aya ayi aa rahi raha karo karein karen kijiye kijiyega kar do dein den de dijiye asan aasan asaan alfaz
lafzon lafz tafseel tafsil detail wazahat misal misaal misalen misaalein dobara dubara matlab ho hota hoti hote jata
jati jate gaya gayi han haan ji theek acha accha ek koi kuch sath saath bare baray baare liye wala wali
کیا ہے ہیں تھا تھی تھے کا کی کے کو کیسے کیوں کب کہاں کون سا سی سے میں پر نے بھی تو ہی نہ نہیں اور مزید زیادہ تھوڑا
تھوڑی پھر مجھے ہمیں بتاؤ بتائیں بتائیے بتا سمجھاؤ سمجھائیں سمجھائیے سمجھا سمجھ آیا آئی کرو کریں کیجیے کیجئے کر دو دیں
دیجیے دیجئے آسان الفاظ لفظوں تفصیل وضاحت مثال مثالیں دوبارہ مطلب ہو ہوتا ہوتی ہوتے جاتا جاتی جاتے گیا گئی ہاں جی ٹھیک
اچھا اب بعد پہلے کہ ہوا ہوئی ہوئے کیا کتنا کتنی کتنے آتا آتی آتے ایک کوئی کچھ ساتھ بارے لیے لئے والا والی مختصر خلاصہ براہ کرم
ما ماذا ما هو هي هل كيف لماذا لم متى أين اين من مَن أي اي في على عن إلى الى مع و أو او ثم لا نعم لي لنا أنا انا أنت
اشرح وضح فسر أعطني اعطني أعطيني اعطيني هات مثال مثالا أمثلة امثله أكثر اكثر المزيد مزيد مزيدا من بالتفصيل تفصيل
تفاصيل بشكل بطريقة أبسط ابسط أسهل اسهل ببساطة بسيط بسيطة أخرى اخرى آخر اخر مرة لم أفهم افهم فهمت معنى يعني أكمل اكمل
تابع لخص ملخص باختصار من فضلك شكرا أريد اريد يمكنك ممكن بين كان كانت حسنا طيب
""")

# Words that need a topic but hardly ever are one: "what are the causes?", "وجہ کیا ہے؟".
_ASPECT = _vocab("""
happen happens happened happening occur occurs cause causes caused reason reasons effect effects affect affects affected
result results consequence consequences impact advantage advantages disadvantage disadvantages benefit benefits formula
formulas formulae definition define importance important purpose role use uses used useful type types kind kinds part
parts difference differences different differ similar similarity origin discovered invented discover invent founded made
make makes start started begin began end ended called stage stages characteristics features characteristic application
applications real daily proof prove derive derivation calculate calculated measure measured diagram notes compare true wrong right
correct concept topic main key facts fact
wajah waja wajohat asar asarat natija nataij faida faide fayda fayde nuqsan nuqsanat formule tareef ahmiyat maqsad
kirdar istemal istamal qism qismen iqsam aqsam hissa hisse farq shuru khatam banaya banai daryaft ijaad khasusiyat
وجہ وجوہات سبب اسباب اثر اثرات نتیجہ نتائج فائدہ فائدے فوائد نقصان نقصانات فارمولا تعریف اہمیت مقصد کردار استعمال
قسم قسمیں اقسام حصہ حصے فرق شروع ختم دریافت ایجاد خصوصیات واقع
يحدث حدث تحدث يحصل سبب أسباب اسباب السبب الأسباب أثر اثر آثار تأثير تاثير نتيجة نتائج فائدة فوائد أضرار صيغة معادلة
تعريف أهمية اهميه هدف دور استخدام استخدامات نوع أنواع انواع جزء أجزاء فرق الفرق خصائص اكتشف اخترع بدأ بدا انتهى
""")

# Often a topic themselves ("what is work?"), so they count as a follow-up only after "the", "its" or "this".
_GENERIC = _vocab("""
work works working law laws rule rules process processes theory reaction equation equations function functions property
properties value values unit units symbol name names history structure solution answer question event war system method
principle change changes experiment
kaam kam qanoon qanun amal nazriya naam tareekh tareeqa tariqa
کام قانون عمل نظریہ نام تاریخ طریقہ واقعہ اصول
يعمل تعمل قانون عملية نظرية اسم تاريخ طريقة تركيب وظيفة وحدة رمز
""")

_REFER = _vocab("""
it its this these those they them their theirs he she him his her
iska iski iske iskay isko isay isse ismein uska uski uske uskay usko usay usse usmein inka inki inke inko unka unki unke
unko yeh ye woh wo aisa aisay aise
یہ وہ اسے اسکا اسکی اسکے انہیں انھیں ایسا ایسے
هذا هذه ذلك تلك هؤلاء فيه فيها منه منها عنه عنها عليه عليها له لها به بها
""")
# "is" and "us" are English words, and "ان" is Arabic for "that": these point back only before a postposition.
_REFER_BEFORE = _vocab("is us in un اس ان")
_POSTPOSITIONS = _vocab("ka ki ke kay ko mein mai main par pe ne liye کا کی کے کو سے میں پر نے")

# Question words that help a search along with the topic; "what" does not.
_QUESTION = _vocab("why how when where who between kyun kyu kyon kiyun kaise kaisay kese kab kahan kaun kon کیوں کیسے کب "
                   "کہاں کون لماذا كيف متى أين")

_THAT_NEXT = _vocab("is was does did do happen happens happened work works mean means called important true and")
_EXPLETIVE = re.compile(r"\bit (?:true|possible|important|necessary|correct|better|easy|hard)\b|"
                        r"\b(?:yeh|ye|یہ|يه) (?:batao|btao|bata|bataen|batain|بتا\w*)")
_DEFINES = re.compile(r"\b(?:what(?: i|')s|what are|what was|define|explain) (?:an?) (?!(?:\w+ )?example)")


@dataclass
class _Kind:
    name: str  # "standalone", "bare" or "mixed"
    new: list[str] = field(default_factory=list)  # the words that bring something of their own
    aspect: bool = False  # asks for something specific ("why", "causes"), so its words help the search


def _arabic_known(w: str) -> tuple[bool, bool, bool]:
    """(known, points back, asks for something specific): "اشرحها", "سببه", "والاسباب" carry a pronoun or article."""
    for lead in ("", "و", "ف"):
        if not w.startswith(lead):
            continue
        stem = w[len(lead):]
        for article in ("ال", "بال", "لل", "ب", "ل", ""):
            if not stem.startswith(article):
                continue
            base = stem[len(article):]
            if len(base) >= 3 and base in _EMPTY | _ASPECT:
                return True, False, base in _ASPECT
            for tail in ("هما", "ها", "هم", "ه"):
                core = base.removesuffix(tail)
                if core != base and len(core) >= 3:
                    if core in _EMPTY:
                        return True, True, False
                    if core in _ASPECT | _GENERIC or core.removesuffix("ت") + "ه" in _ASPECT | _GENERIC:
                        return True, True, True
    return False, False, False


def _own_words(clause: str) -> bool:
    known = _EMPTY | _ASPECT | _GENERIC | _REFER | _REFER_BEFORE | {"that"}
    return any(w not in known and not w.isdigit() and not _arabic_known(w)[0] for w in _words(clause))


def _classify(text: str) -> _Kind:
    folded = _fold(text).replace("daily life", "daily").replace("real life", "real")  # "life" alone is a topic
    # A new clause after a word of its own: in "what is inflation and what causes it?" the message explains its "it".
    clauses = [c for c in re.split(r"[.,;:?!؟۔،؛\n]+|\b(?:and|aur|اور)\b(?=\s+(?:what|why|how|when|where|who|kya|kyun|kaise|كيا|كيون|كيسي)\b)",
                                   folded) if _words(c)]
    if len(clauses) > 1 and _own_words(clauses[0]):
        return _Kind("standalone")
    words = _words(folded)
    if not words or len(text) > MAX_MESSAGE_CHARS:
        return _Kind("standalone")
    if _DEFINES.search(folded):  # "what is a line?" asks about lines, not for lines
        return _Kind("standalone")
    refers = the = False
    expletive = bool(_EXPLETIVE.search(folded))
    new: list[str] = []
    generic: list[str] = []
    aspect = False
    numbers = [w for w in words if w.isdigit()]
    asks = any(w in _EMPTY | _ASPECT and len(w) > 3 for w in words)
    for i, w in enumerate(words):
        after = words[i + 1] if i + 1 < len(words) else ""
        if w in _REFER:
            refers = refers or not expletive
        elif w == "that":
            refers = refers or not after or after in _THAT_NEXT or after in _GENERIC
        elif w in _REFER_BEFORE and (after in _POSTPOSITIONS or (not w.isascii() and after in _GENERIC)):
            refers = True
        elif w in _GENERIC:
            generic.append(w)
            the = the or (i > 0 and words[i - 1] == "the")
        elif w in _ASPECT:
            aspect = True
        elif w in _EMPTY or w in _REFER_BEFORE:
            aspect = aspect or w in _QUESTION
        elif w.isdigit() and len(numbers) == 1 and len(w) <= 2 and asks:
            pass  # "give me 3 examples", "explain step 2"
        else:
            known, points, specific = _arabic_known(w)
            refers = refers or points
            aspect = aspect or specific
            if not known:
                new.append(w)
    if generic:
        aspect = True
        if not refers and (new or not the):  # "what is the process?" points back, "the law of demand" does not
            new += generic
    if not new:
        return _Kind("bare", aspect=aspect)
    if refers and len(new) <= MAX_NEW_WORDS:
        return _Kind("mixed", new, True)
    return _Kind("standalone", new)


def _same_word(a: str, b: str) -> bool:
    a, b = a.removeprefix("ال"), b.removeprefix("ال")
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return (len(short) >= 4 and long.startswith(short)) or (len(short) >= 6 and long[:6] == short[:6])


@dataclass
class SearchPlan:
    query: str
    new_words: list[str] = field(default_factory=list)  # must be supported before `query` may be trusted
    conversation: str = ""

    def supported(self, found: list[str]) -> bool:
        """`found`: texts of the hits, best first. True when most of the new words belong to this topic."""
        if not self.new_words:
            return True
        known = set(_words(" ".join([self.conversation, *found[:EVIDENCE_HITS]])))
        n = sum(any(_same_word(w, k) for k in known) for w in self.new_words)
        return n * 2 > len(self.new_words)


def plan_search(message: str, history: list[tuple[str, str]]) -> SearchPlan:
    """`history` is (role, text), oldest first, without the current message."""
    kind = _classify(message)
    if kind.name == "standalone":
        return SearchPlan(message)
    new = list(kind.new)
    middle: str | None = None  # the latest mixed question on the way back to the topic
    end = len(history)
    for i in range(len(history) - 1, -1, -1):
        role, text = history[i]
        if role != "user" or is_greeting(text):
            continue
        earlier = _classify(text)
        if earlier.name == "bare":
            continue
        if earlier.name == "mixed":
            if middle is None:
                middle, new, end = text, new + earlier.new, i  # what was said after it proves nothing about it
            continue
        parts = [text[:MAX_TOPIC_CHARS]]
        if middle:
            parts.append(middle)
        if kind.aspect:  # "explain more" adds nothing to a search, "why does it happen?" does
            parts.append(message)
        return SearchPlan("\n".join(p.strip() for p in parts), new, " ".join(t for _, t in history[i:end]))
    return SearchPlan(message)  # no topic to add

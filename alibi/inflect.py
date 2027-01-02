# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Names in the grammatical cases of Russian and Uzbek: 'на складе' names the place 'склад', 'Кравцовым'
names Кравцов, 'omborda' names 'ombor' (D44).

Only used to answer one question: does the document name this person, company or place at all? A wrong yes
would let a fact about someone the document does not name into the case, so a form is accepted only when the
word is the known name plus one of the endings of its declension. 'Абдыкадырова' can be a case form of
Абдыкадыров or the name of a woman, so a word like it names nobody by itself (is_ambiguous).

Russian endings are applied to Cyrillic words only, Uzbek ones to Cyrillic words and, in a text that is
Uzbek, to Latin words: in an English text 'Karima' is not a form of 'Karim'."""
from __future__ import annotations

import functools
import re
import unicodedata

from .names import _APOSTROPHES, norm_name, same_word, words, words_and_dots

MIN_STEM = 4
_norm = functools.lru_cache(maxsize=200_000)(norm_name)           # the same few words are compared over and over
_CYR = re.compile(r"[\u0400-\u04ff]")
_VOWELS = "аеёиоуыэюяўaeiouy"

# ending of the dictionary form -> (letters to cut, endings of the other cases and of the plural)
_RUSSIAN = (
    (r"(?:ов|ев|ёв|ин|ын)", 0, "а у ым е ы ых ыми ом"),                                     # Кравцов
    (r"(?:ова|ева|ёва|ина|ына)", 1, "ой ою у ы ых ыми е"),                                  # Осмонова
    (r"(?:ский|цкий|ный|вый|мый|рый|лый|тый|дый|чий|ший|щий|гий|кий|хий)", 2,
     "ого его ому ему ым им ом ем ые ие ых их ыми ими"),                                     # Центральный
    (r"(?:ская|цкая|ная|вая|мая|рая|лая|тая|дая|чая|шая|щая|гая|кая|хая)", 2,
     "ой ей ую юю ою ею ые ие ых их ыми ими"),                                               # Центральная
    (r"(?:ское|цкое|ное|вое|мое|рое|лое|тое|дое|чье|гое|кое)", 2, "ого его ому ему ым им ом ем ые ие ых их ыми ими"),
    (r"(?:ской|цкой|ной|вой|лой|той|дой|мой|шой|хой|гой|кой)", 2, "ого ому ым ом ые ых ыми"),  # Ланской
    (r"ие", 1, "я ю ем и й ям ями ях"),                                                      # отделение
    (r"[^аеёиоуыэюяйь]", 0, "а у ом ем е ы и ов ей ам ами ах"),                              # склад, Нурлан
    (r"й", 1, "я ю ем е и ев ям ями ях"),                                                    # Сергей, музей
    (r"ь", 1, "я ю ем ём е и ью ей ям ями ях"),                                              # Игорь, площадь
    (r"а", 1, "ы и е у ой ою ей ею ам ами ах"),                                              # Аида
    (r"я", 1, "и е ю ей ею ям ями ях й"),                                                    # Дарья, Мария
    (r"[ое]", 1, "а я у ю ом ем е ам ями ями ах ях"),                                        # окно, поле
)
_RUSSIAN = tuple((re.compile(f"{end}$"), cut, frozenset(forms.split())) for end, cut, forms in _RUSSIAN)
_CONSONANT = next(forms for end, _, forms in _RUSSIAN if end.search("склад"))
# a vowel that disappears: рынок - рынка, отец - отца
_FLEETING = (("ок", "к"), ("ец", "ц"), ("ёк", "ьк"), ("ек", "к"))

# Uzbek: plural, possessive, case. Latin after norm_name (q -> k, x -> kh), Cyrillic as written.
_UZ_LATIN = re.compile(r"(?:lar)?(?:i|si|im|ing|imiz|ingiz|lari)?(?:ning|niki|ni|ga|ka|da|dan|dagi|gacha)")
_UZ_CYR = re.compile(r"(?:лар)?(?:и|си|им|инг|имиз|ингиз|лари)?(?:нинг|ники|ни|га|ка|қа|да|дан|даги|гача)")
_UZ_WORDS = {"va", "bilan", "uchun", "bu", "men", "edi", "emas", "ham", "kuni", "soat", "haqida", "bo'lgan", "bolgan",
             "esa", "deb", "shu", "u", "yil", "tomonidan", "orqali", "savol", "javob", "qachon", "qayerda", "yo'q", "keyin", "yoki",
             "lekin", "nima", "necha", "quyidagilarni", "qilaman", "ma'lum", "mening", "har", "birga", "qildim", "edim", "emasman", "shartnoma", "hujjat", "shaxs", "bo'yicha", "bo'lib", "o'sha", "kerak", "hech", "qanday", "taxminan"}


def is_uzbek_latin(text: str) -> bool:
    """Does a text in Latin letters read as Uzbek: several of its most frequent words?"""
    found = {w for w in re.findall(r"[a-z'ʻʼ‘’]+", text.lower())}
    return len({w.replace("ʻ", "'").replace("‘", "'").replace("’", "'").replace("ʼ", "'") for w in found} & _UZ_WORDS) >= 4


@functools.lru_cache(maxsize=100_000)
def is_form_of(word: str, base: str, uzbek: bool = False) -> bool:
    """Is `word` another case of `base`? Both as names.words() gives them: lower case, alphabet kept.
    Equal words are not a form. A word in the other alphabet is compared by its letters first."""
    if word == base or len(word) <= 3:
        return False
    if _CYR.search(word):
        if not _CYR.search(base):
            return False                    # 'Кравцовым' for a person known only as Kravtsov: see latin_form_of
        w, b = word.replace("ё", "е"), base.replace("ё", "е")
        if len(b) < MIN_STEM:
            return False
        for end, cut, forms in _RUSSIAN:
            if end.search(b):
                stem = b[:len(b) - cut] if cut else b
                if w.startswith(stem) and w[len(stem):] in forms:
                    return True
                break
        for full, short in _FLEETING:
            if b.endswith(full) and w.startswith(b[:-len(full)] + short) and w[len(b) - len(full) + len(short):] in _CONSONANT:
                return True
        return w.startswith(b) and bool(_UZ_CYR.fullmatch(w[len(b):]))
    if not uzbek or _CYR.search(base):
        return False
    w, b = _norm(word), _norm(base)
    return len(b) >= MIN_STEM and w.startswith(b) and bool(_UZ_LATIN.fullmatch(w[len(b):]))


@functools.lru_cache(maxsize=100_000)
def latin_form_of(word: str, base: str) -> bool:
    """A Cyrillic case form of a name known in Latin letters: 'Кравцовым' for Kravtsov, 'Осмоновой' for
    Osmonova. The letters are compared as norm_name() writes them."""
    if not _CYR.search(word) or _CYR.search(base):
        return False
    w, b = _norm(word), _norm(base)
    if len(b) < MIN_STEM or w == b:
        return False
    if re.search(r"(?:ov|ev|in|yn)$", b):
        return w.startswith(b) and w[len(b):] in {"a", "u", "ym", "e", "om"}
    if re.search(r"(?:ova|eva|ina|yna)$", b):
        return w.startswith(b[:-1]) and w[len(b) - 1:] in {"oy", "oyu", "u"}
    if b.endswith("a"):
        return w.startswith(b[:-1]) and w[len(b) - 1:] in {"y", "e", "u", "oy", "i"}
    if b[-1] not in "aeiouy":
        return w.startswith(b) and w[len(b):] in {"a", "u", "om", "em", "e"}
    return False


# A form that is also the other sex's name: 'Кравцова' is 'of Kravtsov' or a woman, 'Кравцову' is 'to Kravtsov'
# or a woman in the accusative, 'Карима' is 'of Karim' or a woman's given name. Spouses and siblings are who a
# conflict of interest is about, so such a word alone never names a person.
def is_ambiguous(word: str, base: str) -> bool:
    w, b = _norm(word), _norm(base)
    if b.endswith("a"):
        return w[len(b) - 1:] in ("e", "u") and not re.search(r"(?:ov|ev|in|yn|sk)a$", b) or w == b[:-1] + "u"
    return w[len(b):] in ("a", "u", "e", "ya", "yu") and not (w.endswith("e") and re.search(r"(?:ov|ev|in|yn)$", b))


# which case a Russian word before a name asks for: 'видела Назарова' and 'у Назарова' speak of a man, 'видела Назарову' of a woman
_ASKS_GENITIVE = re.compile(r"(?<!\w)(?:у|от|для|без|из|с|со|до|после|против|около|возле|кроме|вместо|помимо|ради|из-за|мимо|напротив|среди|относительно|насч[её]т)\s+$", re.I)
_ASKS_ACCUSATIVE = re.compile(r"(?<!\w)(?:(?:у)?вид(?:ел|ела|ели|еть|им|ите|ишь)|замети(?:л|ла|ли|ть)|(?:по)?встре(?:тил|тила|тили|тить|чал|чала|чали)|заста(?:л|ла|ли|ть)|(?:у)?зна(?:л|ла|ли|ть|ю|ем|ет|ете|ешь)|(?:по|с)прос(?:ил|ила|или|ить)|приглас(?:ил|ила|или|ить)|"
                              r"вызва(?:л|ла|ли|ть)|уведоми(?:л|ла|ли|ть)|предупреди(?:л|ла|ли|ть)|ждал[аи]?|провод(?:ил|ила|или)|прив[её]з(?:ла|ли)?|отв[её]з(?:ла|ли)?|впусти(?:л|ла|ли|ть)|подв[её]з(?:ла|ли)?|про|через|именно|самого|саму)\s+(?:ли\s+)?(?:(?:я|мы|вы)\s+)?$", re.I)
_ASKS_DATIVE = re.compile(r"(?<!\w)(?:к|ко|по|благодаря|вопреки|сказа(?:л|ла|ли|ть)|сообщи(?:л|ла|ли|ть)|позвони(?:л|ла|ли|ть)|звони(?:л|ла|ли|ть)|(?:пере|от)?да(?:л|ла|ли|ть)|написа(?:л|ла|ли|ть)|отправи(?:л|ла|ли|ть)|ответи(?:л|ла|ли|ть)|помога(?:л|ла|ли|ть)|помо(?:г|гла|гли|чь)|"
                          r"поручи(?:л|ла|ли|ть)|объясни(?:л|ла|ли|ть)|показа(?:л|ла|ли|ть)|довери(?:л|ла|ли|ть))\s+$", re.I)


# 'Назарову я не знаю', 'Назарова видела в офисе'
_OBJECT_OF = re.compile(r"^\s+(?:(?:я|мы|вы|лично|вообще|совсем|никогда|не|тоже|раньше|уже|ещё|еще)\s+)*(?:знаю|знаем|знаете|знал[аи]?|видел[аи]?|встречал[аи]?|встретил[аи]?|застал[аи]?|ждал[аи]?)(?!\w)", re.I)


def settled(word: str, base: str, before: str, after: str = "") -> bool:
    """Does the text around an ambiguous form (is_ambiguous) say whose it is? 'видела Назарова': the accusative of Назаров, since
    the woman's name would be 'Назарову'."""
    w, b = _norm(word), _norm(base)
    genitive, accusative, dative = (bool(p.search(before)) for p in (_ASKS_GENITIVE, _ASKS_ACCUSATIVE, _ASKS_DATIVE))
    accusative = accusative or not genitive and not dative and bool((x := _OBJECT_OF.match(after)) and re.search(r"(?<!\w)(?:я|мы|вы)(?!\w)", x.group(0), re.I))
    if b.endswith("a"):
        return accusative and w == b[:-1] + "u"
    return (genitive or accusative) and w in (b + "a", b + "ya") or dative and w in (b + "u", b + "yu")


# the genitive of a Russian name -> its dictionary form, and whose name it is; the surname and the patronymic decide
_GENITIVE_ENDS = tuple((re.compile(f"(?:{a})$"), b, sex) for a, b, sex in (
    (r"(?<=ов)ой|(?<=ев)ой|(?<=ёв)ой|(?<=ин)ой|(?<=ын)ой", "а", "f"), (r"(?<=ск)ой|(?<=цк)ой", "ая", "f"), (r"(?<=овн)ы|(?<=евн)ы|(?<=ичн)ы", "а", "f"),
    (r"(?<=ов)а|(?<=ев)а|(?<=ёв)а|(?<=ин)а|(?<=ын)а|(?<=вич)а|(?<=ьич)а", "", "m"), (r"(?<=ск)ого|(?<=цк)ого", "ий", "m")))
_GIVEN = {"m": ((r"(?<=[аеёиоу])я", "й"), (r"(?<=[бвгджзклмнпрстфхцчшщ])я", "ь"), (r"(?<=[бвгджзклмнпрстфхцчшщ])а", "")),
          "f": ((r"(?<=[иь])и", "я"), (r"(?<=[гкхжчшщ])и", "а"), (r"ы", "а"))}
_GIVEN = {sex: tuple((re.compile(f"{a}$"), b) for a, b in rules) for sex, rules in _GIVEN.items()}
_ODD = {"павла": "Павел", "петра": "Пётр", "льва": "Лев", "любови": "Любовь"}


def from_genitive(name: str) -> str:
    """A Russian name after a word that asks for the genitive, in its dictionary form: 'в лице директора Абдуллаева Ж. К.' names
    Абдуллаев Ж. К., 'Токтогуловой Аизады Бакытовны' Токтогулова Аизада Бакытовна. A name whose surname and patronymic do
    not show the sex, and a name in Latin letters, stay as written."""
    ws = name.split()
    ends = {i: (pat, new, sex) for i, w in enumerate(ws) for pat, new, sex in _GENITIVE_ENDS if _CYR.search(w) and len(w) > 4 and pat.search(w)}
    sexes = {sex for _, _, sex in ends.values()}
    if len(sexes) != 1:
        return name
    given = _GIVEN[next(iter(sexes))]
    out = []
    for i, w in enumerate(ws):
        if i in ends:
            w = ends[i][0].sub(ends[i][1], w)
        elif w.lower() in _ODD:
            w = _ODD[w.lower()]
        elif len(w) > 3 and "." not in w:
            w = next((pat.sub(new, w) for pat, new in given if pat.search(w)), w)
        out.append(w)
    return " ".join(out)


def all_words(text: str) -> list[str]:
    """The words of a text as names.words() gives them, and those it leaves out as titles of people: a 'Head office'
    is not any office."""
    s = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", str(text)).lower())
    s = re.sub(_APOSTROPHES, "", "".join(c for c in s if not unicodedata.combining(c)))
    return [w for w in re.findall(r"[^\W_]+", s) if _norm(w)]


class DocWords:
    """The words of a document as written, to find a name in another case. Built on first use."""

    def __init__(self, text: str):
        self.text, self._words, self._starts, self.uzbek = text, None, None, False
        self._all: list[str] | None = None
        self._dots: set[int] = set()            # positions of words with a dot after them

    @property
    def words(self) -> list[str]:
        if self._words is None:
            found = words_and_dots(self.text)
            self._words, self._dots = [w for w, _ in found], {i for i, (_, dot) in enumerate(found) if dot}
            self.uzbek = is_uzbek_latin(self.text)
            self._starts = {}
            for i, w in enumerate(self._words):
                self._starts.setdefault(_norm(w)[:3], []).append(i)
        return self._words

    def _at(self, base: str) -> list[int]:
        """Positions of the words that begin like `base`."""
        return self.words and self._starts.get(_norm(base)[:3], [])

    def same(self, word: str, base: str) -> bool:
        """The same word, or the same word in another case."""
        return _norm(word) == _norm(base) or is_form_of(word, base, self.uzbek) or latin_form_of(word, base)

    def has_phrase(self, name: str) -> bool:
        """Do all words of a name follow each other in the text, each in any case? For places and companies:
        one inflected word of a longer name ('центре') would fit too many things."""
        ws = words(name)
        if not ws or max(map(len, ws)) < MIN_STEM:
            return False
        if len(whole := all_words(name)) > len(ws):         # 'Head office', 'Director's lodge': the title is a part of the name
            self._all = all_words(self.text) if self._all is None else self._all
            return any(all(map(self.same, self._all[i:i + len(whole)], whole)) for i in range(len(self._all) - len(whole) + 1))
        return any(len(part) == len(ws) and all(map(self.same, part, ws))
                   for i in self._at(ws[0]) for part in [self.words[i:i + len(ws)]])

    def names_person(self, names: list[str], others: set[str]) -> bool:
        """Is a person named by a word of their names in another case: 'Кравцовым', 'Осмоновой', 'Karimovga'?
        `others`: the name words (norm_name) of everyone else in the case; a word one of them has as a name is
        theirs. An ambiguous form counts only next to another word of the same person's name, or if the words around it
        ask for that case (settled)."""
        own = {w for n in names for w in words(n)}
        for base in (w for w in own if len(w) >= MIN_STEM):
            for i in self._at(base):
                w = self.words[i]
                if _norm(w) in others or _norm(w) == _norm(base) or not self.same(w, base):
                    continue
                if not is_ambiguous(w, base):
                    return True
                rest = [y for y in own if not same_word(y, base)]
                for j in (i - 1, i + 1):
                    x = self.words[j] if 0 <= j < len(self.words) else ""
                    if x and any(self.same(x, y) or (len(x) == 1 and j in self._dots and _norm(y).startswith(_norm(x))) for y in rest):
                        return True
                if any(settled(w, base, self.text[max(0, m.start() - 80):m.start()], self.text[m.end():m.end() + 60]) for m in re.finditer(rf"(?<!\w){re.escape(w)}(?!\w)", self.text, re.I)):
                    return True                                         # 'видела Назарова', 'Кодирову я не знаю': the verb says which of the two it is
        return False


def own_form(word: str, base: str) -> bool:
    """On words as norm_name() writes them: 'osmonovoy' for 'osmonova', 'alievga' for 'aliev'. Given names that
    do not change ('Мээрим', 'Айгуль') stand next to a surname that does."""
    if re.search(r"(?:ov|ev|in|yn|sk)a(?:ya)?$", base):
        stem = base[:-1] if base.endswith("a") and not base.endswith("aya") else base[:-3]
        if word.startswith(stem) and word[len(stem):] in ("oy", "oyu", "u", "uyu", "ey"):
            return True
    return len(base) >= MIN_STEM and word.startswith(base) and bool(_UZ_LATIN.fullmatch(word[len(base):]))

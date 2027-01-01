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

from .names import norm_name, same_word, words, words_and_dots

MIN_STEM = 4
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
             "esa", "deb", "shu", "u", "yil", "tomonidan", "orqali"}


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
    w, b = norm_name(word), norm_name(base)
    return len(b) >= MIN_STEM and w.startswith(b) and bool(_UZ_LATIN.fullmatch(w[len(b):]))


_LATIN_ENDINGS = frozenset("a u ym e oy oyu y om em ovu ykh ymi".split())


@functools.lru_cache(maxsize=100_000)
def latin_form_of(word: str, base: str) -> bool:
    """A Cyrillic case form of a name known in Latin letters: 'Кравцовым' for Kravtsov, 'Осмоновой' for
    Osmonova. The letters are compared as norm_name() writes them."""
    if not _CYR.search(word) or _CYR.search(base):
        return False
    w, b = norm_name(word), norm_name(base)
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
    w, b = norm_name(word), norm_name(base)
    if b.endswith("a"):
        return w[len(b) - 1:] in ("e", "u") and not re.search(r"(?:ov|ev|in|yn|sk)a$", b) or w == b[:-1] + "u"
    return w[len(b):] in ("a", "u", "e", "ya", "yu") and not (w.endswith("e") and re.search(r"(?:ov|ev|in|yn)$", b))


class DocWords:
    """The words of a document as written, to find a name in another case. Built on first use."""

    def __init__(self, text: str):
        self.text, self._words, self._starts, self.uzbek = text, None, None, False
        self._dots: set[int] = set()            # positions of words with a dot after them

    @property
    def words(self) -> list[str]:
        if self._words is None:
            found = words_and_dots(self.text)
            self._words, self._dots = [w for w, _ in found], {i for i, (_, dot) in enumerate(found) if dot}
            self.uzbek = is_uzbek_latin(self.text)
            self._starts = {}
            for i, w in enumerate(self._words):
                self._starts.setdefault(norm_name(w)[:3], []).append(i)
        return self._words

    def _at(self, base: str) -> list[int]:
        """Positions of the words that begin like `base`."""
        return self.words and self._starts.get(norm_name(base)[:3], [])

    def same(self, word: str, base: str) -> bool:
        """The same word, or the same word in another case."""
        return norm_name(word) == norm_name(base) or is_form_of(word, base, self.uzbek) or latin_form_of(word, base)

    def has_phrase(self, name: str) -> bool:
        """Do all words of a name follow each other in the text, each in any case? For places and companies:
        one inflected word of a longer name ('центре') would fit too many things."""
        ws = words(name)
        if not ws or max(map(len, ws)) < MIN_STEM:
            return False
        return any(len(part) == len(ws) and all(map(self.same, part, ws))
                   for i in self._at(ws[0]) for part in [self.words[i:i + len(ws)]])

    def names_person(self, names: list[str], others: set[str]) -> bool:
        """Is a person named by a word of their names in another case: 'Кравцовым', 'Осмоновой', 'Karimovga'?
        `others`: the name words (norm_name) of everyone else in the case; a word one of them has as a name is
        theirs. An ambiguous form counts only next to another word of the same person's name."""
        own = {w for n in names for w in words(n)}
        for base in (w for w in own if len(w) >= MIN_STEM):
            for i in self._at(base):
                w = self.words[i]
                if norm_name(w) in others or norm_name(w) == norm_name(base) or not self.same(w, base):
                    continue
                if not is_ambiguous(w, base):
                    return True
                rest = [y for y in own if not same_word(y, base)]
                for j in (i - 1, i + 1):
                    x = self.words[j] if 0 <= j < len(self.words) else ""
                    if x and any(self.same(x, y) or (len(x) == 1 and j in self._dots and norm_name(y).startswith(norm_name(x))) for y in rest):
                        return True
        return False


def own_form(word: str, base: str) -> bool:
    """On words as norm_name() writes them: 'osmonovoy' for 'osmonova', 'alievga' for 'aliev'. Given names that
    do not change ('Мээрим', 'Айгуль') stand next to a surname that does."""
    if re.search(r"(?:ov|ev|in|yn|sk)a(?:ya)?$", base):
        stem = base[:-1] if base.endswith("a") and not base.endswith("aya") else base[:-3]
        if word.startswith(stem) and word[len(stem):] in ("oy", "oyu", "u", "uyu", "ey"):
            return True
    return len(base) >= MIN_STEM and word.startswith(base) and bool(_UZ_LATIN.fullmatch(word[len(base):]))

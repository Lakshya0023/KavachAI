"""Name detection with NER (stage 5): finds people's names, which regular
expressions cannot.

How it works
------------
NER means *named-entity recognition*. spaCy's English model was trained on
a large hand-labelled collection of text (OntoNotes 5: news, conversations,
web pages) to mark spans as PERSON, ORG (organisation), GPE (country, city),
DATE and so on. It decides from the *context*, not from a list of names, so
it can recognise a name it has never seen: in "tell Rahul to call", the
words around "Rahul" say it is a person.

Kavach keeps only PERSON. Places and organisations are left alone on purpose:
masking them would break ordinary questions such as "What is the capital of
France?", and on their own they rarely identify anyone.

Which model
-----------
en_core_web_md by default (about 40 MB). On test sentences it found names the
small model (en_core_web_sm, about 12 MB) missed, such as lowercase
"rahul verma" and "I'm Priya". Set NER_MODEL in .env to change it.

Limits
------
The model is statistical, so it makes mistakes:
- it misses some names, often a lone first name ("Regards, Ananya");
- it also masks public figures and fictional characters ("Mahatma Gandhi"),
  because it cannot know who is private;
- "Rahul Verma" and a later "Rahul" get two different tokens.
"""
from functools import lru_cache

import spacy

from kavach.config import ner_model_name

# Parts of the spaCy pipeline that NER does not need. Skipping them about
# halves the time, with the same results.
_NOT_NEEDED = ["tagger", "parser", "attribute_ruler", "lemmatizer"]

_POSSESSIVES = ("'s", "’s", "'", "’")  # "Gandhi's" -> mask "Gandhi", keep "'s"


class NERError(Exception):
    """The spaCy model cannot be loaded."""


@lru_cache(maxsize=1)  # load the model once, then reuse it
def load_model():
    name = ner_model_name()
    try:
        return spacy.load(name, exclude=_NOT_NEEDED)
    except OSError:
        raise NERError(
            f"The spaCy model '{name}' is not installed. Run: pip install -r requirements.txt"
        )


def find_names(text: str) -> list[tuple[int, int]]:
    """Return (start, end) positions of the people's names in `text`."""
    spans = []
    for entity in load_model()(text).ents:
        if entity.label_ != "PERSON":
            continue
        start, end = entity.start_char, entity.end_char
        for ending in _POSSESSIVES:  # the possessive is grammar, not part of the name
            if text[start:end].endswith(ending) and end - len(ending) > start:
                end -= len(ending)
                break
        spans.append((start, end))
    return spans

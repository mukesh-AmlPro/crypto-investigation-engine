"""Allegation, charge, settlement and conviction kept apart by fixed rules (roadmap S10.6).

The rules read the words of one headline or release. They say what the text reports, not what is true and not whom it is about: a company
that is named can be the accused, the victim or the one who sues. A text that fits no rule, is a question, or mixes outcomes stays "unclear".
"""
import re

STAGES = {
    "allegation": "Allegation: somebody claims it, or it is being looked into. Nothing is decided.",
    "charge": "Charge or lawsuit: an authority or a person has gone to court. Nothing is decided.",
    "settlement": "Settlement: the case ended by agreement. That is often without admitting anything.",
    "conviction": "Conviction: a guilty verdict or a guilty plea is reported.",
    "cleared": "Dismissed or cleared: the case was dropped, dismissed or lost by the accuser.",
    "unclear": "Unclear: the text does not say which stage was reached. Read the source.",
}
RULE = ("Sorted by fixed words in the headline only. It says what the headline reports, not what is true, and not whether this company is the accused, "
        "the victim or only mentioned. Read the source before you use it.")
_WORDS = {
    "conviction": r"\bconvicted\b|\bfound guilty\b|\bplead(?:s|ed)? guilty\b|\bguilty (?:plea|verdict)\b|\bsentenced\b|\bconviction\b",
    "settlement": r"\bsettle[sd]? (?:\w+ ){0,3}?(?:charges?|case|lawsuit|suit|claims?|allegations?|probe|with|for)\b|\b(?:agrees?|agreed) to (?:pay|settle)\b|\bconsent (?:order|judg(?:e)?ment)\b|\bsettlement (?:with|of|over)\b|\b(?:reach(?:es|ed)|approves?d?) (?:\w+ ){0,2}settlement\b",
    "cleared": r"\bacquitted\b|\b(?:dismiss(?:es|ed)|drops?|dropped|throws? out|threw out|tosse[sd]) (?:\w+ ){0,3}?(?:charges?|case|lawsuit|suit|claims?|complaint)\b|\b(?:charges?|case|lawsuit|suit|claims?|complaint) (?:\w+ ){0,2}?(?:dismissed|dropped|thrown out|tossed)\b|\bcleared of\b|\boverturn(?:s|ed)\b",
    "charge": r"\bcharged (?:with|over|in|by|for)\b|\b(?:charges|files charges against|brings charges)\b(?! (?:fees?|users?|customers?|\d|no |zero |a |an |up |more|less))|\bindict(?:s|ed|ment)\b|\bsue[sd]\b|\blawsuit\b|\bfiles? (?:a )?(?:suit|complaint)\b|\bplead(?:s|ed)? not guilty\b",
    "allegation": r"\balleg(?:es|ed|edly|ation|ations|ing)\b|\baccus(?:es|ed|ation|ations|ing)\b|\bsuspected\b|\binvestigat(?:es|ed|ing|ion|ions)\b|\bprobe[sd]?\b|\bunder scrutiny\b",
}
_HELD = re.compile(r"\b(?:not|never|no|den(?:y|ies|ied)|may|might|could|would|if|until|seeks?|wants?|hopes?|unless|without|avoids?|likely|expected|to be|refuses?|rejects?|after|appeals?)\b(?:\W+\w+){0,2}\W*$", re.I)


def stage(text: str | None) -> str:
    text = " ".join(str(text or "").replace("’", "'").split())
    found, held = set(), False
    for name, pattern in _WORDS.items():
        for m in re.finditer(pattern, text, re.I):
            if name in ("conviction", "settlement", "cleared") and _HELD.search(text[:m.start()]):
                held = True
            else:
                found.add(name)
    ends = found & {"conviction", "settlement", "cleared"}
    if held or len(ends) > 1 or text.endswith("?") or not found:
        return "unclear"
    return ends.pop() if ends else "charge" if "charge" in found else "allegation"

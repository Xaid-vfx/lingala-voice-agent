"""Participation rules and reporting tags. This module makes no provider calls."""

import re
import unicodedata


def normalize(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", text.casefold())
                    if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", plain))


def normalize_interview_transcript(text: str) -> str:
    """Repair word boundaries in a known phrase while keeping every letter."""
    def restore_boundaries(match: re.Match) -> str:
        verb, vaccine, negation = match.groups()
        return " ".join(("".join(verb.split()), vaccine, negation))

    return re.sub(r"\b(na[ \t]*banga[ \t]*ka)[ \t]+(mangwele)[ \t]*(te)\b",
                  restore_boundaries, text, flags=re.IGNORECASE)


YES = {"yes", "yes i am", "oui", "oui je suis majeur", "oui je suis majeure", "iyo", "ee"}
NO = {"no", "no i am not", "non", "te", "non je suis mineur", "non je suis mineure"}
AGREE = {"i agree", "i agree to participate", "i agree to talk with you", "i consent",
         "je suis d accord", "j accepte", "j accepte de participer", "je consens",
         "je veux bien", "d accord", "oui d accord", "nandimi", "nandimi kosolola na yo",
         "nandimi kosolola nayo"}
UNCERTAIN = re.compile(
    r"\b(?:maybe|perhaps|not sure|i don t know|if|peut etre|je ne sais pas|je sais pas|"
    r"pas sur|pas sure|pas vraiment|not really|si|soki|nayebi te|mbala mosusu)\b"
)
# A condition can follow the agreement or even a volunteered age. Do not
# interpret "j'ai seulement 18 ans" as a condition on participation.
CONDITION = re.compile(
    r"\b(?:a (?:la |une )?(?:seule )?condition|sous reserve|tant que|pourvu que|en echange|"
    r"uniquement|seulement (?:avec|sous|dans)|anonym\w*|confidenti\w*|"
    r"(?:nom|identite) (?:reste|soit) privee?|aucune? (?:trace|enregistrement)|"
    r"garanti\w*|secret|discretion|personne ne|sans (?:mon nom|enregistrement)|"
    r"provided|as long as|on condition|only if)\b"
)
CLAUSE_JOINER = r"\b(?:and|but|et|mais|mpe|kasi)\b"
# Strip discourse markers only at the edges. A quoted or third-person request
# in the middle of a story must not acquire the authority of a caller command.
COURTESY = r"(?:please|merci(?! de )(?: beaucoup)?|matondi(?: mingi)?|s il (?:vous|te) plait)"
LEADING = re.compile(
    rf"^(?:(?:{COURTESY}|mbote|yo|io|euh|hm|ah|pardon|desolee?|en fait|en realite|"
    r"finalement|enfin|actually|sorry|ngai) )+"
)
TRAILING = re.compile(rf"(?: (?:{COURTESY}|maintenant|sikoyo|awa|ici|la|now|here))+$")


def clauses(text: str) -> list[str]:
    # Keep reported speech attached to its speaker, even with ASR punctuation.
    text = re.sub(r"\b(dit|disait|demandé|répondu|said|asked)\s*[:,]\s*", r"\1 ", text, flags=re.I)
    return [s for part in re.split(r"[.!?;:\n,]", text) if (s := normalize(part))]


def policy_segments(text: str) -> list[str]:
    parts = []
    for part in clauses(text):
        for segment in re.split(CLAUSE_JOINER, part):
            segment = LEADING.sub("", segment.strip())
            segment = re.sub(r"^na (lingi|ndimi)\b", r"na\1", segment)
            segment = re.sub(r"^to (sukisa|kata)\b", r"to\1", segment)
            if segment:
                parts.append(segment)
    return parts


# Factor requests into speaker, intention, action and object. Negating
# participation withdraws consent. Negating a request to stop does not.
MODAL = r"(?:veux|voudrais|souhaite(?:rais)?|prefere|prefererais|desire)"
INTENT = rf"(?:je {MODAL}|j aimerais|nalingi|i (?:want|would like) to)"
SUBJECT = (
    r"(?:(?:l|la|le|ce|cet|cette|mon|notre|votre|the|this) )?"
    r"(?:entretien|interview|conversation|appel|call|lisolo|enquete|etude|sondage|discussion|recherche)"
    r"(?: de sante| sur (?:la vaccination|les vaccins)| en cours)?"
)
SCOPE = rf"(?:(?:a|au|de|du|pour) )?{SUBJECT}"
PARTICIPATE = (
    rf"(?:(?:participer|continuer|poursuivre|parler|faire partie|prendre part)(?: {SCOPE})?"
    r"|(?:vous )?(?:repondre (?:aux|a vos) questions|donner (?:mes|des) reponses)"
    r"|etre interrogee?"
    r"|kokoba(?: lisolo)?|kosolola(?: na yo| nayo)?|kopesa biyano)"
)
# A withdrawal may specify what was agreed to. Limit the object to research
# participation so withdrawing consent to vaccination doesn't end the call.
CONSENT_OBJECT = (
    rf"(?:mon|le) (?:consentement|accord)"
    rf"(?: (?:a|pour|de) (?:participer|la participation|le reste))?"
    rf"(?: {SCOPE})?(?: que (?:j|je vous) ai donne(?: au debut)?)?"
)
WITHDRAW = re.compile(
    rf"(?:je (?:vous )?retire|je reviens sur|{INTENT} retirer)(?: maintenant)? {CONSENT_OBJECT}"
    rf"|(?:je me retire|{INTENT} me retirer) {SCOPE}"
    rf"|(?:je refuse|{INTENT} refuser) de {PARTICIPATE}"
    rf"|(?:je (?:ne )?{MODAL} (?:pas|plus)|{INTENT} ne (?:pas|plus)|je n accepte (?:pas|plus) de) {PARTICIPATE}"
    rf"|je (?:ne )?{MODAL} (?:pas|plus) que vous (?:gardiez|conserviez|enregistriez|utilisiez)"
    r" (?:mes reponses|mes donnees|cet entretien|cette conversation)"
    rf"|nalingi (?:lisusu )?(?:te {PARTICIPATE}|{PARTICIPATE} (?:lisusu )?te)"
    r"|nandimi(?: kosolola(?: na yo| nayo)?)?(?: lisusu)? te|je ne consens (?:pas|plus)"
    rf"|(?:i withdraw|{INTENT} withdraw) (?:my )?consent"
    r"|i (?:do not|don t) (?:consent|want to (?:participate|continue|talk))(?: anymore)?"
)
POLITE_REQUEST = (
    r"(?:(?:est ce (?:que |qu ))?(?:pouvez vous|pourriez vous|vous pouvez|vous pourriez|"
    r"peux tu|pourrais tu|tu peux|tu pourrais|"
    r"on peut|on pourrait|peut on|pourrait on|nous pouvons|pourrions nous)|"
    r"(?:est ce|serait il) possible de|"
    r"veuillez|merci de|je vous prie de|can we|could we|could you)"
)
END_CALL = re.compile(
    rf"(?:(?:{INTENT}|{POLITE_REQUEST}) )?"
    rf"(?:(?:stop|end|finish|s arreter|arreter|terminer|kosukisa|kotika)(?: {SUBJECT})?"
    rf"|mettre (?:fin|un terme) {SCOPE}|en finir avec {SUBJECT}|en rester|raccrocher|hang up)"
    rf"|(?:(?:{INTENT}|ce serait bien) qu )?on (?:s arrete|arrete|termine)(?: {SUBJECT})?"
    rf"|{INTENT} que nous (?:arretions|terminions)(?: {SUBJECT})?"
    rf"|(?:arrete|arretez|arretons|terminons|terminez|tosukisa|tokata)(?: {SUBJECT})?"
    rf"|mettez fin {SCOPE}|raccrochez|tika|let s (?:stop|finish)"
)
REFUSE = re.compile(
    rf"(?:je refuse|{INTENT} refuser|je n accepte pas|je ne suis pas d accord|"
    r"i (?:do not|don t) (?:agree|consent)|no thanks|non merci)(?: .*)?"
)


def exit_intent(text: str) -> str | None:
    """An explicit withdrawal takes precedence even if a hangup was also requested."""
    result = None
    parts = policy_segments(text)
    # A speech recognizer may insert punctuation between a modal and its
    # object. Also try the whole utterance, still anchored at both ends.
    if len(parts) > 1:
        parts.append(LEADING.sub("", normalize(text)))
    for part in parts:
        # An explanation after a complete request does not change its object.
        request = re.split(r" (?:parce que|car|because) ", part, maxsplit=1)[0]
        request = TRAILING.sub("", re.sub(r"^(?:oui|yes|iyo|non|no|te) ", "", request))
        if WITHDRAW.fullmatch(request):
            return "withdraw"
        if END_CALL.fullmatch(request):
            result = "finish"
    return result


def stop_requested(text: str) -> bool:
    return exit_intent(text) is not None


RESPONSE_PREFIX = re.compile(
    r"^(?:" + "|".join(sorted(YES | AGREE | {"non", "te", "no"}, key=len, reverse=True)) + r") "
)


def consent_answer(text: str) -> str:
    parts = policy_segments(text)
    clean = normalize(text)
    # Look for a veto anywhere before accepting an initial yes. A bare
    # negative here answers the consent question, never a later topic.
    for part in parts:
        response = re.sub(r"^(?:oui|yes|iyo) ", "", part)
        if (response in NO or re.match(r"^(?:no|non|te)\b", response)
                or REFUSE.fullmatch(response) or WITHDRAW.fullmatch(TRAILING.sub("", response))):
            return "declined"
    if (not parts or "?" in text or UNCERTAIN.search(clean) or CONDITION.search(clean)
            or stop_requested(text)
            or re.search(r"\b(?:pas|not|don t|ne veux plus|te)\b", clean)):
        return "unclear"
    # A qualification attached to the agreement needs clarification, even
    # when the remainder of the utterance also contains a plausible age.
    first = next((p for p in parts if p not in {"io", "yo", "euh", "hm", "ah", "mbote"}), "")
    if re.search(r"\b(?:oui|yes|iyo|ee|nandimi|d accord|na yo|nayo|j accepte|i agree) "
                 r"(?:mais|but|kasi)\b", clean):
        return "unclear"
    if first in YES or first in AGREE:
        return "granted"
    if RESPONSE_PREFIX.match(first) and explicit_age(first) is not None:
        return "granted"
    return "unclear"


# Numbers are interpreted as an age only inside a first-person statement,
# or as a short answer to the explicit 18+ question.
SPOKEN_AGES = {
    "seventeen": 17, "eighteen": 18, "twenty five": 25,
    "tukumi bale na mitano": 25,
    "tukumi bale namitano": 25, "zomi": 10,
    "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16,
    "dix sept": 17, "dix huit": 18, "dix neuf": 19,
}
_UNITS = "moko mibale misato minei mitano motoba sambo mwambe libwa".split()
for _n, _word in enumerate(_UNITS, 1):
    _tens = "zomi" if _n == 1 else "tuku " + _word
    SPOKEN_AGES[_tens] = 10 * _n
    for _unit, _suffix in enumerate(_UNITS, 1):
        SPOKEN_AGES[_tens + " na " + _suffix] = 10 * _n + _unit
for _n, _word in enumerate(("vingt", "trente", "quarante", "cinquante", "soixante"), 2):
    SPOKEN_AGES[_word] = 10 * _n
    for _unit, _suffix in enumerate(("et un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf"), 1):
        SPOKEN_AGES[_word + " " + _suffix] = 10 * _n + _unit

# Age phrases can contain ASR commas, for example between "zomi" and
# "na sambo". Collapse spoken numbers before splitting on French "et".
NUMBER = re.compile(r"\b(?:" + "|".join(
    word.replace(" ", r"(?: ;)? ") for word in sorted(SPOKEN_AGES, key=len, reverse=True)
) + r")\b")
AGE_LEAD = (
    r"(?:i am|i m|j ai|je n (?:en )?ai que|je viens d avoir|mon age (?:reel )?est(?: de)?|"
    r"nazali (?:naino )?(?:na mibu|namibu|na))"
)
AGE_PATTERN = re.compile(
    rf"(?P<lead>{AGE_LEAD}) (?:(?:aged|mibu|seulement|a peine|just|only) )?"
    r"(?P<age>\d{1,3})(?: (?P<unit>ans|years old|mibu))?"
)
MINOR = re.compile(
    r"je suis (?:encore )?mineure?|je n ai pas (?:encore )?18 ans|j ai moins de 18 ans|"
    r"i am under 18|i m under 18"
)
QUALIFIED_AGE = re.compile(
    r"\b(?:not|pas|maybe|peut etre|probably|almost|presque|turning|bientot|te|demain|tomorrow|"
    r"lobi|next|prochain|prochaine|later|avant mes \d+ ans|dans .+? (?:jours?|semaines?|mois|ans?)|"
    r"in .+? (?:days?|weeks?|months?|years?))\b"
)
# An elliptical correction ("je veux dire 17") can invalidate a previous
# age. It cannot establish an age on its own during a research question.
REPAIR = (
    r"(?:enfin|euh|pardon|plutot|ou|or|non|te|sorry|actually|en fait|en realite|a vrai dire|"
    r"je (?:me corrige|me reprends|corrige|rectifie|me suis trompee?)|correction|rectification|"
    r"erreur|j ai fait une erreur|desolee?|"
    r"je (?:voulais|veux|dois) (?:dire|preciser)(?: que)?|i meant)"
)
OTHER_AGE = re.compile(r"(?:j en ai |c est )?(?:seulement |plutot )?(\d{1,3})(?: ans| years old| mibu)?")
CORRECTED_NUMBER = re.compile(
    rf"\b\d{{1,3}}(?: (?:ans|years old|mibu))? (?:{REPAIR} )+(?:j ai )?{OTHER_AGE.pattern}"
    r"(?=$| (?:en fait|seulement|aujourd hui|pour le moment|et|mais|kasi|mpe)\b)"
)
REPAIR_PREFIX = re.compile(rf"^(?:{REPAIR} )+")
AGE_SUFFIX = re.compile(r" (?:en fait|en realite|pour le moment|aujourd hui|actuellement|seulement)$")


def age_report(text: str) -> tuple[str, int | None]:
    """Separate no age evidence from a conflicting or qualified self-report."""
    marked = NUMBER.sub(lambda m: str(SPOKEN_AGES[normalize(m[0])]), " ; ".join(clauses(text)))
    # Map both Lingala age nouns only in the parser. Preserve the transcript.
    marked = re.sub(r"\b(na)?mbula\b", r"\1mibu", marked)
    # Keep boundaries between independent claims but join a split preamble.
    marked = re.sub(rf"\b({AGE_LEAD}) ; (?=\d)", r"\1 ", marked)
    marked = re.sub(r"\bans et demi\b", "ans", marked)
    clean = marked.replace(" ; ", " ")
    qualified = QUALIFIED_AGE.search(clean) or UNCERTAIN.search(clean) or CORRECTED_NUMBER.search(clean)
    candidates, alternatives = set(), set()
    segments = policy_segments(marked)
    for part in segments:
        part = AGE_SUFFIX.sub("", REPAIR_PREFIX.sub("", RESPONSE_PREFIX.sub("", part)))
        if MINOR.fullmatch(part):
            return "under_18", None
        match = AGE_PATTERN.fullmatch(part)
        if qualified:
            # Don't reopen screening for an unrelated count ("I have two
            # children, but ..."). A date can follow an age without a comma.
            lead = AGE_PATTERN.match(part)
            if lead and (match or lead["unit"] or "mibu" in lead["lead"]):
                return "unclear", None
        if match:
            if match["lead"] == "nazali na" and not match["unit"]:
                continue  # "nazali na" can also introduce a count of objects.
            candidates.add(int(match["age"]))
        elif other := OTHER_AGE.fullmatch(part):
            alternatives.add(int(other[1]))
    if not candidates:
        return "absent", None
    if len(candidates | alternatives) != 1:
        return "unclear", None
    value = candidates.pop()
    if value > 120:
        return "unclear", None
    if value >= 18 and any(s.split()[0] in NO for s in segments):
        return "unclear", None
    return ("under_18" if value < 18 else "adult"), value


def explicit_age(text: str) -> int | None:
    return age_report(text)[1]


def age_answer(text: str) -> str:
    status, _ = age_report(text)
    if status != "absent":
        return status
    clean = normalize(text)
    if clean in NO:
        return "under_18"
    if clean in YES:
        return "adult"
    age = int(clean) if clean.isdecimal() and len(clean) <= 3 else SPOKEN_AGES.get(clean)
    if age is not None and age <= 120:
        return "adult" if age >= 18 else "under_18"
    return "unclear"


def is_greeting(text: str) -> bool:
    return normalize(text) in {"mbote", "hello", "bonjour", "salut", "hi"}


TIME_BARRIER_CUES = ("kozanga ntango", "kozanga tango", "nazangi ntango",
                     "manque de temps", "pas le temps", "lack of time", "no time")
TRANSPORT_CUES = ("bus", "babus", "taxi", "transport")
CARE_SITE_CUES = ("lopitalo", "hospital", "clinique", "centre de sante", "health center")

# Reporting only. These mentions never select questions or modify LLM context.
TOPIC_CUES = {
    "perceptions": ("effets secondaires", "side effects", "nabangaka", "na bangaka",
                    "kobanga", "makanisi", "peur", "aiguilles", "utile"),
    "experiences": ("fievre", "fever", "mal au bras", "ndeko na ngai", "ezalindeko",
                    "my sibling", "mon frere", "ma soeur", "ma sœur", "ma tante"),
    "trust": ("motema", "confiance", "infirmier", "infirmiers", "infirmiere", "nurses", "trust"),
    "access": ("mosika", "distance", "loin", "cher", "cout", "ferme", "horaires",
               "opening hours", *TRANSPORT_CUES, *CARE_SITE_CUES, *TIME_BARRIER_CUES),
}

def mentions(text: str, cues: tuple[str, ...]) -> bool:
    clean = f" {normalize(text)} "
    return any(f" {cue} " in clean for cue in cues)


def topic_evidence(text: str) -> dict[str, str]:
    normalized = normalize_interview_transcript(text)
    return {topic: text for topic, cues in TOPIC_CUES.items() if mentions(normalized, cues)}

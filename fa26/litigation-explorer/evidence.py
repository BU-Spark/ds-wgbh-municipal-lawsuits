import re
import unicodedata

TOPICS = {
    "Racial discrimination": (
        r"racial discriminat|race discriminat|discriminat\w* (?:because of|based on|on the basis of) race|racial profiling",
        r"racial bias|racial harassment|racist",
    ),
    "Sex and gender discrimination": (
        r"sex discriminat|gender discriminat|discriminat\w* (?:based on|because of) (?:sex|gender)",
        r"title vii|sex-based",
    ),
    "Sexual harassment": (
        r"sexual harassment|sexually harass|unwelcome sexual",
        r"hostile work environment.{0,80}sex",
    ),
    "Disability discrimination": (
        r"disability discriminat|discriminat\w* (?:based on|because of) disability",
        r"americans with disabilities act|reasonable accommodation",
    ),
    "Age discrimination": (
        r"age discriminat|discriminat\w* (?:based on|because of) age",
        r"ageism",
    ),
    "Religious discrimination": (
        r"religious discriminat|discriminat\w* (?:based on|because of) religion",
        r"religious accommodation",
    ),
    "National origin discrimination": (
        r"national origin discriminat|discriminat\w* (?:based on|because of) national origin",
        r"xenophob",
    ),
    "Sexual orientation discrimination": (
        r"sexual orientation discriminat|discriminat\w* (?:based on|because of) sexual orientation",
        r"homophob",
    ),
    "Discrimination, unspecified basis": (
        r"\bdiscriminat\w*",
        r"chapter 151b|ch\.?\s*151b",
    ),
    "Employment discrimination": (
        r"employment discriminat|workplace discriminat",
        r"chapter 151b|title vii",
    ),
    "Wrongful termination": (
        r"wrongful terminat|wrongful discharge|unlawfully (?:fired|terminated)",
        r"terminat\w* employment|fired from (?:his|her|their) job",
    ),
    "Retaliation": (r"\bretaliat\w*", r"protected activity.{0,80}adverse action"),
    "Workplace harassment": (
        r"workplace harassment|hostile work environment",
        r"harassment.{0,80}employ",
    ),
    "Wage and compensation disputes": (
        r"unpaid wages|wage act|overtime pay|back pay",
        r"compensation dispute|salary dispute",
    ),
    "Labor union disputes": (
        r"labor union|union grievanc|union represent",
        r"collective bargaining",
    ),
    "Collective bargaining": (r"collective bargaining", r"labor agreement"),
    "Workplace discipline": (
        r"disciplinary action|employee discipline|suspend\w* without pay",
        r"fitness for duty",
    ),
    "Failure to promote": (
        r"failure to promote|denied promotion|nonpromotion",
        r"promotional exam",
    ),
    "Excessive force": (
        r"excessive force|police brutality|unreasonable force",
        r"force during (?:an? )?arrest|officer.{0,70}assault",
    ),
    "Wrongful arrest": (
        r"false arrest|wrongful arrest|unlawful arrest",
        r"arrest without probable cause",
    ),
    "False imprisonment": (
        r"false imprisonment|unlawful detention",
        r"wrongfully detained",
    ),
    "Police misconduct": (
        r"police misconduct|officer misconduct",
        r"excessive force|false arrest|unlawful search",
    ),
    "Malicious prosecution": (
        r"malicious prosecution",
        r"prosecut\w* without probable cause",
    ),
    "Civil rights violations": (
        r"civil rights violation|deprivation of civil rights",
        r"42 u\.?s\.?c\.?\s*1983|constitutional rights",
    ),
    "Due process": (
        r"due process violation|depriv\w* of due process",
        r"procedural due process|substantive due process",
    ),
    "First Amendment and free speech": (
        r"first amendment|free speech violation|freedom of speech",
        r"protected speech",
    ),
    "Search and seizure": (
        r"unlawful search|illegal search|unreasonable seizure",
        r"search warrant|fourth amendment",
    ),
    "Special education": (
        r"denial of special education|special education services|\biep\b.{0,70}(?:deni|fail)|\bidea\b.{0,70}(?:violat|services)",
        r"special education|individualized education program",
    ),
    "Denial of educational services": (
        r"denied educational services|failure to provide educational services",
        r"educational services",
    ),
    "Student discrimination": (
        r"student discriminat|discriminat\w* against (?:a |the )?student",
        r"school discriminat",
    ),
    "School discipline": (
        r"student suspension|school discipline|student expulsion",
        r"disciplinary hearing.{0,70}student",
    ),
    "School employment disputes": (
        r"teacher.{0,60}(?:terminat|discriminat)|school employee.{0,60}(?:terminat|discriminat)",
        r"teacher employment",
    ),
    "Education disability accommodations": (
        r"school.{0,60}reasonable accommodation|student.{0,60}disability accommodation",
        r"504 plan",
    ),
    "Zoning disputes": (
        r"zoning bylaw|zoning board|zoning dispute",
        r"nonconforming (?:use|lot)",
    ),
    "Building permits": (
        r"building permit.{0,80}(?:deni|refus|reject|appeal)|deni\w*.{0,80}building permit",
        r"building permit",
    ),
    "Special permits": (
        r"special permit.{0,80}(?:deni|appeal|grant|require)",
        r"special permit",
    ),
    "Land use": (r"land use dispute|land use regulation", r"zoning|special permit"),
    "Property disputes": (
        r"property dispute|property rights",
        r"quiet title|adverse possession",
    ),
    "Eminent domain": (
        r"eminent domain|taking by eminent domain",
        r"condemnation proceeding",
    ),
    "Housing discrimination": (
        r"housing discriminat|fair housing act",
        r"discriminat\w*.{0,70}housing",
    ),
    "Public housing": (r"public housing|housing authority", r"section 8"),
    "Environmental disputes": (
        r"environmental violation|environmental contamination",
        r"wetlands protection|conservation commission",
    ),
    "Public records": (
        r"public records (?:request|law|case)|failure to (?:produce|disclose) (?:public )?records",
        r"public records",
    ),
    "Open meeting law": (
        r"open meeting law|open meeting violation",
        r"public meeting notice",
    ),
    "Government transparency": (
        r"government transparency|municipal transparency",
        r"public records|open meeting law",
    ),
    "Municipal corruption allegations": (
        r"corruption|bribery|kickback",
        r"conflict of interest",
    ),
    "Procurement disputes": (
        r"procurement dispute|public bidding violation",
        r"bid protest|competitive bidding",
    ),
    "Municipal administrative decisions": (
        r"administrative decision|board decision.{0,70}appeal",
        r"administrative appeal",
    ),
    "Personal injury": (r"personal injury|bodily injury", r"slip and fall"),
    "Negligence": (r"\bnegligen\w*", r"duty of care"),
    "Property damage": (r"property damage", r"damage to property"),
    "Contract disputes": (
        r"breach of contract|contract dispute",
        r"contractual obligation",
    ),
    "Tax disputes": (r"tax abatement|tax dispute|tax lien", r"property tax"),
    "Municipal finance disputes": (
        r"municipal finance dispute|municipal debt",
        r"public funds",
    ),
    "Infrastructure and public works": (
        r"public works|road construction|sewer construction",
        r"infrastructure",
    ),
}
GROUPS = {
    "Discrimination": list(TOPICS)[:9],
    "Employment and labor": list(TOPICS)[9:18],
    "Police and civil rights": list(TOPICS)[18:27],
    "Education": list(TOPICS)[27:33],
    "Land, development, and housing": list(TOPICS)[33:42],
    "Government accountability": list(TOPICS)[42:48],
    "Other municipal litigation": list(TOPICS)[48:],
}
RULES = {
    k: tuple(re.compile(p, re.I) for p in patterns) for k, patterns in TOPICS.items()
}
PROCEDURAL = re.compile(
    r"^(?:attorney appearance|appearance of counsel|tracking order|notice of (?:hearing|appearance)|certificate of service|return of service|service (?:made|returned)|answer\s*&\s*jury demand|scheduling (?:order|conference)|administrative notice)",
    re.I,
)
CONTEXTUAL = re.compile(
    r"prior bad acts|prior discipline|comparator evidence|unrelated (?:case|lawsuit)|citing (?:the )?case",
    re.I,
)
OUTCOMES = {
    "summary judgment": r"(?:motion for summary judgment.{0,100}(?:allowed|granted)|summary judgment (?:entered|for|granted))",
    "judgment after trial": r"(?:judgment after (?:jury waived )?trial|following trial.{0,80}judgment|decision after trial)",
    "default judgment": r"default judgment (?:entered|granted)|judgment by default",
    "judgment on the pleadings": r"judgment on the pleadings.{0,80}(?:allowed|granted|entered)",
    "judgment following motion to dismiss": r"motion to dismiss.{0,100}(?:allowed|granted)|dismissal (?:allowed|granted)",
    "voluntary dismissal": r"voluntary dismissal|notice of dismissal",
    "stipulated dismissal": r"stipulat\w* (?:of )?dismissal",
    "dismissal with prejudice": r"dismiss\w* with prejudice",
    "dismissal without prejudice": r"dismiss\w* without prejudice",
    "agreement for judgment": r"agreement for judgment",
    "settlement": r"settlement (?:agreement|reached|approved)|case (?:has )?settled",
    "partial judgment": r"partial (?:summary )?judgment",
    "amended judgment": r"amended judgment",
    "appeal": r"notice of appeal|appeal filed",
    "satisfaction of judgment": r"satisfaction of judgment|judgment satisfied",
}
OUTCOME_RULES = {k: re.compile(v, re.I) for k, v in OUTCOMES.items()}


def normalize(text):
    text = unicodedata.normalize("NFKC", text or "")
    if "\\u" in text:
        text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
    text = re.sub(r"^(?:docket text|entry|action)\s*:\s*", "", text, flags=re.I)
    text = re.sub(r"^(.{8,100}?)\s+\1(?=\s|$)", r"\1", text, flags=re.I)
    return " ".join(text.split())


def topic_matches(text, source="docket", selected=None):
    if source == "case metadata":
        return []
    result = []
    contextual = bool(CONTEXTUAL.search(text) or PROCEDURAL.search(text))
    for topic in RULES if selected is None else selected:
        patterns = RULES[topic]
        for tier, pattern in enumerate(patterns, 1):
            match = pattern.search(text)
            if match:
                result.append((topic, 3 if contextual else tier, match.group()))
                break
    return result


QUERY_ALIASES = {
    "Racial discrimination": r"\b(?:their|his|her) race\b|racially motivated",
    "Wrongful termination": r"\b(?:fired|termination|terminated|dismissed from (?:her|his|their) job)\b",
    "Retaliation": r"\bretaliated\b",
    "Wage and compensation disputes": r"unpaid overtime",
    "Search and seizure": r"unlawfully searched",
    "Due process": r"without due process",
    "Failure to promote": r"denied promotion",
}
LEXICAL_PHRASES = {
    "Racial discrimination": (
        "racial discrimination",
        "race discrimination",
        "racial bias",
    ),
    "Wrongful termination": (
        "wrongful termination",
        "wrongful discharge",
        "termination of employment",
    ),
    "Sexual harassment": ("sexual harassment", "sexually harassed", "unwelcome sexual"),
    "Excessive force": ("excessive force", "unreasonable force", "police brutality"),
    "Special education": (
        "special education",
        "individualized education program",
        "free appropriate public education",
    ),
    "Public records": ("public records", "public records law"),
    "Building permits": ("building permit",),
}
CONTEXT_RULES = {
    "Employment": r"\bemploy\w*\b|\bworkplace\b|\bchief of police\b|\bfirefighter\b",
    "Supervisor named as alleged actor": (
        r"(?:sexual harassment|sexually harass\w*|harassed).{0,35}\bby (?:an? |the |(?:her|his|their) )?"
        r"(?:(?:direct|former|immediate) )?(?:supervisor|manager|boss)\b|"
        r"\b(?:supervisor|manager|boss)\s+(?:allegedly\s+)?(?:sexually harass\w*|harassed)\b"
    ),
    "Law enforcement": r"\bpolice\b|\bofficers?\b|\b(?:arresting|arrest)\b",
    "Arrest or detention": r"\barrest\w*\b|\bdetain\w*\b|\bdetention\b|\bfalse imprisonment\b",
    "Student or school": r"\bstudents?\b|\bschool\b|\bpupils?\b|\bparents?\b",
    "Municipal involvement": r"\b(?:municipal\w*|city|town|public health commission)\b",
}
QUERY_CONTEXT = {
    **CONTEXT_RULES,
    "Supervisor named as alleged actor": r"\b(?:supervisor|manager|boss)\b",
    "Law enforcement": r"\bpolice\b|\bofficers?\b",
    "Municipal involvement": r"\b(?:municipal\w*|city|town)\b",
}
ACTIONS = {
    "Special education": (
        "Dispute over provision of services",
        r"deni\w*|denial|fail\w* to provide|depriv\w*|refus\w*",
        r"(?:depriv\w*|deni\w*|denial|fail\w* to provide).{0,100}(?:special education|educational services|free appropriate public education|\biep\b|individualized education)|(?:\biep\b|educational services).{0,70}(?:denied|not provided)",
    ),
    "Building permits": (
        "Refusal or denial of a building permit",
        r"deni\w*|denial|refus\w*|reject\w*",
        r"(?:deni\w*|denial|refus\w*|reject\w*|(?:shall|ordered to) (?:forthwith )?issue).{0,110}building permits?|building permit.{0,70}(?:denied|refused|rejected)",
    ),
    "Public records": (
        "Disclosure or compliance dispute",
        r"fail\w*|refus\w*|deni\w*|withheld",
        r"(?:fail\w* to|refus\w* to|must|ordered|comply with|withheld|denial).{0,120}(?:produc\w*|disclos\w*|public[- ]records)|public[- ]records.{0,90}(?:withheld|denied|not produced)",
    ),
}
OTHER_CASE = re.compile(
    r"unrelated (?:cases?|lawsuits?|incidents?)|other (?:cases|lawsuits|incidents)|comparator|prior bad acts|"
    r"citing (?:the )?case|motion in limine.{0,140}(?:preclude|exclude).{0,100}(?:prior|alleged instances|other)",
    re.I,
)
ALLEGATION = re.compile(
    r"complaint.{0,130}(?:alleg|assert|claim)|alleg(?:es|ed|ing|ations?)\b|"
    r"leave.{0,110}(?:amend|file).{0,100}complaint|verified (?:civil )?complaint",
    re.I,
)
JUDICIAL = re.compile(
    r"\b(?:court (?:orders|rules|finds|declares)|it is (?:hereby )?ordered|judgment after|"
    r"directed verdict.{0,180}(?:allowed|granted)|injunction issued|judgment (?:entered|for|on)|court hereby orders|"
    r"decision and order|rulings and order|judgment(?=[.:]))\b",
    re.I,
)
PARTY = re.compile(
    r"\b(?:motion|memorandum|appeal|argument|claim|jury instructions|opposition)\b",
    re.I,
)


def interpret(query):
    issues = [
        topic
        for topic, patterns in RULES.items()
        if patterns[0].search(query)
        or query.casefold() == topic.casefold()
        or (topic in QUERY_ALIASES and re.search(QUERY_ALIASES[topic], query, re.I))
    ]
    for topic in ("Special education", "Building permits", "Public records"):
        if topic not in issues and re.search(
            rf"\b{topic.lower().rstrip('s')}s?\b", query, re.I
        ):
            issues.append(topic)
    if len(issues) > 1:
        issues = [
            issue for issue in issues if issue != "Discrimination, unspecified basis"
        ]
    if "Excessive force" in issues and "Wrongful arrest" not in issues:
        issues = [issue for issue in issues if issue != "Police misconduct"]
    essential = issues + [
        action[0]
        for issue, action in ACTIONS.items()
        if issue in issues and re.search(action[1], query, re.I)
    ]
    optional = [
        name
        for name, pattern in QUERY_CONTEXT.items()
        if re.search(pattern, query, re.I)
    ]
    for name, issue in (
        ("Arrest or detention", "Excessive force"),
        ("Employment", "Sexual harassment"),
        ("Supervisor named as alleged actor", "Sexual harassment"),
    ):
        if issue in issues and name in optional:
            essential.append(name)
            optional.remove(name)
    return {"issues": issues, "essential": essential, "optional": optional}


def assess_passage(intent, passage):
    text = normalize(passage["text"])
    issues = set(intent["issues"])
    selected = issues | (
        {"Special permits", "Zoning disputes"}
        if "Building permits" in issues
        else set()
    )
    topics = {
        name: tier for name, tier, _ in topic_matches(text, passage["source"], selected)
    }
    supported = {name for name in issues if topics.get(name, 3) <= 2}
    for issue, (name, _, pattern) in ACTIONS.items():
        if issue in issues and re.search(pattern, text, re.I):
            supported.update((issue, name))
    if "Special education" in supported and topics.get("Special education", 3) > 1:
        if not re.search(
            r"individualized education program|free appropriate public education|\biep\b|"
            r"special education (?:services|placement|program|evaluation)",
            text,
            re.I,
        ):
            supported.remove("Special education")
    if "Wrongful termination" in issues and re.search(
        r"terminat\w* (?:of |(?:his|her|their) )?employment|employment was terminated|"
        r"\b(?:fired|discharged) from (?:his|her|their) (?:job|position)",
        text,
        re.I,
    ):
        supported.add("Wrongful termination")
    supported.update(
        name
        for name in intent["essential"] + intent["optional"]
        if name in CONTEXT_RULES and re.search(CONTEXT_RULES[name], text, re.I)
    )
    substantive = supported.intersection(issues)
    contextual = bool(
        issues.intersection(topics)
        or (
            "Building permits" in issues
            and {"Special permits", "Zoning disputes"}.intersection(topics)
        )
    )
    nonparty_allegation = "Sexual harassment" in issues and re.search(
        r"claims? (?:for|of) defamation.{0,750}(?:not a party|nonparty)|"
        r"nonparty.{0,900}claims? (?:for|of) defamation",
        text,
        re.I,
    )
    if OTHER_CASE.search(text) or nonparty_allegation:
        kind = "Reference to another case or incident"
    elif passage.get("procedural") or PROCEDURAL.search(text):
        kind = "Procedural mention"
    elif passage["source"] == "case metadata":
        kind = "Contextual or institutional reference"
    elif ALLEGATION.search(text) and (
        not JUDICIAL.search(text)
        or re.search(r"leave.{0,110}(?:amend|file).{0,100}complaint", text, re.I)
    ):
        kind = "Direct allegation"
    elif JUDICIAL.search(text):
        kind = "Judicial finding or substantive order"
    elif PARTY.search(text):
        kind = "Party assertion"
    elif substantive:
        kind = (
            "Party assertion"
            if re.search(r"\b(?:plaintiff|defendant) contends\b", text, re.I)
            else "Unattributed docket description"
        )
    elif contextual:
        kind = "Contextual or institutional reference"
    else:
        kind = "Insufficient evidence"
    if intent["issues"] and not substantive and kind in SUBSTANTIVE:
        kind = (
            "Contextual or institutional reference"
            if contextual
            else "Insufficient evidence"
        )
    return (
        kind,
        supported if kind in SUBSTANTIVE else set(),
        contextual or bool(substantive),
        topics,
    )


SUBSTANTIVE = {
    "Direct allegation",
    "Judicial finding or substantive order",
    "Party assertion",
    "Unattributed docket description",
}


def assess(intent, passages):
    essential = set(intent["essential"])
    issues = set(intent["issues"])
    supported = set()
    qualifying = []
    contextual = False
    alternative = False
    for passage in passages:
        kind, concepts, is_context, topics = assess_passage(intent, passage)
        passage["evidence_kind"] = kind
        passage["supported_concepts"] = sorted(concepts)
        if concepts.intersection(issues):
            qualifying.append((passage, concepts))
            supported.update(concepts)
        contextual |= is_context
        alternative |= (
            "Building permits" in issues
            and kind
            not in {"Procedural mention", "Reference to another case or incident"}
            and (
                topics.get("Special permits") == 1
                or (
                    topics.get("Zoning disputes") == 1
                    and re.search(
                        r"\b(?:upheld|overturned|invalidated|nonconforming use|court rules)\b",
                        passage["text"],
                        re.I,
                    )
                    is not None
                )
            )
        )
    # Only join entries that share a substantive issue and a dated docket event.
    linked = []
    for passage, concepts in qualifying:
        combined = set(concepts)
        for other, other_concepts in qualifying:
            if (
                passage.get("date")
                and passage.get("date") == other.get("date")
                and concepts & other_concepts & issues
            ):
                combined.update(other_concepts)
        linked.append(combined)
    if not issues:
        category = "unassessed" if passages else "insufficient"
    elif any(essential <= concepts for concepts in linked):
        category = "strong"
    elif qualifying:
        category = "related" if issues <= supported else "broad"
    elif alternative:
        category = "related"
    elif contextual:
        category = "broad"
    else:
        category = "insufficient"
    return {
        "category": category,
        "supported": sorted(supported),
        "unsupported": sorted((essential | set(intent["optional"])) - supported),
        "linked_essential": any(essential <= concepts for concepts in linked),
    }


def relevance(query, passages):
    return assess(interpret(query), passages)["category"]

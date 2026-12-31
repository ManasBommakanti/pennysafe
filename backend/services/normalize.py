"""Turn raw bank descriptions into readable payee names.

Bank descriptions look like "SQ *BLUE BOTTLE COFFE 1234 OAKLAND CA" or
"ORIG CO NAME:GS BANK USA ORIG ID:123 DESC DATE:...". This module makes a
best-effort clean name ("Blue Bottle Coffe"). Anything it gets wrong can be
fixed by a payee-rename rule, which runs after this step.
"""
import re

# Known brands: first regex that matches the raw (upper-cased) description wins.
BRANDS = [
    (r"CHASE CREDIT CRD|PAYMENT TO CHASE CARD", "Chase Card Payment"),
    (r"PAYMENT THANK YOU|AUTOMATIC PAYMENT|AUTOPAY PYMT|MOBILE PYMT|PAYMENT RECEIVED", "Card Payment Received"),
    (r"CAPITAL ONE.*(PMT|PYMT|PAYMENT)|CRCARDPMT", "Capital One Card Payment"),
    (r"BILT.*(PMT|PAYMENT)|CARDLESS", "Bilt Card Payment"),
    (r"CITI ?CARD|CITI AUTOPAY|CITIBANK.*(PMT|PAYMENT)", "Citi Card Payment"),
    (r"DISCOVER.*(E-?PAYMENT|PMT|PAYMENT)", "Discover Card Payment"),
    (r"APPLECARD|APPLE CARD.*PAYMENT", "Apple Card Payment"),
    (r"WF CREDIT CARD|WELLS FARGO CARD|WELLS FARGO.*(AUTO ?PAY|PAYMENT)", "Wells Fargo Card Payment"),
    (r"BARCLAYCARD|BARCLAYS.*(PMT|PAYMENT)", "Barclays Card Payment"),
    (r"SYNCHRONY|\bSYNCB\b", "Synchrony Card Payment"),
    (r"U\.?S\.? BANK.*(PMT|PAYMENT)", "U.S. Bank Card Payment"),
    (r"AMERICAN EXPRESS.*(PMT|PAYMENT)|AMEX EPAYMENT", "Amex Card Payment"),
    (r"BANK OF AMERICA CREDIT CARD|BK OF AMER.*(VISA|MC|CRD)", "Bank of America Card Payment"),
    (r"PAYMENT - THANK YOU|BA ELECTRONIC PAYMENT", "Card Payment Received"),
    (r"UBER\s*\*?\s*EATS|UBEREATS", "Uber Eats"),
    (r"\bUBER\b", "Uber"),
    (r"\bLYFT\b", "Lyft"),
    (r"AMAZON PRIME|PRIME VIDEO|AMZN PRIME", "Amazon Prime"),
    (r"AMAZON FRESH|AMZN FRESH", "Amazon Fresh"),
    (r"WHOLE ?FOODS|WHOLEFDS|WFM\b", "Whole Foods"),
    (r"AMZN|AMAZON", "Amazon"),
    (r"APPLE CASH", "Apple Cash"),
    (r"APPLE\.COM|APPLE STORE|APL\*", "Apple"),
    (r"GOOGLE\s*\*\s*YOUTUBE|YOUTUBE", "YouTube"),
    (r"GOOGLE\s*\*\s*FI\b|GOOGLE FI\b", "Google Fi"),
    (r"NETFLIX", "Netflix"),
    (r"SPOTIFY", "Spotify"),
    (r"HULU", "Hulu"),
    (r"DISNEY ?PLUS|DISNEYPLUS", "Disney+"),
    (r"OPENAI|CHATGPT", "OpenAI"),
    (r"ANTHROPIC|CLAUDE\.AI", "Anthropic"),
    (r"DOORDASH|\bDD \*", "DoorDash"),
    (r"GRUBHUB", "Grubhub"),
    (r"INSTACART", "Instacart"),
    (r"TRADER JOE", "Trader Joe's"),
    (r"COSTCO", "Costco"),
    (r"WAL-?MART|WM SUPERCENTER", "Walmart"),
    (r"\bTARGET\b", "Target"),
    (r"STARBUCKS", "Starbucks"),
    (r"DUNKIN", "Dunkin'"),
    (r"MCDONALD", "McDonald's"),
    (r"CHIPOTLE", "Chipotle"),
    (r"CHICK-FIL-A|CHICKFILA", "Chick-fil-A"),
    (r"SWEETGREEN", "Sweetgreen"),
    (r"VENMO\s+PURCHASE", "Venmo Purchase"),
    (r"VENMO", "Venmo"),
    (r"ZELLE", "Zelle"),
    (r"CASH APP|SQUARE CASH", "Cash App"),
    (r"PAYPAL", "PayPal"),
    (r"\bCVS\b", "CVS"),
    (r"WALGREENS", "Walgreens"),
    (r"\bSHELL\b", "Shell"),
    (r"CHEVRON", "Chevron"),
    (r"EXXON", "Exxon"),
    (r"T-MOBILE|TMOBILE", "T-Mobile"),
    (r"VERIZON", "Verizon"),
    (r"\bAT&T\b|\bATT\*", "AT&T"),
    (r"COMCAST|XFINITY", "Xfinity"),
    (r"GS BANK|GOLDMAN SACHS|MARCUS", "Marcus (Goldman Sachs)"),
    (r"ALLY BANK|ALLY FINANCIAL", "Ally Bank"),
    (r"\bSOFI\b", "SoFi"),
    (r"DISCOVER BANK", "Discover Bank"),
    (r"AMERICAN EXPRESS NATIONAL BANK|AMEX SAVINGS|AMEX HYSA", "American Express Savings"),
    (r"CIT BANK", "CIT Bank"),
    (r"SYNCHRONY BANK", "Synchrony Bank"),
    (r"CON ?ED\b", "Con Edison"),
    (r"BILT", "Bilt"),
    (r"FID BKG|FIDELITY|NETBENEFITS", "Fidelity"),
    (r"VANGUARD", "Vanguard"),
    (r"SCHWAB", "Charles Schwab"),
    (r"ROBINHOOD", "Robinhood"),
    (r"E\*?TRADE", "E*TRADE"),
    (r"WEALTHFRONT", "Wealthfront"),
    (r"BETTERMENT", "Betterment"),
    (r"EMPOWER RETIREMENT|EMPOWER RET", "Empower"),
    (r"AIRBNB", "Airbnb"),
    (r"SOUTHWEST AIR|SOUTHWES ", "Southwest Airlines"),
    (r"DELTA AIR", "Delta Air Lines"),
    (r"UNITED AIR|UNITED \d{6,}", "United Airlines"),
    (r"AMERICAN AIR|AA\.COM", "American Airlines"),
    (r"JETBLUE", "JetBlue"),
    (r"HOME DEPOT", "Home Depot"),
    (r"LOWE'?S\b", "Lowe's"),
    (r"BEST BUY|BESTBUY", "Best Buy"),
    (r"\bIKEA\b", "IKEA"),
    (r"TICKETMASTER", "Ticketmaster"),
    (r"STEAM ?GAMES|STEAMPOWERED", "Steam"),
    (r"PLANET FITNESS", "Planet Fitness"),
]
_BRANDS = [(re.compile(p), name) for p, name in BRANDS]

# Card-processor prefixes that hide the real merchant.
_PREFIXES = re.compile(
    r"^(APLPAY|APPLE PAY|SQ ?\*|TST ?\*|SP ?\*|PY ?\*|PP ?\*|PAYPAL ?\*|CKE ?\*|BT ?\*|IC ?\*|"
    r"POS (DEBIT|PURCHASE)?|DEBIT CARD PURCHASE|CHECKCARD \d{4}|RECURRING PAYMENT( AUTHORIZED ON \d\d/\d\d)?|"
    r"PURCHASE AUTHORIZED ON \d\d/\d\d|PURCHASE( RETURN)?|ACH (DEBIT|CREDIT)|ONLINE TRANSFER (TO|FROM))\s*",
)
_NOISE = [
    re.compile(r"\b(WEB|PPD|CCD|TEL) ID:?\s*\S+"),
    re.compile(r"\bID:\s*\S+"),
    re.compile(r"\bCONF#?\s*\S+"),
    re.compile(r"https?://\S+|WWW\.\S+"),
    re.compile(r"\b\S+\.(COM|NET|ORG|IO|CO)\b(/\S*)?"),
    re.compile(r"\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}"),   # phone numbers
    re.compile(r"\b\d{1,2}/\d{1,2}(/\d{2,4})?\b"),      # dates
    re.compile(r"#\s*\S+"),
    re.compile(r"\*\S*"),
]
_STATES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM "
    "NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)
# Common US cities/boroughs that banks append after the merchant name.
_CITIES = sorted((tuple(c.split()) for c in """
NEW YORK|BROOKLYN|QUEENS|BRONX|STATEN ISLAND|MANHATTAN|LONG ISLAND CITY|JERSEY CITY|HOBOKEN|NEWARK|
LOS ANGELES|SAN FRANCISCO|SAN JOSE|SAN DIEGO|OAKLAND|BERKELEY|PALO ALTO|MOUNTAIN VIEW|SUNNYVALE|SANTA CLARA|
SACRAMENTO|FREMONT|IRVINE|SANTA MONICA|PASADENA|LONG BEACH|CHICAGO|EVANSTON|HOUSTON|DALLAS|AUSTIN|SAN ANTONIO|
FORT WORTH|PLANO|PHOENIX|SCOTTSDALE|TEMPE|PHILADELPHIA|PITTSBURGH|BOSTON|CAMBRIDGE|SOMERVILLE|SEATTLE|BELLEVUE|
REDMOND|PORTLAND|DENVER|BOULDER|ATLANTA|MIAMI|MIAMI BEACH|ORLANDO|TAMPA|JACKSONVILLE|CHARLOTTE|RALEIGH|DURHAM|
NASHVILLE|WASHINGTON|ARLINGTON|ALEXANDRIA|BALTIMORE|DETROIT|ANN ARBOR|MINNEAPOLIS|ST PAUL|SAINT PAUL|ST LOUIS|
KANSAS CITY|COLUMBUS|CLEVELAND|CINCINNATI|INDIANAPOLIS|MILWAUKEE|MADISON|LAS VEGAS|SALT LAKE CITY|ALBUQUERQUE|
NEW ORLEANS|HONOLULU|ANCHORAGE|RICHMOND|LOUISVILLE|MEMPHIS|OKLAHOMA CITY|TUCSON|EL PASO|BUFFALO|ROCHESTER|
PROVIDENCE|HARTFORD|STAMFORD|WHITE PLAINS|YONKERS|PRINCETON|EDISON|HOUSTON TX|NEW HAVEN|ITHACA|SAVANNAH|
CHARLESTON|SPOKANE|TACOMA|RENO|BOISE|DES MOINES|OMAHA|NEWPORT BEACH|SANTA BARBARA|SAN MATEO|REDWOOD CITY|
MENLO PARK|CUPERTINO|DALY CITY|SOUTH SAN FRAN|EMERYVILLE|WALNUT CREEK|HOUSTON|TOWSON|BETHESDA|SILVER SPRING|
MCLEAN|HERNDON|RESTON|FAIRFAX|ALPHARETTA|DECATUR|MARIETTA|FRISCO|IRVING|ROUND ROCK|KATY|SUGAR LAND|THE WOODLANDS
""".replace("\n", "").split("|") if c.strip()), key=len, reverse=True)

_KEEP_UPPER = {"ATM", "CVS", "USA", "US", "BP", "AMC", "IKEA", "HBO", "LLC", "NYC", "ATT", "UPS", "USPS", "DMV", "IRS", "TJ", "KFC", "HEB"}
_SMALL = {"of", "and", "the", "to", "for", "at", "in", "on", "a"}


# Bank descriptions run to a couple hundred characters. The cap keeps a crafted file from making the patterns below slow.
MAX_DESCRIPTION = 1000
_ACH_NEXT_FIELD = re.compile(r"\s(?:ORIG ID|DESC DATE|CO ENTRY)")
_PEER = re.compile(r"(ZELLE|VENMO) (?:PAYMENT )?(TO|FROM) (.+)")
_REFERENCE = re.compile(r"[A-Z0-9]+")
_PERSON = re.compile(r"[A-Z .'-]+")


def _orig_co_name(text: str):
    """Chase ACH rows: 'ORIG CO NAME:GS BANK USA ORIG ID:... CO ENTRY DESCR:TRANSFER ...'."""
    _, found, rest = text.partition("ORIG CO NAME:")
    m = _ACH_NEXT_FIELD.search(rest, 1) if found else None
    return rest[:m.start()].strip() if m else None


def _peer_payment(text: str):
    """'ZELLE PAYMENT TO JANE DOE JPM99ABC' -> 'Zelle to Jane Doe'. None if it isn't a payment to a person."""
    m = _PEER.match(text)
    if not m:
        return None
    service, direction, name = m.groups()
    before, _, last = name.rpartition(" ")
    if before and _REFERENCE.fullmatch(last) and re.search(r"\d", last):
        name = before
    if not _PERSON.fullmatch(name):
        return None
    return f"{service.title()} {direction.lower()} {_title(name.strip())}"


def _title(text: str) -> str:
    words = []
    for i, w in enumerate(text.split()):
        lw = w.lower()
        if w in _KEEP_UPPER:
            words.append(w)
        elif i > 0 and lw in _SMALL:
            words.append(lw)
        else:
            # Capitalize each part split on hyphen / apostrophe boundaries sensibly.
            words.append(re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), lw, count=1)
                         if "'" in lw else lw.capitalize())
    return " ".join(words)


def clean_payee(raw: str) -> str:
    if not raw:
        return ""
    text = " ".join(raw[:MAX_DESCRIPTION].upper().split())

    ach = _orig_co_name(text)
    if ach:
        text = ach

    # Zelle / peer payments: keep who it was with.
    peer = _peer_payment(text)
    if peer:
        return peer

    for rx, name in _BRANDS:
        if rx.search(text):
            return name

    for _ in range(2):
        text = _PREFIXES.sub("", text).strip()
    text = text.split(" - ")[0]
    for rx in _NOISE:
        text = rx.sub(" ", text)
    # Cut at the first long digit run (store numbers, reference codes) if a name precedes it.
    m = re.search(r"\s\d{3,}", text)
    if m and m.start() >= 3:
        text = text[: m.start()]
    tokens = [t for t in re.split(r"\s+", text) if t]
    # Drop trailing state code and generic words.
    def _strip_tail():
        changed = True
        while changed and tokens:
            changed = False
            while tokens and (tokens[-1] in _STATES or tokens[-1] in {"STORE", "STORES", "INC", "LLC", "CORP", "CO", "-", "&"}):
                tokens.pop(); changed = True
            for city in _CITIES:
                n = len(city)
                if len(tokens) > n and tuple(tokens[-n:]) == city:
                    del tokens[-n:]; changed = True
                    break
    _strip_tail()
    tokens = [t.strip("-*.,") for t in tokens]
    tokens = [t for t in tokens if t and not re.fullmatch(r"\d+", t)]
    cleaned = " ".join(tokens[:5]).strip()
    if not cleaned:
        cleaned = " ".join(raw.split()[:4])
    return _title(cleaned)

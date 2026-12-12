"""Default categories, built-in rules and bank-category mappings.

Everything here is seeded into the database once and is fully editable from
the app afterwards. Built-in rules are ordinary rules with origin='builtin'.
"""

# (group, name, kind). Expense groups are limited to 8 so each gets a stable chart color.
CATEGORIES = [
    ("Income", "Paycheck", "income"),
    ("Income", "Interest", "income"),
    ("Income", "Refunds & Reimbursements", "income"),
    ("Income", "Other Income", "income"),

    ("Housing", "Rent & Mortgage", "expense"),
    ("Housing", "Utilities", "expense"),
    ("Housing", "Internet & Phone", "expense"),
    ("Housing", "Home & Furniture", "expense"),

    ("Food & Dining", "Groceries", "expense"),
    ("Food & Dining", "Restaurants", "expense"),
    ("Food & Dining", "Coffee Shops", "expense"),
    ("Food & Dining", "Food Delivery", "expense"),
    ("Food & Dining", "Alcohol & Bars", "expense"),

    ("Transportation", "Gas", "expense"),
    ("Transportation", "Rideshare", "expense"),
    ("Transportation", "Public Transit", "expense"),
    ("Transportation", "Parking & Tolls", "expense"),
    ("Transportation", "Auto & Maintenance", "expense"),

    ("Shopping", "General Shopping", "expense"),
    ("Shopping", "Online Shopping", "expense"),
    ("Shopping", "Clothing", "expense"),
    ("Shopping", "Electronics", "expense"),

    ("Lifestyle", "Subscriptions", "expense"),
    ("Lifestyle", "Entertainment", "expense"),
    ("Lifestyle", "Gym & Fitness", "expense"),
    ("Lifestyle", "Personal Care", "expense"),
    ("Lifestyle", "Gifts & Donations", "expense"),

    ("Travel", "Flights", "expense"),
    ("Travel", "Hotels & Lodging", "expense"),
    ("Travel", "Travel Other", "expense"),

    ("Health", "Medical", "expense"),
    ("Health", "Pharmacy", "expense"),

    ("Bills & Fees", "Insurance", "expense"),
    ("Bills & Fees", "Fees & Interest", "expense"),
    ("Bills & Fees", "Taxes", "expense"),
    ("Bills & Fees", "Education", "expense"),

    ("Other", "Peer Payments", "expense"),
    ("Other", "Cash & ATM", "expense"),
    ("Other", "Miscellaneous", "expense"),

    ("Transfers", "Credit Card Payment", "transfer"),
    ("Transfers", "Savings Transfer", "transfer"),
    ("Transfers", "Internal Transfer", "transfer"),
    ("Transfers", "Investments", "transfer"),
    # Money received from people lands here until you say what it is (see the People page).
    ("Transfers", "Person-to-Person", "transfer"),
]


def _r(category, pattern, stage="default", extra=None, field="imported_payee", op="matches"):
    conds = [{"field": field, "op": op, "value": pattern}]
    if extra:
        conds += extra
    return {"stage": stage, "conditions": conds, "actions": [{"field": "category", "value": category}]}


OUT = [{"field": "amount", "op": "lt", "value": 0}]
IN = [{"field": "amount", "op": "gt", "value": 0}]

# Person-to-person apps as they appear in bank descriptions. Venmo "PURCHASE" rows
# pay a business, so they are not peer payments; Apple Pay at a store isn't either.
PEER_PATTERN = r"ZELLE|VENMO(?!\s+PURCHASE)|APPLE CASH|CASH APP|SQUARE CASH|QUICKPAY"

# Recorded in settings when the built-in rules are seeded. Bump it, with an upgrade step, if a later version
# changes a built-in rule that existing databases already have.
BUILTIN_RULES_VERSION = 5

CC_PAYMENT = (
    r"PAYMENT TO CHASE CARD|CHASE CREDIT CRD|PAYMENT THANK YOU|AUTOMATIC PAYMENT|AUTOPAY PYMT|MOBILE PYMT"
    r"|MOBILE PMT|CRCARDPMT|CAPITAL ONE.*(PMT|PYMT|PAYMENT)|BILT.*(PMT|PAYMENT)|CARDLESS|PAYMENT RECEIVED"
    r"|ONLINE PAYMENT.*THANK|PAYMENT - THANK YOU|AMERICAN EXPRESS.*(PMT|PAYMENT)|AMEX EPAYMENT"
    r"|BA ELECTRONIC PAYMENT|BANK OF AMERICA CREDIT CARD|BK OF AMER.*(VISA|MC|CRD)|CITI ?CARD|CITI AUTOPAY"
    r"|CITIBANK.*(PMT|PAYMENT)|DISCOVER.*(E-?PAYMENT|PMT|PAYMENT)|APPLECARD|WF CREDIT CARD"
    r"|WELLS FARGO CARD|BARCLAYCARD|BARCLAYS.*(PMT|PAYMENT)|SYNCHRONY.*(PMT|PAYMENT)|\bSYNCB\b"
    r"|U\.?S\.? BANK.*(PMT|PAYMENT)"
)
INVESTMENTS = (
    r"ROBINHOOD|FIDELITY|FID BKG|NETBENEFITS|VANGUARD|SCHWAB|WEBULL|E\*?TRADE|BETTERMENT|WEALTHFRONT"
    r"|EMPOWER RET|MERRILL|M1 FINANCE|ACORNS|\bSTASH\b|INTERACTIVE BROKERS"
)
SAVINGS = (
    r"GS BANK|GOLDMAN SACHS|MARCUS|ALLY BANK|\bSOFI\b|DISCOVER BANK|AMERICAN EXPRESS NATIONAL BANK"
    r"|AMEX SAVINGS|CIT BANK|SYNCHRONY BANK|BARCLAYS SAVINGS"
)
RENT = (
    r"\bRENT\b|APARTMENT|\bAPTS?\b|PROPERTY MGMT|PROPERTY MANAGEMENT|MORTGAGE|BILT RENT|RENTCAFE|APPFOLIO"
    r"|BUILDIUM|CLICKPAY|PAYLEASE|ZILLOW RENT|YARDI|RENT PAYMENT"
)

TAX_PATTERN = r"\bIRS\b|TAX PAYMENT|FRANCHISE TAX|DEPT OF REVENUE|TURBOTAX"
# A tax refund is money coming back to you, not negative spending on Taxes.
TAX_REFUND_PATTERN = TAX_PATTERN + r"|TAX REF"

# Category values are names here; the seeder resolves them to ids.
# ORDER MATTERS: among built-in regex rules the later rule wins, so this list
# runs from broad to specific (e.g. "Uber" before "Uber Eats", "Amazon"
# before "Amazon Prime"), and transfers come last because they are the most
# authoritative. Rules you create always run after built-ins.
BUILTIN_RULES = [
    _r("Restaurants", r"^TST ?\*"),
    _r("Restaurants", r"MCDONALD|CHIPOTLE|CHICK-?FIL-?A|TACO BELL|\bSUBWAY\b|WENDY|BURGER KING|SWEETGREEN|\bCAVA\b|"
                      r"PANERA|SHAKE SHACK|DOMINO|PIZZA|FIVE GUYS|IN-N-OUT|POPEYES|\bKFC\b|RESTAURANT|GRILL|SUSHI|"
                      r"RAMEN|TAQUERIA|KITCHEN|DINER|BISTRO|BBQ|THAI|PHO\b"),
    _r("Alcohol & Bars", r"\bBAR\b|BREWING|BREWERY|TAVERN|\bPUB\b|LIQUOR|WINE|SALOON|LOUNGE"),
    _r("Coffee Shops", r"STARBUCKS|DUNKIN|PEET'?S|BLUE BOTTLE|DUTCH BROS|PHILZ|COFFEE|CAFE\b|TIM HORTONS"),
    _r("Online Shopping", r"AMZN|AMAZON|EBAY|ETSY|TEMU|SHEIN|WAYFAIR|CHEWY"),
    _r("General Shopping", r"\bTARGET\b|WAL-?MART|WM SUPERCENTER|DOLLAR TREE|DOLLAR GENERAL|\bTJ ?MAXX|MARSHALLS|"
                           r"ROSS STORES|MICHAELS|HOBBY LOBBY"),
    _r("Electronics", r"BEST ?BUY|APPLE STORE|MICRO CENTER|B&H PHOTO|NEWEGG"),
    _r("Clothing", r"UNIQLO|\bZARA\b|\bH&M\b|\bNIKE\b|ADIDAS|NORDSTROM|\bGAP\b|OLD NAVY|LULULEMON|MACY'?S|"
                   r"BANANA REPUBLIC|J\.? ?CREW|URBAN OUTFITTERS|FOOT LOCKER|ABERCROMBIE"),
    _r("Home & Furniture", r"HOME DEPOT|LOWE'?S|\bIKEA\b|BED BATH|CRATE|POTTERY BARN|WILLIAMS-SONOMA|ACE HARDWARE"),
    _r("Rideshare", r"\bUBER\b|\bLYFT\b"),
    _r("Food Delivery", r"UBER\s*\*?\s*EATS|UBEREATS|DOORDASH|\bDD \*|GRUBHUB|POSTMATES|SEAMLESS"),
    _r("Groceries", r"WHOLE ?FOODS|WHOLEFDS|TRADER JOE|SAFEWAY|KROGER|PUBLIX|\bALDI\b|COSTCO|\bH-?E-?B\b|WEGMANS|"
                    r"SPROUTS|INSTACART|H MART|99 RANCH|PATEL BROS|STOP & SHOP|FOOD LION|RALPHS|\bVONS\b|ALBERTSONS|"
                    r"MEIJER|FRESH MARKET|\bLIDL\b|AMAZON FRESH|GROCERY|MARKET BASKET|HARRIS TEETER|GIANT EAGLE"),
    _r("Gas", r"\bSHELL\b|CHEVRON|EXXON|\bMOBIL\b|\bBP\b|SUNOCO|\bARCO\b|VALERO|CITGO|SPEEDWAY|MARATHON PETRO|"
              r"\bGULF\b|CIRCLE K|76 -|PHILLIPS 66|QUIKTRIP|\bQT\b|RACETRAC|FUEL"),
    _r("Public Transit", r"\bMTA\b|\bBART\b|CLIPPER|WMATA|SEPTA|MBTA|\bMETRO\b|NJ TRANSIT|\bCTA\b|OMNY|CALTRAIN|PATH "),
    _r("Parking & Tolls", r"PARKING|PARKMOBILE|SPOTHERO|E-?Z ?PASS|FASTRAK|\bTOLL|SUNPASS|PAYBYPHONE"),
    _r("Auto & Maintenance", r"JIFFY LUBE|AUTOZONE|O'?REILLY AUTO|PEP BOYS|FIRESTONE|CAR WASH|TESLA|\bDMV\b|VALVOLINE"),
    _r("Subscriptions", r"NETFLIX|SPOTIFY|HULU|DISNEY ?PLUS|DISNEYPLUS|\bHBO|\bMAX\.COM|YOUTUBE|APPLE\.COM/BILL|"
                        r"ICLOUD|PARAMOUNT|PEACOCK|AUDIBLE|OPENAI|CHATGPT|ANTHROPIC|CLAUDE\.AI|DROPBOX|ADOBE|"
                        r"AMAZON PRIME|PRIME VIDEO|AMZN PRIME|GOOGLE \*|SIRIUSXM|PATREON|SUBSTACK|NYTIMES|MICROSOFT"),
    _r("Internet & Phone", r"VERIZON|T-?MOBILE|\bAT&T\b|\bATT\*|COMCAST|XFINITY|SPECTRUM|MINT MOBILE|GOOGLE \*FI|"
                           r"GOOGLE FI|COX COMM|VISIBLE|OPTIMUM|FRONTIER COMM"),
    _r("Entertainment", r"\bAMC\b|REGAL|TICKETMASTER|STUBHUB|\bSTEAM|PLAYSTATION|XBOX|NINTENDO|EVENTBRITE|CINEMA|"
                        r"SEATGEEK|BOWLING|MUSEUM|TOPGOLF"),
    _r("Gym & Fitness", r"PLANET FITNESS|EQUINOX|CRUNCH|ORANGETHEORY|CLASSPASS|\bGYM\b|24 HOUR FITNESS|"
                        r"LA FITNESS|PELOTON|\bYMCA\b|SOULCYCLE|CLIMBING|LIFE TIME"),
    _r("Personal Care", r"SALON|BARBER|SEPHORA|\bULTA\b|SUPERCUTS|GREAT CLIPS|SPA\b|NAILS"),
    _r("Gifts & Donations", r"GOFUNDME|DONATION|CHARITY|RED CROSS|UNICEF"),
    _r("Rent & Mortgage", RENT),
    _r("Utilities", r"CON ?ED|PG&E|\bPGE\b|DUKE ENERGY|ELECTRIC|WATER|NATIONAL GRID|EVERSOURCE|\bENERGY\b|"
                    r"\bPSE&G\b|DOMINION|SO CAL EDISON|SCE\b"),
    _r("Flights", r"DELTA AIR|UNITED AIR|AMERICAN AIR|SOUTHWEST|SOUTHWES |JETBLUE|ALASKA AIR|SPIRIT AIRL|"
                  r"FRONTIER AIR|AIRLINE|AIR CANADA|\bAA\.COM"),
    _r("Hotels & Lodging", r"MARRIOTT|HILTON|HYATT|AIRBNB|VRBO|EXPEDIA|BOOKING\.COM|HOTEL|\bIHG\b|\bINN\b|RESORT"),
    _r("Travel Other", r"AMTRAK|HERTZ|AVIS|ENTERPRISE RENT|BUDGET RENT|NATIONAL CAR|GREYHOUND|TURO"),
    _r("Pharmacy", r"\bCVS\b|WALGREENS|RITE AID|PHARMACY"),
    _r("Medical", r"MEDICAL|DENTAL|DENTIST|CLINIC|HOSPITAL|DOCTOR|\bMD\b|OPTOMETR|LABCORP|QUEST DIAG|URGENT CARE"),
    _r("Insurance", r"GEICO|PROGRESSIVE|STATE FARM|ALLSTATE|LEMONADE|INSURANCE|LIBERTY MUTUAL"),
    _r("Taxes", TAX_PATTERN),
    _r("Refunds & Reimbursements", TAX_REFUND_PATTERN, extra=IN),
    _r("Education", r"TUITION|UNIVERSITY|COLLEGE|COURSERA|UDEMY|SCHOOL"),
    _r("Peer Payments", PEER_PATTERN, extra=OUT),
    _r("Person-to-Person", PEER_PATTERN, extra=IN),
    _r("Cash & ATM", r"\bATM\b|CASH WITHDRAWAL|WITHDRAWAL"),
    _r("Paycheck", r"PAYROLL|DIRECT DEP|DIR DEP|SALARY|\bADP\b|GUSTO|PAYCHEX", extra=IN),
    _r("Interest", r"INTEREST (PAYMENT|PAID|EARNED)|INTEREST CREDIT", extra=IN),
    _r("Fees & Interest", r"INTEREST CHARGE|LATE FEE|ANNUAL FEE|FOREIGN TRANSACTION FEE|SERVICE FEE|OVERDRAFT", extra=OUT),
    _r("Investments", INVESTMENTS),
    _r("Internal Transfer", r"ONLINE TRANSFER|ACCT_XFER|\bTRANSFER (TO|FROM)\b|DEPOSIT FROM|WITHDRAWAL TO"),
    _r("Savings Transfer", SAVINGS),
    _r("Credit Card Payment", CC_PAYMENT),
]

# Bank / aggregator category -> our category name. Used as the starting point
# before rules run, so a rule always gets the last word.
BANK_CATEGORY_MAP = {
    # Chase credit card CSV "Category" column
    "food & drink": "Restaurants",
    "groceries": "Groceries",
    "gas": "Gas",
    "shopping": "General Shopping",
    "travel": "Travel Other",
    "entertainment": "Entertainment",
    "bills & utilities": "Utilities",
    "health & wellness": "Medical",
    "personal": "Personal Care",
    "home": "Home & Furniture",
    "automotive": "Auto & Maintenance",
    "gifts & donations": "Gifts & Donations",
    "education": "Education",
    "fees & adjustments": "Fees & Interest",
    "professional services": "Miscellaneous",
    # Chase card "Type" / Chase checking "Type" column values
    "payment": "Credit Card Payment",
    "loan_pmt": "Credit Card Payment",
    "atm": "Cash & ATM",
    "fee_transaction": "Fees & Interest",
    "quickpay_debit": "Peer Payments",
    "quickpay_credit": "Person-to-Person",
    "acct_xfer": "Internal Transfer",
    # Capital One CSV "Category" column
    "dining": "Restaurants",
    "merchandise": "General Shopping",
    "gas/automotive": "Gas",
    "grocery": "Groceries",
    "airfare": "Flights",
    "lodging": "Hotels & Lodging",
    "car rental": "Travel Other",
    "other travel": "Travel Other",
    "health care": "Medical",
    "phone/cable": "Internet & Phone",
    "internet": "Internet & Phone",
    "utilities": "Utilities",
    "insurance": "Insurance",
    "fee/interest charge": "Fees & Interest",
    "other services": "Miscellaneous",
    # American Express CSV "Category" column, split as "Group|Detail"
    "restaurant": "Restaurants",
    "bar & café": "Alcohol & Bars",
    "fuel": "Gas",
    "airline": "Flights",
    "taxis & coach": "Rideshare",
    "parking charges": "Parking & Tolls",
    "tolls & fees": "Parking & Tolls",
    "general retail": "General Shopping",
    "internet purchase": "Online Shopping",
    "clothing stores": "Clothing",
    "pharmacies": "Pharmacy",
    "communications": "Internet & Phone",
    "cable & internet comm": "Internet & Phone",
}

# Plaid personal_finance_category.detailed prefixes -> our category (most specific first).
PLAID_PREFIX_MAP = [
    ("FOOD_AND_DRINK_GROCERIES", "Groceries"),
    ("FOOD_AND_DRINK_COFFEE", "Coffee Shops"),
    ("FOOD_AND_DRINK_BEER_WINE_AND_LIQUOR", "Alcohol & Bars"),
    ("FOOD_AND_DRINK", "Restaurants"),
    ("TRANSPORTATION_GAS", "Gas"),
    ("TRANSPORTATION_TAXIS_AND_RIDE_SHARES", "Rideshare"),
    ("TRANSPORTATION_PUBLIC_TRANSIT", "Public Transit"),
    ("TRANSPORTATION_PARKING", "Parking & Tolls"),
    ("TRANSPORTATION_TOLLS", "Parking & Tolls"),
    ("TRANSPORTATION", "Auto & Maintenance"),
    ("TRAVEL_FLIGHTS", "Flights"),
    ("TRAVEL_LODGING", "Hotels & Lodging"),
    ("TRAVEL", "Travel Other"),
    ("RENT_AND_UTILITIES_RENT", "Rent & Mortgage"),
    ("RENT_AND_UTILITIES_TELEPHONE", "Internet & Phone"),
    ("RENT_AND_UTILITIES_INTERNET_AND_CABLE", "Internet & Phone"),
    ("RENT_AND_UTILITIES", "Utilities"),
    ("LOAN_PAYMENTS_CREDIT_CARD_PAYMENT", "Credit Card Payment"),
    ("LOAN_PAYMENTS_MORTGAGE_PAYMENT", "Rent & Mortgage"),
    ("ENTERTAINMENT_TV_AND_MOVIES", "Subscriptions"),
    ("ENTERTAINMENT", "Entertainment"),
    ("GENERAL_MERCHANDISE_CLOTHING", "Clothing"),
    ("GENERAL_MERCHANDISE_ELECTRONICS", "Electronics"),
    ("GENERAL_MERCHANDISE_ONLINE_MARKETPLACES", "Online Shopping"),
    ("GENERAL_MERCHANDISE_GIFTS", "Gifts & Donations"),
    ("GENERAL_MERCHANDISE", "General Shopping"),
    ("HOME_IMPROVEMENT", "Home & Furniture"),
    ("MEDICAL_PHARMACIES", "Pharmacy"),
    ("MEDICAL", "Medical"),
    ("PERSONAL_CARE_GYMS", "Gym & Fitness"),
    ("PERSONAL_CARE", "Personal Care"),
    ("GENERAL_SERVICES_INSURANCE", "Insurance"),
    ("GENERAL_SERVICES_EDUCATION", "Education"),
    ("GENERAL_SERVICES_AUTOMOTIVE", "Auto & Maintenance"),
    ("GENERAL_SERVICES", "Miscellaneous"),
    ("GOVERNMENT_AND_NON_PROFIT_DONATIONS", "Gifts & Donations"),
    ("GOVERNMENT_AND_NON_PROFIT_TAX", "Taxes"),
    ("BANK_FEES", "Fees & Interest"),
    ("INCOME_WAGES", "Paycheck"),
    ("INCOME_INTEREST", "Interest"),
    ("INCOME", "Other Income"),
    ("TRANSFER_OUT_SAVINGS", "Savings Transfer"),
    ("TRANSFER_IN_SAVINGS", "Savings Transfer"),
    ("TRANSFER_OUT_INVESTMENT", "Investments"),
    ("TRANSFER_OUT_WITHDRAWAL", "Cash & ATM"),
    ("TRANSFER_IN", "Internal Transfer"),
    ("TRANSFER_OUT", "Internal Transfer"),
]


def map_bank_category(bank_category):
    """Return our category *name* for a bank/Plaid category string, or None."""
    if not bank_category:
        return None
    key = bank_category.strip()
    if key.isupper() and "_" in key:
        for prefix, name in PLAID_PREFIX_MAP:
            if key.startswith(prefix):
                return name
    for part in key.split("|"):   # importers may pass "Category|Type"
        name = BANK_CATEGORY_MAP.get(part.strip().lower())
        if name:
            return name
    return None

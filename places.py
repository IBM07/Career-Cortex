"""Countries, and whether a job's location accepts someone living in one of them."""
import re

REGIONS = {
    "Europe": """Albania, Andorra, Austria, Belarus, Belgium, Bosnia and Herzegovina, Bulgaria, Croatia, Cyprus, Czechia, Denmark,
        Estonia, Finland, France, Germany, Gibraltar, Greece, Hungary, Iceland, Ireland, Italy, Kosovo, Latvia, Liechtenstein, Lithuania,
        Luxembourg, Malta, Moldova, Monaco, Montenegro, Netherlands, North Macedonia, Norway, Poland, Portugal, Romania, Russia,
        San Marino, Serbia, Slovakia, Slovenia, Spain, Sweden, Switzerland, Ukraine, United Kingdom""",
    "Middle East": """Bahrain, Cyprus, Egypt, Iran, Iraq, Israel, Jordan, Kuwait, Lebanon, Oman, Palestine, Qatar, Saudi Arabia, Syria,
        Turkey, United Arab Emirates, Yemen""",
    "Africa": """Algeria, Angola, Benin, Botswana, Burkina Faso, Burundi, Cabo Verde, Cameroon, Central African Republic, Chad, Comoros,
        Congo, Côte d'Ivoire, Djibouti, DR Congo, Egypt, Equatorial Guinea, Eritrea, Eswatini, Ethiopia, Gabon, Gambia, Ghana, Guinea,
        Guinea-Bissau, Kenya, Lesotho, Liberia, Libya, Madagascar, Malawi, Mali, Mauritania, Mauritius, Morocco, Mozambique, Namibia,
        Niger, Nigeria, Rwanda, Senegal, Seychelles, Sierra Leone, Somalia, South Africa, South Sudan, Sudan, Tanzania, Togo, Tunisia,
        Uganda, Zambia, Zimbabwe""",
    "Asia": """Afghanistan, Armenia, Azerbaijan, Bangladesh, Bhutan, Brunei, Cambodia, China, Georgia, Hong Kong, India, Indonesia, Japan,
        Kazakhstan, Kyrgyzstan, Laos, Macao, Malaysia, Maldives, Mongolia, Myanmar, Nepal, Pakistan, Philippines, Singapore, South Korea,
        Sri Lanka, Taiwan, Tajikistan, Thailand, Timor-Leste, Turkmenistan, Uzbekistan, Vietnam""",
    "Oceania": "Australia, Fiji, New Zealand, Papua New Guinea, Samoa, Solomon Islands, Tonga, Vanuatu",
    "North America": "Canada, Mexico, United States",
    "LATAM": """Argentina, Belize, Bolivia, Brazil, Chile, Colombia, Costa Rica, Cuba, Dominican Republic, Ecuador, El Salvador, Guatemala,
        Guyana, Haiti, Honduras, Jamaica, Mexico, Nicaragua, Panama, Paraguay, Peru, Puerto Rico, Suriname, Trinidad and Tobago, Uruguay,
        Venezuela""",
}
REGIONS = {name: {" ".join(c.split()) for c in text.split(",")} for name, text in REGIONS.items()}
REGIONS["EMEA"] = REGIONS["Europe"] | REGIONS["Middle East"] | REGIONS["Africa"]
REGIONS["APAC"] = REGIONS["Asia"] | REGIONS["Oceania"]
REGIONS["Americas"] = REGIONS["North America"] | REGIONS["LATAM"]
COUNTRIES = sorted(set().union(*REGIONS.values()))

COUNTRY_CODES = """Afghanistan AF, Albania AL, Algeria DZ, Andorra AD, Angola AO, Argentina AR, Armenia AM, Australia AU, Austria AT, Azerbaijan AZ,
    Bahrain BH, Bangladesh BD, Belarus BY, Belgium BE, Belize BZ, Benin BJ, Bhutan BT, Bolivia BO, Bosnia and Herzegovina BA, Botswana BW, Brazil BR,
    Brunei BN, Bulgaria BG, Burkina Faso BF, Burundi BI, Cabo Verde CV, Cambodia KH, Cameroon CM, Canada CA, Central African Republic CF, Chad TD,
    Chile CL, China CN, Colombia CO, Comoros KM, Congo CG, Costa Rica CR, Croatia HR, Cuba CU, Cyprus CY, Czechia CZ, Côte d'Ivoire CI, DR Congo CD,
    Denmark DK, Djibouti DJ, Dominican Republic DO, Ecuador EC, Egypt EG, El Salvador SV, Equatorial Guinea GQ, Eritrea ER, Estonia EE, Eswatini SZ,
    Ethiopia ET, Fiji FJ, Finland FI, France FR, Gabon GA, Gambia GM, Georgia GE, Germany DE, Ghana GH, Gibraltar GI, Greece GR, Guatemala GT, Guinea GN,
    Guinea-Bissau GW, Guyana GY, Haiti HT, Honduras HN, Hong Kong HK, Hungary HU, Iceland IS, India IN, Indonesia ID, Iran IR, Iraq IQ, Ireland IE,
    Israel IL, Italy IT, Jamaica JM, Japan JP, Jordan JO, Kazakhstan KZ, Kenya KE, Kosovo XK, Kuwait KW, Kyrgyzstan KG, Laos LA, Latvia LV, Lebanon LB,
    Lesotho LS, Liberia LR, Libya LY, Liechtenstein LI, Lithuania LT, Luxembourg LU, Macao MO, Madagascar MG, Malawi MW, Malaysia MY, Maldives MV, Mali ML,
    Malta MT, Mauritania MR, Mauritius MU, Mexico MX, Moldova MD, Monaco MC, Mongolia MN, Montenegro ME, Morocco MA, Mozambique MZ, Myanmar MM, Namibia NA,
    Nepal NP, Netherlands NL, New Zealand NZ, Nicaragua NI, Niger NE, Nigeria NG, North Macedonia MK, Norway NO, Oman OM, Pakistan PK, Palestine PS,
    Panama PA, Papua New Guinea PG, Paraguay PY, Peru PE, Philippines PH, Poland PL, Portugal PT, Puerto Rico PR, Qatar QA, Romania RO, Russia RU,
    Rwanda RW, Samoa WS, San Marino SM, Saudi Arabia SA, Senegal SN, Serbia RS, Seychelles SC, Sierra Leone SL, Singapore SG, Slovakia SK, Slovenia SI,
    Solomon Islands SB, Somalia SO, South Africa ZA, South Korea KR, South Sudan SS, Spain ES, Sri Lanka LK, Sudan SD, Suriname SR, Sweden SE,
    Switzerland CH, Syria SY, Taiwan TW, Tajikistan TJ, Tanzania TZ, Thailand TH, Timor-Leste TL, Togo TG, Tonga TO, Trinidad and Tobago TT, Tunisia TN,
    Turkey TR, Turkmenistan TM, Uganda UG, Ukraine UA, United Arab Emirates AE, United Kingdom GB, United States US, Uruguay UY, Uzbekistan UZ, Vanuatu VU,
    Venezuela VE, Vietnam VN, Yemen YE, Zambia ZM, Zimbabwe ZW"""
COUNTRY_CODES = {" ".join(entry.split()[:-1]): entry.split()[-1] for entry in COUNTRY_CODES.split(",")}

# How the job sites write some of them.
ALIASES = {
    "usa": "United States", "us": "United States", "u.s.": "United States", "united states of america": "United States",
    "uk": "United Kingdom", "gb": "United Kingdom", "great britain": "United Kingdom", "england": "United Kingdom",
    "uae": "United Arab Emirates", "türkiye": "Turkey", "russian federation": "Russia", "syrian arab republic": "Syria",
    "lao people's democratic republic": "Laos", "brunei darussalam": "Brunei", "fr": "France", "latin america": "LATAM",
    "congo, the democratic republic of the": "DR Congo", "palestine, state of": "Palestine", "mena": "Middle East",
}
# Cities and other short forms that job posts use without naming the country. Names shared by well-known places in two countries are left out.
CITIES = {
    "United Arab Emirates": "Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah, Al Ain, DIFC, ADGM, AE",
    "Saudi Arabia": "Riyadh, Jeddah, Dammam, Khobar, Al Khobar, NEOM, KSA, Mecca, Medina",
    "Qatar": "Doha", "Bahrain": "Manama", "Kuwait": "Kuwait City", "Oman": "Muscat", "Jordan": "Amman", "Lebanon": "Beirut",
    "Egypt": "Cairo, Alexandria, Giza", "Israel": "Tel Aviv, Tel-Aviv, Jerusalem, Haifa, Herzliya, Tel Aviv-Yafo", "Turkey": "Istanbul, Ankara, Izmir, İstanbul",
    "Pakistan": "Karachi, Lahore, Islamabad", "Bangladesh": "Dhaka", "Sri Lanka": "Colombo", "Nepal": "Kathmandu",
    "India": """Bengaluru, Bangalore, Mumbai, New Delhi, Delhi, Delhi NCR, Hyderabad, Pune, Chennai, Gurgaon, Gurugram, Noida, Kolkata, Ahmedabad,
        Karnataka, Maharashtra, Telangana, Tamil Nadu, Haryana, Coimbatore, Kochi, Jaipur, Indore""",
    "Singapore": "SGP", "Malaysia": "Kuala Lumpur, Penang, Cyberjaya, Selangor", "Indonesia": "Jakarta, Bali", "Thailand": "Bangkok", "Vietnam": "Ho Chi Minh City, Hanoi, Ho Chi Minh, Da Nang",
    "Philippines": "Manila, Metro Manila, Makati, Cebu, Taguig, Quezon City", "Hong Kong": "HK, HKG, Hong Kong SAR, Hongkong", "Taiwan": "Taipei, Taipei City, Hsinchu",
    "China": "Beijing, Shanghai, Shenzhen, Guangzhou, Hangzhou", "Macao": "Macau", "Japan": "Tokyo, Osaka, Kyoto, Fukuoka, Yokohama, JP, JPN",
    "South Korea": "Seoul, Korea, Republic of Korea, Busan", "Kazakhstan": "Almaty, Astana", "Georgia": "Tbilisi", "Azerbaijan": "Baku", "Côte d'Ivoire": "Ivory Coast, Abidjan", "Armenia": "Yerevan",
    "Australia": "Sydney, Melbourne, Brisbane, Canberra, Adelaide, Victoria, New South Wales, NSW, Queensland, AU, AUS, Western Australia", "New Zealand": "Auckland, Wellington, Christchurch, NZ, Aotearoa",
    "United Kingdom": "London, Manchester, Edinburgh, Glasgow, Bristol, Leeds, Belfast, Cardiff, Liverpool, Scotland, Wales, Northern Ireland, GBR, Oxford, Sheffield, Nottingham, Southampton, LON",
    "Ireland": "Dublin, Cork, Galway, Limerick, IRL, Republic of Ireland",
    "France": "Paris, Lyon, Marseille, Toulouse, Bordeaux, Lille, Nantes, Île-de-France, Ile-de-France, FRA, Strasbourg, Montpellier, Rennes, Levallois-Perret",
    "Germany": "Berlin, Munich, München, Hamburg, Frankfurt, Frankfurt am Main, Cologne, Köln, Düsseldorf, Dusseldorf, Stuttgart, Leipzig, Dresden, Deutschland, DEU, Karlsruhe, Aachen, Bavaria, Hannover, Nuremberg, Verden",
    "Netherlands": "Amsterdam, Rotterdam, Utrecht, The Hague, Eindhoven, NL, NLD, The Netherlands, Den Haag", "Belgium": "Brussels, Antwerp, Ghent, Bruxelles", "Luxembourg": "Luxembourg City",
    "Spain": "Madrid, Barcelona, Valencia, Málaga, Malaga, Seville, Bilbao, ESP, España", "Portugal": "Lisbon, Lisboa, Porto, Braga, PRT",
    "Italy": "Milan, Milano, Rome, Roma, Turin, ITA, Bologna, Florence, Naples, Italia", "Switzerland": "Zurich, Zürich, Geneva, Lausanne, Basel, Zug, CHE, Bern",
    "Austria": "Vienna, Wien, Linz, Graz, AUT", "Sweden": "Stockholm, Gothenburg, Malmö, Malmo, SWE, Göteborg", "Norway": "Oslo, Bergen", "Denmark": "Copenhagen, Aarhus, København, DNK", "Finland": "Helsinki, Espoo, Tampere, FIN, Oulu",
    "Iceland": "Reykjavik, Reykjavík", "Poland": "Warsaw, Kraków, Krakow, Wrocław, Wroclaw, Gdańsk, Gdansk, Poznan, Poznań, POL, Warszawa, Katowice, Łódź, Lodz", "Czechia": "Prague, Brno, Czech Republic, Praha, CZE", "Slovakia": "Bratislava",
    "Hungary": "Budapest", "Romania": "Bucharest, Cluj-Napoca, Cluj, Iasi, București, Timisoara", "Bulgaria": "Sofia, Varna, Plovdiv", "Serbia": "Belgrade, Novi Sad", "Croatia": "Zagreb, Split", "Slovenia": "Ljubljana",
    "Greece": "Athens, Thessaloniki", "Cyprus": "Limassol, Nicosia", "Malta": "Valletta, Sliema", "Gibraltar": "GIB", "Ukraine": "Kyiv, Kiev, Lviv, Kharkiv", "Estonia": "Tallinn, Tartu", "Latvia": "Riga", "Lithuania": "Vilnius, Kaunas",
    "Kenya": "Nairobi", "Nigeria": "Lagos, Abuja", "South Africa": "Cape Town, Johannesburg, Pretoria, Durban, Gauteng", "Ghana": "Accra", "Morocco": "Casablanca, Rabat", "Tunisia": "Tunis", "Ethiopia": "Addis Ababa", "Rwanda": "Kigali", "Senegal": "Dakar",
    "Canada": "Toronto, Vancouver, Montreal, Montréal, Ottawa, Calgary, Ontario, British Columbia, Quebec, Québec, Alberta, Waterloo, ON, BC, QC, AB, CAN, Edmonton, Winnipeg, Halifax, Nova Scotia, Manitoba, Saskatchewan, Kitchener, Mississauga, New Brunswick",
    "Mexico": "Mexico City, Guadalajara, Monterrey, CDMX, Ciudad de México, México, MEX, MX", "Brazil": "São Paulo, Sao Paulo, Rio de Janeiro, Brasil, Belo Horizonte, BR, BRA, Florianópolis, Curitiba", "Argentina": "Buenos Aires, ARG",
    "Colombia": "Bogotá, Bogota, Medellín, Medellin, COL", "Chile": "Santiago, CHL", "Peru": "Lima, Perú", "Uruguay": "Montevideo", "Costa Rica": "San José, Heredia", "Panama": "Panama City", "Ecuador": "Quito", "Guatemala": "Guatemala City", "Dominican Republic": "Santo Domingo",
    "United States": """SF, NYC, New York City, New York, San Francisco, South San Francisco, Bay Area, Silicon Valley, Palo Alto, Mountain View, Menlo Park, Redwood City,
        Sunnyvale, San Mateo, San Jose, Oakland, Berkeley, Los Angeles, LA, San Diego, Santa Monica, Irvine, Seattle, SEA, Bellevue, Portland, Denver, DEN, Boulder, Austin, AUS Austin, Dallas,
        Houston, Plano, Frisco, San Antonio, Chicago, CHI, Detroit, Minneapolis, Boston, BOS, Atlanta, ATL, Miami, MIA, Tampa, Orlando, Charlotte, Raleigh, Durham, Nashville,
        Philadelphia, Pittsburgh, Washington DC, Washington D.C., Washington, D.C., Arlington, Baltimore, Phoenix, Scottsdale, Tempe, Las Vegas, Salt Lake City, Lehi, Kansas City, St. Louis,
        Indianapolis, Columbus, Cincinnati, Cleveland, Milwaukee, Brooklyn, Manhattan, Jersey City, Culver City, Honolulu, Reno, Foster City, Los Gatos, Cary, Cupertino, Santa Clara, Burbank, El Segundo, Huntsville,
        West Coast, East Coast, AMER, North America - US,
        Alabama, Alaska, Arizona, Arkansas, California, Colorado, Connecticut, Delaware, Florida, Hawaii, Idaho, Illinois, Indiana, Iowa, Kansas, Kentucky, Louisiana,
        Maine, Maryland, Massachusetts, Michigan, Minnesota, Mississippi, Missouri, Montana, Nebraska, Nevada, New Hampshire, New Jersey, New Mexico, North Carolina,
        North Dakota, Ohio, Oklahoma, Oregon, Pennsylvania, Rhode Island, South Carolina, South Dakota, Tennessee, Texas, Utah, Vermont, Virginia, West Virginia, Wisconsin, Wyoming""",
}
ANYWHERE = {"anywhere", "worldwide", "global", "globally", "world", "international"}
_KNOWN = {name.lower(): name for name in [*COUNTRIES, *REGIONS]} | ALIASES
for _country, _names in CITIES.items():
    for _name in _names.split(","):
        _KNOWN.setdefault(" ".join(_name.split()).lower(), _country)
# Short forms are also ordinary words ("us", "la", "on", "in"), so they only count in capitals.
US_STATES = set("""AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC
    SD TN TX UT VT VA WA WV WI WY DC""".split())
# Words that say how the work is done, not where.
_MODE = re.compile(r"(?i)remote|hybrid|on-?site|in-?office|office|home|based|work|from|flexible|fully|friendly|distributed|first|only|or|in|the|n/a|multiple|various|locations?|[-\u2013\u2014:&.]|eligible")


def place(name):
    """One spelling per country or region. Anything unknown comes back without what follows a comma."""
    name = " ".join(name.split())
    return _KNOWN.get(name.lower()) or name.split(",")[0]


def _named(words):
    """The place a run of words names, or None."""
    text = " ".join(words).strip(" .…:")
    if len(text) <= 3 and text != text.upper():
        return None
    key = text.lower()
    return "Anywhere" if key in ANYWHERE else _KNOWN.get(key)


def find_places(location):
    """Every country, region or "Anywhere" that a location text names. Cities count as their country."""
    found = {}
    for group in re.split(r"[;/|]| or ", location or ""):
        here, states = [], False
        for part in re.split(r"[,()+·•]| [-–—] ", group):
            words = part.split()
            at = 0
            while at < len(words):
                for size in range(min(5, len(words) - at), 0, -1):
                    if name := _named(words[at: at + size]):
                        here.append(name)
                        at += size
                        break
                else:
                    word = words[at].strip(".…")
                    states |= word in US_STATES
                    if "-" in word:
                        words[at: at + 1] = word.replace("-", " ").split() or ["x"]
                    else:
                        at += 1
        if "Georgia" in here and "United States" in here:
            here.remove("Georgia")
        if states and not here:
            here.append("United States")
        if re.search(r"(?i)\banywhere (in|within|across)\b", group) and set(here) != {"Anywhere"}:
            here.remove("Anywhere")  # "Anywhere in France" means France.
        found.update(dict.fromkeys(here))
    return list(found)


def says_nothing(location):
    """True for texts such as "Remote" or "Hybrid", which don't say where."""
    return not find_places(location) and not re.sub(r"[\s,;/|()]+", "", _MODE.sub("", location or ""))


def open_to(location, country):
    """True if the location names the country, a region it is in, or anywhere. Saying only "Remote", or nothing, rules nobody out."""
    names = find_places(location)
    if not names:
        return says_nothing(location)
    return any(n in (country, "Anywhere") or country in REGIONS.get(n, ()) for n in names)

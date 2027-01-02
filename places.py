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

# How the job sites write some of them.
ALIASES = {
    "usa": "United States", "us": "United States", "u.s.": "United States", "united states of america": "United States",
    "uk": "United Kingdom", "gb": "United Kingdom", "great britain": "United Kingdom", "england": "United Kingdom",
    "uae": "United Arab Emirates", "türkiye": "Turkey", "russian federation": "Russia", "syrian arab republic": "Syria",
    "lao people's democratic republic": "Laos", "brunei darussalam": "Brunei", "fr": "France", "latin america": "LATAM",
    "congo, the democratic republic of the": "DR Congo", "palestine, state of": "Palestine", "mena": "Middle East",
}
ANYWHERE = {"", "anywhere", "worldwide", "global", "remote", "anywhere in the world"}
_KNOWN = {name.lower(): name for name in [*COUNTRIES, *REGIONS]}
US_STATES = set("""AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC
    SD TN TX UT VT VA WA WV WI WY DC""".split())


def place(name):
    """One spelling per country or region. Anything unknown comes back without what follows a comma."""
    name = " ".join(name.split())
    key = name.lower()
    return ALIASES.get(key) or _KNOWN.get(key) or name.split(",")[0]


def open_to(location, country):
    """True if the location names the country, a region it is in, or anywhere. A missing location counts, since it rules nobody out."""
    for part in re.split(r"[,/;+()·|]| - ", location or ""):
        part = part.strip(" …")
        if part in US_STATES and country == "United States":
            return True
        found = place(part)
        if found == country or country in REGIONS.get(found, ()):
            return True
    return not [p for p in re.split(r"[,/;+]", location or "") if p.strip(" …").lower() not in ANYWHERE]

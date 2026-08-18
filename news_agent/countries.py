"""
Country → region mapping for Daily Global Brief (ISO 3166-1 alpha-2).
"""

from .collector import REGIONS

# ISO2 code -> (name, region)
COUNTRY_REGION: dict[str, tuple[str, str]] = {
    # Middle East
    "SA": ("Saudi Arabia", "Middle East"),
    "IR": ("Iran", "Middle East"),
    "IQ": ("Iraq", "Middle East"),
    "SY": ("Syria", "Middle East"),
    "YE": ("Yemen", "Middle East"),
    "JO": ("Jordan", "Middle East"),
    "LB": ("Lebanon", "Middle East"),
    "IL": ("Israel", "Middle East"),
    "PS": ("Palestine", "Middle East"),
    "KW": ("Kuwait", "Middle East"),
    "BH": ("Bahrain", "Middle East"),
    "QA": ("Qatar", "Middle East"),
    "AE": ("United Arab Emirates", "Middle East"),
    "OM": ("Oman", "Middle East"),
    "TR": ("Turkey", "Middle East"),
    "EG": ("Egypt", "Middle East"),  # North Africa / Middle East
    # Europe
    "FR": ("France", "Europe"),
    "DE": ("Germany", "Europe"),
    "GB": ("United Kingdom", "Europe"),
    "IT": ("Italy", "Europe"),
    "ES": ("Spain", "Europe"),
    "PL": ("Poland", "Europe"),
    "UA": ("Ukraine", "Europe"),
    "RO": ("Romania", "Europe"),
    "NL": ("Netherlands", "Europe"),
    "BE": ("Belgium", "Europe"),
    "SE": ("Sweden", "Europe"),
    "NO": ("Norway", "Europe"),
    "FI": ("Finland", "Europe"),
    "GR": ("Greece", "Europe"),
    "PT": ("Portugal", "Europe"),
    "CZ": ("Czech Republic", "Europe"),
    "HU": ("Hungary", "Europe"),
    "AT": ("Austria", "Europe"),
    "CH": ("Switzerland", "Europe"),
    "IE": ("Ireland", "Europe"),
    "RU": ("Russia", "Europe"),
    # Asia
    "CN": ("China", "Asia"),
    "JP": ("Japan", "Asia"),
    "KR": ("South Korea", "Asia"),
    "KP": ("North Korea", "Asia"),
    "IN": ("India", "Asia"),
    "PK": ("Pakistan", "Asia"),
    "BD": ("Bangladesh", "Asia"),
    "ID": ("Indonesia", "Asia"),
    "TH": ("Thailand", "Asia"),
    "VN": ("Vietnam", "Asia"),
    "MY": ("Malaysia", "Asia"),
    "SG": ("Singapore", "Asia"),
    "PH": ("Philippines", "Asia"),
    "MM": ("Myanmar", "Asia"),
    "LK": ("Sri Lanka", "Asia"),
    "NP": ("Nepal", "Asia"),
    "TW": ("Taiwan", "Asia"),
    "HK": ("Hong Kong", "Asia"),
    "KZ": ("Kazakhstan", "Asia"),
    "UZ": ("Uzbekistan", "Asia"),
    # Americas
    "US": ("United States", "Americas"),
    "CA": ("Canada", "Americas"),
    "MX": ("Mexico", "Americas"),
    "BR": ("Brazil", "Americas"),
    "AR": ("Argentina", "Americas"),
    "CL": ("Chile", "Americas"),
    "CO": ("Colombia", "Americas"),
    "PE": ("Peru", "Americas"),
    "VE": ("Venezuela", "Americas"),
    "EC": ("Ecuador", "Americas"),
    "BO": ("Bolivia", "Americas"),
    "PY": ("Paraguay", "Americas"),
    "UY": ("Uruguay", "Americas"),
    "CU": ("Cuba", "Americas"),
    "JM": ("Jamaica", "Americas"),
    "HT": ("Haiti", "Americas"),
    "DO": ("Dominican Republic", "Americas"),
    "CR": ("Costa Rica", "Americas"),
    "PA": ("Panama", "Americas"),
    # Africa
    "ZA": ("South Africa", "Africa"),
    "NG": ("Nigeria", "Africa"),
    "EG": ("Egypt", "Africa"),  # also Middle East
    "KE": ("Kenya", "Africa"),
    "ET": ("Ethiopia", "Africa"),
    "GH": ("Ghana", "Africa"),
    "TZ": ("Tanzania", "Africa"),
    "UG": ("Uganda", "Africa"),
    "MA": ("Morocco", "Africa"),
    "DZ": ("Algeria", "Africa"),
    "TN": ("Tunisia", "Africa"),
    "LY": ("Libya", "Africa"),
    "SN": ("Senegal", "Africa"),
    "CI": ("Côte d'Ivoire", "Africa"),
    "CM": ("Cameroon", "Africa"),
    "ZW": ("Zimbabwe", "Africa"),
    "MZ": ("Mozambique", "Africa"),
    "SD": ("Sudan", "Africa"),
}

# Same data as dict of dicts for collector (meta["name"], meta["region"])
COUNTRIES: dict[str, dict[str, str]] = {
    code: {"name": name, "region": region}
    for code, (name, region) in COUNTRY_REGION.items()
}

# Normalize: Egypt kept in Africa for map; duplicate handled by last wins in dict
# Re-add Egypt under Middle East preference for brief
def get_region(iso2: str) -> str | None:
    """Return region for country code, or None."""
    t = COUNTRY_REGION.get(iso2.upper() if len(iso2) == 2 else None)
    return t[1] if t else None


def get_countries_by_region() -> dict[str, list[tuple[str, str]]]:
    """Return region -> list of (iso2, name)."""
    out: dict[str, list[tuple[str, str]]] = {r: [] for r in REGIONS}
    for iso2, (name, region) in COUNTRY_REGION.items():
        if region in out:
            out[region].append((iso2, name))
    return out

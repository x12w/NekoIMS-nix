import json
import re
import unicodedata

import phonenumbers

from paths import state


def home_region():
    try:
        line = json.loads((state / "line.json").read_text())
        parsed = phonenumbers.parse(line.get("msisdn", ""), None)
        region = phonenumbers.region_code_for_number(parsed)
        return region or phonenumbers.region_code_for_country_code(parsed.country_code)
    except (OSError, ValueError, phonenumbers.NumberParseException):
        pass
    try:
        mcc = json.loads((state / "network.json").read_text())["plmn"][:3]
    except (OSError, ValueError, KeyError):
        return None
    if mcc == "302":
        return "CA"
    if mcc in {"310", "311", "312", "313", "314", "315", "316"}:
        return "US"
    return None


def number(raw, region=None, *, short_codes=True):
    if not isinstance(raw, str):
        return ""
    raw = unicodedata.normalize("NFKC", raw)
    digits = re.sub(r"[\s().-]", "", raw)
    if re.fullmatch(r"\+[1-9][0-9]{1,14}", digits):
        return digits
    if short_codes and re.fullmatch(r"[0-9]{2,6}", digits):
        return digits
    if not region or not re.fullmatch(r"[0-9]{5,17}", digits):
        return ""
    try:
        parsed = phonenumbers.parse(digits, region)
    except phonenumbers.NumberParseException:
        return ""
    if phonenumbers.is_possible_number(parsed):
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    return ""

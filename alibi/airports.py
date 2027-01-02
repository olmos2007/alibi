# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Time zones of airports by their IATA code.

A ticket gives every time in the local time of its airport and does not print the zone. The code does: 'ESB' is
Ankara, whose clock is known. Cities without a code are looked up in the settings of the case; an airport that is in
neither is not guessed, its flight is held for a person."""
from __future__ import annotations

import re

_ZONES = {
    "Asia/Tashkent": "TAS FEG NMA AZN", "Asia/Samarkand": "SKD BHK UGC NCU KSQ TMJ NVI", "Asia/Bishkek": "FRU BSZ OSS",
    "Asia/Almaty": "ALA NQZ TSE CIT KGF PWQ KSN", "Asia/Aqtau": "SCO", "Asia/Aqtobe": "AKX", "Asia/Dushanbe": "DYU LBD", "Asia/Ashgabat": "ASB",
    "Europe/Moscow": "SVO DME VKO ZIA LED KZN AER KRR GOJ MRV", "Asia/Yekaterinburg": "SVX UFA CEK TJM", "Asia/Novosibirsk": "OVB", "Europe/Samara": "KUF",
    "Europe/Istanbul": "IST SAW ESB AYT ADB BJV DLM", "Asia/Dubai": "DXB DWC AUH SHJ RKT", "Asia/Qatar": "DOH", "Asia/Riyadh": "RUH JED DMM MED",
    "Asia/Kuwait": "KWI", "Asia/Bahrain": "BAH", "Asia/Muscat": "MCT", "Asia/Tehran": "IKA THR", "Asia/Jerusalem": "TLV",
    "Asia/Tbilisi": "TBS BUS KUT", "Asia/Yerevan": "EVN", "Asia/Baku": "GYD", "Europe/Minsk": "MSQ", "Europe/Chisinau": "KIV RMO",
    "Europe/Berlin": "FRA MUC BER HAM DUS CGN STR HAJ", "Europe/Paris": "CDG ORY NCE LYS", "Europe/London": "LHR LGW STN LTN LCY MAN EDI",
    "Europe/Amsterdam": "AMS", "Europe/Brussels": "BRU", "Europe/Zurich": "ZRH GVA", "Europe/Vienna": "VIE", "Europe/Rome": "FCO MXP LIN VCE BGY",
    "Europe/Madrid": "MAD BCN", "Europe/Lisbon": "LIS", "Europe/Athens": "ATH", "Europe/Warsaw": "WAW KRK", "Europe/Prague": "PRG",
    "Europe/Budapest": "BUD", "Europe/Bucharest": "OTP", "Europe/Sofia": "SOF", "Europe/Belgrade": "BEG", "Europe/Riga": "RIX", "Europe/Vilnius": "VNO",
    "Europe/Tallinn": "TLL", "Europe/Helsinki": "HEL", "Europe/Stockholm": "ARN", "Europe/Oslo": "OSL", "Europe/Copenhagen": "CPH", "Europe/Dublin": "DUB",
    "Asia/Nicosia": "LCA PFO", "Africa/Cairo": "CAI SSH HRG", "Asia/Kolkata": "DEL BOM BLR", "Asia/Karachi": "ISB LHE KHI", "Asia/Kabul": "KBL",
    "Asia/Shanghai": "PEK PKX PVG SHA CAN URC XIY CTU", "Asia/Hong_Kong": "HKG", "Asia/Seoul": "ICN GMP", "Asia/Tokyo": "NRT HND KIX", "Asia/Bangkok": "BKK HKT",
    "Asia/Singapore": "SIN", "Asia/Kuala_Lumpur": "KUL", "Indian/Maldives": "MLE", "America/New_York": "JFK EWR LGA IAD BOS MIA ATL", "America/Chicago": "ORD",
    "America/Los_Angeles": "LAX SFO SEA", "America/Toronto": "YYZ",
}
AIRPORTS = {code: zone for zone, codes in _ZONES.items() for code in codes.split()}
_CODE = re.compile(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])")


def airport_zones(text: str) -> list[str]:
    """Time zones of the airports `text` gives by code, in the order it names them: 'TAS - IST', 'Ankara (ESB)'. A
    code alone in running text is a word ('SAW', 'CAN') until brackets or a second code say otherwise."""
    found = [m for m in _CODE.finditer(text) if m.group(1) in AIRPORTS]
    if len(found) < 2:
        found = [m for m in found if text.strip() == m.group(1) or text[:m.start()].rstrip().endswith("(") and text[m.end():].lstrip().startswith(")")]
    return [AIRPORTS[m.group(1)] for m in found]

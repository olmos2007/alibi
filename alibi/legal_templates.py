"""Conservative Russian sentence templates for explicit legal facts."""
import re

ID = r"[\w./-]+"
DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
MONEY = r"[0-9]+(?:[.,][0-9]+)?"
PATTERNS = (
    ("authority", re.compile(
        rf"Доверенность (?P<mandate>{ID}): (?P<issuer>{ID}) уполномочивает (?P<signer>{ID}) "
        rf"с (?P<start>{DAY}) по (?P<end>{DAY}), лимит (?P<limit>{MONEY}) (?P<currency>[A-Z]{{3}})\.?")),
    ("contract", re.compile(
        rf"Договор (?P<deal>{ID}): (?P<issuer>{ID}) и (?P<counterparty>{ID}), "
        rf"подписал (?P<signer>{ID}) по доверенности (?P<mandate>{ID}) "
        rf"от имени первой стороны (?P<signed>{DAY}), сумма (?P<amount>{MONEY}) (?P<currency>[A-Z]{{3}})\.?")),
    ("clause", re.compile(
        rf"Договор (?P<deal>{ID}), пункт (?P<clause>{ID}), период (?P<scope>{ID}): (?P<value>.+?)\.?")),
    ("control", re.compile(
        rf"Контролирующее лицо (?P<party>{ID}): (?P<controller>{ID}), с (?P<start>{DAY}) по (?P<end>{DAY})\.?")),
)


def explicit_fact(line):
    for kind, pattern in PATTERNS:
        match = pattern.fullmatch(line.strip())
        if match:
            fact = {"kind":kind, **match.groupdict()}
            for key in ("limit", "amount"):
                if key in fact:
                    fact[key] = fact[key].replace(",", ".")
            return fact
    return None

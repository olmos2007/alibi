# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Graph schema of case.rl. All LLM output is mapped to these labels, kinds and roles.

NODES
  (:Document  {id, path, title, doc_type, sha256, text_lines})
  (:Person    {id, name, aliases, title, login, approval_limit_usd, approval_limit, approval_limit_currency})
  (:Organization {id, name, aliases, registered_on: date, jurisdiction, reg_no})
  (:Account   {id, number, bank, currency})
  (:Location  {id, name, city, lat, lon, kind, access_controlled})
  (:Device    {id, name, kind, serial, hostname})
  (:File      {id, name, path, classification})
  (:Contract  {id, number, value_usd})
  (:Event     {id, kind, at: datetime, end_at: datetime, precision_min, basis,
               topic, summary, amount, currency, physical, interval_scope, derived,
               grounded})
  (:Finding   {id, rule, title, severity, explanation, explanation_source, facts_json})

RELATIONSHIPS
  (Event)-[:INVOLVES {role}]->(Person|Organization)
  (Event)-[:AT]->(Location)
  (Event)-[:ON_DEVICE]->(Device)
  (Event)-[:TOUCHES]->(File)
  (Event)-[:CONCERNS]->(Contract)
  (Event)-[:FROM_ACCOUNT]->(Account)       (Event)-[:TO_ACCOUNT]->(Account)
  (Event)-[:CLAIMED_BY]->(Person)          testimony only: who said it
  (Event)-[:DENIES {relation}]->(entity)   DENIAL events: what the claimant denied
  (Event)-[:SOURCED_FROM {quote, line, grounded}]->(Document)
  (Event)-[:DERIVED_FROM]->(Event)         ON_SITE intervals built from badge pairs
  (Account)-[:PAID {event_id, amount, at}]->(Account)    money-flow projection
  (Person)-[:EMPLOYED_BY {title}]->(Organization)
  (Person)-[:DIRECTOR_OF {since}]->(Organization)
  (Person)-[:OWNS {share_pct}]->(Organization)
  (Person)-[:RELATED_TO {kind}]->(Person)
  (Organization|Person)-[:HOLDS]->(Account)
  (Device)-[:ISSUED_TO {since}]->(Person)
  (Device)-[:LOCATED_IN]->(Location)
  (Organization)-[:PARTY_TO {role}]->(Contract)
  (any)-[:MENTIONED_IN]->(Document)
  (Finding)-[:EVIDENCE]->(Event)           (Finding)-[:IMPLICATES]->(entity)
  every fact relationship also carries {doc, quote} provenance.
"""

ENTITY_LABELS = ["Person", "Organization", "Account", "Location", "Device", "File", "Contract"]

RELATION_TYPES = {
    # type: (from labels, to labels)
    "EMPLOYED_BY": (["Person"], ["Organization"]),
    "DIRECTOR_OF": (["Person"], ["Organization"]),
    "OWNS": (["Person", "Organization"], ["Organization"]),
    "RELATED_TO": (["Person"], ["Person"]),
    "HOLDS": (["Organization", "Person"], ["Account"]),
    "ISSUED_TO": (["Device"], ["Person"]),
    "LOCATED_IN": (["Device"], ["Location"]),
    "PARTY_TO": (["Organization"], ["Contract"]),
}

# Properties ALIBI sets itself. The model's "props" may not name them: they would overwrite an
# entity's identity, a fact's provenance (the quote checked against the document, its document and
# line, whether the rules may use it) or a place's gazetteer data, which the presence and travel
# rules read.
PIPELINE_PROPS = {
    "entity": frozenset({"id", "name", "aliases", "by_hand"}),
    "relation": frozenset({"doc", "quote", "line", "grounded", "admissible", "field_status_json", "entered_by"}),
    "Location": frozenset({"kind", "access_controlled", "lat", "lon", "city"}),
}

# what the rules read from a person or a company itself (R3, R7); a person may give it by hand, and then it stays
RULE_VALUES = ("approval_limit", "approval_limit_currency", "approval_limit_usd", "registered_on")

# kind -> (physical, interval_scope)
#   physical: participants were at the event's location at that time
#   interval_scope: for at..end_at events, conflict level - 'site' or 'city'
EVENT_KINDS = {
    # access control
    "BADGE_IN": (True, None),          # building entry reader
    "BADGE_OUT": (True, None),         # building exit reader
    "BADGE_DOOR": (True, None),        # internal door inside a building
    "ARRIVAL": (True, None),           # someone says/records arriving at a site
    "DEPARTURE": (True, None),         # someone says/records leaving a site
    # in-person activity
    "MEETING": (True, None),
    "SIGNATURE": (True, None),
    "IN_PERSON_FILING": (True, None),  # documents submitted / executed in person
    "SIGHTING": (True, None),          # a witness saw someone somewhere
    "BOARDING": (True, None),
    # IT
    "LOGIN": (True, None),             # interactive console logon (physical)
    "LOGOFF": (True, None),
    "FILE_ACCESS": (True, None),
    "FILE_COPY": (True, None),
    "USB_MOUNT": (True, None),
    "USB_REMOVE": (True, None),
    "VPN_LOGIN": (True, None),         # located by GeoIP / user statement
    "VPN_LOGOUT": (True, None),
    # intervals
    "FLIGHT": (True, "site"),
    "STAY": (True, "city"),
    "ON_SITE": (True, "site"),         # derived from BADGE_IN/BADGE_OUT pairs
    # non-physical
    "PAYMENT": (False, None),
    "APPROVAL": (False, None),
    "JOURNAL_ENTRY": (False, None),
    "VENDOR_CREATED": (False, None),
    "VENDOR_UPDATED": (False, None),
    "REGISTRATION": (False, None),
    "MESSAGE": (False, None),
    "CREDENTIAL_SHARED": (False, None),
    "DISCLOSURE": (False, None),
    "INTEREST_DECLARATION": (False, None),  # a person declares a tie to an organisation (conflict-of-interest register)
    "DENIAL": (False, None),
    "ADMISSION": (False, None),
    "OTHER": (False, None),
}

# roles that mean "was physically there"
PHYSICAL_ROLES = ["actor", "attendee", "signer", "credential", "holder", "passenger", "guest"]
ALL_ROLES = PHYSICAL_ROLES + [
    "approver", "requester", "poster", "sender", "recipient", "payer", "payee",
    "party", "subject", "claimant", "witness", "mentioned",
]

# The layout of a case file. 1: cases made before it was recorded. 2: bank references and review notes on
# payments, page starts of PDF documents. 3: the settings of the case (time zone, places, rule thresholds).
# A higher number is a newer program's file: it is read, not written.
SCHEMA_VERSION = 3

DEFAULT_TZ = "+05:00"   # the demo case's (Tashkent); another case gives its own in case_settings.json

DDL = [
    "CREATE CONSTRAINT person_id IF NOT EXISTS FOR (n:Person) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT org_id IF NOT EXISTS FOR (n:Organization) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT account_id IF NOT EXISTS FOR (n:Account) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT location_id IF NOT EXISTS FOR (n:Location) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT device_id IF NOT EXISTS FOR (n:Device) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT file_id IF NOT EXISTS FOR (n:File) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT contract_id IF NOT EXISTS FOR (n:Contract) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT event_id IF NOT EXISTS FOR (n:Event) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT document_id IF NOT EXISTS FOR (n:Document) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT finding_id IF NOT EXISTS FOR (n:Finding) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT rulerun_id IF NOT EXISTS FOR (n:RuleRun) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT audit_seq IF NOT EXISTS FOR (n:AuditEntry) REQUIRE n.seq IS UNIQUE",
    "CREATE INDEX event_kind IF NOT EXISTS FOR (n:Event) ON (n.kind)",
]


def label_for_id(entity_id: str) -> str | None:
    """Label from the id prefix (person:, org:, acct:, ...); None for anything else, a missing id included."""
    if not isinstance(entity_id, str):
        return None
    prefix = entity_id.split(":", 1)[0]
    return {
        "person": "Person", "org": "Organization", "acct": "Account", "loc": "Location",
        "flight": "Location", "device": "Device", "file": "File", "contract": "Contract",
    }.get(prefix)

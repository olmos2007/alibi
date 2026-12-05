"""Graph schema for the forensic case file (case.rl).

Everything the LLM extracts is normalised into this vocabulary before it reaches
Relate, so the anomaly rules can rely on a fixed set of labels, kinds and roles.

NODES
  (:Document  {id, path, title, doc_type, sha256, text_lines})
  (:Person    {id, name, aliases, title, login, approval_limit_usd})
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
    # type: (allowed from labels, allowed to labels)
    "EMPLOYED_BY": (["Person"], ["Organization"]),
    "DIRECTOR_OF": (["Person"], ["Organization"]),
    "OWNS": (["Person", "Organization"], ["Organization"]),
    "RELATED_TO": (["Person"], ["Person"]),
    "HOLDS": (["Organization", "Person"], ["Account"]),
    "ISSUED_TO": (["Device"], ["Person"]),
    "LOCATED_IN": (["Device"], ["Location"]),
    "PARTY_TO": (["Organization"], ["Contract"]),
}

# Event kinds -> (physical, interval_scope)
#   physical: the event implies that the participants (with a physical role) were at
#             event.location at event.at.
#   interval_scope: for interval events (at..end_at), whether presence elsewhere conflicts
#             at 'site' level (flight, badge on-site window) or 'city' level (hotel stay).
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
    "DENIAL": (False, None),
    "ADMISSION": (False, None),
    "OTHER": (False, None),
}

# Participant roles that place a person physically at the event location.
PHYSICAL_ROLES = ["actor", "attendee", "signer", "credential", "holder", "passenger", "guest"]
ALL_ROLES = PHYSICAL_ROLES + [
    "approver", "requester", "poster", "sender", "recipient", "payer", "payee",
    "party", "subject", "claimant", "witness", "mentioned",
]

DEFAULT_TZ = "+05:00"   # case-local time zone (Tashkent) when a source gives none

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
    "CREATE INDEX event_kind IF NOT EXISTS FOR (n:Event) ON (n.kind)",
]


def label_for_id(entity_id: str) -> str | None:
    """Entity ids are typed by prefix: person:..., org:..., acct:..., loc:..., device:..., file:..., contract:..."""
    prefix = entity_id.split(":", 1)[0]
    return {
        "person": "Person", "org": "Organization", "acct": "Account", "loc": "Location",
        "flight": "Location", "device": "Device", "file": "File", "contract": "Contract",
    }.get(prefix)

# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Anomaly engine: deterministic Cypher rules over case.rl, no LLM.

Each hit is saved in the graph as a (:Finding) linked to its evidence events and to the (:RuleRun)
that produced it (time, code commit, SHA-256 of the rules' queries and thresholds).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from . import audit, graph
from .schema import RELATION_TYPES, label_for_id

DENIAL_PHRASE = {"RELATED_TO": "any personal tie to", "OWNS": "owning shares in",
                 "ISSUED_TO": "having", "DIRECTOR_OF": "directing"}

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def fmt_dt(v) -> str:
    if isinstance(v, datetime):
        off = v.strftime("%z")
        off = f"{off[:3]}:{off[3:]}" if off else ""
        return v.strftime("%d.%m.%Y %H:%M") + (f" (UTC{off})" if off else "")
    return str(v)


def money(v, currency: str | None) -> str:
    return f"{currency or '?'} {v:,.0f}" if isinstance(v, (int, float)) else str(v)


def _sums(payments: list) -> list[str]:
    """[[currency, amount], ...] added up in each currency: dollars and soums do not make one sum."""
    totals: dict = {}
    for currency, amount in payments:
        totals[currency] = totals.get(currency, 0) + amount
    return [money(v, c) for c, v in totals.items()]


def _by_hand(what: str, note: str | None) -> str:
    """Said with a finding that rests on a value a person gave, not a document (by_hand.py)."""
    return f" {what} was {note}." if note else ""


# Money-path checks shared by both R4 queries. A hop i is accepted only if
#   - it is in the same currency as the first hop (no FX rates in the case, so mixed paths are skipped)
#   - it is not earlier than the previous hop
#   - its account had already received, within the window, at least (1 - tol) of the amount sent on:
#     money cannot be passed on before it arrives. `fed_from` limits that inflow to the previous
#     account of the path (round trip) or allows any sender (first hop of a kickback).
def _hop_funded(first: int, fed_from_path: bool) -> str:
    sender = "AND u = ns[i - 1] " if fed_from_path else ""
    return f"""all(i IN range({first}, size(rs) - 1) WHERE
        coalesce(rs[i].currency, '') = coalesce(rs[0].currency, '')
        AND (i = 0 OR rs[i - 1].at <= rs[i].at)
        AND rs[i].amount * (1 - $tol) <= reduce(s = 0.0, x IN
              [(u:Account)-[y:PAID]->(v:Account) WHERE v = ns[i] {sender}AND y.at <= rs[i].at
                 AND y.at >= rs[i].at - duration({{days: $window_days}})
                 AND coalesce(y.currency, '') = coalesce(rs[0].currency, '') | y.amount] | s + x))"""


@dataclass
class Rule:
    id: str
    name: str
    severity: str
    question: str                       # the forensic question the rule answers
    cypher: str
    render: Callable[[dict], dict]      # row -> {title, evidence, subjects, explanation, facts}
    params: dict = field(default_factory=dict)
    check: str = ""                     # sub-check label when one rule has several queries
    required_labels: tuple[str, ...] = ()  # mandatory positive matches in every query branch
    required_event_kinds: tuple[str, ...] = ()  # each kind must occur at least once


PRESENCE_Q = 'Is a person placed somewhere that a record rules out: outside the building per the badge log, or elsewhere during a flight, hotel stay or on-site interval?'
MONEY_Q = 'Does money move along a suspicious chain of accounts: back to where it started, or from a vendor back to the person who approved its payments?'


# --- R1 Impossible travel between two RECORDED physical events ---
# A pair with a record made during the person's recorded flight is left to R2.
# Uncertainty is given to the person, never to the accusation:
#   time      - both timestamps widened by their precision_min
#   place     - each location may be off by loc_slack_km (city-level coordinates)
#   transport - the trip is possible if EITHER ground (door to door) OR air (cruise speed plus
#               fixed overhead for airports, boarding, transfers) fits in the available time
R1 = Rule(
    "R1", "Impossible travel", "high",
    "Do two records place the same person in two places too far apart for the time between them?",
    """
    MATCH (p:Person)<-[r1:INVOLVES]-(a:Event {basis: 'record', physical: true})-[:AT]->(la:Location),
          (p)<-[r2:INVOLVES]-(b:Event {basis: 'record', physical: true})-[:AT]->(lb:Location)
    WHERE r1.physical AND r2.physical AND a.interval_scope IS NULL AND b.interval_scope IS NULL
      AND a.at < b.at AND la <> lb AND la.lat IS NOT NULL AND lb.lat IS NOT NULL
      // a record made while the person was on a recorded flight is R2's case, not a travel-time question
      AND NOT EXISTS { MATCH (f:Event {kind: 'FLIGHT', basis: 'record'})-[:INVOLVES]->(p)
                       WHERE (f.at <= a.at AND a.at <= f.end_at) OR (f.at <= b.at AND b.at <= f.end_at) }
    WITH p, a, b, la, lb,
         point.distance(point({latitude: la.lat, longitude: la.lon}),
                        point({latitude: lb.lat, longitude: lb.lon})) / 1000.0 - 2 * $loc_slack_km AS km,
         (duration.inSeconds(a.at, b.at).seconds
            + 60 * (coalesce(a.precision_min, 0) + coalesce(b.precision_min, 0))) / 3600.0 AS hours
    WITH p, a, b, la, lb, km, hours,
         km / $ground_kmh AS ground_h, $air_overhead_h + km / $air_kmh AS air_h
    WHERE km > 0 AND hours < ground_h AND hours < air_h
    RETURN p.id AS person, p.name AS name, a.id AS a_id, b.id AS b_id, a.kind AS a_kind, b.kind AS b_kind,
           a.at AS a_at, b.at AS b_at, la.name AS a_loc, lb.name AS b_loc,
           round(km) AS km, round(hours * 60) AS minutes,
           round(CASE WHEN ground_h < air_h THEN ground_h ELSE air_h END * 60) AS needed_min
    ORDER BY a.at
    """,
    lambda r: {
        "title": f"{r['name']} recorded in {r['a_loc']} and {r['b_loc']} {int(r['minutes'])} min apart",
        "evidence": [r["a_id"], r["b_id"]], "subjects": [r["person"]],
        "facts": {"km": r["km"], "minutes": r["minutes"], "fastest_trip_min": r["needed_min"]},
        "explanation": (
            f"{r['a_kind']} at {r['a_loc']} on {fmt_dt(r['a_at'])} and {r['b_kind']} at {r['b_loc']} on "
            f"{fmt_dt(r['b_at'])} are both records. Even with the time uncertainty of both records, location "
            f"slack and the fastest plausible transport, the trip needs about {int(r['needed_min'])} min; "
            f"only {int(r['minutes'])} min are available. This is a signal, not a verdict: one of the records may "
            f"not reflect {r['name']} being there in person (proxy, forged signature, shared credentials) or may "
            f"carry a wrong timestamp or time zone. Check both originals."),
    },
    # Defaults; a case with charter flights or a border crossing may need other values.
    {"ground_kmh": 120, "air_kmh": 900, "air_overhead_h": 2.0, "loc_slack_km": 5},
    required_labels=('Person', 'Location'),
)

# --- R2 Presence conflict (a): testimony vs. the building's badge log ---
R2_BADGE = Rule(
    "R2", "Presence conflict", "high",
    PRESENCE_Q,
    """
    CALL () {
      // A. claimed presence while the badge log shows the person outside the building
      MATCH (t:Event {basis: 'testimony', physical: true})-[r:INVOLVES]->(p:Person),
            (t)-[:AT]->(l:Location {access_controlled: true})
      WHERE r.physical AND NOT t.kind IN ['DEPARTURE', 'ARRIVAL'] AND t.interval_scope IS NULL
      WITH t, p, l, t.at - duration({minutes: coalesce(t.precision_min, 0)}) AS lo,
                    t.at + duration({minutes: coalesce(t.precision_min, 0)}) AS hi
      MATCH (b:Event {basis: 'record'})-[:INVOLVES]->(p), (b)-[:AT]->(l)
      WHERE b.kind IN ['BADGE_IN', 'BADGE_OUT'] AND date(b.at) = date(t.at)
      WITH t, p, l, lo, hi, b ORDER BY b.at
      WITH t, p, l, lo, hi, collect(b) AS badges
      WHERE NOT EXISTS {
        MATCH (s:Event {kind: 'ON_SITE'})-[:INVOLVES]->(p), (s)-[:AT]->(l)
        WHERE s.at <= hi AND s.end_at >= lo }
        // an entry with no exit after it, or an exit with no entry before it: the log does not say
        // whether the person was inside, so it contradicts nothing
        AND none(i IN range(0, size(badges) - 1) WHERE badges[i].kind = 'BADGE_IN' AND badges[i].at <= hi
                 AND (i = size(badges) - 1 OR (badges[i + 1].kind = 'BADGE_IN' AND badges[i + 1].at >= lo)))
        AND none(i IN range(0, size(badges) - 1) WHERE badges[i].kind = 'BADGE_OUT' AND badges[i].at >= lo
                 AND (i = 0 OR (badges[i - 1].kind = 'BADGE_OUT' AND badges[i - 1].at <= hi)))
      RETURN 'presence' AS variant, t, p, l, badges, null AS ref, null AS gap_min
      UNION
      // B. claimed arrival/departure time far from the recorded first IN / last OUT
      MATCH (t:Event {basis: 'testimony'})-[:INVOLVES]->(p:Person), (t)-[:AT]->(l:Location {access_controlled: true})
      WHERE t.kind IN ['DEPARTURE', 'ARRIVAL']
      MATCH (b:Event {basis: 'record'})-[:INVOLVES]->(p), (b)-[:AT]->(l)
      WHERE b.kind = CASE t.kind WHEN 'DEPARTURE' THEN 'BADGE_OUT' ELSE 'BADGE_IN' END
        AND date(b.at) = date(t.at)
      WITH t, p, l, b ORDER BY b.at
      WITH t, p, l, collect(b) AS badges
      WITH t, p, l, badges, CASE t.kind WHEN 'DEPARTURE' THEN badges[-1] ELSE badges[0] END AS ref
      WITH t, p, l, badges, ref, abs(duration.inSeconds(t.at, ref.at).seconds) / 60 AS gap_min
      // the time fits no recorded exit (entry) of that day, and the last exit (first entry) is known
      WHERE all(b IN badges WHERE abs(duration.inSeconds(t.at, b.at).seconds) / 60 > coalesce(t.precision_min, 0) + $tolerance_min)
        AND NOT EXISTS {
          MATCH (x:Event {basis: 'record'})-[:INVOLVES]->(p), (x)-[:AT]->(l)
          WHERE date(x.at) = date(t.at)
            AND ((t.kind = 'DEPARTURE' AND x.kind = 'BADGE_IN' AND x.at > ref.at)
                 OR (t.kind = 'ARRIVAL' AND x.kind = 'BADGE_OUT' AND x.at < ref.at)) }
      RETURN 'timing' AS variant, t, p, l, badges, ref, gap_min
    }
    MATCH (t)-[:CLAIMED_BY]->(c:Person), (t)-[src:SOURCED_FROM]->(d:Document)
    RETURN variant, src.quote AS quote, d.id AS doc, t.id AS claim_id, t.kind AS kind, t.at AS claimed_at, t.precision_min AS prec, t.summary AS summary,
           c.id AS claimant, c.name AS claimant_name, p.id AS person, p.name AS name, l.name AS loc,
           [b IN badges | b.id] AS badge_ids,
           [b IN badges WHERE b.kind = 'BADGE_IN'][0].at AS first_in,
           [b IN badges WHERE b.kind = 'BADGE_OUT'][-1].at AS last_out,
           CASE WHEN ref IS NULL THEN null ELSE ref.id END AS ref_id,
           CASE WHEN ref IS NULL THEN null ELSE ref.at END AS ref_at, gap_min
    ORDER BY claimed_at
    """,
    lambda r: {
        "title": ((f"{r['name']} claims to have been in {r['loc'].split(',')[0]} at {fmt_dt(r['claimed_at'])[:16]} - badge log says otherwise"
                   if r["claimant"] == r["person"] else
                   f"{r['claimant_name']} places {r['name']} in {r['loc'].split(',')[0]} at {fmt_dt(r['claimed_at'])[:16]} - badge log says otherwise")
                  if r["variant"] == "presence" else
                  f"{r['claimant_name']}: {r['kind'].lower()} at {fmt_dt(r['claimed_at'])[11:16]}, badge log: {fmt_dt(r['ref_at'])[11:16]}"),
        "evidence": [r["claim_id"]] + ([r["ref_id"]] if r.get("ref_id") else r["badge_ids"][:2]),
        "subjects": [r["person"]] + ([r["claimant"]] if r["claimant"] != r["person"] else []),
        "facts": {"variant": r["variant"], "gap_min": r["gap_min"]},
        "explanation": (
            f"{r['claimant_name']} ({r['doc']}): \"{r['quote']}\". The access-control system of {r['loc']} "
            f"records {r['name']}'s first entry that day at {fmt_dt(r['first_in'])} "
            f"and last exit at {fmt_dt(r['last_out'])}. The claimed time falls outside every recorded "
            f"on-site interval: by the log, {r['name']} was not inside the building then."
            if r["variant"] == "presence" else
            f"{r['claimant_name']} ({r['doc']}): \"{r['quote']}\" (taken as +/-{r['prec']} min). The turnstile "
            f"recorded the {'last exit' if r['kind'] == 'DEPARTURE' else 'first entry'} at {fmt_dt(r['ref_at'])} - "
            f"{int(r['gap_min'])} min away from the claim. The statement does not match the record."),
    },
    {"tolerance_min": 15},
    "badge log",
    required_labels=('Person', 'Location'),
)

# --- R3 Activity with an organisation before it legally existed ---
R3 = Rule(
    "R3", "Ghost counterparty", "high",
    "Did anyone sign with, pay, or onboard an organisation before its date of registration?",
    """
    MATCH (o:Organization) WHERE o.registered_on IS NOT NULL
    CALL (o) {
      MATCH (e:Event {basis: 'record'})-[:INVOLVES]->(o) RETURN e
      UNION
      MATCH (e:Event {basis: 'record'})-[:TO_ACCOUNT|FROM_ACCOUNT]->(:Account)<-[:HOLDS]-(o) RETURN e
    }
    // the latest moment the record allows is still before the registration day
    WITH o, e, CASE WHEN coalesce(e.precision_min, 0) > 0 THEN 60 * e.precision_min - 1 ELSE 0 END AS slack_s
    // founders sign and file at a notary or a service centre before the day of registration: that is how it is done
    WITH o, e WHERE date(e.at + duration({seconds: slack_s})) < o.registered_on AND NOT e.kind IN ['REGISTRATION', 'IN_PERSON_FILING']
    WITH o, e ORDER BY e.at
    WITH o, collect(DISTINCT e) AS evs
    RETURN o.id AS org, o.name AS name, o.registered_on AS registered_on, o.by_hand AS by_hand,
           [x IN evs | x.id] AS evidence, [x IN evs | x.kind + ' ' + toString(date(x.at))] AS items,
           evs[0].at AS first_at, [x IN evs WHERE x.kind = 'PAYMENT' AND x.amount IS NOT NULL | [x.currency, x.amount]] AS payments
    """,
    lambda r: {
        "title": f"{r['name']}: {len(r['evidence'])} recorded dealings before it was registered ({r['registered_on']})",
        "evidence": r["evidence"], "subjects": [r["org"]],
        "facts": {"registered_on": str(r["registered_on"]), "items": r["items"], "paid_before_registration": _sums(r["payments"])},
        "explanation": (
            f"The state register gives {r['name']} a registration date of {r['registered_on']}, but the records show "
            f"{len(r['evidence'])} dealings with it before that date, the first on {fmt_dt(r['first_at'])}: "
            f"{'; '.join(r['items'])}. "
            + (f"{' and '.join(_sums(r['payments']))} was paid to it before it legally existed. " if r["payments"] else "")
            + "A contract or payment with a non-existent entity means the counterparty was set up after the deal "
              "was already decided - typical of a shell vendor." + _by_hand("The date of registration", r["by_hand"])),
    },
    required_labels=('Organization',),
)

# --- R4 Suspicious money paths (a): round trip back to the origin account ---
R4_LOOP = Rule(
    "R4", "Suspicious money paths", "critical",
    MONEY_Q,
    """
    MATCH path = (a:Account)-[:PAID*3..6]->(a)
    WITH path, relationships(path) AS rs, nodes(path) AS ns
    WHERE duration.inSeconds(rs[0].at, rs[-1].at).seconds <= $window_days * 86400
      AND """ + _hop_funded(1, True) + """
    WITH [n IN nodes(path) | n.id] AS ring,
         [n IN nodes(path) | coalesce([(o)-[:HOLDS]->(n) | o.name][0], n.id)] AS holders, rs
    WITH ring, holders, collect(rs) AS variants
    UNWIND variants AS v
    UNWIND v AS r
    WITH ring, holders, size(variants) AS n_variants, collect(DISTINCT r.event_id) AS evidence,
         [x IN variants[0] | x.amount] AS amounts, variants[0][0].currency AS currency,
         variants[0][0].at AS start_at, variants[0][-1].at AS end_at
    RETURN ring, holders, evidence, n_variants, amounts, currency, start_at, end_at
    """,
    lambda r: {
        "title": "Money round-trip: " + " -> ".join(r["holders"]),
        "evidence": r["evidence"], "subjects": r["ring"][:-1],
        "facts": {"ring": r["holders"], "amounts": r["amounts"], "paths": r["n_variants"]},
        "explanation": (
            f"Funds leave {r['holders'][0]} on {fmt_dt(r['start_at'])} and return to it on {fmt_dt(r['end_at'])} via "
            f"{', '.join(r['holders'][1:-1])}. Hop amounts on one path: {', '.join(money(a, r['currency']) for a in r['amounts'])}. "
            f"Every hop is in {r['currency']}, is not dated before the previous one, and is covered by money the account had "
            f"just received from the previous one. Money returning to its origin is a known round-tripping pattern "
            f"(fake revenue or siphoning); it is a signal to check against contracts and invoices, not a verdict."),
    },
    {"window_days": 45, "tol": 0.01},
    "round trip",
    required_labels=('Account',),
)

# --- R2 Presence conflict (b): placed elsewhere during a flight, hotel stay or on-site interval ---
R2_INTERVAL = Rule(
    "R2", "Presence conflict", "high",
    PRESENCE_Q,
    """
    MATCH (i:Event {basis: 'record'})-[ri:INVOLVES]->(p:Person), (i)-[:AT]->(li:Location)
    WHERE i.interval_scope IS NOT NULL AND i.end_at IS NOT NULL AND ri.physical
    MATCH (e:Event {physical: true})-[re:INVOLVES]->(p), (e)-[:AT]->(le:Location)
    WHERE re.physical AND e <> i AND e.interval_scope IS NULL
      AND e.at - duration({minutes: coalesce(e.precision_min, 0) + coalesce(i.precision_min, 0)}) >= i.at
      AND e.at + duration({minutes: coalesce(e.precision_min, 0) + coalesce(i.precision_min, 0)}) <= i.end_at
      AND CASE i.interval_scope
            WHEN 'city' THEN le.city IS NOT NULL AND li.city IS NOT NULL AND le.city <> li.city
            ELSE le <> li END
      AND NOT EXISTS { (i)-[:DERIVED_FROM]->(e) }
    OPTIONAL MATCH (e)-[:CLAIMED_BY]->(c:Person)
    WITH i, p, li, e, le, re, c ORDER BY e.at
    WITH i, p, li, collect({id: e.id, kind: e.kind, at: e.at, loc: le.name, basis: e.basis, role: re.role,
                            claimant: c.name, claimant_id: c.id, summary: e.summary}) AS hits
    RETURN i.id AS interval_id, i.kind AS interval_kind, i.at AS i_from, i.end_at AS i_to, li.name AS i_loc,
           li.city AS i_city, i.interval_scope AS scope, p.id AS person, p.name AS name, hits
    ORDER BY i.at
    """,
    lambda r: {
        "title": (f"{r['name']}'s login used at {r['hits'][0]['loc'].split(',')[0]} while its owner was on {r['i_loc']}" if r["interval_kind"] == "FLIGHT" and any(h["role"] == "credential" for h in r["hits"]) else
                  f"{r['name']} placed at {r['hits'][0]['loc'].split(',')[0]} while on {r['i_loc']}" if r["interval_kind"] == "FLIGHT" else
                  f"{r['name']} placed at {r['hits'][0]['loc'].split(',')[0]} while inside {r['i_loc'].split(',')[0]}" if r["interval_kind"] == "ON_SITE" else
                  f"{r['name']} placed in {r['hits'][0]['loc'].split(',')[0]} while staying in {r['i_city']}"),
        "evidence": [r["interval_id"]] + [h["id"] for h in r["hits"]],
        # only others' statements conflict -> their authors are the subject
        "subjects": ([r["person"]] if any(h["basis"] == "record" or h["claimant_id"] == r["person"] for h in r["hits"])
                     else sorted({h["claimant_id"] for h in r["hits"] if h["claimant_id"]})),
        "facts": {"interval": r["interval_kind"], "hits": len(r["hits"]),
                  "credential_use": any(h["role"] == "credential" for h in r["hits"])},
        "explanation": (
            f"Record: {r['name']} - {r['interval_kind'].replace('_', '-').lower()} at {r['i_loc']} from {fmt_dt(r['i_from'])} "
            f"to {fmt_dt(r['i_to'])}. During that window: "
            + "; ".join(
                f"{h['kind']} at {h['loc']} {fmt_dt(h['at'])[11:]}"
                + (f" (claimed by {h['claimant']})" if h["basis"] == "testimony" else f" ({h['role']})")
                for h in r["hits"])
            + ". "
            + ("These actions used the person's credentials while a record places the person elsewhere: someone "
               "else may have used them, or the session was opened remotely. Check how the session was opened and "
               "who knew the password." if any(h["role"] == "credential" for h in r["hits"]) else
               "Both cannot be true. Check the original record and ask how the speaker knows.")),
    },
    check="alibi interval",
    required_labels=('Person', 'Location'),
)

# --- R5 Contradictory accounts of the same event ---
# A person can come and go twice in a day. Two arrivals told in one statement are two arrivals, and a witness who
# agrees with either of them contradicts neither.
R5 = Rule(
    "R5", "Contradictory accounts", "medium",
    "Do statements about the same event disagree on when or where it happened?",
    """
    MATCH (a:Event {basis: 'testimony'}), (b:Event {basis: 'testimony'})
    WHERE a.kind = b.kind AND a.id < b.id
      AND ((a.topic IS NOT NULL AND a.topic = b.topic)
           OR EXISTS { (a)-[:CONCERNS]->(:Contract)<-[:CONCERNS]-(b) })
      AND EXISTS { (a)-[:INVOLVES]->(x:Person)<-[:INVOLVES]-(b) }
    OPTIONAL MATCH (a)-[:AT]->(la:Location)
    OPTIONAL MATCH (b)-[:AT]->(lb:Location)
    WITH a, b, la, lb, abs(duration.inSeconds(a.at, b.at).seconds) / 60 AS gap
    WHERE (gap > coalesce(a.precision_min, 0) + coalesce(b.precision_min, 0) + $tolerance_min
       OR (la IS NOT NULL AND lb IS NOT NULL AND la <> lb))
      AND NOT (a.kind IN ['ARRIVAL', 'DEPARTURE'] AND (
            EXISTS { MATCH (a)-[:SOURCED_FROM]->(:Document)<-[:SOURCED_FROM]-(b) }
         OR EXISTS { MATCH (a)-[:SOURCED_FROM]->(:Document)<-[:SOURCED_FROM]-(c:Event {basis: 'testimony'})
                     WHERE c.kind = a.kind AND c.topic = a.topic AND c.id <> a.id
                       AND abs(duration.inSeconds(c.at, b.at).seconds) / 60 <= coalesce(c.precision_min, 0) + coalesce(b.precision_min, 0) + $tolerance_min }
         OR EXISTS { MATCH (b)-[:SOURCED_FROM]->(:Document)<-[:SOURCED_FROM]-(c:Event {basis: 'testimony'})
                     WHERE c.kind = b.kind AND c.topic = b.topic AND c.id <> b.id
                       AND abs(duration.inSeconds(c.at, a.at).seconds) / 60 <= coalesce(c.precision_min, 0) + coalesce(a.precision_min, 0) + $tolerance_min }))
    WITH coalesce(a.topic, a.kind) AS topic, a, b, la, lb
    UNWIND [[a, la], [b, lb]] AS pair
    WITH topic, pair[0] AS e, pair[1] AS l
    MATCH (e)-[:CLAIMED_BY]->(c:Person), (e)-[s:SOURCED_FROM]->(d:Document)
    WITH topic, e, l, c, d ORDER BY d.id, e.at
    WITH topic, collect(DISTINCT {id: e.id, at: e.at, loc: l.name, who: c.name, doc: d.id}) AS versions
    RETURN topic, versions
    """,
    lambda r: {
        "title": f"{len(r['versions'])} irreconcilable versions of '{r['topic']}'",
        "evidence": [v["id"] for v in r["versions"]], "subjects": [],
        "facts": {"versions": [{"who": v["who"], "at": fmt_dt(v["at"]), "where": v["loc"], "doc": v["doc"]} for v in r["versions"]]},
        "explanation": (
            "The same event is described in mutually exclusive ways: "
            + "; ".join(f"{v['who']} ({v['doc'][:2]}): {fmt_dt(v['at'])[11:16]} at {v['loc'] or 'unspecified place'}"
                        for v in r["versions"])
            + ". At most one version can be true; a story that changes after the speaker is confronted with "
              "records is a strong credibility signal."),
    },
    {"tolerance_min": 10},
    required_labels=('Person',),
)

# --- R6 Approver tied to the payee ---
# A related-party tie is not misconduct by itself: it matters if nobody declared it. The case files are
# the only register ALIBI sees, so an approval is skipped when an INTEREST_DECLARATION by the approver
# naming the payee was recorded before it; otherwise the finding says no declaration was found.
def _r6_render(r: dict) -> dict:
    cur = r["currencies"][0] if len(set(r["currencies"])) == 1 else None
    total = money(r["total"], cur) if cur else ", ".join(
        money(a, c) for a, c in zip(r["amounts"], r["currencies"]))
    roles = " and ".join({"DIRECTOR_OF": "director", "OWNS": "owner"}[t] for t in sorted(r["ties"]))
    tie = f"{r['owner_name']} is recorded as {roles} of {r['org_name']} ({', '.join(r['tie_docs'])})"
    # The kind of a family tie is often missing: the output schema does not ask for it, and no model run
    # so far has given one. A model may also write it as a number or a list. Only a non-empty text
    # names the tie; without one the finding says the people are related and that the kind is not stated.
    kinds = [k for k in r["kinds"] if isinstance(k, str) and k.strip()]
    if r["owner"] == r["approver"]:
        runner = "the approver"
    elif kinds:
        runner = f"the approver's {kinds[0].split(' (')[0]}"
        tie += f" and as {r['approver_name']}'s {kinds[0]} ({', '.join(r['rel_docs'])})"
    else:
        runner = "a relative of the approver"
        tie += f" and as related to {r['approver_name']}, kind of tie not stated ({', '.join(r['rel_docs'])})"
    return {
        "title": f"{r['approver_name']} approved {total} to {r['org_name']}, run by {runner}",
        "evidence": r["evidence"], "subjects": [r["approver"], r["owner"], r["org"]],
        "facts": {"ties": r["ties"], "relationship": kinds, "total": r["total"] if cur else None,
                  "currency": cur, "declared": False},
        "explanation": (
            f"{r['approver_name']} approved {len(r['evidence'])} payment(s) totalling {total} to {r['org_name']}. "
            f"{tie}. No declaration of this interest was found in the case files before these approvals. "
            f"This is a potential conflict of interest, not proof of misconduct: check the company's "
            f"declarations register and whether someone else co-approved."),
    }


R6 = Rule(
    "R6", "Potential conflict of interest", "critical",
    "Did someone approve payments to an organisation owned or run by themselves or a relative, without a recorded declaration?",
    """
    MATCH (p:Person)<-[:INVOLVES {role: 'approver'}]-(a:Event {kind: 'APPROVAL'})-[:INVOLVES {role: 'payee'}]->(o:Organization)
    WHERE NOT EXISTS {
      MATCH (d:Event {kind: 'INTEREST_DECLARATION', basis: 'record'})-[:INVOLVES]->(p), (d)-[:INVOLVES]->(o)
      // the uncertainty of both times goes to the person: a declaration dated the same day may be earlier
      WHERE d.at - duration({minutes: coalesce(d.precision_min, 0)}) <= a.at + duration({minutes: coalesce(a.precision_min, 0)}) }
    MATCH (q:Person)-[c:DIRECTOR_OF|OWNS]->(o)
    WHERE q = p OR EXISTS { (p)-[:RELATED_TO]-(q) }
    OPTIONAL MATCH (p)-[rel:RELATED_TO]-(q)
    WITH p, o, q, a, collect(DISTINCT type(c)) AS ties, collect(DISTINCT rel.kind) AS kinds,
         collect(DISTINCT c.doc) AS tie_docs, collect(DISTINCT rel.doc) AS rel_docs
    WITH p, o, q, ties, kinds, tie_docs, rel_docs, a ORDER BY a.at
    WITH p, o, q, ties, kinds, tie_docs, rel_docs, collect(DISTINCT a) AS approvals
    RETURN p.id AS approver, p.name AS approver_name, o.id AS org, o.name AS org_name, q.id AS owner, q.name AS owner_name,
           ties, kinds, tie_docs, rel_docs, [x IN approvals | x.id] AS evidence,
           [x IN approvals | x.amount] AS amounts, [x IN approvals | x.currency] AS currencies,
           reduce(s = 0.0, x IN approvals | s + x.amount) AS total
    """,
    _r6_render,
    required_labels=('Person', 'Organization'),
    required_event_kinds=('APPROVAL',),
)

# --- R7 Payment splitting just under the approval limit ---
R7 = Rule(
    "R7", "Split payments under approval limit", "high",
    "Were payments to one payee split so each stays just below the approver's limit?",
    """
    MATCH (p:Person)<-[:INVOLVES {role: 'approver'}]-(a:Event {kind: 'APPROVAL'})-[:INVOLVES {role: 'payee'}]->(o:Organization)
    // the case has no exchange rates: an amount is compared only with a limit in its own currency
    WITH p, o, a, CASE WHEN a.currency = 'USD' THEN p.approval_limit_usd
                       WHEN a.currency = p.approval_limit_currency THEN p.approval_limit END AS cap
    WHERE cap IS NOT NULL AND a.amount >= $band * cap AND a.amount <= cap
    WITH p, o, a, cap ORDER BY a.at
    WITH p, o, cap, a.currency AS currency, collect(a) AS every
    // from each approval, those within the window; a group inside a longer one is not reported again
    UNWIND range(0, size(every) - 1) AS i
    WITH p, o, cap, currency, every, i, [x IN every[i..] WHERE duration.inSeconds(every[i].at, x.at).seconds <= $window_days * 86400] AS apps
    WHERE size(apps) >= 2
      AND (i = 0 OR duration.inSeconds(every[i - 1].at, apps[-1].at).seconds > $window_days * 86400)
      AND reduce(s = 0.0, x IN apps | s + x.amount) > cap
    RETURN p.id AS approver, p.name AS name, cap AS limit, p.by_hand AS by_hand, currency, o.id AS org, o.name AS org_name,
           [x IN apps | x.id] AS evidence, [x IN apps | x.amount] AS amounts,
           reduce(s = 0.0, x IN apps | s + x.amount) AS total, apps[0].at AS first_at, apps[-1].at AS last_at
    """,
    lambda r: {
        "title": f"{len(r['evidence'])} payments to {r['org_name']} each just under {r['name']}'s {money(r['limit'], r['currency'])} limit",
        "evidence": r["evidence"], "subjects": [r["approver"], r["org"]],
        "facts": {"amounts": r["amounts"], "total": r["total"], "limit": r["limit"], "currency": r["currency"]},
        "explanation": (
            f"{r['name']} (approval limit {money(r['limit'], r['currency'])}) approved {', '.join(money(a, r['currency']) for a in r['amounts'])} to "
            f"{r['org_name']} between {fmt_dt(r['first_at'])[:10]} and {fmt_dt(r['last_at'])[:10]} - total {money(r['total'], r['currency'])}. "
            f"Each amount is {min(r['amounts']) / r['limit']:.1%}-{max(r['amounts']) / r['limit']:.1%} of the limit, so no single "
            f"payment went over it, while the total is {r['total'] / r['limit']:.1f}x the limit. Splitting one purchase to stay "
            f"under a limit gives this pattern; separate deliveries or a fixed monthly price give it innocently: check "
            f"the contract and the invoices." + _by_hand("The limit", r["by_hand"])),
    },
    {"band": 0.9, "window_days": 14},
    required_labels=('Person', 'Organization'),
    required_event_kinds=('APPROVAL',),
)

# --- R8 Confidential file read, then removable media, on the same machine ---
R8 = Rule(
    "R8", "Exfiltration sequence", "critical",
    "Was a confidential file opened and then copied to removable media on the same machine within minutes?",
    """
    MATCH (fa:Event {kind: 'FILE_ACCESS'})-[:TOUCHES]->(f:File), (fa)-[:ON_DEVICE]->(ws:Device)
    WHERE toUpper(coalesce(f.classification, '')) IN ['CONFIDENTIAL', 'SECRET', 'RESTRICTED']
      AND coalesce(fa.precision_min, 0) <= 5
    MATCH (um:Event {kind: 'USB_MOUNT'})-[:ON_DEVICE]->(ws), (um)-[:ON_DEVICE]->(usb:Device {kind: 'usb'})
    WHERE coalesce(um.precision_min, 0) <= 5 AND um.at >= fa.at AND duration.inSeconds(fa.at, um.at).seconds <= $window_min * 60
    OPTIONAL MATCH (fa)-[:INVOLVES {role: 'credential'}]->(cred:Person)
    OPTIONAL MATCH (usb)-[:ISSUED_TO]->(owner:Person)
    OPTIONAL MATCH (fc:Event {kind: 'FILE_COPY'})-[:TOUCHES]->(f)
    WHERE EXISTS { (fc)-[:ON_DEVICE]->(usb) } AND fc.at >= um.at
    OPTIONAL MATCH (fa)-[:AT]->(l:Location)
    RETURN fa.id AS access_id, um.id AS mount_id, collect(DISTINCT fc.id) AS copy_ids, f.id AS file, f.name AS file_name,
           ws.id AS ws, ws.name AS ws_name, usb.id AS usb, usb.serial AS serial, cred.id AS cred, cred.name AS cred_name,
           owner.id AS owner, owner.name AS owner_name, fa.at AS access_at, um.at AS mount_at, l.name AS loc
    """,
    lambda r: {
        "title": f"{r['file_name']} copied to USB {r['serial']} on {r['ws_name']}"
                 + (f" - login {r['cred_name']}, stick issued to {r['owner_name']}" if r['owner'] and r['owner'] != r['cred'] else ""),
        "evidence": [r["access_id"], r["mount_id"]] + r["copy_ids"],
        "subjects": [x for x in (r["cred"], r["owner"], r["ws"], r["usb"], r["file"]) if x],
        "facts": {"credential": r["cred_name"], "usb_owner": r["owner_name"], "mismatch": r["owner"] != r["cred"]},
        "explanation": (
            f"On {r['ws_name']} ({r['loc']}) the confidential file {r['file_name']} was opened at {fmt_dt(r['access_at'])} "
            f"under {r['cred_name']}'s login; {int((r['mount_at'] - r['access_at']).total_seconds() // 60)} min later "
            f"USB stick {r['serial']} was plugged in"
            + (" and the file was written to it" if r["copy_ids"] else "") + ". "
            + (f"The asset register shows that stick was issued to {r['owner_name']}, not to {r['cred_name']}. "
               f"Login identity and physical device point to two different people."
               if r["owner"] and r["owner"] != r["cred"] else "")),
    },
    {"window_min": 15},
    required_labels=('Device', 'File'),
    required_event_kinds=('FILE_ACCESS', 'USB_MOUNT'),
)

# --- R9 Denial contradicted by a record ---
R9 = Rule(
    "R9", "Denial contradicted by records", "medium",
    "Did someone deny a relationship, ownership or possession that records prove?",
    """
    MATCH (d:Event {kind: 'DENIAL'})-[dn:DENIES]->(t), (d)-[:CLAIMED_BY]->(c:Person)
    CALL (d, dn, t, c) {
      MATCH (c)-[r]-(t) WHERE type(r) = dn.relation RETURN r, t AS target
      UNION
      MATCH (x:Device)-[r:ISSUED_TO]->(c)
      WHERE dn.relation = 'ISSUED_TO' AND t.id STARTS WITH 'device:any_' AND x.kind = substring(t.id, 11)
      RETURN r, x AS target
    }
    MATCH (src:Document {id: r.doc}) WHERE NOT src.doc_type IN ['interview', 'statement']
    MATCH (d)-[sq:SOURCED_FROM]->(said:Document)
    RETURN d.id AS denial_id, sq.quote AS summary, c.id AS claimant, c.name AS claimant_name,
           target.id AS target, coalesce(target.name, target.id) AS target_name, dn.relation AS relation,
           r.quote AS record_quote, src.id AS record_doc, said.id AS said_doc, d.at AS said_at
    """,
    lambda r: {
        "title": f"{r['claimant_name']} denies {DENIAL_PHRASE.get(r['relation'], r['relation'].lower())} {r['target_name']} - records disagree",
        "evidence": [r["denial_id"]], "subjects": [r["claimant"], r["target"]],
        "facts": {"relation": r["relation"], "record_doc": r["record_doc"], "record_quote": r["record_quote"]},
        "explanation": (
            f"In {r['said_doc']} {r['claimant_name']} states: \"{r['summary']}\". But {r['record_doc']} records "
            f"\"{r['record_quote']}\". A denial of a documented fact (rather than a gap in memory about times) "
            f"suggests deliberate concealment."),
    },
    required_labels=('Person',),
    required_event_kinds=('DENIAL',),
)

# --- R4 Suspicious money paths (b): vendor money flows back to its approver ---
R4_KICKBACK = Rule(
    "R4", "Suspicious money paths", "critical",
    MONEY_Q,
    """
    MATCH (p:Person)<-[:INVOLVES {role: 'approver'}]-(a:Event {kind: 'APPROVAL'})-[:INVOLVES {role: 'payee'}]->(o:Organization)
    MATCH (o)-[:HOLDS]->(src:Account)
    WITH p, o, src, collect(DISTINCT a) AS approvals
    MATCH (p)-[:HOLDS]->(dst:Account)
    MATCH path = (src)-[:PAID*1..4]->(dst)
    WITH p, o, approvals, dst, path, relationships(path) AS rs, nodes(path) AS ns,
         reduce(m = approvals[0].at, x IN approvals | CASE WHEN x.at < m THEN x.at ELSE m END) AS first_approval
    WHERE rs[0].at >= first_approval
      AND duration.inSeconds(first_approval, rs[-1].at).seconds <= $window_days * 86400
      AND """ + _hop_funded(0, False) + """
    WITH p, o, approvals, dst, first_approval,
         collect([n IN nodes(path) | coalesce([(h)-[:HOLDS]->(n) | h.name][0], n.id)]) AS routes,
         collect(rs) AS rss
    RETURN p.id AS person, p.name AS name, o.id AS org, o.name AS org_name, dst.id AS account,
           [x IN approvals | x.id] AS approval_ids, routes, first_approval,
           [x IN rss | [r IN x | r.event_id]] AS route_events,
           [x IN rss | {id: x[-1].event_id, amount: x[-1].amount, currency: x[-1].currency, at: x[-1].at}] AS last_hops
    """,
    lambda r: (lambda hops, events: {
        "title": f"Money paid to {r['org_name']} came back to {r['name']}'s own account: "
                 f"{money(sum(h['amount'] for h in hops), hops[0]['currency'])} via {len(r['routes'])} route(s)",
        "evidence": r["approval_ids"] + events,
        "subjects": [r["person"], r["org"], r["account"]],
        "facts": {"routes": r["routes"], "received": sum(h["amount"] for h in hops), "approvals": len(r["approval_ids"])},
        "explanation": (
            f"{r['name']} approved {len(r['approval_ids'])} payments to {r['org_name']} (first on "
            f"{fmt_dt(r['first_approval'])[:10]}). Following the money forward from {r['org_name']}'s account, "
            f"no hop dated before the previous one, it arrives at an account held by {r['name']}: "
            + "; ".join(" -> ".join(route) for route in r["routes"])
            + ". Received: " + ", ".join(f"{money(h['amount'], h['currency'])} on {fmt_dt(h['at'])[:10]}" for h in hops)
            + ". Each hop is covered by money its account had just received. An approver receiving part of the "
              "money they approved fits the kickback pattern; a documented loan or salary would explain it "
              "innocently, so the transfer's purpose must be checked."),
    })(list({h["id"]: h for h in r["last_hops"]}.values()),
       list(dict.fromkeys(e for route in r["route_events"] for e in route))),
    {"window_days": 90, "tol": 0.01},
    "kickback",
    required_labels=('Person', 'Organization', 'Account'),
    required_event_kinds=('APPROVAL',),
)

RULES: list[Rule] = [R1, R2_BADGE, R2_INTERVAL, R3, R4_LOOP, R4_KICKBACK, R5, R6, R7, R8, R9]

# R10 works on findings, see corroborate()
META_RULES = [("R10", "Corroboration graph",
               "Do two findings rest on the same evidence, the same people, or the same documents at the same time?")]


# --- Engine ---
# documents behind a finding's evidence (derived events such as ON_SITE via the events they come from)
EVIDENCE_DOCS = """MATCH (e:Event)-[:SOURCED_FROM|DERIVED_FROM*1..2]->(d:Document) WHERE e.id IN $ids
                   WITH DISTINCT d.id AS id ORDER BY id RETURN collect(id) AS docs"""


def finding_id(rule_id: str, evidence: list[str]) -> str:
    return "finding:" + hashlib.sha1((rule_id + "|" + "|".join(sorted(evidence))).encode()).hexdigest()[:10]


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def rule_sha256(rule: Rule) -> str:
    """SHA-256 of what decides a rule's hits: its query, thresholds, severity and sub-check. The Python
    that words the finding is not in it; the code commit of the run covers that."""
    return _sha({"rule": rule.id, "check": rule.check, "severity": rule.severity, "cypher": rule.cypher,
                 "params": rule.params})


INADMISSIBLE_EVENTS = """
    MATCH (e:Event) WHERE e.admissible IS NULL OR e.admissible <> true OR e.grounded = false
                       OR any(f IN coalesce(e.unverified, []) WHERE f IN ['at', 'date', 'tz'])
    OPTIONAL MATCH (e)-[s:SOURCED_FROM]->(d:Document)
    RETURN e.id AS id, e.kind AS kind, toString(e.at) AS at, coalesce(e.summary, '') AS summary,
           e.grounded AS grounded, e.admissible AS admissible, e.unverified AS unverified,
           s.quote AS quote, s.line AS line, d.id AS doc
"""
# relation types that come from documents; structural edges (SOURCED_FROM, INVOLVES, ...) are not facts
INADMISSIBLE_RELATIONS = """
    MATCH (a)-[r]->(b) WHERE type(r) IN $types AND (r.admissible IS NULL OR r.admissible <> true OR r.grounded = false)
    RETURN a.id AS a, b.id AS b, type(r) AS type, r.quote AS quote, r.line AS line, r.doc AS doc, r.grounded AS grounded
"""


# Keep the logical guard above as the historical audit fingerprint. Narrow the
# access path to the same schema types supplied to its membership predicate.
TYPED_RELATION_GUARD = INADMISSIBLE_RELATIONS.replace(
    "[r]", "[r:" + "|".join(sorted(RELATION_TYPES)) + "]")



def quarantine_unsupported(db) -> int:
    """Second line of defence: the rules read only facts the documents support.

    write_document() already keeps unsupported facts out of :Event. A graph written by an older
    version or another tool may still hold them: they are moved to :Quarantine here, together with
    what was derived from them (on-site intervals, PAID edges), before any rule runs."""
    moved = []
    unverified = {"at": "time not stated near the quote", "date": "date is not the one the document gives",
                  "tz": "UTC offset is not one the document gives"}
    for e in graph.q(db, INADMISSIBLE_EVENTS):
        if e["grounded"] is False:
            reasons = ["quote not found in the document"]
        elif e["admissible"] is not True:
            reasons = ["not marked admissible: written by another tool or an older ALIBI version (rebuild the case)"]
        else:
            reasons = [unverified[f] for f in unverified if f in (e["unverified"] or [])]
        graph.write_quarantine(db, e["doc"] or "?", "event", e["kind"], e["quote"], e["line"],
                               [r + " (found in the graph before the rules ran)" for r in reasons],
                               f"{e['at']} {e['summary']}".strip())
        db.execute("MATCH (a:Account)-[p:PAID {event_id: $id}]->(:Account) DELETE p", {"id": e["id"]})
        db.execute("MATCH (s:Event)-[:DERIVED_FROM]->(:Event {id: $id}) DETACH DELETE s", {"id": e["id"]})
        db.execute("MATCH (e:Event {id: $id}) DETACH DELETE e", {"id": e["id"]})
        moved.append({"event": e["id"], "doc": e["doc"], "reasons": reasons})
    types = sorted(RELATION_TYPES)
    for r in graph.q(db, TYPED_RELATION_GUARD, {"types": types}):
        why = "quote not found in the document" if r["grounded"] is False else "not marked admissible"
        graph.write_quarantine(db, r["doc"] or "?", "relation", r["type"], r["quote"], r["line"],
                               [why + " (found in the graph before the rules ran)"], f"{r['a']} -> {r['b']}")
        moved.append({"relation": f"{r['a']} -{r['type']}-> {r['b']}", "doc": r["doc"], "reasons": [why]})
    if moved:
        db.execute("MATCH ()-[r]->() WHERE type(r) IN $types "
                   "AND (r.admissible IS NULL OR r.admissible <> true OR r.grounded = false) DELETE r", {"types": types})
        audit.append(db, "quarantine", {"moved_before_rules": moved})
    return len(moved)


def render_rule_rows(db, rule, rows):
    """Render native query rows and resolve source documents with the existing logic."""
    findings = []
    for row in rows:
        out = rule.render(row)
        out.update({"rule": rule.id, "rule_name": rule.name, "severity": rule.severity, "question": rule.question,
                    "rule_sha256": rule_sha256(rule)})
        if rule.check:
            out["facts"]["check"] = rule.check
        out["id"] = finding_id(rule.id + (":" + rule.check if rule.check else ""), out["evidence"])
        out["evidence_docs"] = graph.q(db, EVIDENCE_DOCS, {"ids": out["evidence"]})[0]["docs"]
        findings.append(out)
    return findings


def order_findings(findings):
    uniq = {f["id"]: f for f in findings}
    return sorted(uniq.values(), key=lambda f: (SEVERITY_ORDER[f["severity"]], f["rule"], f["title"]))


def rules_for(db) -> list[Rule]:
    """The rules with the thresholds of this case (settings.py: kept in the case file since it was built)."""
    from .settings import case_rules, from_db
    return case_rules(from_db(db))


def active_rules(db):
    """Skip a built-in query only when a mandatory label or event kind is absent."""
    every = RULES if db is None else rules_for(db)
    labels = sorted({label for rule in every for label in rule.required_labels})
    if not labels:
        return every
    # Label names are constants from the built-in rule definitions.
    kinds = sorted({kind for rule in every for kind in rule.required_event_kinds})
    probes = [f"EXISTS {{ (:{label}) }} AS {label}" for label in labels]
    probes.extend(f"EXISTS {{ (:Event {{kind: '{kind}'}}) }} AS kind_{kind}" for kind in kinds)
    probe = "RETURN " + ", ".join(probes)
    try:
        [present] = graph.q(db, probe)
        return [rule for rule in every
                if all(present.get(label) is not False for label in rule.required_labels)
                and all(present.get(f"kind_{kind}") is not False for kind in rule.required_event_kinds)]
    except Exception:
        # A failed optimization must still execute the original forensic checks.
        return every


def run_rules(db, rules: list[Rule] | None = None, *, acceleration=None) -> list[dict]:
    quarantine_unsupported(db)
    findings = []
    for rule in rules or active_rules(db):
        rows = (acceleration.rule_rows(db, rule) if acceleration is not None else graph.q(db, rule.cypher, rule.params))
        findings.extend(render_rule_rows(db, rule, rows))
    return order_findings(findings)


def rules_sha256(rules: list[Rule] | None = None) -> str:
    """One SHA-256 over every rule (rule_sha256), the guard that runs before them and R10's queries."""
    return _sha({"rules": [rule_sha256(r) for r in rules or RULES],
                 "guard": [INADMISSIBLE_EVENTS, INADMISSIBLE_RELATIONS], "r10": CORROBORATE})


def write_findings(db, findings: list[dict]) -> list[str]:
    """Replace findings (keeping LLM explanations), run R10, return ids of new findings.

    The run is recorded: an audit entry and a (:RuleRun) node every finding links to (FROM_RUN), with
    the time, the code commit, the SHA-256 of the rules and of each rule, and their thresholds."""
    graph.require_known_schema(db)
    used = rules_for(db)
    prev = {r["id"]: r for r in graph.q(db, "MATCH (f:Finding) RETURN f.id AS id, f.explanation AS ex, "
                                           "f.explanation_source AS src, f.first_seen AS first_seen")}
    db.execute("MATCH (f:Finding) DETACH DELETE f")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    new = [f["id"] for f in findings if f["id"] not in prev]
    entry = audit.append(db, "rules", {"findings": len(findings), "new": new, "rules_sha256": rules_sha256(used),
                                       "by_rule": {r: sum(f["rule"] == r for f in findings)
                                                   for r in sorted({f["rule"] for f in findings})}})
    run_id = f"rulerun:{entry['seq']:06d}"
    db.execute("""CREATE (:RuleRun {id: $id, at: $at, commit: $commit, rules_sha256: $sha, rules: $rules,
                                    rule_sha256: $rule_shas, params_json: $params, findings: $n, new_findings: $new,
                                    audit_seq: $seq})""",
               {"id": run_id, "at": entry["at"], "commit": entry["commit"], "sha": rules_sha256(used),
                "rules": [r.id + (":" + r.check if r.check else "") for r in used],
                "rule_shas": [rule_sha256(r) for r in used],
                "params": json.dumps({r.id + (":" + r.check if r.check else ""): r.params for r in used}, sort_keys=True),
                "n": len(findings), "new": len(new), "seq": entry["seq"]})
    for f in findings:
        old = prev.get(f["id"])
        keep_llm = bool(old and (old["src"] or "").startswith("llm"))
        db.execute("""
            MATCH (run:RuleRun {id: $run})
            CREATE (x:Finding {id: $id, rule: $rule, rule_name: $rule_name, severity: $severity, title: $title,
                               question: $question, explanation: $explanation, explanation_source: $src,
                               template_explanation: $template, facts_json: $facts, rule_sha256: $rule_sha,
                               first_seen: CASE WHEN $first_seen IS NULL THEN datetime($now) ELSE $first_seen END})
            CREATE (x)-[:FROM_RUN]->(run)
        """, {"id": f["id"], "rule": f["rule"], "rule_name": f["rule_name"], "severity": f["severity"],
              "title": f["title"], "question": f["question"],
              "explanation": old["ex"] if keep_llm else f["explanation"],
              "src": old["src"] if keep_llm else "template", "template": f["explanation"],
              "facts": json.dumps(f["facts"], ensure_ascii=False, default=str), "rule_sha": f.get("rule_sha256"),
              "first_seen": old["first_seen"] if old else None, "now": now, "run": run_id})
        # in a fixed order: R10 lists shared names and documents in the order these edges are stored, and a
        # finding reused by the reactive check (alibi/reactive.py) must link exactly as a re-run one
        db.execute("UNWIND $ids AS i MATCH (x:Finding {id: $f}), (e:Event {id: i}) MERGE (x)-[:EVIDENCE]->(e)",
                   {"ids": sorted(set(f["evidence"])), "f": f["id"]})
        # each subject through its label's id index: an unlabelled match would scan every node in the case
        groups: dict = {}
        for i in sorted(set(f["subjects"])):
            groups.setdefault(label_for_id(i), []).append(i)
        for label, ids in groups.items():
            node = f"(n:{label} {{id: i}})" if label else "(n {id: i}) WHERE NOT n:Event"
            db.execute(f"UNWIND $ids AS i MATCH (x:Finding {{id: $f}}), {node} MERGE (x)-[:IMPLICATES]->(n)",
                       {"ids": ids, "f": f["id"]})
    corroborate(db)
    return new


# --- R10 Corroboration graph (meta-rule over findings) ---
# Two findings are linked when they are related: shared evidence, or a shared entity plus a shared
# document or the same day (a shared suspect alone is not enough, he is in almost every finding).
# Related is not confirmed: two findings read from the same document fall together if that document
# is wrong. A link is `independent` only if the findings share no evidence and rest on different
# documents (compared by content hash, so a copy under another name is the same source).
# A shared document does not raise the score; f.corroborations counts independent links only.
CORROBORATE = [
    # time span of each finding's evidence, and the content hashes of the documents behind it
    """MATCH (f:Finding)-[:EVIDENCE]->(e:Event)
       WITH f, min(e.at) AS t0, max(coalesce(e.end_at, e.at)) AS t1
       SET f.t0 = t0, f.t1 = t1""",
    """MATCH (f:Finding)
       CALL (f) { OPTIONAL MATCH (f)-[:EVIDENCE]->(:Event)-[:SOURCED_FROM|DERIVED_FROM*1..2]->(d:Document)
                  RETURN collect(DISTINCT coalesce(d.sha256, d.id)) AS hashes }
       SET f.source_hashes = hashes""",
    """MATCH (:Finding)-[c:CORROBORATES]->(:Finding) DELETE c""",
    """MATCH (a:Finding), (b:Finding) WHERE a.id < b.id
       CALL (a, b) { OPTIONAL MATCH (a)-[:EVIDENCE]->(e:Event)<-[:EVIDENCE]-(b) RETURN collect(DISTINCT e.id) AS ev }
       CALL (a, b) { OPTIONAL MATCH (a)-[:IMPLICATES]->(n)<-[:IMPLICATES]-(b)
                     RETURN collect(DISTINCT coalesce(n.name, n.id)) AS ents }
       CALL (a, b) { OPTIONAL MATCH (a)-[:EVIDENCE]->(:Event)-[:SOURCED_FROM]->(d:Document)<-[:SOURCED_FROM]-(:Event)<-[:EVIDENCE]-(b)
                     RETURN collect(DISTINCT d.id) AS docs }
       WITH a, b, ev, ents, docs,
            (a.t0 <= b.t1 + duration({days: 1}) AND b.t0 <= a.t1 + duration({days: 1})) AS near
       WHERE size(ev) > 0 OR (size(ents) > 0 AND (size(docs) > 0 OR near))
       MERGE (a)-[c:CORROBORATES]->(b)
       SET c.shared_events = size(ev), c.entities = ents, c.documents = docs, c.near_in_time = near,
           c.independent = size(ev) = 0 AND size(a.source_hashes) > 0 AND size(b.source_hashes) > 0
                           AND none(h IN a.source_hashes WHERE h IN b.source_hashes),
           c.score = 3 * CASE WHEN size(ev) > 3 THEN 3 ELSE size(ev) END
                   + 2 * CASE WHEN size(ents) > 2 THEN 2 ELSE size(ents) END
                   + CASE WHEN near THEN 1 ELSE 0 END""",
    """MATCH (f:Finding)
       SET f.corroborations = COUNT { (f)-[:CORROBORATES {independent: true}]-(:Finding) },
           f.related_findings = COUNT { (f)-[:CORROBORATES]-(:Finding) }""",
]


def corroborate(db) -> int:
    for stmt in CORROBORATE:
        db.execute(stmt)
    return graph.q(db, "MATCH (:Finding)-[c:CORROBORATES]->(:Finding) RETURN count(c) AS n")[0]["n"]


def load_findings(db) -> list[dict]:
    rows = graph.q(db, """
        MATCH (f:Finding)
        OPTIONAL MATCH (f)-[:EVIDENCE]->(e:Event)
        WITH f, collect(e.id) AS evidence
        OPTIONAL MATCH (f)-[:IMPLICATES]->(n)
        WITH f, evidence, collect(n.id) AS subjects
        OPTIONAL MATCH (f)-[c:CORROBORATES]-(g:Finding)
        WITH f, evidence, subjects, g, c ORDER BY c.independent DESC, c.score DESC
        RETURN f {.*} AS f, evidence, subjects,
               [x IN collect({id: g.id, rule: g.rule, title: g.title, score: c.score, entities: c.entities,
                              shared_events: c.shared_events, documents: c.documents, near: c.near_in_time,
                              independent: c.independent})
                WHERE x.id IS NOT NULL] AS corroborated_by
    """)
    out = []
    for r in rows:
        f = dict(r["f"])
        f["evidence"], f["subjects"], f["corroborated_by"] = r["evidence"], r["subjects"], r["corroborated_by"]
        f["facts"] = json.loads(f.pop("facts_json", "{}") or "{}")
        f["evidence_docs"] = graph.q(db, EVIDENCE_DOCS, {"ids": f["evidence"]})[0]["docs"]
        out.append(f)
    return sorted(out, key=lambda f: (SEVERITY_ORDER.get(f["severity"], 9), f["rule"], f["title"]))

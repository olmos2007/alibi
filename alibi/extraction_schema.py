"""Constrain Ollama extraction syntax; schema validity is not evidence validity."""

def extraction_schema(entity_labels, relation_types, event_kinds, roles):
    string = {"type": "string"}
    nullable = {"type": ["string", "null"]}

    def obj(properties, required):
        return {"type": "object", "properties": properties, "required": required,
                "additionalProperties": False}

    def array(items):
        return {"type": "array", "items": items}

    def enum(values):
        return {"type": "string", "enum": sorted(values)}

    entity = obj({"id": string, "type": enum(entity_labels), "name": string,
                  "aliases": array(string), "props": {"type": "object"}},
                 ["id", "type", "name"])
    relation = obj({"type": enum(relation_types), "from": string, "to": string,
                    "props": {"type": "object"}, "quote": string},
                   ["type", "from", "to", "quote"])
    participant = obj({"id": string, "role": enum(roles)}, ["id", "role"])
    denial = obj({"relation": enum(["RELATED_TO", "OWNS", "DIRECTOR_OF", "ISSUED_TO"]),
                  "target": string}, ["relation", "target"])
    event = obj({"kind": enum(k for k in event_kinds if k != "ON_SITE"),
                 "at": string, "end_at": nullable,
                 "precision_min": {"type": "integer", "minimum": 0},
                 "location": nullable, "basis": enum(["record", "testimony"]),
                 "claimant": nullable, "topic": nullable, "summary": string,
                 "participants": array(participant), "devices": array(string),
                 "file": nullable, "contract": nullable,
                 "amount": {"type": ["number", "null"]}, "currency": nullable,
                 "from_account": nullable, "to_account": nullable,
                 "denies": {**denial, "type": ["object", "null"]}, "quote": string},
                ["kind", "at", "basis", "participants", "quote"])
    return obj({"doc_type": string, "title": string, "entities": array(entity),
                "relations": array(relation), "events": array(event)},
               ["doc_type", "title", "entities", "relations", "events"])

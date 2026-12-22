# Wire contracts

JSON Schemas (draft 2020-12) shared by the Python bot and the Java Alert
Dispatcher. They are the single source for both languages.

## What lives here

- `alert-event.v1.schema.json`: one `notify_queue` row handed to the dispatcher.
- `plan-event.v1.schema.json`: a domain fact derived from one `notify_queue` row.
- `delivery-result.v1.schema.json`: the dispatcher's outcome for one envelope.
- `fixtures/`: example documents, written by `scripts/dev/gen_alert_fixtures.py`
  (added in v276 task V276-21).

## Wire bytes

A value is exactly
`json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`.
Snowflakes (`channel_id`, message ids) are digit strings, never JSON numbers.
Timestamps are UTC ISO-8601 (`Z` or `+00:00`); a naive timestamp is invalid.

## Topics and keys

| Topic | Schema | Key | Header | Partitions | Retention |
|---|---|---|---|---|---|
| `alerts.v1` | `alert-event.v1` | `plan_id`, or `kind` when `plan_id` is null | `x-sig` | 3 | 7 d |
| `plan-events.v1` | `plan-event.v1` | `plan_id`, or `kind` for status notices | `event_id` | 3 | 30 d |
| `delivery-results.v1` | `delivery-result.v1` | `event_id` | | 3 | 7 d |
| `alerts.v1.dlq` | | | | 1 | 30 d |
| `plan-state.v1` | | | | 3 | compacted (`cleanup.policy=compact`) |
| `delivery-stats.v1` | | | | 1 | 7 d |

## Signing

`x-sig` on `alerts.v1` is HMAC-SHA256 over the value bytes. The 32-byte key is
derived with HKDF-SHA256, no salt, `info` `alerts.v1`. During a rotation a
verifier tries the current secret, then the previous one.

## Changing a contract

An additive optional field is a schema edit plus regenerated fixtures, validated
by pytest and JUnit. Anything else is a new `.v2` file and a new topic.

## Reserved consumer

The consumer group `etoro-demo-executor` is reserved for the eToro demo stage of
`docs/claude/etoro-roadmap.md`; v276 ships no consumer. An event carries facts
only, never an order instruction, and any future consumer stays on
`account: demo`.

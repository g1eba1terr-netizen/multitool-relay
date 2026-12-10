# R7.3 validation

The isolated HTTP tests cover nested types, numeric constraints, missing and extra fields, malformed request bodies, duplicate JSON keys, local schema references, and refusal of remote references.
Queue tests prove a queued disconnect is never dispatched, an active disconnect frees the client slot, and late or duplicate worker completions are refused. Four concurrent submissions under one explicit idempotency key yield one admission and three conflicts.
The archived suite is run against the actual package, separately from the live Windows installation.

## Live Windows, MultiTool + OpenCode
- deepseek-v4.1-flash: six diagnostic cases passed; only expected file changed: True; session: end_turn.
- gigachat-4-moa: six diagnostic cases passed; only expected file changed: True; session: end_turn.
- fault: terminal command executions: 1; resumed or next response OK: True.
- cancel: terminal command executions: 1; resumed or next response OK: True.

Dependency lock verified by pip from bundled wheels. Context settings remained unchanged.
Exactly-once terminal execution cannot be guaranteed across all clients and process restarts. Immediate provider-side cancellation and billing effects are not guaranteed.

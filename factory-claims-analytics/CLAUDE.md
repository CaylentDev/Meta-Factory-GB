# factory-claims-analytics Conventions
- Profile: batch-elt | Data classification ceiling: confidential | Staging data: synthetic only.
- Build agent may only edit spec.yaml allowed_paths (pipelines/, orchestration/) and its own plan.md.
- Never edit contracts/, evals/, or any protected path.
- Never log raw row payloads, member IDs, or unredacted free-text denial reasons.

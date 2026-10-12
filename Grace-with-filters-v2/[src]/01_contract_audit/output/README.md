# Output

Generated reports are intentionally ignored by Git. Keep a selected report as
a run artifact when beginning an experiment.

`audit_contract.py` checks the immutable contract and strict parser.
`audit_legacy_dung_runs.py` is read-only: it inventories archived Dung runs,
re-parses only retained raw responses with a compatibility parser, and measures
the graph/retrieval artifacts actually sent to historical prompts.

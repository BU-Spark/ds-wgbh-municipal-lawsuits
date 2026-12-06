# Data security

Documentation for both DLS and MassCourts belongs in the repository’s top-level `dataset-documentation/` folder. MassCourts data and derived outputs stay on the SCC, outside Git.

| Data | Handling |
| --- | --- |
| DLS finance and population workbooks | Public source data. Keep working copies in `fa26/data/`. |
| Court extracts and case-level outputs | Keep on the SCC; restrict to authorized project members. Docket text, party names, case numbers, and monetary details can identify people. |
| Explorer databases, embeddings, review queues, and CSV exports | Keep on the SCC and treat as case-level data. Run the explorer on localhost. |
| Maps and aggregate tables | Keep MassCourts-derived outputs on the SCC; review for identifiers and small groups before sharing. |

Use project-approved storage with access controls and encryption. Use a read-only database account and supply `DATABASE_URL` through the environment. Keep credentials, docket text, and local indexes out of Git, logs, and shared screenshots.

Use local inference for docket text. Get project approval before sending case-level records to an external service or releasing an export. Remove temporary extracts and indexes when the work is complete, subject to project retention requirements.

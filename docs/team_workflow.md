# Team workflow

Start from an updated main branch. Use a short feature branch and one change per pull request. Include the problem, design choice, migration impact, test output and any changed API fields. Ask a teammate to reproduce the change against a fresh local stack.

Keep the archive in private team storage. Verify its hash against the validation report. Commit source, pinned direct dependencies, Compose and Docker configuration, migrations, tests, CI, documentation, the environment example and the raw placement note. Review staged names and diffs. Never stage local environment files, database volumes, reports or mentor payloads. Configure the team's GitHub remote after the repository owner confirms its destination.

Run Ruff and both pytest modes from the README. CI can exercise fixture imports without the archive. Run the full archive test locally before changing normalization. Never target a shared or production server for tests. Integration tests connect to the local postgres maintenance database and create a fresh database per case.

For a schema change, edit the model and generate a revision from a native backend environment with `alembic revision --autogenerate -m "describe change"`. Alternatively generate inside the container and copy the revision back to the host before rebuilding. Review extension tables, spatial types, imports, indexes and downgrade effects manually. Keep old migrations immutable. Run upgrade and alembic check against a disposable database. Never downgrade a populated database without a reviewed backup plan.

For API changes, update response schemas, OpenAPI examples or tests, and docs together. Coordinate breaking changes with the Next.js team and introduce a new version when needed.

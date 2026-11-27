# Engineering Quality, Testing & Coverage Standards

For all code produced or modified:

1. **Full Pattern, Anti-Pattern & Style Audit**
   - Follow the `quality-coverage-gate` skill before finalizing code changes.
   - Avoid anti-patterns: duplicated logic, magic numbers, hidden global state, sprawling `if/elif` chains, blocking I/O in async paths, weak typing (`any`), and silent exception swallowing.
   - Apply design patterns pragmatically (Simplicity First / YAGNI; separate pure domain logic from host/UI glue; prefer composition and dependency injection).
   - Run available linters, type checkers, and syntax checks.

2. **Test Suites & >=95% Per-Module Coverage**
   - Create or update an automated test suite (`tests/`), using lightweight mocks/stubs for external or proprietary runtimes.
   - Measure statement coverage and ensure **every module** meets **>=95% coverage** (not just the project aggregate).

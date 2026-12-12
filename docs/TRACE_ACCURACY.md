# AMLPro Trace accuracy goldens (S2.11 partial)

The backend/tests/golden/trace_cases.json set contains three synthetic test fixtures, not real-world investigations: a known two-hop path, incomplete provider history, and two acceptable ambiguous routes. backend/tests/test_trace_golden.py runs the production trace function against deterministic fixture adapters and asserts target-path and provider-coverage behavior.

The initial pass rate is established only by the exact-head CI run after this branch is opened. This set is deliberately small and does not establish statistical accuracy, real provider correctness, wallet ownership, clustering accuracy, or full-chain coverage. Additional independently sourced known traces and documented missing-data cases remain necessary for S2.11.

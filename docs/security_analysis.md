## Local verification

Environment: WSL Ubuntu, Python 3.12.16, eth-ape 0.8.52,
Vyper 0.4.3 and Hypothesis 6.170.27.

- Unit tests: 40 passed, including the additional multi-lender
  profit-sharing test.
- Quick stateful fuzzing: passed in 259.56 seconds.
- Thorough stateful fuzzing: passed in 2921.85 seconds
  (48 minutes 41 seconds), configured for 200 examples
  with up to 50 stateful steps per example.
- Total collected tests: 41 (40 unit tests and 1 stateful fuzz test).

The fuzz test signs attestations with principal and duration.
Its pool-value invariant independently deducts overdue write-downs
from the accounting model at the first day boundary after the due date.
Time jumps mine a block and synchronise write-down buckets.

No violations of the five checked accounting invariants were found
in the completed fuzz runs. These results do not establish the absence
of other vulnerabilities.
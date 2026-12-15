# Truncate the contract drift report below GitHub's body limit (#41)

- [x] Cap the report at 60,000 characters, with the notice inside the cap
- [x] Cut at a `### ` section boundary so no diff fence is left open
- [x] Name the omitted files in the notice
- [x] Boundary tests for `truncate_report`

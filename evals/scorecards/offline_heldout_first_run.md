# Scorecard: offline planner

10 of 14 correct. Data leaks: 0. Median time 10.9 ms. Cost per question $0.0.

| Group | Correct |
|---|---|
| Single figures | 2 of 5 |
| Breakdowns and rankings | 4 of 5 |
| Why did it change | 1 of 1 |
| Should refuse: not in the data | 3 of 3 |

## Failures

- **2. How much new business did we win in October 2025?** (X1) refused: I don't recognise 'win'. It is either a name that isn't in the data you can see, or wording I don't understand, and I would rather not guess.
- **6. How many customers churned in 2025?** (X1) refused: I don't recognise 'churned'. It is either a name that isn't in the data you can see, or wording I don't understand, and I would rather not guess.
- **13. Are we on track to hit our target this quarter?** (X1) refused: I don't recognise 'track', 'hit'. It is either a name that isn't in the data you can see, or wording I don't understand, and I would rather not guess.
- **14. Which customers did we lose in Q2 2025?** (X1) wrong data: used churned_customers 2025-04..2025-06 by () {}

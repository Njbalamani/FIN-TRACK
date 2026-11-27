# Sample data

These CSV files contain **synthetic demo records only**. They are not real financial data, do not describe real people or accounts, and are intended solely for CSV import testing and demos.

| File | Required headers | Import endpoint |
| --- | --- | --- |
| `sample_transactions.csv` | `date,amount,category,merchant,description,payment_method` | `POST /api/expenses/import/` |
| `sample_income.csv` | `date,amount,source,category,description` | `POST /api/incomes/import/` |

All dates use `YYYY-MM-DD`, amounts are positive two-decimal values, and merchants/sources are fictional. Expense categories are created automatically for the importing user. Payment methods use the supported values `card`, `cash`, `bank`, `upi`, and `other`; income categories use `salary`, `freelance`, `business`, `investment`, `gift`, and `other`.

Do not use these files for accounting, reporting, or financial decisions. See the root README and INSTALLATION.md for import instructions and limits.

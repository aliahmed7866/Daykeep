# Statement imports

Import a UTF-8 CSV with these columns:

```csv
date,description,amount,currency
2026-08-15,Example Broadband,-29.00,GBP
2026-09-15,Example Broadband,-29.00,GBP
2026-10-15,Example Broadband,-32.00,GBP
```

Dates can be ISO (`2026-10-15`) or UK day-first (`15/10/2026`). `amount` is a signed decimal: a negative number is money leaving the account; a positive number is money entering it. If your bank exports positive debits, convert the signs before importing. Use the optional `currency` column for multiple currencies; do not combine different currencies into one total. An omitted currency defaults to GBP.

The app groups recurring outgoing payments and looks for consistent intervals across at least three observations. It suggests a merchant, frequency, latest amount and next date for you to check. Suggestions do not automatically create subscriptions. Transfers and instalments can resemble subscriptions; verify them before saving. Price-change suggestions compare observations, not the provider's actual contract terms.

Reimporting overlapping statement data is designed to avoid duplicates while retaining genuinely repeated identical rows in a single file. This is a convenience importer, not an accounting ledger or a live bank connection. Only import one account at a time when identical transactions across accounts could be confused.

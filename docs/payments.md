# Payment review and reconciliation

Development runs the **simulator** (KHQR demo). Phase 10 adds **ABA PayWay KHQR**, which replaces the demo at checkout when it is configured. It is off by default and has not been run against the sandbox yet because no credentials exist (D-35). The simulator keeps a separate local ledger, and its illustrated QR carries no payment address, bank link or account number. Use fictional references and evidence with it. The provider contract, sandbox plan and production checklist are in [payment-provider.md](integrations/payment-provider.md).

## ABA PayWay mode (Phase 10)

- The checkout offers **KHQR · ABA PayWay** (with a sandbox label in the sandbox). The customer sees ABA's own QR image, an **Open ABA Mobile** link, instructions for paying from another device, and a countdown to the QR expiry, which falls 2 minutes before the stock hold ends.
- Only a status check with PayWay marks an order paid. A callback, a button press or a returning browser never does. **I have paid, check now** asks PayWay at once.
- Run the worker continuously: `.\.venv\Scripts\python.exe backend\manage.py reconcile_payments --watch 15`, plus `expire_smcs_orders` every minute. At hold end the worker closes the QR before its final check.
- Only the owner (capability `resolve_provider_payments`) can settle a KHQR review or record a KHQR refund. PayWay refunds are made in the PayWay merchant portal or at the bank, then recorded in SMCS with their reference. A screenshot alone is never evidence.

## Cash shifts and the register (Phase 11)

- **Set up.** The owner adds registers in **Admin → Store & registers**. Each register has a name and one currency. A register that has held shifts keeps its currency, so add a new register for the other currency. The same screen holds the store name, address, phone and receipt footer. New receipts copy those details when they are issued, so editing them never changes an earlier receipt.
- **Open.** The cashier picks a free register in **POS** and enters the counted opening float. Each register and each cashier can have only one open shift (D-08). Cash sales, cash refunds and pickup collections go to that shift in its currency. The till accepts no tender in another currency and no split payment (D-14).
- **Paid in and paid out.** Record cash put in or taken out of the drawer, such as bank change or cleaning supplies, under **Cash drawer → Paid in / out** with a reason. A paid-out cannot exceed the cash in the drawer. A retry after a lost response is recorded once.
- **Close.** Count the drawer and enter the amount. Expected cash = opening float + cash sales − cash refunds + paid in − paid out. The close form shows who must review the difference before you submit. Any difference goes to a manager. A difference above USD 5 goes to the owner (`SMCS_CASH_OWNER_REVIEW_USD`). For a riel register the limit is converted at the current rate. With no rate set, the owner reviews every difference.
- **Review.** In **Admin → Cash shifts**, the reviewer signs off a closed shift with a note. Only the owner, or someone given `review_cash_escalations`, can sign off an owner-level difference. Sign-off is a record only. It never changes the count, the sales or the stock.
- **Discounts (D-07).** A cashier cannot give a discount. A manager can give up to 10% of the sale (`SMCS_POS_DISCOUNT_RATE`). The owner can give any amount. Each discount needs a reason and is audited.
- **Lost connection.** If the till loses the API during a sale, it shows **Sale not confirmed yet** and locks the cart. Keep the cash and the items. **Check again** resends the same sale with the same key, so it is recorded once. Discard the sale only after checking **Admin → Orders**. While the browser is offline the till sells nothing.
- **QR at the till.** A KHQR sale reserves the items until the payment is verified. **Serve someone else** parks it under **Unfinished sales**. **Customer left · cancel** closes the QR, asks the provider once, and releases the items only if it is unpaid.

## Exercise the workflow

1. Start the [development servers](../README.md#run-locally-on-windows). Sign in as `customer`, choose KHQR demo and submit the checkout once.
2. In another browser profile, sign in as `owner` or an authorized manager. Open [Admin → Payments](http://127.0.0.1:5173/admin?tab=payments), find the order number and open the attempt. The list can also show pending attempts or open exceptions across dates.
3. Run a scenario in **Demo gateway**. The customer page polls the order. **Refresh status** reads the same order after a connection interruption. POS uses the same verification flow.
4. Check the event history, order status, verification jobs and exception list. Inspect fulfillment separately. Successful verification alone leaves stock reserved.

| Scenario | Expected behavior |
| --- | --- |
| Pending | Wait for a final result. The countdown uses the backend clock and hold deadline. |
| Failed or expired | The shopper can retry while the hold is active. Retry creates another attempt on the same order. After the hold, verified final nonpayment permits cancellation and release. |
| Timeout | Review the attempt. A timeout or elapsed timer alone never authorizes release. |
| Wrong amount, currency, merchant or reference | Compare the receipt with the original order. Correct the simulated provider result before proceeding. |
| Success | A matching independent lookup confirms the order. Repeated or stale notifications cannot collect twice. |
| Duplicate event | The simulator repeats the last notification with its original identifier. |
| Late payment | The simulator closes a pending attempt before delivering success. A verified charge after closure or expiry requires review and refund. Never reopen or fulfill a released reservation. |
| Double charge | Start from a paid attempt. The extra receipt has its own reference and exception. Refund that receipt. The original payment stays paid. |
| Refund failure | Select the demo failure option on a refund. A decline leaves the balance owed. Check the evidence before trying again with a fresh reference. |

## Review money and stock

- `manage_payments` permits the staff ledger, development simulations, statement recording and exception review. An exception refund also requires `refund_orders`. Ordinary refunds require `manage_returns` and `refund_orders`. Customers and ordinary cashiers cannot simulate confirmation.
- A signed notification prompts a fresh lookup of the original reference. The server checks the reference, merchant, amount, currency, reservation and final status. Order, attempt and fulfillment states are independent. An uncertain attempt shows `REVIEW` while an unpaid order stays `PENDING`. A verified late or extra charge can also be in review.
- Resolve an uncertain attempt as unpaid only with independent evidence and authorization. The service refuses an unpaid resolution if a lookup reports success. A verified late or extra receipt requires a refund. An acknowledgment of a discrepancy has no effect on cash, stock or payment status.
- For a regular refund, cancel an unfulfilled paid order first. This marks it `REFUND_DUE`. For a completed sale, select an accepted return. Refunds cannot exceed the allowed merchandise amount or the captured balance. A pending refund prevents another request. Only a completed refund changes the balance. A retry after a lost response must use the original reference.
- Use a short internal ticket reference as evidence. The service keeps a SHA-256 digest of new payment evidence. Store supporting documents in an approved system outside the demo. Never enter card data, account numbers, credentials, personal information or screenshots as references.

## Close the business day

Use the Asia/Phnom_Penh date. Compare each currency separately. Check the following in **Admin → Payments**.

1. Match provider references to the statement. Investigate missing entries, amount differences and charges recorded on another business day. Record each verified gateway receipt or completed refund once, with its statement reference, date, currency, amount and evidence. A variance opens a discrepancy for review. One line per receipt or refund is supported.
2. Compare captured amounts less completed refunds with incoming settlements less statement refunds. The displayed difference is the statement net minus the system net. Review late and duplicate charges even when the net happens to match. Settlement timing can move entries between days.
3. Match COD collections to courier remittances. A collection reference is required before remittance. Record the remittance once in either the payment detail or the courier form. Collection and remittance are separate events.
4. Check cash at the register using the closing count and expected balance, including the opening float and any paid in or paid out. Sign off each difference in **Admin → Cash shifts**. Do not add the opening float to sales.
5. Record evidence for resolved discrepancies. Escalate unresolved cases to the owner. A financial correction never creates a second order or changes the original stock movements.

## Run the worker

Checkout commits the order, reservation, payment intent, attempt and create job together. Refund requests and their jobs also commit together. The request handler tries the first call after the order transaction. Durable rows let another process recover interrupted work. The browser only fetches the current state.

From the repository root, run one batch of verification followed by expiry of conclusively unpaid orders.

```powershell
.\.venv\Scripts\python.exe backend\manage.py reconcile_payments --limit 50
.\.venv\Scripts\python.exe backend\manage.py expire_smcs_orders --limit 50
```

For continuous local testing, repeat those two commands every 15 to 60 seconds with a scheduler or a separate terminal. No scheduler is installed by the migration. Stop the loop with Ctrl+C.

```powershell
while ($true) {
    .\.venv\Scripts\python.exe backend\manage.py reconcile_payments --limit 50
    if ($LASTEXITCODE -ne 0) { break }
    .\.venv\Scripts\python.exe backend\manage.py expire_smcs_orders --limit 50
    if ($LASTEXITCODE -ne 0) { break }
    Start-Sleep -Seconds 15
}
```

The worker claims a job with a 90-second lease and releases database locks before calling the adapter. A crashed worker leaves the job recoverable after the lease expires. A create timeout switches to a lookup of the same reference. Refund retries reuse the same provider key. A worker must still own its lease before applying a result.

Checks back off from 15 seconds to a maximum of 300 seconds. Healthy pending checks continue to the hold deadline. Uncertain work reaches manual review at eight tries. In **Verification jobs**, find the job ID, inspect the exception, and investigate the cause before resuming. For example, to resume job 42 after service recovery, run the following once.

```powershell
.\.venv\Scripts\python.exe backend\manage.py reconcile_payments --resume 42
```

This reuses the existing job, provider reference and refund key. Do not create a replacement charge to test connectivity. The worker refuses to run when neither the simulator nor PayWay is enabled. For a long-running worker process use `--watch SECONDS` (5 to 300), which repeats the batch until stopped.

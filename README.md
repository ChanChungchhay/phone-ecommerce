# Smart Mobile Commerce System

SMCS is a single-location development build for a Cambodian mobile phone retailer. The React storefront, POS and operations console share one Django API and inventory database. The pasted business requirements define the scope. The companion prompt pack provides implementation context.

## Run locally on Windows

Install Python 3.12 and Node.js 22 LTS. Run these commands from the workspace root. The [development guide](docs/development.md) covers prerequisites, ports, environment settings, the Git workflow and troubleshooting.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip==26.3.1
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py seed_demo
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000
```

In a second terminal, run the frontend.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

`manage.py` turns debug on for local commands. Anything served through WSGI or Docker defaults to debug off and needs a generated `DJANGO_SECRET_KEY`.

Open [Storefront](http://127.0.0.1:5173/), [POS](http://127.0.0.1:5173/pos) or [Operations](http://127.0.0.1:5173/admin). The Vite proxy sends same-origin API requests to Django at `127.0.0.1:8000`. Set `SMCS_API_ORIGIN` before starting Vite to change the target.

The demo accounts use the password `SmcsDemo2026!`. Use synthetic data in this environment.

| Account | Access |
| --- | --- |
| `customer` | Storefront orders and notifications |
| `cashier` | POS, cash shifts and authorized handover |
| `stock` | Receiving and inventory operations |
| `manager` | Delegated operations, payment exceptions and reporting |
| `owner` | All business operations and staff permissions |

### Try a sale

1. Add a seeded product to the bag, sign in as `customer` and place a pickup order. Keep the order's pickup reference.
2. Open POS as `cashier` in a separate browser profile. Open a USD cash shift before accepting cash.
3. Move the existing pickup order through preparation, collect cash with the pickup reference and complete handover. Use the order receipt to print or reprint.
4. Check shared availability and reporting as `owner`. Close the cash shift with a counted amount and sign off any difference in **Admin → Cash shifts**.

### Sell at the till

1. Sign in as `cashier` and open [POS](http://127.0.0.1:5173/pos). Pick **Front counter** and enter the opening float.
2. Scan a barcode or type a SKU, serial number or IMEI, then press Enter. A barcode scanner works anywhere on the page. Phones ask for the exact device. Press **?** for the keyboard shortcuts.
3. Press F4, enter the cash received and press F9. The till shows the change and links the printable receipt. For **KHQR demo**, the till shows the QR and waits. Simulate the result in **Admin → Payments**, then hand the items over.
4. Press F6 to collect and hand over an online pickup order by its pickup reference.
5. Close the shift under **Cash drawer**. Sign in as `owner` to sign off the difference in **Admin → Cash shifts** and to edit registers and receipt details in **Admin → Store & registers**.

### Try a simulated KHQR payment

1. Place an order with **KHQR demo**. Leave the order page open. Its QR illustration cannot accept money.
2. In a separate browser profile, sign in as `owner` and open [Admin → Payments](http://127.0.0.1:5173/admin?tab=payments). Select the attempt for that order.
3. Under **Demo gateway**, run a failure, then retry from the order page. Select the new attempt in Admin and simulate success. The order page refreshes automatically. Payment verification leaves the items reserved until handover.

Local management commands enable simulation by default. Set `SMCS_ENABLE_MOCK_PAYMENTS=0` to disable it. The adapter requires debug mode and `SMCS_ENVIRONMENT=development` or `test`. The simulator has no sandbox or live payment connection. ABA PayWay KHQR (Phase 10) is off by default and needs credentials; see [the provider guide](docs/integrations/payment-provider.md).

Run `.\.venv\Scripts\python.exe backend\manage.py reconcile_payments --limit 50` from the repository root to process due checks and refunds. See the [payment review and worker guide](docs/payments.md) for scheduling, timeouts and reconciliation, and the [Phase 9 report](docs/phase-status/phase-09.md) for test results.

## Run on MySQL

### Use an existing local MySQL Workbench database

From the repository root, use the launcher for the existing `smcs` schema on `127.0.0.1:3306`. It starts Django on port 8001 and Vite at [http://localhost:5174](http://localhost:5174). Your SQLite store remains separate.

```powershell
.\.venv\Scripts\python.exe backend\run_mysql.py
```

Enter a MySQL username and password in the terminal. Use an account scoped to this development schema. The launcher keeps the prompted password in memory. To check access and list pending migrations without making changes or starting the servers, add `--check`.

If migrations are pending, review them and back up the schema before typing `MIGRATE`. On a previously empty schema, `DEMO` optionally loads sample products and accounts. The launcher never imports SQLite records or creates a new database. Press Ctrl+C to stop both servers.

### Configure Django or Docker Compose

SQLite is the default for quick local startup. The MySQL configuration uses `DB_ENGINE=mysql` and the `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD` environment variables. Use a dedicated InnoDB database and restrict the runtime account to that database. Django tests need permission on their separate test database.

The local Compose project includes MySQL, Django and Nginx and binds its HTTP port to loopback. Copy `.env.example` to `.env`, then run:

```powershell
docker compose up --build -d
docker compose exec backend python manage.py seed_demo
```

Open [Compose storefront](http://127.0.0.1:8080/). Use the existing volume data for repeat runs. Database and application configuration for a shared environment require separate values and HTTPS.

## Verify changes

See [development verification](docs/verification.md) for the completed checks and release gates.

The [staging and recovery runbook](docs/staging.md) covers the isolated HTTPS stack. The [staff acceptance checklist](docs/uat.md) is ready for reviewers.

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe backend\manage.py test
.\.venv\Scripts\python.exe scripts\check_secrets.py
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
```

CI also runs Ruff, ESLint, Vitest, pip-audit and npm audit. [Development guide §6](docs/development.md#6-checks) lists the pinned versions and how to run them locally.

Run the backend test suite with `DB_ENGINE=mysql` to exercise InnoDB locking and concurrent checkout behavior. Use an isolated development database and seed it after applying the migrations. Django serves health at `/health/`, readiness (database plus applied migrations) at `/health/ready/` and the generated API schema at `/api/v1/schema/`. Every response carries an `X-Request-ID` header that also appears in the logs. Run `python manage.py expire_smcs_orders` periodically in a deployed environment to reclaim conclusively unpaid reservations.

## Development defaults and release decisions

| Topic | Development behavior and pending business decision |
| --- | --- |
| Location | One connected store. Registers are set in Admin; the shift and discount rules (D-07, D-08) are approved. Confirm staff and further registers. |
| Catalog | Synthetic phone and accessory data, with inventory balances shared by the channels. Replace with approved products, images and device inspection records. |
| Identity | SMCS is the working name. Demo visuals are generated illustrations. Approve the brand and production assets. |
| Checkout | Customer account required. Delivery fees and hold periods use provisional defaults. Approve delivery zones, fees, COD rules and guest checkout. |
| Currency | A sale uses a single actual SKU currency. Reports group USD and KHR separately. Approve the display conversion rate, rounding, base currency and accounting rules. |
| Payments | Cash, COD, pickup collection and simulated KHQR. PayWay/Bakong sandbox access, settlement, refunds and live merchant verification require provider and owner approval. |
| After-sales | Approve return eligibility, refund rules, warranty terms, tax and legal invoice requirements before release. |
| Release | Staging, production configuration, privacy/retention review, backup restore, approved policy content and staff UAT remain release gates. |

Reports use the Asia/Phnom_Penh business date and group transactions by channel and currency. Sales recognize fulfilled orders. Refunds and inspected restocks enter the periods when recorded. Cash, verified mock gateway receipts and COD collections are separate from sales revenue. Negative COGS in a return-only period reflects the reversal of the original sale cost for restocked items.

## Inventory, photos and notifications

- In **Admin → Inventory → Serialized stock counts**, a stock keeper checks off the devices physically present under each SKU. Another authorized staff member approves the count. Missing sellable devices leave available stock. Recovered devices go to quarantine until an authorized inspection records their disposition.
- In **Admin → Catalog**, use **Upload photo** when editing a product. **Purchasing → Receive** also accepts photos and inspection details for individual devices. The API accepts still JPEG, PNG and WebP photos up to 4 MB and stores resized WebP images with metadata stripped. Back up `backend/media/` or the `django_media` Docker volume alongside the database.
- Customers can view the order timeline and manage email preferences in their account. Set `SMCS_EMAIL_NOTIFICATIONS_ENABLED=1` with SMTP and `SMCS_TELEGRAM_NOTIFICATIONS_ENABLED=1` with `SMCS_TELEGRAM_BOT_TOKEN` and `SMCS_TELEGRAM_CHAT_ID` only when the corresponding destination and policy are approved. Both channels default to disabled. Keep destination configuration in environment secrets.
- Run `python manage.py deliver_smcs_notifications --limit 50` periodically where outbound delivery is enabled. Transient provider rejections are retried. **Admin → Notifications** shows delivery outcomes and lets authorized staff review uncertain results before retrying.

### Demo imagery

The hero and the phone and charger images in `frontend/public/images/` are free Unsplash photos of real devices, so maker logos are visible. [Asset register](docs/design/asset-register.md) rows A-17 and §6 list each source, photographer and license. `earbuds.webp` was made with the built-in image generation tool and has no branding. The storefront uses these images only when a product has no uploaded photo. Use verified photos for each real SKU and used device.

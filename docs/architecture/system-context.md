# SMCS system context, containers and components

**Phase:** 01 — Architecture
**Status:** Proposed design. Diagrams use Mermaid; each has a text description so it can be reviewed without rendering.

## 1 System context

```mermaid
flowchart LR
    customer([Customer<br/>phone or desktop browser])
    cashier([Cashier<br/>tablet or desktop POS])
    staff([Owner, manager, stock keeper<br/>admin console])
    subgraph SMCS[Smart Mobile Commerce System]
        system[SMCS<br/>storefront · POS · admin · API · worker]
    end
    gateway[[Payment gateway<br/>PayWay proposed / Bakong alt.<br/>mock in development]]
    bank[[Customer bank app<br/>scans KHQR]]
    email[[Email delivery service<br/>not chosen]]
    telegram[[Telegram Bot API<br/>staff alerts, optional]]
    courier([Courier<br/>off-system; COD remittance evidence])
    accountant([Accountant<br/>CSV exports, off-system])

    customer -- browse, order, track --> system
    cashier -- sell, collect, hand over --> system
    staff -- catalog, stock, orders, reports --> system
    system -- create QR / query status / refund --> gateway
    gateway -- signed callback --> system
    bank -- pays KHQR --> gateway
    system -- order emails --> email
    system -- staff alerts --> telegram
    courier -. remittance slip .-> staff
    system -. CSV exports .-> accountant
```

**Description.** Customers use the storefront; cashiers use the POS; owners, managers and stock keepers use the admin console. All three talk only to SMCS. SMCS talks outward to the payment gateway (create a KHQR transaction, query status, refund if supported) and receives the gateway's authenticated callbacks. The customer's bank app pays the gateway, never SMCS. Email and Telegram are optional outbound channels. Couriers and the accountant stay outside the system: courier remittance evidence and CSV exports cross the boundary through staff.

**Trust boundaries.** The internet edge (customers, gateway callbacks) is untrusted. Staff devices are authenticated but still untrusted for authorization. The payment gateway is trusted only for messages that pass its documented authentication and an independent status query (ADR-0005).

## 2 Containers

```mermaid
flowchart TB
    subgraph Browser
        sf[Storefront SPA<br/>React · Vite · /]
        pos[POS SPA<br/>React · Vite · /pos/]
        adm[Admin SPA<br/>React · Vite · /admin/]
    end
    subgraph Host[Application host · one origin over HTTPS]
        nginx[Nginx<br/>TLS, static files, /api and /media proxy]
        api[API process<br/>Django + DRF · Gunicorn]
        worker[Worker process<br/>Django · outbox, scheduled jobs]
        media[(Media storage<br/>local volume in dev,<br/>object storage in prod)]
        db[(MySQL 8.4 · InnoDB<br/>authoritative data)]
        backup[(Encrypted backups)]
    end
    gw[[Payment gateway]]
    mail[[Email service]]
    tg[[Telegram]]

    sf & pos & adm -->|HTTPS JSON /api/v1, session cookie + CSRF| nginx
    nginx --> api
    nginx --> media
    api --> db
    api --> media
    api -->|create payment, status query| gw
    gw -->|"callback /api/v1/webhooks/payments/{provider}"| nginx
    worker --> db
    worker -->|status polling, refunds| gw
    worker --> mail
    worker --> tg
    db --> backup
```

| Container | Technology (proposed) | Responsibility | Talks to |
| --- | --- | --- | --- |
| Storefront SPA | React, TypeScript, Vite, Tailwind, shadcn/ui, Motion, TanStack Query, i18next | Discovery, cart, checkout, payment status, account, orders, warranty | API |
| POS SPA | Same stack, minimal motion | Shift, sale, unit scan, cash, KHQR, pickup handover, receipts | API |
| Admin SPA | Same stack | Catalog, inventory, purchasing, orders, payments, returns, reports, settings | API |
| Nginx | Nginx | TLS termination, static assets, same-origin proxy, upload size limits, security headers | API, media |
| API process | Django + DRF under Gunicorn | All business rules via domain services; synchronous request handling | MySQL, media, gateway |
| Worker process | Django management command `run_worker` | Outbox dispatch, reservation expiry, payment status polling, notification delivery, pickup hold expiry, lease recovery | MySQL, gateway, email, Telegram |
| MySQL | MySQL 8.4 LTS, InnoDB, utf8mb4, strict SQL mode, UTC | Single source of truth for every module | — |
| Media storage | Local filesystem (dev); S3-compatible object storage (prod, provider not chosen) | Product and unit images after validation | — |
| Backups | Encrypted dumps, off-host copy | Recovery per D-42 | — |

Scaling path: the API and worker scale horizontally (stateless; sessions in the database, outbox leases with SKIP LOCKED). MySQL is the single writer. No cache is required for correctness; any later read cache must never be the source of stock or payment truth (NFR-03).

## 3 API components

```mermaid
flowchart TB
    subgraph L5[Layer 5 · read and notify]
        reporting[reporting]
        notifications[notifications]
    end
    subgraph L4[Layer 4 · commerce]
        carts[carts]
        orders[orders]
        fulfillment[fulfillment]
        pos[pos]
        returns[returns]
        warranty[warranty]
    end
    subgraph L3[Layer 3 · payment]
        payments[payments<br/>gateways: mock, payway, bakong]
    end
    subgraph L2[Layer 2 · stock and price]
        pricing[pricing]
        inventory[inventory]
        purchasing[purchasing]
    end
    subgraph L1[Layer 1 · identity and catalog]
        accounts[accounts]
        catalog[catalog]
    end
    subgraph L0[Layer 0 · kernel]
        core[core<br/>money · errors · idempotency · outbox · numbering]
        audit[audit]
        storeconfig[storeconfig]
        locations[locations]
    end

    carts --> orders
    carts --> pricing
    orders --> pricing & inventory & payments & accounts
    fulfillment --> orders & inventory & payments
    pos --> orders & fulfillment & payments & inventory
    returns --> orders & inventory & payments
    warranty -. events .-> orders
    purchasing --> inventory
    inventory --> catalog & locations
    pricing --> catalog & storeconfig
    payments -. events .-> orders
    notifications -. outbox events .-> orders & payments & fulfillment & inventory
    reporting -->|selectors only| orders & payments & inventory & pos & returns
    L1 --> L0
    L2 --> L0
    L3 --> L0
```

Solid arrows are allowed service or selector calls (downward only). Dotted arrows are event subscriptions: the arrow points from the subscriber to the publisher, and the publisher never imports the subscriber. Module responsibilities, public interfaces and events are in [modules.md](modules.md).

## 4 Request path inside the API

```mermaid
flowchart LR
    req[HTTP request] --> mw[Middleware<br/>request ID · session · CSRF · throttle]
    mw --> view[DRF view<br/>serializer validation · permission check]
    view --> idem[core.idempotency<br/>claim key in transaction]
    idem --> svc[Domain service<br/>locks · guards · writes · events]
    svc --> db[(MySQL)]
    svc --> outbox[core_outbox_event]
    view --> resp[DTO serializer<br/>public or staff projection]
```

Every response carries `X-Request-ID`. Errors use the shared error body ([api README](../api/README.md#errors)).

## 5 Deployment environments

| Environment | Purpose | Data | Payment gateway | Notes |
| --- | --- | --- | --- | --- |
| Development | Local Windows 11 with Docker Compose or native processes | Synthetic seed | Mock only | Same-origin via Vite proxy |
| Test / CI | Automated tests | Synthetic fixtures | Mock and recorded contract fixtures | MySQL service container required for integration and concurrency tests |
| Staging | Release rehearsal | Synthetic | Provider sandbox once credentials exist (D-35) | Mirrors production configuration |
| Production | Live store | Real | Live gateway only after D-34–D-37 approval and controlled live test | Not provisioned (D-02) |

Environment is set by `SMCS_ENVIRONMENT`; production refuses to start with `DEBUG`, mock payments, demo seed commands or missing secrets.

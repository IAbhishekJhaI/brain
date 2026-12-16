# Execution Flow — Pantry (demo shop)

> **Snapshot of the CURRENT code — not a changelog.** When code changes,
> re-trace the affected flow and replace its block. No `[CHANGED]` tags, dates,
> or "was / no longer / supersedes" wording; rationale goes in `decisions.md`.
> Notes ≤ 80 chars, flows ≤ 40 lines. View it with
> `flow-viewer.html` (same folder).

## Overview

```components
Browser -> API : HTTPS
API -> Postgres : SQL
API -> Redis : cache
API -> Stripe : charge
Stripe -> API : webhook
API -> Worker : queue
Worker -> Email : send
```

```layers
Browser  : web/src
API      : api/routes
Services : api/services
Worker   : worker
```

Pantry is a small demo shop: a React storefront, a FastAPI backend, and a
worker for slow jobs. This file exists to demo the brain-docs flow viewer.

## Flow: Checkout {#checkout}

Trigger: shopper clicks "Pay" on /cart

```flow
== In the browser — check the cart, send the order
web/src/cart/CartPage.tsx :: onPay()  — validate cart, show spinner
  | plain: The shopper presses Pay and the page checks the cart looks right.
  | passes: Cart { lines[], couponCode? }
  web/src/lib/api.ts :: createOrder(cart)
    @sign-in
    => POST /api/orders
== On the server — price it, save it
      api/routes/orders.py :: create_order()  — parse body, load user
        | plain: The server receives the order and checks who is buying.
        api/services/pricing.py :: price_cart(cart)
          | plain: Works out the final price, including any discount.
          | passes: PricedCart { lines[], total }
          | fails: Tax service down → uses the cached rate table.
          cache: tax_rates
          [if coupon] apply_coupon()  — percent or fixed, never below 0
        db: INSERT orders (status=pending)
== Payment — charge the card
        api/services/payments.py :: charge(order)
          | plain: Asks Stripe to take the money from the shopper's card.
          | fails: Card declined → order stays pending, page shows the reason.
          ext: Stripe PaymentIntent create
          → client_secret
        ~ worker/jobs/email.py :: send_receipt(order_id)
  [if API error] showToast()  — keep the cart, offer retry
```

## Flow: Sign in {#sign-in}

Trigger: any request from a signed-in shopper, or the /login form

```flow
== Get a token
web/src/auth/LoginForm.tsx :: onSubmit()  — email + password
  | plain: The shopper types their email and password.
  => POST /api/session
    api/routes/session.py :: create_session()
      api/services/users.py :: verify_password(email, pw)
        | plain: Checks the password against the stored hash.
        | fails: Wrong password 5 times → account locked for 15 minutes.
        db: SELECT users WHERE email = ?
      api/services/tokens.py :: issue(user_id)  — 15 min JWT + refresh
        | passes: Session { access, refresh }
        cache: refresh tokens
== Use the token
web/src/lib/api.ts :: request()  — attach Bearer token
  [if 401] refresh()  — one retry with the refresh token
  [else] → response
```

## Flow: Payment webhook {#payment}

Trigger: Stripe calls POST /api/webhooks/stripe

```flow
== Trust the event
api/routes/webhooks.py :: stripe_webhook()  — verify signature
  | plain: Stripe tells us a payment went through; we check it's really Stripe.
  | fails: Bad signature → 400, Stripe retries for up to 3 days.
  [if seen before] → 200  — idempotent on event id
== Settle the order
  api/services/orders.py :: mark_paid(order_id)
    | plain: Marks the order as paid and reserves the stock.
    | passes: Order { status: paid }
    db: UPDATE orders SET status = paid
    db: UPDATE stock SET reserved = reserved + qty
    queue: fulfilment
  ~ worker/jobs/fulfil.py :: pack(order_id)
    | plain: Sends the order to the warehouse to be packed.
    ext: Warehouse API create shipment
  → 200
```

## Flow: Search {#search}

Trigger: shopper types in the search box

```flow
== Ask
web/src/search/SearchBox.tsx :: onChange()  — debounce 200 ms
  | plain: Waits until the shopper stops typing, then searches.
  => GET /api/search?q=
== Answer
    api/routes/search.py :: search(q)
      cache: search results (60 s)
      [if cache miss] api/services/catalog.py :: find(q)
        | plain: Looks up matching products by name and tag.
        | passes: Product[] (max 20)
        db: SELECT products WHERE tsv @@ q
      → Product[]
  render results
```

## Key files

| Concern | Files |
|---|---|
| Checkout | `web/src/cart/CartPage.tsx`, `api/routes/orders.py`, `api/services/pricing.py` |
| Auth | `web/src/auth/LoginForm.tsx`, `api/routes/session.py`, `api/services/tokens.py` |
| Payments | `api/services/payments.py`, `api/routes/webhooks.py` |
| Search | `web/src/search/SearchBox.tsx`, `api/services/catalog.py` |

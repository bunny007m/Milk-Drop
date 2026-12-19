# Supabase Android build

The configured Supabase build includes the UI and connects to the Milk Drop Edge Function. The public source defaults to the local demo until configured. Its signing certificate matches the earlier debug build. The emulator installed and displayed the sign-in screen with no adb reverse. A successful interactive Android login on a physical phone was not confirmed.

The cloud UI uses separate admin Supplier view and Customer view tabs. The local Supabase suite passed role isolation, admin view switching, group invitation, joining, private messaging, supplier subscription gating, milk bookings and persistence.

In the connected preview a supplier tapped **Pay ₹100 · Test** and generated a QR code after signing back in. A test customer selected Free, Daily, Family and Premium with one tap, joined the supplier’s group, and confirmed a one day booking with one tap. Every test activation collected ₹0. No Razorpay screen opened. The customer’s milk bill was unchanged.

The isolated local PostgreSQL suite in qa/supabase.js also checks cross-group separation, the admin chat restriction, a monthly subscription, stock priority, all three milk types, timely and late cancellations, bill settlement, leaving and supplier removal. The optional Flask backend passed 21 unit tests in its own isolated suite. The following notes cover the standalone Flask workflow and the optional provider checkout.

# Milk Drop test report

## Results

- All 21 backend tests pass.
- Customer, milk supplier, and app admin browser journeys pass in Chromium. Responsive views were checked from 320 px through 768 px, including English and Malayalam.
- A separate species walkthrough passed for cow, goat, and buffalo milk, including different bookings, separate yield and delivery records, shortage handling, and a combined ₹360 month bill.
- The JavaScript parses successfully with Node.
- With provider checkout enabled for both roles, Razorpay Test Mode completed captured card payments for a ₹49 customer plan and the ₹100 supplier plan. The backend verified provider status and signature before enabling access. Synthetic contact data and test credentials were used.

## Role and feature walkthroughs

| Role | Checks that passed |
| --- | --- |
| Customer | Sign up, phone or username login, English/Malayalam, free and paid plans, group join/leave, private chat, bookings, early opt-out, late cancellation, milk selection, billing, payment, CSV download, and customer details isolation |
| Milk supplier | Sign up, supplier plan, separate delivery group and QR invite, milk-type selection, yield logging, shortage allocation, delivery updates, customer chat threads, news publishing, reports, removal, and group management |
| App admin | Free login, hidden admin panel, role-gated controls, group switching, customer contact access, news drafts and publication |
| Access boundaries | Backend tests check private phone/email visibility, group isolation, customer-to-supplier chat privacy, admin-only actions, blocked re-entry, and unauthorized membership changes |

## Simulated billing checks

The isolated UI test completed a ₹100 supplier plan, all four customer plan choices, a ₹5 single day booking, a ₹2,015 monthly advance and a ₹60 bill settlement with one tap each. The ledger labels these as test payments and records zero cash collected. The Android English and Malayalam screens passed. Test accounts and a temporary database were used.

One mixed-species flow booked cow, goat, and buffalo milk at 1 L, 2 L, and 3 L, recorded separate yield and delivery quantities, then paid a ₹360 combined bill. All balances settled to zero.

## Razorpay Test Mode

The hosted Razorpay checkout opened with Test Mode credentials and a ₹49 order. A test card payment was captured. The app backend checked the order, amount, currency, capture state, refund state and signature. The customer plan activated only after server confirmation. A separate ₹100 supplier test payment completed the same way before one-tap testing was enabled.

The synthetic checkout fixture also passed failure, timeout, reload, receipt retry, and duplicate-activation checks. No card was saved. Test Mode transactions do not move real money.

## Regression fixes

- Leaving a group after delivery preserves the original stock and delivery history. Departed homes leave the active customer list and can still view their last bill.
- A customer’s late departure follows the cutoff policy. Supplier removal cancels pending deliveries without adding an extra no-show charge. Advance credits still require manual settlement.
- Payment confirmation rejects mismatched orders, bad signatures, uncaptured or refunded payments, wrong amounts, and unauthorized accounts. Repeated confirmation does not activate another plan.
- Three milk inventories stay separate. A customer’s confirmed booking remains bound to its selected milk type, including after supplier availability changes.

## Not covered by these checks

Production Live Mode, a real UPI app handoff, physical Android camera scanning and GPS permission on a phone were not tested. The connected debug APK uses Supabase. Only the optional local build needs a development server. Keep the app in Test Mode until the production account, hosting, live payment methods and Android return flow are validated separately.

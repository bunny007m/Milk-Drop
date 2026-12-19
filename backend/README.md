# Milk Drop

Mobile web application for one farm. Use Python 3.11+ with a fresh virtual environment. From the extracted directory run

    python3 -m pip install -r requirements.txt
    python3 -m unittest
    python3 setup_accounts.py
    SAMPLE_DATA=1 python3 app.py

Visit http://127.0.0.1:5050 on the same computer. The built-in server is for local testing. To preview on a phone, use a private HTTPS deployment. Run setup_accounts.py only once. Open the generated private accounts.json locally. Each row contains an account ID, a display name and a random trial password. Do not distribute this file. Give each person only their own credentials. Sign in with the ID and password. The phone number can replace the customer ID after it is saved. This uses a password, without SMS verification. Sample data is for the six trial households only. Omit SAMPLE_DATA for real accounts and start with a fresh DB. Without accounts, the public demo uses sample.db and disables saving contact details.

## Contacts and privacy

- admin can see and edit all customer emails, phones and delivery locations.
- farm is the society owner and can see and edit phones and delivery locations. Customer email is withheld.
- driver can view phones and delivery locations, record delivered quantities and mark no-shows. No billing access.
- Customer IDs a through f can only access their own profile. A phone number must be unique. Ten-digit numbers use +91. For other countries enter the international prefix.

Use Contacts → Edit details. Enter an address, paste an HTTPS Google Maps place or share link, or choose Use current location on the device at the delivery point. GPS requires permission and HTTPS or localhost. Allow location access in Android and the browser. Check the position before saving. A GPS pin replaces a link and vice versa. Clear both to use only the address. Open map sends the selected location or address to Google Maps. Call opens the phone dialer. No continuous tracking. Clear fields and save to remove contact data. Only save details with consent.

Keep the private account file and SQLite files outside any public file server or source control. Edit the private file locally and restart to change accounts. Reserve admin, farm and driver for staff. Never reuse IDs. Use unique opaque customer IDs and keep email addresses out of display names. The provisioned accounts belong to the main area. New suppliers have separate groups.

## Daily routine

Edit the morning yield in half litres. Available stock excludes both reserved and delivered litres. The dashboard refreshes every 15 seconds when idle. Open a household with the arrow. Set allocation pins a quantity and reallocates remaining supply. Reduce another allocation first if needed. Reset to auto removes the pin. Mark actual deliveries, including zero for missed supply, before closing each day. Completed entries are final. Pending bookings retain advance charges until processed. No-show and late cancellation release stock and charge full price. Timely skips and supply shortfalls reduce that month's balance. Refund negative balances manually and track payouts separately. There is no automatic credit transfer or refund processing.

Customers prepay a single fee or all daily charges for a fixed term equal to the starting month's length. Plans renew manually. Billing splits by service month. Use Billing to select a month and settle outstanding charges. Settlement entries use the first day of the service month. The farmer can select each household in Billing or Bookings.

## Configuration

Set RATE, FEE and CUTOFF as whole numbers before first use. Defaults are 60 INR/L, 5 INR per delivery and 20 IST on the preceding day. Changing rates recalculates historical charges. Use a new database for different pricing.

Set ACCOUNTS as a private JSON environment variable mapping each unique account ID to a display label and password, for example

    {"farm":["Farmer","replace-one"],"h1":["Mira · 10 Lake Road","replace-two"]}

Use long unique passwords, simple alphanumeric IDs and a random SESSION_SECRET. ACCOUNTS overrides the local file. Use a new dairy.db for a new deployment. Add admin and driver entries with independent passwords when needed. Configure accounts before taking bookings. Keep IDs stable. Without gateway keys payments are simulated, including for configured accounts. Never switch a simulated database to live mode.

## Razorpay

Use an HTTPS server with RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET, ACCOUNTS and SESSION_SECRET. Start with test credentials and a separate DB. Enable automatic capture, UPI and cards on the merchant account. Checkout methods depend on provider eligibility. The server checks the provider order, signature, payment ID, order ID, capture flag, status, currency, amount and refund fields. If verification times out after checkout returns a receipt, use Check previous payment in the same browser tab. This rechecks the existing payment. It does not start another order. Closing the tab or losing the receipt requires manual reconciliation. See [Standard Checkout](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/) and [payment lookup](https://razorpay.com/docs/api/payments/fetch-with-id/).

Before taking real money, validate test transactions and failed or interrupted checkouts. Add webhook reconciliation for missed callbacks, hardened authentication with password hashing and login throttling, backups and a refund audit trail. Current credentials are environment-managed plaintext and payment confirmation relies on a browser callback. Reconcile unmatched captures in the merchant dashboard before retrying. Keep SQLite on persistent private storage. The single JSON record is designed for small-scale trials.

## Language

Select മലയാളം beside the page title to switch to Malayalam. Choose English to switch back. The preference is local to this browser. Customer details, native date pickers and external payment screens retain their own language.

## Customer sign-up and admin panel

Select Customer or Milk supplier at sign-up. Enter a unique username, email, phone and password. No code or group name is required at registration. Sign in with username, email or phone and password. Customer usernames initially label their household in the inbox. Profile edits change the display label. Passwords created through sign-up are stored as salted hashes.

### Private delivery groups

- Suppliers activate their ₹100 monthly access after signing in. Generate QR code opens the current invitation. Create delivery group makes another separate group under the same plan. Switch via Delivery groups. Rename or replace a code in Group invitation. Only the supplier account can make codes. An admin can switch groups to review each customer list but cannot generate codes or read private messages.
- Each invitation is a ten-character code. The downloadable PNG contains that code as text. Share it only with intended households. Anyone who has the current code can join. This is invitation-based access and does not check GPS or proof of residence. Replacing a code stops new joins with the old code and keeps existing members.
- Customers see the Free, ₹49, ₹99 and ₹149 plans after login. Enter the code in Join delivery group. Where BarcodeDetector and camera access are supported, Scan QR fills the code. Otherwise use a QR reader and enter the code. Check the code before joining. One customer account joins one group. Add your address under Contacts. Chat is one-to-one with that group's supplier. The supplier switches groups to see the named inbox for each group.
- Each group has a separate set of customers, news, deliveries, inventory and charges within the same SQLite database. The main group retains existing accounts and records. Use HTTPS for camera access on actual phones. The loopback demo is local to the host.

Only the provisioned admin sees Admin panel after signing in. It lists customers, self-registration dates, emails and phone numbers, with a shortcut to edit contact details. The server checks the admin session on every panel request. Self-registration cannot grant admin access.

This trial does not verify email or phone ownership. Before public launch, add contact verification, rate limiting, password recovery and secure storage for the separately provisioned staff and trial passwords.

## News and updates

Open Admin panel → News & updates → New update. Enter the title and message in English or Malayalam. Choose Everyone (all signed-in accounts), Customers, or Staff (admin, owner and driver). The society owner and delivery staff can also publish and edit their own posts from News. The admin can moderate all posts. Save a private draft or publish it to Today. Readers can open All updates to read the full messages. Pinned items come first, then most recently updated items. Optional expiry includes the selected date in India time. Edit, unpublish or delete from the same panel. Unpublishing keeps a draft. An expired item remains available to the administrator.

Updates appear on refresh or during idle polling. There are no device push notifications or automatic translations. Publishing changes in-app content only. Software releases still require deploying code.

## Appearance

Select the moon or sun in the top right on the sign-in page or any dashboard. Milk Drop starts with an off-white background and remembers light or dark mode in this browser. The landscape, navigation and form transitions support the device's reduced motion setting. The artwork and animation are embedded in the app.

The front page features two animated cows, flying crows, a turning windmill and moving sky. Scroll toward the bottom to fill the illustrated milk can. Its fill level reflects the scroll position only. Each navigation item plays a different dairy-themed animation. These effects are decorative and stop under reduced motion.

## Monthly app access

View the four plans from sign-in or the admin panel. Customers choose View plans on Today, Bookings or Billing. Free is the default and retains all milk booking and billing features. Daily (₹49) adds the last seven days of deliveries. Family (₹99) adds the prior month comparison. Premium (₹149) adds a CSV statement download. Open Billing to use the reports. All paid tiers include lower-tier benefits. The comparison uses billed charges including booking fees and pending advances. The CSV includes milk charges and payments only.

App purchases use the same checkout but have a separate payment history. Plans begin on payment confirmation in India time and run through the day before the matching date next month, or the last day of the next month if shorter. No automatic renewal. Pick another plan after expiry. In the event of two separately paid overlapping checkout sessions the second term queues after the first. This trial uses simulated checkout unless a gateway is configured.

## Society and delivery

Sign in as farm or driver. In an authenticated deployment the society needs one ₹100 payment per month, shared by those two roles. Either account can pay. Reopen or refresh the other account to see the active plan. The server checks access and price. Both receive weekly delivery totals, monthly comparisons and a CSV delivery report. Individual permissions remain separate. The admin has free access, including aggregate reports, without joining private conversations. The four customer plans are unchanged. This is a manual renewal. The local demo simulates payments.

News follows Bookings in the bottom menu. Scroll past the articles to Add news. Staff can edit, publish and remove their own updates. The app admin can manage all posts. Customers can read eligible published posts only.

Delivery chat connects each signed-in customer with the driver. If no driver account is provisioned, the society owner is the delivery contact instead. With both accounts configured, only the driver sees the customer chat inbox. Messages remain associated with that account. The open chat polls every three seconds. Unread counts refresh in the inbox and when the home view refreshes. There are no push notifications or attachments. Messages are stored as plain text in the private SQLite database, without end-to-end encryption. Access restrictions apply within the app. Protect backups and configure retention before accepting real customer messages. The unauthenticated sample mode has no chat.

## Leave or remove a household

A customer can select Leave delivery group in the group banner. After confirmation, the account returns to the unjoined state and its chat access ends. Future pending bookings are cancelled. The existing cutoff applies to voluntary departure. A supplier removing a customer cancels pending deliveries without adding charges. Advance credits require manual settlement. Completed deliveries still count against the original group’s stock. The disconnected account can view a snapshot of the last group’s ledger. After joining a different group, the new group sees only its own transactions. The supplier can remove a household from Contacts. Removed accounts keep their personal profile and billing history in the unjoined area. The supplier's group keeps a block on removed accounts, so its invitation code cannot be used to rejoin. Existing completed delivery and payment records remain in the archived account history.

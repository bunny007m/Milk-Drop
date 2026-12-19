# Milk Drop

Milk Drop is an Android app for local milk delivery in English and Malayalam. It supports cow, goat and buffalo milk, with separate daily stock and delivery records for each.

- Suppliers log yield, allocate milk, adjust shortages, create delivery groups and share QR invitations.
- Customers join a group, book a day or a month, skip deliveries before the cutoff, chat privately with the supplier and review bills.
- Admins can switch between customer and supplier views and publish announcements.

## Try the app

The default debug build uses a local Flask demo. To use a phone independently of your computer, follow the [Supabase setup](#connect-your-own-supabase-project).

Open the directory containing `settings.gradle` in Android Studio. Install SDK Platform 37 and Platform Tools, sync Gradle and connect one emulator or device running Android 8.0 or later. Use Python 3.11 or newer for the demo.

On Linux and macOS run

    python3 -m venv .venv
    .venv/bin/python -m pip install -r backend/requirements.txt
    .venv/bin/python demo.py

On Windows run

    py -3 -m venv .venv
    .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
    .venv\Scripts\python.exe demo.py

Keep the server running and press **Run** in Android Studio. The demo uses port 5050. If another Milk Drop preview is running on that port, close it first to keep the data separate.

1. Sign up as a supplier and sign in. Tap **Pay ₹100 · Test**, create a delivery group and generate an invitation.
2. Open [the local demo](http://127.0.0.1:5050/) on the same computer in a separate browser. Register a customer, sign in and join using the invitation code.
3. Choose a plan and book a delivery. Return to the supplier view to record yield, check allocations and log delivery.

Use sample details for the demo. The helper generates private accounts in `backend/accounts.json` and local data in `backend/android-demo.db`. Both files are ignored by Git.

## Test payments

Customer plans include Free, Daily (₹49), Family (₹99) and Premium (₹149). Suppliers use a ₹100 monthly plan. In test mode one tap approves plan changes, booking fees, monthly advances and bill settlements inside the app. These actions update the simulated ledger. No money is collected.

## Connect your own Supabase project

1. Follow the [Supabase backend guide](supabase/README.md) to set up an empty database and deploy the `milkdrop` function. For the one-tap test experience, set `MILKDROP_TEST_APP=true` in that project's Edge Function secrets.
2. Copy `milkdrop.properties.example` to `milkdrop.properties` in the project root. Fill in your project reference and publishable client key. Keep database credentials, service keys and payment secrets on the server.
3. Sync Gradle and rebuild the app. With the properties file present, Android bundles the interface locally and communicates with your backend over HTTPS. Sign-in and shared features require internet access.
4. For a desktop preview of that same project, install the Python dependencies and run `python3 supabase_preview.py`. It uses the same port as the Flask demo. Run one server at a time.

You can build the debug APK with `./gradlew :app:assembleDebug`. The APK is written to `app/build/outputs/apk/debug/app-debug.apk`. To use the local demo while a cloud configuration exists, build with `-PmilkDropLocal=true`.

## Optional custom Flask server

To use a separately hosted copy of **backend/** set `milkDropUrl=https://your-host.example` in Gradle properties to its trusted HTTPS origin and rebuild. This overrides the bundled Supabase interface. Keep all accounts, secrets and SQLite files out of web roots.

## Repeat the local Flask checks

Use an isolated test environment without merchant credentials. The automated tests use temporary SQLite files. No physical device or payment account is required.

    (cd backend && python3 -m unittest -v)
    python3 -m pip install playwright
    python3 qa/mobile_roles.py
    python3 qa/checkout_fixture.py

The UI scripts use Chromium at /usr/bin/chromium by default. Set CHROMIUM_PATH for another local installation. The checkout fixture intercepts the provider script and API requests and simulates failure and recovery. The connected preview was tested with one-tap test approvals for customer plans, milk bookings, the monthly advance and bills. See QA.md for the tested scenarios.

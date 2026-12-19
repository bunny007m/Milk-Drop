# Milk Drop on Supabase

The project uses a private PostgreSQL schema called `milkdrop` and the `milkdrop` Edge Function. The Android build contains the project endpoint and the publishable key. The function uses the [Supabase-provided database URL](https://supabase.com/docs/guides/functions/connect-to-postgres) with prepared statements disabled for transaction pooling. Database credentials stay on the server.

## Identity and access

The app keeps its existing username, phone or email login. It uses Milk Drop accounts in Postgres with salted PBKDF2-SHA256 password verifiers and random, expiring sessions stored as hashes. This is custom authentication. These accounts do not appear under Supabase Auth users. Phone and email ownership are unverified. Admin and society-owner roles are reserved. Users can only register as customers or suppliers. A supplier owns a first delivery group and can add groups under the same plan. A separate society owner can be provisioned by an operator using the supplier and group links.

The function handles authentication itself. The platform JWT check is disabled for this endpoint to support the public sign-up and sign-in requests. All other data operations require a Milk Drop session. Never expose the sessions table or the password verifiers. Row level security is enabled with no end-user table policies, and schema access is revoked for client roles. The database owner runs the transaction, so the function enforces membership and role checks. It serializes group changes and uses server time in India. Each open chat polls for its latest 500 messages. Leaving or being removed deletes that household’s messages for the group. The previous bill is visible to a detached customer until joining another group. Historical delivery and payment rows remain in the original group.

## Admin views and supplier access

Only the reserved admin account receives the **Supplier view** and **Customer view** tabs and the account directory. The admin can inspect supplier groups and customer accounts while regular customers and suppliers only receive their own role's pages. An admin-owned delivery group is exempt from the supplier subscription. The Edge Function requires an active supplier plan for delivery tools, QR codes and customer joins. Test access is separate from live payment confirmation.

## Set up a test project

1. Create a Supabase project and link the CLI to it from the Android project root with `supabase link --project-ref YOUR_PROJECT_REF`.
2. On a new empty project, inspect the migration under `supabase/migrations` and run `supabase db push` once. The migration creates the private Milk Drop schema.
3. Set `MILKDROP_TEST_APP=true` in the function environment to enable simulated payments. Use a test project with sample data. This mode works without a merchant account.
4. Run `supabase functions deploy milkdrop` from the project root using the included `supabase/config.toml`.
5. Configure the Android client as described in the [project README](../README.md). Create new accounts using the customer and supplier sign-up options.

One tap activates an app plan or creates a simulated transaction in the test ledger. Simulated bookings create delivery rows and update balances. Test plan selections are temporary. The test project and its records should remain separate from real business accounts.

## Repeat the tests

Use a disposable local PostgreSQL database named postgres with test roles anon and authenticated and the migration applied. Set `MILKDROP_TEST_SOCKET` to the path to its Unix socket in a private directory under /tmp. With no Razorpay variables in that shell, run `deno run --allow-net --allow-read --allow-write="$MILKDROP_TEST_SOCKET" --allow-env --allow-sys qa/supabase.js`. The suite uses synthetic accounts and mocks the payment provider to exercise confirmation and entitlement checks. It does not make or certify a real payment. Discard that test database afterwards. Do not point this test at production.

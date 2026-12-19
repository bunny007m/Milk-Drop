// Isolated configuration and gateway tests. Never contact Razorpay here.
import assert from "node:assert/strict";
for (
  const name of [
    "MILKDROP_SUPPLIER_KEY_ID",
    "MILKDROP_SUPPLIER_KEY_SECRET",
    "MILKDROP_SUPPLIER_TEST_MODE",
    "SUPABASE_URL",
    "MILKDROP_TEST_APP",
    "MILKDROP_CUSTOMER_QUICK_TEST",
    "RAZORPAY_KEY_ID",
    "RAZORPAY_KEY_SECRET",
  ]
) Deno.env.delete(name);
const modulePath = "../supabase/functions/milkdrop/payments.js";
const cfg = await import(modulePath);
Deno.env.set("MILKDROP_TEST_APP", "true");
const standalone = await import(modulePath + "?standalone");
await standalone.loadSandbox(() => assert.fail("Test app accessed Vault"));
assert(standalone.instantCustomerTest() && standalone.instantSupplierTest());
Deno.env.delete("MILKDROP_TEST_APP");
const secret = crypto.randomUUID();
const data = { key: "rzp_test_local", secret, mode: "test" };
const vault = (value) => () => [{ decrypted_secret: JSON.stringify(value) }];
await cfg.loadSandbox(() => []);
assert.equal(cfg.supplierReady, false);
await assert.rejects(cfg.order(100, true));
await assert.rejects(
  cfg.loadSandbox(vault({ ...data, key: "rzp_live_fixture" })),
);
assert.equal(cfg.supplierReady, false);
await cfg.loadSandbox(vault(data));
assert(cfg.supplierReady && cfg.supplierTestMode && !cfg.demo);
assert(cfg.instantCustomerTest());
Deno.env.set("MILKDROP_CUSTOMER_QUICK_TEST", "false");
assert(!cfg.instantCustomerTest());
Deno.env.delete("MILKDROP_CUSTOMER_QUICK_TEST");
globalThis.fetch = async (url, options) => {
  assert.equal(url, "https://api.razorpay.com/v1/orders");
  assert.equal(
    options.headers.Authorization,
    "Basic " + btoa(data.key + ":" + secret),
  );
  return Response.json({
    ...JSON.parse(options.body),
    id: "order_example",
    status: "created",
  });
};
assert.equal((await cfg.order(100, true)).key, data.key);
assert.equal((await cfg.order(49)).key, data.key);
await assert.rejects(cfg.order(1, true));
Deno.env.set("MILKDROP_SUPPLIER_TEST_MODE", " false ");
Deno.env.set("MILKDROP_SUPPLIER_KEY_ID", "rzp_live_fixture");
Deno.env.set("MILKDROP_TEST_APP", "true");
Deno.env.set("MILKDROP_SUPPLIER_KEY_SECRET", secret);
const live = await import(modulePath + "?live");
await live.loadSandbox(() => assert.fail("Unexpected use of Vault"));
assert(live.supplierReady && !live.supplierTestMode);
assert(!live.instantSupplierTest());
assert(!live.instantCustomerTest());
assert.equal(
  live.supplierHistory([{
    tier: "society",
    paid: 0,
    simulatedTest: true,
    testAmount: 100,
  }]).length,
  0,
);
assert.equal(
  live.supplierHistory([{ tier: "society", paid: 100, verifiedTest: true }])
    .length,
  0,
);
Deno.env.set("MILKDROP_SUPPLIER_TEST_MODE", "true");
const mismatch = await import(modulePath + "?mismatch");
assert(!mismatch.supplierReady);
await assert.rejects(mismatch.order(100, true));
console.log(
  "PASS: missing configuration, Vault test keys, verified modes and live isolation",
);

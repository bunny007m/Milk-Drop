import { check, fees, id, InputError, plan, same } from "./support.js";
const setting = (name) => (Deno.env.get(name) || "").trim();
let key = setting("RAZORPAY_KEY_ID");
let secret = setting("RAZORPAY_KEY_SECRET");
export let demo = !key && !secret;
export let provider = demo ? "demo" : key;
const mode = setting("MILKDROP_SUPPLIER_TEST_MODE").toLowerCase();
export let supplierTestMode = mode === "true";
const dedicatedId = setting("MILKDROP_SUPPLIER_KEY_ID");
const dedicatedSecret = setting("MILKDROP_SUPPLIER_KEY_SECRET");
// Enable simulated payments only by explicit server configuration.
const testSetting = setting("MILKDROP_TEST_APP").toLowerCase();
const testOrEmpty = (k, s) =>
  (!k && !s) || (!!s && /^rzp_test_[A-Za-z0-9]+$/.test(k));
export const standaloneTest =
  testSetting === "true" &&
  (!mode || mode === "true") && testOrEmpty(key, secret) &&
  testOrEmpty(dedicatedId, dedicatedSecret);
// Never mix credential pairs or fall back to customer credentials in live mode.
const useSharedSandbox = supplierTestMode && !dedicatedId && !dedicatedSecret;
let supplierKey = useSharedSandbox ? key : dedicatedId;
let supplierSecret = useSharedSandbox ? secret : dedicatedSecret;
export let supplierReady = !!supplierSecret &&
  (supplierTestMode
    ? /^rzp_test_[A-Za-z0-9]+$/.test(supplierKey)
    : (mode === "" || mode === "false") &&
      /^rzp_live_[A-Za-z0-9]+$/.test(supplierKey));

if (standaloneTest) supplierTestMode = supplierReady = true;
// The one-tap test app needs neither gateway credentials nor a Vault lookup.
export async function loadSandbox(sql) {
  if (standaloneTest) return;
  if (dedicatedId || dedicatedSecret || mode || key || secret) return;
  const [record] =
    await sql`select decrypted_secret from vault.decrypted_secrets
    where name='milkdrop_razorpay_sandbox'`;
  if (!record) return;
  const config = JSON.parse(record.decrypted_secret);
  check(
    config.mode === "test" && /^rzp_test_[a-zA-Z0-9]+$/.test(config.key) &&
      typeof config.secret === "string" && config.secret.trim().length > 0,
    "Invalid sandbox configuration",
  );
  key = supplierKey = provider = config.key;
  secret = supplierSecret = config.secret;
  supplierTestMode = supplierReady = true;
  demo = false;
}
// Only the server chooses the test flow. Live accounts always require capture.
export function instantSupplierTest() {
  if (standaloneTest) return true;
  return supplierTestMode && supplierReady &&
    setting("MILKDROP_SUPPLIER_QUICK_TEST").toLowerCase() !== "false";
}
export function instantCustomerTest() {
  if (standaloneTest) return true;
  const settingValue = setting("MILKDROP_CUSTOMER_QUICK_TEST").toLowerCase();
  if (demo) return settingValue === "true";
  return settingValue !== "false" && !!secret &&
    /^rzp_test_[A-Za-z0-9]+$/.test(key);
}
// One replaceable test selection sits alongside the existing payment history.
// Turning testing off immediately restores the underlying paid or free plan.
export function customerPlan(plans, today) {
  const history = plans.filter((p) => !p.customerTest);
  const choice = instantCustomerTest() &&
    plans.find((p) =>
      p.customerTest === true && p.paid === 0 &&
      (p.tier === "free" || fees.has(p.tier)) &&
      p.start <= today && p.end >= today
    );
  const result = plan(history, today);
  if (choice) {
    result.tier = choice.tier;
    result.expires = choice.tier === "free" ? "" : choice.end;
    result.simulatedTest = true;
  }
  return result;
}
export function supplierHistory(plans) {
  return plans.filter((p) =>
    p.tier === "society" && (
      (p.paid === 100 && (p.verifiedLive === true ||
        (supplierReady && supplierTestMode && p.verifiedTest === true))) ||
      (instantSupplierTest() && p.simulatedTest === true &&
        p.testAmount === 100 && p.paid === 0)
    )
  );
}
async function gateway(path, payload, supplier = false) {
  check(!standaloneTest, "Gateway disabled in the test app");
  if (supplier) {
    check(supplierReady, "Supplier payments are not available yet.");
  } else {
    check(
      /^rzp_test_[A-Za-z0-9]+$/.test(key) && secret,
      "Configure both Razorpay test keys",
    );
  }
  const r = await fetch("https://api.razorpay.com/v1/" + path, {
    redirect: "error",
    method: payload ? "POST" : "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Basic " +
        btoa(
          supplier ? supplierKey + ":" + supplierSecret : key + ":" + secret,
        ),
    },
    signal: AbortSignal.timeout(10000),
    body: payload ? JSON.stringify(payload) : undefined,
  }).catch(() => null);
  check(
    r?.ok,
    "Payment provider unavailable. Check payment status before paying again.",
  );
  const data = await r.json().catch(() => null);
  check(
    data && typeof data === "object",
    "Unexpected response from payment provider",
  );
  return data;
}
export async function order(amount, supplier = false) {
  check(amount > 0 && Number.isSafeInteger(amount * 100), "Nothing due");
  if (supplier) {
    check(
      amount === 100 && supplierReady,
      "Supplier payments are not available yet.",
    );
  }
  if (!supplier && demo) return { oid: id(), amount, key: null };
  const result = await gateway("orders", {
    amount: amount * 100,
    currency: "INR",
  }, supplier);
  check(
    /^order_[A-Za-z0-9]+$/.test(result.id) && result.amount === amount * 100 &&
      result.currency === "INR" && result.status === "created",
    "Invalid payment order",
  );
  return { oid: result.id, amount, key: supplier ? supplierKey : key };
}
export async function verify(x, o) {
  const supplier = o.kind === "society";
  if (supplier) {
    check(
      supplierReady && o.amount === 100 && o.provider === supplierKey,
      "A verified ₹100 payment is required.",
    );
  } else {
    check(
      o.provider === provider,
      "Checkout settings changed. Please contact support.",
    );
  }
  if (!supplier && demo) return x.oid;
  check(
    /^pay_[a-zA-Z0-9]+$/.test(x.pid) && typeof x.sig === "string" &&
      /^[a-f0-9]{64}$/.test(x.sig),
    "Invalid payment confirmation",
  );
  const enc = new TextEncoder();
  const signing = await crypto.subtle.importKey(
    "raw",
    enc.encode(supplier ? supplierSecret : secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const expected = await crypto.subtle.sign(
    "HMAC",
    signing,
    enc.encode(x.oid + "|" + x.pid),
  );
  check(
    same(
      x.sig,
      [...new Uint8Array(expected)].map((b) => b.toString(16).padStart(2, "0"))
        .join(""),
    ),
    "Invalid payment signature",
  );
  const payment = await gateway("payments/" + x.pid, undefined, supplier);
  check(
    payment.id === x.pid && payment.order_id === x.oid &&
      payment.amount === o.amount * 100 && payment.currency === "INR",
    "Payment details do not match this order.",
  );
  if (
    ["failed", "refunded"].includes(payment.status) || payment.refund_status ||
    payment.amount_refunded > 0
  ) {
    throw Object.assign(
      new InputError(
        "Payment failed or refunded. Check with your provider before paying again.",
      ),
      { rejected: true },
    );
  }
  check(
    payment.amount_refunded === 0 && payment.status === "captured" &&
      payment.captured === true,
    "Payment not captured. Check payment status before paying again.",
  );
  return x.pid;
}

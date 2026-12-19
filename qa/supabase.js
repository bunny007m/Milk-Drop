// This test creates fixtures in an isolated, local PostgreSQL database only.
import postgres from "npm:postgres@3.4.7";
import { createHmac } from "node:crypto";
import { hash } from "../supabase/functions/milkdrop/support.js";
import assert from "node:assert/strict";
const path = Deno.env.get("MILKDROP_TEST_SOCKET");
assert(path?.startsWith("/tmp/"));
assert(
  !Deno.env.get("RAZORPAY_KEY_ID") && !Deno.env.get("RAZORPAY_KEY_SECRET"),
);
// No network gateway is used. Install the sandbox fixture before loading payment configuration.
const fixtureSecret = crypto.randomUUID();
const paid = new Map();
Deno.env.set("MILKDROP_SUPPLIER_KEY_ID", "rzp_test_TESTFIXTURE");
Deno.env.set("MILKDROP_SUPPLIER_KEY_SECRET", fixtureSecret);
Deno.env.set("MILKDROP_SUPPLIER_TEST_MODE", "true");
Deno.env.set("MILKDROP_TEST_APP", "false");
Deno.env.set("MILKDROP_SUPPLIER_QUICK_TEST", "false");
Deno.env.set("MILKDROP_CUSTOMER_QUICK_TEST", "false");
globalThis.fetch = async (url, options) => {
  assert.equal(
    options.headers.Authorization,
    "Basic " + btoa("rzp_test_TESTFIXTURE:" + fixtureSecret),
  );
  if (url === "https://api.razorpay.com/v1/orders") {
    const data = JSON.parse(options.body);
    assert.equal(data.amount, 10000);
    assert.equal(data.currency, "INR");
    const id = "order_" + crypto.randomUUID().replaceAll("-", "");
    return Response.json({ ...data, id, status: "created" });
  }
  assert(url.startsWith("https://api.razorpay.com/v1/payments/"));
  return Response.json(paid.get(url.split("/").at(-1)));
};
const { makeHandler } = await import("../supabase/functions/milkdrop/api.js");
const sql = postgres({
  path,
  username: Deno.env.get("USER"),
  database: Deno.env.get("MILKDROP_TEST_DB") || "postgres",
  prepare: false,
});
let time = "2026-06-10T09:00:00.000Z";
const handle = makeHandler(sql, () => time);
const suffix = crypto.randomUUID().slice(0, 8), password = crypto.randomUUID();
function client() {
  let token = "";
  return async (op, data = {}, failure = false) => {
    const resp = await handle(
      new Request("http://localhost/", {
        method: "POST",
        headers: { "x-milkdrop-session": token },
        body: JSON.stringify({ op, ...data }),
      }),
    );
    const r = await resp.json();
    if (failure) {
      assert(r.error && resp.status < 500, op + " should have failed");
      return r;
    }
    assert(!r.error, op + ": " + r.error);
    if (r.session) token = r.session;
    return r;
  };
}
async function signup(accountType, i) {
  const c = client(),
    name = accountType + i + suffix,
    email = name + "@example.org",
    phone = "9" + Math.floor(Math.random() * 1e9).toString().padStart(9, "0");
  await c("signup", { name, password, email, phone, accountType });
  const login = await c("login", {
    id: i === 1 ? phone : i === 2 ? email : name,
    password,
  });
  assert(accountType === "driver" ? login.locked : login.unlinked);
  return c;
}
async function buy(c, kind, fields = {}) {
  const o = await c("order", { kind, ...fields });
  const confirm = { oid: o.oid };
  if (kind === "society") {
    assert.equal(o.amount, 100);
    assert.equal(o.key, "rzp_test_TESTFIXTURE");
    await c("confirm", confirm, true);
    confirm.pid = "pay_" + crypto.randomUUID().replaceAll("-", "");
    confirm.sig = createHmac("sha256", fixtureSecret).update(
      o.oid + "|" + confirm.pid,
    ).digest("hex");
    const payment = {
      id: confirm.pid,
      order_id: o.oid,
      amount: 10000,
      currency: "INR",
      amount_refunded: 0,
      status: "authorized",
      captured: false,
    };
    paid.set(confirm.pid, payment);
    await c("confirm", confirm, true);
    assert((await c("view")).locked);
    payment.status = "captured";
    payment.captured = true;
  } else assert(!o.key);
  const r = await c("confirm", confirm);
  await c("confirm", confirm);
  if (kind === "society") r.testOrder = confirm;
  return r;
}
try {
  const admin = client(), alias = "owner" + suffix;
  await sql`insert into milkdrop.accounts(username,display_name,password_hash,kind) values(${alias},'Admin',${await hash(
    password,
  )},'admin')`;
  const login = await admin("login", { id: alias, password });
  assert.equal(login.role, "admin");
  assert.equal(login.adminViews.mode, "supplier");
  const initial = await admin("switch_area", {
    target: 0,
    adminView: "customer",
  });
  assert.equal(initial.adminViews.mode, "customer");
  assert(!initial.staff);
  const own = await admin("create_group", { areaName: "Admin " + suffix });
  assert(own.adminViews.owned && own.adminViews.canInvite);
  const freeInvite = await admin("invite");
  const local = await signup("customer", 6);
  const house = await local("join", { code: freeInvite.code });
  await local("send", { peer: "driver", text: "My own delivery" });
  assert.equal(
    (await admin("chat", { role: "admin", peer: house.u })).messages[0].text,
    "My own delivery",
  );
  await admin("send", { role: "admin", peer: house.u, text: "OK" });
  assert.equal(
    (await local("chat", { peer: "driver" })).messages[1].sender,
    "driver",
  );
  const demo = await admin("view", { adminView: "customer", u: house.u });
  assert(!demo.staff && !demo.peers.length && demo.plan.tier === "free");
  await local("leave_group");
  const driver = await signup("driver", 1);
  await driver("invite", {}, true);
  for (
    const op of [
      "create_group",
      "inbox",
      "offer_milk",
      "news",
      "yield",
      "admin",
    ]
  ) await driver(op, {}, true);
  await driver("view", { adminView: "customer" }, true);
  await driver("order", { kind: "membership", tier: "family" }, true);
  const active = await buy(driver, "society");
  const first = active.areaId;
  assert.equal(active.society.history.length, 1);
  assert.equal(active.adminViews, undefined);
  const invite = await driver("invite");
  assert(invite.qr.startsWith("iVBOR"));
  const cust = await signup("customer", 2), other = await signup("customer", 3);
  await cust("invite", {}, true);
  await cust("admin", {}, true);
  assert.equal(
    (await buy(cust, "membership", { tier: "family" })).plan.tier,
    "family",
  );
  const a = await cust("join", { code: invite.code }),
    b = await other("join", { code: invite.code });
  assert.equal(Object.keys(a.people).length, 1);
  assert.equal((await driver("view")).profiles[a.u].email, undefined);
  await admin("switch_area", { target: first });
  assert.equal((await admin("admin")).customers.length, 2);
  await admin("chat", { peer: a.u }, true);
  const av = await admin("view", { adminView: "supplier" });
  assert.equal(av.adminViews.mode, "supplier");
  assert(av.staff);
  assert.equal(av.society.tier, "society");
  const cv = await admin("view", { adminView: "customer", u: a.u });
  assert.equal(cv.role, "admin");
  assert(!cv.staff);
  assert.equal(cv.plan.tier, "family");
  assert.deepEqual(Object.keys(cv.people), [a.u]);
  assert.equal(cv.peers.length, 0);
  await admin("order", { adminView: "customer", kind: "bill" }, true);
  await cust("view", { adminView: "supplier" }, true);
  const byCustomer = await admin("switch_area", {
    target: first,
    customerId: b.u,
    adminView: "customer",
  });
  assert.equal(byCustomer.u, b.u);
  assert.equal(byCustomer.plan.tier, "free");
  await driver("offer_milk", { offered: ["cow", "goat", "buffalo"] });
  await driver("post", {
    subject: "News",
    body: "Delivery",
    audience: "Customers",
    published: true,
  });
  assert.equal((await cust("view")).news.length, 1);
  await cust("send", { peer: "driver", text: "Hello" });
  assert.equal((await other("chat", { peer: "driver" })).messages.length, 0);
  assert.equal((await driver("inbox")).peers[0].unread, 1);
  assert.equal((await driver("chat", { peer: a.u })).messages[0].text, "Hello");
  await driver("send", { peer: a.u, text: "Hi" });
  assert.equal((await cust("chat", { peer: "driver" })).messages.length, 2);
  await driver("create_group", { areaName: "Another" });
  await driver("chat", { peer: a.u }, true);
  await driver("switch_area", { target: first });
  for (const milk of ["cow", "goat", "buffalo"]) {
    const booking = await buy(cust, "single", { q: 2, d: "2026-06-11", milk });
    assert.equal(booking.milk, milk);
  }
  await buy(other, "month", { q: 1, d: "2026-06-11", milk: "cow" });
  await cust("skip", { milk: "goat", d: "2026-06-11" });
  time = "2026-06-10T20:30:00.000Z";
  await cust("skip", { milk: "buffalo", d: "2026-06-11" });
  time = "2026-06-11T08:00:00.000Z";
  const day = await driver("yield", { milk: "cow", q: 2 });
  assert.equal(day.rows[b.u].a, 1);
  assert.equal(day.rows[a.u].a, 1);
  await driver("Delivered", { milk: "cow", u: a.u, q: 1 });
  assert.equal((await cust("view")).bill.due, 175);
  assert.equal((await buy(cust, "bill")).bill.due, 0);
  await other("leave_group");
  await other("join", { code: invite.code });
  await driver("remove_customer", { customer: b.u });
  await other("join", { code: invite.code }, true);
  await cust("leave_group");
  assert.equal((await cust("view")).bill.due, 0);
  assert.equal((await driver("view")).left, 1);
  time = "2026-07-10T08:00:00.000Z";
  assert((await driver("view")).locked);
  assert((await driver("confirm", active.testOrder)).locked);
  await driver("invite", {}, true);
  assert.equal((await admin("view")).adminViews.mode, "supplier");
  await driver("logout");
  assert((await driver("view")).login);
  Deno.env.set("MILKDROP_SUPPLIER_QUICK_TEST", "true");
  globalThis.fetch = () => {
    throw new Error("Unexpected network call");
  };
  const quick = await signup("driver", 9);
  assert((await quick("view")).instantSupplierTest);
  await quick("invite", {}, true);
  const click = () => quick("order", { kind: "society" });
  const results = await Promise.all([click(), click()]);
  for (const result of results) {
    assert(result.testActivated && !result.oid && !result.key);
    assert.equal(result.society.history.length, 1);
    assert.equal(result.society.history[0].paid, 0);
    assert(result.society.history[0].simulatedTest);
    assert(!result.society.history[0].verifiedLive);
  }
  assert((await quick("invite")).qr.startsWith("iVBOR"));
  await cust("order", { kind: "society", instantSupplierTest: true }, true);
  const pick = (tier) =>
    cust("order", { kind: "membership", tier, quickPlan: true });
  const request = { kind: "membership", tier: "daily", quickPlan: true };
  await cust("order", request, true);
  Deno.env.set("MILKDROP_CUSTOMER_QUICK_TEST", "true");
  await quick("order", request, true);
  await admin("order", request, true);
  await cust("order", { ...request, tier: "society" }, true);
  const before = await cust("view");
  const orders = async () =>
    (await sql`select count(*) as n from milkdrop.orders`)[0].n;
  const count = await orders();
  for (const tier of ["daily", "family", "plus", "free", "plus"]) {
    for (const result of await Promise.all([pick(tier), pick(tier)])) {
      assert(
        result.testActivated && result.instantCustomerTest && !result.oid &&
          !result.key,
      );
      assert.equal(result.plan.tier, tier);
      assert.equal(!!result.plan.week, tier !== "free");
      assert.equal(!!result.plan.months, ["family", "plus"].includes(tier));
      assert.deepEqual(result.plan.history, before.plan.history);
      assert.deepEqual(result.bill, before.bill);
    }
    assert.equal((await cust("view")).plan.tier, tier);
  }
  assert.equal(await orders(), count);
  const linked = await cust("join", { code: (await quick("invite")).code });
  const req = {
    kind: "single",
    q: 1,
    d: "2026-07-11",
    milk: "cow",
    testOnly: true,
    amount: 0,
  };
  await cust("order", { ...req, q: 0 }, true);
  await cust("order", { ...req, d: "2026-07-09" }, true);
  await quick("order", req, true);
  const reserved = await cust("order", req);
  assert.deepEqual(reserved.testPayment, {
    kind: "single",
    amount: 5,
    collected: 0,
  });
  assert.equal(reserved.upcoming.length, 1);
  await cust("order", req, true);
  time = "2026-07-11T08:00:00.000Z";
  await quick("yield", { milk: "cow", q: 5 });
  await quick("Delivered", { milk: "cow", u: linked.u, q: 1 });
  assert.equal((await cust("view")).bill.due, 60);
  const bill = await cust("order", { kind: "bill", amount: 1, testOnly: true });
  assert.deepEqual(bill.testPayment, {
    kind: "bill",
    amount: 60,
    collected: 0,
  });
  assert.equal(bill.bill.due, 0);
  await cust("order", { kind: "bill", testOnly: true }, true);
  const monthly = await cust("order", {
    ...req,
    kind: "month",
    d: "2026-07-12",
  });
  assert.deepEqual(monthly.testPayment, {
    kind: "month",
    amount: 2015,
    collected: 0,
  });
  assert.equal(monthly.upcoming.length, 31);
  assert.equal(monthly.bill.due, 0);
  assert(monthly.bill.paid.every((p) => p[2].startsWith("Test · ")));
  assert.equal(Number(await orders()), Number(count) + 3);
  await cust("leave_group");
  time = "2026-07-10T08:00:00.000Z";
  console.log(
    "PASS: one-tap test booking, delivery, bill and monthly advance with no gateway",
  );
  Deno.env.set("MILKDROP_CUSTOMER_QUICK_TEST", "false");
  assert.deepEqual((await cust("view")).plan, before.plan);
  Deno.env.set("MILKDROP_CUSTOMER_QUICK_TEST", "true");
  time = "2026-08-10T08:00:00.000Z";
  assert.equal((await cust("view")).plan.tier, "free");
  console.log(
    "PASS: instant customer plans, all four switches, no orders, identical bills, role checks and expiry",
  );
  Deno.env.set("MILKDROP_SUPPLIER_QUICK_TEST", "false");
  assert((await quick("view")).locked);
  await quick("invite", {}, true);
  console.log(
    "PASS: one-tap supplier test, no gateway or charge, safe retries and mode switch",
  );
  console.log(
    "PASS: accounts, role isolation, groups, QR, private chat, news, plans, booking and allocation, cancellations, billing, leave and removal",
  );
} finally {
  await sql.end();
}

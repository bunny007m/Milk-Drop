import {
  allocation,
  check,
  fee,
  fees,
  id,
  ledger,
  monthDays,
  plan,
  price,
  shift,
  types,
  until,
} from "./support.js";
import {
  order,
  provider,
  supplierHistory,
  supplierTestMode,
  verify,
} from "./payments.js";
export async function createOrder(sql, ctx) {
  const { x, g, user, d, m, first, milk, q, u, team, subscription } = ctx;
  const kind = x.kind;
  let amount, dates = [], tier = null;
  if (team) {
    check(
      kind === "society" && subscription.tier === "free",
      "A plan is already active",
    );
    amount = 100;
  } else if (kind === "membership") {
    check(
      fees.has(x.tier) && subscription.tier === "free",
      "A plan is already active",
    );
    tier = x.tier;
    amount = fees.get(tier);
  } else if (kind === "bill") {
    check(g);
    amount = (await ledger(sql, g.id, u, m)).due;
  } else {
    check(g && g.offered.includes(milk), "Milk type unavailable");
    check(
      ["month", "single"].includes(kind) && d >= first && q > 0 && q <= 50,
      "Check start date and quantity",
    );
    dates = Array.from(
      { length: kind === "month" ? monthDays(d) : 1 },
      (_, i) => shift(d, i),
    );
    check(
      !await overlap(sql, g.id, u, milk, dates),
      "Dates overlap an existing booking",
    );
    amount = kind === "month" ? price(q) * dates.length : fee;
  }
  const simulated = ctx.quickMilk === true;
  if (simulated) {
    check(
      !team && user.kind === "customer" &&
        ["single", "month", "bill"].includes(kind),
    );
    check(amount > 0 && Number.isSafeInteger(amount * 100), "Nothing due");
  }
  const result = simulated
    ? { oid: "test_" + id(), amount }
    : await order(amount, team);
  const details = {
    kind,
    amount,
    milk,
    q,
    dates,
    tier,
    m,
    provider: simulated ? "milkdrop_test" : team ? result.key : provider,
    ...(simulated ? { simulatedTest: true, collected: 0 } : {}),
  };
  await sql`insert into milkdrop.orders(id,account_id,group_id,details) values(${result.oid},${user.id},${
    g?.id ?? null
  },${sql.json(details)})`;
  return result;
}
async function overlap(sql, group, u, milk, dates) {
  const found =
    await sql`select 1 from milkdrop.deliveries where group_id=${group} and customer=${u} and milk=${milk}
    and day between ${dates[0]} and ${dates.at(-1)} limit 1`;
  return found.length > 0;
}
export async function confirm(sql, ctx) {
  const { x, g, user, t, first, team, owner } = ctx;
  check(typeof x.oid === "string" && x.oid.length <= 100);
  const [r] =
    await sql`select * from milkdrop.orders where id=${x.oid} and account_id=${user.id} for update`;
  check(r, "Order unavailable");
  const o = r.details;
  check((o.kind === "society") === team);
  check(
    o.kind === "membership" || r.group_id === g?.id,
    "Select the original delivery group",
  );
  if (r.receipt) return { conflict: r.conflict, milk: o.milk };
  // Only a new, server-created test order can use the same-transaction shortcut.
  const simulated = ctx.quickMilk === true && o.provider === "milkdrop_test" &&
    o.simulatedTest === true && !team &&
    ["single", "month", "bill"].includes(o.kind);
  const pid = simulated ? x.oid : await verify(x, o);
  const prefix = simulated ? "Test · " : "";
  let conflict = false;
  if (["membership", "society"].includes(o.kind)) {
    const holder = team ? owner : user;
    const history = holder.plans;
    const valid = team
      ? supplierHistory(history)
      : history.filter((p) => !p.customerTest);
    const start = valid.length && valid.at(-1).end >= t
      ? shift(valid.at(-1).end, 1)
      : t;
    history.push({
      tier: team ? "society" : o.tier,
      start,
      end: until(start),
      paid: o.amount,
      ...(team
        ? supplierTestMode ? { verifiedTest: true } : { verifiedLive: true }
        : {}),
      date: t,
    });
    await sql`update milkdrop.accounts set plans=${
      sql.json(history)
    } where id=${holder.id}`;
  } else if (o.kind === "bill") {
    await sql`insert into milkdrop.payments(group_id,customer,day,amount,reason,order_id)
      values(${g.id},${user.id},${o.m + "-01"},${o.amount},${
      prefix + "Settlement"
    },${x.oid})`;
  } else {
    conflict = !g.offered.includes(o.milk) || o.dates[0] < first ||
      await overlap(sql, g.id, user.id, o.milk, o.dates);
    const sub = o.kind === "month";
    if (!conflict) {
      const deliveries = o.dates.map((day) => ({
        day,
        group_id: g.id,
        customer: user.id,
        milk: o.milk,
        q: o.q,
        sub,
      }));
      await sql`insert into milkdrop.deliveries ${sql(deliveries)}`;
    }
    const payments = o.dates.map((day) => ({
      day,
      group_id: g.id,
      customer: user.id,
      milk: o.milk,
      amount: sub ? price(o.q) : fee,
      reason: prefix + (sub ? "Monthly advance" : "Booking fee"),
      order_id: x.oid,
    }));
    await sql`insert into milkdrop.payments ${sql(payments)}`;
  }
  await sql`update milkdrop.orders set receipt=${pid},conflict=${conflict} where id=${x.oid}`;
  return { conflict, milk: o.milk };
}
export async function daily(
  sql,
  { x, g, user, t, d, first, q, people, u, staff },
) {
  const id = g?.id ?? null;
  const stocks =
    await sql`select milk,litres from milkdrop.stock where group_id=${id} and day=${d}`;
  const orders =
    await sql`select id,day::text as day,customer,milk,q,a,sub,fixed,status from milkdrop.deliveries
    where group_id=${id} and (day=${d} or (day>=${t} and status='Pending')) order by id`;
  const offered = g?.offered || ["cow"];
  const visible = (r) => Object.hasOwn(people, r.customer);
  const available = types.filter((k) =>
    offered.includes(k) || orders.some((r) => r.milk === k && visible(r))
  );
  const reset = ["login", "create_group", "switch_area", "offer_milk", "join"]
    .includes(x.op);
  const mutation = ["yield", "adjust", "skip", "Delivered", "No-show"].includes(
    x.op,
  );
  if (mutation || x.op === "order" && ["month", "single"].includes(x.kind)) {
    check(
      g && (!x.milk || available.includes(x.milk)),
      "Milk type unavailable",
    );
  }
  const milk = !reset && available.includes(x.milk) ? x.milk : offered[0];
  let stock = stocks.find((r) => r.milk === milk)?.litres ?? null;
  const list = orders.filter((r) => r.milk === milk && r.day === d);
  allocation(list, stock);
  if (x.op === "yield") {
    check(staff && d <= t, "Access denied");
    stock = q;
    await sql`insert into milkdrop.stock(group_id,day,milk,litres) values(${id},${d},${milk},${stock})
      on conflict(group_id,day,milk) do update set litres=excluded.litres`;
  } else if (mutation) {
    const r = list.find((v) => v.customer === u && visible(v));
    check(r?.status === "Pending", "Already processed");
    r.fixed = null;
    if (x.op === "skip") {
      check(d >= t);
      r.status = d >= first ? "Skipped" : "Late cancellation";
      r.a = 0;
    } else {
      check(staff && stock !== null && d <= t, "Access denied");
      if (x.op === "adjust") {
        if (!x.auto) {
          check(q <= r.q);
          r.fixed = q;
        }
      } else if (x.op === "Delivered") {
        check(q <= r.a, "Exceeds allocation");
        r.status = x.op;
        r.a = q;
      } else {
        check(r.a > 0);
        r.status = x.op;
        r.a = 0;
      }
    }
    await sql`update milkdrop.deliveries set status=${r.status},a=${r.a},fixed=${r.fixed} where id=${r.id}`;
  }
  const left = allocation(list, stock);
  const rows = Object.fromEntries(
    list.filter(visible).map(
      (r) => [r.customer, {
        a: r.a,
        q: r.q,
        sub: r.sub,
        status: r.status,
        ...(r.fixed === null ? {} : { fixed: r.fixed }),
      }],
    ),
  );
  const pendingMilk = {};
  for (const r of orders) {
    if (visible(r) && r.day === d && r.status === "Pending") {
      pendingMilk[r.milk] = (pendingMilk[r.milk] || 0) + r.q;
    }
  }
  return {
    milk,
    offered,
    available,
    stock,
    left: staff ? left : null,
    rows,
    pendingMilk,
    upcoming: orders.filter((r) =>
      r.customer === u && r.day >= t && r.milk === milk &&
      r.status === "Pending"
    ).map((r) => [r.day, r.q, r.sub]).sort(),
  };
}

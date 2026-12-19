import {
  check,
  clean,
  cut,
  date,
  fee,
  fees,
  ledger,
  plan,
  profile,
  rate,
  reports,
  shift,
  types,
} from "./support.js";
import { chat, detach, invitation, newCode, news } from "./groups.js";
import { confirm, createOrder, daily } from "./booking.js";
import {
  customerPlan,
  demo,
  instantCustomerTest,
  instantSupplierTest,
  supplierHistory,
  supplierReady,
  supplierTestMode,
} from "./payments.js";

export async function dispatch(sql, user, groupId, session, x, now) {
  const { op } = x;
  const t = now.slice(0, 10),
    first = shift(t, Number(now.slice(11, 13)) < cut ? 1 : 2);
  const d = date(x.d || t), m = x.m || d.slice(0, 7);
  date(m + "-01");
  const admin = user.kind === "admin",
    driver = user.kind === "driver",
    team = driver || user.kind === "farm";
  check(
    x.adminView == null ||
      (admin && ["customer", "supplier"].includes(x.adminView)),
    "Access denied",
  );
  const customerView = admin && x.adminView === "customer";
  const staff = team || (admin && !customerView),
    role = admin ? "admin" : staff ? user.kind : user.id;
  if (customerView) {
    check(
      ["view", "switch_area", "admin", "profile", "skip"].includes(op),
      "Use the supplier view to manage this group.",
    );
  }
  if (admin && op === "login" && !groupId) {
    const [firstGroup] =
      await sql`select id from milkdrop.groups order by id limit 1`;
    if (firstGroup) {
      groupId = firstGroup.id;
      await sql`update milkdrop.sessions set active_group=${groupId} where digest=${session}`;
    }
  }
  const ownerId = driver ? user.id : user.supplier;
  const owner = driver
    ? user
    : team
    ? (await sql`select * from milkdrop.accounts where id=${ownerId} for update`)[
      0
    ]
    : null;
  if (team) check(owner, "Access denied");
  const subscription = team
    ? plan(supplierHistory(owner.plans), t)
    : customerPlan(user.plans, t);
  const locked = () => ({
    solo: driver,
    areaId: groupId,
    locked: true,
    staff: true,
    role,
    plan: subscription,
    today: t,
    demo: false,
    supplierReady,
    supplierTestMode,
    instantSupplierTest: instantSupplierTest(),
  });
  if (team && subscription.tier !== "society") {
    if (["login", "view"].includes(op)) return locked();
    check(
      (op === "order" && x.kind === "society") || op === "confirm",
      "Society plan required",
    );
    check(supplierReady, "Supplier payments are not available yet.");
  }
  if (x.areaId !== undefined && x.areaId !== (groupId || 0)) {
    if (!staff && !admin && op === "view") delete x.u;
    else check(false, "Reload the app");
  }
  if (op === "join") {
    check(!staff && !groupId, "Access denied");
    const code = clean(x.code, 10).toUpperCase();
    const [target] =
      await sql`select g.id,a.plans,a.kind from milkdrop.groups g join milkdrop.accounts a on g.owner_id=a.id where g.code=${code} for update of g`;
    check(target, "Invalid area code");
    check(
      target.kind === "admin" ||
        plan(supplierHistory(target.plans), t).tier === "society",
      "This supplier’s subscription is inactive.",
    );
    check(
      !(await sql`select 1 from milkdrop.removed where group_id=${target.id} and customer=${user.id}`)
        .length,
      "You cannot rejoin this group. Contact the supplier.",
    );
    groupId = target.id;
    await sql`update milkdrop.accounts set group_id=${groupId},last_group=null where id=${user.id}`;
    user.group_id = groupId;
  }
  if (op === "create_group") {
    check(driver || admin, "Access denied");
    // A new group belongs to its creator. Admin groups are never assigned to an unpaid supplier.
    const supplier = user.id;
    const name = clean(x.areaName, 70);
    const [target] =
      await sql`insert into milkdrop.groups(name,owner_id,code) values(${name},${supplier},${newCode()}) returning id`;
    groupId = target.id;
  }
  if (op === "switch_area") {
    check(
      (staff || admin) && Number.isInteger(x.target) &&
        (x.target > 0 || admin && x.target === 0),
      "Access denied",
    );
    groupId = x.target || null;
  }
  if (op === "create_area") check(false, "Access denied");
  const [g] = groupId
    ? await sql`select g.*,a.kind as owner_kind,a.display_name as owner_name,a.plans as supplier_plans from milkdrop.groups g
    join milkdrop.accounts a on a.id=g.owner_id where g.id=${groupId} for update of g`
    : [];
  if (groupId) {
    check(
      g &&
        (admin || (team ? g.owner_id === ownerId : user.group_id === groupId)),
      "Access denied",
    );
  }
  if (team) check(g, "Access denied");
  if (!staff && !admin && !groupId) {
    check(
      ["view", "login", "profile", "confirm"].includes(op) ||
        op === "order" && x.kind === "membership",
      "Join a group first",
    );
  }
  if (["switch_area", "create_group", "join"].includes(op)) {
    await sql`update milkdrop.sessions set active_group=${groupId} where digest=${session}`;
    if (customerView && x.customerId) x.u = x.customerId;
    else delete x.u;
  }
  if (op === "invite" || op === "rotate_code") {
    check(driver || (admin && g), "Access denied");
    check(
      g.owner_kind === "admin" ||
        plan(supplierHistory(g.supplier_plans), t).tier === "society",
      "This supplier’s subscription is inactive.",
    );
    return invitation(sql, g, op === "rotate_code");
  }
  if (op === "rename_area") {
    check(driver || (admin && g), "Access denied");
    g.name = clean(x.areaName, 70);
    await sql`update milkdrop.groups set name=${g.name} where id=${groupId}`;
  }
  if (op === "offer_milk") {
    check(
      (team || admin && g) && Array.isArray(x.offered) && x.offered.length &&
        x.offered.every((k) => types.includes(k)),
      "Select at least one milk type",
    );
    g.offered = types.filter((k) => x.offered.includes(k));
    await sql`update milkdrop.groups set offered=${g.offered} where id=${groupId}`;
  }
  const allEntries = staff || admin
    ? await sql`select id,display_name,email,phone,profile,plans,last_group,created::text as created
    from milkdrop.accounts where kind='customer' and group_id is not distinct from ${groupId}::int order by created,id`
    : [user];
  if (op === "admin") {
    check(admin, "Access denied");
    return {
      customers: allEntries.map((e) => ({
        id: e.id,
        name: e.display_name,
        email: e.email,
        phone: e.phone,
        created: e.created,
        tier: customerPlan(e.plans, t).tier,
      })),
    };
  }
  const selected = customerView
    ? allEntries.find((e) => e.id === x.u) ?? allEntries[0]
    : null;
  if (customerView && x.u && x.u !== selected?.id) {
    check(op === "view", "Reload the app");
  }
  const entries = customerView ? selected ? [selected] : [] : allEntries;
  const people = Object.fromEntries(entries.map((e) => [e.id, e.display_name]));
  const u = customerView
    ? selected?.id ?? null
    : staff
    ? (op === "view" && !Object.hasOwn(people, x.u)
      ? entries[0]?.id ?? null
      : x.u ?? entries[0]?.id ?? null)
    : user.id;
  if (op === "leave_group" || op === "remove_customer") {
    const remove = op === "remove_customer",
      target = remove ? x.customer : user.id;
    check(
      g && (remove ? (driver || admin) : !staff && !admin) &&
        Object.hasOwn(people, target),
      "Access denied",
    );
    await detach(sql, groupId, target, remove, t, first);
    return remove ? { removed: true, customer: target } : { left: true };
  }
  if (["chat", "inbox", "send"].includes(op)) {
    return chat(sql, g, user, people, x);
  }
  if (["news", "post", "remove_post"].includes(op)) {
    return { items: await news(sql, groupId, user, x, t, now) };
  }
  if (u !== null) check(Object.hasOwn(people, u), "Reload the app");
  if (op === "profile") {
    const person = entries.find((e) => e.id === u);
    check(person, "Access denied");
    const p = profile({ ...x, email: team ? person.email : x.email });
    const display = x.name === undefined
      ? person.display_name
      : clean(x.name, 70);
    await sql`update milkdrop.accounts set display_name=${display},profile=${
      sql.json(p.details)
    },phone=${p.phone},email=${p.email}
      where id=${u} and kind='customer'`;
    Object.assign(person, {
      phone: p.phone,
      email: p.email,
      profile: p.details,
      display_name: display,
    });
    people[u] = display;
  }
  const profiles = Object.fromEntries(
    entries.map(
      (e) => [e.id, {
        ...e.profile,
        phone: e.phone,
        ...(team ? {} : { email: e.email }),
      }],
    ),
  );
  const q = Number(x.q ?? 0);
  check(
    q >= 0 && q <= 10000 && Number.isInteger(q * 2),
    "Use half-litre increments",
  );
  const ctx = {
    x,
    g,
    user,
    t,
    d,
    m,
    first,
    q,
    people,
    u,
    staff,
    team,
    owner,
    subscription,
  };
  if (op === "confirm") {
    check(!admin, "Access denied");
    const receipt = await confirm(sql, ctx);
    if (team && plan(supplierHistory(owner.plans), t).tier !== "society") {
      return locked();
    }
    if (receipt.conflict) {
      return {
        credited: true,
        error:
          "Slot unavailable. Payment recorded as credit. Contact farmer for refund.",
      };
    }
    x.milk = receipt.milk;
  }
  if (!g && staff) {
    check(
      ["view", "login", "profile", "switch_area"].includes(op),
      "Choose a group",
    );
  }
  let day = await daily(sql, ctx);
  const quickCustomer = user.kind === "customer" && instantCustomerTest();
  const quickMilk = quickCustomer && op === "order" &&
    ["single", "month", "bill"].includes(x.kind);
  let testPayment;
  const customerTap = quickCustomer && op === "order" &&
    x.kind === "membership";
  if (x.quickPlan) check(customerTap, "Reload the app");
  const instant = team && op === "order" && x.kind === "society" &&
    instantSupplierTest();
  if (x.testOnly) check(instant || customerTap || quickMilk, "Reload the app");
  if (customerTap) {
    check(x.tier === "free" || fees.has(x.tier), "Invalid plan");
    if (subscription.tier !== x.tier) {
      user.plans = user.plans.filter((p) => !p.customerTest);
      user.plans.push({
        customerTest: true,
        tier: x.tier,
        start: t,
        end: subscription.until,
        paid: 0,
        testAmount: fees.get(x.tier) ?? 0,
      });
      await sql`update milkdrop.accounts set plans=${
        sql.json(user.plans)
      } where id=${user.id}`;
    }
  } else if (instant) {
    // The supplier account is locked for this transaction. A retry returns
    // the active plan without extending it or creating a payment receipt.
    if (subscription.tier === "free") {
      owner.plans.push({
        tier: "society",
        start: t,
        end: subscription.until,
        date: t,
        simulatedTest: true,
        testAmount: 100,
        paid: 0,
      });
      await sql`update milkdrop.accounts set plans=${
        sql.json(owner.plans)
      } where id=${owner.id}`;
    }
  } else if (quickMilk) {
    const purchase = { ...ctx, milk: day.milk, quickMilk: true };
    const { oid, amount } = await createOrder(sql, purchase);
    const result = await confirm(sql, { ...purchase, x: { oid } });
    check(!result.conflict, "Dates overlap an existing booking");
    testPayment = { kind: x.kind, amount, collected: 0 };
    day = await daily(sql, ctx);
  } else if (op === "order") {
    check(!admin, "Access denied");
    return createOrder(sql, { ...ctx, milk: day.milk });
  }
  const groupList = staff || admin
    ? await sql`select g.id,g.name,a.display_name as name_of_owner from milkdrop.groups g
    join milkdrop.accounts a on a.id=g.owner_id where ${admin} or g.owner_id=${ownerId} order by g.id`
    : [];
  const areas = groupList.map((a) => ({
    id: a.id,
    name: a.name,
    logins: admin ? [a.name_of_owner] : [],
  }));
  if (admin) areas.unshift({ id: 0, name: "Not connected", logins: [] });
  const adminViews = admin
    ? {
      mode: customerView ? "customer" : "supplier",
      owned: !!g && g.owner_id === user.id,
      canInvite: !!g &&
        (g.owner_kind === "admin" ||
          plan(supplierHistory(g.supplier_plans), t).tier === "society"),
      supplierReady,
      supplierTestMode,
      customers:
        await sql`select id,display_name as name,phone,email,coalesce(group_id,0) as area from milkdrop.accounts where kind='customer' order by display_name,id`,
      suppliers:
        (await sql`select id,display_name,phone,email,group_id,plans from milkdrop.accounts where kind='driver' order by display_name,id`)
          .map((s) => ({
            id: s.id,
            name: s.display_name,
            phone: s.phone,
            email: s.email,
            area: s.group_id,
            expires: plan(supplierHistory(s.plans), t).expires,
          })),
    }
    : undefined;
  const visibleGroup = groupId ||
    (customerView
      ? selected?.last_group ?? null
      : !staff
      ? user.last_group
      : null);
  const bill = await ledger(sql, visibleGroup, u, m);
  const history =
    await sql`select day::text as day,milk,status,a from milkdrop.deliveries
    where group_id=${visibleGroup} and (${staff} or customer=${u}) and
    (day between ${shift(t, -6)} and ${t} or (day>=${
      m + "-01"
    }::date-interval '1 month' and day<${m + "-01"}::date+interval '1 month'))
    order by day,id`;
  const report = reports(history, t, m);
  const customer = staff
    ? null
    : customerPlan(customerView ? selected?.plans || [] : user.plans, t);
  if (customer && customer.tier !== "free") {
    customer.week = report.week;
    if (["family", "plus"].includes(customer.tier)) {
      const previous = shift(m + "-01", -1).slice(0, 7);
      const earlier = await ledger(sql, visibleGroup, u, previous);
      customer.months = [[previous, earlier], [m, bill]].map((
        [month, b],
      ) => [
        month,
        b.lines.reduce((n, r) => n + r[2], 0),
        b.lines.reduce((n, r) => n + r[3], 0),
      ]);
    }
  }
  return {
    ...day,
    adminViews,
    supplierTestMode,
    instantSupplierTest: instantSupplierTest(),
    instantCustomerTest: quickCustomer,
    testPayment,
    testActivated: instant || customerTap,
    groupOwner: g?.owner_name || "Milk Drop",
    areaId: groupId || 0,
    areaName: g?.name || "Not connected",
    areas,
    unlinked: !staff && !g,
    solo: driver,
    peers: customerView ? [] : (await chat(sql, g, user, people, x)).peers,
    society: staff
      ? plan(
        supplierHistory(admin ? g?.supplier_plans || [] : owner?.plans || []),
        t,
      )
      : null,
    report: staff ? report : null,
    plan: customer,
    news: await news(
      sql,
      groupId,
      customerView ? { kind: "customer" } : user,
      x,
      t,
      now,
    ),
    staff,
    profiles,
    role,
    u,
    people,
    switch: false,
    demo,
    today: t,
    first,
    d,
    m,
    bill,
    rate,
    fee,
    cut,
  };
}

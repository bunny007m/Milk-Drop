export class InputError extends Error {}
export function check(ok, message = "Invalid request") {
  if (!ok) throw new InputError(message);
}
export const id = () => crypto.randomUUID();
const bytes = (s) => new TextEncoder().encode(s);
const hex = (v) =>
  [...new Uint8Array(v)].map((b) => b.toString(16).padStart(2, "0")).join("");
export async function digest(s) {
  return hex(await crypto.subtle.digest("SHA-256", bytes(s)));
}
export async function hash(password, salt = id()) {
  const key = await crypto.subtle.importKey(
    "raw",
    bytes(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  return salt + "." +
    hex(
      await crypto.subtle.deriveBits(
        {
          name: "PBKDF2",
          salt: bytes(salt),
          iterations: 600000,
          hash: "SHA-256",
        },
        key,
        256,
      ),
    );
}
export function same(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
export const clean = (x, max) => {
  check(
    typeof x === "string" && x.trim() && x.length <= max && !x.includes("\0"),
  );
  return x.trim();
};
export function phone(value) {
  const p = String(value || "").replace(/[ ()-]/g, "");
  return /^\d{10}$/.test(p) ? "+91" + p : /^91\d{10}$/.test(p) ? "+" + p : p;
}
export function profile(x) {
  const number = phone(x.phone);
  const email = clean(x.email, 254).toLowerCase();
  check(/^\+[1-9]\d{7,14}$/.test(number), "Enter a valid phone number");
  check(/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email), "Enter a valid email");
  const address = String(x.address || "").trim(),
    link = String(x.link || "").trim(),
    pin = x.pin ?? null;
  check(address.length <= 300 && link.length <= 2048);
  check(
    !link ||
      /^https:\/\/(?:(?:www\.|maps\.)?google\.(?:com|co\.in)\/maps(?:\/|\?)\S*|maps\.app\.goo\.gl\/[\w-]+\/?(?:\?\S*)?|goo\.gl\/maps\/\S+)$/
        .test(link),
    "Paste a Google Maps link",
  );
  check(
    pin === null ||
      (!link && Array.isArray(pin) && pin.length === 2 &&
        pin.every(Number.isFinite) && Math.abs(pin[0]) <= 90 &&
        Math.abs(pin[1]) <= 180),
  );
  return { phone: number, email, details: { address, link, pin } };
}
export const todayIST = () => new Date(Date.now() + 19800000).toISOString();
export const shift = (d, n) =>
  new Date(Date.parse(d) + n * 86400000).toISOString().slice(0, 10);
export function date(s) {
  check(
    typeof s === "string" && /^20\d\d-\d\d-\d\d$/.test(s) &&
      Number.isFinite(Date.parse(s)) && shift(s, 0) === s,
  );
  return s;
}
export const monthDays = (d) =>
  new Date(Date.UTC(+d.slice(0, 4), +d.slice(5, 7), 0)).getUTCDate();
export function until(d) {
  const next = shift(d.slice(0, 7) + "-01", monthDays(d));
  return shift(next, Math.min(+d.slice(8) - 2, monthDays(next) - 1));
}
export function plan(history, t) {
  const live = history.find((p) => p.start <= t && p.end >= t);
  return {
    tier: live?.tier || "free",
    expires: live?.end || "",
    history,
    until: until(t),
  };
}
export const types = ["cow", "goat", "buffalo"];
export const rate = 60, fee = 5, cut = 20, price = (q) => q * rate + fee;
export const fees = new Map([["daily", 49], ["family", 99], ["plus", 149]]);
export function allocation(rows, stock) {
  let left = stock ?? 0;
  const pending = [];
  for (const row of rows) {
    if (row.status === "Pending" && row.fixed == null) pending.push(row);
    else {
      row.a = row.fixed ?? row.a;
      left -= row.a;
    }
  }
  check(
    left >= 0,
    "Reduce manual allocations first. Completed deliveries are locked.",
  );
  pending.sort((a, b) => Number(b.sub) - Number(a.sub));
  for (const r of pending) {
    r.a = Math.min(left, r.q);
    left -= r.a;
  }
  return left;
}
function charge(r) {
  if (r.status === "Skipped") return 0;
  if (r.status === "Delivered") return r.a ? price(r.a) : 0;
  if (r.status === "Pending" && !r.sub) return fee;
  return price(r.q);
}
export async function ledger(sql, group, u, m) {
  const rs =
    await sql`select day::text as day,milk,status,q,a,sub from milkdrop.deliveries
   where group_id=${group} and customer=${u} and day>=${
      m + "-01"
    }::date and day<${m + "-01"}::date+interval '1 month'
   order by day,id`;
  const ps =
    await sql`select day::text as day,amount::float as amount,reason,milk from milkdrop.payments
   where group_id=${group} and customer=${u} and day>=${
      m + "-01"
    }::date and day<${m + "-01"}::date+interval '1 month'
   order by id`;
  const lines = rs.map(
    (r) => [r.day, r.status, r.status === "Delivered" ? r.a : 0, charge(r)],
  );
  const paid = ps.map((p) => [p.day, p.amount, p.reason]);
  return {
    lines,
    paid,
    milks: rs.map((r) => r.milk),
    paidMilks: ps.map((p) => p.milk),
    due: lines.reduce((n, l) => n + l[3], 0) -
      paid.reduce((n, l) => n + l[1], 0),
  };
}
export function reports(deliveries, t, m) {
  const previous = shift(m + "-01", -1).slice(0, 7);
  const week = Array.from({ length: 7 }, (_, i) => [shift(t, i - 6), 0]);
  const months = [[previous, 0, 0], [m, 0, 0]],
    days = new Map(),
    breakdown = [];
  for (const row of deliveries) {
    if (row.status !== "Delivered") continue;
    days.set(row.day, (days.get(row.day) || 0) + row.a);
    if (row.day.startsWith(m)) breakdown.push([row.day, row.milk, row.a]);
  }
  for (const r of week) r[1] = days.get(r[0]) || 0;
  for (const r of months) {
    for (const [d, v] of days) {
      if (d.startsWith(r[0])) {
        r[1] += v;
        if (v) r[2]++;
      }
    }
  }
  return {
    tier: "plus",
    week,
    months,
    breakdown,
    export: [...days].filter(([d]) => d.startsWith(m)),
  };
}

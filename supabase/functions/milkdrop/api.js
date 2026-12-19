import {
  check,
  clean,
  digest,
  hash,
  id,
  InputError,
  phone,
  profile,
  same,
  todayIST,
} from "./support.js";
import { dispatch } from "./milk.js";

export function makeHandler(db, clock = todayIST) {
  async function throttle(input, limit) {
    const key = await digest(input);
    const [counter] =
      await db`insert into milkdrop.limits(bucket,count,until_time)
    values(${key},1,now()+interval '10 minutes')
    on conflict(bucket) do update set
      count=case when milkdrop.limits.until_time<=now() then 1 else milkdrop.limits.count+1 end,
      until_time=case when milkdrop.limits.until_time<=now() then now()+interval '10 minutes' else milkdrop.limits.until_time end
    returning count`;
    check(
      counter.count <= limit,
      "Please wait a few minutes before trying again.",
    );
  }
  async function signup(sql, x) {
    const kind = x.accountType;
    check(["customer", "driver"].includes(kind), "Choose an account type");
    const name = clean(x.name, 70),
      username = name.toLowerCase(),
      p = profile({ phone: x.phone, email: x.email });
    check(
      /\p{L}/u.test(name) && !name.includes("@") &&
        !["admin", "driver", "farm"].includes(username),
      "Choose another username",
    );
    check(
      typeof x.password === "string" && x.password.length >= 8 &&
        x.password.length <= 128,
      "Use 8 to 128 characters",
    );
    const verifier = await hash(x.password);
    const [user] =
      await sql`insert into milkdrop.accounts(username,display_name,email,phone,kind,password_hash)
    values(${username},${name},${p.email},${p.phone},${kind},${verifier}) returning id`;
    if (kind === "driver") {
      const [group] =
        await sql`insert into milkdrop.groups(name,owner_id) values(${name},${user.id}) returning id`;
      await sql`update milkdrop.accounts set group_id=${group.id} where id=${user.id}`;
    }
    return { login: true, registered: true };
  }
  async function login(sql, x, now) {
    const who = clean(x.id, 254).toLowerCase();
    check(
      typeof x.password === "string" && x.password.length <= 128,
      "Incorrect login",
    );
    const [user] =
      await sql`select * from milkdrop.accounts where username=${who} or email=${who} or phone=${
        phone(who)
      } limit 1`;
    const test = await hash(x.password, user?.password_hash.split(".")[0]);
    check(user && same(test, user.password_hash), "Incorrect login");
    const token = id() + id(), session = await digest(token);
    await sql`delete from milkdrop.sessions where expires<now()`;
    await sql`delete from milkdrop.limits where until_time<now()`;
    await sql`insert into milkdrop.sessions(digest,account_id,active_group) values(${session},${user.id},${user.group_id})`;
    const view = await dispatch(sql, user, user.group_id, session, {
      op: "login",
    }, now);
    return { ...view, session: token };
  }
  async function handle(req) {
    if (req.method === "GET") {
      return Response.json({ app: "Milk Drop", version: 1 });
    }
    if (req.method !== "POST") return new Response(null, { status: 405 });
    const respond = (value, status = 200) =>
      Response.json(value, {
        status,
        headers: { "Cache-Control": "no-store" },
      });
    try {
      check(Number(req.headers.get("content-length")) <= 32768);
      const raw = await req.text();
      check(raw.length <= 32768);
      const x = JSON.parse(raw), now = clock();
      check(x && typeof x.op === "string" && x.op.length <= 40);
      const token = req.headers.get("x-milkdrop-session") || "";
      const session = await digest(token);
      if (x.op === "signup" || x.op === "login") {
        const source =
          req.headers.get("x-forwarded-for")?.split(",").at(-1)?.trim() ||
          "unknown";
        await throttle(x.op + source, x.op === "signup" ? 20 : 60);
        if (x.op === "login") {
          await throttle("login:" + clean(x.id, 254).toLowerCase(), 15);
        }
      }
      if (x.op === "join") await throttle("join:" + session, 25);
      const result = await db.begin(async (sql) => {
        if (x.op === "signup") return await signup(sql, x);
        if (x.op === "login") return await login(sql, x, now);
        if (x.op === "logout") {
          await sql`delete from milkdrop.sessions where digest=${session}`;
          return { login: true };
        }
        if (!token) return { login: true };
        const [user] =
          await sql`select a.*,s.active_group from milkdrop.sessions s join milkdrop.accounts a on a.id=s.account_id
        where s.digest=${session} and s.expires>now() for update of s,a`;
        if (!user) return { login: true };
        return await dispatch(
          sql,
          user,
          user.kind === "customer" ? user.group_id : user.active_group,
          session,
          x,
          now,
        );
      });
      return respond(result);
    } catch (e) {
      if (e instanceof InputError) {
        return respond(
          { error: e.message, rejected: !!e.rejected },
          e.rejected ? 409 : 400,
        );
      }
      if (e.code === "23505") {
        return respond({
          error: "That name, phone, email or booking is already registered.",
        }, 409);
      }
      if (e instanceof SyntaxError || e.code === "22P02") {
        return respond({ error: "Invalid request" }, 400);
      }
      console.error("Milk Drop request failed", e.code || e.name);
      return respond({
        error:
          "Could not save. Refresh and check your records before trying again.",
      }, 503);
    }
  }
  return handle;
}

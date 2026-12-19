import QR from "npm:qrcode@1.5.4";
import { check, clean, date, id } from "./support.js";
export const newCode = () =>
  [...crypto.getRandomValues(new Uint8Array(10))].map((v) =>
    "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[v % 32]
  ).join("");
export async function invitation(sql, g, rotate) {
  let code = g.code;
  if (rotate || !code) {
    code = newCode();
    await sql`update milkdrop.groups set code=${code} where id=${g.id}`;
  }
  return {
    code,
    qr: (await QR.toDataURL(code, { width: 400, margin: 4 })).split(",")[1],
  };
}
export async function news(sql, g, user, x, t, now) {
  const admin = user.kind === "admin", staff = user.kind !== "customer";
  const editing = ["news", "post", "remove_post"].includes(x.op);
  if (editing) check(staff && g, "Access denied");
  if (x.op === "post" || x.op === "remove_post") {
    let old;
    if (x.postId || x.op === "remove_post") {
      [old] =
        await sql`select * from milkdrop.news where group_id=${g} and id=${
          clean(x.postId, 36)
        }`;
      check(old && (admin || old.author === user.id), "Access denied");
      check(old.post.revision === x.revision, "Reload updates and try again");
    }
    if (x.op === "remove_post") {
      await sql`delete from milkdrop.news where id=${old.id}`;
    } else {
      const expiry = x.expiry ? date(x.expiry) : "";
      check(
        !expiry || !x.published || expiry >= t,
        "Choose today or a future date",
      );
      check(["Everyone", "Customers", "Staff"].includes(x.audience));
      const post = {
        id: old?.id || id(),
        revision: id(),
        subject: clean(x.subject, 120),
        body: clean(x.body, 4000),
        audience: x.audience,
        expiry,
        published: x.published === true,
        pinned: x.pinned === true,
        author: old?.post.author || user.kind,
        updated: now.slice(0, 16).replace("T", " ") + " IST",
      };
      if (old) {
        await sql`update milkdrop.news set post=${
          sql.json(post)
        },updated=now() where id=${old.id}`;
      } else {await sql`insert into milkdrop.news(id,group_id,author,post) values(${post.id},${g},${user.id},${
          sql.json(post)
        })`;}
    }
  }
  if (!g) return [];
  const items =
    await sql`select author,post from milkdrop.news where group_id=${g} order by updated desc`;
  return items.filter(({ author, post: p }) =>
    editing
      ? (admin || author === user.id)
      : p.published && (!p.expiry || p.expiry >= t) &&
        ["Everyone", staff ? "Staff" : "Customers"].includes(p.audience)
  )
    .map((n) => n.post).sort((a, b) => Number(b.pinned) - Number(a.pinned));
}
export async function chat(sql, g, user, people, x) {
  const ownGroup = user.kind === "admin" && g?.owner_id === user.id;
  const driver = user.kind === "driver" || ownGroup,
    customer = user.kind === "customer";
  const sender = driver ? "driver" : "customer";
  const peers = !g
    ? []
    : driver
    ? Object.entries(people)
    : customer
    ? [["driver", g.owner_name]]
    : [];
  const peer = x.peer;
  const opening = ["chat", "send"].includes(x.op);
  let messages;
  if (opening || x.op === "inbox") {
    check(
      peers.length > 0 &&
        (!x.role ||
          x.role === (ownGroup ? "admin" : driver ? "driver" : user.id)),
      "Access denied",
    );
  }
  if (opening) {
    check(peers.some(([key]) => key === peer), "Access denied");
    const uid = driver ? peer : user.id;
    if (x.op === "send") {
      await sql`insert into milkdrop.messages(group_id,customer,sender,body)
        values(${g.id},${uid},${sender},${clean(x.text, 1200)})`;
    }
    await sql`update milkdrop.messages set seen=true where group_id=${g.id} and customer=${uid} and sender<>${sender} and not seen`;
    messages =
      await sql`select case when sender='driver' then 'driver' else customer::text end as sender, body as text,seen as read,id::text as seq,
       to_char(sent at time zone 'Asia/Kolkata','YYYY-MM-DD HH24:MI') as time
       from milkdrop.messages where group_id=${g.id} and customer=${uid} order by id desc limit 500`;
    if (ownGroup) {
      for (const message of messages) {
        if (message.sender === "driver") message.sender = "admin";
      }
    }
    messages.reverse();
  }
  const summaries = peers.length
    ? await sql`select customer,count(*) filter(where sender<>${sender} and not seen)::int as unread,
    to_char(max(sent) at time zone 'Asia/Kolkata','YYYY-MM-DD HH24:MI:SS') as last
    from milkdrop.messages where group_id=${g.id} and (${driver} or customer=${user.id}) group by customer`
    : [];
  const byId = new Map(summaries.map((row) => [row.customer, row]));
  return {
    messages,
    peers: peers.map(([key, label]) => {
      const r = byId.get(driver ? key : user.id);
      return { id: key, label, unread: r?.unread || 0, last: r?.last || "" };
    }).sort((a, b) =>
      Number(!!b.unread) - Number(!!a.unread) || b.last.localeCompare(a.last)
    ),
  };
}
export async function detach(sql, g, uid, removed, t, first) {
  if (removed) {
    await sql`insert into milkdrop.removed(group_id,customer) values(${g},${uid}) on conflict do nothing`;
  }
  await sql`update milkdrop.deliveries set fixed=null,a=0,
    status=case when not ${removed} and day>=${t}::date and day<${first}::date then 'Late cancellation' else 'Skipped' end
    where group_id=${g} and customer=${uid} and status='Pending'`;
  await sql`delete from milkdrop.messages where group_id=${g} and customer=${uid}`;
  await sql`update milkdrop.accounts set last_group=group_id,group_id=null where id=${uid} and group_id=${g}`;
  // Keep the former customer’s own bill accessible until they join a group.
  await sql`update milkdrop.sessions set active_group=${g} where account_id=${uid}`;
}

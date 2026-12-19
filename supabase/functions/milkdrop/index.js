import postgres from "npm:postgres@3.4.7";
import { makeHandler } from "./api.js";
import { loadSandbox } from "./payments.js";
const db = postgres(Deno.env.get("SUPABASE_DB_URL"), {
  max: 2,
  prepare: false,
  connect_timeout: 8,
  idle_timeout: 10,
});
const handle = makeHandler(db);
let ready;
Deno.serve(async (req) => {
  // A failed Vault lookup must never silently enable simulated checkout.
  try {
    ready ??= loadSandbox(db);
    await ready;
  } catch {
    ready = undefined;
    return Response.json({
      error: "Payment configuration unavailable. Try again shortly.",
    }, { status: 503 });
  }
  return handle(req);
});

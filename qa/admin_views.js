// Render the same page templates as Android against local test fixtures, without network calls.
import { JSDOM } from "npm:jsdom@26.1.0";
import assert from "node:assert/strict";
const html = await Deno.readTextFile("backend/index.html");
const { window: w } = new JSDOM(
  '<main id="root"></main><dialog id="box"></dialog><div id="msg"></div>',
  {
    url: "http://127.0.0.1:5050/",
    runScripts: "outside-only",
    pretendToBeVisual: true,
  },
);
w.matchMedia = () => ({ matches: true, addEventListener() {} });
w.HTMLDialogElement.prototype.close = function () {
  this.open = false;
};
w.HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
w.scrollTo = () => {};
const doc = w.document;
const js = html.split("<script>").at(-1).split("</script>")[0].split(
  "if(bundledApp){ S={login:true}",
)[0];
w.eval(
  js + `
window.show=(state,language,route)=>{S=state;ml=language;page=route;render()}
`,
);
const driver = {
  areaId: 1,
  today: "2026-06-10",
  first: "2026-06-11",
  d: "2026-06-10",
  m: "2026-06",
  people: { family: "Meera" },
  u: "family",
  stock: 2,
  left: 1,
  offered: ["cow"],
  available: ["cow"],
  milk: "cow",
  profiles: {
    family: { phone: "+910000000000", email: "test@example.invalid" },
  },
  staff: true,
  role: "driver",
  solo: true,
  society: { expires: "2026-07-09" },
  areaName: "North",
  groupOwner: "Sam",
  peers: [],
  upcoming: [],
  bill: { lines: [], paid: [], due: 0 },
  rows: {},
  rate: 60,
  fee: 5,
  cut: 20,
  news: [],
  areas: [{ id: 0, name: "Not connected", logins: [] }, {
    id: 1,
    name: "North",
    logins: ["Sam"],
  }],
};
const customer = {
  ...driver,
  role: "family",
  staff: false,
  plan: { history: [], tier: "free" },
};
const adminViews = {
  customers: [{ name: "Meera", id: "family", area: 1 }],
  suppliers: [{ name: "Sam", area: 1, phone: "", email: "" }],
  canInvite: true,
  mode: "supplier",
};
const supplierView = { ...driver, role: "admin", adminViews };
const customerView = {
  ...customer,
  role: "admin",
  adminViews: { ...adminViews, mode: "customer" },
};
try {
  for (
    const state of [driver, customer, supplierView, customerView, {
      ...customerView,
      unlinked: true,
      u: null,
      people: {},
      areaId: 0,
      adminViews: { ...customerView.adminViews, customers: [] },
    }]
  ) {
    for (const ml of [false, true]) {
      for (
        const route of [
          "Today",
          "Bookings",
          "Billing",
          "News",
          "Policy",
          "Contacts",
        ]
      ) {
        w.show(state, ml, route);
        assert.equal(
          doc.querySelectorAll(".adminTabs button").length,
          state.role === "admin" ? 2 : 0,
        );
        assert(
          !doc.querySelector("main").textContent.includes("undefined"),
          [
            state.role,
            route,
            ml,
            doc.querySelector("main").textContent.match(
              /.{0,35}undefined.{0,30}/,
            )?.[0],
          ].join(" "),
        );
        if (state.role === "admin") {
          const buttons = doc.querySelectorAll(".adminTabs button");
          assert.equal(
            buttons[state.staff ? 0 : 1].getAttribute("aria-pressed"),
            "true",
          );
          for (const item of doc.querySelectorAll("[onclick]")) {
            new w.Function(item.getAttribute("onclick"));
          }
        }
      }
    }
  }
  for (const ml of [false, true]) {
    w.show({ ...customer, instantCustomerTest: true }, ml, "Today");
    w.choosePlans();
    const choices = doc.querySelectorAll("button[data-plan]");
    assert.equal(choices.length, 4);
    for (const [idx, price] of [49, 99, 149].entries()) {
      assert(choices[idx + 1].textContent.includes("₹" + price));
      new w.Function(choices[idx + 1].getAttribute("onclick"));
    }
    w.book(false);
    assert(
      doc.querySelector("dialog button.primary").textContent.includes("₹5"),
    );
    w.book(true);
    assert(
      doc.querySelector("dialog button.primary").textContent.includes("₹1950"),
    );
    w.document.querySelector("dialog").close();
    w.show(
      {
        ...driver,
        locked: true,
        plan: { until: "2026-07-09" },
        supplierReady: false,
      },
      ml,
      "Today",
    );
    assert(
      !doc.querySelector("nav, .adminTabs, #demoUpi, .planCard button.primary"),
    );
    assert(doc.querySelector(".planCard").textContent.includes("100"));
    assert(!doc.querySelector(".testNote a"));
    w.show(
      {
        ...driver,
        locked: true,
        plan: { until: "2026-07-09" },
        supplierReady: true,
        supplierTestMode: true,
      },
      ml,
      "Today",
    );
    assert(
      doc.querySelector(".planCard").textContent.includes("Test Mode") ||
        doc.querySelector(".planCard").textContent.includes("ടെസ്റ്റ് മോഡ്"),
    );
    assert(!doc.querySelector(".testNote a"));
    assert(
      doc.querySelector(".planCard button.primary")?.getAttribute("onclick")
        .includes("pay("),
      doc.querySelector(".planCard").innerHTML.slice(-200),
    );
    w.show(
      {
        ...driver,
        locked: true,
        plan: { until: "2026-07-09" },
        supplierReady: true,
        supplierTestMode: true,
        instantSupplierTest: true,
      },
      ml,
      "Today",
    );
    assert(doc.querySelector("#supplierPay").textContent.includes("₹100"));
    assert(
      doc.querySelector(".testNote").textContent.includes(
        ml ? "പണം ഈടാക്കില്ല" : "No money",
      ),
    );
    assert(!doc.querySelector(".planCard").textContent.includes("Razorpay"));
  }
  console.log(
    "PASS: role tabs, navigation, empty state and supplier payment lock in both languages",
  );
} finally {
  w.close();
}

// E.ON Myline România — dashboard card. Served by the integration, no resource to add.
// Finds the integration's entities by itself (platform + translation key), so it works whatever the
// entity ids are. Config: { type: custom:eon-myline-card, part: payments | gas | electricity, contract: "<code or name>",
// language: ro | en }
// Without part every available part is shown; without contract the first E.ON contract is used.
const EMC_VERSION = "0.3.1";
const EMC_DOMAIN = "eon_myline";

const EMC_TEXT = {
  ro: {
    title: "E.ON — de plată", currency: "lei", nothing: "✓ Nimic de plată",
    overdue: (d, due) => `⚠ Restantă de ${d} zile · scadența ${due}`,
    due: (due, d) => `Scadența ${due} · peste ${d} zile`,
    prosumer: "Sold prosumator", credit: "credit la E.ON", toPay: "de plată",
    lastPay: "Ultima plată", year: "Plătit anul acesta", payCount: n => `${n} plăți`,
    payments: "Plăți", noPay: "Nicio plată", all: n => `Toate plățile (${n})`, less: "Arată mai puține",
    gas: "Gaz", electricity: "Curent", perMonth: "Consum pe luni, facturat", noData: "fără date",
    vsYear: (p, y) => ` · ${p}% față de ${y}`, index: "Index contor", returned: "Energie dată în rețea",
    total: "index total", window: "Autocitire", open: "deschisă", closed: "închisă",
    avg: "Media lunară, ultimul an", avgSub: (t, u) => `total ${t} ${u} pe 12 luni`,
    lastRead: (m, t) => `ultima citire ${m}${t ? " · " + t : ""}`,
    types: { self: "autocitire", distributor: "citit de distribuitor", estimated: "estimat" },
    missing: "Nu găsesc entitățile integrării E.ON Myline.",
    months: ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "noi", "dec"],
    monthsLong: ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"],
    locale: "ro-RO",
  },
  en: {
    title: "E.ON — to pay", currency: "RON", nothing: "✓ Nothing to pay",
    overdue: (d, due) => `⚠ Overdue by ${d} days · due ${due}`,
    due: (due, d) => `Due ${due} · in ${d} days`,
    prosumer: "Prosumer balance", credit: "credit with E.ON", toPay: "to pay",
    lastPay: "Last payment", year: "Paid this year", payCount: n => `${n} payments`,
    payments: "Payments", noPay: "No payment", all: n => `All payments (${n})`, less: "Show fewer",
    gas: "Gas", electricity: "Electricity", perMonth: "Invoiced consumption per month", noData: "no data",
    vsYear: (p, y) => ` · ${p}% vs ${y}`, index: "Meter index", returned: "Energy sent to the grid",
    total: "total index", window: "Self-reading", open: "open", closed: "closed",
    avg: "Monthly average, last year", avgSub: (t, u) => `${t} ${u} over 12 months`,
    lastRead: (m, t) => `last reading ${m}${t ? " · " + t : ""}`,
    types: { self: "self-read", distributor: "read by the operator", estimated: "estimated" },
    missing: "E.ON Myline entities not found.",
    months: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    monthsLong: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    locale: "en-GB",
  },
};

const EMC_CSS = `:host{display:flex;flex-direction:column;gap:16px}ha-card{padding:16px;display:flex;flex-direction:column;gap:16px}
.t{font-size:16px;font-weight:500;display:flex;align-items:center;gap:8px}
.big{display:flex;align-items:baseline;gap:6px;cursor:pointer}.big b{font-size:40px;font-weight:500;line-height:1}.big span{font-size:16px;color:var(--secondary-text-color)}
.m{font-size:12px;color:var(--secondary-text-color)}
.st{display:inline-flex;align-items:center;gap:6px;font-size:13px;padding:4px 10px;border-radius:14px;width:fit-content}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px 16px}
.k{display:flex;flex-direction:column;gap:2px;cursor:pointer}.k .l{font-size:12px;color:var(--secondary-text-color)}.k b{font-size:18px;font-weight:500}
.sep{height:1px;background:var(--divider-color)}
.chart{display:flex;flex-direction:column;gap:6px}
.bars{display:flex;align-items:flex-end;gap:3px;height:120px}
.bars div{flex:1;min-width:0;border-radius:3px 3px 0 0;cursor:pointer;transition:height .6s,opacity .2s;opacity:.85}
.bars div:hover,.bars div.sel{opacity:1;outline:2px solid var(--primary-text-color);outline-offset:-1px}
.ax{display:flex;gap:3px}.ax span{flex:1;min-width:0;text-align:center;font-size:10px;color:var(--secondary-text-color);white-space:nowrap;overflow:visible}
.leg{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
.leg .v{font-size:14px}.leg .v b{font-weight:500}
.pl{display:flex;flex-direction:column;gap:6px}
.pr{display:flex;justify-content:space-between;font-size:14px;gap:8px}.pr span:first-child{color:var(--secondary-text-color)}
.more{font-size:13px;color:var(--primary-color);cursor:pointer;width:fit-content}
.miss{color:var(--secondary-text-color)}`;
const EMC_YEARS = ["#378ADD", "#1D9E75", "#EF9F27", "#9C6ADE"];
const EMC_GREEN = "#1D9E75", EMC_BLUE = "#378ADD", EMC_ORANGE = "#EF9F27", EMC_RED = "#DB4437";

/** The integration's entities of one contract, by role. Exported for tests. */
function emcFindEntities(hass, contract) {
  const all = Object.values(hass.entities || {}).filter(e => e.platform === EMC_DOMAIN && e.translation_key);
  if (!all.length) return null;
  const devices = [...new Set(all.map(e => e.device_id))];
  let device = devices[0];
  if (contract) {
    const want = String(contract).toLowerCase();
    device = devices.find(d => {
      const dev = hass.devices?.[d];
      const names = [dev?.name, dev?.name_by_user, ...(dev?.identifiers || []).map(i => i[1])];
      return names.some(n => n && String(n).toLowerCase().includes(want));
    }) || device;
  }
  const mine = all.filter(e => e.device_id === device);
  const by = k => mine.find(e => e.translation_key === k)?.entity_id;
  const unit = id => hass.states[id]?.attributes?.unit_of_measurement || "";
  const meters = { gas: {}, electricity: {} };
  const re = /^(meter_index|delivered_index|last_month_consumption|reading_window)(?:_(gas|electricity))?$/;
  for (const e of mine) {
    const m = re.exec(e.translation_key);
    if (!m) continue;
    let kind = m[2];
    if (!kind) {
      // A single gas or electricity contract: the unit of its index tells which.
      const idx = mine.find(x => x.translation_key === "meter_index")?.entity_id;
      kind = /m³|m3/.test(unit(idx)) ? "gas" : "electricity";
    }
    if (!meters[kind][m[1]]) meters[kind][m[1]] = e.entity_id;
  }
  return {
    total: by("total_due"), due: by("next_due_date"), days: by("days_until_due"), overdue: by("overdue"),
    prosumer: by("prosumer_balance"), payment: by("last_payment"),
    gas: meters.gas.meter_index || meters.gas.last_month_consumption ? meters.gas : null,
    electricity: meters.electricity.meter_index || meters.electricity.last_month_consumption ? meters.electricity : null,
  };
}

class EonMylineCard extends HTMLElement {
  static getStubConfig() { return {}; }
  setConfig(c) { this._c = c || {}; this._b = false; }
  getCardSize() { return this._c.part ? 6 : 14; }
  getGridOptions() { return { columns: 12 }; }
  set hass(h) {
    this._h = h;
    const lang = String(this._c.language || h.locale?.language || h.language || "en").startsWith("ro") ? "ro" : "en";
    if (!this._b || lang !== this._lang) { this._lang = lang; this._T = EMC_TEXT[lang]; this._build(); }
    this._upd();
  }
  _s(e) { return e ? this._h.states[e] : undefined; }
  _v(e) { return parseFloat(this._s(e)?.state); }
  _a(e, a) { return this._s(e)?.attributes?.[a]; }
  _num(v, d = 0) { return isNaN(v) ? "–" : v.toLocaleString(this._T.locale, { minimumFractionDigits: d, maximumFractionDigits: d }); }
  _day(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || "");
    return m ? (+m[3]) + " " + this._T.monthsLong[+m[2] - 1] + " " + m[1] : "–";
  }
  _more(e) { if (e) this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: e }, bubbles: true, composed: true })); }
  _build() {
    this._b = true; this._sel = {}; this._all = false;
    const T = this._T, E = this._E = emcFindEntities(this._h, this._c.contract);
    const r = this.shadowRoot || this.attachShadow({ mode: "open" });
    if (!E) { r.innerHTML = `<style>${EMC_CSS}</style><ha-card><span class="miss">${T.missing}</span></ha-card>`; return; }
    const part = this._c.part, want = p => !part || part === p;
    const k = (id, e, l) => `<div class="k" data-e="${e || ""}"><span class="l">${l}</span><b id="${id}"></b><span class="m" id="${id}s"></span></div>`;
    const meter = (id, icon, name, m) => `<ha-card><span class="t"><ha-icon icon="${icon}"></ha-icon>${name}</span>
<div class="chart"><div class="leg"><span class="m">${T.perMonth}</span><span class="v" id="${id}lv"></span></div>
<div class="bars" id="${id}b"></div><div class="ax" id="${id}x"></div></div>
<div class="grid">${k(id + "i", m.meter_index, T.index)}${m.delivered_index ? k(id + "d", m.delivered_index, T.returned) : ""}${m.reading_window ? k(id + "w", m.reading_window, T.window) : ""}${k(id + "a", m.last_month_consumption, T.avg)}</div></ha-card>`;
    let html = "";
    if (want("payments") && E.total) {
      html += `<ha-card><span class="t"><ha-icon icon="mdi:file-document-outline"></ha-icon>${T.title}</span>
<div class="big" data-e="${E.total}"><b id="tot"></b><span>${T.currency}</span></div><span class="st" id="st"></span>
<div class="grid">${E.prosumer ? k("pros", E.prosumer, T.prosumer) : ""}${E.payment ? k("pay", E.payment, T.lastPay) + k("year", E.payment, T.year) : ""}</div>
${E.payment ? `<div class="sep"></div><span class="t" style="font-size:14px"><ha-icon icon="mdi:cash-check"></ha-icon>${T.payments}</span>
<div class="pl" id="pl"></div><span class="more" id="more"></span>` : ""}</ha-card>`;
    }
    if (want("gas") && E.gas) html += meter("g", "mdi:fire", T.gas, E.gas);
    if (want("electricity") && E.electricity) html += meter("e", "mdi:flash", T.electricity, E.electricity);
    r.innerHTML = `<style>${EMC_CSS}</style>${html || `<ha-card><span class="miss">${T.missing}</span></ha-card>`}`;
    r.querySelectorAll("[data-e]").forEach(el => el.addEventListener("click", () => this._more(el.dataset.e)));
    r.getElementById("more")?.addEventListener("click", () => { this._all = !this._all; this._upd(); });
  }
  _chart(id, ent, unit) {
    const r = this.shadowRoot, T = this._T, h = this._a(ent, "history") || {};
    const months = Object.keys(h).sort(), vals = months.map(m => +h[m]);
    const dec = unit === "m³" ? 2 : 0, max = Math.max(1, ...vals), years = [...new Set(months.map(m => m.slice(0, 4)))];
    const sel = Math.min(this._sel[id] ?? months.length - 1, months.length - 1);
    const bars = r.getElementById(id + "b"), ax = r.getElementById(id + "x");
    if (bars.childElementCount !== months.length) {
      bars.innerHTML = months.map((_, i) => `<div data-i="${i}"></div>`).join("");
      bars.querySelectorAll("div").forEach(d => d.addEventListener("click", () => { this._sel[id] = +d.dataset.i; this._upd(); }));
    }
    const name = m => T.monthsLong[+m.slice(5) - 1] + " " + m.slice(0, 4);
    bars.querySelectorAll("div").forEach((d, i) => {
      d.style.height = Math.max(2, vals[i] / max * 100) + "%";
      d.style.background = EMC_YEARS[years.indexOf(months[i].slice(0, 4)) % EMC_YEARS.length];
      d.classList.toggle("sel", i === sel);
      d.title = name(months[i]) + ": " + this._num(vals[i], dec) + " " + unit;
    });
    const step = months.length > 18 ? 3 : months.length > 9 ? 2 : 1;
    ax.innerHTML = months.map((m, i) => `<span>${i % step === 0 ? T.months[+m.slice(5) - 1] + (m.slice(5) === "01" || i === 0 ? " " + m.slice(2, 4) : "") : ""}</span>`).join("");
    const lv = r.getElementById(id + "lv");
    if (!months.length) { lv.textContent = T.noData; return; }
    const m = months[sel], y = +m.slice(0, 4) - 1, prev = h[y + m.slice(4)];
    let cmp = "";
    if (prev !== undefined && prev > 0) { const d = (vals[sel] - prev) / prev * 100; cmp = T.vsYear((d >= 0 ? "+" : "") + this._num(d), y); }
    lv.innerHTML = `${name(m)}: <b>${this._num(vals[sel], dec)} ${unit}</b><span class="m">${cmp}</span>`;
    const last = vals.slice(-12), sum = last.reduce((a, b) => a + b, 0);
    r.getElementById(id + "a").textContent = this._num(sum / last.length) + " " + unit;
    r.getElementById(id + "as").textContent = T.avgSub(this._num(sum), unit);
  }
  _meter(id, m) {
    const r = this.shadowRoot, T = this._T, $ = x => r.getElementById(x);
    const unit = this._a(m.meter_index || m.last_month_consumption, "unit_of_measurement") || "";
    if (m.last_month_consumption) this._chart(id, m.last_month_consumption, unit);
    if (m.meter_index && $(id + "i")) {
      $(id + "i").textContent = this._num(this._v(m.meter_index)) + " " + unit;
      const lm = this._a(m.meter_index, "last_reading_month"), lt = this._a(m.meter_index, "last_reading_type");
      $(id + "is").textContent = lm ? T.lastRead(T.months[+lm.slice(5) - 1] + " " + lm.slice(0, 4), T.types[lt] || "") : "";
    }
    if (m.delivered_index && $(id + "d")) {
      $(id + "d").textContent = this._num(this._v(m.delivered_index)) + " " + (this._a(m.delivered_index, "unit_of_measurement") || "");
      $(id + "ds").textContent = T.total;
    }
    if (m.reading_window && $(id + "w")) {
      const on = this._s(m.reading_window)?.state === "on", s = this._a(m.reading_window, "start"), e = this._a(m.reading_window, "end");
      $(id + "w").textContent = on ? T.open : T.closed;
      $(id + "w").style.color = on ? EMC_GREEN : "";
      $(id + "ws").textContent = s && e ? this._day(s) + " – " + this._day(e) : "";
    }
  }
  _upd() {
    const E = this._E;
    if (!E) { if (emcFindEntities(this._h, this._c.contract)) this._build(); return; }
    const r = this.shadowRoot, T = this._T, $ = id => r.getElementById(id);
    if ($("gb")) this._meter("g", E.gas);
    if ($("eb")) this._meter("e", E.electricity);
    if (!$("tot")) return;
    const money = v => isNaN(v) ? "–" : this._num(v, 2);
    const tot = this._v(E.total), days = this._v(E.days), over = this._s(E.overdue)?.state === "on";
    $("tot").textContent = money(tot);
    const st = $("st"), due = this._day(this._s(E.due)?.state);
    const pill = (text, col, alpha) => { st.textContent = text; st.style.color = col; st.style.background = col + alpha; };
    if (!(tot > 0)) pill(T.nothing, EMC_GREEN, "26");
    else if (over) pill(T.overdue(this._num(-days), due), EMC_RED, "26");
    else if (!isNaN(days)) pill(T.due(due, this._num(days)), days <= 5 ? EMC_ORANGE : EMC_BLUE, "2e");
    else st.textContent = "";
    if ($("pros")) {
      const p = this._v(E.prosumer);
      $("pros").textContent = isNaN(p) ? "–" : money(Math.abs(p)) + " " + T.currency;
      $("pros").style.color = p < 0 ? EMC_GREEN : "";
      $("pross").textContent = isNaN(p) ? "" : p < 0 ? T.credit : p > 0 ? T.toPay : "";
    }
    if ($("pay")) {
      const pays = this._a(E.payment, "payments") || [], thisYear = String(new Date().getFullYear());
      $("pay").textContent = isNaN(this._v(E.payment)) ? "–" : money(this._v(E.payment)) + " " + T.currency;
      $("pays").textContent = pays[0] ? this._day(pays[0].date) : "";
      $("year").textContent = money(+this._a(E.payment, "paid_this_year")) + " " + T.currency;
      $("years").textContent = T.payCount(pays.filter(p => String(p.date).startsWith(thisYear)).length);
      const show = this._all ? pays : pays.slice(0, 4);
      $("pl").innerHTML = show.map(p => `<div class="pr"><span>${this._day(p.date)}${p.channel ? " · " + String(p.channel).toLowerCase() : ""}</span><span>${money(+p.value)} ${T.currency}</span></div>`).join("") || `<span class="m">${T.noPay}</span>`;
      $("more").textContent = pays.length > 4 ? (this._all ? T.less : T.all(pays.length)) : "";
    }
  }
}

if (!customElements.get("eon-myline-card")) customElements.define("eon-myline-card", EonMylineCard);
window.customCards = window.customCards || [];
if (!window.customCards.some(c => c.type === "eon-myline-card")) {
  window.customCards.push({
    type: "eon-myline-card",
    name: "E.ON Myline",
    description: "Invoices, payments and monthly gas / electricity consumption from E.ON Myline România",
    preview: true,
    documentationURL: "https://github.com/winkliii/ha-eon-romania",
  });
}
if (typeof module !== "undefined") module.exports = { emcFindEntities, EMC_TEXT, EMC_VERSION };

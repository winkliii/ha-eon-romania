# E.ON Myline România — Home Assistant

🇷🇴 [Citește în română](README.ro.md)

Unofficial Home Assistant integration for **E.ON Energie România** (Myline account):
what you have to pay, the due date, the balance, the meter index for gas and electricity
(prosumers too) and the monthly consumption. Free, MIT licensed, no licence key, no trial.

## What you get

One device per contract ("cod de încasare"). For a DUO contract (gas + electricity) the
meter sensors come once for gas and once for electricity.

| Entity | Meaning |
|---|---|
| `Total to pay` (RON) | sum of the unpaid invoices; the invoices are in the `invoices` attribute |
| `Unpaid invoices` | how many invoices still have something to pay |
| `Next due date` / `Days until due` | earliest due date (negative days = overdue) |
| `Overdue invoice` (binary) | on when an unpaid invoice is past its due date |
| `Balance` / `Prosumer balance` (RON) | the balance shown by Myline (prosumer only if you are one) |
| `Last payment` (RON) / `Last payment date` | newest payment; the last 24 payments and `paid_this_year` in the attributes |
| `Price gas` / `Price electricity` (RON/kWh, with VAT) | contractual price per kWh, with VAT — only where E.ON sends it; without VAT and the parts (supply, distribution, transport) in the attributes. Use it as the grid price in the Energy dashboard. |
| `Meter index` (m³ / kWh) | last index of each meter, `total_increasing` — usable in the Energy dashboard; past readings (month, value, who read it) in the `readings` attribute |
| `Delivered energy index` (kWh) | prosumers: energy sent to the grid |
| `Last month consumption` | last invoiced month, 24 months of history in the attributes |
| `Self-reading window open` (binary) | on while E.ON accepts the self-reading; start / end in the attributes |
| `Update problems` (diagnostic, disabled) | which endpoint failed at the last update |

### History in the Energy dashboard

Home Assistant only keeps what a sensor shows from the day it exists. The integration also
writes the history E.ON keeps into Home Assistant's long-term statistics, so the past shows
up in the Energy dashboard and in statistics graphs:

* `eon_myline:<contract>_consumption` — invoiced consumption of each month (24 months, m³ or kWh);
* `eon_myline:<contract>_<meter>_returned` — prosumers: energy sent to the grid, from the monthly readings.

Add them in **Settings → Dashboards → Energy** (gas consumption, grid consumption, return to
grid). E.ON only knows whole months, so each month is stored at its first hour.

## Dashboard card

The integration ships its own card, `custom:eon-myline-card` — no resource to add, it loads by itself.
It finds the integration's entities alone, whatever their entity ids are.

```yaml
type: custom:eon-myline-card        # everything: payments, gas, electricity
```

```yaml
type: custom:eon-myline-card
part: payments                      # or: gas, electricity — one card per section
contract: "002100000000"            # optional: which contract, when you have several
language: ro                        # optional: ro or en (default: the language of Home Assistant)
```

* **Payments** — amount to pay in large, a pill with the due date (blue, orange 5 days before, red when
  overdue, green when nothing is due), prosumer balance, last payment, paid this year, the last payments.
* **Gas / Electricity** — invoiced consumption per month as bars (one colour per year); tap a bar to see the
  month and the change from the same month a year before. Meter index with the last reading and who read
  it, delivered-energy index for prosumers, the self-reading window, the monthly average.

Texts follow the language of Home Assistant (Romanian or English).

## Install

HACS → ⋮ → *Custom repositories* → `https://github.com/winkliii/ha-eon-romania`,
category *Integration* → install **E.ON Myline România** → restart Home Assistant.

Then *Settings → Devices & services → Add integration → E.ON Myline România*, type the
e-mail and password of your Myline account. If your account uses two-factor login, the
next step asks for the code E.ON just sent. Choose the contracts (all by default).
The update interval (default 6 h, 1–24 h) is in the integration options.

The e-mail and password are stored only in Home Assistant and sent only to E.ON.

## How the session is kept alive

* The access token lives about an hour. It is renewed 5 minutes before it ends with the
  refresh token (mobile flow) or the web refresh.
* Every new token is saved in the config entry, so after a Home Assistant restart the session
  continues from the saved refresh token — no new login, no new 2FA code.
* If E.ON refuses the refresh and the account has **no** 2FA, the integration logs in again
  on its own with the saved password.
* If the account **has** 2FA, a code cannot be typed in the background: Home Assistant shows
  the *Re-authenticate* card (password, then the code). The integration never logs in again
  and again in the background, so you don't get a mailbox full of codes.
* Server errors (timeouts, 429, 5xx) are retried 3 times with a short back-off; when only
  one endpoint fails, its previous value is kept and the others still update.

## Notes

* Unofficial: E.ON can change its API at any time.
* The API base, subscription keys and the login signature are those of the public Myline app
  and web page.
* Diagnostics (*Download diagnostics*) remove passwords, tokens, names and addresses.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt ruff
.venv/bin/pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

MIT licence.

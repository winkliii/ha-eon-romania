"""Turn Myline answers into plain values (no Home Assistant imports)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .const import UTILITY_COLLECTIVE, UTILITY_ELECTRICITY, UTILITY_GAS

KIND_GAS = "gas"
KIND_ELECTRICITY = "electricity"
KIND_COLLECTIVE = "collective"

# Register code of the energy a prosumer delivers to the grid.
REGISTER_DELIVERED = "P"


def to_float(value: Any) -> float | None:
    """Number from int / float / '1.234,56' / '1234.56' (None if not a number)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().replace(" ", "").replace("lei", "").replace("RON", "")
    if not text:
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def to_date(value: Any) -> date | None:
    """Date from 'dd.mm.yyyy', 'yyyy-mm-dd' or an ISO date-time."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def contract_kind(contract: dict[str, Any]) -> str:
    """gas / electricity / collective (DUO)."""
    utility = str(contract.get("utilityType") or "").strip()
    if (
        utility == UTILITY_COLLECTIVE
        or str(contract.get("type") or "").strip() == "98"
        or contract.get("isCollectiveContract") is True
    ):
        return KIND_COLLECTIVE
    if utility == UTILITY_GAS:
        return KIND_GAS
    if utility == UTILITY_ELECTRICITY:
        return KIND_ELECTRICITY
    name = str(contract.get("contractName") or contract.get("productName") or "").lower()
    return KIND_GAS if "gaz" in name else KIND_ELECTRICITY


def contract_address(contract: dict[str, Any]) -> str:
    """Readable address of the consumption point."""
    addr = contract.get("consumptionPointAddress")
    if isinstance(addr, str):
        return addr.strip()
    if not isinstance(addr, dict):
        return ""

    def text(value: Any) -> str:
        if isinstance(value, dict):
            value = value.get("label") or value.get("name") or value.get("localityName")
        return str(value).strip() if value else ""

    street = addr.get("street")
    street_type = street.get("streetType") if isinstance(street, dict) else None
    street_name = street.get("streetName") if isinstance(street, dict) else street
    parts = [
        " ".join(p for p in (text(street_type), text(street_name)) if p),
        f"nr. {text(addr.get('streetNumber'))}" if text(addr.get("streetNumber")) else "",
        f"ap. {text(addr.get('apartment'))}" if text(addr.get("apartment")) else "",
        text(addr.get("locality")) or text(addr.get("localityName")),
    ]
    return ", ".join(p for p in parts if p)


def amount_due(invoice: dict[str, Any]) -> float:
    """What is still to pay on one invoice."""
    issued = to_float(invoice.get("issuedValue")) or 0.0
    balance = to_float(invoice.get("balanceValue"))
    if balance is None:
        return max(issued, 0.0)
    return max(balance, 0.0)


def invoices_due(invoices: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Invoices with something left to pay, earliest due date first."""
    due = [i for i in invoices or [] if isinstance(i, dict) and amount_due(i) > 0]
    return sorted(due, key=lambda i: to_date(i.get("maturityDate")) or date.max)


def total_due(invoices: list[dict[str, Any]] | None) -> float:
    """Sum still to pay."""
    return round(sum(amount_due(i) for i in invoices_due(invoices)), 2)


def next_due_date(invoices: list[dict[str, Any]] | None) -> date | None:
    """Earliest due date among unpaid invoices."""
    dates = [d for i in invoices_due(invoices) if (d := to_date(i.get("maturityDate")))]
    return min(dates) if dates else None


def invoice_summary(invoice: dict[str, Any]) -> dict[str, Any]:
    """Short view of one invoice for attributes."""
    issued = to_date(invoice.get("emissionDate"))
    due = to_date(invoice.get("maturityDate"))
    return {
        "number": invoice.get("invoiceNumber"),
        "issued": issued.isoformat() if issued else None,
        "due": due.isoformat() if due else None,
        "amount": to_float(invoice.get("issuedValue")),
        "to_pay": round(amount_due(invoice), 2),
    }


def balance_value(balance: dict[str, Any] | None) -> float | None:
    """Balance amount (positive = to pay)."""
    if not isinstance(balance, dict):
        return None
    for key in ("balance", "totalBalance", "total", "balanceValue"):
        value = to_float(balance.get(key))
        if value is not None:
            return round(value, 2)
    return None


def _register_code(register: dict[str, Any]) -> str:
    # The index endpoint calls it "code", the history endpoint "indexType".
    return str(register.get("code") or register.get("indexType") or "").strip().upper()


def meter_registers(meter_index: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Registers of every meter: device, code, value, delivered (prosumer)."""
    if not isinstance(meter_index, dict):
        return []
    details = meter_index.get("indexDetails") or {}
    devices = details.get("devices") if isinstance(details, dict) else None
    out: list[dict[str, Any]] = []
    for device in devices or []:
        if not isinstance(device, dict):
            continue
        registers = [r for r in device.get("indexes") or [] if isinstance(r, dict)]
        two_way = len(registers) >= 2 and any(
            _register_code(r) == REGISTER_DELIVERED for r in registers
        )
        for register in registers:
            value = to_float(register.get("currentValue"))
            if value is None:
                value = to_float(register.get("oldValue"))
            out.append(
                {
                    "device": str(device.get("deviceNumber") or ""),
                    "code": _register_code(register),
                    "delivered": two_way and _register_code(register) == REGISTER_DELIVERED,
                    "value": value,
                    "old_value": to_float(register.get("oldValue")),
                    "min_value": to_float(register.get("minValue")),
                    "max_value": to_float(register.get("maxValue")),
                }
            )
    return out


def meter_unit(meter_index: dict[str, Any] | None, kind: str) -> str:
    """'m3' for gas, 'kWh' for electricity."""
    um = str((meter_index or {}).get("um") or "").lower() if isinstance(meter_index, dict) else ""
    if um:
        return "m3" if um.startswith("m") else "kWh"
    return "m3" if kind == KIND_GAS else "kWh"


def reading_window(meter_index: dict[str, Any] | None) -> dict[str, Any]:
    """When the self-reading can be sent."""
    period = (meter_index or {}).get("readingPeriod") if isinstance(meter_index, dict) else None
    if not isinstance(period, dict):
        return {}
    start = to_date(period.get("startDate"))
    end = to_date(period.get("endDate"))
    return {
        "start": start,
        "end": end,
        "allowed": bool(period.get("allowedReading")),
        "in_period": period.get("inPeriod"),
        "smart_meter": period.get("smartDevice"),
    }


def reading_open(window: dict[str, Any], today: date) -> bool:
    """True when a self-reading is accepted today."""
    if not window:
        return False
    if window.get("in_period") is not None:
        return bool(window["in_period"]) and window.get("allowed", True)
    start, end = window.get("start"), window.get("end")
    if start and end:
        return start <= today <= end and window.get("allowed", True)
    return bool(window.get("allowed"))


def monthly_consumption(graphic: dict[str, Any] | None) -> list[dict[str, Any]]:
    """[{year, month, value, per_day}] oldest first, months without data left out."""
    rows = (graphic or {}).get("consumption") if isinstance(graphic, dict) else None
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("year") or not row.get("month"):
            continue
        value = to_float(row.get("consumptionValue"))
        if value is None:
            continue
        out.append(
            {
                "year": int(row["year"]),
                "month": int(row["month"]),
                "value": value,
                "per_day": to_float(row.get("consumptionValueDayValue")),
            }
        )
    out.sort(key=lambda r: (r["year"], r["month"]))
    return out


READING_TYPES = {"01": "distributor", "02": "self", "03": "estimated"}


def payment_list(payments: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """[{date, value, channel, document}] newest first, unreadable rows left out."""
    out = []
    for row in payments or []:
        if not isinstance(row, dict):
            continue
        day = to_date(row.get("paymentDate") or row.get("date"))
        value = to_float(row.get("value") if "value" in row else row.get("amount"))
        if day is None or value is None:
            continue
        out.append(
            {
                "date": day,
                "value": round(value, 2),
                "channel": row.get("paymentChannel") or row.get("channel"),
                "document": row.get("documentNumber") or row.get("invoiceNumber"),
            }
        )
    out.sort(key=lambda r: r["date"], reverse=True)
    return out


def reading_history(history: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Past readings: [{year, month, device, code, delivered, value, type}] oldest first."""
    years = (history or {}).get("history") if isinstance(history, dict) else None
    out = []
    for year in years or []:
        if not isinstance(year, dict) or not year.get("year"):
            continue
        for meter in year.get("meters") or []:
            if not isinstance(meter, dict):
                continue
            device = str(
                meter.get("meterSeries")
                or meter.get("deviceNumber")
                or meter.get("meterNumber")
                or ""
            )
            registers = [r for r in meter.get("indexes") or [] if isinstance(r, dict)]
            two_way = len(registers) >= 2 and any(
                _register_code(r) == REGISTER_DELIVERED for r in registers
            )
            for register in registers:
                code = _register_code(register)
                for reading in register.get("readings") or []:
                    if not isinstance(reading, dict) or not reading.get("month"):
                        continue
                    value = to_float(reading.get("value"))
                    if value is None:
                        continue
                    kind = str(reading.get("readingType") or "")
                    out.append(
                        {
                            "year": int(year["year"]),
                            "month": int(reading["month"]),
                            "device": device,
                            "code": code,
                            "delivered": two_way and code == REGISTER_DELIVERED,
                            "value": value,
                            "type": READING_TYPES.get(kind, kind or None),
                        }
                    )
    # A month can have several readings (corrections, meter swaps): keep the highest.
    best: dict[tuple, dict[str, Any]] = {}
    for row in out:
        key = (row["year"], row["month"], row["device"], row["code"])
        if key not in best or row["value"] > best[key]["value"]:
            best[key] = row
    return sorted(best.values(), key=lambda r: (r["year"], r["month"]))


def _num(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", ".")) if value not in (None, "") else None
    except ValueError:
        return None


def contract_price(details: dict[str, Any] | None) -> dict[str, float] | None:
    """Contractual price of a (sub-)contract, in lei per kWh, or None if E.ON sends none."""
    if not isinstance(details, dict):
        return None
    price = details.get("supplierAndDistributionPrice") or details.get("accountContractPrice")
    if not isinstance(price, dict):
        return None
    out = {
        "with_vat": _num(price.get("contractualPriceWithVat")),
        "without_vat": _num(price.get("contractualPrice")),
    }
    parts = price.get("priceComponents")
    if isinstance(parts, dict):
        out["supplier"] = _num(parts.get("supplierPrice"))
        out["distribution"] = _num(parts.get("distributionPrice"))
        out["transport"] = _num(parts.get("transportPrice"))
    out["pcs"] = _num(price.get("pcs"))
    out = {k: v for k, v in out.items() if v is not None}
    return out if out.get("with_vat") is not None or out.get("without_vat") is not None else None

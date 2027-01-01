"""Pure parsing helpers."""

from datetime import date

from custom_components.eon_myline import parse

from .conftest import CONTRACTS, ELEC_INDEX, GAS_INDEX, GRAPHIC, INVOICES


def test_to_float_formats():
    assert parse.to_float("1.234,56") == 1234.56
    assert parse.to_float("12,5 lei") == 12.5
    assert parse.to_float("99.9") == 99.9
    assert parse.to_float(True) is None
    assert parse.to_float("abc") is None


def test_to_date_formats():
    assert parse.to_date("20.12.2026") == date(2026, 12, 20)
    assert parse.to_date("2026-12-20") == date(2026, 12, 20)
    assert parse.to_date("2026-12-20T10:00:00Z") == date(2026, 12, 20)
    assert parse.to_date("nu") is None


def test_invoices():
    assert parse.total_due(INVOICES) == 350.5
    assert parse.next_due_date(INVOICES) == date(2026, 12, 20)
    due = parse.invoices_due(INVOICES)
    assert [i["invoiceNumber"] for i in due] == ["F1", "F2"]
    assert parse.invoice_summary(due[1])["to_pay"] == 100
    assert parse.total_due([]) == 0
    assert parse.next_due_date(None) is None


def test_contract_kind_and_address():
    assert parse.contract_kind(CONTRACTS[0]) == parse.KIND_COLLECTIVE
    assert parse.contract_kind({"utilityType": "02"}) == parse.KIND_GAS
    assert parse.contract_kind({"utilityType": "01"}) == parse.KIND_ELECTRICITY
    assert parse.contract_address(CONTRACTS[0]) == "Str. Florilor, nr. 5, Cluj-Napoca"


def test_registers_prosumer():
    regs = parse.meter_registers(ELEC_INDEX)
    assert [(r["code"], r["delivered"], r["value"]) for r in regs] == [
        ("R", False, 15000),  # current missing -> previous index
        ("P", True, 9000),
    ]
    single = parse.meter_registers(GAS_INDEX)
    assert single[0]["value"] == 4321 and not single[0]["delivered"]
    assert parse.meter_unit(GAS_INDEX, parse.KIND_GAS) == "m3"
    assert parse.meter_unit({}, parse.KIND_ELECTRICITY) == "kWh"


def test_reading_window():
    win = parse.reading_window(GAS_INDEX)
    assert parse.reading_open(win, date(2026, 12, 25))
    assert not parse.reading_open(win, date(2027, 1, 2))
    assert not parse.reading_open(parse.reading_window(ELEC_INDEX), date(2026, 12, 25))
    assert not parse.reading_open({}, date(2026, 12, 25))


def test_monthly_consumption():
    months = parse.monthly_consumption(GRAPHIC)
    assert [(m["month"], m["value"]) for m in months] == [(10, 120), (11, 210)]
    assert parse.balance_value({"totalBalance": "12,30"}) == 12.3
    assert parse.balance_value({}) is None


def test_payments_and_readings():
    from .conftest import ELEC_HISTORY, PAYMENTS_PAGE1

    pays = parse.payment_list(PAYMENTS_PAGE1["list"] + [{"paymentDate": "x", "value": 1}, "bad"])
    assert [(str(p["date"]), p["value"]) for p in pays] == [
        ("2026-12-18", 250),
        ("2026-11-20", 310.5),
    ]
    rows = parse.reading_history(ELEC_HISTORY)
    assert [(r["month"], r["code"], r["delivered"], r["type"]) for r in rows[:2]] == [
        (10, "R", False, "self"),
        (10, "P", True, "self"),
    ]
    assert parse.reading_history({"history": [{"year": 2026, "meters": "x"}]}) == []
    assert parse.reading_history(None) == []


def test_reading_history_real_shape():
    """meterSeries / indexType, a meter swap, a month read twice."""
    history = {
        "history": [
            {
                "year": 2025,
                "meters": [
                    {
                        "meterSeries": "OLD",
                        "indexes": [
                            {
                                "indexType": "ME",
                                "readings": [{"month": 11, "value": 12100, "readingType": "02"}],
                            }
                        ],
                    },
                    {
                        "meterSeries": "NEW",
                        "indexes": [
                            {
                                "indexType": "ME",
                                "readings": [
                                    {"month": 12, "value": 50, "readingType": "01"},
                                    {"month": 12, "value": 40, "readingType": "03"},
                                ],
                            }
                        ],
                    },
                ],
            }
        ]
    }
    rows = parse.reading_history(history)
    assert [(r["device"], r["code"], r["month"], r["value"]) for r in rows] == [
        ("OLD", "ME", 11, 12100),
        ("NEW", "ME", 12, 50),
    ]


def test_contract_price():
    assert parse.contract_price({}) is None
    assert parse.contract_price({"supplierAndDistributionPrice": {"pcs": 10.5}}) is None
    got = parse.contract_price(
        {"accountContractPrice": {"contractualPrice": "0,31", "contractualPriceWithVat": None}}
    )
    assert got == {"without_vat": 0.31}

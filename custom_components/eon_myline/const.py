"""Constants for the E.ON Myline (Romania) integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "eon_myline"
NAME: Final = "E.ON Myline România"
MANUFACTURER: Final = "E.ON Energie România"

# Config entry keys
CONF_CONTRACTS: Final = "contracts"
CONF_TOKEN: Final = "token"
CONF_UPDATE_HOURS: Final = "update_hours"

DEFAULT_UPDATE_HOURS: Final = 6
MIN_UPDATE_HOURS: Final = 1
MAX_UPDATE_HOURS: Final = 24
DEFAULT_SCAN_INTERVAL: Final = timedelta(hours=DEFAULT_UPDATE_HOURS)

# --- Myline API -------------------------------------------------------------
# The Myline mobile app and www.eon.ro/myline talk to the same Azure API
# Management gateway. The values below are the public client identifiers shipped
# inside the official Myline app / web page (not user secrets).
API_BASE: Final = "https://api2.eon.ro"

MOBILE_SUBSCRIPTION_KEY: Final = "e43698af63d84daa9763bbef7918378f"
WEB_SUBSCRIPTION_KEY: Final = "674e9032df9d456fa371e17a4097a5b8"
# The mobile login sends verify = HMAC-MD5(app secret, username).
MOBILE_VERIFY_SECRET: Final = "zrAnQjN0bDjlTsKYmbpexjaBNY6wrCzuIqGWNgqoaJzlLrYiqd"

FLOW_MOBILE: Final = "mobile"
FLOW_WEB: Final = "web"

PATH_LOGIN: Final = {
    FLOW_MOBILE: "/users/v1/userauth/mobile-login",
    FLOW_WEB: "/users/v1/userauth/login",
}
PATH_REFRESH: Final = {
    FLOW_MOBILE: "/users/v1/userauth/mobile-refresh-token",
    FLOW_WEB: "/users/v1/userauth/refresh-token",
}
PATH_MFA_LOGIN: Final = {
    FLOW_MOBILE: "/users/v1/second-factor-auth/mobile-login",
    FLOW_WEB: "/users/v1/second-factor-auth/login",
}
PATH_MFA_RESEND: Final = "/users/v1/second-factor-auth/resend-code"
PATH_USER_DETAILS: Final = "/users/v1/users/user-details"
PATH_CONTRACTS: Final = "/partners/v2/account-contracts/list"
PATH_INVOICES: Final = "/invoices/v1/invoices/list"
PATH_BALANCE: Final = "/invoices/v1/invoices/invoice-balance"
PATH_BALANCE_PROSUM: Final = "/invoices/v1/invoices/invoice-balance-prosum"
PATH_GRAPHIC: Final = "/invoices/v1/invoices/graphic-consumption/{contract}"
PATH_METER_INDEX: Final = "/meterreadings/v1/meter-reading/{contract}/index"
PATH_METER_HISTORY: Final = "/meterreadings/v1/meter-reading/{contract}/history"
PATH_PAYMENTS: Final = "/invoices/v1/payments/payment-list"
PATH_CONTRACT_DETAILS: Final = "/partners/v2/account-contracts/{contract}"

# Pages of the payment list read on each update (newest first).
PAYMENT_PAGES: Final = 3

# Error codes returned in the JSON body by the gateway
CODE_MFA_REQUIRED: Final = "6054"
CODE_INVALID_HEADER: Final = "6075"
CODE_BAD_CREDENTIALS: Final = "6101"

# Refresh the access token this many seconds before it expires.
TOKEN_REFRESH_MARGIN: Final = 300
# Used when the server does not say how long a token lives.
TOKEN_DEFAULT_LIFETIME: Final = 3600

REQUEST_TIMEOUT: Final = 30
REQUEST_RETRIES: Final = 3

# utilityType values seen in contracts
UTILITY_COLLECTIVE: Final = "00"
UTILITY_ELECTRICITY: Final = "01"
UTILITY_GAS: Final = "02"

ATTRIBUTION: Final = "Date furnizate de E.ON Myline"

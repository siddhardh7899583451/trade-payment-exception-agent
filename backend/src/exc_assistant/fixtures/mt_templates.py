"""Simplified synthetic SWIFT MT103 / MT202 text fixture builders."""

from datetime import date
from decimal import Decimal


def build_mt103_text(
    *,
    msg_id: str,
    end_to_end_id: str,
    uetr: str,
    value_date: date,
    currency: str,
    amount: Decimal,
    debtor_name: str,
    creditor_iban: str,
    creditor_name: str,
    creditor_bic: str,
    charge_bearer_mt: str = "SHA",
    created_at_iso: str | None = None,
    remittance_info: str | None = None,
) -> str:
    """Build a simplified MT103 text message with subset tags."""
    yymmdd = value_date.strftime("%y%m%d")
    amt_str = f"{amount:.2f}".replace(".", ",")
    lines = [
        "{1:F01SYNTHBEBBXXX0000000000}{2:I103ALPHDEFFXXXXN}{4:",
        f":20:{msg_id}",
        f":21:{end_to_end_id}",
        f":121:{uetr}",
        f":32A:{yymmdd}{currency}{amt_str}",
        f":50K:{debtor_name}",
        f":57A:{creditor_bic}",
        f":59:/{creditor_iban}",
        creditor_name,
        f":71A:{charge_bearer_mt}",
    ]
    if created_at_iso:
        lines.append(f":13C:{created_at_iso}")
    if remittance_info:
        lines.append(f":70:{remittance_info}")
    lines.append("-}")
    return "\n".join(lines) + "\n"


def build_mt202_text(
    *,
    msg_id: str,
    end_to_end_id: str,
    uetr: str,
    value_date: date,
    currency: str,
    amount: Decimal,
    debtor_bic: str,
    creditor_bic: str,
    charge_bearer_mt: str = "OUR",
    created_at_iso: str | None = None,
) -> str:
    """Build a simplified MT202 bank-to-bank transfer text fixture."""
    yymmdd = value_date.strftime("%y%m%d")
    amt_str = f"{amount:.2f}".replace(".", ",")
    lines = [
        "{1:F01SYNTHBEBBXXX0000000000}{2:I202ALPHDEFFXXXXN}{4:",
        f":20:{msg_id}",
        f":21:{end_to_end_id}",
        f":121:{uetr}",
        f":32A:{yymmdd}{currency}{amt_str}",
        f":52A:{debtor_bic}",
        f":58A:{creditor_bic}",
        f":71A:{charge_bearer_mt}",
    ]
    if created_at_iso:
        lines.append(f":13C:{created_at_iso}")
    lines.append("-}")
    return "\n".join(lines) + "\n"

"""Seeded synthetic reference data generator (counterparties, SSIs, calendar, FX)."""

from datetime import date
from decimal import Decimal

from exc_assistant.engine.validators import build_valid_iban
from exc_assistant.models.reference import (
    Counterparty,
    CutoffRule,
    FxRates,
    ReferenceData,
    SettlementInstruction,
)


def build_reference_data() -> ReferenceData:
    """Return deterministic synthetic reference data with valid IBAN checksums."""
    counterparties = {
        "CP-ALPHA": Counterparty(
            counterparty_id="CP-ALPHA",
            legal_name="Alpha Capital Markets GmbH",
            country="DE",
            bic="ALPHDEFFXXX",
            default_currency="EUR",
            lei="5493001KJTIIGC8Y1R12",
        ),
        "CP-BOREAL": Counterparty(
            counterparty_id="CP-BOREAL",
            legal_name="Boreal Securities Ltd",
            country="GB",
            bic="BOREGB2LXXX",
            default_currency="GBP",
            lei="54930088Q3V7G2K4N590",
        ),
        "CP-CEDAR": Counterparty(
            counterparty_id="CP-CEDAR",
            legal_name="Cedar Clearing SA",
            country="FR",
            bic="CEDRFRPPXXX",
            default_currency="EUR",
            lei="5493003M2L9P1V7X8Z44",
        ),
        "CP-DUNE": Counterparty(
            counterparty_id="CP-DUNE",
            legal_name="Dune Treasury Holdings NV",
            country="NL",
            bic="DUNENL2AXXX",
            default_currency="EUR",
            lei="5493007H6J5K4L3M2N10",
        ),
        "CP-EXPIRED": Counterparty(
            counterparty_id="CP-EXPIRED",
            legal_name="Legacy Counterparty AG",
            country="DE",
            bic="LEGADEFFXXX",
            default_currency="EUR",
            lei="5493009A8B7C6D5E4F32",
        ),
    }

    ssis = (
        SettlementInstruction(
            ssi_id="SSI-ALPHA-EUR-01",
            counterparty_id="CP-ALPHA",
            currency="EUR",
            bic="ALPHDEFFXXX",
            account=build_valid_iban("DE", "370400440532013000"),
            valid_from=date(2025, 1, 1),
            valid_to=date(2028, 12, 31),
        ),
        SettlementInstruction(
            ssi_id="SSI-ALPHA-EUR-EXPIRING",
            counterparty_id="CP-ALPHA",
            currency="USD",
            bic="ALPHDEFFXXX",
            account="US00ALPH1234567890",
            valid_from=date(2025, 1, 1),
            valid_to=date(2026, 10, 8),  # Expires tomorrow relative to 2026-10-07 settlement
        ),
        SettlementInstruction(
            ssi_id="SSI-BOREAL-GBP-01",
            counterparty_id="CP-BOREAL",
            currency="GBP",
            bic="BOREGB2LXXX",
            account=build_valid_iban("GB", "NWBK60161331926819"),
            valid_from=date(2025, 1, 1),
            valid_to=date(2028, 12, 31),
        ),
        SettlementInstruction(
            ssi_id="SSI-CEDAR-EUR-01",
            counterparty_id="CP-CEDAR",
            currency="EUR",
            bic="CEDRFRPPXXX",
            account=build_valid_iban("FR", "20041010050500013M02606"),
            valid_from=date(2025, 1, 1),
            valid_to=date(2028, 12, 31),
        ),
        SettlementInstruction(
            ssi_id="SSI-DUNE-EUR-01",
            counterparty_id="CP-DUNE",
            currency="EUR",
            bic="DUNENL2AXXX",
            account=build_valid_iban("NL", "ABNA0417164300"),
            valid_from=date(2025, 1, 1),
            valid_to=date(2028, 12, 31),
        ),
        # Intentionally expired SSI for missing/expired-SSI escalation cases
        SettlementInstruction(
            ssi_id="SSI-EXPIRED-EUR-01",
            counterparty_id="CP-EXPIRED",
            currency="EUR",
            bic="LEGADEFFXXX",
            account=build_valid_iban("DE", "500105175407324931"),
            valid_from=date(2024, 1, 1),
            valid_to=date(2026, 6, 30),
        ),
    )

    cutoff_rules = {
        "EUR": CutoffRule(
            currency="EUR",
            timezone_name="UTC",
            cutoff_hour=15,
            cutoff_minute=0,
            holidays=(date(2026, 10, 5), date(2026, 12, 25)),
        ),
        "GBP": CutoffRule(
            currency="GBP",
            timezone_name="UTC",
            cutoff_hour=16,
            cutoff_minute=0,
            holidays=(date(2026, 12, 25),),
        ),
        "USD": CutoffRule(
            currency="USD",
            timezone_name="UTC",
            cutoff_hour=17,
            cutoff_minute=0,
            holidays=(date(2026, 10, 12), date(2026, 11, 26)),
        ),
    }

    fx_rates = FxRates(
        as_of=date(2026, 10, 1),
        to_eur={
            "EUR": Decimal("1.00"),
            "GBP": Decimal("1.17"),
            "USD": Decimal("0.92"),
            "CHF": Decimal("1.06"),
        },
    )

    return ReferenceData(
        counterparties=counterparties,
        ssis=ssis,
        cutoff_rules=cutoff_rules,
        fx_rates=fx_rates,
    )

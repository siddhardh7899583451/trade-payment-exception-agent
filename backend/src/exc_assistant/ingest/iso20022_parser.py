"""Canonical ISO 20022 XML parser for pacs.008, pacs.002, camt.056, and pacs.004."""

import hashlib
from datetime import date, datetime
from decimal import Decimal

from lxml import etree

from exc_assistant.ingest.iso20022_validation import (
    Iso20022ValidationError,
    parse_strict_amount,
    validate_namespace,
)
from exc_assistant.ingest.xml_safe import parse_xml_safe
from exc_assistant.models.enums import ChargeBearer, MessageType, PaymentStatus
from exc_assistant.models.payment import PaymentMessage

_NAMESPACES: dict[str, str] = {
    MessageType.PACS_008.value: "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08",
    MessageType.PACS_002.value: "urn:iso:std:iso:20022:tech:xsd:pacs.002.001.10",
    MessageType.CAMT_056.value: "urn:iso:std:iso:20022:tech:xsd:camt.056.001.08",
    MessageType.PACS_004.value: "urn:iso:std:iso:20022:tech:xsd:pacs.004.001.11",
}


def _text(node: etree._Element | None, path: str, ns: dict[str, str]) -> str | None:
    if node is None:
        return None
    val = node.findtext(path, namespaces=ns)
    if val is None:
        return None
    stripped = val.strip()
    return stripped if stripped else None


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _parse_charge_bearer(value: str | None) -> ChargeBearer | None:
    if not value:
        return None
    return ChargeBearer(value) if value in ChargeBearer._value2member_map_ else None


def _parse_amount_element(
    tx: etree._Element | None, path: str, ns: dict[str, str]
) -> tuple[Decimal | None, str | None]:
    amt_el = tx.find(path, ns) if tx is not None else None
    if amt_el is None:
        return None, None
    amount, currency = parse_strict_amount(amt_el.text, amt_el.attrib.get("Ccy"))
    return amount, currency


def parse_iso20022_message(raw_xml: str, msg_type: str, source_id: str = "") -> PaymentMessage:
    """Parse an XSD-validated ISO 20022 XML string into a canonical PaymentMessage."""
    expected_ns = _NAMESPACES.get(msg_type)
    if expected_ns is None:
        raise ValueError(f"Unsupported ISO 20022 message type: {msg_type}")

    root = parse_xml_safe(raw_xml)
    validate_namespace(root, expected_ns)
    raw_sha = hashlib.sha256(raw_xml.encode("utf-8")).hexdigest()

    if msg_type == MessageType.PACS_008.value:
        ns = {"p": expected_ns}
        grp = root.find("p:FIToFICstmrCdtTrf/p:GrpHdr", ns)
        tx = root.find("p:FIToFICstmrCdtTrf/p:CdtTrfTxInf", ns)
        amount, currency = _parse_amount_element(tx, "p:IntrBkSttlmAmt", ns)
        dt_str = _text(tx, "p:IntrBkSttlmDt", ns)
        return PaymentMessage(
            msg_id=_text(grp, "p:MsgId", ns) or "",
            msg_type=MessageType.PACS_008,
            uetr=_text(tx, "p:PmtId/p:UETR", ns) or "",
            end_to_end_id=_text(tx, "p:PmtId/p:EndToEndId", ns) or "",
            amount=amount,
            currency=currency,
            debtor_name=_text(tx, "p:Dbtr/p:Nm", ns),
            creditor_name=_text(tx, "p:Cdtr/p:Nm", ns),
            creditor_iban=_text(tx, "p:CdtrAcct/p:Id/p:IBAN", ns),
            creditor_bic=_text(tx, "p:CdtrAgt/p:FinInstnId/p:BICFI", ns),
            charge_bearer=_parse_charge_bearer(_text(tx, "p:ChrgBr", ns)),
            purpose_code=_text(tx, "p:Purp/p:Cd", ns),
            remittance_info=_text(tx, "p:RmtInf/p:Ustrd", ns),
            value_date=date.fromisoformat(dt_str) if dt_str else None,
            created_at=_parse_iso_dt(_text(grp, "p:CreDtTm", ns)),
            source_id=source_id,
            raw_sha256=raw_sha,
        )

    if msg_type == MessageType.PACS_002.value:
        ns = {"p": expected_ns}
        grp = root.find("p:FIToFIPmtStsRpt/p:GrpHdr", ns)
        tx = root.find("p:FIToFIPmtStsRpt/p:TxInfAndSts", ns)
        status_str = _text(tx, "p:TxSts", ns) or "NONE"
        status = (
            PaymentStatus(status_str)
            if status_str in PaymentStatus._value2member_map_
            else PaymentStatus.NONE
        )
        return PaymentMessage(
            msg_id=_text(grp, "p:MsgId", ns) or "",
            msg_type=MessageType.PACS_002,
            uetr=_text(tx, "p:OrgnlUETR", ns) or "",
            end_to_end_id=_text(tx, "p:OrgnlEndToEndId", ns) or "",
            created_at=_parse_iso_dt(_text(grp, "p:CreDtTm", ns)),
            status=status,
            reject_reason=_text(tx, "p:StsRsnInf/p:Rsn/p:Cd", ns),
            additional_info=_text(tx, "p:StsRsnInf/p:AddtlInf", ns),
            original_msg_id=_text(tx, "p:OrgnlMsgId", ns),
            source_id=source_id,
            raw_sha256=raw_sha,
        )

    if msg_type == MessageType.CAMT_056.value:
        ns = {"p": expected_ns}
        asgn = root.find("p:FIToFIPmtCxlReq/p:Assgnmt", ns)
        tx = root.find("p:FIToFIPmtCxlReq/p:Undrlyg/p:TxInf", ns)
        amount, currency = _parse_amount_element(tx, "p:OrgnlIntrBkSttlmAmt", ns)
        return PaymentMessage(
            msg_id=_text(asgn, "p:Id", ns) or "",
            msg_type=MessageType.CAMT_056,
            uetr=_text(tx, "p:OrgnlUETR", ns) or "",
            end_to_end_id=_text(tx, "p:OrgnlEndToEndId", ns) or "",
            amount=amount,
            currency=currency,
            created_at=_parse_iso_dt(_text(asgn, "p:CreDtTm", ns)),
            reject_reason=_text(tx, "p:CxlRsnInf/p:Rsn/p:Cd", ns),
            additional_info=_text(tx, "p:CxlRsnInf/p:AddtlInf", ns),
            original_msg_id=_text(tx, "p:OrgnlMsgId", ns),
            source_id=source_id,
            raw_sha256=raw_sha,
        )

    if msg_type == MessageType.PACS_004.value:
        ns = {"p": expected_ns}
        grp = root.find("p:PmtRtr/p:GrpHdr", ns)
        tx = root.find("p:PmtRtr/p:TxInf", ns)
        amount, currency = _parse_amount_element(tx, "p:RtrdIntrBkSttlmAmt", ns)
        dt_str = _text(tx, "p:IntrBkSttlmDt", ns)
        orgnl_msg_id = _text(tx, "p:OrgnlGrpInf/p:OrgnlMsgId", ns) or _text(
            tx, "p:OrgnlMsgId", ns
        )
        return PaymentMessage(
            msg_id=_text(grp, "p:MsgId", ns) or "",
            msg_type=MessageType.PACS_004,
            uetr=_text(tx, "p:OrgnlUETR", ns) or "",
            end_to_end_id=_text(tx, "p:OrgnlEndToEndId", ns) or "",
            amount=amount,
            currency=currency,
            debtor_name=_text(tx, "p:Dbtr/p:Nm", ns),
            creditor_name=_text(tx, "p:Cdtr/p:Nm", ns),
            creditor_iban=_text(tx, "p:CdtrAcct/p:Id/p:IBAN", ns),
            creditor_bic=_text(tx, "p:CdtrAgt/p:FinInstnId/p:BICFI", ns),
            value_date=date.fromisoformat(dt_str) if dt_str else None,
            created_at=_parse_iso_dt(_text(grp, "p:CreDtTm", ns)),
            reject_reason=_text(tx, "p:RtrRsnInf/p:Rsn/p:Cd", ns),
            additional_info=_text(tx, "p:RtrRsnInf/p:AddtlInf", ns),
            original_msg_id=orgnl_msg_id,
            source_id=source_id,
            raw_sha256=raw_sha,
        )

    raise Iso20022ValidationError(f"Unsupported ISO 20022 message type: {msg_type}")

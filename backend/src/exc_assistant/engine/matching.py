"""Key matching helpers linking trades<->confirmations and instructions<->messages."""

from exc_assistant.models.enums import MessageType
from exc_assistant.models.payment import PaymentInstruction, PaymentMessage
from exc_assistant.models.trade import Confirmation, Trade


def match_confirmations_for_trade(
    trade: Trade, confirmations: tuple[Confirmation, ...]
) -> list[Confirmation]:
    """Match confirmations to a trade by exact UTI or trade_id."""
    return [c for c in confirmations if c.trade_id == trade.trade_id or c.uti == trade.uti]


def match_outgoing_messages(
    instruction: PaymentInstruction, messages: list[PaymentMessage]
) -> list[PaymentMessage]:
    """Match outgoing initiation messages (pacs.008, MT103, MT202) to an instruction."""
    outgoing_types = {MessageType.PACS_008, MessageType.MT103, MessageType.MT202}
    return [
        m
        for m in messages
        if m.msg_type in outgoing_types
        and (m.uetr == instruction.uetr or m.end_to_end_id == instruction.end_to_end_id)
    ]


def match_status_reports(
    instruction: PaymentInstruction, messages: list[PaymentMessage]
) -> list[PaymentMessage]:
    """Match pacs.002 status reports to an instruction."""
    return [
        m
        for m in messages
        if m.msg_type == MessageType.PACS_002
        and (m.uetr == instruction.uetr or m.end_to_end_id == instruction.end_to_end_id)
    ]

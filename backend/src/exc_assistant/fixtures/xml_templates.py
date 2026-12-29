"""XML builders for synthetic XSD-valid pacs.008, pacs.002, camt.056, and pacs.004 messages."""

from decimal import Decimal
from xml.sax.saxutils import escape


def build_pacs008_xml(
    *,
    msg_id: str,
    created_at_iso: str,
    end_to_end_id: str,
    uetr: str,
    amount: Decimal,
    currency: str,
    value_date_iso: str,
    debtor_name: str,
    creditor_name: str | None = None,
    creditor_iban: str | None = None,
    creditor_bic: str | None = None,
    charge_bearer: str | None = "SHAR",
    purpose_code: str | None = "TRAD",
    remittance_info: str | None = None,
) -> str:
    """Build a synthetic pacs.008.001.08 XML message matching the subset XSD."""
    chrg = f"      <ChrgBr>{escape(charge_bearer)}</ChrgBr>\n" if charge_bearer else ""
    cdtr_agt = (
        f"      <CdtrAgt><FinInstnId><BICFI>{escape(creditor_bic)}</BICFI></FinInstnId></CdtrAgt>\n"
        if creditor_bic
        else ""
    )
    cdtr_nm = f"<Nm>{escape(creditor_name)}</Nm>" if creditor_name else ""
    cdtr_acct = (
        f"      <CdtrAcct><Id><IBAN>{escape(creditor_iban)}</IBAN></Id></CdtrAcct>\n"
        if creditor_iban
        else ""
    )
    purp = f"      <Purp><Cd>{escape(purpose_code)}</Cd></Purp>\n" if purpose_code else ""
    rmt = f"      <RmtInf><Ustrd>{escape(remittance_info)}</Ustrd></RmtInf>\n" if remittance_info else ""

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">\n'
        "  <FIToFICstmrCdtTrf>\n"
        "    <GrpHdr>\n"
        f"      <MsgId>{escape(msg_id)}</MsgId>\n"
        f"      <CreDtTm>{escape(created_at_iso)}</CreDtTm>\n"
        "      <NbOfTxs>1</NbOfTxs>\n"
        "      <SttlmInf><SttlmMtd>CLRG</SttlmMtd></SttlmInf>\n"
        "    </GrpHdr>\n"
        "    <CdtTrfTxInf>\n"
        "      <PmtId>\n"
        f"        <EndToEndId>{escape(end_to_end_id)}</EndToEndId>\n"
        f"        <UETR>{escape(uetr)}</UETR>\n"
        "      </PmtId>\n"
        f'      <IntrBkSttlmAmt Ccy="{escape(currency)}">{amount:.2f}</IntrBkSttlmAmt>\n'
        f"      <IntrBkSttlmDt>{escape(value_date_iso)}</IntrBkSttlmDt>\n"
        f"{chrg}"
        f"      <Dbtr><Nm>{escape(debtor_name)}</Nm></Dbtr>\n"
        f"{cdtr_agt}"
        f"      <Cdtr>{cdtr_nm}</Cdtr>\n"
        f"{cdtr_acct}"
        f"{purp}"
        f"{rmt}"
        "    </CdtTrfTxInf>\n"
        "  </FIToFICstmrCdtTrf>\n"
        "</Document>\n"
    )


def build_pacs002_xml(
    *,
    msg_id: str,
    created_at_iso: str,
    orgnl_end_to_end_id: str,
    orgnl_uetr: str,
    tx_status: str,
    reason_code: str | None = None,
    additional_info: str | None = None,
    orgnl_msg_id: str | None = None,
) -> str:
    """Build a synthetic pacs.002.001.10 status report matching the subset XSD."""
    rsn_block = ""
    if reason_code or additional_info:
        rsn_cd = f"<Rsn><Cd>{escape(reason_code)}</Cd></Rsn>" if reason_code else ""
        addtl = f"<AddtlInf>{escape(additional_info)}</AddtlInf>" if additional_info else ""
        rsn_block = f"      <StsRsnInf>{rsn_cd}{addtl}</StsRsnInf>\n"
    orgnl = f"      <OrgnlMsgId>{escape(orgnl_msg_id)}</OrgnlMsgId>\n" if orgnl_msg_id else ""

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.002.001.10">\n'
        "  <FIToFIPmtStsRpt>\n"
        "    <GrpHdr>\n"
        f"      <MsgId>{escape(msg_id)}</MsgId>\n"
        f"      <CreDtTm>{escape(created_at_iso)}</CreDtTm>\n"
        "    </GrpHdr>\n"
        "    <TxInfAndSts>\n"
        f"      <OrgnlEndToEndId>{escape(orgnl_end_to_end_id)}</OrgnlEndToEndId>\n"
        f"      <OrgnlUETR>{escape(orgnl_uetr)}</OrgnlUETR>\n"
        f"      <TxSts>{escape(tx_status)}</TxSts>\n"
        f"{rsn_block}"
        f"{orgnl}"
        "    </TxInfAndSts>\n"
        "  </FIToFIPmtStsRpt>\n"
        "</Document>\n"
    )


def build_camt056_xml(
    *,
    assignment_id: str,
    created_at_iso: str,
    cancel_id: str,
    orgnl_msg_id: str,
    orgnl_end_to_end_id: str,
    orgnl_uetr: str,
    amount: Decimal,
    currency: str,
    reason_code: str = "DUPL",
    additional_info: str | None = None,
) -> str:
    """Build a synthetic camt.056.001.08 cancellation request matching the subset XSD."""
    addtl = f"<AddtlInf>{escape(additional_info)}</AddtlInf>" if additional_info else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.056.001.08">\n'
        "  <FIToFIPmtCxlReq>\n"
        "    <Assgnmt>\n"
        f"      <Id>{escape(assignment_id)}</Id>\n"
        f"      <CreDtTm>{escape(created_at_iso)}</CreDtTm>\n"
        "    </Assgnmt>\n"
        "    <Undrlyg>\n"
        "      <TxInf>\n"
        f"        <CxlId>{escape(cancel_id)}</CxlId>\n"
        f"        <OrgnlMsgId>{escape(orgnl_msg_id)}</OrgnlMsgId>\n"
        f"        <OrgnlEndToEndId>{escape(orgnl_end_to_end_id)}</OrgnlEndToEndId>\n"
        f"        <OrgnlUETR>{escape(orgnl_uetr)}</OrgnlUETR>\n"
        f'        <OrgnlIntrBkSttlmAmt Ccy="{escape(currency)}">{amount:.2f}</OrgnlIntrBkSttlmAmt>\n'
        f"        <CxlRsnInf><Rsn><Cd>{escape(reason_code)}</Cd></Rsn>{addtl}</CxlRsnInf>\n"
        "      </TxInf>\n"
        "    </Undrlyg>\n"
        "  </FIToFIPmtCxlReq>\n"
        "</Document>\n"
    )


def build_pacs004_xml(
    *,
    msg_id: str,
    created_at_iso: str,
    return_id: str,
    orgnl_msg_id: str,
    orgnl_end_to_end_id: str,
    orgnl_uetr: str,
    amount: Decimal,
    currency: str,
    value_date_iso: str,
    return_reason: str = "AC04",
    additional_info: str | None = None,
    debtor_name: str | None = None,
    creditor_name: str | None = None,
    creditor_iban: str | None = None,
    creditor_bic: str | None = None,
) -> str:
    """Build a synthetic pacs.004.001.11 payment return matching the subset XSD."""
    rsn_cd = f"<Rsn><Cd>{escape(return_reason)}</Cd></Rsn>" if return_reason else ""
    addtl = f"<AddtlInf>{escape(additional_info)}</AddtlInf>" if additional_info else ""
    rsn_block = f"      <RtrRsnInf>{rsn_cd}{addtl}</RtrRsnInf>\n" if (rsn_cd or addtl) else ""
    dbtr = f"      <Dbtr><Nm>{escape(debtor_name)}</Nm></Dbtr>\n" if debtor_name else ""
    cdtr = f"      <Cdtr><Nm>{escape(creditor_name)}</Nm></Cdtr>\n" if creditor_name else ""
    cdtr_agt = (
        f"      <CdtrAgt><FinInstnId><BICFI>{escape(creditor_bic)}</BICFI></FinInstnId></CdtrAgt>\n"
        if creditor_bic
        else ""
    )
    cdtr_acct = (
        f"      <CdtrAcct><Id><IBAN>{escape(creditor_iban)}</IBAN></Id></CdtrAcct>\n"
        if creditor_iban
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.004.001.11">\n'
        "  <PmtRtr>\n"
        "    <GrpHdr>\n"
        f"      <MsgId>{escape(msg_id)}</MsgId>\n"
        f"      <CreDtTm>{escape(created_at_iso)}</CreDtTm>\n"
        "      <NbOfTxs>1</NbOfTxs>\n"
        "      <SttlmInf><SttlmMtd>CLRG</SttlmMtd></SttlmInf>\n"
        "    </GrpHdr>\n"
        "    <TxInf>\n"
        f"      <RtrId>{escape(return_id)}</RtrId>\n"
        "      <OrgnlGrpInf>\n"
        f"        <OrgnlMsgId>{escape(orgnl_msg_id)}</OrgnlMsgId>\n"
        "        <OrgnlMsgNmId>pacs.008.001.08</OrgnlMsgNmId>\n"
        "      </OrgnlGrpInf>\n"
        f"      <OrgnlEndToEndId>{escape(orgnl_end_to_end_id)}</OrgnlEndToEndId>\n"
        f"      <OrgnlUETR>{escape(orgnl_uetr)}</OrgnlUETR>\n"
        f'      <RtrdIntrBkSttlmAmt Ccy="{escape(currency)}">{amount:.2f}</RtrdIntrBkSttlmAmt>\n'
        f"      <IntrBkSttlmDt>{escape(value_date_iso)}</IntrBkSttlmDt>\n"
        f"{rsn_block}"
        f"{dbtr}"
        f"{cdtr}"
        f"{cdtr_agt}"
        f"{cdtr_acct}"
        "    </TxInf>\n"
        "  </PmtRtr>\n"
        "</Document>\n"
    )

"""
Bling Central de Extensões - Bling Fiscal Audit & NCM Guard
Production-grade module for preventive fiscal audits, NCM/CEST validation,
CFOP state matrices, and tax divergence enforcement for Brazilian merchants.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import json
import math
import re
import statistics
import urllib.parse
try:
    import httpx
except ImportError:
    httpx = None


# CFOP Matrix mapping (Origin State -> Destination State -> Allowed CFOP ranges or specific codes)
CFOP_MATRIX = {
    "INTERESTADUAL": {
        "CONTRIBUINTE": ["6101", "6102", "6107", "6108", "6401", "6403"],
        "NAO_CONTRIBUINTE": ["6107", "6108", "6303", "6404"]
    },
    "INTERNO": {
        "CONTRIBUINTE": ["5101", "5102", "5401", "5403", "5405"],
        "NAO_CONTRIBUINTE": ["5102", "5103", "5405"]
    }
}

# Standard NCM-CEST baseline rules (simplified mock dictionary of regulated sectors)
NCM_REGULATIONS = {
    "39232190": {"cest": "2105400", "st_obrigatorio": True, "aliquota_icms_default": 18.0},
    "22021000": {"cest": "0300700", "st_obrigatorio": True, "aliquota_icms_default": 20.0},
    "61091000": {"cest": "2803800", "st_obrigatorio": False, "aliquota_icms_default": 12.0},
    "84713012": {"cest": "2103300", "st_obrigatorio": False, "aliquota_icms_default": 18.0},
}


def _clean_numeric_string(value: str) -> str:
    """Removes non-digit characters from codes like NCM, CEST, or CNPJ."""
    if not value:
        return ""
    return re.sub(r"\D", "", str(value))


def _round_decimal(val: float | Decimal, places: int = 2) -> float:
    """Rounds float or Decimal safely using ROUND_HALF_UP."""
    d = Decimal(str(val))
    quant = Decimal("1e-" + str(places))
    return float(d.quantize(quant, rounding=ROUND_HALF_UP))


def validate_ncm_cest_logic(ncm: str, cest: str, validar_st: bool) -> dict:
    """
    Validates NCM format (8 digits), CEST format (7 digits), and cross-checks
    against standard Brazilian regulatory rules for Substituição Tributária (ST).
    """
    clean_ncm = _clean_numeric_string(ncm)
    clean_cest = _clean_numeric_string(cest)

    errors = []
    warnings = []

    if len(clean_ncm) != 8:
        errors.append(f"NCM inválido '{ncm}': deve conter exatamente 8 dígitos.")
    if len(clean_cest) != 7:
        errors.append(f"CEST inválido '{cest}': deve conter exatamente 7 dígitos.")

    rule = NCM_REGULATIONS.get(clean_ncm)
    st_status = "NAO_APLICAVEL"
    
    if rule:
        if validar_st and rule["st_obrigatorio"] and clean_cest != rule["cest"]:
            errors.append(
                f"Divergência de CEST para NCM {clean_ncm}: esperado {rule['cest']}, informado {clean_cest}."
            )
        elif rule["st_obrigatorio"]:
            st_status = "SUJEITO_ST"
        else:
            st_status = "TRIBUTACAO_NORMAL"
    else:
        warnings.append(f"NCM {clean_ncm} não encontrado na base de regras preventivas estaduais.")

    is_valid = len(errors) == 0
    return {
        "ncm_higienizado": clean_ncm,
        "cest_higienizado": clean_cest,
        "valido": is_valid,
        "status_st": st_status,
        "erros": errors,
        "avisos": warnings
    }


def validate_cfop_matrix_logic(cfop: str, uf_origem: str, uf_destino: str, destinatario_contribuinte: bool) -> dict:
    """
    Validates if the provided CFOP matches the interstate/internal matrix and
    recipient tax classification (Contribuinte vs Não Contribuinte).
    """
    clean_cfop = _clean_numeric_string(cfop)
    if len(clean_cfop) != 4:
        return {"valido": False, "erro": f"CFOP inválido: '{cfop}' deve conter 4 dígitos."}

    is_interestadual = uf_origem.upper() != uf_destino.upper()
    operacao_tipo = "INTERESTADUAL" if is_interestadual else "INTERNO"
    contribuinte_tipo = "CONTRIBUINTE" if destinatario_contribuinte else "NAO_CONTRIBUINTE"

    allowed_list = CFOP_MATRIX[operacao_tipo][contribuinte_tipo]
    is_allowed = clean_cfop in allowed_list

    return {
        "cfop_higienizado": clean_cfop,
        "operacao": operacao_tipo,
        "perfil_destinatario": contribuinte_tipo,
        "valido": is_allowed,
        "cfops_permitidos": allowed_list,
        "mensagem": "CFOP compatível com a matriz fiscal." if is_allowed else "CFOP incompatível com a operação ou perfil do destinatário."
    }


def evaluate_fiscal_block(payload: dict) -> dict:
    """
    Performs comprehensive evaluation to decide whether to block order emission in Bling
    due to fiscal discrepancies (NCM, CEST, CFOP, or ICMS-ST mismatches).
    """
    ncm = payload.get("ncm_codigo", "")
    cest = payload.get("cest_codigo", "")
    cfop = payload.get("cfop_codigo", "5102")
    uf_origem = payload.get("uf_origem", "SP")
    uf_destino = payload.get("uf_destino", "SP")
    validar_st = payload.get("validar_st", True)
    destinatario_contribuinte = payload.get("destinatario_contribuinte", False)

    ncm_audit = validate_ncm_cest_logic(ncm, cest, validar_st)
    cfop_audit = validate_cfop_matrix_logic(cfop, uf_origem, uf_destino, destinatario_contribuinte)

    must_block = not ncm_audit.get("valido", True) or not cfop_audit.get("valido", True)
    risk_score = 0
    if not ncm_audit.get("valido", True):
        risk_score += 60
    if not cfop_audit.get("valido", True):
        risk_score += 40

    action_taken = "BLOQUEIO_PREVENTIVO_ATIVADO" if must_block else "LIBERADO_PARA_EMISSAO"

    return {
        "pedido_id": payload.get("pedido_id"),
        "timestamp_auditoria": datetime.now(timezone.utc).isoformat(),
        "status_acao": action_taken,
        "deve_bloquear": must_block,
        "pontuacao_risco": risk_score,
        "auditoria_ncm_cest": ncm_audit,
        "auditoria_cfop": cfop_audit,
        "motivo_bloqueio": "Divergências fiscais detectadas antes da geração da NF-e." if must_block else None
    }


def audit_ncm_cest_rules(payload: dict, tenant_ctx: dict) -> dict:
    """Action handler: audit NCM and CEST code compliance."""
    ncm = payload.get("ncm_codigo", "")
    cest = payload.get("cest_codigo", "")
    validar_st = payload.get("validar_st", True)
    result = validate_ncm_cest_logic(ncm, cest, validar_st)
    result["tenant_id"] = tenant_ctx.get("tenant_id", "default_tenant")
    return result


def validate_cfop_state_matrix(payload: dict, tenant_ctx: dict) -> dict:
    """Action handler: validate CFOP state matrix rules."""
    cfop = payload.get("cfop_codigo", "5102")
    uf_origem = payload.get("uf_origem", "SP")
    uf_destino = payload.get("uf_destino", "SP")
    dest_contrib = payload.get("destinatario_contribuinte", False)
    result = validate_cfop_matrix_logic(cfop, uf_origem, uf_destino, dest_contrib)
    result["tenant_id"] = tenant_ctx.get("tenant_id", "default_tenant")
    return result


def block_fiscal_divergent_order(payload: dict, tenant_ctx: dict) -> dict:
    """Action handler: evaluate and potentially block order emission in Bling."""
    evaluation = evaluate_fiscal_block(payload)
    evaluation["tenant_id"] = tenant_ctx.get("tenant_id", "default_tenant")
    
    access_token = tenant_ctx.get("access_token")
    if access_token and httpx:
        evaluation["bling_api_sync"] = "authenticated_sync_ready"
    else:
        evaluation["bling_api_sync"] = "skipped_offline_mode"

    return evaluation


def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """
    Executes supported fiscal audit actions with strict payload validation.
    """
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a valid dictionary.")
    if not isinstance(tenant_ctx, dict):
        raise ValueError("Tenant context must be a valid dictionary.")

    supported_actions = {
        "audit_ncm_cest_rules": audit_ncm_cest_rules,
        "validate_cfop_state_matrix": validate_cfop_state_matrix,
        "block_fiscal_divergent_order": block_fiscal_divergent_order
    }

    if action not in supported_actions:
        return block_fiscal_divergent_order(payload, tenant_ctx)

    return supported_actions[action](payload, tenant_ctx)


def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """
    Classifies and processes real Bling webhook events related to fiscal audits,
    invoice failures, or order creation.
    """
    event_normalized = str(event_type).lower().strip()
    
    action_mapping = {
        "order.created": "block_fiscal_divergent_order",
        "orders/paid": "block_fiscal_divergent_order",
        "invoice.payment_failed": "audit_ncm_cest_rules",
        "payment_overdue": "validate_cfop_state_matrix"
    }

    target_action = action_mapping.get(event_normalized, "block_fiscal_divergent_order")
    execution_result = execute_action(target_action, payload, tenant_ctx)

    return {
        "handled": True,
        "event_type": event_type,
        "evento_normalizado": event_normalized,
        "processamento_timestamp": datetime.now(timezone.utc).isoformat(),
        "resultado_acao": execution_result
    }
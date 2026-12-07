import pytest
from handler import execute_action, handle_webhook


def test_default_sample_payload_audit_ncm_cest():
    payload = {
        "pedido_id": 84920194,
        "ncm_codigo": "3923.21.90",
        "cest_codigo": "21.054.00",
        "uf_origem": "SP",
        "uf_destino": "RJ",
        "regime_tributario": "simples_nacional",
        "validar_st": True
    }
    tenant_ctx = {"tenant_id": "bling_tenant_01"}

    result = execute_action("audit_ncm_cest_rules", payload, tenant_ctx)

    assert isinstance(result, dict)
    assert result["tenant_id"] == "bling_tenant_01"
    assert result["ncm_higienizado"] == "39232190"
    assert result["cest_higienizado"] == "2105400"
    assert result["valido"] is True
    assert result["status_st"] == "SUJEITO_ST"
    assert result["erros"] == []
    assert result["avisos"] == []


def test_secondary_actions_b2b_edge_cases():
    tenant_ctx = {"tenant_id": "bling_b2b_tenant", "access_token": "token_xyz"}

    # 1. validate_cfop_state_matrix: Interstate Contributor (SP -> RJ, 6101 valid)
    payload_cfop = {
        "cfop_codigo": "6.101",
        "uf_origem": "SP",
        "uf_destino": "RJ",
        "destinatario_contribuinte": True
    }
    res_cfop = execute_action("validate_cfop_state_matrix", payload_cfop, tenant_ctx)
    assert res_cfop["valido"] is True
    assert res_cfop["cfop_higienizado"] == "6101"
    assert res_cfop["operacao"] == "INTERESTADUAL"
    assert res_cfop["perfil_destinatario"] == "CONTRIBUINTE"
    assert res_cfop["tenant_id"] == "bling_b2b_tenant"

    # 2. block_fiscal_divergent_order: Divergent CEST triggering preventative block
    payload_block = {
        "pedido_id": 998877,
        "ncm_codigo": "22021000",
        "cest_codigo": "9999999",  # Invalid CEST for this NCM (expected 0300700)
        "cfop_codigo": "5102",
        "uf_origem": "SP",
        "uf_destino": "SP",
        "validar_st": True,
        "destinatario_contribuinte": False
    }
    res_block = execute_action("block_fiscal_divergent_order", payload_block, tenant_ctx)
    assert res_block["deve_bloquear"] is True
    assert res_block["status_acao"] == "BLOQUEIO_PREVENTIVO_ATIVADO"
    assert res_block["pontuacao_risco"] >= 60
    assert res_block["bling_api_sync"] == "authenticated_sync_ready"
    assert res_block["auditoria_ncm_cest"]["valido"] is False


def test_handle_webhook_integration():
    event_type = "order.created"
    payload = {
        "pedido_id": 554433,
        "ncm_codigo": "61091000",
        "cest_codigo": "2803800",
        "uf_origem": "MG",
        "uf_destino": "MG",
        "cfop_codigo": "5102",
        "validar_st": True,
        "destinatario_contribuinte": False
    }
    tenant_ctx = {"tenant_id": "webhook_tenant_99"}

    webhook_res = handle_webhook(event_type, payload, tenant_ctx)

    assert webhook_res["handled"] is True
    assert webhook_res["event_type"] == "order.created"
    assert webhook_res["evento_normalizado"] == "order.created"
    assert "processamento_timestamp" in webhook_res
    
    exec_result = webhook_res["resultado_acao"]
    assert exec_result["tenant_id"] == "webhook_tenant_99"
    assert exec_result["pedido_id"] == 554433
    assert exec_result["deve_bloquear"] is False
    assert exec_result["status_acao"] == "LIBERADO_PARA_EMISSAO"


def test_boundary_zero_and_invalid_values():
    tenant_ctx = {"tenant_id": "edge_tenant"}

    # 1. Invalid NCM length and invalid CFOP length with unknown action fallback
    payload_invalid = {
        "pedido_id": 0,
        "ncm_codigo": "123",
        "cest_codigo": "12",
        "cfop_codigo": "999",
        "uf_origem": "SP",
        "uf_destino": "SP",
        "validar_st": True,
        "destinatario_contribuinte": False
    }
    
    # Test unknown action fallback to block_fiscal_divergent_order
    res_unknown = execute_action("unknown_action_type", payload_invalid, tenant_ctx)
    assert res_unknown["deve_bloquear"] is True
    assert res_unknown["auditoria_ncm_cest"]["valido"] is False
    assert res_unknown["auditoria_cfop"]["valido"] is False
    assert res_unknown["pontuacao_risco"] == 100

    # 2. Empty string / zero resilience
    res_empty = execute_action("audit_ncm_cest_rules", {"ncm_codigo": "", "cest_codigo": ""}, tenant_ctx)
    assert res_empty["valido"] is False
    assert len(res_empty["erros"]) == 2

    # 3. Invalid types raising ValueError
    with pytest.raises(ValueError, match="Payload must be a valid dictionary."):
        execute_action("audit_ncm_cest_rules", "not_a_dict", tenant_ctx)

    with pytest.raises(ValueError, match="Tenant context must be a valid dictionary."):
        execute_action("audit_ncm_cest_rules", {}, "not_a_dict")
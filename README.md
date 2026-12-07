# Bling Fiscal Audit & NCM Guard (BLING)

Audita preventivamente NCM, CEST, CFOP e alíquotas de ICMS/ST em pedidos do Bling antes da emissão da NF-e, bloqueando divergências tributárias e evitando multas da SEFAZ.

- **Live Cloud Console & OAuth Install:** https://www.cronorio.com.br/platform-hub/apps/bling/bling-fiscal-audit-ncm-guard
- **REST Execution Endpoint:** `https://www.cronorio.com.br/platform-hub/api/bling/bling-fiscal-audit-ncm-guard/execute`
- **Webhook Receiver:** `https://www.cronorio.com.br/platform-hub/webhooks/bling/bling-fiscal-audit-ncm-guard`
- **Commercial License (Stripe / PIX):** https://www.cronorio.com.br/venture-studio/apps/bling-fiscal-audit-ncm-guard/checkout.php?plan=Pro&amount=79

## Run Tests Locally
```bash
pytest test_handler.py -v
```

"""API scaffold tests: agent creation, billing estimate, and wallet settlement."""

from decimal import Decimal

from fastapi.testclient import TestClient

from konverse_api.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_create_and_list_agent():
    cfg = {
        "agent_id": "agent_x",
        "name": "Support Bot",
        "system_prompt": "Be helpful.",
        "telephony": {"provider": "twilio"},
        "stt": {"provider": "deepgram"},
        "llm": {"provider": "openai"},
        "tts": {"provider": "cartesia"},
    }
    r = client.post("/v1/agents", json={"tenant_id": "t1", "name": "Support Bot", "config": cfg})
    assert r.status_code == 200, r.text
    agent_id = r.json()["id"]
    assert agent_id.startswith("agent_")

    listed = client.get("/v1/agents", params={"tenant_id": "t1"}).json()
    assert any(a["id"] == agent_id for a in listed)


def test_billing_estimate_and_settle():
    body = {
        "tenant_id": "t1",
        "call_id": "call_1",
        "duration_seconds": 120,
        "components": [
            {"layer": "telephony", "provider": "twilio", "cost_usd": "0.017"},
            {"layer": "stt", "provider": "deepgram", "cost_usd": "0.0086"},
            {"layer": "llm", "provider": "openai", "cost_usd": "0.004"},
            {"layer": "tts", "provider": "cartesia", "cost_usd": "0.006"},
        ],
        "markup_multiplier": "1.5",
        "platform_overhead_per_min": "0.01",
    }
    est = client.post("/v1/billing/estimate", json=body).json()
    # raw = 0.0356, overhead = 0.02 (2 min), price = (0.0356+0.02)*1.5 = 0.0834
    assert Decimal(est["raw_cost_usd"]) == Decimal("0.0356")
    assert Decimal(est["customer_price_usd"]) == Decimal("0.0834")
    assert Decimal(est["margin_usd"]) == Decimal("0.0478")

    client.post("/v1/billing/wallet/t1/add-funds", json={"amount": "10"})
    entry = client.post("/v1/billing/settle", json=body).json()
    assert Decimal(entry["customer_price_usd"]) == Decimal("0.0834")
    wallet = client.get("/v1/billing/wallet/t1").json()
    assert Decimal(wallet["balance"]) == Decimal("9.9166")

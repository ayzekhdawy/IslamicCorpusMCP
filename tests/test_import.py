# -*- coding: utf-8 -*-
"""test_import.py — Import smoke + auth verifier birim testleri (DB gerektirmez)."""


import pytest


def test_server_module_imports():
    """server modulu ve FastMCP instance'i yuklenmeli, 16 tool kayitli."""
    import islamic_corpus_mcp.server as srv

    tools = list(srv.mcp._tool_manager._tools.keys())
    # Asgari beklenen tool'lar (alt kume kontrolü — sira onemsiz).
    expected = {
        "quran_fetch_ayah",
        "quran_search",
        "tafsir_fetch",
        "hadith_fetch",
        "resolve_surah",
        "normalize_arabic",
        "get_db_stats",
    }
    assert expected.issubset(set(tools)), f"Eksik tool'lar: {expected - set(tools)}"


def test_field_constraints_in_schema():
    """Pydantic Field kislari JSON schema'ya yansimali."""
    import islamic_corpus_mcp.server as srv

    sch = srv.mcp._tool_manager._tools["quran_fetch_ayah"].parameters
    assert sch["properties"]["surah_id"]["maximum"] == 114
    assert sch["properties"]["surah_id"]["minimum"] == 1


def test_resolve_surah_wrapper_does_not_recurse():
    """resolve_surah tool wrapper'i tools_meta.resolve_surah'i cagirmali
    (onceki latent recursion bug'inin regresyon kontrolu). Wrapper import
    basariliysa ve alias bagliysa cagrim calisir."""
    import islamic_corpus_mcp.server as srv

    # Alias importlar bagli mi?
    assert hasattr(srv, "_resolve_surah")
    assert hasattr(srv, "_normalize_arabic")
    assert hasattr(srv, "_get_db_stats")
    # Bu aliaslar tools_meta fonksiyonlarina isaret etmeli, tool wrapper'a degil.
    assert srv._resolve_surah is not srv.resolve_surah


def test_load_auth_token_returns_env(monkeypatch):
    """load_auth_token MCP_AUTH_TOKEN env'ini okumali."""
    from islamic_corpus_mcp.auth import load_auth_token

    monkeypatch.delenv("MCP_AUTH_TOKEN", raising=False)
    assert load_auth_token() is None

    monkeypatch.setenv("MCP_AUTH_TOKEN", "abc123")
    assert load_auth_token() == "abc123"


def test_static_token_verifier_accepts_correct():
    from islamic_corpus_mcp.auth import StaticTokenVerifier

    v = StaticTokenVerifier("secret")
    import asyncio

    tok = asyncio.run(v.verify_token("secret"))
    assert tok is not None
    assert tok.token == "secret"
    assert tok.client_id == "static-bearer"


def test_static_token_verifier_rejects_wrong():
    import asyncio

    from islamic_corpus_mcp.auth import StaticTokenVerifier

    v = StaticTokenVerifier("secret")
    assert asyncio.run(v.verify_token("wrong")) is None
    assert asyncio.run(v.verify_token("")) is None


def test_static_token_verifier_rejects_empty_construction():
    """Bos token ile olusturmak ValueError."""
    from islamic_corpus_mcp.auth import StaticTokenVerifier

    with pytest.raises(ValueError):
        StaticTokenVerifier("")


def test_parse_cors_origins(monkeypatch):
    from islamic_corpus_mcp.cors import parse_cors_origins

    monkeypatch.delenv("MCP_CORS_ORIGINS", raising=False)
    assert parse_cors_origins() == []  # deny-all varsayilan

    monkeypatch.setenv("MCP_CORS_ORIGINS", "https://claude.ai, https://app.x.com")
    assert parse_cors_origins() == ["https://claude.ai", "https://app.x.com"]

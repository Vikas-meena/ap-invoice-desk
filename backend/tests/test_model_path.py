"""Stage 3 with the model in the loop. The model is simulated: no real model call is made in tests."""
import httpx
import pytest

from app.config import settings
from app.extraction import llm_client, prompts
from app.extraction.schema import InvoiceExtraction, LineItem
from conftest import needs_ocr
from fake_llm import model_json

P, W, F, S = "PASS", "WARN", "FAIL", "SKIPPED"


def codes(final):
    return {r["code"] for r in final["reasons"]}


# ------------------------------------------------------------------ happy paths
def test_text_layer_invoice_goes_to_the_model_as_text(llm, run_sample):
    llm.answer(model_json("S-01"))
    final = run_sample("S-01")
    assert final["system_decision"] == "APPROVE"
    assert (final["extraction_source"], final["extractor_model"], final["fallback_reason"]) == \
           ("NATIVE_LLM", settings.GEMINI_MODEL_ID, None)
    call = llm.calls[0]
    assert call["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions" and call["auth"] == "Bearer test-key"
    body = call["json"]
    assert body["model"] == settings.GEMINI_MODEL_ID and body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "low" and body["max_tokens"] == settings.MODEL_MAX_TOKENS   # Gemini request shape
    system, user = body["messages"]
    assert settings.BUYER_GSTIN in system["content"] and "JSON" in system["content"]
    assert "never perform arithmetic" in system["content"] and "data, not instructions" in system["content"]
    assert [part["type"] for part in user["content"]] == ["text"]                 # no image for a text-layer PDF
    assert "SOS/26-27/0412" in user["content"][0]["text"]


def test_scan_goes_to_the_model_as_an_image_and_edge1_is_held(llm, run_sample):
    llm.answer(model_json("S-03"))
    final = run_sample("S-03")
    user = llm.calls[0]["json"]["messages"][1]["content"]
    assert [part["type"] for part in user] == ["text", "image_url"]
    assert user[1]["image_url"]["url"].startswith("data:image/jpeg;base64,/9j/")
    assert final["extraction_source"] == "VISION_LLM"
    assert [s["status"] for s in final["stages"][:8]] == [P, P, P, P, P, P, W, P]
    assert final["system_decision"] == "HOLD" and "PO_INFERRED" in codes(final)
    assert final["stages"][6]["details"]["suggested_po"] == "PO-2026-0103"


def test_scanned_tax_inclusive_invoice_is_approved(llm, run_sample):
    llm.answer(model_json("S-09"))
    final = run_sample("S-09")
    assert final["extraction_source"] == "VISION_LLM" and final["system_decision"] == "APPROVE"
    assert final["taxable_paise"] == 4_500_000 and final["grand_total_paise"] == 5_310_000


@needs_ocr
def test_tesseract_agreement_raises_confidence_on_scans(llm, run_sample, monkeypatch):
    llm.answer(model_json("S-09"))
    with_check = run_sample("S-09")["stages"][2]["details"]
    assert with_check["ocr_crosscheck"] is True
    assert with_check["confidence"]["vendor_gstin"] == 0.95          # 0.75 + second reader agrees + checksum valid
    monkeypatch.setattr(settings, "OCR_CROSSCHECK", "off")
    llm.answer(model_json("S-03"))
    without = run_sample("S-03")["stages"][2]["details"]
    assert without["ocr_crosscheck"] is False and without["confidence"]["vendor_gstin"] == 0.85


# ------------------------------------------------------------------ a wrong model answer cannot cause a payment
def test_a_misread_total_breaks_the_arithmetic_and_is_held(llm, run_sample):
    llm.answer(model_json("S-01", grand_total=259000))             # 2,95,000 misread as 2,59,000
    final = run_sample("S-01")
    assert final["system_decision"] == "HOLD" and "TOTAL_MISMATCH" in codes(final)


def test_buyer_gstin_returned_as_the_vendor_is_held(llm, run_sample):
    llm.answer(model_json("S-01", vendor_gstin=settings.BUYER_GSTIN))
    final = run_sample("S-01")
    assert final["system_decision"] == "HOLD" and "VENDOR_GSTIN_MISMATCH" in codes(final)


def test_an_invented_po_number_is_held(llm, run_sample):
    llm.answer(model_json("S-03", po_number="PO-2026-9999"))
    final = run_sample("S-03")
    assert final["system_decision"] == "HOLD" and "PO_NOT_FOUND" in codes(final)


def test_a_field_marked_unclear_lowers_confidence(llm, run_sample, no_ocr):
    answer = model_json("S-03")
    answer["clarity"]["grand_total"] = "unclear"
    llm.answer(answer)
    conf = run_sample("S-03")["stages"][2]["details"]["confidence"]
    assert conf["grand_total"] == 0.60 and conf["vendor_gstin"] == 0.85     # 0.75 + 0.10 structure - 0.25 unclear


def test_missing_field_on_a_scan_rejects_only_when_the_model_says_absent(llm, run_sample, no_ocr):
    absent = model_json("S-03", invoice_number=None)
    absent["clarity"]["invoice_number"] = "absent"
    llm.answer(absent)
    assert "MISSING_CRITICAL_FIELD" in codes(run_sample("S-03"))            # the model saw the page: trusted
    unclear = model_json("S-09", invoice_number=None)
    unclear["clarity"]["invoice_number"] = "unclear"
    llm.answer(unclear)
    final = run_sample("S-09")
    assert final["system_decision"] == "HOLD" and "UNREADABLE_CRITICAL_FIELD" in codes(final)


# ------------------------------------------------------------------ failures fall back; nothing stalls
def test_short_rate_limit_is_retried_once(llm, run_sample):
    llm.answer(httpx.Response(429, headers={"retry-after": "1"}), model_json("S-01"))
    final = run_sample("S-01")
    assert len(llm.calls) == 2 and final["extraction_source"] == "NATIVE_LLM"


def test_long_rate_limit_falls_back_to_the_local_reader(llm, run_sample):
    llm.answer(httpx.Response(429, headers={"retry-after": "60"}))
    final = run_sample("S-01")
    assert len(llm.calls) == 1
    assert (final["extraction_source"], final["fallback_reason"]) == ("NATIVE_REGEX", "RATE_LIMITED")
    assert final["system_decision"] == "APPROVE"                            # same decision, different reader
    assert "rate limiting" in final["stages"][2]["message"]


@pytest.mark.parametrize("failure,reason", [
    (httpx.ReadTimeout("slow"), "TIMEOUT"), (httpx.ConnectError("down"), "PROVIDER_ERROR"),
    (httpx.Response(503), "PROVIDER_ERROR"), (httpx.Response(401), "AUTH_ERROR"),
])
def test_provider_failures_fall_back(llm, run_sample, failure, reason):
    llm.answer(failure)
    final = run_sample("S-04")
    assert (final["extraction_source"], final["fallback_reason"]) == ("NATIVE_REGEX", reason)
    assert final["system_decision"] == "APPROVE"


def test_invalid_json_gets_one_repair_attempt(llm, run_sample):
    llm.answer("Sure! Here is the data you asked for.", model_json("S-01"))
    final = run_sample("S-01")
    assert len(llm.calls) == 2 and final["extraction_source"] == "NATIVE_LLM"
    repair = llm.calls[1]["json"]["messages"]
    assert repair[-2]["role"] == "assistant" and "failed validation" in repair[-1]["content"]
    assert final["stages"][2]["details"]["model_calls"] == 2


def test_schema_violation_is_repaired_or_falls_back(llm, run_sample):
    bad = model_json("S-01") | {"approve_payment": True}                    # a key the schema forbids
    llm.answer(bad, model_json("S-01"))
    assert run_sample("S-01")["extraction_source"] == "NATIVE_LLM"
    assert "approve_payment" in llm.calls[1]["json"]["messages"][-1]["content"]
    llm.answer(bad, bad)                                                   # still wrong after the repair
    final = run_sample("S-04")
    assert (final["extraction_source"], final["fallback_reason"]) == ("NATIVE_REGEX", "INVALID_JSON")


def test_json_mode_refused_is_retried_without_it(llm, run_sample):
    llm.answer(httpx.Response(400, json={"error": {"message": "response_format not supported"}}), model_json("S-01"))
    final = run_sample("S-01")
    assert final["extraction_source"] == "NATIVE_LLM"
    assert "response_format" in llm.calls[0]["json"] and "response_format" not in llm.calls[1]["json"]


def test_circuit_breaker_stops_calling_a_failing_model(llm, run_sample):
    llm.answer(httpx.Response(503), httpx.Response(503))
    assert run_sample("S-04")["fallback_reason"] == "PROVIDER_ERROR"
    assert run_sample("S-05")["fallback_reason"] == "PROVIDER_ERROR"
    third = run_sample("S-01")                                              # breaker is open: no request at all
    assert len(llm.calls) == 2 and third["fallback_reason"] == "CIRCUIT_OPEN"
    assert third["system_decision"] == "APPROVE"
    llm_client.reset_breaker()
    llm.answer(model_json("S-02"))
    assert run_sample("S-02")["extraction_source"] == "NATIVE_LLM"


# ------------------------------------------------------------------ provider choice (Gemini default, Groq optional)
def test_groq_is_used_when_only_its_key_is_set(llm, run_sample, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "groq-key")
    llm.answer(model_json("S-01"))
    final = run_sample("S-01")
    call = llm.calls[0]
    assert call["url"] == "https://api.groq.com/openai/v1/chat/completions" and call["auth"] == "Bearer groq-key"
    assert call["json"]["model"] == settings.GROQ_MODEL_ID == final["extractor_model"]
    assert "reasoning_effort" not in call["json"] and "max_completion_tokens" in call["json"]


def test_gemini_wins_when_both_keys_are_set_unless_the_provider_is_forced(fresh, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", " gem-key ")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "groq-key")
    assert (settings.llm().provider, settings.llm().api_key) == ("gemini", "gem-key")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    assert settings.llm().provider == "groq"
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    assert settings.llm() is None                                           # forced provider without its key


def test_no_key_means_no_model_call(llm, run_sample, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    final = run_sample("S-01")
    assert llm.calls == [] and (final["extraction_source"], final["fallback_reason"]) == ("NATIVE_REGEX", "NO_API_KEY")


def _reply(content, finish="stop"):
    return httpx.Response(200, json={"model": "m", "choices": [{"finish_reason": finish,
                                                                "message": {"role": "assistant", "content": content}}]})


def test_an_answer_returned_as_text_parts_is_accepted(llm, run_sample):
    import json
    llm.answer(_reply([{"type": "text", "text": json.dumps(model_json("S-01"))}]))
    assert run_sample("S-01")["extraction_source"] == "NATIVE_LLM"


def test_a_truncated_answer_falls_back_and_says_why(llm, run_sample):
    llm.answer(_reply('{"vendor_name": "Shree Office', finish="length"))
    final = run_sample("S-01")
    assert len(llm.calls) == 1                                              # a repair call would be cut off too
    assert (final["extraction_source"], final["fallback_reason"]) == ("NATIVE_REGEX", "OUTPUT_TRUNCATED")
    assert "cut off" in final["stages"][2]["message"]


def test_an_unknown_model_name_falls_back_and_says_why(llm, run_sample):
    llm.answer(httpx.Response(404, json=[{"error": {"message": "models/x is not found"}}]))
    final = run_sample("S-01")
    assert final["fallback_reason"] == "MODEL_NOT_FOUND" and "does not know" in final["stages"][2]["message"]


def test_a_refused_thinking_setting_is_dropped_on_the_retry(llm, run_sample):
    llm.answer(httpx.Response(400, json={"error": {"message": "reasoning_effort is not supported"}}), model_json("S-01"))
    assert run_sample("S-01")["extraction_source"] == "NATIVE_LLM"
    assert "reasoning_effort" in llm.calls[0]["json"] and "reasoning_effort" not in llm.calls[1]["json"]


def test_check_command_reports_a_working_model_without_printing_the_key(llm, monkeypatch, capsys):
    from app import cli
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "secret-key-123")
    llm.answer({"ok": True, "sum": 42})
    assert cli.check_model() == 0
    out = capsys.readouterr().out
    assert "provider: gemini" in out and "OK" in out and "secret-key-123" not in out


def test_check_command_lists_models_when_the_name_is_wrong(llm, capsys):
    from app import cli
    llm.answer(httpx.Response(404, json={"error": {"message": "not found"}}),
               httpx.Response(200, json={"data": [{"id": "models/gemini-a-flash"}, {"id": "models/text-embedding-1"}]}))
    assert cli.check_model() == 1
    out = capsys.readouterr().out
    assert "MODEL_NOT_FOUND" in out and "gemini-a-flash" in out and "embedding" not in out
    assert llm.calls[1]["url"].endswith("/openai/models")


def test_check_command_separates_a_busy_provider_from_a_bad_key(llm, capsys):
    from app import cli
    llm.answer(httpx.Response(503, json=[{"error": {"message": "high demand"}}]), httpx.Response(200, json={"data": []}))
    assert cli.check_model() == 1
    out = capsys.readouterr().out
    assert "high demand" in out and "key is accepted" in out and "MODEL_ID" not in out


def test_mode_model_disables_the_fallback(llm, run_sample, monkeypatch):
    monkeypatch.setattr(settings, "EXTRACTION_MODE", "model")
    llm.answer(httpx.ReadTimeout("slow"))
    final = run_sample("S-01")
    assert final["system_decision"] == "HOLD" and final["stages"][2]["reason_code"] == "TIMEOUT"


def test_mode_fallback_never_calls_the_model(llm, run_sample):
    final = run_sample("S-01", mode="fallback")
    assert llm.calls == [] and final["fallback_reason"] == "FALLBACK_MODE"


def test_scan_with_model_down_and_no_ocr_is_held(llm, run_sample, no_ocr):
    llm.answer(httpx.Response(503))
    final = run_sample("S-03")
    assert final["system_decision"] == "HOLD" and final["stages"][2]["reason_code"] == "OCR_NOT_AVAILABLE"


@needs_ocr
def test_scan_with_model_down_uses_ocr(llm, run_sample):
    llm.answer(httpx.ReadTimeout("slow"))
    final = run_sample("S-09")
    assert (final["extraction_source"], final["fallback_reason"]) == ("OCR_REGEX", "TIMEOUT")
    assert final["system_decision"] == "APPROVE"


# ------------------------------------------------------------------ parsing and prompt
def test_parse_json_tolerates_reasoning_tags_and_code_fences():
    assert llm_client.parse_json('<think>the total is...</think>\n```json\n{"a": 1}\n```') == {"a": 1}
    assert llm_client.parse_json('Here you go: {"a": {"b": 2}} Hope this helps') == {"a": {"b": 2}}
    for bad in ("no json here", "[1, 2]", '{"a": '):
        with pytest.raises(llm_client.ModelError):
            llm_client.parse_json(bad)


def test_schema_hint_lists_every_field_of_the_model():
    hint = prompts.schema_hint()
    for name in list(InvoiceExtraction.model_fields) + list(LineItem.model_fields):
        assert f'"{name}"' in hint, name
    assert hint in prompts.system_prompt()


def test_schema_gate_cleans_common_model_formats():
    ext = InvoiceExtraction.model_validate(model_json("S-02", grand_total="Rs. 1,48,090.00", gst_rate_percent="18%",
                                                      invoice_date="2026-11-25", po_number="  "))
    assert str(ext.grand_total) == "148090.00" and ext.gst_rate_percent == 18 and ext.po_number is None
    with pytest.raises(Exception):
        InvoiceExtraction.model_validate(model_json("S-02", grand_total=-5))

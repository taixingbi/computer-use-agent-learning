import json

import httpx
import pytest

from adaptive_memory.llm.client import LLMError, LMStudioClient


def _client(handler):
    return LMStudioClient("http://x/v1", "http://x/api/v0", transport=httpx.MockTransport(handler))


def test_chat_parses_usage():
    def h(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi", "reasoning_content": ""},
                                                      "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 1,
                                                   "completion_tokens_details": {"reasoning_tokens": 0}}})
    r = _client(h).chat("m", [{"role": "user", "content": "x"}], temperature=0)
    assert r.content == "hi" and r.prompt_tokens == 5 and r.reasoning_tokens == 0


def test_stream_timing_uses_server_token_count():
    chunks = [{"choices": [{"delta": {"content": "a"}}]}, {"choices": [{"delta": {"content": "bc"}}]},
              {"choices": [{"delta": {}, "finish_reason": "length"}]},
              {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}]
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    r = _client(lambda req: httpx.Response(200, text=body)).chat_stream("m", [])
    assert r.content == "abc" and r.completion_tokens == 3 and r.finish_reason == "length"
    assert r.ttft_s is not None and r.tpot_s is not None and r.n_chunks == 2


def test_http_error_raises():
    with pytest.raises(LLMError):
        _client(lambda req: httpx.Response(500, text="boom")).chat("m", [])


def test_embed_orders_by_index():
    def h(req):
        return httpx.Response(200, json={"data": [{"index": 1, "embedding": [2.0]}, {"index": 0, "embedding": [1.0]}]})
    assert _client(h).embed("e", ["a", "b"]) == [[1.0], [2.0]]

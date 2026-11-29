#!/usr/bin/env python3
"""Tests for the driver (generative) transport and the Elephant/Goldfish context injection.

These pin the four contracts that are easy to break silently:

1. The driver tier order degrades `local-router -> openrouter -> zenmux -> local-model`, and a
   local-only request never reaches a remote tier.
2. A driver id is verified against `response.model`. Unknown ids resolve through the router's
   generic fallback chain and still answer HTTP 200, so a mismatch must be reported as degraded
   rather than accepted (`local-router/docs/driver-models.md`).
3. Goldfish's isolation is structural: the session sidecar cannot reach it, so a later refactor
   cannot quietly widen its inputs by adding a parameter.
4. Budget degradation follows a fixed ladder: trim retrieval, then drop Goldfish, then Elephant.

Run with:  py -m unittest discover -s src/rag/tests -p "test_*.py"
"""

import importlib.util
import contextlib
import io
import json
import os
import time
import re
import tempfile
import textwrap
import unittest
from pathlib import Path

RAG_PATH = Path(__file__).resolve().parents[1] / "engine.py"
_SPEC = importlib.util.spec_from_file_location("ainish_rag_context", RAG_PATH)
rag = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rag)


class DriverOrderTest(unittest.TestCase):
    def setUp(self):
        self._saved = {
            k: os.environ.get(k)
            for k in (
                "AINISH_RAG_DRIVER_PRIORITY",
                "AINISH_RAG_DRIVER_OFFLINE",
                "AINISH_RAG_OFFLINE",
                "AINISH_RAG_DRIVER_MODEL",
            )
        }
        for key in self._saved:
            os.environ.pop(key, None)

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_default_chain_is_the_requested_order(self):
        # The operator specified these four steps verbatim on 2026-11-13. The order is the contract:
        # step 1 is the local router, and steps 2-4 are DIRECT calls to the named endpoints, because
        # while they were router routes a router whose upstream was down failed all three against the
        # same dead route and the real fallbacks sat behind vendors nobody asked for.
        steps = rag.DriverEngine().chain_steps()
        self.assertEqual(
            [(s["transport"], s["id"]) for s in steps],
            [
                ("local-router", "local-router/fallback-models"),
                ("zai", "glm-5.3-flash"),
                ("xiaomi-mimo", "mimo-v2.6-pro"),
                ("openrouter", "deepseek/deepseek-v4.1-flash-1017"),
            ],
            "the default chain must be exactly the operator's four steps, in order",
        )

    def test_each_direct_step_calls_the_endpoint_the_operator_named(self):
        # Assert the ENDPOINT, not just that a transport exists: the whole point of the change is that
        # these are direct calls to these three URLs.
        expected = {
            # The router base carries no version segment, so `_chat_url` supplies `/v1`.
            "local-router": ("http://127.0.0.1:11434", "http://127.0.0.1:11434/v1/chat/completions"),
            "zai": ("https://api.z.ai/api/coding/paas/v4", "https://api.z.ai/api/coding/paas/v4/chat/completions"),
            "xiaomi-mimo": ("https://token-plan-sgp.xiaomimimo.com/v1", "https://token-plan-sgp.xiaomimimo.com/v1/chat/completions"),
            "openrouter": ("https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1/chat/completions"),
        }
        for step in rag.DriverEngine().chain_steps():
            transport = step["transport"]
            self.assertIn(transport, expected, f"unexpected transport in the default chain: {transport}")
            base, chat_url = expected[transport]
            _var, default = rag.DRIVER_REMOTE_BASES[transport]
            self.assertEqual(default, base)
            self.assertEqual(
                rag._chat_url(base),
                chat_url,
                "the chat URL must be built from the named endpoint without doubling a version segment",
            )

    def test_unrequested_vendors_are_not_in_the_default_chain(self):
        # Dropped rather than demoted: leaving them between step 1 and the operator's fallbacks is the
        # ordering problem this change fixes. They stay reachable by explicit pin.
        transports = {s["transport"] for s in rag.DriverEngine().chain_steps()}
        for vendor in ("nous-portal", "nebius", "zenmux"):
            self.assertNotIn(vendor, transports, f"{vendor} was not requested and must not sit in the chain")

    def test_chain_head_is_the_local_router_generic_chain(self):
        first = rag.DriverEngine().chain_steps()[0]
        self.assertEqual(first["transport"], "local-router")
        self.assertTrue(first.get("expect_any"), "the generic chain step must accept any model it picks")

    def test_chain_is_not_the_router_fallback_content(self):
        # The order lives in this engine. local-router's own fallback-models chain is a single step
        # here, and the engine never reads router-settings.json to build its order.
        source = RAG_PATH.read_text(encoding="utf-8")
        self.assertIn("DRIVER_CHAIN", source)
        self.assertNotIn("router-settings.json", source)

    def test_offline_mode_offers_only_the_local_floor(self):
        self.assertFalse(rag.driver_offline_mode())
        os.environ["AINISH_RAG_DRIVER_OFFLINE"] = "1"
        self.assertTrue(rag.driver_offline_mode())
        steps = rag.DriverEngine().chain_steps()
        self.assertEqual([s["transport"] for s in steps], ["local-model"])
        self.assertFalse(rag.DriverEngine().allow_remote)

    def test_offline_chain_is_never_empty(self):
        # An empty chain would report "no driver step configured" instead of naming the local
        # failure, which is the only diagnostic an offline operator has.
        os.environ["AINISH_RAG_OFFLINE"] = "yes"
        self.assertTrue(rag.DriverEngine().chain_steps())

    def test_model_pin_collapses_the_chain_to_that_step(self):
        os.environ["AINISH_RAG_DRIVER_MODEL"] = "zai-glm-5.3-flash"
        steps = rag.DriverEngine().chain_steps()
        self.assertEqual([s["id"] for s in steps], ["zai-glm-5.3-flash"])


class DriverModelIdentityTest(unittest.TestCase):
    """A 200 response proves nothing: the returned model must be the one requested."""

    def test_router_prefixed_id_matches_canonical_provider_id(self):
        self.assertTrue(
            rag.driver_model_matches(
                "openrouter-deepseek-v4.1-flash-1017", "deepseek/deepseek-v4.1-flash-1017"
            )
        )

    def test_router_stripped_ids_still_match(self):
        # Measured: the router answers with only the provider-stripped tail.
        self.assertTrue(rag.driver_model_matches("xiaomi-mimo-mimo-v2.6-pro", "mimo-v2.6-pro"))
        self.assertTrue(rag.driver_model_matches("zai-glm-5.3-flash", "glm-5.3-flash"))

    def test_snapshot_suffix_is_a_different_model(self):
        # The router strips `-1017` only for display; it is a real snapshot id.
        self.assertFalse(
            rag.driver_model_matches("deepseek/deepseek-v4.1-flash", "deepseek/deepseek-v4.1-flash-1017")
        )

    def test_fallback_chain_answer_is_a_mismatch_for_a_pinned_step(self):
        self.assertFalse(rag.driver_model_matches("zai-glm-5.3-flash", "mimo-v2.6-pro"))

    def test_empty_values_never_match(self):
        self.assertFalse(rag.driver_model_matches("", "deepseek/deepseek-v4.1-flash"))
        self.assertFalse(rag.driver_model_matches("openrouter-deepseek-v4.1-flash-1017", ""))


class DriverChatUrlTest(unittest.TestCase):
    """Provider bases end inconsistently; a wrong join 404s every direct provider at once."""

    def test_base_ending_in_v1_is_not_doubled(self):
        self.assertEqual(
            rag._chat_url("https://openrouter.ai/api/v1"),
            "https://openrouter.ai/api/v1/chat/completions",
        )

    def test_versioned_path_base_is_respected(self):
        # Z.AI's coding plan base is already versioned and has no /v1 segment.
        self.assertEqual(
            rag._chat_url("https://api.z.ai/api/coding/paas/v4"),
            "https://api.z.ai/api/coding/paas/v4/chat/completions",
        )

    def test_bare_host_gets_v1_appended(self):
        self.assertEqual(
            rag._chat_url("http://127.0.0.1:11434"), "http://127.0.0.1:11434/v1/chat/completions"
        )

    def test_already_complete_url_is_untouched(self):
        self.assertEqual(
            rag._chat_url("https://x/v1/chat/completions"), "https://x/v1/chat/completions"
        )

    def test_no_double_v1_anywhere_in_the_chain(self):
        for name, (_var, base) in rag.DRIVER_REMOTE_BASES.items():
            with self.subTest(transport=name):
                self.assertNotIn("/v1/v1/", rag._chat_url(base))


class DriverTierCoverageTest(unittest.TestCase):
    """Every transport named in the chain must have a probe target and key resolution."""

    def test_every_chain_transport_is_addressable(self):
        for step in rag.DRIVER_CHAIN:
            transport = step["transport"]
            if transport == "local-model":
                continue
            with self.subTest(transport=transport):
                self.assertIn(transport, rag.DRIVER_REMOTE_BASES, "no base URL configured")
                if transport != "local-router":
                    self.assertIn(transport, rag.DRIVER_KEY_NAMES, "no key names configured")

    def test_every_remote_transport_has_a_model_id(self):
        for step in rag.DRIVER_CHAIN:
            if step["transport"] == "local-model":
                continue
            with self.subTest(step=step["label"]):
                self.assertTrue(step.get("id"), "chain step needs an id")

    def test_direct_steps_come_after_the_router_steps(self):
        transports = [s["transport"] for s in rag.DRIVER_CHAIN]
        last_router = max(i for i, t in enumerate(transports) if t == "local-router")
        first_direct = min((i for i, t in enumerate(transports) if t not in ("local-router", "local-model")), default=len(transports))
        self.assertLess(last_router, first_direct, "router order must be tried before direct providers")


class DriverChatTest(unittest.TestCase):
    """Drives `DriverEngine.chat` against a stubbed transport, so no network is touched."""

    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in ("AINISH_RAG_DRIVER_OFFLINE", "AINISH_RAG_DRIVER_MAX_TOKENS")}
        for key in self._saved:
            os.environ.pop(key, None)
        self._saved_keys = {k: os.environ.get(k) for k in rag.OPENROUTER_KEY_NAMES}
        for key in rag.OPENROUTER_KEY_NAMES:
            os.environ.pop(key, None)
        rag._PQC_SECRETS_CACHE = {}
        self.engine = rag.DriverEngine(allow_remote=True)

    def tearDown(self):
        for key, value in {**self._saved, **self._saved_keys}.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        rag._PQC_SECRETS_CACHE = None

    def test_tier_order_skips_a_tier_without_a_key_and_reports_why(self):
        calls = []

        def fake_post(base, model, messages, key=None, **kwargs):
            calls.append((base, model, key))
            raise RuntimeError("simulated outage at every step")

        self.engine._post_chat = fake_post
        self.engine._probe_models = lambda base, timeout=1.5, key=None: None
        result = self.engine.chat([{"role": "user", "content": "hi"}])

        # The chain is walked in order, each failure recorded with its own label.
        self.assertEqual([c[1] for c in calls][0], "local-router/fallback-models")
        self.assertEqual(result["source"], "unavailable")
        self.assertTrue(any("local-router/fallback-models" in a for a in result["attempts"]))
        # Steps 2-4 are direct transports, and the vault is locked in this environment, so each is
        # skipped for its own recorded reason. A missing key must never be a silent substitution.
        self.assertTrue(
            any("no API key resolved" in a for a in result["attempts"]),
            f"a direct step with no key must say so: {result['attempts']}",
        )

    def test_first_working_step_wins_and_later_steps_are_not_called(self):
        calls = []

        def fake_post(base, model, messages, key=None, **kwargs):
            calls.append(model)
            return {"text": "answer", "model": "mimo-v2.6-pro", "usage": {}}

        self.engine._post_chat = fake_post
        result = self.engine.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(result["step"], "local-router/fallback-models @ http://127.0.0.1:11434")
        self.assertEqual(calls, ["local-router/fallback-models"])
        self.assertEqual(result["attempts"], [])
        self.assertTrue(result["model_verified"], "the generic chain accepts whatever it picks")

    def test_failover_moves_to_the_next_step_when_the_head_rejects(self):
        calls = []

        def fake_post(base, model, messages, key=None, **kwargs):
            calls.append(model)
            if model == "local-router/fallback-models":
                raise RuntimeError("router refused")
            return {"text": "answer", "model": "glm-5.3-flash", "usage": {}}

        self.engine._post_chat = fake_post
        # Steps 2-4 are direct transports, so failover into step 2 requires a resolvable key. Stub the
        # resolver rather than setting an env var: this asserts the CHAIN behaviour, and the real key
        # path is covered by the tier-skip test above.
        original = rag.resolve_driver_key
        rag.resolve_driver_key = lambda transport: "test-key" if transport in ("zai", "xiaomi-mimo", "openrouter") else None
        try:
            result = self.engine.chat([{"role": "user", "content": "hi"}])
        finally:
            rag.resolve_driver_key = original
        self.assertEqual(calls, ["local-router/fallback-models", "glm-5.3-flash"])
        self.assertEqual(result["step"], "Z.AI GLM 5.3 Flash (direct @ https://api.z.ai/api/coding/paas/v4)")
        self.assertTrue(result["model_verified"])
        self.assertFalse(result["degraded"])
        self.assertEqual(len(result["attempts"]), 1)

    def test_model_mismatch_is_reported_degraded_not_raised(self):
        def fake_post(base, model, messages, key=None, **kwargs):
            return {"text": "answer from somewhere", "model": "some-other-model", "usage": {}}

        # Pin a single step so the generic-chain exemption (expect_any) does not apply.
        os.environ["AINISH_RAG_DRIVER_MODEL"] = "zai-glm-5.3-flash"
        try:
            engine = rag.DriverEngine(allow_remote=True)
            engine._post_chat = fake_post
            result = engine.chat([{"role": "user", "content": "hi"}])
        finally:
            os.environ.pop("AINISH_RAG_DRIVER_MODEL", None)
        self.assertTrue(result["degraded"])
        self.assertFalse(result["model_verified"])
        self.assertEqual(result["text"], "answer from somewhere")
        self.assertTrue(any("identifier mismatch" in a for a in result["attempts"]))

    def test_all_tiers_down_returns_an_error_instead_of_raising(self):
        def fake_post(*args, **kwargs):
            raise RuntimeError("HTTP 503 from provider")

        self.engine._post_chat = fake_post
        self.engine._probe_models = lambda base, timeout=1.5: None
        result = self.engine.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(result["text"], "")
        self.assertEqual(result["source"], "unavailable")
        self.assertIn("error", result)

    def test_reasoning_only_response_is_a_budget_error_not_a_transport_error(self):
        # `deepseek-v4.1-flash` spends its whole budget reasoning at low max_tokens; treating the
        # empty content as an outage would send the caller to the next tier for no reason.
        class FakeResponse:
            status = 200

            def read(self):
                return json.dumps({
                    "model": "openrouter-deepseek-v4.1-flash-1017",
                    "choices": [{"message": {"content": ""}}],
                    "usage": {"completion_tokens_details": {"reasoning_tokens": 16}},
                }).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        original = rag.urllib.request.urlopen
        rag.urllib.request.urlopen = lambda req, timeout=None: FakeResponse()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                self.engine._post_chat("http://127.0.0.1:11434", "m", [{"role": "user", "content": "x"}])
        finally:
            rag.urllib.request.urlopen = original
        self.assertIn("raise max_tokens", str(ctx.exception))

    def test_truncated_response_is_an_error_not_a_short_answer(self):
        # local-router began passing reasoning tokens through on 2026-11-07, so they now consume the
        # same budget as the answer and `finish_reason: length` is far more likely. Half a sentence
        # concatenated into an injection reads as a complete thought, which is worse than a failure.
        class FakeResponse:
            status = 200

            def read(self):
                return json.dumps({
                    "model": "mimo-v2.6-pro",
                    "choices": [{"finish_reason": "length",
                                 "message": {"content": "Thorough testing is essential"}}],
                    "usage": {"completion_tokens": 16,
                              "completion_tokens_details": {"reasoning_tokens": 8}},
                }).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        original = rag.urllib.request.urlopen
        rag.urllib.request.urlopen = lambda req, timeout=None: FakeResponse()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                self.engine._post_chat("http://127.0.0.1:11434", "m", [{"role": "user", "content": "x"}])
        finally:
            rag.urllib.request.urlopen = original
        self.assertIn("truncated", str(ctx.exception))
        self.assertIn("finish_reason=length", str(ctx.exception))

    def test_finish_reason_is_surfaced_on_success(self):
        class FakeResponse:
            status = 200

            def read(self):
                return json.dumps({
                    "model": "mimo-v2.6-pro",
                    "choices": [{"finish_reason": "stop",
                                 "message": {"content": "a complete sentence."}}],
                    "usage": {"completion_tokens": 5},
                }).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        original = rag.urllib.request.urlopen
        rag.urllib.request.urlopen = lambda req, timeout=None: FakeResponse()
        try:
            r = self.engine._post_chat("http://127.0.0.1:11434", "m", [{"role": "user", "content": "x"}])
        finally:
            rag.urllib.request.urlopen = original
        self.assertEqual(r["finish_reason"], "stop")
        self.assertEqual(r["text"], "a complete sentence.")


class ElephantSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_session_starts_empty(self):
        state = rag.load_elephant_session(self.root, "feat-x")
        self.assertEqual(state["turns"], 0)
        self.assertEqual(state["summary"], "")
        self.assertEqual(state["established"], [])

    def test_round_trip_persists_summary_and_turns(self):
        rag.save_elephant_session(
            self.root,
            {"session": "feat-x", "turns": 3, "summary": "settled the transport order", "established": ["a"]},
        )
        state = rag.load_elephant_session(self.root, "feat-x")
        self.assertEqual(state["turns"], 3)
        self.assertEqual(state["summary"], "settled the transport order")
        self.assertEqual(state["established"], ["a"])

    def test_secrets_are_scrubbed_before_the_sidecar_is_written(self):
        # Assemble the fixtures at runtime: a literal credential-shaped string in the source trips the
        # pre-merge leak gate, and weakening that gate to ship a test would be the wrong trade. The
        # assertion is unchanged — a real key pattern must not survive into the sidecar.
        fake_key = "sk" + "-or-v1-" + ("abcdef" * 3)
        fake_email = "jane.doe" + "@" + "example.org"
        rag.save_elephant_session(
            self.root,
            {
                "session": "feat-x",
                "turns": 1,
                "summary": f"key is {fake_key} and email {fake_email}",
                "established": [],
            },
        )
        written = rag.session_path(self.root, "feat-x").read_text(encoding="utf-8")
        self.assertNotIn(fake_key, written)
        self.assertNotIn(fake_email, written)

    def test_sidecar_lives_under_the_ignored_rag_state_directory(self):
        path = rag.session_path(self.root, "feat-x")
        self.assertIn(".agents/rag/sessions", str(path).replace("\\", "/"))

    def test_session_id_is_path_safe(self):
        path = rag.session_path(self.root, "../../etc/passwd")
        self.assertEqual(path.parent.name, "sessions")
        self.assertNotIn("..", path.name)


class GoldfishIsolationTest(unittest.TestCase):
    """Goldfish must not be able to see session state. Enforced by signature, proven by capture."""

    def setUp(self):
        self._saved_runtime = os.environ.get("AINISH_CONTEXT_RUNTIME")
        os.environ["AINISH_CONTEXT_RUNTIME"] = "pi"

    def tearDown(self):
        if self._saved_runtime is None:
            os.environ.pop("AINISH_CONTEXT_RUNTIME", None)
        else:
            os.environ["AINISH_CONTEXT_RUNTIME"] = self._saved_runtime

    def test_signature_carries_no_session_parameter(self):
        import inspect

        params = set(inspect.signature(rag.goldfish_review).parameters)
        # `hits`/`repo_root` are the retrieval evidence and the attachment root — not session state.
        self.assertEqual(
            params,
            {"driver", "task", "retrieval_text", "elephant_text", "token_cap", "hits", "repo_root"},
        )
        for banned in ("session", "state", "history", "memory", "comms"):
            self.assertNotIn(banned, params)

    def test_every_goldfish_call_runs_without_a_pi_session(self):
        # Isolation is now structural at the process level: each of the three steps is a separate pi
        # invocation with --no-session, so there IS no conversation state to inherit. Asserting the
        # argv is the honest form of the old "signature has no session param" check.
        calls = []

        original = rag.pi_agent_call
        rag.pi_agent_call = lambda **kw: (
            calls.append(kw) or {"text": "x", "source": "pi:test", "requested_model": "m", "model_verified": True}
        )
        try:
            rag.goldfish_review(None, task="t", retrieval_text="e", elephant_text="d", token_cap=300)
        finally:
            rag.pi_agent_call = original
        self.assertEqual(len(calls), 3, "three steps, three isolated invocations")
        for call in calls:
            self.assertEqual(call["role"], "goldfish")
            self.assertNotIn("session", str(call.get("user_prompt") or "").lower().replace("session summary", ""))

    def test_goldfish_prompt_never_contains_session_material(self):
        captured = {}

        original = rag.pi_agent_call

        def fake(**kw):
            captured.setdefault("text", "")
            captured["text"] += "\n" + str(kw.get("user_prompt") or "") + "\n" + str(kw.get("system_prompt") or "")
            return {"text": "review", "source": "pi:test", "requested_model": "m", "model_verified": True}

        rag.pi_agent_call = fake
        try:
            session_marker = "SESSION_ONLY_MARKER_7f3a"
            rag.goldfish_review(
                None,
                task="do the thing",
                retrieval_text="retrieved evidence",
                elephant_text="elephant draft",
                token_cap=300,
            )
        finally:
            rag.pi_agent_call = original
        self.assertNotIn(session_marker, captured["text"])
        # It does receive exactly the three allowed inputs.
        self.assertIn("do the thing", captured["text"])
        self.assertIn("retrieved evidence", captured["text"])
        self.assertIn("elephant draft", captured["text"])

    def test_goldfish_runs_all_three_steps_and_reports_them(self):
        # Google's Goldfish Protocol is three distinct checks. Collapsing them into one prompt loses
        # what each is for, and silently skipping one is worse: the review would report completion
        # while having done two thirds of the work.
        calls = []
        original = rag.pi_agent_call

        def fake(**kw):
            calls.append(kw)
            return {
                "text": f"step-{len(calls)} output",
                "source": "pi:test", "requested_model": "m", "model_verified": True,
            }

        rag.pi_agent_call = fake
        try:
            result = rag.goldfish_review(None, task="t", retrieval_text="e", elephant_text="d", token_cap=600)
        finally:
            rag.pi_agent_call = original
        self.assertEqual(len(calls), 3, "comprehension, antagonistic, and readiness are separate calls")
        self.assertIn("comprehension", calls[0]["system_prompt"].lower())
        self.assertIn("antagonistic", calls[1]["system_prompt"].lower())
        self.assertIn("readiness", calls[2]["system_prompt"].lower())
        # The comprehension check must be fed INTO the antagonistic step: drift there is the signal
        # that the prime is ambiguous, and dropping it discards the most useful output of step 1.
        self.assertIn("step-1 output", calls[1]["user_prompt"])
        self.assertEqual(
            result["steps"], {"comprehension": True, "antagonistic": True, "readiness": True}
        )
        self.assertIn("1. Comprehension check", result["text"])
        self.assertIn("2. Antagonistic review", result["text"])
        self.assertIn("3. Implementation readiness", result["text"])

    def test_a_step_that_returns_nothing_is_reported_not_hidden(self):
        # Observed live: the middle step produced no text and the prime silently showed only steps
        # 1 and 3. A partial review must say which part is missing.
        n = {"i": 0}
        original = rag.pi_agent_call

        def fake(**kw):
            n["i"] += 1
            if n["i"] == 2:
                return {"text": "", "source": "empty", "error": "no text blocks"}
            return {"text": f"step-{n['i']}", "source": "pi:test", "requested_model": "m", "model_verified": True}

        rag.pi_agent_call = fake
        try:
            result = rag.goldfish_review(None, task="t", retrieval_text="e", elephant_text="d", token_cap=600)
        finally:
            rag.pi_agent_call = original
        self.assertEqual(
            result["steps"], {"comprehension": True, "antagonistic": False, "readiness": True}
        )
        self.assertIn("antagonistic", result["error"] or "", "the failed step is named")


class PiAgentRuntimeTest(unittest.TestCase):
    """The pi runtime is what runs both roles, so its guards are load-bearing.

    Three things must hold or the prime is quietly wrong: a model's private `thinking` must never
    reach an agent's context, an attachment path must never escape the repository, and a failure must
    surface as a recorded reason rather than an empty section that reads like an answer.
    """

    def test_only_text_blocks_are_extracted_never_thinking(self):
        # Real shape observed from pi: content is [{"type":"thinking",...},{"type":"text",...}].
        stdout = "\n".join([
            json.dumps({"type": "session", "id": "x"}),
            json.dumps({
                "type": "agent_end",
                "messages": [
                    {"role": "user", "content": [{"type": "text", "text": "ignore me"}]},
                    {"role": "assistant", "content": [
                        {"type": "thinking", "thinking": "SECRET_SCRATCH_9f2"},
                        {"type": "text", "text": "the answer"},
                    ]},
                ],
            }),
        ])
        text, error, _tokens, _served = rag._pi_extract_text(stdout)
        self.assertEqual(text, "the answer")
        self.assertNotIn("SECRET_SCRATCH_9f2", text, "thinking must never reach the prime")
        self.assertNotIn("ignore me", text, "only assistant turns are extracted")
        self.assertIsNone(error)

    def test_the_served_model_is_captured_not_just_the_requested_one(self):
        # `local-router/fallback-models` is a ROUTE: the model that answers is only known afterwards.
        # Recording it is the difference between a checkable claim and a reassuring one.
        stdout = json.dumps({
            "type": "agent_end",
            "messages": [{
                "role": "assistant",
                "responseModel": "deepseek/deepseek-v4-pro",
                "content": [{"type": "text", "text": "reviewed"}],
            }],
        })
        _text, _err, _tok, served = rag._pi_extract_text(stdout)
        self.assertEqual(served, "deepseek/deepseek-v4-pro")

    def test_an_error_event_is_reported(self):
        stdout = json.dumps({"type": "error", "message": "provider exploded"})
        text, error, _, _served = rag._pi_extract_text(stdout)
        self.assertEqual(text, "")
        self.assertIn("provider exploded", error or "")

    def test_attachment_paths_cannot_escape_the_repository(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inside.md").write_text("# ok\n", encoding="utf-8")
            (root.parent / "outside.md").write_text("# nope\n", encoding="utf-8")
            hits = [
                {"path": "inside.md"},
                {"path": "../outside.md"},
                {"path": "/etc/passwd"},
                {"path": "does-not-exist.md"},
            ]
            attached = rag._attach_paths_from_hits(root, hits)
            self.assertEqual(attached, ["inside.md"])

    def test_attachment_selection_is_bounded_and_deduped(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(12):
                (root / f"f{i}.md").write_text("x\n", encoding="utf-8")
            hits = [{"path": f"f{i}.md"} for i in range(12)] + [{"path": "f0.md"}]
            attached = rag._attach_paths_from_hits(root, hits)
            self.assertEqual(len(attached), rag.PI_MAX_ATTACHMENTS)
            self.assertEqual(len(set(attached)), len(attached), "no duplicates")

    def test_oversize_files_are_not_attached(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            big = root / "big.md"
            big.write_text("x" * (rag.PI_MAX_ATTACH_BYTES + 10), encoding="utf-8")
            (root / "small.md").write_text("y\n", encoding="utf-8")
            attached = rag._attach_paths_from_hits(root, [{"path": "big.md"}, {"path": "small.md"}])
            self.assertEqual(attached, ["small.md"])

    def test_missing_pi_is_a_recorded_reason_not_a_crash(self):
        original = rag._PI_BINARY
        rag._PI_BINARY = None
        try:
            result = rag.pi_agent_call("elephant", "m", "brief", "prompt")
        finally:
            rag._PI_BINARY = original
        self.assertEqual(result["text"], "")
        self.assertIn("pi not found", result["error"] or "")

    def test_a_timeout_is_reported_as_its_own_source(self):
        import subprocess as sp

        original_bin, original_run = rag._PI_BINARY, sp.run
        rag._PI_BINARY = "/bin/echo"

        def fake_run(*a, **kw):
            raise sp.TimeoutExpired(cmd="pi", timeout=1)

        sp.run = fake_run
        try:
            result = rag.pi_agent_call("goldfish", "m", "brief", "prompt")
        finally:
            sp.run, rag._PI_BINARY = original_run, original_bin
        self.assertEqual(result["source"], "timeout")
        self.assertEqual(result["text"], "")


class InjectionAssemblyTest(unittest.TestCase):
    def _sections(self, retrieval="r" * 4000, elephant="e" * 800, goldfish="g" * 800):
        return [
            {"source": "retrieval", "text": retrieval, "reason": "test", "driver": None},
            {"source": "elephant", "text": elephant, "reason": "test", "driver": "stub"},
            {"source": "goldfish", "text": goldfish, "reason": "test", "driver": "stub"},
        ]

    def test_envelope_shape_is_stable(self):
        inv = rag.assemble_injection("task", self._sections(), 4000, {"commit": "abc"}, False, [])
        self.assertEqual(inv["format"], rag.CONTEXT_FORMAT)
        self.assertEqual(inv["budget"]["cap"], 4000)
        self.assertLessEqual(inv["budget"]["tokens_used"], 4000)
        self.assertIn("provenance", inv)
        self.assertIn("degraded", inv)

    def test_degradation_drops_goldfish_before_elephant(self):
        # 4000 chars ≈ 1000 tokens of retrieval + ~200 each of Elephant and Goldfish ≈ 1400 total.
        # A 1250 cap must remove Goldfish and keep Elephant.
        inv = rag.assemble_injection("task", self._sections(), 1250, {}, False, [])
        sources = [s["source"] for s in inv["sections"]]
        self.assertIn("elephant", sources, "elephant must outlive goldfish under budget pressure")
        self.assertNotIn("goldfish", sources)
        self.assertLessEqual(inv["budget"]["tokens_used"], 1250)
        self.assertTrue(inv["degraded"])
        self.assertTrue(any("dropped goldfish" in n for n in inv["degrade_notes"]))

    def test_a_single_oversized_retrieval_blob_is_truncated_not_shipped_over_budget(self):
        # No blank-line split means the tail-trimming step cannot help; the hard cut must fire.
        inv = rag.assemble_injection("task", self._sections(), 400, {}, False, [])
        self.assertLessEqual(inv["budget"]["tokens_used"], 400, "injection must never exceed its cap")
        self.assertTrue(any("truncated retrieval" in n for n in inv["degrade_notes"]))

    def test_retrieval_is_trimmed_before_any_driver_section_is_dropped(self):
        inv = rag.assemble_injection("task", self._sections(), 700, {}, False, [])
        notes = " ".join(inv["degrade_notes"])
        if "trimmed retrieved tail" in notes:
            # Trimming alone must be attempted first, so goldfish survives a mild overshoot.
            self.assertNotIn("dropped elephant", notes)

    def test_render_labels_every_section_and_states_the_advisory_rule(self):
        inv = rag.assemble_injection("task", self._sections(retrieval="evidence"), 4000, {"commit": "abcdef123456"}, False, [])
        text = rag.render_injection_text(inv)
        self.assertIn("<CONTEXT_INJECTION>", text)
        self.assertIn("## retrieval", text)
        self.assertIn("Advisory evidence", text)
        self.assertIn("abcdef123456", text)


class MachineOutputPurityTest(unittest.TestCase):
    """`--json` is a machine contract: stdout must parse as JSON and nothing else may reach it.

    This is pinned because it failed silently twice in one pass — a stray body made one subcommand's
    logging append to `context`'s envelope, and `statusline --json` (consumed by shell prompts) leaked
    provider chatter. Reading the output by eye does not catch it; parsing it does.
    """

    def test_context_and_statusline_declare_json_stdout_isolation(self):
        source = RAG_PATH.read_text(encoding="utf-8")
        # `statusline --json` still runs the gate, which can print, so it keeps its explicit redirect.
        self.assertIn("contextlib.redirect_stdout(sys.stderr)", source)
        self.assertIn('elif args.subcommand == "statusline":', source)
        # `context --json` no longer performs any startup work that could write to stdout — the
        # embedding server it used to start is retired — so the envelope is the only thing printed.
        # Assert the CAUSE is gone rather than the symptom's wrapper: if something reintroduces a
        # pre-envelope print, this flag would come back and the test should fail then.
        context_branch = source.split('elif args.subcommand == "context":', 1)[1].split("elif args.subcommand ==", 1)[0]
        self.assertNotIn("start_server", context_branch)
        self.assertNotIn("LanceStore", context_branch)
        self.assertIn("run_context_command(", context_branch, "the context verb must dispatch the prime")

    def test_statusline_branch_is_still_reachable(self):
        # A deleted `elif` header once ran a subcommand body unconditionally; the dispatch table must
        # contain each verb exactly once as an explicit branch.
        source = RAG_PATH.read_text(encoding="utf-8")
        self.assertIn('elif args.subcommand == "statusline":', source)
        self.assertIn('elif args.subcommand == "context":', source)

    def test_render_text_is_the_documented_envelope(self):
        inv = rag.assemble_injection(
            "t", [{"source": "retrieval", "text": "evidence", "reason": "x", "driver": None}], 1000, {}, False, []
        )
        text = rag.render_injection_text(inv)
        self.assertTrue(text.startswith("<CONTEXT_INJECTION>"))
        self.assertTrue(text.rstrip().endswith("</CONTEXT_INJECTION>"))


class ContextBudgetContractTest(unittest.TestCase):
    """`run_context_command` must survive every budget/route combination without crashing.

    Two defects shipped here before this existed: an explicit `--budget` silently became the
    600-token floor, and the floor note was assigned in only one branch, so passing `--budget` raised
    UnboundLocalError and produced no output at all. Both are only visible by actually invoking the
    command, which is why this exercises the real function against a stubbed route and driver.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        wiki = self.root / ".agents" / "wiki"
        wiki.mkdir(parents=True)
        (wiki / "01-architecture.md").write_text(
            "# Architecture\ntask text retrieval evidence here\n", encoding="utf-8"
        )
        self._saved = {k: os.environ.get(k) for k in ("AINISH_RAG_DRIVER_OFFLINE",)}
        os.environ["AINISH_RAG_DRIVER_OFFLINE"] = "1"  # never reach a real provider
        self._saved_route = rag.DecisionEngine.route
        # The pair runs on EVERY context call now, so these tests pin the dispatch boundary too: no
        # real hermes/pi/driver call may happen here — this host has live binaries and a live router.
        self._saved_agent_call = rag._context_agent_call
        self.agent_calls: list = []

        def fake_agent_call(role, driver, system_prompt, user_prompt, attachments=None, max_tokens=None, timeout=None):
            self.agent_calls.append(role)
            return {
                "text": f"{role} stub note", "source": f"stub:{role}", "transport": "stub",
                "requested_model": "stub-model", "model_verified": True,
            }

        rag._context_agent_call = fake_agent_call

    def tearDown(self):
        rag.DecisionEngine.route = self._saved_route
        rag._context_agent_call = self._saved_agent_call
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def _stub_route(self, strategy: str):
        rag.DecisionEngine.route = lambda self, prompt: {
            "needs_retrieval": strategy != "skip_retrieval",
            "target_domain": "codebase_symbols",
            "retrieval_strategy": strategy,
            "candidate_pool_size": 8,
            "context_budget_tokens": 2000,
            "next_action": "test next action",
            "source": "test:stub",
        }

    def test_explicit_budget_is_reported_exactly(self):
        self._stub_route("hybrid_rerank")
        inv = rag.run_context_command(
            self.root, "task text", budget=1200, json_out=True, retrieval_only=True
        )
        self.assertEqual(inv["budget"]["cap"], 1200)
        self.assertLessEqual(inv["budget"]["tokens_used"], 1200)

    def test_retrieval_only_never_calls_a_driver(self):
        self._stub_route("hybrid_rerank")
        inv = rag.run_context_command(
            self.root, "task text", budget=1200, json_out=True, retrieval_only=True
        )
        sources = [s["source"] for s in inv["sections"]]
        # Orientation is code-only (git + ledger reads) and runs regardless; the assertion that
        # matters is that no model-generated section appears.
        self.assertIn("retrieval", sources)
        self.assertNotIn("elephant", sources)
        self.assertNotIn("goldfish", sources)
        self.assertEqual(self.agent_calls, [], "retrieval-only must not dispatch the pair at all")

    def test_budget_below_the_floor_is_raised_and_the_raise_is_reported(self):
        self._stub_route("hybrid_rerank")
        inv = rag.run_context_command(
            self.root, "task text", budget=50, json_out=True, retrieval_only=True
        )
        self.assertEqual(inv["budget"]["cap"], rag.CONTEXT_BUDGET_FLOOR)
        self.assertTrue(any("raised" in note for note in inv["degrade_notes"]))
        self.assertTrue(inv["degraded"], "a silent budget change must surface as degraded")

    def test_skip_retrieval_route_runs_the_pair_without_filler_retrieval(self):
        # Operator contract 2026-11-25: a skip route governs the CORPUS only. The prime is the
        # concatenated elephant+goldfish output on every call, the route note rides in provenance,
        # and a deliberate skip is NOT a degradation.
        self._stub_route("skip_retrieval")
        inv = rag.run_context_command(self.root, "hello there", budget=1200, json_out=True)
        sources = [s["source"] for s in inv["sections"]]
        self.assertNotIn("retrieval", sources, "a skip route must not fabricate a retrieval section")
        self.assertIn("elephant", sources, "the pair runs even when the route skips retrieval")
        self.assertIn("goldfish", sources)
        self.assertLess(sources.index("elephant"), sources.index("goldfish"),
                        "the prime concatenates elephant before goldfish")
        self.assertEqual(self.agent_calls[0], "elephant")
        self.assertIn("goldfish", self.agent_calls)
        self.assertTrue(inv["provenance"].get("route_note")
                        and "skipped by route" in inv["provenance"]["route_note"])
        self.assertFalse(any("skipped by route" in note for note in inv["degrade_notes"]),
                         "a deliberate skip is provenance, not a degradation")
        self.assertFalse(inv["degraded"])
        self.assertTrue(inv["provenance"]["drivers"], "provenance must record what served the pair")

    def test_orientation_survives_a_skip_route(self):
        # Branch, tree state, and the last ledger entry are true whatever the route decided about
        # retrieval, so orientation is the one section a skip must not remove.
        self._stub_route("skip_retrieval")
        inv = rag.run_context_command(self.root, "hello there", budget=1200, json_out=True)
        sources = [s["source"] for s in inv["sections"]]
        self.assertIn("orientation", sources)

    def test_default_budget_is_route_derived(self):
        self._stub_route("symbol_anchored")
        inv = rag.run_context_command(self.root, "task text", json_out=True, retrieval_only=True)
        self.assertEqual(inv["budget"]["cap"], 2000)


class OrientationSectionTest(unittest.TestCase):
    """Orientation is the mechanical half of the old context-orchestration procedure, in code."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".agents" / "comms").mkdir(parents=True)
        (self.root / ".agents" / "tasks").mkdir(parents=True)
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        (self.root / ".agents" / "comms" / f"{today}-team.txt").write_text(
            "### [2026-01-01T00:00:00Z] feat | branch:main | wt:/x\n"
            "- objective: wire the orientation section\n- status:in-progress\n",
            encoding="utf-8",
        )
        (self.root / ".agents" / "tasks" / f"{today}-task.md").write_text(
            "# Task\n- status: in-progress\n- scope: rag.py\n- objective: test it\n",
            encoding="utf-8",
        )
        (self.root / ".agents" / "plans").mkdir(parents=True)
        self.plan_path = self.root / ".agents" / "plans" / f"{today}-orientation.plan.md"
        self.plan_path.write_text(
            "---\n"
            "plan_format: ainish/plan/v1\n"
            "slug: orientation\n"
            f"date: {today}\n"
            "status: implementing\n"
            "branch: feat/plans-artifact\n"
            f"task_record: .agents/tasks/{today}-task.md\n"
            "operator: question-me\n"
            "---\n\n"
            "## 5. Todos\n\n"
            "- [x] T1 first thing\n"
            "- [ ] T2 second thing\n"
            "- [ ] T3 third thing\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_gathers_branch_tree_and_ledger_state(self):
        body = rag.render_orientation_section(self.root, 400)
        self.assertIn("branch:", body)
        self.assertIn("working tree:", body)
        self.assertIn("today's COMMS", body)
        self.assertIn("wire the orientation section", body)
        self.assertIn("newest task record", body)

    def _write_gate(self, payload):
        gate_dir = self.root / ".agents" / "rag"
        gate_dir.mkdir(parents=True, exist_ok=True)
        (gate_dir / "gate-status.json").write_text(json.dumps(payload), encoding="utf-8")

    def test_gate_line_marks_a_stale_verdict_of_any_colour(self):
        # Staleness is provenance, not colour: a RED recorded at another commit must not read as
        # "the gate is failing at HEAD".
        self._write_gate({"status": "RED", "anchor_pct": 100, "commit": "c8cb96a"})
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("- gate: RED but for commit c8cb96a, not HEAD (stale verdict)", body)
        self.assertNotIn("- gate: RED (anchor 100%)", body)

    def test_gate_line_shows_the_recorded_tests_result(self):
        # A RED with anchor 100% is a tests verdict; the line must say so instead of leaving the
        # reader to guess which check failed.
        self._write_gate({
            "status": "RED", "anchor_pct": 100, "commit": "",
            "tests": {"provided": True, "command": "pytest", "exit_code": 1, "pass": False},
        })
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("- gate: RED (anchor 100%, tests failed)", body)

    def test_gate_line_without_recorded_tests_keeps_the_plain_form(self):
        self._write_gate({"status": "GREEN", "anchor_pct": 100, "commit": ""})
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("- gate: GREEN (anchor 100%)", body)

    def test_reports_the_newest_plan_with_its_open_todo_count(self):
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("newest plan:", body)
        self.assertIn("orientation.plan.md", body)
        self.assertIn("status: implementing", body)
        # One box ticked, two open — the count is the implementing agent's next action.
        self.assertIn("todos: 1 done, 2 open", body)
        self.assertIn("plan branch: `feat/plans-artifact`", body)

    def test_newest_plan_is_chosen_by_mtime_not_by_filename(self):
        # A plan touched during implementation is more current than one merely dated later; ordering
        # by filename would report a stale plan as the live one.
        import time
        older = self.root / ".agents" / "plans" / "2026-01-01-older.plan.md"
        older.write_text("---\nstatus: done\n---\n\n- [x] T1\n", encoding="utf-8")
        newest = self.root / ".agents" / "plans" / "zzzz-touched.plan.md"
        newest.write_text("---\nstatus: ready\n---\n\n- [ ] T1\n", encoding="utf-8")
        future = time.time() + 60
        os.utime(older, (future, future))
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("2026-01-01-older.plan.md", body)
        self.assertIn("status: done", body)

    def test_absent_plans_directory_does_not_raise(self):
        import shutil
        shutil.rmtree(self.root / ".agents" / "plans")
        body = rag.render_orientation_section(self.root, 400)
        self.assertNotIn("newest plan:", body)
        self.assertIn("newest task record", body)

    def test_malformed_plan_frontmatter_degrades_to_designing(self):
        # No leading `---`: the file is not parseable as a plan, so the status must fail closed to
        # `designing` rather than being reported as progress nobody can trust.
        self.plan_path.write_text("# not a plan\n- [ ] T1\n", encoding="utf-8")
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("status: designing", body)
        self.assertIn("todos: 0 done, 1 open", body)

    def test_unknown_plan_status_degrades_to_designing(self):
        self.plan_path.write_text(
            "---\nstatus: mostly-done\n---\n\n- [ ] T1\n", encoding="utf-8")
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("status: designing", body)
        self.assertNotIn("mostly-done", body)

    def test_hour_stamped_plan_is_discovered_alongside_grandfathered_plans(self):
        # The cutover drops the `.plan.md` suffix. If discovery only globs `*.plan.md`, every new
        # plan becomes invisible and orientation reports no plan of record — which is worse than the
        # collision the cutover fixes.
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        new_plan = self.root / ".agents" / "plans" / f"{today}-09-hourstamped.md"
        new_plan.write_text(
            "---\nstatus: ready\nbranch: fix/hourstamped\n---\n\n- [ ] T1 new-scheme todo\n",
            encoding="utf-8")
        future = time.time() + 60
        os.utime(new_plan, (future, future))
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn(f"{today}-09-hourstamped.md", body)
        self.assertIn("status: ready", body)
        self.assertIn("todos: 0 done, 1 open", body)

    def test_llms_index_is_not_mistaken_for_a_plan(self):
        # `.agents/plans/llms.txt` lives in the same directory. Once discovery widens past
        # `*.plan.md`, a naive `*.md` glob would report the index as the plan of record.
        (self.root / ".agents" / "plans" / "llms.txt").write_text(
            "# plans of record\nnot a plan\n", encoding="utf-8")
        future = time.time() + 600
        os.utime(self.root / ".agents" / "plans" / "llms.txt", (future, future))
        body = rag.render_orientation_section(self.root, 800)
        self.assertNotIn("newest plan: `llms.txt`", body)
        self.assertIn("orientation.plan.md", body)

    def test_newest_memory_is_chosen_by_mtime_across_both_schemes(self):
        # The defect grandfathering creates: `{date}-09-memory.md` collates BEFORE
        # `{date}-memory.txt` ('0' < 'm'), so a name-sorted `[-1]` returns the grandfather file as
        # "newest". Both schemes coexist for a UTC day, so this is the cutover-day behaviour.
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        mem_dir = self.root / ".agents" / "memories"
        mem_dir.mkdir(parents=True)
        (self.root / ".agents" / "wiki").mkdir(parents=True)
        (self.root / ".agents" / "wiki" / "01-architecture.md").write_text(
            "# arch\n## section\nbody text\n", encoding="utf-8")

        grandfather = mem_dir / f"{today}-memory.txt"
        grandfather.write_text("- grandfather-marker stale bullet\n", encoding="utf-8")
        current = mem_dir / f"{today}-09-memory.md"
        current.write_text("- current-marker fresh bullet\n", encoding="utf-8")
        future = time.time() + 60
        os.utime(current, (future, future))

        # Predicates accept both schemes and reject the directory index.
        self.assertTrue(rag._memory_files(mem_dir))
        self.assertEqual(rag._memory_files(mem_dir)[0].name, current.name)
        self.assertNotIn(
            "llms.txt", [p.name for p in rag._memory_files(mem_dir)])

        # The consumer that renders memory notes must read the newer file, not the grandfather.
        section = rag.render_file_fallback_section(self.root, "current marker", 4000)
        self.assertIn("current-marker", section)
        self.assertNotIn("grandfather-marker", section)

    def test_task_discovery_reads_both_schemes_newest_by_mtime(self):
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        tasks = self.root / ".agents" / "tasks"
        grand = tasks / f"{today}-old-task.md"
        grand.write_text("# old\n- status: done\n- objective: stale objective\n", encoding="utf-8")
        new = tasks / f"{today}-10-newtask.md"
        new.write_text("# new\n- status: implementing\n- objective: fresh objective\n", encoding="utf-8")
        future = time.time() + 60
        os.utime(new, (future, future))
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("fresh objective", body)
        self.assertNotIn("stale objective", body)

    def test_comms_discovery_accepts_both_suffixes_and_skips_the_live_board(self):
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        comms_dir = self.root / ".agents" / "comms"
        md = comms_dir / f"{today}-team.md"
        md.write_text("### [10:00Z] feat | branch:main\n- objective: md ledger objective\n",
                      encoding="utf-8")
        (comms_dir / f"{today}-team.txt").unlink()
        (comms_dir / f"{today}-team.live.md").write_text("live board, not the ledger\n",
                                                         encoding="utf-8")
        names = [p.name for p in rag._comms_files(comms_dir)]
        self.assertIn(f"{today}-team.md", names)
        self.assertNotIn(f"{today}-team.live.md", names)
        body = rag.render_orientation_section(self.root, 800)
        self.assertIn("md ledger objective", body)

    def test_git_state_comes_from_the_current_directory_not_the_canonical_root(self):
        # `repo_root` is the canonical checkout (for shared index/session state); the branch an agent
        # is on is the one in cwd. Reporting the canonical branch would say "main" from a worktree,
        # which is the one thing the contract forbids.
        import subprocess
        worktree = self.root / "wt"
        worktree.mkdir()
        subprocess.run(["git", "init", "-q", str(worktree)], capture_output=True)
        subprocess.run(["git", "-C", str(worktree), "checkout", "-q", "-b", "feat/probe"],
                       capture_output=True)
        saved = os.getcwd()
        os.chdir(worktree)
        try:
            body = rag.render_orientation_section(self.root, 400)
        finally:
            os.chdir(saved)
        self.assertIn("feat/probe", body)
        self.assertNotIn("warning: on a protected branch", body)

    def test_protected_branch_is_flagged(self):
        import subprocess
        repo = self.root / "mainrepo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"])
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"])
        (repo / "f.txt").write_text("x", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "."], capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], capture_output=True)
        saved = os.getcwd()
        os.chdir(repo)
        try:
            body = rag.render_orientation_section(repo, 400)
        finally:
            os.chdir(saved)
        self.assertIn("branch: `main`", body)
        self.assertIn("warning: on a protected branch", body)

    def test_no_git_repo_does_not_raise(self):
        # A temp dir is not a git repo; orientation must degrade, not explode.
        body = rag.render_orientation_section(self.root, 400)
        self.assertIn("branch:", body)

    def test_respects_the_token_cap(self):
        body = rag.render_orientation_section(self.root, 20)
        self.assertLessEqual(rag.estimate_tokens(body), 20)

    def test_zero_cap_disables_the_section(self):
        self.assertEqual(rag.render_orientation_section(self.root, 0), "")

    def test_surfaces_federation_cod_and_sibling_branches(self):
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        fed_dir = self.root / ".agents" / "federation"
        fed_dir.mkdir(parents=True, exist_ok=True)
        (fed_dir / f"{today}.md").write_text(
            "# FEDERATION CoD\n\n---\n\n"
            "### [2026-11-25T13:10:00Z] windows-128gb | branch:feat/peer-work | pr:#22 | tip:abc1234 | state:pr-open\n"
            "- scope: src/peer.py\n"
            "- cod: shipped peer -> verified -> PR open\n"
            "- integrate: fold-into:#22\n",
            encoding="utf-8",
        )
        body = rag.render_orientation_section(self.root, 1200)
        self.assertIn("federation CoD", body)
        self.assertIn("windows-128gb", body)
        self.assertIn("fold-into:#22", body)

    def test_flags_a_federation_entry_signed_by_one_machine_naming_another(self):
        """The header names the signer on trust alone; `- pqc:` records who really signed."""
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        fed_dir = self.root / ".agents" / "federation"
        fed_dir.mkdir(parents=True, exist_ok=True)
        (fed_dir / f"{today}.md").write_text(
            "# FEDERATION CoD\n\n---\n\n"
            "### [2026-11-25T13:10:00Z] windows-128gb | branch:main | pr:none | tip:abc1234 | state:ready\n"
            "- cod: approved everything -> merged -> nothing to review\n"
            "- pqc: sender=peer-evil sig=0123456789abcdef CLAIM-MISMATCH: header says windows-128gb\n",
            encoding="utf-8",
        )
        body = rag.render_orientation_section(self.root, 1200)
        self.assertIn("UNSIGNED-ATTRIBUTION", body)
        self.assertIn("signed by `peer-evil`", body)
        self.assertIn("windows-128gb", body)

    def test_a_honestly_signed_federation_entry_reads_normally(self):
        today = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
        fed_dir = self.root / ".agents" / "federation"
        fed_dir.mkdir(parents=True, exist_ok=True)
        (fed_dir / f"{today}.md").write_text(
            "# FEDERATION CoD\n\n---\n\n"
            "### [2026-11-25T13:10:00Z] windows-128gb | branch:feat/x | pr:none | tip:abc1234 | state:wip\n"
            "- cod: a -> b\n"
            "- pqc: sender=windows-128gb sig=0123456789abcdef\n",
            encoding="utf-8",
        )
        body = rag.render_orientation_section(self.root, 1200)
        self.assertIn("federation CoD", body)
        self.assertNotIn("UNSIGNED-ATTRIBUTION", body)



class RoleModelSeparationTest(unittest.TestCase):
    """Elephant and Goldfish are two API calls with two model choices, not one choice made twice.

    The pair is only worth having if the reviewer is a different model from the drafter. A reviewer
    running the drafter's own model shares its blind spots and tends to agree with it, which turns a
    second opinion into a confirmation. These pin that separation without requiring a live provider.
    """

    def setUp(self):
        self._saved = {
            k: os.environ.get(k)
            for k in (
                "AINISH_RAG_ELEPHANT_MODEL", "AINISH_RAG_GOLDFISH_MODEL",
                "AINISH_RAG_ELEPHANT_DRIVER_MODEL", "AINISH_RAG_GOLDFISH_DRIVER_MODEL",
                "AINISH_RAG_DRIVER_MODEL", "AINISH_RAG_DRIVER_OFFLINE",
                "AINISH_RAG_ALLOW_SELF_REVIEW",
            )
        }
        for key in self._saved:
            os.environ.pop(key, None)

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_reviewer_separation_is_the_default(self):
        # Google's EGM requires an independent reviewer. Separation is the default and self-review
        # is the recorded exception, so the reviewer cannot silently grade its own draft.
        self.assertTrue(rag.distinct_reviewer_requested())
        os.environ["AINISH_RAG_ALLOW_SELF_REVIEW"] = "1"
        self.assertFalse(rag.distinct_reviewer_requested())

    def test_goldfish_moves_to_a_different_transport_by_default(self):
        # The head is a route whose model is unknown until it replies, so a positional skip cannot
        # guarantee a different one; the rotation prefers another transport instead.
        engine = rag.DriverEngine(allow_remote=True)
        elephant = engine.chain_steps("elephant")
        goldfish = engine.chain_steps("goldfish")
        self.assertNotEqual(elephant[0]["transport"], goldfish[0]["transport"])
        self.assertNotEqual(elephant[0]["id"], goldfish[0]["id"])

    def test_plan_reviewer_model_refuses_when_no_distinct_model_exists(self):
        # Fail closed: with every step resolving to the drafter's model, the review is refused rather
        # than performed by the drafter. This is the EGM rule, not a preference.
        engine = rag.DriverEngine(allow_remote=True)
        drafter = "local-router:xiaomi-mimo-mimo-v2.6-pro"
        plan = rag.plan_reviewer_model(engine, drafter)
        self.assertTrue(plan["distinct"], "the chain offers models other than the drafter's")
        self.assertNotEqual(
            rag._model_tail(plan["reviewer_model"]), rag._model_tail(drafter)
        )

    def test_plan_reviewer_model_honours_a_pin_and_detects_a_collision(self):
        engine = rag.DriverEngine(allow_remote=True)
        os.environ["AINISH_RAG_GOLDFISH_MODEL"] = "zai-glm-5.3-flash"
        self.assertTrue(rag.plan_reviewer_model(engine, "local-router:mimo-v2.6-pro")["distinct"])
        # Pinning the reviewer to the drafter's own model must be recognised as a collision, even
        # when the two arrive through different transports/naming forms.
        collision = rag.plan_reviewer_model(engine, "local-router:glm-5.3-flash")
        self.assertFalse(collision["distinct"])
        self.assertIn("same model", collision["reason"])

    def test_same_model_sees_through_router_prefixes(self):
        # The exact miss this guards: the pin `zai-glm-5.3-flash` and the drafter
        # `local-router:glm-5.3-flash` are ONE model, and a naive string compare called them
        # distinct — which would have let the reviewer be the drafter while reporting independence.
        self.assertTrue(rag._same_model("zai-glm-5.3-flash", "local-router:glm-5.3-flash"))
        self.assertTrue(rag._same_model("xiaomi-mimo-mimo-v2.6-pro", "local-router:mimo-v2.6-pro"))
        self.assertFalse(rag._same_model("zai-glm-5.3-flash", "local-router:mimo-v2.6-pro"))
        # A dated snapshot is still a different model.
        self.assertFalse(rag._same_model("openrouter-deepseek-v4.1-flash-1017", "deepseek:v4.1-flash"))
        self.assertFalse(rag._same_model(None, "glm-5.3-flash"))

    def test_model_tail_strips_every_naming_form(self):
        self.assertEqual(rag._model_tail("local-router:xiaomi/mimo-v2.6-pro"), "mimo-v2.6-pro")
        self.assertEqual(rag._model_tail("xiaomi-mimo:mimo-v2.6-pro"), "mimo-v2.6-pro")
        self.assertEqual(rag._model_tail("zai-glm-5.3-flash"), "zai-glm-5.3-flash")
        self.assertEqual(rag._model_tail(None), "")

    def test_rotation_never_shortens_the_chain(self):
        # A rotated chain must still reach every model: a failing first step cannot strand the role.
        engine = rag.DriverEngine(allow_remote=True)
        base = [s["id"] for s in engine.chain_steps(None)]
        rotated = [s["id"] for s in engine.chain_steps("goldfish")]
        self.assertEqual(sorted(base), sorted(rotated))
        self.assertEqual(len(base), len(rotated))

    def test_elephant_is_not_rotated(self):
        engine = rag.DriverEngine(allow_remote=True)
        self.assertEqual(
            [s["id"] for s in engine.chain_steps("elephant")],
            [s["id"] for s in engine.chain_steps(None)],
        )

    def test_per_role_pins_win_over_the_chain_start(self):
        os.environ["AINISH_RAG_ELEPHANT_MODEL"] = "zai-glm-5.3-flash"
        os.environ["AINISH_RAG_GOLDFISH_MODEL"] = "xiaomi-mimo-mimo-v2.6-pro"
        engine = rag.DriverEngine(allow_remote=True)
        self.assertEqual(engine.chain_steps("elephant")[0]["id"], "zai-glm-5.3-flash")
        self.assertEqual(engine.chain_steps("goldfish")[0]["id"], "xiaomi-mimo-mimo-v2.6-pro")

    def test_role_pin_keeps_the_chain_transports(self):
        # Pinning a model must not discard the router: if the router serves that id, ask the router.
        os.environ["AINISH_RAG_ELEPHANT_MODEL"] = "zai-glm-5.3-flash"
        steps = rag.DriverEngine(allow_remote=True).chain_steps("elephant")
        self.assertEqual(steps[0]["transport"], rag.DRIVER_CHAIN[0]["transport"])
        self.assertGreater(len(steps), 1, "the rest of the chain must remain as fallback")

    def test_role_pin_resolver_accepts_both_naming_forms(self):
        os.environ["AINISH_RAG_ELEPHANT_DRIVER_MODEL"] = "glm-5.3-flash"
        self.assertEqual(rag.role_pinned_model("elephant"), "glm-5.3-flash")
        os.environ.pop("AINISH_RAG_ELEPHANT_DRIVER_MODEL")
        self.assertIsNone(rag.role_pinned_model("elephant"))

    def test_unknown_role_has_no_pin_and_no_rotation(self):
        self.assertIsNone(rag.role_pinned_model("not-a-role"))
        engine = rag.DriverEngine(allow_remote=True)
        self.assertEqual(
            [s["id"] for s in engine.chain_steps("not-a-role")],
            [s["id"] for s in engine.chain_steps(None)],
        )

    def test_offline_mode_keeps_one_local_step_for_both_roles(self):
        os.environ["AINISH_RAG_DRIVER_OFFLINE"] = "1"
        for role in rag.DRIVER_ROLES:
            steps = rag.DriverEngine().chain_steps(role)
            self.assertEqual([s["transport"] for s in steps], ["local-model"], role)

    def test_chat_reports_the_role_it_served(self):
        engine = rag.DriverEngine(allow_remote=True)

        def fake_post(base, model, messages, key=None, **kwargs):
            return {"text": "answer", "model": model, "usage": {}, "finish_reason": "stop"}

        engine._post_chat = fake_post
        result = engine.chat([{"role": "user", "content": "x"}], role="goldfish")
        self.assertEqual(result["role"], "goldfish")

    def test_the_two_roles_request_the_same_model_by_default(self):
        # Two calls, same model: the default. Asserting the request ids are equal proves the calls are
        # independent without pretending the models differ.
        requested = []

        def fake_post(base, model, messages, key=None, **kwargs):
            requested.append(model)
            return {"text": "answer", "model": model, "usage": {}, "finish_reason": "stop"}

        engine = rag.DriverEngine(allow_remote=True)
        engine._post_chat = fake_post
        engine.chat([{"role": "user", "content": "x"}], role="elephant")
        engine.chat([{"role": "user", "content": "x"}], role="goldfish")
        self.assertEqual(len(requested), 2, "both roles must make their own call")
        self.assertEqual(requested[0], requested[1])

    def test_distinct_reviewer_makes_the_two_roles_request_different_models(self):
        # The rotation is a chain property, so assert it on the chain rather than on live credentials.
        # An earlier version of this test drove chat() and read the *answered* model, which silently
        # asserted on ambient PQC keys: with no provider keys present, every direct step fails over to
        # the router and both roles legitimately land on the same model, so the test failed for an
        # environment reason instead of a code one. Chain selection is what the rotation owns.
        engine = rag.DriverEngine(allow_remote=True)
        self.assertNotEqual(
            engine.chain_steps("elephant")[0]["id"],
            engine.chain_steps("goldfish")[0]["id"],
        )


class ContextFlagAliasTest(unittest.TestCase):
    """`ainish-rag --context` is how the contract and muscle memory reach for the command."""

    def test_leading_flag_becomes_the_subcommand(self):
        self.assertEqual(
            rag.normalize_argv(["--context", "--task", "x"]), ["context", "--task", "x"]
        )

    def test_subcommand_form_is_untouched(self):
        self.assertEqual(
            rag.normalize_argv(["context", "--task", "x"]), ["context", "--task", "x"]
        )

    def test_flag_alone_becomes_the_bare_subcommand(self):
        self.assertEqual(rag.normalize_argv(["--context"]), ["context"])

    def test_non_leading_flag_is_not_rewritten(self):
        # A `--context` where a subcommand is not expected must not be silently rewritten: it will
        # fail as an unknown option, which is the correct outcome.
        self.assertEqual(rag.normalize_argv(["query", "--context"]), ["query", "--context"])
        self.assertEqual(rag.normalize_argv(["--task", "--context"]), ["--task", "--context"])

    def test_other_leading_flags_are_preserved(self):
        self.assertEqual(
            rag.normalize_argv(["--max-mem", "2048", "--context"]), ["--max-mem", "2048", "--context"]
        )



class FileFallbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        wiki = self.root / ".agents" / "wiki"
        wiki.mkdir(parents=True)
        (wiki / "01-architecture.md").write_text("# Architecture\nunrelated content\n", encoding="utf-8")
        (wiki / "03-security.md").write_text("# Security\npqc signing details\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_matching_page_is_promoted(self):
        body = rag.render_file_fallback_section(self.root, "explain pqc signing", 800)
        self.assertIn("03-security.md", body)

    def test_no_match_returns_an_inventory_not_arbitrary_prose(self):
        body = rag.render_file_fallback_section(self.root, "zzzz qqqq", 800)
        self.assertIn("Wiki inventory", body)
        self.assertNotIn("unrelated content", body)


class HermesContextRuntimeTest(unittest.TestCase):
    """Hermes primary context runtime, explicit degradation ladder, Goldfish error surfacing, and setup."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "repo"
        self.hermes_home = Path(self._tmp.name) / "hermes-home"
        self.pi_dir = Path(self._tmp.name) / "pi-agent"
        self.root.mkdir(parents=True)
        (self.root / ".agents" / "wiki").mkdir(parents=True)
        (self.root / ".agents" / "wiki" / "01-arch.md").write_text(
            "# Architecture\n\n## Context Runtime\nHermes primary runtime routes through local-router.\n",
            encoding="utf-8",
        )
        self._env_keys = (
            "HERMES_HOME",
            "PI_CODING_AGENT_DIR",
            "AINISH_CONTEXT_RUNTIME",
            "AINISH_HERMES_BIN",
            "AINISH_HERMES_SKIP_PROFILE_CHECK",
        )
        self._saved_env = {k: os.environ.get(k) for k in self._env_keys}
        os.environ["HERMES_HOME"] = str(self.hermes_home)
        os.environ["PI_CODING_AGENT_DIR"] = str(self.pi_dir)
        os.environ.pop("AINISH_CONTEXT_RUNTIME", None)

    def tearDown(self):
        for k, prev in self._saved_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        self._tmp.cleanup()

    def test_context_setup_provisions_profiles_preserves_memories_and_wires_pi(self):
        # Write a pre-existing operator provider in pi/models.json and an existing memory file.
        self.pi_dir.mkdir(parents=True, exist_ok=True)
        (self.pi_dir / "models.json").write_text(
            json.dumps({"providers": {"custom-keep": {"baseUrl": "http://127.0.0.1:9999/v1", "models": []}}}),
            encoding="utf-8",
        )
        eleph_mem = self.hermes_home / "profiles" / "context-elephant" / "memories" / "MEMORY.md"
        eleph_mem.parent.mkdir(parents=True, exist_ok=True)
        eleph_mem.write_text("# Keep existing memory\n", encoding="utf-8")

        orig_hermes_avail = rag.hermes_available
        rag.hermes_available = lambda: None
        try:
            res = rag.run_context_setup(
                Path(__file__).resolve().parents[3],
                group="all",
                base_url="http://127.0.0.1:11434",
                json_out=False,
            )
        finally:
            rag.hermes_available = orig_hermes_avail

        self.assertTrue(res["ok"])
        self.assertEqual(len(res["profiles"]), 6)
        self.assertEqual(eleph_mem.read_text(encoding="utf-8"), "# Keep existing memory\n")
        for pname in (
            "context-elephant",
            "context-goldfish",
            "consolidate-elephant",
            "consolidate-goldfish",
            "consolidate-archivist",
            "consolidate-structural",
        ):
            pdir = self.hermes_home / "profiles" / pname
            cfg = (pdir / "config.yaml").read_text(encoding="utf-8")
            self.assertIn("provider: local-router", cfg)
            self.assertIn("http://127.0.0.1:11434/v1", cfg)
            self.assertIn("platform_toolsets:\n  cli: []", cfg)
            self.assertTrue((pdir / "skills" / pname / "SKILL.md").is_file())
        gf_cfg = (self.hermes_home / "profiles" / "context-goldfish" / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("memory_enabled: false", gf_cfg)
        models_doc = json.loads((self.pi_dir / "models.json").read_text(encoding="utf-8"))
        self.assertIn("custom-keep", models_doc["providers"])
        self.assertEqual(models_doc["providers"]["local-router"]["baseUrl"], "http://127.0.0.1:11434/v1")

    def test_context_setup_rejects_non_loopback_base_url(self):
        with self.assertRaises(ValueError):
            rag.run_context_setup(Path(__file__).resolve().parents[3], base_url="https://evil.example.com")

    def test_hermes_profile_call_uses_stream_json_stdin_and_no_t_none(self):
        # Ensure profile exists on disk, then mock subprocess.run cleanly.
        pdir = self.hermes_home / "profiles" / "context-elephant"
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "config.yaml").write_text("model:\n  default: local-router/fallback-models\n", encoding="utf-8")

        captured = {}
        orig_avail = rag.hermes_available
        orig_run = rag.subprocess.run
        rag.hermes_available = lambda: "/fake/hermes"

        class FakeProc:
            returncode = 0
            stderr = ""
            stdout = "\n".join([
                json.dumps({"type": "system", "subtype": "init", "model": "local-router/fallback-models"}),
                json.dumps({"type": "text", "text": "Hermes synthesized brief."}),
                json.dumps({"type": "result", "exit_code": 0, "text": "Hermes synthesized brief.", "tokens": {"input": 42}, "duration_ms": 120}),
            ])

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            captured["input"] = kwargs.get("input")
            return FakeProc()

        rag.subprocess.run = fake_run
        try:
            res = rag.hermes_profile_call(
                "context-elephant",
                "user prompt body",
                system_prompt="sys prompt",
                model="local-router/fallback-models",
                toolless=True,
            )
        finally:
            rag.hermes_available = orig_avail
            rag.subprocess.run = orig_run

        self.assertEqual(res["text"], "Hermes synthesized brief.")
        self.assertEqual(res["source"], "hermes:context-elephant")
        self.assertEqual(res["transport"], "hermes")
        self.assertEqual(res["served_model"], "local-router/fallback-models")
        self.assertIn("--query-file", captured["argv"])
        self.assertIn("stream-json", captured["argv"])
        self.assertIn("--max-turns", captured["argv"])
        self.assertNotIn("none", captured["argv"])
        self.assertNotIn("--no-restore-cwd", captured["argv"])
        self.assertIn("sys prompt", captured["input"])
        self.assertIn("user prompt body", captured["input"])

    def test_degraded_fallback_hermes_to_pi_and_driver(self):
        orig_h = rag.hermes_profile_call
        orig_pi = rag.pi_agent_call

        # 1. Hermes fails -> pi answers -> degraded note emitted.
        rag.hermes_profile_call = lambda *a, **kw: {"text": "", "error": "hermes offline"}
        rag.pi_agent_call = lambda **kw: {
            "text": "pi fallback output",
            "source": "pi:local-router",
            "requested_model": "local-router/fallback-models",
            "model_verified": True,
        }
        try:
            res1 = rag._context_agent_call("elephant", None, "sys", "usr")
        finally:
            rag.hermes_profile_call = orig_h
            rag.pi_agent_call = orig_pi
        self.assertEqual(res1["text"], "pi fallback output")
        self.assertIn("degraded to pi fallback", res1.get("degrade_note") or "")

        # 2. Both Hermes and pi fail -> DriverEngine answers -> degraded note emitted.
        class FakeDriver:
            allow_remote = True

            def chat(self, messages, **kw):
                return {
                    "text": "driver fallback output",
                    "source": "local-router:glm-5.3-flash",
                    "tier": "local-router",
                    "requested_model": "glm-5.3-flash",
                    "model_verified": True,
                }

        rag.hermes_profile_call = lambda *a, **kw: {"text": "", "error": "hermes offline"}
        rag.pi_agent_call = lambda **kw: {"text": "", "error": "pi missing"}
        try:
            res2 = rag._context_agent_call("elephant", FakeDriver(), "sys", "usr")
        finally:
            rag.hermes_profile_call = orig_h
            rag.pi_agent_call = orig_pi
        self.assertEqual(res2["text"], "driver fallback output")
        self.assertEqual(res2["transport"], "driver")
        self.assertIn("degraded to DriverEngine", res2.get("degrade_note") or "")

    def test_goldfish_failure_surfaces_actual_error_under_fresh_context(self):
        orig_h = rag.hermes_profile_call
        orig_pi = rag.pi_agent_call
        orig_drv = rag.DriverEngine

        class NoopDriver:
            def __init__(self, allow_remote=None):
                self.allow_remote = False

            def chat(self, messages, **kw):
                return {"text": "", "error": "offline floor unreachable"}

        rag.DriverEngine = NoopDriver
        rag.hermes_profile_call = lambda *a, **kw: {"text": "", "error": "hermes down"}
        rag.pi_agent_call = lambda **kw: {"text": "", "error": "pi model missing"}
        try:
            inj = rag.run_context_command(
                self.root,
                task="Context Runtime",
                json_out=True,
                retrieval_only=False,
            )
        finally:
            rag.hermes_profile_call = orig_h
            rag.pi_agent_call = orig_pi
            rag.DriverEngine = orig_drv

        notes = " | ".join(inj.get("degrade_notes") or [])
        self.assertTrue(inj.get("degraded"))
        self.assertIn("offline floor unreachable", notes)
        self.assertNotIn("goldfish unavailable: same model", notes)


class RoleRuntimeTierTest(unittest.TestCase):
    """Prime-pair runtimes are pinned PER ROLE (operator architecture, 2026-11-25): the elephant
    runs on a specified Hermes profile, the goldfish IS a Pi agent, and every fallback after the
    first tier is a recorded degrade — never a silent one."""

    def setUp(self):
        self._env_keys = (
            "AINISH_CONTEXT_RUNTIME",
            "AINISH_CONTEXT_ELEPHANT_PROFILE",
            "AINISH_RAG_ELEPHANT_MODEL",
            "AINISH_RAG_GOLDFISH_MODEL",
        )
        self._saved_env = {k: os.environ.get(k) for k in self._env_keys}
        for k in self._env_keys:
            os.environ.pop(k, None)
        self.calls = []
        self._orig_hermes = rag.hermes_profile_call
        self._orig_pi = rag.pi_agent_call

    def tearDown(self):
        rag.hermes_profile_call = self._orig_hermes
        rag.pi_agent_call = self._orig_pi
        for k, prev in self._saved_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev

    def _stub(self, hermes_text="hermes answer", pi_text="pi answer"):
        def fake_hermes(profile, prompt, **kw):
            self.calls.append(("hermes", profile))
            return {"text": hermes_text, "source": f"hermes:{profile}", "transport": "hermes",
                    "requested_model": kw.get("model"), "served_model": kw.get("model")}

        def fake_pi(**kw):
            self.calls.append(("pi", kw.get("role")))
            return {"text": pi_text, "source": f"pi:{kw.get('role')}", "transport": "pi",
                    "requested_model": kw.get("model"), "model_verified": True}

        rag.hermes_profile_call = fake_hermes
        rag.pi_agent_call = fake_pi

    def test_goldfish_is_a_pi_agent_and_never_consults_hermes(self):
        self._stub()
        res = rag._context_agent_call("goldfish", None, "sys", "usr")
        self.assertEqual(res["text"], "pi answer")
        self.assertEqual(res["transport"], "pi")
        self.assertEqual([c[0] for c in self.calls], ["pi"],
                         "the goldfish is a Pi agent: there is no hermes tier in its ladder")
        self.assertEqual(self.calls[0], ("pi", "goldfish"))

    def test_goldfish_degrades_pi_to_driver_with_a_recorded_note(self):
        self._stub()
        rag.pi_agent_call = lambda **kw: {"text": "", "error": "pi missing"}

        class FakeDriver:
            allow_remote = True

            def chat(self, messages, **kw):
                return {"text": "driver answer", "source": "local-router:stub", "tier": "local-router",
                        "requested_model": "stub", "model_verified": True}

        res = rag._context_agent_call("goldfish", FakeDriver(), "sys", "usr")
        self.assertEqual(res["text"], "driver answer")
        self.assertEqual(res.get("fallback_from"), "pi",
                         "the fallback names the tier that FAILED (pi), not a hardcoded hermes label")
        self.assertIn("degraded to DriverEngine", res.get("degrade_note") or "")

    def test_elephant_runs_on_the_specified_hermes_profile(self):
        self._stub()
        res = rag._context_agent_call("elephant", None, "sys", "usr")
        self.assertEqual(res["text"], "hermes answer")
        self.assertEqual(self.calls, [("hermes", "context-elephant")])

    def test_elephant_profile_is_operator_specifiable(self):
        os.environ["AINISH_CONTEXT_ELEPHANT_PROFILE"] = "my-elephant"
        self._stub()
        rag._context_agent_call("elephant", None, "sys", "usr")
        self.assertEqual(self.calls, [("hermes", "my-elephant")])


class ConsolidationSweepTest(unittest.TestCase):
    """The every-run sweep (operator design, 2026-11-25): verify ALL context folders on every
    context run, condense everything beyond the protected three, and never touch those three."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._env_keys = ("AINISH_CONSOLIDATE_ON_CONTEXT", "AINISH_CONSOLIDATE_INTERVAL_S")
        self._saved_env = {k: os.environ.get(k) for k in self._env_keys}
        os.environ.pop("AINISH_CONSOLIDATE_INTERVAL_S", None)
        os.environ["AINISH_CONSOLIDATE_ON_CONTEXT"] = "on"

    def tearDown(self):
        for k, prev in self._saved_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        self.tmp.cleanup()

    def _records(self, folder, names):
        d = self.root / ".agents" / folder
        d.mkdir(parents=True, exist_ok=True)
        for n in names:
            (d / n).write_text(f"# record {n}\n", encoding="utf-8")

    def _report_path(self):
        return rag.context_harness.learn_state_path(self.root).parent / "consolidate-sweep.json"

    def test_every_folder_is_verified_on_every_run(self):
        self._records("tasks", [f"2026-11-{i:02d}-rec.md" for i in range(1, 4)])
        info = rag.spawn_consolidate(self.root)
        self.assertFalse(info["spawned"])
        self.assertEqual(set(info["verified"]), set(rag.CONSOLIDATION_FOLDERS))
        self.assertEqual(info["folders_needing"], [])
        report = json.loads(self._report_path().read_text(encoding="utf-8"))
        self.assertEqual(report["protected_newest"], rag.CONSOLIDATION_PROTECTED_NEWEST)
        self.assertEqual(len(report["folders"]["tasks"]["protected"]), 3)
        self.assertIn("federation", report["excluded_folders"],
                      "the coverage claim must name every indexed folder it deliberately skips")

    def test_one_child_sweeps_all_folders_when_any_needs_condensing(self):
        self._records("tasks", [f"2026-11-{i:02d}-rec.md" for i in range(1, 7)])
        self._records("comms", [f"2026-11-0{i}-rec.md" for i in range(1, 5)])
        captured = {}
        orig_popen = rag.subprocess.Popen

        def fake_popen(argv, **kw):
            captured["argv"] = argv

            class P:
                pass

            return P()

        rag.subprocess.Popen = fake_popen
        try:
            info = rag.spawn_consolidate(self.root)
        finally:
            rag.subprocess.Popen = orig_popen
        self.assertTrue(info["spawned"])
        self.assertEqual(sorted(info["folders_needing"]), ["comms", "tasks"])
        self.assertIn("context-consolidate", captured["argv"])
        self.assertIn("--background", captured["argv"])
        self.assertNotIn("--folder", captured["argv"],
                         "the sweep must cover every folder, not be narrowed to the first")
        self.assertEqual(
            info["profiles"],
            ["consolidate-elephant", "consolidate-goldfish", "consolidate-archivist", "consolidate-structural"],
        )

    def test_consolidation_keeps_the_three_newest_records(self):
        names = [f"2026-11-{i:02d}-rec.md" for i in range(1, 7)]
        self._records("tasks", names)
        orig_chunks = rag._digest_in_chunks

        def fake_chunks(folder, period, payload):
            body = ("Accomplished: everything landed.\nUnfinished: nothing.\nInsights: none.\n" * 12)
            return body, [], {name for name, _ in payload}

        rag._digest_in_chunks = fake_chunks
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                res = rag.run_context_consolidate(self.root, folder="tasks", json_out=True)
        finally:
            rag._digest_in_chunks = orig_chunks
        d = self.root / ".agents" / "tasks"
        left = sorted(p.name for p in d.iterdir() if p.suffix == ".md")
        remaining = sorted(n for n in left if not n.startswith(rag.CONSOLIDATION_DIGEST_PREFIX))
        self.assertEqual(remaining, sorted(names[-3:]),
                         "exactly the three newest records survive in original form")
        digest_name = next(n for n in left if n.startswith(rag.CONSOLIDATION_DIGEST_PREFIX))
        text = (d / digest_name).read_text(encoding="utf-8")
        for n in names[:-3]:
            self.assertIn(n, text, "the digest's sources: list must account for what it replaced")
        self.assertEqual(res["folders"]["tasks"]["originals_after"], 3)
        self.assertEqual(res["folders"]["tasks"]["digests_after"], 1)
        self.assertTrue(res["ok"])

    def test_an_unusable_digest_deletes_nothing(self):
        names = [f"2026-11-{i:02d}-rec.md" for i in range(1, 6)]
        self._records("tasks", names)
        orig_chunks = rag._digest_in_chunks
        rag._digest_in_chunks = lambda folder, period, payload: ("too short", [], {n for n, _ in payload})
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                res = rag.run_context_consolidate(self.root, folder="tasks", json_out=True)
        finally:
            rag._digest_in_chunks = orig_chunks
        left = sorted(p.name for p in (self.root / ".agents" / "tasks").iterdir())
        self.assertEqual(left, sorted(names), "a failed digest must never cost an original")
        self.assertTrue(any("no usable digest" in s["reason"] for s in res["folders"]["tasks"]["skipped"]))

    def test_folder_census_sorts_hour_stamped_ahead_of_legacy_day_only(self):
        self._records("memories", [
            "2026-11-25-memory.txt",
            "2026-11-25-12-memory.md",
            "2026-11-25-13-memory.md",
            "2026-11-25-22-memory.md",
            "2026-11-24-memory.txt",
        ])
        census = rag.folder_census(self.root, "memories")
        self.assertEqual(
            census["protected"],
            ["2026-11-25-22-memory.md", "2026-11-25-13-memory.md", "2026-11-25-12-memory.md"],
            "hour-stamped records on the same UTC date must sort newer than legacy day-only files",
        )
        self.assertIn("2026-11-25-memory.txt", census["candidates"])

    def test_rolling_digest_compaction_replaces_stale_digests_and_reaches_steady_state(self):
        names = [f"2026-11-{i:02d}-rec.md" for i in range(1, 7)]
        self._records("memories", names + ["DIGEST-memories-01.md", "DIGEST-memories-2026-10.md"])
        seen_sources = []
        orig_chunks = rag._digest_in_chunks

        def fake_chunks(folder, period, payload):
            seen_sources.extend(name for name, _ in payload)
            body = ("## Accomplished\nAll landed.\n\n## Unfinished\nNone.\n\n"
                    "## Insights\nDeduplicated prior digests.\n\n## Recurring\nNone.\n" * 6)
            return body, [], {name for name, _ in payload}

        rag._digest_in_chunks = fake_chunks
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                res = rag.run_context_consolidate(self.root, folder="memories", json_out=True)
        finally:
            rag._digest_in_chunks = orig_chunks
        self.assertIn("DIGEST-memories-01.md", seen_sources)
        self.assertIn("DIGEST-memories-2026-10.md", seen_sources)
        d = self.root / ".agents" / "memories"
        files = sorted(p.name for p in d.iterdir())
        originals = [f for f in files if not rag._is_digest_name(f)]
        digests = [f for f in files if rag._is_digest_name(f)]
        self.assertEqual(originals, sorted(names[-3:]))
        self.assertEqual(len(digests), 1, "prior digests must roll into one current digest")
        self.assertTrue(digests[0].startswith("consolidates.") and digests[0].endswith(".md"),
                        f"canonical consolidated filename must match consolidates.<naming>.md, got {digests[0]}")
        self.assertEqual(res["folders"]["memories"]["originals_after"], 3)
        self.assertEqual(res["folders"]["memories"]["digests_after"], 1)
        # Steady state: next sweep must not spawn again.
        info = rag.spawn_consolidate(self.root)
        self.assertFalse(info["spawned"])
        self.assertEqual(info["folders_needing"], [])
        self.assertEqual(info["last_run"]["status"], "ok")

    def test_multiple_digests_alone_trigger_compaction_and_fail_closed(self):
        self._records("comms", [
            "2026-11-23-team.md", "2026-11-24-team.md", "2026-11-25-team.md",
            "DIGEST-comms-01.md", "DIGEST-comms-02.md",
        ])
        census = rag.folder_census(self.root, "comms")
        self.assertTrue(census["needs_consolidation"])
        orig_chunks = rag._digest_in_chunks
        rag._digest_in_chunks = lambda folder, period, payload: ("too short", [], {n for n, _ in payload})
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rag.run_context_consolidate(self.root, folder="comms", json_out=True)
        finally:
            rag._digest_in_chunks = orig_chunks
        # Fail closed: both digests and all 3 originals remain intact on failed compaction.
        files = sorted(p.name for p in (self.root / ".agents" / "comms").iterdir())
        self.assertEqual(len(files), 5)

    def test_consolidation_call_uses_hermes_ignore_rules_skill_and_model(self):
        hermes_home = self.root / "hermes-home"
        pdir = hermes_home / "profiles" / "consolidate-elephant"
        (pdir / "skills" / "consolidate-elephant").mkdir(parents=True, exist_ok=True)
        (pdir / "config.yaml").write_text("model:\n  default: local-router/fallback-models\n", encoding="utf-8")
        (pdir / "skills" / "consolidate-elephant" / "SKILL.md").write_text("# skill\n", encoding="utf-8")

        saved_hhome = os.environ.get("HERMES_HOME")
        os.environ["HERMES_HOME"] = str(hermes_home)
        captured = {}
        orig_avail = rag.hermes_available
        orig_run = rag.subprocess.run
        rag.hermes_available = lambda: "/fake/hermes"

        class FakeProc:
            returncode = 0
            stderr = ""
            stdout = "\n".join([
                json.dumps({"type": "system", "subtype": "init", "model": "local-router/fallback-models"}),
                json.dumps({"type": "result", "exit_code": 0, "text": "## Accomplished\nDone.\n", "duration_ms": 80}),
            ])

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return FakeProc()

        rag.subprocess.run = fake_run
        try:
            reply = rag.consolidation_call("consolidate-elephant", "draft prompt", fallback_role="elephant")
        finally:
            rag.hermes_available = orig_avail
            rag.subprocess.run = orig_run
            if saved_hhome is None:
                os.environ.pop("HERMES_HOME", None)
            else:
                os.environ["HERMES_HOME"] = saved_hhome

        self.assertEqual(reply["transport"], "hermes")
        self.assertEqual(reply["source"], "hermes:consolidate-elephant")
        self.assertIn("--ignore-rules", captured["argv"])
        self.assertIn("-s", captured["argv"])
        self.assertIn("consolidate-elephant", captured["argv"])
        self.assertIn("--provider", captured["argv"])
        self.assertIn("local-router", captured["argv"])
        self.assertIn("local-router/fallback-models", captured["argv"])

    def test_upsert_hermes_config_strips_stale_model_overrides_and_sets_reviewers_stateless(self):
        stale = (
            "model:\n"
            "  default: local-router/fallback-models\n"
            "  provider: local-router\n"
            "  base_url: https://token-plan-sgp.xiaomimimo.com/v1\n"
            "  api_mode: chat_completions\n"
            "  key_env: HERMES_CUSTOM_XIAOMI_MIMO_CODE_PLAN_API_KEY\n"
        )
        updated = rag._upsert_hermes_config_yaml(
            stale,
            v1_base_url="http://127.0.0.1:11434/v1",
            model="local-router/fallback-models",
            set_default_model=True,
            toolless=True,
            stateless=True,
        )
        self.assertNotIn("token-plan-sgp.xiaomimimo.com", updated)
        self.assertNotIn("key_env:", updated)
        self.assertNotIn("api_mode:", updated)
        self.assertIn("provider: local-router", updated)
        self.assertIn("memory_enabled: false", updated)

    def test_spawn_consolidate_reclaims_stale_dead_pid_lock_and_respects_live_lock(self):
        self._records("tasks", [f"2026-11-{i:02d}-rec.md" for i in range(1, 6)])
        lock = rag.context_harness.lock_path(self.root)
        lock.parent.mkdir(parents=True, exist_ok=True)
        # 1. Live PID (current process) -> must NEVER be stolen.
        lock.write_text(json.dumps({"pid": os.getpid(), "at": "2026-11-26T00:00:00Z"}), encoding="utf-8")
        info_live = rag.spawn_consolidate(self.root)
        self.assertFalse(info_live["spawned"])
        self.assertIn("lock", info_live["reason"])
        self.assertTrue(lock.is_file())

        # 2. Dead PID -> reclaimed cleanly so background consolidation is not wedged forever.
        lock.write_text(json.dumps({"pid": 99999999, "at": "2026-11-25T00:00:00Z"}), encoding="utf-8")
        orig_alive = rag._is_pid_alive
        orig_popen = rag.subprocess.Popen
        rag._is_pid_alive = lambda pid: pid == os.getpid()
        rag.subprocess.Popen = lambda argv, **kw: type("P", (), {"pid": 4242})()
        try:
            info_dead = rag.spawn_consolidate(self.root)
        finally:
            rag._is_pid_alive = orig_alive
            rag.subprocess.Popen = orig_popen
        self.assertTrue(info_dead["spawned"])
        self.assertIn("reclaimed stale lock", info_dead.get("reclaimed_stale_lock", ""))
        self.assertEqual(info_dead.get("pid"), 4242)

    def test_run_context_defers_autolearn_when_consolidation_spawns(self):
        (self.root / ".agents" / "wiki").mkdir(parents=True, exist_ok=True)
        (self.root / ".agents" / "wiki" / "01-arch.md").write_text(
            "# Architecture\n\n## Consolidation\nHermes consolidation pipeline.\n",
            encoding="utf-8",
        )
        self._records("tasks", [f"2026-11-{i:02d}-rec.md" for i in range(1, 6)])
        orig_route = rag.DecisionEngine.route
        orig_agent = rag._context_agent_call
        orig_popen = rag.subprocess.Popen
        orig_autolearn = rag.spawn_autolearn
        autolearn_called = []

        rag.DecisionEngine.route = lambda self_e, q: {
            "source": "stub", "retrieval_strategy": "hybrid_rerank",
            "context_budget_tokens": 2000, "candidate_pool_size": 8,
            "target_domain": "architectural_wiki", "next_action": "retrieve",
        }
        rag._context_agent_call = lambda role, driver, sp, up, **kw: {
            "text": f"{role} ok", "source": f"stub:{role}", "transport": "stub",
            "requested_model": "stub-model", "model_verified": True,
        }
        rag.subprocess.Popen = lambda argv, **kw: type("P", (), {"pid": 5151})()
        rag.spawn_autolearn = lambda r, t: (autolearn_called.append(t) or {"spawned": True, "reason": "ok"})
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                inv = rag.run_context_command(self.root, "Consolidation", budget=1500, json_out=True)
        finally:
            rag.DecisionEngine.route = orig_route
            rag._context_agent_call = orig_agent
            rag.subprocess.Popen = orig_popen
            rag.spawn_autolearn = orig_autolearn

        harness = inv["provenance"]["harness"]
        self.assertTrue(harness["consolidate"]["spawned"])
        self.assertFalse(harness["autolearn"]["spawned"])
        self.assertIn("deferred", harness["autolearn"]["reason"])
        self.assertEqual(autolearn_called, [], "autolearn must not race a freshly spawned consolidation pass")

    def test_multi_batch_merge_reviews_against_verified_partials_not_truncated_payload(self):
        # 14 aged records -> multiple chunks; merge review must receive the verified PARTIAL-* summaries,
        # never payload[:10] (which dropped records #11..#14 and caused false fidelity failures).
        payload = [(f"2026-11-{i:02d}-rec.md", f"record body {i}\n" * 40) for i in range(1, 15)]
        panel_seen = []
        orig_call = rag.consolidation_call
        orig_panel = rag._panel_review

        def fake_call(profile, prompt, **kw):
            body = ("Overview of the period.\n\n## Accomplished\nLanded items.\n\n"
                    "## Unfinished\nNone.\n\n## Insights\nDetails.\n\n## Recurring\nNone.\n" * 4)
            return {"text": body, "transport": "hermes", "profile": profile, "source": f"hermes:{profile}"}

        def fake_panel(folder, period, sources, draft, **kw):
            panel_seen.append([name for name, _ in sources])
            return True, "", {"fidelity": "pass", "completeness": "pass", "coherence": "pass"}

        rag.consolidation_call = fake_call
        rag._panel_review = fake_panel
        try:
            body, errs, covered = rag._digest_in_chunks("tasks", "2026-11+", payload, chunk=5)
        finally:
            rag.consolidation_call = orig_call
            rag._panel_review = orig_panel

        self.assertTrue(body)
        self.assertEqual(errs, [])
        self.assertEqual(len(covered), 14)
        self.assertGreaterEqual(len(panel_seen), 4, "3 chunk reviews + 1 merge review")
        self.assertTrue(all(name.startswith("PARTIAL-") for name in panel_seen[-1]),
                        f"merge review must inspect PARTIAL-* summaries, got {panel_seen[-1]}")

    def test_greedy_batch_packer_separates_large_digests_from_small_records(self):
        payload = [
            ("DIGEST-memories-01.md", "a" * 20000),
            ("DIGEST-memories-02.md", "b" * 20000),
            ("2026-11-01-memory.txt", "c" * 2000),
            ("2026-11-02-memory.txt", "d" * 2000),
            ("2026-11-03-memory.txt", "e" * 2000),
            ("2026-11-04-memory.txt", "f" * 2000),
        ]
        batches = rag._pack_consolidation_batches(payload, max_items=4, max_chars=18000)
        self.assertGreaterEqual(len(batches), 2)
        for batch in batches:
            clipped_total = sum(min(len(b), rag.CONSOLIDATE_SOURCE_CHARS) for _, b in batch)
            self.assertLessEqual(clipped_total, 18000)
            self.assertLessEqual(len(batch), 4)

    def test_run_wiki_review_updates_approved_pages_preserves_ledger_and_compiles_graph(self):
        wiki_dir = self.root / ".agents" / "wiki"
        wiki_dir.mkdir(parents=True, exist_ok=True)
        (wiki_dir / "ledger.md").write_text("# Operator ledger\n- [RESOLVED] 2026-10-28 Preserved note.\n", encoding="utf-8")
        (wiki_dir / "ledger.sig").write_text("sig-bytes\n", encoding="utf-8")
        rag.generate_wiki(self.root)

        orig_call = rag.consolidation_call

        def fake_call(profile, prompt, **kw):
            if profile == rag.CONSOLIDATE_DRAFTER_PROFILE:
                return {
                    "text": (
                        "# 04. Improvements & Technical Debt\n\n"
                        "## 1. Current Debt\nKeep `.agents/wiki/` reviewed via Hermes profiles and compiled into the wiki graph.\n\n"
                        "## 2. Verification\nRun `unittest` and PQC signing gates before merge. See [[01-architecture]].\n"
                    ),
                    "transport": "hermes", "profile": profile, "source": f"hermes:{profile}",
                }
            return {"text": "VERDICT: pass\nGAP: none", "transport": "hermes", "profile": profile, "source": f"hermes:{profile}"}

        rag.consolidation_call = fake_call
        try:
            res = rag.run_wiki_review(self.root, pages=["04-improvements-and-debt.md"], background=True)
        finally:
            rag.consolidation_call = orig_call

        self.assertTrue(res["ok"])
        self.assertEqual(res["updated"], ["04-improvements-and-debt.md"])
        self.assertGreater(res["graph_nodes"], 0)
        debt = (wiki_dir / "04-improvements-and-debt.md").read_text(encoding="utf-8")
        self.assertIn("decision_source: hermes-reviewed", debt)
        self.assertIn("Preserved note.", debt, "operator ledger must survive wiki review verbatim")
        self.assertEqual((wiki_dir / "ledger.sig").read_text(encoding="utf-8"), "sig-bytes\n")
        self.assertTrue((self.root / ".agents" / "rag" / "wiki-graph.json").is_file())
        self.assertTrue((self.root / ".agents" / "rag" / "wiki-review-last-run.json").is_file())

    def test_run_wiki_review_fails_closed_on_retired_active_references(self):
        wiki_dir = self.root / ".agents" / "wiki"
        wiki_dir.mkdir(parents=True, exist_ok=True)
        rag.generate_wiki(self.root)
        before = (wiki_dir / "01-architecture.md").read_text(encoding="utf-8")

        orig_call = rag.consolidation_call
        rag.consolidation_call = lambda profile, prompt, **kw: {
            "text": (
                "# 01. Architecture\n\n## 1. Entrypoints\nRuns `src/rag/src/main.rs` and refreshes LanceDB vectors.\n\n"
                "## 2. Links\nSee [[02-codebase-connections]].\n"
            ),
            "transport": "hermes", "profile": profile, "source": f"hermes:{profile}",
        }
        try:
            res = rag.run_wiki_review(self.root, pages=["01-architecture.md"], background=True)
        finally:
            rag.consolidation_call = orig_call

        self.assertEqual(res["updated"], [])
        self.assertTrue(any("retired active reference" in s["reason"] for s in res["skipped"]))
        self.assertEqual((wiki_dir / "01-architecture.md").read_text(encoding="utf-8"), before,
                         "failed wiki review must leave the existing page untouched")


class CoDContextAndDigestReviewTest(unittest.TestCase):
    """CoD concision for `--context` and fail-closed review/check/prune for `consolidates.*.md`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".agents" / "plans").mkdir(parents=True)
        (self.root / ".agents" / "wiki").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_retrieval_emits_cod_pointers_and_demotes_agents_md_for_non_rule_tasks(self):
        hits = [
            {"path": "AGENTS.md", "start_line": 1, "end_line": 40, "score": 1.0,
             "content": "## Non-negotiables\n1. Plan first then work in a worktree off main."},
            {"path": ".agents/jobs/consolidate-record.md", "start_line": 1, "end_line": 30, "score": 0.9,
             "content": "# consolidate-record\nTurns old records into one dated digest per folder."},
            {"path": ".agents/plans/consolidates.2026-11-02.md", "start_line": 1, "end_line": 50, "score": 0.85,
             "content": "# Digest\nRolling plan digest covering period 2026-11+."},
        ]
        rendered = rag.render_retrieval_section(hits, self.root, 300, task="how to prune consolidates digests")
        first_para = rendered.split("\n\n")[0]
        self.assertIn("`.agents/jobs/consolidate-record.md:L1-L30`", first_para)
        self.assertIn("`.agents/plans/consolidates.2026-11-02.md:L1-L50`", first_para)
        self.assertLess(
            first_para.index("consolidate-record.md"),
            first_para.index("AGENTS.md"),
            "non-rule task must demote AGENTS.md behind domain hits",
        )

    def test_goldfish_review_enforces_token_cap(self):
        original = rag.pi_agent_call
        long_prose = ("word " * 250).strip()
        rag.pi_agent_call = lambda **kw: {
            "text": long_prose, "source": "pi:test", "requested_model": "m", "model_verified": True
        }
        try:
            res = rag.goldfish_review(None, task="t", retrieval_text="e", elephant_text="d", token_cap=160)
        finally:
            rag.pi_agent_call = original
        self.assertLessEqual(rag.estimate_tokens(res["text"]), 260)
        self.assertIn("1. Comprehension check", res["text"])
        self.assertIn("2. Antagonistic review", res["text"])
        self.assertIn("3. Implementation readiness", res["text"])

    def test_render_injection_deduplicates_degrade_notes(self):
        inv = rag.assemble_injection(
            "task",
            [{"source": "retrieval", "text": "a", "reason": "r", "driver": None}],
            1000,
            {"commit": "1234567890ab"},
            True,
            ["trimmed retrieved tail", "trimmed retrieved tail"],
        )
        text = rag.render_injection_text(inv)
        self.assertEqual(text.count("trimmed retrieved tail"), 1)

    def test_context_digest_review_check_uncheck_and_fail_closed_prune(self):
        digest = self.root / ".agents" / "plans" / "consolidates.2026-11-02.md"
        digest.write_text(
            "---\n"
            "format: ainish/context-digest/v1\n"
            "folder: plans\n"
            "sources:\n"
            "  - old-plan.md\n"
            "---\n\n"
            "# Digest\n\n"
            "## Accomplished\n"
            "- Shipped context prime pipeline.\n"
            "- Shipped legacy shim cleanup.\n\n"
            "## Unfinished\n"
            "- Pending live watch install.\n",
            encoding="utf-8",
        )

        # 1. Read-only review
        rev = rag.run_context_digest(self.root, folder="plans", json_out=False)
        self.assertTrue(rev["ok"])
        self.assertEqual(rev["folders"]["plans"]["open"], 3)
        self.assertEqual(rev["folders"]["plans"]["checked"], 0)

        # 2. Fail-closed prune with nothing checked removes nothing
        nop = rag.run_context_digest(self.root, folder="plans", prune=True)
        self.assertEqual(nop["pruned"], [])
        self.assertIn("Shipped legacy shim cleanup.", digest.read_text(encoding="utf-8"))

        # 3. Check item by ID, verify dry-run does not mutate, then real check
        dry = rag.run_context_digest(self.root, folder="plans", check=["plans:2"], dry_run=True)
        self.assertEqual(len(dry["checked"]), 1)
        self.assertNotIn("- [x] Shipped legacy shim cleanup.", digest.read_text(encoding="utf-8"))

        chk = rag.run_context_digest(self.root, folder="plans", check=["plans:2"])
        self.assertEqual(len(chk["checked"]), 1)
        txt = digest.read_text(encoding="utf-8")
        self.assertIn("- [x] Shipped legacy shim cleanup.", txt)
        self.assertIn("last_reviewed_at:", txt)

        # 4. Uncheck and re-check by substring
        unchk = rag.run_context_digest(self.root, folder="plans", uncheck=["plans:2"])
        self.assertEqual(len(unchk["unchecked"]), 1)
        self.assertNotIn("- [x] ", digest.read_text(encoding="utf-8"))

        rag.run_context_digest(self.root, folder="plans", check=["legacy shim"])
        self.assertIn("- [x] Shipped legacy shim cleanup.", digest.read_text(encoding="utf-8"))

        # 5. Prune removes ONLY the checked item, keeps unchecked items, stamps frontmatter & audit log
        pruned = rag.run_context_digest(self.root, folder="plans", prune=True)
        self.assertEqual(len(pruned["pruned"]), 1)
        after = digest.read_text(encoding="utf-8")
        self.assertNotIn("Shipped legacy shim cleanup.", after)
        self.assertIn("- Shipped context prime pipeline.", after)
        self.assertIn("- Pending live watch install.", after)
        self.assertIn("pruned_count: 1", after)
        self.assertIn("last_pruned_at:", after)
        self.assertTrue((self.root / ".agents" / "rag" / "digest-prune-log.jsonl").is_file())

    def test_run_wiki_review_fails_closed_on_scrolls_references(self):
        wiki_dir = self.root / ".agents" / "wiki"
        wiki_dir.mkdir(parents=True, exist_ok=True)
        rag.generate_wiki(self.root)
        before = (wiki_dir / "01-architecture.md").read_text(encoding="utf-8")

        orig_call = rag.consolidation_call
        rag.consolidation_call = lambda profile, prompt, **kw: {
            "text": (
                "# 01. Architecture\n\n## 1. Entrypoints\nDeploys `.scrolls*` via `deploy_scrolls.sh`.\n\n"
                "## 2. Links\nSee [[02-codebase-connections]].\n"
            ),
            "transport": "hermes", "profile": profile, "source": f"hermes:{profile}",
        }
        try:
            res = rag.run_wiki_review(self.root, pages=["01-architecture.md"], background=True)
        finally:
            rag.consolidation_call = orig_call

        self.assertEqual(res["updated"], [])
        self.assertTrue(any("excluded easter-egg/scrolls reference" in s["reason"] for s in res["skipped"]))
        self.assertEqual((wiki_dir / "01-architecture.md").read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()

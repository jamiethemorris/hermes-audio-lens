"""Offline only. From the repository root, set PY and CORE (3158e077), then:

    D=$(mktemp -d "${TMPDIR%/}/native104.XXXXXXXX") &&
    mkdir -m 700 "$D/home" "$D/tmp" "$D/profile" "$D/runtime" &&
    env -i HOME="$D/home" TMPDIR="$D/tmp" HERMES_HOME="$D/profile" \
      HERMES_RUNTIME_DIR="$D/runtime" PATH=/opt/homebrew/bin:/usr/bin:/bin \
      HERMES_DISABLE_LAZY_INSTALLS=1 HERMES_PYTHON="$PY" \
      "$PY" -B integration/native104_trial.py "$CORE"

Use a private scratch TMPDIR, trusted FFmpeg with fd support, and Python with
Hermes dependencies and NumPy. The stock selector uses the CLI preset for a
GUI session, the agent platform is desktop, and the gateway transport is local.
Synthetic store, identities, viewers and scheduling; real stock tool executor,
actors, batch and single clarify request/settlement, and Codex preflight. No live client,
credentials, provider connection or model request.
"""
import asyncio
import base64
from concurrent.futures import Future
import hashlib
from contextlib import nullcontext
from dataclasses import replace
import io
import inspect
import json
import os
from pathlib import Path
import shutil
import signal
import sys
from types import SimpleNamespace
from typing import Any
import wave


def main(core):
    if not __debug__ or not sys.dont_write_bytecode:
        raise SystemExit("Use python -B without optimization")
    signal.alarm(60)
    blocked = []
    ipv6_probes = []
    reads = []

    def offline(event, args):
        if event == 'open' and str(args[0]).split("/")[-1].lower() in ("tones.wav", "mix.wav", ".env.wav"):
            reads.append("source")
        if event == 'subprocess.Popen' and str(args[0]).endswith('ffmpeg'):
            reads.append("render")
            if state.case == "revoke_during_render":
                revoke = registry.get_entry("audio_lens_forget")
                assert revoke
                state.revocation = revoke.handler({}, session_id="offline")
            if state.case == "interrupt_render":
                agent._hard_interrupt_requested.set()
            if state.case == "switch_render":
                agent.model = "gpt-6.3-astra"
            if state.case == "change_render":
                os.utime(source, ns=(1000, 1000))
            if state.case == "reset_render":
                configure(reset_generation=3)
        if event == "socket.bind" and args[1] == ("::1", 0):
            # urllib3 probes IPv6 at import. Refuse even this local bind.
            ipv6_probes.append(event)
            raise PermissionError(event)
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.bind"):
            blocked.append(event)
            raise PermissionError(event)

    sys.addaudithook(offline)
    root = Path(os.environ["HOME"]).resolve().parent
    assert root.name.startswith("native104.") and root.stat().st_mode & 0o077 == 0
    for var, folder in (("HOME", "home"), ("TMPDIR", "tmp"), ("HERMES_HOME", "profile"),
                        ("HERMES_RUNTIME_DIR", "runtime")):
        directory = Path(os.environ[var])
        assert directory.resolve() == root / folder and not any(directory.iterdir())
    assert os.environ["HERMES_DISABLE_LAZY_INSTALLS"] == "1"
    upstream = Path(core).resolve(strict=True)
    assert (upstream / "run_agent.py").is_file()
    repo = Path(__file__).resolve().parents[1]
    os.chdir(root)
    profile = root / "profile"
    plugin = profile / "plugins" / "audio_lens"
    shutil.copytree(repo / "audio_lens", plugin, ignore=shutil.ignore_patterns("__pycache__"))

    def configure(**overrides):
        settings = {"process_native_audio": True, **overrides}
        (profile / "config.yaml").write_text(json.dumps({
            "plugins": {"enabled": ["audio_lens"], "entries": {"audio_lens": {"settings": settings}}},
            "agent": {"audio_input_mode": "native", "video_input_mode": "native"},
        }))

    configure()

    import numpy as np
    source = root / "tmp" / "tones.wav"
    rate = 48000
    t = np.arange(rate * 16 + rate // 4) / rate
    stereo = np.column_stack((12000 * np.sin(2 * np.pi * 16000 * t),
                              6000 * np.sin(2 * np.pi * 14000 * t))).astype("<i2")
    stereo[:rate * 15] = 0
    with wave.open(str(source), "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", ""))
        wav.writeframes(stereo.tobytes())
    second = source.with_name("mix.WAV")
    with wave.open(str(second), "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", ""))
        wav.writeframes((-stereo).tobytes())
    secret = source.with_name(".env.wav")
    secret.write_bytes(b"synthetic-not-a-secret")
    protected = profile / "vault" / "mix.wav"
    protected.parent.mkdir()
    protected.write_bytes(b"synthetic-not-a-secret")
    sys.path.insert(0, str(upstream))
    from hermes_cli.plugins import discover_plugins
    from tools.registry import registry
    from tools.schemas import get_tool_definitions
    import run_agent
    from agent import agent_init as init
    from agent.subagent_lifecycle import bind_subagent_parent
    from agent.transports.codex import ResponsesApiTransport

    assert Path(run_agent.__file__).resolve() == upstream / "run_agent.py"
    discover_plugins()
    entry = registry.get_entry("audio_lens_listen")
    assert entry and inspect.getsourcefile(entry.handler) == str(plugin / "native104.py")
    assert entry.check_fn and entry.check_fn()
    assert registry.get_entry("audio_lens_forget")
    from tools.toolsets import _get_platform_tools
    from hermes_cli.config import load_config_readonly
    from gateway.session_policy import build_policy, policy_scope, local_desktop_turn, LOCAL_DESKTOP_CHAT
    cfg = load_config_readonly()
    assert "audio_lens" in _get_platform_tools(cfg, "cli")
    policy = build_policy({"source": "gui", "cwd": str(root)}, cfg, private_secrets={})
    assert policy.platform == "desktop" and "audio_lens" in policy.toolsets
    dashboard_policy = policy
    policy = replace(policy, config_json=json.dumps({**json.loads(policy.config_json), LOCAL_DESKTOP_CHAT: True}))
    print("Discovered audio_lens_listen and audio_lens_forget under stock GUI defaults (CLI preset)")

    # Enter the stock executor without initializing provider clients. Mirror the
    # caller binding that turn_facade normally establishes around the whole loop.
    raw = []

    def new_agent():
        agent: Any = run_agent.AIAgent.__new__(run_agent.AIAgent)
        agent.max_iterations = 10
        agent.quiet_mode = agent.suppress_status_output = True
        agent.verbose_logging = False
        agent.platform = "desktop"
        agent._pre_agent_fallback = False  # TurnRunner sets this explicitly on every route
        agent.log_prefix = ""
        agent.model = "gpt-6.3-astra-900k"
        agent.provider = "openai-codex"
        agent.api_mode = "codex_responses"
        agent.base_url = "https://chatgpt.com/backend-api/codex"
        for cb in init._CALLBACK_PARAMS:
            setattr(agent, cb, None)
        for table in (init._CONTROL_STATE, init._STREAM_STATE, init._USAGE_STATE):
            init._set_defaults(agent, table)
        init._init_turn_state(agent, None)
        init._init_session_state(agent, "offline", None, None, None, None, False, 5, 100, 10)
        agent._subdirectory_hints = init.SubdirectoryHintTracker(working_dir=os.getcwd(), enabled=True)
        agent._memory_manager = agent.context_compressor = None
        agent.enabled_toolsets = list(policy.toolsets)
        agent.disabled_toolsets = []
        agent.tools = get_tool_definitions(enabled_toolsets=agent.enabled_toolsets, quiet_mode=True)
        agent.valid_tool_names = {tool["function"]["name"] for tool in agent.tools}
        assert "tool_call" in agent.valid_tool_names
        agent.tool_result_metadata_callback = lambda cid, name, args, result: raw.append(result)
        return agent

    agent = new_agent()

    from gateway.run_turn_runner import TurnRunner, Platform
    from gateway import session_server_requests as requests
    from gateway.session_context import set_session_vars, clear_session_vars
    from gateway.session_cli_turn import cli_turn_scope
    from gateway.session_display import submission_turn_scope
    from gateway.session_surface import surface_turn_scope
    from gateway.session_finite import finite_turn_scope
    from tools.mcp.elicitation import current_form_asker
    from gateway.session_ingress import executing_admission, viewer_turn
    from gateway.platforms.event import MessageEvent
    from agent.turn_facade import bind_detached_fork_origin
    from agent.delegation_context import delegated_child_context
    from gateway.owner_identity import host_owner_subject
    from gateway.session_authority import LiveSession, SessionAuthority
    from gateway.session_contract import SessionRef
    from gateway.session_controls import AuthorityConnection
    from gateway.session_local import LocalSessionAdapter
    from persistence.authority.admissions import AdmissionIntent, AdmissionRecord, AdmissionStatus

    owner = host_owner_subject()
    client = {"kind": "desktop", "name": "synthetic-viewer"}
    capabilities = frozenset({"session:create", "session:read", "session:submit", "session:control",
                              "session:approve", "session:respond"})
    # gateway.run_api native grant; web_routers.chat_ws dashboard upgrade.
    identity = dict(provider="local", native_bootstrap=True, user_id=owner, profile_id=str(profile),
                    instance_id="fixture", profile_scope="host", capabilities=capabilities)
    dashboard = dict(provider="basic", user_id="synthetic-login", profile_scope="host")
    desktop_input = {"text": "Synthetic test", "cli_turn_v1": {"clarify_batch": True},
                     "surface_v1": {"client": client}}
    conduit_input = {"text": "Synthetic test"}

    class Viewer:
        closed = False

        def __init__(self, auth, desktop=False):
            self.auth_identity = auth.copy()
            self.client_identity = client if desktop else None
            self.desktop_local = desktop

    cards, labels_seen = [], []
    state = SimpleNamespace(case="conversation", turn="turn1", generation=1, payload=desktop_input,
                            chain=("offline",), tip="offline", pending=[], principal=owner)
    queued = {}

    def admissions(*, session_id):
        assert session_id == "offline"
        if state.case == "absent_claim":
            return []
        active = queued.get(state.turn) or AdmissionRecord(
            1, state.turn, "request-" + state.turn, state.principal, session_id, state.payload,
            AdmissionIntent.QUEUE, AdmissionStatus.STARTED, None, 1, state.generation)
        active = replace(active, status=AdmissionStatus.STARTED, generation=state.generation)
        return [active, *state.pending]

    def reply(frame, **kwargs):
        if frame["method"] == "event":
            if frame["params"]["type"] == "clarify.request":
                state.prompt = frame["params"]["payload"]
            return True
        # Plugin errors intentionally don't escape dispatch. Preserve fixture
        # failures separately so an unexpected prompt never counts as rejection.
        try:
            respond(frame)
        except Exception as exc:
            state.fixture_failure = exc
            raise

    def choose(prompt_id, q):
        assert current_form_asker() is agent.clarify_callback
        assert q["choices"][0] == "Deny" and str(getattr(state, "expected_source", source)) in q["question"]
        assert all(term in q["question"] for term in ("retain", "resend", "fallback", agent.model, agent.provider))
        assert prompt_id not in cards and not reads
        cards.append(prompt_id)
        assert q["choices"][1] not in labels_seen
        labels_seen.append(q["choices"][1])
        case = state.case
        if case == "pair":
            assert str(second) in q["question"]
        if case in ("forced", "pending"):
            assert len(q["choices"]) == 2
        if case == "viewer_change":
            live.viewer_revision += 1
        if case == "changed_login":
            state.responder.transport.auth_identity["user_id"] = "another-login"
        if case == "detach_during_question":
            leave(desktop)  # this does not advance viewer_revision
        if case == "agent_replaced":
            authority.adopt_agent(chat.chat_id, state.generation, object())
        if case == "swap_context":
            agent._gateway_session_key = "other"
        if case == "change_at_prompt":
            os.utime(source, ns=(0, source.stat().st_mtime_ns + 1000000000))
        if case == "generation":
            state.generation += 1
        if case == "interrupt":
            agent._interrupt_requested = True
        if case == "settings":
            configure(process_native_audio=False)
        answer = q["choices"][3 if case == "folder" else 2 if case in ("conversation", "pair") else 1]
        if case == "stale":
            answer = labels_seen[0]
        if case == "switch_variant":
            agent.model = "gpt-6.3-astra"
        if case == "deny":
            answer = q["choices"][0]
        return answer

    def respond(frame):
        assert frame["method"] == "clarify" and frame["params"]["session_id"] == "offline"
        q, = frame["params"]["questions"]
        case = state.case
        result: dict = {"outcome": "submitted", "answers": {q["qid"]: choose(frame["id"], q)}}
        if case == "skip":
            result = {}
        if case == "no_answer":
            result["answers"] = {}
        if case == "blank":
            result["answers"][q["qid"]] = None
        if case in ("cancelled", "timed_out"):
            result["outcome"] = case
        if case == "switch_route":
            agent.provider = "other"
        if case == "switch_session":
            agent.session_id = "other"
        response = {"id": frame["id"], "result": result}

        def entitled(sid, stream):
            return requests.may_settle(authority, state.responder.actor, sid, stream)

        if case == "wrong_stream":
            other = SimpleNamespace(sessions={"offline": SimpleNamespace(event_stream=object())})
            assert not requests.resolve(response, session_ok=lambda s, e: requests.may_settle(other, actor, s, e))
            response["result"] = {}
        assert requests.resolve(response, session_ok=entitled, transport=state.responder.transport)
        assert not requests.resolve(response, session_ok=entitled, transport=state.responder.transport)
        if case == "switch_profile":  # even a valid settlement must be rechecked before reading
            authority.profile_id = str(root)

    def schedule(coro, log_message):
        # Run the real per-question path synchronously; only the loop hop is synthetic.
        future = Future()
        try:
            state.prompt = None
            future.set_result(asyncio.run(coro))
            prompt = state.prompt
            assert prompt and prompt["kind"] == "clarify"
            ref = SessionRef(str(profile), "offline")
            params = dict(session_id="offline", execution_generation=prompt["execution_generation"],
                          prompt_id=prompt["prompt_id"], answer=choose(prompt["prompt_id"], prompt))
            for status in ("resolved", "already_resolved"):
                result = asyncio.run(state.responder.respond_clarify(ref, params))
                assert result["status"] == status
        except Exception as exc:
            state.fixture_failure = exc
            raise
        return future

    from gateway.session import SessionSource
    chat = SessionSource(platform=Platform.LOCAL, chat_id="offline", profile="", user_id=owner)
    live = LiveSession(chat, "local:offline")
    stream: Any = live.event_stream
    stream.fanout.write = reply
    # Real stock logical_owner, physical_target and claim/generation reads over a synthetic store.
    store = SimpleNamespace(
        sessions=SimpleNamespace(get=lambda sid: SimpleNamespace(runtime_generation=state.generation, runtime_revision=1)),
        admissions=SimpleNamespace(list=admissions),
        lineage=SimpleNamespace(lineage=lambda sid: state.chain if sid in state.chain else (),
                                tip=lambda sid: state.tip if sid == "offline" else sid))
    authority: Any = SessionAuthority(None, profile_id=str(profile), instance_id="fixture", epoch=1, persistence=store)
    authority.sessions[chat.chat_id] = live

    def join(auth, *, desktop=False, operator=True):
        transport = Viewer(auth, desktop)
        connection = AuthorityConnection(authority, transport, auth, operator=operator)
        live.viewer_revision += 1
        live.subscribers[connection.actor.transport_id] = connection.actor
        assert stream.fanout.attach(transport)
        return connection

    def leave(connection):
        del live.subscribers[connection.actor.transport_id]
        assert stream.fanout.detach(connection.transport)
        del authority.events[connection.actor.transport_id]

    desktop = state.responder = join(identity, desktop=True)
    actor, peer = desktop.actor, desktop.transport
    agent._chat_id, agent._gateway_session_key = chat.chat_id, live.route
    runner: Any = TurnRunner.__new__(TurnRunner)
    runner._ctx = SimpleNamespace(source=chat, agent_holder=[agent], session_id="offline", session_key=live.route)
    adapter = LocalSessionAdapter(authority)
    adapter.register_source(chat)
    adapter.policies["offline"] = policy
    runner._ctx._status_adapter = adapter
    runner._ctx._status_chat_id = chat.chat_id
    runner._ctx._status_thread_metadata = None
    runner._ctx.stream_consumer_holder = []
    runner._schedule = schedule
    runner._runner = SimpleNamespace(_adapter_for_source=lambda src: adapter)
    agent.clarify_callback = runner._clarify_callback_sync

    def execute(cid, tool="audio_lens_listen", **args):
        if tool == "audio_lens_listen":
            args.setdefault("sources", [str(source)])
        calls = [{"name": tool, "arguments": args}]
        fn = {"name": "tool_call", "arguments": json.dumps({"calls": calls})}
        call = {"type": "function", "id": cid, "function": fn}
        messages = [{"role": "user", "content": "Synthetic test"},
                    {"role": "assistant", "content": "", "tool_calls": [call]}]
        tc = SimpleNamespace(type="function", id=cid, function=SimpleNamespace(**fn))
        reads.clear()
        if getattr(agent, "_current_turn_id", None) != state.turn:
            agent._tool_guardrails.reset_for_turn()  # stock turn_context.prepare_turn
        agent._current_turn_id = runner._ctx.inbound_message_id = state.turn
        event = MessageEvent(text="Synthetic test", source=chat, message_id=state.turn)
        runner._approval_owner = (authority, chat.chat_id, state.generation)
        authority.executing[chat.chat_id] = state.generation
        authority.adopt_agent(chat.chat_id, state.generation, agent)
        stream.execution = dict(authority_epoch=1, execution_generation=state.generation, admission_id=state.turn)
        case = state.case
        if case == "automation":
            event.set_turn_origin("delegation_result")
        if case == "internal":
            event.internal = True
        if case == "not_adopted":
            authority.adopted.clear()
        if case == "stale_execution":
            stream.execution["admission_id"] = "unrelated"
        if case == "not_executing":
            authority.executing.clear()
        tokens = set_session_vars(platform="local", chat_id="offline",
                                  session_id="other" if case == "wrong_binding" else agent.session_id,
                                  session_key=live.route, turn_event=None if case == "missing" else event)
        admitted = executing_admission.set(True)
        viewer = viewer_turn.set(None if case == "not_viewer" else live)
        try:
            fork = bind_detached_fork_origin("side_question") if case == "fork" else nullcontext()
            child = delegated_child_context("offline") if case == "child" else nullcontext()
            payload = queued[state.turn].payload if state.turn in queued else state.payload
            with (bind_subagent_parent(agent), cli_turn_scope(state.turn, payload.get("cli_turn_v1")), fork, child,
                  submission_turn_scope(state.turn, None if case == "no_submission" else "request-" + state.turn),
                  local_desktop_turn(runner._runner, chat, nullcontext()),
                  policy_scope(adapter.policies["offline"], home=profile),
                  surface_turn_scope(payload.get("surface_v1")),
                  finite_turn_scope(None if case == "no_finite_scope" else case == "finite",
                                    unattended=case == "finite")):
                agent._execute_tool_calls(SimpleNamespace(tool_calls=[tc]), messages, runner._ctx.session_id, 1)
        finally:
            viewer_turn.reset(viewer)
            executing_admission.reset(admitted)
            clear_session_vars(tokens)
        if hasattr(state, "fixture_failure"):
            raise state.fixture_failure
        assert messages[-1]["role"] == "tool"
        return messages

    transport = ResponsesApiTransport()

    def preflight(messages):
        routed = agent._prepare_audio_for_route(messages)
        kwargs = transport.build_kwargs(agent.model, routed, provider=agent.provider,
                                        base_url=agent.base_url, is_codex_backend=True)
        return transport.preflight_kwargs(kwargs)["input"]

    messages = execute("call_views", start=15, duration=1, view="all")
    body = messages[-1]["content"]
    assert isinstance(body, list), str(body)[:200]
    assert len(cards) == 1 and reads == ['source', 'render'], (len(cards), reads)
    assert raw[-1]["_multimodal"] is True and raw[-1]["content"] == body
    assert [part["type"] for part in body] == ["text", "input_audio"] * 4
    data = [part["input_audio"]["data"] for part in body[1::2]]
    labels = [part["text"] for part in body[::2]]
    assert [label.split(":")[0].split()[-1] for label in labels] == ["Left", "Right", "Mid", "Side"]
    assert all("next start=16" in label for label in labels)
    left, right = stereo[rate * 15:rate * 16].astype(float).T
    expected = (left, right, (left + right) / 2, (left - right) / 2)
    for encoded, samples in zip(data, expected, strict=True):
        with wave.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as wav:
            assert wav.getparams()[:4] == (1, 2, rate, rate)
            np.testing.assert_allclose(np.frombuffer(wav.readframes(rate), "<i2"), samples, atol=0.5)
    wire = preflight(messages)[-1]
    assert wire["type"] == "function_call_output" and wire["call_id"] == "call_views"
    assert [part["type"] for part in wire["output"]] == ["input_text", "input_audio"] * 4
    assert [part["text"] for part in wire["output"][::2]] == labels
    assert [part["audio_url"] for part in wire["output"][1::2]] == ["data:audio/wav;base64," + d for d in data]
    print("Executor + Codex preflight: ordered Left/Right/Mid/Side, exact labels, URLs and call ID; PCM verified")
    later = messages + [{"role": "assistant", "content": "done"}, {"role": "user", "content": "why?"}]
    replay = json.dumps(preflight(later))
    assert all(replay.count(d) == 1 for d in data)
    print("Follow-up preflight still includes all four clips (NOT one-shot)")
    agent._outbound_audio_budget_seconds = 1
    retired = json.dumps(preflight(later))
    assert sum(d in retired for d in data) < len(data)
    print("Reduced stock history budget retires audio")
    agent._outbound_audio_budget_seconds = None
    state.turn = "turn2"
    tail = execute("call_shift", start=16, duration=0.25, mode="high_shift", view="left_right")
    assert len(cards) == 1 and reads == ["source", "render"]
    shifted = preflight(tail)[-1]["output"]
    assert [part["type"] for part in shifted] == ["input_text", "input_audio"] * 2
    for index, hz in enumerate((4500, 2500)):
        label = shifted[index * 2]["text"]
        assert "high_shift" in label and "11500" in label and "next start" not in label
        audio = shifted[index * 2 + 1]["audio_url"].split(",", 1)[1]
        with wave.open(io.BytesIO(base64.b64decode(audio, validate=True))) as wav:
            assert wav.getnframes() == rate // 4
            pcm = np.frombuffer(wav.readframes(rate), "<i2")
            assert np.argmax(abs(np.fft.rfft(pcm))) * 4 == hz
    print("Continuation: high_shift mapped 16/14 kHz to 4.5/2.5 kHz through preflight")

    def refused(cid, *, prompted=False, before_read=True, **args):
        count = len(cards)
        result = execute(cid, **args)[-1]["content"]
        assert isinstance(result, str) and "error" in result and "input_audio" not in result, cid
        assert str(source) not in result, cid
        assert len(cards) == count + int(prompted), (cid, len(cards), count)
        assert not before_read or not reads, (cid, reads)
        return result

    def heard(cid, *, prompted=False, **args):
        count = len(cards)
        result = execute(cid, **args)[-1]["content"]
        assert isinstance(result, list) and result[1]["type"] == "input_audio", (cid, str(result)[:120])
        assert len(cards) == count + int(prompted), (cid, len(cards), count)
        return result

    configure(turn_seconds=2, calls_per_turn=2)
    state.turn = "turn3"
    heard("slow", start=15, duration=0.5, mode="half_speed", view="mid_side")
    assert "budget" in refused("spent", start=15, duration=0.01)
    state.turn = "turn4"
    heard("fast", start=15, duration=1, mode="double_speed")
    assert "budget" in refused("too_long", start=0, duration=1.1)
    assert "budget" in refused("call_limit", start=15, duration=0.5)
    state.turn = "turn5"
    heard("next", start=15, duration=0.25)
    discover_plugins(force=True)
    assert registry.get_entry("audio_lens_listen") is not entry
    heard("rediscovered", start=15.5, duration=0.25)
    assert "budget" in refused("still_spent", start=15.25, duration=0.25)
    print("Verified reuse across turns and rediscovery; both timelines and calls charged")
    configure()

    state.turn = "pre_fallback"
    agent._pre_agent_fallback = True
    agent.model = "gpt-6.3-astra"
    refused("pre_fallback", duration=0.1)
    del agent._pre_agent_fallback
    refused("missing_fallback_flag", duration=0.11)
    agent._pre_agent_fallback = False
    agent.model = "gpt-6.3-astra-900k"
    state.turn = "primary"
    heard("primary", duration=0.12)
    print("Verified primary vs pre-agent fallback, including allowed Astra variants and missing route evidence")

    # Same live conversation, new agent and reattached peer: neither owns consent.
    agent = new_agent()
    agent._chat_id, agent._gateway_session_key = chat.chat_id, live.route
    agent.clarify_callback = runner._clarify_callback_sync
    runner._ctx.agent_holder[0] = agent
    leave(desktop)
    desktop = state.responder = join(identity, desktop=True)
    actor, peer = desktop.actor, desktop.transport
    state.generation += 1
    state.turn = "reconnected"
    heard("reconnected", duration=0.1)
    print("Verified conversation reuse across agent and viewer replacement")

    # Actor and transport upgrade identities, not a Desktop marker or a client
    # label, prove access. Exercise the text-only Mac admission shape and a
    # second synthetic dashboard login, not any device-specific protocol.
    state.turn = "unverified_owner"
    peer.auth_identity = dict(identity, user_id="uid:another")
    refused("foreign_native", duration=0.1)
    peer.auth_identity = identity.copy()
    # Even a real host principal and a valid Desktop viewer must not mask a
    # worker, internal or otherwise ineligible second viewer.
    for case, auth in (
        ("internal_pty", dict(dashboard, provider="server-internal", user_id="server-internal")),
        ("machine_token", dict(dashboard, provider="session-token", user_id="deployment-token")),
        ("worker_ticket", dict(identity, capabilities=frozenset({"worker:adopt"}))),
        ("unmarked_native", identity), ("operator_missing", dashboard),
        ("mixed_grant", dict(identity, relayed_login=True, capabilities=capabilities | {"worker:adopt"})),
        ("wrong_profile", dict(dashboard, profile_id="other")),
        ("empty_login", dict(dashboard, user_id="")), ("no_auth", {}),
        ("no_respond", dict(dashboard, capabilities=capabilities - {"session:respond"})),
    ):
        state.turn = case
        other = join(auth, operator=case not in ("operator_missing", "worker_ticket"))
        if case in ("internal_pty", "machine_token", "worker_ticket"):
            assert other.actor.subject == owner
        refused(case, duration=0.1)
        leave(other)
    leave(desktop)
    state.turn = "nobody"
    refused("nobody", duration=0.1)
    desktop = state.responder = join(identity, desktop=True)
    actor, peer = desktop.actor, desktop.transport
    state.turn = "unmatched"
    extra_peer = Viewer(dashboard)
    assert stream.fanout.attach(extra_peer)
    refused("orphan_fanout", duration=0.1)
    assert stream.fanout.detach(extra_peer)
    assert stream.fanout.detach(peer)
    refused("orphan_subscriber", duration=0.11)
    assert stream.fanout.attach(peer)
    state.turn = "owner_missing"
    chat.user_id = None
    refused("owner_missing", duration=0.12)
    chat.user_id = owner
    # Standalone dashboard relays lose the provider before the gateway sees
    # the socket. A deployment token and a login both yield a host-owner grant.
    from hermes_cli.web_server_session_relay import signed_in, ticket_subject
    machine = dict(dashboard, provider="session-token", user_id="deployment-token")
    assert signed_in(machine) and signed_in(dashboard)
    assert ticket_subject(machine) is ticket_subject(dashboard) is None
    for declared in (False, True):
        relayed = join(dict(identity, profile_scope="host", relayed_login=signed_in(machine)), desktop=declared)
        state.turn = "relay_" + str(declared)
        refused(state.turn, duration=0.1)
        leave(relayed)
    mac = join(dashboard)
    assert mac.actor.subject == actor.subject == owner
    state.turn, state.payload, state.responder = "two_viewers", conduit_input, mac
    heard("two_viewers", duration=0.1)
    assert "revoked" in execute("forget_from_mac", tool="audio_lens_forget")[-1]["content"]
    leave(desktop)
    adapter.policies["offline"] = dashboard_policy
    state.turn = "invalid_card_route"
    runner._ctx._status_chat_id = "other"
    refused("invalid_card_route", duration=0.1)
    runner._ctx._status_chat_id = "offline"
    state.case = state.turn = "deny"
    refused("mac_deny", prompted=True, duration=0.1)
    refused("mac_still_denied", duration=0.11)
    state.case = state.turn = "once"
    heard("mac_once", prompted=True, duration=0.1)
    state.case, state.turn = "conversation", "mac_grant"
    heard("mac_grant", prompted=True, duration=0.1)
    leave(mac)
    phone = state.responder = join(dict(dashboard, provider="self-hosted", user_id="other-login"))
    state.turn = "phone"
    heard("phone_reuse", duration=0.1)
    desktop = join(identity, desktop=True)
    actor, peer = desktop.actor, desktop.transport
    state.turn, state.payload, state.responder = "desktop_again", desktop_input, desktop
    heard("desktop_reuse", duration=0.1)
    assert "revoked" in execute("forget_from_desktop", tool="audio_lens_forget")[-1]["content"]
    state.turn, state.payload, state.responder = "phone_stale", conduit_input, phone
    state.case = "stale"
    refused("phone_stale", prompted=True, duration=0.1)
    for case in ("changed_login", "agent_replaced", "detach_during_question"):
        state.turn = state.case = case
        refused(case, prompted=True, duration=0.1)
    desktop = join(identity, desktop=True)
    actor, peer = desktop.actor, desktop.transport
    state.turn, state.case = "phone_grant", "conversation"
    heard("phone_grant", prompted=True, duration=0.1)
    leave(phone)
    state.payload, state.responder = desktop_input, desktop
    adapter.policies["offline"] = policy
    heard("desktop_reuse_again", duration=0.12)
    # Desktop's shared host-scoped local socket keeps the primary profile_id on
    # peer.auth_identity when routing to a sibling profile; actor.profile_id is
    # bound to the sibling authority. Profile-scoped or blank-profile sockets
    # from another profile must still be refused.
    leave(desktop)
    sibling_auth = dict(identity, profile_id="/primary-profile", profile_scope="host")
    sibling_transport = Viewer(sibling_auth, desktop=True)
    sibling_desktop = AuthorityConnection(
        authority, sibling_transport, dict(sibling_auth, profile_id=authority.profile_id), operator=True)
    live.viewer_revision += 1
    live.subscribers[sibling_desktop.actor.transport_id] = sibling_desktop.actor
    assert stream.fanout.attach(sibling_transport)
    state.turn, state.responder = "sibling_desktop_host_scope", sibling_desktop
    heard("sibling_desktop_host_scope", duration=0.1)
    for bad_case, bad_auth in (
        ("sibling_desktop_profile_scope", dict(sibling_auth, profile_scope="profile")),
        ("sibling_desktop_no_scope", {k: v for k, v in sibling_auth.items() if k != "profile_scope"}),
        ("sibling_desktop_empty_profile", dict(sibling_auth, profile_id="")),
        ("sibling_desktop_wrong_instance", dict(sibling_auth, instance_id="other-instance")),
    ):
        sibling_transport.auth_identity = bad_auth
        state.turn = bad_case
        refused(bad_case, duration=0.1)
    sibling_transport.auth_identity = sibling_auth.copy()
    leave(sibling_desktop)
    desktop = state.responder = join(identity, desktop=True)
    actor, peer = desktop.actor, desktop.transport
    print("Verified owner sharing, mixed-viewer refusals, nonbatch clarify/response, denial, once and revocation")

    for case, extra in (
        ("invalid_text", {"text": None}), ("worker", {"kanban_card_v1": {}}), ("operator_override", {"local_operator_v1": {}}),
        ("plugin", {"local_automation_v1": {}}), ("hidden", {"display_v1": {"kind": "hidden"}}),
        ("voice", {"surface_v1": {"voice_turn": True}}),
        ("voice_live", {"surface_v1": {"surface": "voice-live"}}),
        ("voice_aside", {"surface_v1": {"voice_aside": {"spoken": True}}}),
        ("finite_claim", {"finite": True}), ("launched", {"hermes_launched": True}),
        ("forwarded_author", {"cli_turn_v1": {"turn_author": {"name": "synthetic"}}}),
    ):
        state.turn, state.payload = case, conduit_input | extra
        refused(case, duration=0.1)
    state.payload = desktop_input
    for case in ("internal", "not_adopted", "stale_execution", "not_executing", "no_submission", "no_finite_scope"):
        state.turn = state.case = case
        refused(case, duration=0.1)
    state.case = "conversation"
    print("Verified interactive submission, adopted agent and execution fences; worker and voice refused")

    # Reconnect is not a new mount: a retired session's grant must not follow
    # a fresh LiveSession even with the same IDs, source, peers and agent.
    live = LiveSession(chat, live.route, subscribers=dict(live.subscribers), viewer_revision=1)
    authority.sessions[chat.chat_id] = live
    stream = live.event_stream
    stream.fanout.write = reply
    assert stream.fanout.attach(peer)
    state.turn = "remounted"
    heard("new_mount", prompted=True, duration=0.1)

    state.turn = "rotated"
    state.chain = ("offline", "compressed")
    state.tip = "compressed"
    refused("stale_physical", duration=0.1)
    agent.session_id = state.tip  # worker rebinding; the original runner context survives until turn end
    heard("new_physical", prompted=True, duration=0.11)
    state.turn = "after_rotation"
    runner._ctx.session_id = agent.session_id
    heard("new_physical_reuse", duration=0.12)
    state.chain = ("another_chat", "compressed")
    refused("wrong_owner", duration=0.13)
    state.chain = ("offline", "compressed")
    assert "revoked" in execute("forget_rotated", tool="audio_lens_forget")[-1]["content"] and not reads
    heard("renew_rotated", prompted=True, duration=0.14)
    state.turn = "original_fixture"
    state.chain = ("offline",)
    agent.session_id = state.tip = runner._ctx.session_id = "offline"
    heard("restore_physical", prompted=True, duration=0.15)
    print("Verified logical authority, physical rotation, renewal, reuse and revocation; stale and foreign targets denied")

    def queued_from_other_viewer(turn):
        # Stock records principal but not transport. Simulate another authorized connection
        # of the SAME principal, announcing the same label, then disappearing before drain.
        connection = join(identity, desktop=True)
        other = connection.actor
        assert connection.transport.client_identity == client and connection.transport is not peer
        row = queued[turn] = AdmissionRecord(2, turn, "request-" + turn, other.subject, "offline", conduit_input,
                                             AdmissionIntent.QUEUE, AdmissionStatus.QUEUED, None, 1, None)
        leave(connection)
        return row

    state.turn = queued_from_other_viewer("detached_same_label").admission_id
    heard("detached_same_label", duration=0.1)
    state.case, state.turn = "conversation", "continuous"
    heard("continuous", duration=0.1)
    state.turn = "continuous_next"
    heard("continuous_next", duration=0.11)
    state.principal = "different_principal"
    refused("wrong_submitter", duration=0.12)
    state.principal = actor.subject
    state.case = "absent_claim"
    refused("absent_claim", duration=0.13)
    state.case = "pending"
    assert "revoked" in execute("forget_before_queue", tool="audio_lens_forget")[-1]["content"]
    state.pending = [queued_from_other_viewer("already_queued")]
    state.case, state.turn = "pending", "before_queue"
    heard("before_queue", prompted=True, duration=0.1)
    state.turn = state.pending.pop().admission_id
    state.case = "deny"
    refused("already_queued", prompted=True, duration=0.1)
    state.case = state.turn = "viewer_change"
    refused("viewer_change", prompted=True, duration=0.1)
    state.case, state.turn = "conversation", "resume_after_queue"
    heard("resume_after_queue", prompted=True, duration=0.1)
    print("Verified viewer revision, authenticated principal, missing claim and pending queue fences")

    state.turn = "change"
    old = source.stat()
    original = source.read_bytes()
    source.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    os.utime(source, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert source.stat().st_size == old.st_size and source.stat().st_mtime_ns == old.st_mtime_ns
    state.case = "deny"
    refused("changed", prompted=True, start=15, duration=1)
    refused("do_not_reprompt", start=15, duration=0.9)
    state.case = "once"
    state.turn = "once"
    heard("approve_once", prompted=True, start=16, duration=0.1)
    state.case = "conversation"
    heard("renew", prompted=True, start=16, duration=0.2)
    heard("reuse", start=16, duration=0.21)
    configure(reset_generation=2)
    heard("reset", prompted=True, start=16, duration=0.22)
    configure(reset_generation=2, confirm_local=True)
    state.case = "forced"
    for index in range(2):
        heard("forced" + str(index), prompted=True, start=16, duration=0.23 + index * 0.01)
    configure(reset_generation=2)
    state.case = "conversation"
    heard("renew_after_forced", prompted=True, start=16)
    assert "revoked" in execute("forget", tool="audio_lens_forget")[-1]["content"] and not reads
    print("Verified same-size replacement with mtime restored, denial, once, reset, confirm_local and forget")

    for case in ("skip", "cancelled", "timed_out", "no_answer", "blank", "wrong_stream", "switch_session",
                 "switch_route", "switch_variant", "stale", "switch_profile", "generation", "change_at_prompt",
                 "interrupt", "settings", "swap_context"):
        state.turn = state.case = case
        refused("call_" + case, prompted=True, start=15, duration=1)
        agent.session_id, agent.provider, agent.model = "offline", "openai-codex", "gpt-6.3-astra-900k"
        agent._gateway_session_key = live.route
        agent._interrupt_requested = False
        authority.profile_id, state.generation = str(profile), 1
        configure(reset_generation=2)
    print("Verified failed/stale confirmations and identity changes: no source opened or rendered")

    state.turn = state.case = "conversation"
    heard("restore", prompted=True, duration=0.1)
    for case in ("child", "fork", "automation", "finite", "missing", "not_viewer",
                 "wrong_binding", "wrong_session", "wrong_route", "no_callback", "remote", "detached", "fallback"):
        state.turn = state.case = case
        agent.session_id = "other" if case == "wrong_session" else "offline"
        agent.model = "unknown" if case == "wrong_route" else "gpt-6.3-astra-900k"
        agent.clarify_callback = None if case == "no_callback" else runner._clarify_callback_sync
        agent._provider_fallback_active = case == "fallback"
        peer.desktop_local = case != "remote"
        peer.closed = case == "detached"
        refused("call_" + case, start=15, duration=1)
    agent._provider_fallback_active = False
    state.case, state.turn = "conversation", "validated"
    refused("invalid_view", view="bad")
    refused("wrong_arg", path=str(source))
    state.turn = "protected"
    assert "Protected" in refused("vault", sources=[str(protected)])
    assert "path" in refused("secret", sources=[str(secret)])
    state.turn = "off"
    configure(process_native_audio=False)
    refused("disabled", start=15, duration=1)
    configure(reset_generation=2)
    state.turn = "after_disabled"
    heard("after_disabled", prompted=True, start=15, duration=0.1)
    print("Verified automation, delegation, fork, non-local, unbound, wrong route, fields and disabled controls")

    configure(reset_generation=2)
    state.turn = state.case = "change_at_prompt"
    other = second.read_bytes()
    refused("second_changed_at_prompt", prompted=True, start=15, duration=0.1,
            sources=[str(second), str(source)])
    assert other == second.read_bytes()
    state.turn = state.case = "pair"
    both = heard("aligned", prompted=True, start=15, duration=0.25, sources=[str(second), str(source)], view="left_right")
    for index, path in enumerate((second, source)):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest[:12] in both[4 * index]["text"] and str(path) not in both[4 * index]["text"]
    heard("reuse_second", sources=[str(second)], mode="focus", focus=[15000, 17000], duration=0.1)
    error = refused("end", start=16, duration=0.5, before_read=False)
    assert "decoded end" in error
    for case in ("interrupt_render", "switch_render", "revoke_during_render"):
        state.turn = state.case = case
        refused(case, start=15, duration=0.15, before_read=False)
        assert reads == ["source", "render"]
        agent.model = "gpt-6.3-astra-900k"
        agent._hard_interrupt_requested.clear()
    assert "revoked" in state.revocation
    for case in ("change_render", "reset_render"):
        state.turn, state.case = "regrant_" + case, "conversation"
        heard(state.turn, prompted=True, start=15, duration=0.15)
        state.turn = state.case = case
        refused(case, start=15, duration=0.15, before_read=False)
        assert reads == ["source", "render"]
    print("Verified ordered pair, safe window errors, no emission after interruption, change or revocation")

    # Conversation-scoped folder approval (non-recursive) + profile allowed_folders (recursive).
    configure(reset_generation=4)
    third = source.parent / "third.wav"
    third.write_bytes(second.read_bytes())
    nested_dir = source.parent / "nested"
    nested_dir.mkdir(exist_ok=True)
    nested = nested_dir / "nested.wav"
    nested.write_bytes(second.read_bytes())
    outside_dir = source.parent.parent / "outside"
    outside_dir.mkdir(exist_ok=True)
    outside = outside_dir / "other.wav"
    outside.write_bytes(second.read_bytes())

    state.turn, state.case = "folder_grant", "folder"
    heard("folder_grant", prompted=True, start=0, duration=0.1, sources=[str(source)])
    heard("folder_new_file", prompted=False, start=0, duration=0.1, sources=[str(third)])
    third.write_bytes(source.read_bytes())
    heard("folder_replaced_file", prompted=False, start=0, duration=0.1, sources=[str(third)])
    state.case, state.expected_source = "once", nested
    heard("folder_nonrecursive_sub", prompted=True, start=0, duration=0.1, sources=[str(nested)])
    assert "revoked" in execute("forget_folder", tool="audio_lens_forget")[-1]["content"]
    state.turn, state.expected_source = "after_forget_folder", third
    heard("after_forget_folder", prompted=True, start=0, duration=0.1, sources=[str(third)])

    configure(reset_generation=5, allowed_folders=[str(source.parent)])
    state.turn = "allowed_folders_turn"
    heard("allowed_folder_direct", prompted=False, start=0, duration=0.1, sources=[str(third)])
    heard("allowed_folder_nested", prompted=False, start=0, duration=0.1, sources=[str(nested)])
    state.case, state.expected_source = "once", outside
    heard("allowed_folder_outside", prompted=True, start=0, duration=0.1, sources=[str(outside)])
    configure(reset_generation=6, allowed_folders=[str(source.parent)], confirm_local=True)
    state.turn, state.case, state.expected_source = "allowed_folders_confirm_local", "forced", third
    heard("allowed_folder_forced", prompted=True, start=0, duration=0.1, sources=[str(third)])
    state.expected_source = source
    configure(reset_generation=7, allowed_folders=[], confirm_local=False)
    print("Verified conversation folder approval (non-recursive) and profile allowed_folders")

    assert not blocked, blocked
    print(f"Blocked {len(ipv6_probes)} IPv6 loopback bind probe(s); no connect, DNS, sendto or submission")


if __name__ == "__main__":
    main(sys.argv[1])
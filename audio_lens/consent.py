"""In-process interactive owner consent. These bindings are specific to stock Hermes 1.0.4."""
import json
from pathlib import Path
import secrets
import threading
import weakref


class Refused(Exception):
    """Only deliberately public messages cross the tool boundary."""


class _Memory:
    def __init__(self, live):
        self.owner = weakref.ref(live)
        self.lock = threading.Lock()
        self.busy = threading.Lock()
        self.epoch = 0
        self.scope = self.turn = None
        self.grants = {}
        self.folder_grants = set()
        self.calls = self.frames = 0
        self.denied = False

    def clear(self):
        self.grants.clear()
        self.folder_grants.clear()
        self.epoch += 1


def memory(live):
    # The live conversation outlasts agent replacement, viewer reconnects and
    # plugin rediscovery. Retirement or a new mount starts with no permission.
    state = vars(live).setdefault("_audio_lens_native_v1", _Memory(live))
    if state.owner() is not live:
        raise Refused("Cannot share listening permissions with another conversation.")
    if not hasattr(state, "folder_grants"):
        state.folder_grants = set()
    return state


def _interactive_peer(peer, actor, authority, owner):
    from gateway.owner_identity import principal_subject
    from gateway.runtime_bootstrap import _PURPOSE_CAPABILITIES
    from gateway.session_identity import is_authenticated_identity
    from hermes_cli.process_identity import local_desktop_client

    # Only the server's WS upgrade identity counts. A client label is optional
    # and self-declared. Stock maps even internal PTYs to the host principal.
    auth = peer.auth_identity
    interactive = _PURPOSE_CAPABILITIES["interactive"]
    if (peer.closed or not is_authenticated_identity(auth)
            or actor.capabilities != interactive | {"session:operator"}):
        return False
    if auth["provider"] == "local":
        # Stock relays erase the distinction between sign-ins and deployment
        # tokens. Reject even if the relayed client declares itself Desktop.
        # Desktop's shared local socket uses a host-scoped bootstrap grant whose
        # auth profile_id stays on the primary profile when talking to a sibling.
        profile_ok = (auth.get("profile_id") == authority.profile_id
                      or (auth.get("profile_scope") == "host"
                          and isinstance(auth.get("profile_id"), str) and bool(auth.get("profile_id"))))
        return (auth.get("native_bootstrap") is True and auth["user_id"] == owner
                and profile_ok and auth.get("instance_id") == authority.instance_id
                and auth.get("capabilities") == interactive
                and "relayed_login" not in auth and local_desktop_client(auth, peer.desktop_local))
    # Direct dashboard logins are host-scoped. Honor any additional profile
    # stamp; never treat a deployment token or server-internal PTY as a login.
    return (auth["provider"] in ("basic", "nous", "self-hosted") and auth.get("profile_scope") == "host"
            and auth.get("profile_id", authority.profile_id) == authority.profile_id
            and auth.get("instance_id", authority.instance_id) == authority.instance_id
            and principal_subject(auth) == owner)


def _interactive_claim(claim, event):
    from gateway.session_display import admission_submission
    from gateway.session_operator import is_viewer_input

    # viewer_turn alone also covers Kanban and operator submissions. Require
    # the bound submission and an ordinary visible GUI prompt, not voice,
    # machine input or forwarded authorship. Text alone is a valid admission.
    payload = claim.payload
    return (isinstance(claim.request_id, str) and claim.request_id
            and admission_submission(event).get("submission_id") == claim.request_id
            and isinstance(payload.get("text"), str)
            and is_viewer_input({"request_id": claim.request_id, "payload": payload})
            and payload.keys() <= {"text", "attachments_v1", "finite", "surface_v1", "display_v1", "cli_turn_v1"}
            and payload.get("finite", False) is False
            and payload.get("surface_v1", {}).keys() <= {"client"}
            and payload.get("display_v1", {}).keys() <= {"title_preview"}
            and payload.get("cli_turn_v1", {}).keys() <= {"clarify_batch", "model_override"})


def _viewers(authority, live, ref, owner, event, generation):
    from gateway.session_server_requests import may_settle

    denied = Refused("Cannot verify interactive owner and submission. Do not retry.")
    stream = live.event_stream
    revision = live.viewer_revision
    # Stock stores the principal, not a submitting transport. A pending queue
    # or write can predate approval: require fresh, one-use consent in that case.
    busy = live.mutation_lock.locked()
    rows = authority.persistence.admissions.list(session_id=ref.session_id)
    claim, = (row for row in rows if row.status == "started")
    if (claim.admission_id != event.message_id or claim.target_session_id != ref.session_id
            or claim.generation != generation or claim.owner_epoch != authority.epoch
            or claim.principal_id != owner or not _interactive_claim(claim, event)):
        raise denied
    once_only = busy or live.mutation_lock.locked() or len(rows) != 1 or ref.session_id in authority.steer_transfers

    # Either prompt format can be answered by any subscriber. Require exactly
    # the same set of authorized live transports as the fanout, and pin every
    # peer plus the monotonic join revision for this call, not for future turns.
    with stream.lock:
        peers = stream.fanout.transports()
        if (type(revision) is not int or revision <= 0 or live.viewer_revision != revision
                or not peers or len(peers) != len(live.subscribers) or stream.observers):
            raise denied
        snapshot = []
        remaining = {id(peer) for peer in peers}
        for actor in live.subscribers.values():
            peer = authority.events[actor.transport_id]
            if (not actor.transport_id or id(peer) not in remaining or actor.subject != owner
                    or actor.profile_id != ref.profile_id
                    or not _interactive_peer(peer, actor, authority, owner)
                    or not may_settle(authority, actor, ref.session_id, stream)):
                raise denied
            remaining.remove(id(peer))
            snapshot.append((actor, id(peer), peer.auth_identity.copy()))
    return (id(stream), revision, snapshot), once_only


def binding(ctx, session_id, origin, *, forget=False):
    from agent.media_input import decide_media_input_mode
    from agent.subagent_lifecycle import get_active_subagent_parent
    from gateway import session_context as session
    from gateway.run_turn_runner import Platform, TurnRunner
    from gateway.owner_identity import host_owner_subject
    from gateway.session_contract import SessionRef
    from gateway.session_finite import finite_turn_required, unattended_turn, hermes_launched_turn
    from gateway.session_ingress import executing_admission, viewer_turn
    from gateway.session_local import LocalSessionAdapter
    from gateway.session_surface import surface_voice_turn
    from hermes_cli.config import load_config_readonly
    from hermes_constants import get_hermes_home
    from tools.mcp.elicitation import current_form_asker

    denied = Refused("An active, interactive owner conversation is required. Do not retry.")
    agent = get_active_subagent_parent()
    ask = current_form_asker()
    owner = host_owner_subject()
    event = session._SESSION_TURN_EVENT.get()  # bound_turn_origin alone conflates absent and ordinary turns
    route = session.bound_session_key()
    if (not session_id or not route or agent is None or agent.session_id != session_id
            or session.bound_session_env("HERMES_SESSION_ID") != session_id
            or session.bound_session_env("HERMES_SESSION_PLATFORM") != "local"
            or session.bound_session_env("HERMES_CRON_SESSION") or agent.platform != "desktop"
            or ctx.session_surface() != "desktop" or ctx.session_source() != "gui"
            or not executing_admission.get() or event is None or event.internal or event.turn_origin() is not None
            or origin is not None or ctx.turn_origin() is not None or ctx.fork_origin()):
        raise denied
    if (ctx.in_delegated_child(include_subprocesses=True) or agent._delegate_depth != 0
            or agent._parent_session_id or finite_turn_required() is not False or unattended_turn()
            or hermes_launched_turn() or surface_voice_turn()
            or not agent._current_turn_id or agent._interrupt_requested or agent._hard_interrupt_requested.is_set()
            or ask is not agent.clarify_callback or getattr(ask, "__func__", None) is not TurnRunner._clarify_callback_sync):
        raise denied
    runner = ask.__self__
    turn = runner._ctx
    authority, chat, generation = runner._approval_owner
    live = authority.sessions[chat]
    home = get_hermes_home().resolve(strict=True)
    # Nonbatch clarify calls this adapter before publishing a pending control.
    adapter = turn._status_adapter
    if (not isinstance(adapter, LocalSessionAdapter) or adapter.authority is not authority
            or turn._status_chat_id != chat or not adapter.authorize_source(live.source)):
        raise denied
    adopted_generation, adopted_agent = authority.adopted[chat]
    if (type(generation) is not int or generation <= 0 or adopted_generation != generation
            or adopted_agent is not agent or authority.executing.get(chat) != generation
            or live.event_stream.execution != {"authority_epoch": authority.epoch,
                                               "execution_generation": generation,
                                               "admission_id": turn.inbound_message_id}
            or turn.agent_holder[0] is not agent or not turn.session_id or not turn.inbound_message_id
            or event.message_id != turn.inbound_message_id
            or not chat or agent._chat_id != chat or agent._gateway_session_key != route
            or session.bound_session_env("HERMES_SESSION_CHAT_ID") != chat
            or session.bound_session_env("HERMES_SESSION_PROFILE") != (turn.source.profile or "")
            or Path(authority.profile_id).resolve(strict=True) != home
            or viewer_turn.get() is not live or live.route != route or turn.session_key != route):
        raise denied
    for source in (event.source, turn.source, live.source):
        if (source.platform != Platform.LOCAL or source.chat_id != chat or source.profile != turn.source.profile
                or not owner or source.user_id != owner):
            raise denied
    # Compression rebinds the agent and worker to the new physical transcript.
    # The runner can still name its ancestor; approvals stay on the logical FIFO.
    ref = SessionRef(authority.profile_id, chat)
    if (authority.logical_owner(session_id) != chat or authority.physical_target(ref) != session_id
            or (turn.session_id != session_id and turn.session_id not in authority.persistence.lineage.lineage(session_id))):
        raise denied
    authority.check_approval_generation(chat, generation)
    viewer, once_only = _viewers(authority, live, ref, owner, event, generation)
    if not forget and (agent.provider != "openai-codex" or agent.api_mode != "codex_responses"
            or agent.model not in ("gpt-6.3-astra", "gpt-6.3-astra-900k")
            or agent.base_url != "https://chatgpt.com/backend-api/codex"
            or getattr(agent, "_pre_agent_fallback", None) is not False
            or getattr(agent, "_provider_fallback_active", False) or getattr(agent, "_fallback_activated", False)
            or decide_media_input_mode("audio", agent.provider, agent.model, load_config_readonly(),
                                       api_mode=agent.api_mode) != "native"):
        raise Refused("Native Astra via the primary OpenAI Codex route is required. Do not retry.")
    scope = (home, turn.source.profile, chat, session_id, route, id(authority), owner, agent.model)
    current = (turn.inbound_message_id, agent._current_turn_id, turn.session_id, generation,
               id(ask), id(event), id(adapter), viewer)
    return agent, scope, current, once_only, memory(live)


def confirm(agent, files, options, every_time):
    from tools.mcp.elicitation import current_form_asker

    ask = current_form_asker()
    if ask is not agent.clarify_callback or not callable(ask):
        raise Refused("Confirmation surface changed. Do not retry.")
    nonce = secrets.token_hex(8)
    once = "Allow once " + nonce
    reuse = "Allow for this conversation " + nonce
    folders = list(dict.fromkeys(str(path.parent) for path in files))
    folder_label = "Allow folder for this conversation " if len(folders) == 1 else "Allow folders for this conversation "
    folder_reuse = folder_label + nonce
    choices = ["Deny", once] if every_time else ["Deny", once, reuse, folder_reuse]
    duration = options["duration"] if options["duration"] is not None else "automatic (may include entire file)"
    sources = "\n".join(f"{json.dumps(str(path), ensure_ascii=False)} ({stamp[2]} bytes)" for path, stamp in files.items())
    question = (f"Read and verify these full files locally and send audio to {agent.model} via {agent.provider}? "
                "Hermes history can retain, resend, retire or pass audio to fallback routes. "
                "Revoking access cannot recall prior results.\n"
                f"Start {options['start']}s; duration in seconds: {duration}; {options['view']}, {options['mode']} "
                f"{options['focus'] or ''}.\n")
    if not every_time:
        folder_list = ", ".join(json.dumps(folder, ensure_ascii=False) for folder in folders)
        question += ("Conversation file approval covers any excerpt or transform of these unchanged files. "
                     f"Folder approval covers audio files directly inside {folder_list} (not subfolders) "
                     "for this conversation across authenticated owner clients.\n")
    result = ask([dict(qid="q0", question=question + sources, choices=choices, multi_select=False)])
    if result == {"outcome": "submitted", "answers": {"q0": once}}:
        return "once"
    if not every_time and result == {"outcome": "submitted", "answers": {"q0": reuse}}:
        return "files"
    if not every_time and result == {"outcome": "submitted", "answers": {"q0": folder_reuse}}:
        return "folders"
    raise Refused("No fresh listening approval. Do not retry.")

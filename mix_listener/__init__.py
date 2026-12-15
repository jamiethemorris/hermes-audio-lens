"""Hermes Mix Listener. No startup file access, transport or global hooks."""


def register(ctx):
    if not callable(getattr(ctx, "register_audio_processor", None)):
        if callable(getattr(ctx, "register_tool", None)):
            from .native104 import register_native
            return register_native(ctx)
        raise RuntimeError("Mix Listener requires the audio processor bridge v1 or a tool registry.")
    from .processor import RATE, VIEWS, HELP, render
    from .settings import policy
    from . import library

    setattr(render, "policy", policy)
    setattr(render, "library", library)
    ctx.register_audio_processor(version=1, rate=RATE, views=VIEWS, guidance=HELP, render=render)

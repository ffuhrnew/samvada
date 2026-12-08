"""Example plugin. Copy this folder to start your own."""
from samvada.plugin import Plugin
from samvada import ui

plugin = Plugin("ping")
_history: list[list] = []


@plugin.page("/", title="Ping", icon="radar")
async def page(ctx):
    return ui.Page("Ping", [
        ui.Heading("Ping a destination"),
        ui.Form(action="ping.run", fields=[ui.Field("hash", "Destination hash")], submit="Ping"),
        ui.Table(["Destination", "Result"], _history),
    ])


@plugin.action("ping.run")
async def run(ctx, values):
    # M1: replace with ctx.rns.ping(values["hash"])
    _history.append([values["hash"], "not implemented yet"])


@plugin.on("announce.received")
async def on_announce(ctx, event):
    pass

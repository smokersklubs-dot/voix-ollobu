"""Server-side adapter only. Never copy into a Unity project.

The host first authenticates the user, checks their access to the bot and the
approved text, and selects the corresponding account credential. The HTTP client
must use a trusted base URL and a finite timeout. Never read either from the app.
"""
import re


async def issue_preview(client, *, service_key, allowed_bot, approved_text, request):
    if (not isinstance(request, dict) or request.get("consent") is not True
            or request.get("botId") != allowed_bot or request.get("mode") != "preview"
            or request.get("text") != approved_text or not isinstance(allowed_bot, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", allowed_bot)
            or not isinstance(approved_text, str) or not approved_text.strip()
            or len(approved_text) > 360 or approved_text != approved_text.strip()):
        raise PermissionError("Préécoute non autorisée.")
    body = {"botId": allowed_bot, "text": approved_text, "consent": True, "mode": "preview"}
    async with client.post("/v1/tickets", json=body, allow_redirects=False,
                           headers={"Authorization": "Bearer " + service_key}) as response:
        if response.status != 200:
            raise RuntimeError("Émission du ticket refusée.")
        ticket = (await response.json()).get("ticket")
        if not isinstance(ticket, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", ticket):
            raise RuntimeError("Ticket invalide.")
        return ticket

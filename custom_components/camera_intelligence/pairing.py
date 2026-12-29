"""Certificate-pinned, single-request development transport."""

import asyncio
import ipaddress
import json
import re

import aiohttp

from .scheduler import validate


def endpoint(address):
    host, _, port = address.partition(":")
    ip = ipaddress.IPv4Address(host)
    if not (
        ip.is_loopback
        or ip.packed[0] == 10
        or ip.packed[:2] == bytes([192, 168])
        or (ip.packed[0] == 172 and 16 <= ip.packed[1] <= 31)
    ):
        raise ValueError("Use a private IPv4 address")
    if not port:
        port = "8443"
    if not re.fullmatch("[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("Invalid port")
    return f"https://{ip}:{int(port)}"


async def request(config, path, body=None, model=None):
    headers = {}
    if path != "/pair":
        headers["Authorization"] = "Bearer " + config["key"]
    if model:
        headers.update(
            {
                "Content-Type": "application/octet-stream"
                if path == "/evaluate"
                else "image/jpeg",
                "X-Model": model,
            }
        )
    try:
        pin = aiohttp.Fingerprint(bytes.fromhex(config["pin"]))
        async with (
            asyncio.timeout(5),
            aiohttp.ClientSession(
                trust_env=False,
                auto_decompress=False,
                cookie_jar=aiohttp.DummyCookieJar(),
            ) as client,
        ):
            async with client.request(
                "GET" if body is None else "POST",
                endpoint(config["address"]) + path,
                headers=headers,
                data=body,
                ssl=pin,
                allow_redirects=False,
            ) as reply:
                if reply.status != 200 or not 0 < (reply.content_length or 0) <= 65536:
                    raise ValueError("Worker refused request")
                data = json.loads(await reply.content.readexactly(reply.content_length))
                if not isinstance(data, dict):
                    raise ValueError("Invalid response")
                return data
    except (
        aiohttp.ClientError,
        OSError,
        asyncio.IncompleteReadError,
        ValueError,
        RecursionError,
    ):
        raise RuntimeError("Worker unavailable or untrusted") from None


async def pair(address, invitation):
    if not re.fullmatch(r"[a-f0-9]{64}\.[a-f0-9]{48}", invitation):
        raise ValueError("Invalid invitation")
    pin, code = invitation.split(".")
    config = {"address": address, "pin": pin}
    result = await request(config, "/pair", code.encode())
    key = result.get("key")
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid pairing reply")
    config["key"] = key
    models = result.get("models")
    if models not in (["nano"], ["small"], ["nano", "small"]):
        raise ValueError("Unknown models")
    config["evaluation"] = result.get("evaluation") is True
    config["models"] = models
    return config


async def detect(config, model, image):
    data = await request(
        config, "/evaluate" if config.get("evaluation") else "/detect", image, model
    )
    try:
        if data["model"] != model or not isinstance(data["objects"], list):
            raise ValueError("Wrong worker reply")
        return validate(
            (data["label"], data["score"], data["inference_ms"], data["objects"])
        )
    except (KeyError, TypeError, OverflowError, ValueError):
        raise ValueError("Invalid detection response") from None

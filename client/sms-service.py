import asyncio
import json
import os
import re
import time
from paths import state, open_history
from phone_numbers import home_region, number

os.umask(0o077)
db = open_history()
db.execute(
    "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, stamp REAL, kind TEXT, peer TEXT, body TEXT, status TEXT, request_id TEXT UNIQUE)"
)
db.execute(
    "UPDATE messages SET status='uncertain' WHERE kind='out' AND status='pending'"
)
pending = {}
upstream = None


def peer_name(value):
    match = re.search(r"(?:tel:|sips?:)([^@;>\s]+)", value, re.I)
    peer = match[1] if match else value
    return number(peer, home_region()) or peer


log_offset = 0
line_registered = False


def registered():
    global log_offset, line_registered
    if upstream is None or not (state / "tunnel/pcscf").is_file():
        return False
    path = state / "ims.log"
    try:
        with path.open("rb") as src:
            if src.seek(0, 2) < log_offset:
                log_offset, line_registered = 0, False
            src.seek(log_offset)
            for data in src:
                row = re.sub(rb"\x1b\[[;0-9]*m", b"", data).strip()
                if re.fullmatch(rb"ims: REGISTERED \(200 OK\), expires [0-9]+ s", row):
                    line_registered = True
                elif row.startswith(
                    (
                        b"ims: registration failed",
                        b"ims: deregistered",
                        b"ims: REGISTER rejected",
                    )
                ):
                    line_registered = False
            log_offset = src.tell()
    except OSError:
        return False
    return line_registered


def record(kind, peer, body, status="", token=None):
    db.execute(
        "INSERT INTO messages(stamp,kind,peer,body,status,request_id) VALUES(?,?,?,?,?,?)",
        (time.time(), kind, peer, body, status, token),
    )


def handle_event(event):
    if event.get("message") and isinstance(event.get("body"), str):
        record("in", peer_name(event.get("from", "")), event["body"])
    elif event.get("type") == "MODULE":
        match = re.fullmatch(
            r"sms,(sent|failed),([0-9]+),([^,]+),([0-9]+)", event.get("param", "")
        )
        if match:
            result, ref, to, cause = match.groups()
            record(
                "receipt",
                peer_name(to),
                ref,
                "accepted" if result == "sent" else "rejected " + cause,
            )
    elif event.get("response"):
        future = pending.get(event.get("token"))
        if future is not None and not future.done():
            future.set_result(event)


async def listen_ims():
    global upstream
    while True:
        try:
            reader, upstream = await asyncio.open_connection("127.0.0.1", 4444)
            while True:
                prefix = await reader.readuntil(b":")
                if not re.fullmatch(rb"[0-9]{1,7}:", prefix):
                    raise ValueError("Invalid local control frame")
                length = int(prefix[:-1])
                if length > 1024 * 1024:
                    raise ValueError("Oversized local control frame")
                payload = await reader.readexactly(length)
                if await reader.readexactly(1) != b",":
                    raise ValueError("Invalid local control frame")
                handle_event(json.loads(payload))
        except (
            OSError,
            ValueError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ):
            pass
        finally:
            if upstream is not None:
                upstream.close()
            upstream = None
            for f in pending.values():
                if not f.done():
                    f.set_exception(ConnectionError())
        await asyncio.sleep(0.25)


async def submit(req):
    if req.get("action") == "status":
        return {"connected": upstream is not None, "registered": registered()}
    to = number(req.get("to", ""), home_region())
    body = req.get("text", "")
    token = req.get("id", "")
    if (
        not isinstance(body, str)
        or not body.strip()
        or "\x00" in body
        or not to
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", token)
    ):
        return {"status": "invalid"}
    if row := db.execute(
        "SELECT status FROM messages WHERE request_id=?", (token,)
    ).fetchone():
        return {"status": row[0]}
    if not registered():
        return {"status": "offline"}
    record("out", to, body, "pending", token)
    future = asyncio.get_running_loop().create_future()
    pending[token] = future
    result = "uncertain"
    try:
        data = json.dumps(
            {"command": "sms", "params": to + " " + body, "token": token}
        ).encode()
        upstream.write(str(len(data)).encode() + b":" + data + b",")
        await upstream.drain()
        reply = await asyncio.wait_for(future, 5)
        if reply.get("ok"):
            result = "submitted"
        elif "no smsc" in reply.get("data", "").lower():
            result = "no_smsc"
        elif "too long" in reply.get("data", "").lower():
            result = "too_long"
        else:
            result = "failed"
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        pending.pop(token, None)
        db.execute("UPDATE messages SET status=? WHERE request_id=?", (result, token))
    return {"status": result}


async def local_client(reader, writer):
    try:
        req = json.loads(await asyncio.wait_for(reader.readline(), 5))
        reply = await submit(req)
        writer.write(json.dumps(reply).encode() + b"\n")
        await writer.drain()
    except (OSError, TypeError, ValueError, asyncio.TimeoutError):
        pass
    finally:
        writer.close()


async def main():
    pipe = state / "sms.sock"
    pipe.unlink(missing_ok=True)
    server = await asyncio.start_unix_server(local_client, path=str(pipe), limit=8192)
    os.chmod(pipe, 0o600)
    async with server:
        await asyncio.gather(server.serve_forever(), listen_ims())


if __name__ == "__main__":
    asyncio.run(main())

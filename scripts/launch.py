"""Start the local studio, or reopen a running instance."""
import http.client
import json
import os
import socket
import webbrowser

import uvicorn

HOST = "127.0.0.1"


def show_studio(port: int) -> None:
    url = f"http://{HOST}:{port}/"
    print(f"BANCUT is ready at {url}", flush=True)
    if not os.environ.get("BANCUT_NO_BROWSER"):
        webbrowser.open(url)


def already_running(port: int) -> bool:
    connection = http.client.HTTPConnection(HOST, port, timeout=1)
    try:
        connection.request("GET", "/openapi.json")
        response = connection.getresponse()
        if response.status != 200:
            return False
        schema = json.loads(response.read(2_000_000))
        return isinstance(schema, dict) and schema.get("info", {}).get("title") == "BANCUT"
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return False
    finally:
        connection.close()


class StudioServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            print("Keep this window open. Press Ctrl+C to stop BANCUT.")
            show_studio(self.config.port)


def main() -> None:
    for port in range(8000, 8010):
        with socket.socket() as listener:
            try:
                listener.bind((HOST, port))
            except OSError:
                if already_running(port):
                    show_studio(port)
                    return
                continue
            server = StudioServer(uvicorn.Config("app.main:app", host=HOST, port=port))
            server.run(sockets=[listener])
            if not server.started:
                raise SystemExit("BANCUT could not start.")
            return
    raise SystemExit("Ports 8000-8009 are busy. Close an unused server and try again.")


if __name__ == "__main__":
    main()

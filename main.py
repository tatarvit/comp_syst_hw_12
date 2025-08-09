import os
import socket
import json
import logging
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from multiprocessing import Process
from urllib.parse import parse_qs, urlparse
from pymongo import MongoClient

HTTP_HOST = "0.0.0.0"
HTTP_PORT = 3000
UDP_HOST = "0.0.0.0"
UDP_PORT = 5000

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# Папка со статикой
BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/message.html": ("message.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/logo.png": ("logo.png", "image/png"),
}
ERROR_FILE = ("error.html", "text/html; charset=utf-8")


def udp_socket_server():
    mongo_url = os.getenv("MONGO_URL", "mongodb://localhost:27017/messages_db")
    parsed = urlparse(mongo_url)
    db_name = parsed.path.lstrip("/") or "messages_db"
    client = MongoClient(mongo_url)
    db = client[db_name]
    collection = db["messages"]

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((UDP_HOST, UDP_PORT))
    logging.info(f"UDP server listening on {UDP_HOST}:{UDP_PORT}, MongoDB: {mongo_url} (db={db_name})")

    while True:
        try:
            data, addr = sock.recvfrom(64 * 1024)
            payload = json.loads(data.decode("utf-8"))
            doc = {
                "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
                "username": payload.get("username", "").strip(),
                "message": payload.get("message", "").strip(),
            }
            if not (doc["username"] or doc["message"]):
                continue
            collection.insert_one(doc)
            logging.info(f"Saved from {addr}: {doc}")
        except Exception as e:
            logging.error(f"UDP server error: {e}")


class SimpleHandler(BaseHTTPRequestHandler):
    def _send_file(self, path_key):
        file_name, content_type = FILES.get(path_key, ERROR_FILE)
        try:
            with open(os.path.join(BASE_DIR, file_name), "rb") as f:
                body = f.read()
            status = 200 if path_key in FILES else 404
        except FileNotFoundError:
            body = b"404 Not Found"
            content_type = "text/plain; charset=utf-8"
            status = 404

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in FILES:
            logging.info(f"GET {self.path} from {self.client_address[0]}")
            self._send_file(self.path)
        else:
            logging.warning(f"404 Not Found: GET {self.path} from {self.client_address[0]}")
            self._send_file("__404__")

    def do_POST(self):
        if self.path != "/message":
            logging.warning(f"404 Not Found: POST {self.path} from {self.client_address[0]}")
            self._send_file("__404__")
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(content_length).decode("utf-8")
        form = parse_qs(raw, keep_blank_values=True)
        username = (form.get("username", [""])[0]).strip()
        message = (form.get("message", [""])[0]).strip()

        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            payload = json.dumps({"username": username, "message": message}).encode("utf-8")
            sock.sendto(payload, ("127.0.0.1", UDP_PORT))
            logging.info(f"Message sent to UDP: {username} -> {message}")
        except Exception as e:
            logging.error(f"HTTP UDP send error: {e}")

        self.send_response(302)
        self.send_header("Location", "/")
        self.end_headers()


def run_http_server():
    httpd = HTTPServer((HTTP_HOST, HTTP_PORT), SimpleHandler)
    logging.info(f"HTTP server running at http://{HTTP_HOST}:{HTTP_PORT}")
    httpd.serve_forever()


def main():
    p = Process(target=udp_socket_server, daemon=True)
    p.start()
    try:
        run_http_server()
    finally:
        if p.is_alive():
            p.terminate()
            p.join()


if __name__ == "__main__":
    main()

import os
import time
import socket
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

APP_VERSION = "2.0"


def compute_primes(duration_seconds: float) -> tuple[int, float]:
    start = time.perf_counter()
    count = 0
    num = 2
    while (time.perf_counter() - start) < duration_seconds:
        is_prime = True
        limit = int(num ** 0.5) + 1
        for i in range(2, limit):
            if num % i == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1
    elapsed = round(time.perf_counter() - start, 2)
    return count, elapsed


@app.route("/api/message", methods=["GET"])
def get_message():
    return jsonify({
        "message": "Hello from Python! v2.0",
        "application": "Kubernetes homework"
    }), 200


@app.route("/api/info", methods=["GET"])
def get_info():
    return jsonify({
        "hostname": socket.gethostname(),
        "version": APP_VERSION
    }), 200


@app.route("/api/compute", methods=["GET"])
def compute():
    raw_seconds = request.args.get("seconds", default="2")
    try:
        seconds = float(raw_seconds)
    except ValueError:
        seconds = 2.0

    seconds = max(0.1, min(seconds, 15.0))

    result, elapsed = compute_primes(seconds)
    return jsonify({
        "hostname": socket.gethostname(),
        "execution_time": elapsed,
        "calculation": "prime numbers",
        "result": result
    }), 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


def send_compute_request(url: str, duration: int):
    try:
        resp = requests.get(
            f"{url}/api/compute",
            params={"seconds": duration},
            timeout=duration + 15
        )
        return resp.status_code, resp.json()
    except Exception as exc:
        return None, str(exc)


def run_load_generator():
    backend_url = os.environ.get("BACKEND_URL", "http://python-backend:5001").rstrip("/")
    request_interval = float(os.environ.get("REQUEST_INTERVAL", "1"))
    compute_duration = int(os.environ.get("COMPUTE_DURATION", "5"))
    concurrent_requests = int(os.environ.get("CONCURRENT_REQUESTS", "3"))

    logger.info(
        "Starting load generator -> BACKEND_URL=%s, INTERVAL=%ss, DURATION=%ss, CONCURRENT=%s",
        backend_url, request_interval, compute_duration, concurrent_requests
    )

    while True:
        with ThreadPoolExecutor(max_workers=concurrent_requests) as executor:
            futures = [
                executor.submit(send_compute_request, backend_url, compute_duration)
                for _ in range(concurrent_requests)
            ]
            for future in as_completed(futures):
                status, data = future.result()
                if status == 200:
                    logger.info(
                        "OK (200) | host=%s | time=%ss | primes=%s",
                        data.get("hostname"), data.get("execution_time"), data.get("result")
                    )
                else:
                    logger.error("Request failed | status=%s | detail=%s", status, data)

        time.sleep(request_interval)


if __name__ == "__main__":
    mode = os.environ.get("APP_MODE", "server").strip().lower()
    if mode == "server":
        logger.info("Starting Flask backend server on port 5000...")
        app.run(host="0.0.0.0", port=5000, threaded=True)
    elif mode == "load-generator":
        run_load_generator()
    else:
        raise ValueError(f"Unsupported APP_MODE: {mode}. Use 'server' or 'load-generator'.")
"""canvas 부하 테스트(#295). 운영 파드와 같은 제한(CPU 0.5, 메모리 768Mi)의 canvas를 컨테이너로 띄우고 사용자를 늘려 본다.

    ./gradlew :canvas:bootJar
    python3 services/canvas/loadtest/run.py                       # 기본 단계
    python3 services/canvas/loadtest/run.py --pods 2 50:10 100:10 # 파드 2개, "전체 사용자:캔버스당 사용자"

macOS에서는 앞에 `caffeinate -i`를 붙인다. 절전에 들어가면 그 시간이 지연으로 잡힌다.

필요한 것: Docker, k6. DB·Kafka·canvas는 이 스크립트가 띄우고 끝나면 지운다. 방법과 결과는 docs/backend/canvas.md 15장.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[3]
NAME = "canvas-load"
SECRET = "load-test-only-jwt-secret-0123456789abcdef"
PORT = 18097
AUTH_PORT = 18090


def sh(*args: str, check: bool = True, **kw) -> str:
    done = subprocess.run(args, capture_output=True, text=True, **kw)
    if check and done.returncode:
        raise RuntimeError(f"{' '.join(args[:6])} …\n{done.stderr.strip()[-1500:]}")
    return done.stdout.strip()


def wait(what: str, ready, seconds: int = 120) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            if ready():
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"{what}이(가) 준비되지 않았습니다.")


class AuthStub(BaseHTTPRequestHandler):
    """canvas가 저장·구독 때 부르는 auth 사용자 조회의 대역."""

    protocol_version = "HTTP/1.1"

    def do_GET(self):
        ids = [i for v in parse_qs(urlparse(self.path).query).get("ids", []) for i in v.split(",")]
        body = json.dumps({"data": [{"id": int(i), "name": f"사용자{i}", "dept": "부하"} for i in ids]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def down() -> None:
    names = sh("docker", "ps", "-aq", "--filter", f"name=^{NAME}-").split()
    if names:
        sh("docker", "rm", "-f", "-v", *names)
    sh("docker", "network", "rm", NAME, check=False)


def up(pods: int) -> None:
    jars = [j for j in (ROOT / "services/canvas/build/libs").glob("*.jar") if "plain" not in j.name]
    if not jars:
        sys.exit("먼저 ./gradlew :canvas:bootJar 를 실행하세요.")
    down()
    sh("docker", "network", "create", NAME)
    run = ["docker", "run", "-d", "--network", NAME]
    sh(*run, "--name", f"{NAME}-pg", "-e", "POSTGRES_PASSWORD=local", "postgres:18")
    kafka = f"{NAME}-kafka"
    env = {"NODE_ID": "1", "PROCESS_ROLES": "broker,controller", "CONTROLLER_QUORUM_VOTERS": f"1@{kafka}:9093",
           "LISTENERS": "PLAINTEXT://:9092,CONTROLLER://:9093", "ADVERTISED_LISTENERS": f"PLAINTEXT://{kafka}:9092",
           "CONTROLLER_LISTENER_NAMES": "CONTROLLER", "LISTENER_SECURITY_PROTOCOL_MAP": "PLAINTEXT:PLAINTEXT,CONTROLLER:PLAINTEXT",
           "INTER_BROKER_LISTENER_NAME": "PLAINTEXT", "OFFSETS_TOPIC_REPLICATION_FACTOR": "1",
           "GROUP_INITIAL_REBALANCE_DELAY_MS": "0"}
    sh(*run, "--name", kafka, *[x for k, v in env.items() for x in ("-e", f"KAFKA_{k}={v}")], "apache/kafka:3.9.0")

    psql = ["docker", "exec", "-i", f"{NAME}-pg", "psql", "-h", "127.0.0.1", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
    wait("DB", lambda: sh(*psql, "-c", "select 1"))
    migrations = sorted((ROOT / "services/research/src/main/resources/db/migration").glob("V*.sql"),
                        key=lambda p: int(re.match(r"V(\d+)__", p.name)[1]))
    sql = "create schema app; set search_path = app;\n" + "\n".join(p.read_text(encoding="utf-8") for p in migrations)
    sh(*psql, input=sql)
    wait("Kafka", lambda: sh("docker", "exec", kafka, "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", f"{kafka}:9092",
                             "--create", "--if-not-exists", "--topic", "telescope.canvas.realtime", "--partitions", "3") or True)

    for i in range(pods):
        sh(*run, "--name", f"{NAME}-{i}", "--cpus", "0.5", "--memory", "768m", "-p", f"127.0.0.1:{PORT + i}:8080",
           "--add-host", "host.docker.internal:host-gateway", "-v", f"{jars[0]}:/app.jar:ro",
           "-e", "JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=75", "-e", "SERVER_PORT=8080",
           "-e", f"SPRING_DATASOURCE_URL=jdbc:postgresql://{NAME}-pg:5432/postgres",
           "-e", "SPRING_DATASOURCE_USERNAME=postgres", "-e", "SPRING_DATASOURCE_PASSWORD=local",
           "-e", f"KAFKA_BOOTSTRAP_SERVERS={kafka}:9092", "-e", f"JWT_SECRET={SECRET}", "-e", "INTERNAL_API_KEY=local",
           "-e", f"AUTH_SERVICE_BASE_URL=http://host.docker.internal:{AUTH_PORT}",
           "eclipse-temurin:21-jdk", "java", "-jar", "/app.jar")
    for i in range(pods):
        wait(f"canvas {i}", lambda: urllib.request.urlopen(f"http://127.0.0.1:{PORT + i}/actuator/health", timeout=2).status == 200, 240)


def scrape(pod: int) -> dict[str, float]:
    text = urllib.request.urlopen(f"http://127.0.0.1:{PORT + pod}/actuator/prometheus", timeout=10).read().decode()
    return {k: float(v) for k, v in re.findall(r"^([a-zA-Z_]+(?:\{[^}]*\})?) (\S+)$", text, re.M)}


def cpu_usec(pod: int) -> int:
    return int(re.search(r"usage_usec (\d+)", sh("docker", "exec", f"{NAME}-{pod}", "cat", "/sys/fs/cgroup/cpu.stat"))[1])


class Watch(threading.Thread):
    """측정 구간 동안 파드 상태를 본다. 파드가 여럿이면 가장 나쁜 값이다."""

    def __init__(self, pods: int, delay: float, seconds: float):
        super().__init__(daemon=True)
        self.pods, self.delay, self.seconds, self.out = pods, delay, seconds, {}

    def run(self):
        time.sleep(self.delay)
        start, cpu = time.time(), [cpu_usec(i) for i in range(self.pods)]
        peak = {"queue": 0.0, "db_wait": 0.0, "db_active": 0.0, "heap_mb": 0.0, "slow": 0.0, "relay_drop": 0.0}
        while time.time() < start + self.seconds:
            for i in range(self.pods):
                try:
                    m = scrape(i)
                except Exception:
                    continue
                now = {"queue": m.get('executor_queued_tasks{name="clientOutboundChannelExecutor"}', 0),
                       "db_wait": m.get('hikaricp_connections_pending{pool="HikariPool-1"}', 0),
                       "db_active": m.get('hikaricp_connections_active{pool="HikariPool-1"}', 0),
                       "heap_mb": sum(v for k, v in m.items() if k.startswith('jvm_memory_used_bytes{area="heap"')) / 2**20,
                       "slow": m.get("canvas_ws_slow_closed_total", 0), "relay_drop": m.get("canvas_relay_dropped_total", 0)}
                peak = {k: max(peak[k], v) for k, v in now.items()}
            time.sleep(3)
        took = time.time() - start
        peak["cpu_pct"] = max((cpu_usec(i) - cpu[i]) / 1e6 / took / 0.5 * 100 for i in range(self.pods))
        self.out = peak


def step(users: int, per_canvas: int, args) -> dict:
    ramp = max(5, users // 10)
    out = Path(tempfile.mkdtemp()) / "k6.json"
    env = {**os.environ, "USERS": str(users), "PER_CANVAS": str(per_canvas), "CURSOR_HZ": str(args.cursor_hz),
           "SAVE_SECONDS": str(args.save_seconds), "RAMP": str(ramp), "HOLD": str(args.hold), "JWT_SECRET": SECRET,
           "OUT": str(out), "BASES": ",".join(f"http://127.0.0.1:{PORT + i}" for i in range(args.pods))}
    watch = Watch(args.pods, ramp + 4, args.hold - 3)
    watch.start()
    done = subprocess.run(["k6", "run", "-q", str(Path(__file__).with_name("canvas.js"))], env=env, capture_output=True, text=True)
    if not out.exists():
        raise RuntimeError(f"k6 실패: {done.stderr[-1500:]}")
    watch.join()
    k = json.loads(out.read_text())
    val = lambda name, stat: round(k.get(name, {}).get("values", {}).get(stat, 0), 1)
    row = {"users": users, "per_canvas": per_canvas, "seen_p50": val("edit_seen_ms", "med"), "seen_p95": val("edit_seen_ms", "p(95)"),
           "cursor_p95": val("cursor_seen_ms", "p(95)"), "save_p95": val("save_ms", "p(95)"), "saves": val("save_ms", "count"),
           "save_fail": val("save_failed", "count"), "msg_per_s": round(val("messages_received", "count") / args.hold),
           "dropped": val("ws_dropped", "count"), "refused": val("ws_refused", "count"),
           **{key: round(v, 1) for key, v in watch.out.items()}}
    print(json.dumps(row), flush=True)
    return row


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("steps", nargs="*", default=["20:10", "50:10", "100:10", "200:10", "20:20", "40:40"])
    ap.add_argument("--pods", type=int, default=1)
    ap.add_argument("--hold", type=int, default=40, help="단계마다 재는 시간(초)")
    ap.add_argument("--cursor-hz", type=float, default=5, help="사용자마다 초당 커서 전송 수(서버 상한 20)")
    ap.add_argument("--save-seconds", type=float, default=5, help="사용자마다 저장 간격")
    args = ap.parse_args()
    auth = ThreadingHTTPServer(("0.0.0.0" if sys.platform == "linux" else "127.0.0.1", AUTH_PORT), AuthStub)
    threading.Thread(target=auth.serve_forever, daemon=True).start()
    try:
        up(args.pods)
        print("# 예열(버림)", flush=True)
        for _ in range(3):
            step(20, 10, args)  # JIT이 끝나기 전 값은 쓰지 않는다
        print("# 결과", flush=True)
        for s in args.steps:
            step(*map(int, s.split(":")), args)
            time.sleep(10)  # 앞 단계에서 밀린 일이 다음 단계에 섞이지 않게 한다
    finally:
        down()


if __name__ == "__main__":
    main()

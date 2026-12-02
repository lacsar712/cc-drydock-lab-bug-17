"""race_dd_b_aud — 并发双请求脚本：连点同一进坞申请。

对运行中的坞检台服务连发两个同 payload 的 POST /api/dock-applications，
然后核对：业务行是否单行收敛、create 审计行是否随之同数（账实联查）。
用法：python race_dd_b_aud.py --base http://127.0.0.1:12956 --user dispatcher --pass drydock
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.parse
import urllib.error
import urllib.request

PAYLOAD = {
    "ship_id": 1,
    "apply_no": "DA-RACE-LIVE-001",
    "planned_berth": "6号坞位",
    "planned_start": "2026-08-20 08:00",
    "planned_end": "2026-08-30 18:00",
    "priority": "紧急",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def _login(base: str, user: str, password: str) -> str:
    body = urllib.parse.urlencode({"username": user, "password": password}).encode()
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        resp = opener.open(
            urllib.request.Request(base + "/login", data=body, method="POST")
        )
    except urllib.error.HTTPError as exc:  # 303 is raised when not followed
        resp = exc
    cookie = resp.headers.get("set-cookie", "")
    token = cookie.split(";", 1)[0]
    if not token:
        raise SystemExit("登录未取得会话 cookie")
    return token


def _post(base: str, token: str, payload: dict) -> int:
    req = urllib.request.Request(
        base + "/api/dock-applications",
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Cookie": token},
    )
    with urllib.request.urlopen(req) as resp:
        return resp.status


def _get(base: str, token: str, path: str) -> dict:
    req = urllib.request.Request(base + path, headers={"Cookie": token})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:12956")
    ap.add_argument("--user", default="dispatcher")
    ap.add_argument("--pass", dest="password", default="drydock")
    args = ap.parse_args()

    token = _login(args.base, args.user, args.password)
    statuses: list[int] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def fire() -> None:
        barrier.wait(timeout=5)
        code = _post(args.base, token, dict(PAYLOAD))
        with lock:
            statuses.append(code)

    threads = [threading.Thread(target=fire) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    apps = _get(args.base, token, "/api/dock-applications")["items"]
    mine = [a for a in apps if a["apply_no"] == PAYLOAD["apply_no"]]
    audits = _get(args.base, token, "/api/audit-log?entity=dock_applications")
    create_for = [
        a
        for a in audits["items"]
        if a["action"] == "create" and a["detail"] == PAYLOAD["apply_no"]
    ]

    print("POST 状态:", statuses)
    print("业务行数:", len(mine))
    print("create 审计行数:", len(create_for))
    print("审计灯:", [a.get("audit_lamp") for a in mine])
    ok = len(mine) == 1 and len(create_for) == 1 and all(statuses)
    print("结论:", "通过" if ok else "失败")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

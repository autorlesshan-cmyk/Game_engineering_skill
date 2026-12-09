#!/usr/bin/env python3
"""Tripo 公开 API 的最小客户端（只用标准库）。

密钥来源（按优先级）：
    1. 环境变量 TRIPO_API_KEY
    2. 文件 ~/.dsh/tripo.key（或 --key-file 指定）

命令：
    python scripts/tripo_client.py auth-check
    python scripts/tripo_client.py image-to-model <图片路径> [--model v3.1-20260211] [--out out/]
    python scripts/tripo_client.py task <task_id>

设计意图：把"上传 → 提交 → 轮询 → 下载"固定成一条可复跑的命令，
方便 skill 在验收时留下证据（task_id、模型 URL、文件哈希）。
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = "https://openapi.tripo3d.com/v3"
DEFAULT_MODEL = "v3.1-20260211"


def load_key(key_file=None):
    key = os.environ.get("TRIPO_API_KEY", "").strip()
    if key:
        return key
    path = Path(key_file) if key_file else Path.home() / ".dsh" / "tripo.key"
    if path.is_file():
        text = path.read_text(encoding="utf-8").strip()
        if text:
            return text
    raise SystemExit("缺少 API key：设置 TRIPO_API_KEY，或写入 ~/.dsh/tripo.key")


def request(method, path, key, body=None, headers=None, raw=False):
    url = BASE + path
    data = None
    hdrs = {"Authorization": f"Bearer {key}"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = resp.read()
            return resp.status, payload if raw else json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise SystemExit(f"HTTP {exc.code} {method} {path}: {detail}")
    except urllib.error.URLError as exc:
        raise SystemExit(f"网络错误 {method} {path}: {exc.reason}")


def upload(path, key):
    path = Path(path)
    if not path.is_file():
        raise SystemExit(f"找不到文件：{path}")
    boundary = "----dsh" + uuid.uuid4().hex
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    data = head + path.read_bytes() + tail

    url = BASE + "/files"
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"上传失败 HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}")


def auth_check(key):
    """用一个不存在的 task 探测鉴权：401/403 = key 无效；404/400 = key 有效。"""
    try:
        req = urllib.request.Request(BASE + "/tasks/00000000", headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"key 有效（HTTP {resp.status}）")
            return 0
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            print(f"key 无效（HTTP {exc.code}）")
            return 1
        print(f"key 有效（HTTP {exc.code}：接口存在但任务不存在）")
        return 0
    except urllib.error.URLError as exc:
        print(f"网络错误：{exc.reason}")
        return 2


def image_to_model(image, key, model, out_dir, poll_seconds, timeout):
    print(f"上传 {image} …")
    up = upload(image, key)
    token = (up.get("data") or {}).get("file_token") or up.get("file_token")
    if not token:
        raise SystemExit(f"上传没拿到 file_token：{json.dumps(up, ensure_ascii=False)[:300]}")
    print(f"file_token={token}")

    body = {"input": token, "model": model, "texture": True, "pbr": True}
    print(f"提交任务 model={model} …")
    created = request("POST", "/generation/image-to-model", key, body=body)
    task_id = ((created.get("data") or {}).get("task_id")) or created.get("task_id")
    if not task_id:
        raise SystemExit(f"提交没拿到 task_id：{json.dumps(created, ensure_ascii=False)[:300]}")
    print(f"task_id={task_id}")

    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        got = request("GET", f"/tasks/{task_id}", key)
        data = got.get("data") or got
        status = data.get("status")
        progress = data.get("progress")
        if (status, progress) != last:
            print(f"  状态={status} 进度={progress}")
            last = (status, progress)
        if status == "success":
            out = data.get("output") or {}
            url = out.get("model_url") or out.get("pbr_model") or out.get("model")
            print(f"完成：{json.dumps(out, ensure_ascii=False)[:400]}")
            out_dir = Path(out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{task_id}.task.json").write_text(
                json.dumps({"task_id": task_id, "input": token, "model": model, "result": data},
                           ensure_ascii=False, indent=2), encoding="utf-8")
            if url:
                target = out_dir / f"{task_id}.glb"
                print(f"下载模型 → {target}")
                urllib.request.urlretrieve(url, target)
                print(f"大小 {target.stat().st_size} 字节")
            print(f"证据已写入 {out_dir}")
            return 0
        if status in ("failed", "banned", "expired", "cancelled"):
            print(f"任务失败：{json.dumps(data, ensure_ascii=False)[:400]}")
            return 1
        time.sleep(poll_seconds)
    print("轮询超时；任务可能仍在跑，用 task 命令继续查：python scripts/tripo_client.py task " + task_id)
    return 2


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["auth-check", "image-to-model", "task"])
    parser.add_argument("arg", nargs="?", help="图片路径 或 task_id")
    parser.add_argument("--key-file")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default="out")
    parser.add_argument("--poll", type=float, default=5.0)
    parser.add_argument("--timeout", type=float, default=600.0)
    args = parser.parse_args(argv[1:])

    key = load_key(args.key_file)

    if args.command == "auth-check":
        return auth_check(key)
    if args.command == "task":
        got = request("GET", f"/tasks/{args.arg}", key)
        print(json.dumps(got, ensure_ascii=False, indent=2))
        return 0
    if not args.arg:
        raise SystemExit("需要图片路径")
    return image_to_model(args.arg, key, args.model, args.out, args.poll, args.timeout)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

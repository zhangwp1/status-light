import json
import sys
import urllib.error
import urllib.request

PORT = 19980
VALID_MODES = {
    "thinking",
    "ai",
    "busy",
    "success",
    "error",
    "alarm",
    "idle",
    "off",
}


def main():
    if len(sys.argv) < 2:
        print("用法: status-light-send <mode>")
        print(f"有效 mode: {', '.join(sorted(VALID_MODES))}")
        sys.exit(1)

    mode = sys.argv[1].strip().lower()
    if mode not in VALID_MODES:
        print(f"未知 mode: {mode}")
        print(f"有效 mode: {', '.join(sorted(VALID_MODES))}")
        sys.exit(1)

    data = json.dumps({"mode": mode}).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/status",
        data=data,
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status == 200:
                print(f"已发送: {mode}")
            else:
                print(f"失败: HTTP {resp.status}")
                sys.exit(2)
    except urllib.error.URLError as e:
        print(f"无法连接到状态灯服务 (127.0.0.1:{PORT})")
        print("请先运行 status-light 启动窗口")
        sys.exit(3)


if __name__ == "__main__":
    main()

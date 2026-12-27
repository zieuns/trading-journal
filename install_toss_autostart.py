#!/usr/bin/env python3
"""Install the local read-only Trading Journal server as a per-user macOS LaunchAgent."""
import argparse
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

LABEL = "io.github.zieuns.trading-journal.toss"
HOST, PORT = "127.0.0.1", 18787


def paths(home):
    support = home / "Library" / "Application Support" / "Trading Journal"
    logs = home / "Library" / "Logs" / "Trading Journal"
    return (
        support / "local_toss_server.py",
        home / "Library" / "LaunchAgents" / f"{LABEL}.plist",
        logs / "toss-server.log",
        logs / "toss-server-error.log",
    )


def build_plist(python, installed, stdout, stderr):
    return {
        "Label": LABEL,
        "ProgramArguments": [str(python), "-u", str(installed), "--background"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 30,
        "ProcessType": "Background",
        "StandardOutPath": str(stdout),
        "StandardErrorPath": str(stderr),
    }


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


def launchctl(*args):
    result = run("/bin/launchctl", *args)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "launchctl failed").strip())
    return result


def verify_config(home):
    config = home / ".config" / "trading-journal" / "toss.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return data.get("verified") is True and bool(data.get("client_id") and data.get("client_secret"))


def port_free():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # Allow reuse after the foreground server has just been stopped.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, PORT))
        except OSError:
            return False
        return True


def listening():
    try:
        with socket.create_connection((HOST, PORT), timeout=0.4):
            return True
    except OSError:
        return False


def prepare_files(source, installed, agent, stdout, stderr, python):
    for directory in (installed.parent, agent.parent, stdout.parent):
        directory.mkdir(parents=True, exist_ok=True)
    if installed.is_symlink() or agent.is_symlink() or stdout.is_symlink() or stderr.is_symlink():
        raise RuntimeError("설치 경로에 심볼릭 링크가 있습니다. 보안을 위해 중단합니다.")
    shutil.copyfile(source, installed)
    installed.chmod(0o700)
    for log in (stdout, stderr):
        log.touch(mode=0o600, exist_ok=True)
        log.chmod(0o600)
    agent.write_bytes(plistlib.dumps(build_plist(python, installed, stdout, stderr)))
    agent.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uninstall", action="store_true", help="stop automatic startup, keep API configuration")
    parser.add_argument("--status", action="store_true", help="show whether the agent is loaded")
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("macOS에서만 실행할 수 있습니다.")

    home = Path.home()
    installed, agent, stdout, stderr = paths(home)
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"
    python = Path(sys.executable).absolute()
    source = Path(__file__).resolve().with_name("local_toss_server.py")
    os.umask(0o077)
    loaded = run("/bin/launchctl", "print", service).returncode == 0

    if args.status:
        print("LaunchAgent:", "등록됨" if loaded else "미등록")
        print("로컬 서버:", "실행 중" if loaded and listening() else "미실행")
        print("로그:", stderr)
        return
    if args.uninstall:
        if loaded:
            launchctl("bootout", service)
        agent.unlink(missing_ok=True)
        print("자동 시작을 해제했습니다. 토스 API 키와 투자 기록은 남아 있습니다.")
        return
    if not verify_config(home):
        raise RuntimeError("성공적으로 저장된 토스 인증 정보가 없습니다. 기존 서버로 인증을 먼저 완료해 주세요.")
    if not source.is_file():
        raise RuntimeError("로컬 서버 파일을 찾을 수 없습니다.")
    if loaded:
        launchctl("bootout", service)
        time.sleep(1)
    if not port_free():
        raise RuntimeError("기존 서버가 아직 실행 중입니다. 기존 터미널에서 Control+C를 누른 뒤 다시 실행하세요.")

    prepare_files(source, installed, agent, stdout, stderr, python)
    checked = run("/usr/bin/plutil", "-lint", str(agent))
    if checked.returncode:
        raise RuntimeError(checked.stderr or checked.stdout)
    # A service previously disabled by the user may need enabling again.
    run("/bin/launchctl", "enable", service)
    launchctl("bootstrap", domain, str(agent))
    for _ in range(25):
        if listening():
            print("✓ 자동 실행 설치 완료! 토스 서버가 백그라운드에서 실행 중입니다.")
            print("터미널을 닫아도 됩니다. 맥북에 로그인할 때 자동으로 시작됩니다.")
            print("Trading Journal: https://zieuns.github.io/trading-journal/")
            return
        time.sleep(0.4)
    raise RuntimeError(f"LaunchAgent 등록은 완료됐지만 서버 실행을 확인하지 못했습니다. 로그: {stderr}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as exc:
        print("실행 실패:", exc, file=sys.stderr)
        sys.exit(1)

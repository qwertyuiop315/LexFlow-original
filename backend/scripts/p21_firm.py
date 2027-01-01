"""Offline firm maintenance. Stop all service processes and back up before rotation."""

import argparse
import getpass
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.api import firm
from app.database import SessionLocal
from app.models import FirmMember, FirmRoom, FirmSession, StudioVault


def rotate(db, new_key):
    previous = firm.cipher()
    replacement = Fernet(new_key.encode("ascii"))
    if new_key.strip() == os.getenv("LEXFLOW_FIRM_KEY", "").strip():
        raise ValueError("请提供不同的新密钥。")
    if not db.get(FirmMember, "admin"):
        raise ValueError("尚未初始化。")
    ids = set()
    for m in db.query(FirmMember).with_for_update():
        ids.add(firm.fingerprint("member:" + m.name))
        if m.password:
            firm.unseal(m.name, m.password)
            m.password = replacement.encrypt(previous.decrypt(m.password.encode())).decode()
        m.generation += 1
    for room in db.query(FirmRoom):
        ids.add(firm.fingerprint("room:" + room.id))
    count = 0
    for key in sorted(ids):
        v = db.get(StudioVault, key, with_for_update=True)
        if not v:
            continue
        firm.unseal(f"{key}:{v.revision}", v.payload)
        v.payload = replacement.encrypt(previous.decrypt(v.payload.encode())).decode()
        count += 1
        db.flush()
    db.query(FirmSession).delete()
    firm.audit(db, "admin", "offline_rotate", str(count))
    db.commit()
    return count


def recover(db, password):
    m = db.get(FirmMember, "admin", with_for_update=True)
    if not m:
        raise ValueError("尚未初始化。")
    firm.unseal("admin", m.password)
    m.password = firm.password_hash("admin", password)
    m.generation += 1
    m.failures = 0
    m.blocked = None
    firm.audit(db, "admin", "offline_recover")
    db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["rotate", "recover"])
    parser.add_argument("--offline-backup-confirmed", action="store_true", required=True)
    args = parser.parse_args()
    if not os.getenv("DATABASE_URL", "").strip():
        parser.error("请明确配置 DATABASE_URL。")
    if not sys.stdin.isatty():
        parser.error("请在本机交互式终端执行。")
    with SessionLocal() as db:
        firm.verify_configuration(db)
        if args.operation == "rotate":
            rotate(db, os.environ["LEXFLOW_FIRM_NEXT_KEY"].strip())
            print("密钥已轮换。请在重新启动前同步修改部署密钥，妥善保存备份所需的旧密钥。")
        else:
            password = getpass.getpass("新的管理员密码 ")
            if password != getpass.getpass("再次输入 "):
                parser.error("两次输入不一致。")
            recover(db, password)
            print("管理员密码已更新，原管理员会话全部失效。")


if __name__ == "__main__":
    main()

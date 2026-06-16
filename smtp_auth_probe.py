import os
import smtplib
import ssl
from pathlib import Path

import yaml

cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
email_cfg = cfg["channels"]["email"]

env_name = email_cfg["smtp_password_env"]
password = os.environ.get(env_name)
if not password:
    raise SystemExit(f"missing env var: {env_name}")

server = smtplib.SMTP(email_cfg["smtp_host"], email_cfg["smtp_port"], timeout=20)
server.ehlo()
server.starttls(context=ssl.create_default_context())
server.ehlo()
server.login(email_cfg["smtp_user"], password)
server.quit()

print("SMTP_AUTH_OK")

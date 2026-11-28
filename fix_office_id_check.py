from pathlib import Path

path = Path("app.py")
content = path.read_text(encoding="utf-8")

old = 'if session.get("office_id") != 4:'
new = 'if str(session.get("office_id")) != "4":'

if old not in content:
    raise SystemExit("Expected office check not found. No changes made.")

content = content.replace(old, new, 1)

path.write_text(content, encoding="utf-8")

print("Office ID validation updated successfully.")

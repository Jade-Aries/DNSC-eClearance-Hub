from pathlib import Path

path = Path("api.py")
content = path.read_text(encoding="utf-8")

old = """        record_id = cur.fetchone()[0]

        conn.commit()

        cur.close()
        conn.close()
"""

new = """        record_id = cur.fetchone()[0]

        # Audit log for clearance record creation
        cur.execute(
            \"\"\"
            INSERT INTO audit_logs (
                actor,
                action,
                student_id,
                office_id,
                reason
            )
            VALUES (%s, %s, %s, %s, %s)
            \"\"\",
            (
                user_id,
                "CLEARANCE_RECORD_CREATED",
                student_id,
                office_id,
                f"New clearance record created. Status: {status}. Details: {reason or 'No reason provided.'}"
            )
        )

        conn.commit()

        cur.close()
        conn.close()
"""

if old not in content:
    raise SystemExit("Insertion point not found. No changes made.")

content = content.replace(old, new, 1)
path.write_text(content, encoding="utf-8")

print("Audit logging added to clearance creation API.")

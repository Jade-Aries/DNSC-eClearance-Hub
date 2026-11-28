from database import get_connection

conn = get_connection()
cur = conn.cursor()

cur.execute("""
    SELECT username, role, office_id
    FROM app_users
    ORDER BY role, username
""")

print("AVAILABLE TEST ACCOUNTS")
print("-" * 45)

for row in cur.fetchall():
    print(f"Username: {row[0]} | Role: {row[1]} | Office ID: {row[2]}")

cur.close()
conn.close()

from pathlib import Path

path = Path("templates/staff_dashboard.html")
content = path.read_text(encoding="utf-8")

css_marker = "        .staff-header {"

css_insert = """        .flash-message {
            padding: 14px 18px;
            margin: 15px 0;
            border-radius: 8px;
            font-weight: 500;
        }

        .flash-success {
            background: #dcfce7;
            color: #166534;
            border: 1px solid #86efac;
        }

        .flash-error {
            background: #fee2e2;
            color: #991b1b;
            border: 1px solid #fca5a5;
        }

"""

html_marker = '    <main class="container">'

html_insert = """    <main class="container">

        {% with messages = get_flashed_messages(with_categories=true) %}
            {% if messages %}
                {% for category, message in messages %}
                    <div class="flash-message flash-{{ category }}">
                        {{ message }}
                    </div>
                {% endfor %}
            {% endif %}
        {% endwith %}
"""

if css_marker not in content:
    raise SystemExit("CSS marker not found.")

if html_marker not in content:
    raise SystemExit("HTML marker not found.")

if "flash-message" in content:
    raise SystemExit("Flash messages already exist. Stopping to avoid duplication.")

content = content.replace(css_marker, css_insert + css_marker, 1)
content = content.replace(html_marker, html_insert, 1)

path.write_text(content, encoding="utf-8")

print("Flash messages added successfully.")

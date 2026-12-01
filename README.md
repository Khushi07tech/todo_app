# Little List

Little List is a Flask-based todo application for managing personal tasks with Supabase authentication and database storage. Each signed-in user has a private list and can organize tasks by title and notes.

## Features

- Supabase Auth signup, login, and logout
- Password-based authentication
- User-scoped todo creation
- Todo title and notes editing
- Todo completion toggling
- Todo deletion
- All, active, and completed task filters
- User task statistics and progress display
- CSRF protection for authenticated form submissions
- Row Level Security to keep todos private to their owners

## Tech Stack

- Python
- Flask
- Supabase Auth and Supabase Database
- HTML
- CSS

## Project Structure

```text
todo_app/
|-- app.py                  # Flask routes, authentication, and Supabase operations
|-- requirements.txt        # Python dependencies
|-- supabase_schema.sql     # Supabase table, grants, and RLS setup
|-- static/
|   `-- styles.css          # Application styles
`-- templates/
    |-- auth.html           # Signup and login page
    `-- index.html          # Todo dashboard
```

## Environment Variables

Set the following environment variables before running the app:

| Variable | Required | Description |
| --- | --- | --- |
| `SUPABASE_URL` | Yes | Supabase project URL |
| `SUPABASE_KEY` | Yes | Supabase API key used by the application |
| `FLASK_SECRET_KEY` | No | Secret key for Flask sessions. A temporary key is generated when omitted |

Do not commit `.env` files or API keys to source control.

In PowerShell, a local session can be configured with:

```powershell
$env:SUPABASE_URL="your-supabase-project-url"
$env:SUPABASE_KEY="your-supabase-api-key"
$env:FLASK_SECRET_KEY="a-long-random-secret"
```

On macOS or Linux:

```bash
export SUPABASE_URL="your-supabase-project-url"
export SUPABASE_KEY="your-supabase-api-key"
export FLASK_SECRET_KEY="a-long-random-secret"
```

## Supabase SQL Setup

1. Create or open a project in Supabase.
2. Open the SQL Editor.
3. Copy the contents of `supabase_schema.sql` from this repository.
4. Run the SQL in the SQL Editor.

The schema creates the `public.todos` table and configures:

- A link between each todo and `auth.users`
- An index for efficient todo queries
- Row Level Security
- Policies that allow authenticated users to read, create, update, and delete only their own todos

Ensure Email/password authentication is enabled in **Supabase Dashboard > Authentication > Providers**.

## Local Setup

From the project root:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Configure `SUPABASE_URL` and `SUPABASE_KEY`, then start the application:

```powershell
python app.py
```

The development server will be available at `http://127.0.0.1:5000`.

Optional Flask debugging can be enabled with:

```powershell
$env:FLASK_DEBUG="true"
python app.py
```

# Authentication and database security

This document describes the local authentication setup and the security checks implemented in this project.

## Request flow

1. **Sign up and login:** the browser uses the Supabase publishable key with `signUp()` or `signInWithPassword()`. Supabase Auth checks the credentials.
2. **Cookie session:** `@supabase/ssr` stores the session in cookies. `frontend/proxy.ts` asks Supabase to refresh the session when needed. Server-rendered pages use `auth.getUser()` before showing the dashboard. Those page redirects are only a user interface check.
3. **Bearer request:** `frontend/lib/api.ts` reads the current access token and sends it as `Authorization: Bearer <token>`. It does not display or log the token.
4. **Backend verification:** FastAPI's `get_current_user()` sends the token to Supabase Auth's `/auth/v1/user` endpoint. Supabase verifies the token and returns the user UUID and email. The backend rejects missing or invalid tokens with HTTP 401.
5. **Application ownership:** protected routes use the verified UUID for every database query. Create requests cannot choose their own `user_id`; Pydantic rejects that extra field.
6. **Database ownership:** `get_db()` puts the verified UUID into transaction-local PostgreSQL claims. PostgreSQL RLS policies compare that claim to each row's UUID `user_id`. The claim is scoped to one transaction and is set again after a commit.

The app database role is `can_i_afford_api`. It does not own the tables and does not have `BYPASSRLS`. RLS is enabled and forced on profiles, expenses, goals, budgets, alerts, conversations, messages, and approval requests.

## Local environment

Keep all environment files private and uncommitted. The repository ignore rules cover `.env`, `.env.*`, and `frontend/.env.local`.

`frontend/.env.local` needs:

```env
NEXT_PUBLIC_SUPABASE_URL=<your Supabase project URL>
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<your Supabase publishable key>
NEXT_PUBLIC_API_URL=http://localhost:8000
```

`backend/.env` needs:

```env
DATABASE_URL=<restricted can_i_afford_api database connection URL>
SUPABASE_URL=<your Supabase project URL>
SUPABASE_PUBLISHABLE_KEY=<your Supabase publishable key>
FRONTEND_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

The project URL and publishable key are safe for the browser when named `NEXT_PUBLIC_*`; never put a Supabase secret or service-role key in frontend code. The backend runtime URL uses the restricted database role.

Alembic uses the separate `backend/.env.migrations` file for the existing admin connection. The API does not load that file. Keep it private; it is needed for database migrations.

In Supabase Auth URL settings, add `http://localhost:3000/auth/confirm` to the allowed redirect URLs for local email confirmation.

## Run locally

Start FastAPI in one PowerShell window:

```powershell
Set-Location "C:\Users\Radhika Sarraf\OneDrive\Desktop\Can I afford\backend"
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Start Next.js in a second PowerShell window:

```powershell
Set-Location "C:\Users\Radhika Sarraf\OneDrive\Desktop\Can I afford\frontend"
npm run dev
```

Open `http://localhost:3000/login` or `http://localhost:3000/signup`. After login, the dashboard should show **Backend verified your session.** That message means the browser sent its access token and FastAPI verified it with Supabase Auth. If it says the backend cannot be reached, confirm FastAPI is running and the local API URL and CORS origins match.

FastAPI's interactive API documentation is at `http://127.0.0.1:8000/docs`.

## Test

Run the automated backend checks:

```powershell
Set-Location "C:\Users\Radhika Sarraf\OneDrive\Desktop\Can I afford\backend"
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

They check missing, invalid, expired, and accepted token responses; Supabase Auth failures; and application-level ownership across two users. The actual Supabase database RLS policies were also checked with two users; temporary rows were removed after the test.

## Production settings

- Serve the frontend and API over HTTPS.
- Set `NEXT_PUBLIC_API_URL` to the HTTPS API origin.
- Set `FRONTEND_ORIGINS` to the exact HTTPS frontend origin or origins. Do not use `*` for authenticated API access.
- Keep the restricted runtime database URL in the backend environment. Keep the admin migration URL separate and private.
- Never log passwords, bearer tokens, or financial request bodies.

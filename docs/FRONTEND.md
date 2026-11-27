# Frontend Integration Guide

How to build the MBMCnotes web (or mobile) client against this backend.
The endpoint reference lives in [`API.md`](./API.md); this guide covers the
practical wiring: auth, tokens, uploads, downloads, routing, and known gaps.

---

## 1. Before you start

### 1.1 API base URL

| Environment | Base URL |
|---|---|
| Local dev | `http://localhost:8000/api` |
| Production | `https://<your-domain>/api` |

Keep it in one place (e.g. `VITE_API_BASE_URL`) and never hard-code it in components.

### 1.2 Origins, CORS, and the dev proxy

An **origin** is scheme + host + port. `http://localhost:5173` and
`http://localhost:8000` are different origins even though both are on your
machine. Browsers block cross-origin requests unless the API explicitly allows
the origin (CORS).

**CORS is enabled in the backend.** In development (`DJANGO_DEBUG=1`) with
`DJANGO_CORS_ALLOWED_ORIGINS` empty, any `http://localhost:<port>` or
`http://127.0.0.1:<port>` origin is allowed — start Vite/React/Next on any local
port and call the API directly. For any other origin, set it explicitly:

```bash
# .env — comma-separated, include the scheme, no trailing slash
DJANGO_CORS_ALLOWED_ORIGINS=http://localhost:5173,https://app.example.com
```

`Authorization` and `Content-Type` are allowed request headers, preflight
(`OPTIONS`) requests are handled automatically, and `Content-Disposition` is
exposed so the frontend can read download filenames. The API uses bearer tokens,
not cookies, so `credentials` stays `false`.

**What is "same origin"?** If the SPA is served at `https://notes.example.com`
and calls `https://notes.example.com/api/...`, the browser sees one origin and no
CORS is involved. This is the recommended production setup: serve the built SPA
from Caddy and proxy only `/api/*` and `/admin/*` to Django:

```caddyfile
notes.example.com {
    encode zstd gzip

    handle /api/* {
        reverse_proxy web:8000
    }
    handle /admin/* {
        reverse_proxy web:8000
    }
    handle {
        root * /srv/frontend
        try_files {path} /index.html
        file_server
    }
}
```

**What is a Vite proxy?** An optional alternative to CORS. The browser calls the
dev server (`localhost:5173/api/...`), and Vite forwards the request to Django
server-side, so the browser never makes a cross-origin request:

```ts
// vite.config.ts
export default defineConfig({
  server: {
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
```

With CORS now configured, you do **not** need the proxy — but it is still a
perfectly good setup and lets you keep relative URLs in development.

### 1.3 Local data and tokens

```bash
# Sample catalog: BSc CS, Sem 1-3, Physics + Math per semester
python manage.py seed_catalog --demo

# Verified test user
python manage.py shell -c "from apps.accounts.models import User; \
User.objects.create_user(email='dev@example.com', password='password123', is_verified=True)"

# Verifier account
python manage.py shell -c "from apps.accounts.models import User; u=User.objects.get(email='dev@example.com'); \
u.is_verifier=True; u.save(update_fields=['is_verifier'])"

# Admin
python manage.py createsuperuser
```

Email is printed to the `runserver` console by default (console backend). To
grab a verification/reset token directly:

```bash
python manage.py shell -c "from apps.accounts.models import EmailVerificationToken as T; print(T.objects.latest('id').token)"
```

Grant a verifier some folders either through the Django admin or:

```bash
curl -X POST http://localhost:8000/api/admin/scopes/grant-subject \
  -H "Authorization: Bearer $ADMIN_ACCESS" \
  -H 'Content-Type: application/json' \
  -d '{"user_id": 2, "subject_id": 1}'
```

---

## 2. Authentication and token handling

### 2.1 What the backend gives you

`POST /api/auth/login` returns:

```json
{"refresh": "eyJ...", "access": "eyJ..."}
```

- Access token: 30 minutes. Send as `Authorization: Bearer <access>`.
- Refresh token: 7 days. Exchange with `POST /api/auth/refresh {refresh}` for a new access token.
- No logout endpoint; clear client state to log out.
- Password reset invalidates **both** tokens (all old tokens return 401). The user must log in again.
- Verifier mode switching returns a **new pair** — replace both stored tokens.

### 2.2 Where to store tokens

The API returns tokens in JSON, so an httpOnly-cookie setup would require backend
changes. Practical options:

| Storage | Survives reload | Risk |
|---|---|---|
| In-memory only | No | Safest; user logs in each tab/session |
| `sessionStorage` | Same tab | Moderate; cleared on tab close |
| `localStorage` | Yes | XSS can exfiltrate the refresh token |

For an MVP SPA, `localStorage` for the refresh token + in-memory access token is
common. If you do that, enforce a strict CSP, avoid third-party scripts, and
never render untrusted HTML. Treat this as a deliberate tradeoff, not a default.

### 2.3 Refresh-on-401 client

Use a single-flight refresh so parallel 401s do not trigger multiple refreshes:

```ts
// api.ts
const BASE = import.meta.env.VITE_API_BASE_URL ?? "/api";

let accessToken: string | null = localStorage.getItem("access");
let refreshToken: string | null = localStorage.getItem("refresh");
let refreshing: Promise<boolean> | null = null;

function setTokens(access: string, refresh?: string) {
  accessToken = access;
  localStorage.setItem("access", access);
  if (refresh) {
    refreshToken = refresh;
    localStorage.setItem("refresh", refresh);
  }
}

export function clearTokens() {
  accessToken = null;
  refreshToken = null;
  localStorage.removeItem("access");
  localStorage.removeItem("refresh");
}

async function refreshAccess(): Promise<boolean> {
  if (!refreshToken) return false;
  if (!refreshing) {
    refreshing = fetch(`${BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: refreshToken }),
    })
      .then(async (res) => {
        if (!res.ok) return false;
        const data = await res.json();
        setTokens(data.access);
        return true;
      })
      .catch(() => false)
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

export async function api<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE}${path}`, { ...init, headers });

  if (res.status === 401 && retry && (await refreshAccess())) {
    return api<T>(path, init, false);
  }
  if (!res.ok) throw await ApiError.fromResponse(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  body: unknown;

  static async fromResponse(res: Response) {
    let body: any = null;
    try { body = await res.json(); } catch { /* non-JSON */ }
    const err = new ApiError(body?.detail ?? res.statusText);
    err.status = res.status;
    err.code = body?.code;
    err.body = body;
    return err;
  }
}
```

For multipart uploads, pass `FormData` as `body`; the wrapper deliberately does
not set `Content-Type` so the browser adds the boundary.

### 2.4 Mode switching (verifiers)

```ts
// Enter moderator mode
const tokens = await api<{ access: string; refresh: string }>(
  "/auth/me/mode",
  { method: "POST", body: JSON.stringify({ mode: "moderator" }) }
);
setTokens(tokens.access, tokens.refresh);

// Leave moderator mode
const normal = await api<{ access: string; refresh: string }>(
  "/auth/me/mode",
  { method: "POST", body: JSON.stringify({ mode: "normal" }) }
);
setTokens(normal.access, normal.refresh);
```

Show the moderation UI only when `me.is_verifier` is true. If a moderation call
returns `403 Moderator mode required.`, offer to switch modes.

---

## 3. TypeScript types

```ts
export type SubmissionStatus = "pending" | "approved" | "rejected";
export type FolderType = "notes" | "assignments";
export type Mode = "normal" | "moderator";

export interface Faculty {
  id: number;
  name: string;
  code: string;
  created_at: string;
}

export interface Semester {
  id: number;
  faculty: number;
  number: number;
  label: string;
}

export interface Subject {
  id: number;
  semester: number;
  name: string;
  code: string;
}

export interface Folder {
  id: number;
  subject: number;
  type: FolderType;
}

export interface Me {
  id: number;
  email: string;
  is_verified: boolean;
  is_verifier: boolean;
  faculty: number | null;
}

export interface SubmissionFile {
  id: number;
  original_name: string;
  mime: string;
  size: number;
  url: string; // relative, e.g. "/api/files/7"
  created_at: string;
}

export interface Submission {
  id: number;
  folder: number;
  uploader: string; // email
  title: string;
  description: string;
  status: SubmissionStatus;
  reject_reason: string | null;
  files: SubmissionFile[];
  file_count: number;
  total_bytes: number;
  created_at: string;
}

export interface ModerationItem {
  id: number;
  folder_id: number;
  directory_path: string; // "BSC-CS/Sem 1/PHY101/notes"
  uploader: string;
  uploader_id: number;
  title: string;
  description: string;
  status: "pending";
  files: SubmissionFile[];
  created_at: string;
}

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface QueueStats {
  pending_bytes: number;
  pending_count: number;
  limit: number;
}

export interface Scope {
  folder_id: number;
  path: string; // "PHY101/notes"
}
```

---

## 4. Screen map and flows

Suggested SPA routes:

| Route | Purpose | Endpoints |
|---|---|---|
| `/login` | Email/password login | `POST /auth/login` |
| `/register` | Sign up | `POST /auth/register`, `GET /faculties` |
| `/verify-email?token=` | Email verification link target | `POST /auth/verify-email` |
| `/forgot-password` | Request reset | `POST /auth/forgot-password` |
| `/reset-password?token=` | Set new password | `POST /auth/reset-password` |
| `/` | Faculty list | `GET /faculties` |
| `/faculties/:fid` | Semesters | `GET /faculties/:fid/semesters` |
| `/semesters/:sid` | Subjects | `GET /semesters/:sid/subjects` |
| `/subjects/:sid` | Folders (notes/assignments) | `GET /subjects/:sid/folders` |
| `/folders/:fid` | Approved items + submit button | `GET /folders/:fid/items`, `POST /folders/:fid/submissions` |
| `/me/submissions` | Uploader's history + statuses | `GET /me/submissions` |
| `/me/submissions/:id` | Detail, reject reason, files | `GET /me/submissions/:id` |
| `/moderation` | Verifier queue | `GET /moderation/queue` |
| `/moderation/:id` | Review, preview, approve/reject | `GET /moderation/submissions/:id`, approve/reject |
| `/admin/catalog` | Faculty/semester/subject CRUD | `/admin/faculties/`, `/admin/semesters/`, `/admin/subjects/` |
| `/admin/verifiers` | Grant/revoke/reset verifiers | `/admin/verifiers/*`, `/admin/scopes*` |
| `/admin/queue` | Queue capacity dashboard | `GET /admin/queue-stats` |

### 4.1 Browse

1. `GET /faculties` → cards.
2. `GET /faculties/:id/semesters` → `label` ("Sem 1").
3. `GET /semesters/:id/subjects` → show `code — name`.
4. `GET /subjects/:id/folders` → always two folders; render as tabs.
5. `GET /folders/:id/items?page=1` → approved submissions, newest first.

Remember to send the access token and to show an empty state when
`results.length === 0`.

### 4.2 Submit

```ts
async function submit(folderId: number, title: string, description: string, files: File[]) {
  const form = new FormData();
  form.append("title", title);
  form.append("description", description);
  files.forEach((f) => form.append("files", f));

  return api<Submission>(`/folders/${folderId}/submissions`, {
    method: "POST",
    body: form,
  });
}
```

Client-side pre-checks worth doing (server still validates):

- 1–5 files.
- Extensions: pdf, jpg, jpeg, png, webp, docx.
- Per-file: PDF ≤ 100MB, images/DOCX ≤ 20MB.
- Total ≤ 100MB.
- Title non-empty, ≤ 255 chars.

Handle `503 QUEUE_FULL` by showing the `detail` text verbatim ("Server queue
full, please try again after some time"). Nothing was saved, so keep the form
state and let the user retry.

Handle `422` by listing `body.errors` (one string per bad file) or `body.detail`.

### 4.3 My submissions

`GET /me/submissions` is paginated and includes every status:

- `pending` — "Under review".
- `approved` — "Published"; files downloadable.
- `rejected` — show `reject_reason` prominently. The submission disappears
  3 days after rejection, so do not build permanent links to it.

There is no cancel/edit/delete action. To fix a rejected upload, submit a new one.

### 4.4 File download and preview

The download endpoint requires the `Authorization` header, so a plain link will
return 401. Fetch a blob instead:

```ts
async function downloadFile(file: SubmissionFile) {
  const res = await fetch(`${BASE}${file.url.replace(/^\/api/, "")}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!res.ok) throw await ApiError.fromResponse(res);

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = file.original_name;
  a.click();
  URL.revokeObjectURL(url);
}
```

The same blob technique works for previewing images/PDFs in a modal. Do not
cache blob URLs indefinitely; revoke them when the component unmounts.

### 4.5 Moderation

1. Ensure the stored token has `mode=moderator` (switch via `/auth/me/mode`).
2. `GET /moderation/queue?page=1` — filter with `folder_id`, `subject_id`,
   `search`, and toggle `ordering`.
3. Detail screen: `GET /moderation/submissions/:id`; preview files with the blob
   method above.
4. Approve: `POST /moderation/submissions/:id/approve` (no body).
5. Reject: `POST /moderation/submissions/:id/reject` with a non-blank `reason`.
6. After either action, remove the item from the local queue and refresh counts.

`404` on detail/approve/reject means the item is not pending, not in your scope,
or already decided — treat it as "no longer available" and refresh the queue.

### 4.6 Admin

- Catalog CRUD uses the router routes **with trailing slashes**:
  `/api/admin/faculties/`, `/api/admin/faculties/1/`, etc.
- Creating a subject automatically creates `notes` + `assignments` folders.
- Deleting a faculty/semester/subject with pending/approved content returns
  `409 HAS_CONTENT`. Show a confirmation dialog, then retry with `?force=true`.
- There is no user-search endpoint. Verifier grant/scope screens need a numeric
  `user_id`; until a lookup endpoint exists, admins must get it from the Django
  admin (`/admin/`).
- Queue stats: show `pending_bytes / limit` as a capacity bar and warn above
  ~80%.

---

## 5. Cross-cutting UI behavior

### 5.1 Pagination

```ts
const page = await api<Paginated<Submission>>(`/me/submissions?page=${n}&page_size=20`);
```

- Default 20, max 100.
- `next`/`previous` are absolute URLs; either follow them or track `page`.
- Catalog lists are plain arrays — do not expect `results` there.

### 5.2 Status/error matrix

| Status | Meaning | UI action |
|---|---|---|
| 400 | Field validation / bad login | Show field or `non_field_errors` messages |
| 401 | Missing/expired/invalidated token | Try refresh once; on failure go to login |
| 403 `Email not verified.` | Account unverified | Send to verification screen / resend |
| 403 `Moderator mode required.` | Verifier in normal mode | Offer mode switch |
| 403 `Admin only.` | Not staff | Hide admin UI; 404-style message |
| 403 `CONTACT_ADMIN` | Verifier password reset | Show "contact admin" copy |
| 404 | Missing or hidden resource | Neutral "not found"; do not imply existence |
| 409 `HAS_CONTENT` | Admin delete would destroy content | Confirmation, then `?force=true` |
| 422 `VALIDATION_ERROR` | Upload rejected | List per-file errors |
| 429 | Throttled | Disable submit briefly, show retry message |
| 503 `QUEUE_FULL` | 4GB pending queue full | Show `detail` verbatim; keep form data |

### 5.3 Refreshing data

There are no websockets or push notifications. Refresh:

- The moderation queue after each decision and on window focus.
- `/me/submissions` on focus so status changes appear.
- Admin queue stats on an interval (e.g. 30–60s) while the dashboard is open.

Avoid aggressive polling; the API has per-user rate limits on submit/download
only, but be considerate.

### 5.4 Security checklist

- Never log tokens or put them in URLs.
- Revoke blob URLs on unmount.
- Treat `reject_reason`, titles, and descriptions as untrusted text (escape by default in React/Vue).
- Do not expose the Django admin inside the student UI.
- On password reset success, clear tokens and force a fresh login.

---

## 6. Known backend gaps (plan around them)

| Gap | Impact |
|---|---|
| CORS is origin-allowlisted | Dev localhost works by default; any other frontend origin must be added to `DJANGO_CORS_ALLOWED_ORIGINS` |
| No user list/search | Admin verifier screens need a `user_id` from Django admin |
| No logout/revocation | Client-side token discard only (password reset revokes) |
| No uploader cancel/edit | Pending items must be reviewed; rejected items are re-submitted |
| No moderation history API | Audit log only in Django admin/DB |
| No notifications API | Approve/reject notifications are email-only |
| No published search/sort | Folder items are newest-first only |
| No thumbnails/previews | Use authenticated blob downloads |
| No OpenAPI schema | `docs/API.md` is the contract; keep it in sync with backend changes |

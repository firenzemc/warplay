/**
 * Edge router for the pre-rendered warplay site.
 *
 * The Python API is pre-rendered to static files (tools/deploy/export_static.py),
 * so this Worker only bridges the two shapes the file system cannot express:
 * query-string endpoints and free-text search. Every URL the FastAPI app serves
 * keeps its exact path and response shape, so the frontend is untouched.
 */

const JSON_HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "public, max-age=300",
};

/** Endpoints that exist as one file per key: /api/x?k=v -> /api/x/v.json */
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

async function asset(env, path, request) {
  const url = new URL(request.url);
  url.pathname = path;
  url.search = "";
  return env.ASSETS.fetch(new Request(url, { headers: request.headers }));
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: JSON_HEADERS });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    // free-text search: substring scan over the prebuilt index (mirrors app/main.py)
    if (path === "/api/search") {
      const q = url.searchParams.get("q") || "";
      if (!q) return json({ detail: "q is required" }, 422);
      const res = await asset(env, "/api/search-index.json", request);
      if (!res.ok) return json({ detail: "index unavailable" }, 500);
      const needle = q.toLowerCase();
      const results = (await res.json())
        .filter((r) => r.hay.includes(needle))
        .map(({ hay, ...rest }) => rest);
      return json({ query: q, results });
    }

    // order of battle: one pre-rendered tree per day
    if (path === "/api/chronicle/oob") {
      const date = url.searchParams.get("date") || "";
      if (!DATE_RE.test(date)) return json({ detail: "date must be YYYY-MM-DD" }, 422);
      const res = await asset(env, `/api/chronicle/oob/${date}.json`, request);
      return res.ok ? res : json({ detail: "date outside the recorded war" }, 404);
    }

    // extensionless API paths map onto their exported .json files
    if (path === "/health" || path.startsWith("/api/")) {
      const res = await asset(env, `${path}.json`, request);
      if (res.ok) return res;
      return json({ detail: "not found" }, 404);
    }

    return env.ASSETS.fetch(request);
  },
};

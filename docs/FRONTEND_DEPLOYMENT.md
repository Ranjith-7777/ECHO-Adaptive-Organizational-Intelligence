# ECHO frontend deployment

## Architecture

Host the React/Vite static build on Vercel. Run the existing FastAPI service
on a separate container host with persistent PostgreSQL/pgvector. If needed,
configure a supported model provider reachable from that backend. The isolated
synthetic Replay service alone does not expose the Workspace API.

For authenticated production use, choose HTTPS sibling subdomains on the
same site, such as `echo.example.com` for Vercel and `api.example.com` for
FastAPI. The existing browser client sends credentials and the API owns the
session cookies. A default `vercel.app` preview talking to an unrelated API
domain is cross-site and can fail under third-party cookie protection. Use a
same-site staging domain and matching auth configuration when testing sign-in.

## Vercel project

1. Set **Root Directory** to `frontend`. The checked-in `vercel.json` uses
   Vite, `npm ci`, `npm run build:vercel`, and the `dist` output directory.
   Its SPA fallback supports application entry URLs, and the app uses hash
   navigation for deep links. The opener policy permits sign-in popups.
2. Set `VITE_API_URL` to the public HTTPS origin of the **Workspace** FastAPI
   service, without a path or credentials. The Vercel build validates it.
   Vite embeds this public value in the client. Database credentials, model API
   keys and membership data belong on the backend.
3. Configure the API’s `ECHO_CORS_ORIGINS` to include the exact frontend
   origin, including scheme and any nonstandard port. Keep credentials enabled
   and use explicit origins. Set the API environment to production, with
   Secure session cookies. The same-site architecture uses the existing
   default `ECHO_SESSION_COOKIE_CROSS_SITE=false`.
4. Add the exact frontend origin to the Google web client’s authorized
   JavaScript origins. Set `ECHO_GOOGLE_CLIENT_ID` and membership mappings on
   the API. ECHO’s Google Identity Services flow uses a nonce, a credential
   callback and the existing API session endpoints. The frontend does not
   introduce a new OAuth redirect or auth proxy.
5. Before sharing a deployment, verify `/health` and `/api/auth/config` on the
   API, real Google sign-in, credentialed requests, refresh and sign-out.
   Verify an unassigned account remains unauthenticated and that an account
   cannot see another department’s restricted records.

Local development keeps the existing `npm run build` and Docker demo
configuration. Synthetic demo identities require loopback origins and are
not a sign-in option for a public Vercel deployment.

References: [Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite),
[credentialed CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS),
and the [ECHO organization setup](ORGANIZATION.md).

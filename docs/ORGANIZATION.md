# Nexus Technologies setup

## Google Auth Platform

1. Open [Google Cloud Console](https://console.cloud.google.com/) and select a project approved for the hackathon.
2. Open [Google Auth Platform Branding](https://console.cloud.google.com/auth/branding). Register ECHO with a support email and developer contact. For deployment, configure the application homepage, privacy policy, and authorized app domain.
3. Under [Audience](https://console.cloud.google.com/auth/audience), choose External for personal Gmail accounts or mixed Workspace domains. Choose Internal only if every teammate belongs to your Google Workspace organization. For an External app in Testing, add the four accounts under Test users where the console offers that list.
4. Under [Clients](https://console.cloud.google.com/auth/clients), create an OAuth client with application type **Web application**. Add authorized JavaScript origins `http://localhost` and `http://localhost:5173` for the default local app. If running the Compose walkthrough ports, also add `http://localhost:15173`. Add the exact deployed frontend origin, such as `https://echo.example.com`. The popup uses a JavaScript callback and requires no redirect URI. ECHO uses only the basic identity claims and requests no Google Drive scopes.
5. Copy the public client ID into ECHO's backend environment. ECHO uses Google's signed ID token and does not use the OAuth client secret. Do not place the secret in a browser bundle. See [Google's GIS setup guide](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid).

## Application configuration

Use the ignored root `.env` with Docker Compose, or inject the following into your API environment. The client ID is served from the runtime configuration endpoint. The browser bundle only needs its API URL.

| Variable | Value |
|---|---|
| `ECHO_GOOGLE_CLIENT_ID` | The OAuth Web application client ID ending in `.apps.googleusercontent.com` |
| `ECHO_MEMBERSHIP_ASSIGNMENTS` | JSON object keyed by each approved Google email, with `department` and optional `role` per entry |
| `ECHO_DATABASE_URL` | The shared PostgreSQL connection URL. Compose supplies its internal address automatically. |
| `ECHO_CORS_ORIGINS` | The exact frontend origins, comma-separated. Compose sets these to its localhost web port. |
| `ECHO_ENV` | `development` for local HTTP and `production` when deployed |
| `ECHO_DEMO_ENABLED` | `false` for Google authentication. Without a configured client ID, `true` enables the legacy demo only in development. |
| `ECHO_SESSION_TTL_SECONDS` | Optional. Default is 28800 (8 hours). |
| `ECHO_SESSION_COOKIE_SECURE` | Optional override to require HTTPS in development. Production always uses Secure cookies. |
| `ECHO_SESSION_COOKIE_CROSS_SITE` | Optional. Set `true` only when the frontend and API are on different sites. Browsers can still block third-party cookies. |
| `VITE_API_URL` | Frontend build argument for the API origin when building outside Compose |

Example membership structure with placeholders:

```dotenv
ECHO_MEMBERSHIP_ASSIGNMENTS='{"<engineering-email>":{"department":"engineering","role":"organization_admin"},"<finance-email>":{"department":"finance"},"<security-email>":{"department":"security"},"<product-email>":{"department":"product"}}'
```

Use verified Gmail or Google Workspace accounts. The allowlist is configured by deployment operators. Removing an entry denies that user's session on its next request after the updated configuration is loaded. Department or role changes take effect after the user signs in again. A disabled database membership stays disabled across login. There is no in-app membership administration page.

For production, prefer HTTPS frontend and API origins on the same site, for example `https://echo.example.com` and `https://api.echo.example.com`. Use the same hostname spelling in local frontend and API URLs, such as `localhost` for both. Set the two deployment origins in Google Cloud and ECHO according to their roles. Session cookies stay on the API host. Membership mappings and the database URL belong in the environment or secret manager.

## Migration and memory

The PostgreSQL startup script creates Nexus Technologies and its four departments and adds ownership and visibility to document and premise rows. Evaluations, rejected decisions, experiences, and intelligence carry ownership in their existing payloads. Chunks, embeddings, and citations inherit document access. Existing data defaults to the separate `legacy-demo` organization. Existing legacy evaluation owners are preserved. No legacy record is exposed to Google-authenticated Nexus accounts.

Uploads default to **PRIVATE**. Select **DEPARTMENT** for coworkers in the same department or **ORGANIZATION** to include all approved Nexus users. Ownership and department come from the session. Visibility is selected at upload. Share only synthetic or explicitly approved material with an external AI provider.

To demonstrate routing, use the same project name in these uploads. Engineering records a rejected managed migration with a cost, for example “Managed services are prohibited. Engineering rejected a managed database migration that costs 4000 USD/month.” Finance shares “Monthly budget cap is 5000 USD/month.” Security shares “Managed services are now allowed.” When the policy and budget support reconsideration, Engineering can open the routed Rewind and Butterfly alerts with all three sources. The Engineering decision can remain private.

The document record reserves a source type and source metadata for future adapters. The current adapter is manual upload. Google Sign-In grants identity only. Google Drive Picker, scoped consent, importing, and synchronization are separate work.

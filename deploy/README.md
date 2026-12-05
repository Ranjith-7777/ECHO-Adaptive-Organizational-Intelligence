# Cloud deployment

The manifests are templates only; nothing is provisioned or billed automatically.

1. Supply a PostgreSQL 16 database with the `vector` extension and run `backend/sql/001_init.sql`.
2. Build the API and web containers with immutable tags.
3. Put the database URL in the platform secret manager; do not commit it.
4. Replace `REGION`, `PROJECT`, `TAG`, `WEB_HOST`, and `GOOGLE_WEB_CLIENT_ID` in the Cloud Run templates. Supply the membership JSON in the `echo-membership-assignments` secret. See [organization setup](../docs/ORGANIZATION.md).
5. Build the web image with `VITE_API_URL` set to the deployed API URL.
6. Deploy only after confirming the account, project, region, budget, and public-access policy.

The local Docker Compose setup is the no-cloud verification path.


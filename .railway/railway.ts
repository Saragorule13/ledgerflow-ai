import { defineRailway, github, preserve, project, service } from "railway/iac";
// This repository manages only its own resources in the environment. Other
// repositories export their own partial name.
// See https://docs.railway.com/infrastructure-as-code#multi-repo-projects
export const partial = "ledgerflow-ai";
export default defineRailway(() => {
  const ledgerflowAi = service("ledgerflow-ai", {
    source: github("Saragorule13/ledgerflow-ai", { branch: "main", commitSha: "d9dc448540542dead3697cd3d2c670486945722c", upstreamUrl: "https://github.com/Saragorule13/ledgerflow-ai" }),
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile", watchPatterns: ["src/**", "db/**", "scripts/**", "pyproject.toml", "uv.lock", "Dockerfile"] },
    start: "sh -c 'uvicorn infer.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*'",
    healthcheck: "/health",
    healthcheckTimeout: 120,
    preDeploy: "sh -c 'python scripts/migrate.py && python -m infer.seed'",
    replicas: { "iad": 1 },
    env: { API_KEY: preserve(), APP_ENV: preserve(), DATABASE_URL: preserve(), DEMO_ENDPOINTS_ENABLED: preserve(), EMAIL_FROM: preserve(), EMAIL_SEND_ENABLED: preserve(), PYTHONPATH: preserve(), SIE_API_KEY: preserve(), SMTP_HOST: preserve(), SMTP_PASSWORD: preserve(), SMTP_PORT: preserve(), SMTP_USERNAME: preserve(), SMTP_USE_TLS: preserve(), TWILIO_ACCOUNT_SID: preserve(), TWILIO_AUTH_TOKEN: preserve(), TWILIO_CONTENT_SID: preserve(), TWILIO_WEBHOOK_URL: preserve(), TWILIO_WHATSAPP_FROM: preserve(), WHATSAPP_ACCESS_TOKEN: preserve(), WHATSAPP_APP_SECRET: preserve(), WHATSAPP_AUTO_PROCESS: preserve(), WHATSAPP_PHONE_NUMBER_ID: preserve(), WHATSAPP_PROVIDER: preserve(), WHATSAPP_SEND_ENABLED: preserve(), WHATSAPP_VERIFY_TOKEN: preserve() },
  });

  return project("hopeful-elegance", {
    variables: { managed: true },
    resources: [ledgerflowAi],
  });
});

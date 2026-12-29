# WhatsApp Cloud API setup

## Shared webhook settings

Set these in `Backend/.env` and keep the file out of source control:

- `WHATSAPP_VERIFY_TOKEN`: a random value you choose and also enter in the Meta webhook configuration.
- `META_APP_SECRET`: the app secret from the Meta app. The webhook validates `X-Hub-Signature-256` against the exact raw request body.
- `WHATSAPP_CREDENTIALS_ENCRYPTION_KEY`: a Fernet key used to encrypt each business's Cloud API access token before it is stored in Postgres.
- `WHATSAPP_GRAPH_API_VERSION`: the Graph API version used by outgoing requests. The default is `v27.0`, currently the latest version in Meta's Graph API changelog; update it as Meta releases new versions.

Generate an encryption key from the backend virtual environment:

```powershell
.\venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep this key backed up securely. Changing it makes previously saved business tokens undecryptable.

## Database and business credentials

For an existing database, run [`migrations/20261224_whatsapp_webhooks.sql`](./migrations/20261224_whatsapp_webhooks.sql) once using the Supabase SQL editor before deploying the new backend. For a fresh database, initialize it with `python -m app.database.init_db`.

Each business connects its own WhatsApp Business phone number ID and access token in **Business & AI → WhatsApp**. Tokens are encrypted at rest and never returned by the API. Do not set one shared `WHATSAPP_TOKEN` or phone ID for all businesses.

## Meta webhook configuration

Expose `https://<your-domain>/whatsapp/webhook` over HTTPS, configure the same verify token in Meta, and subscribe the WhatsApp Business Account to the `messages` webhook field. The endpoint accepts text messages, interactive reply titles, and status callbacks. Incoming message IDs are stored uniquely so Meta retries do not create duplicate conversations or AI responses. Outbound replies are recorded in a database outbox and retry transient network, rate-limit, and server errors up to five attempts; permanent API errors are recorded as failed. Meta `sent`, `delivered`, `read`, and `failed` callbacks update the outbox status.

The webhook integration sends regular text replies only. Meta limits non-template replies to the active 24-hour customer service window; outside it, an approved message template is required. Meta charges for delivered business messages according to category and recipient market. Review [current WhatsApp pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing) before enabling customer messaging or reminders.

## Appointment reminders

Configure approved templates for `24h` and `2h` reminders:

- `WHATSAPP_REMINDER_TEMPLATE_24H`
- `WHATSAPP_REMINDER_TEMPLATE_2H`
- `WHATSAPP_REMINDER_TEMPLATE_LANGUAGE`

The worker submits templates with four body parameters: customer name, service name, appointment date/time, and business name. Create your Meta templates with four body variables in that order. If a template, customer phone, or WhatsApp credential is missing, the reminder is marked `skipped` rather than sent through an unsafe channel.

Meta references: [Webhook setup](https://developers.facebook.com/docs/graph-api/webhooks/getting-started), [WhatsApp message API](https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-phone-number/message-api), and [Graph API versions](https://developers.facebook.com/docs/graph-api/changelog/).
